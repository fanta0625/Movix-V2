"""Timeline filmstrip sampling owner.

``movix.media`` owns the real decode, derived-sample identity and bounded
in-memory cache for Timeline video filmstrips. It is Qt-free and independent of
``app``/``ui``/``program``; the Qt layer owns per-tab lifecycle, acceptance and
leaf projection.

Every sample is bound to one exact Asset, confirmed Stream/binding, media
revision, requested and actual source presentation time, and generation
specification. Encoding keyframes and GOPs are used only to locate the decode
position; the returned frame is always the one that actually covers the
requested presentation time.

The delivery state/lifecycle vocabulary is the shared ``movix.media`` sample
vocabulary in :mod:`movix.media.sample_state`.
"""

from __future__ import annotations

from collections import OrderedDict, deque
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from enum import Enum, IntEnum
from fractions import Fraction
import hashlib
from pathlib import Path
from threading import Event, RLock
from typing import Callable, Protocol
from uuid import uuid4

from movix.core import (
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    StreamKind,
    Time,
    VideoDisplayTransform,
)

from ._decode_budget import (
    interactive_decode_priority,
    wait_for_background_decode_turn,
)
from ._filmstrip_disk_cache import (
    FilmstripDiskCache,
    default_timeline_filmstrip_cache_root,
)
from ._frame_sampling import (
    DecodedVideoSample,
    SampleDecodeCancelled,
    SampleDecodeFile,
    VideoSampleDecoder,
    VideoSampleSource,
    _ensure_revision,
    _path_from_target,
    _signature_for_binding,
    _stat_regular_file,
    resize_rgb_to_cover,
)
from .errors import MediaError, _media_error
from .proxy import ProxySpec
from .proxy_policy import ProxyMode
from .observation_owner import MediaObservationScope
from .sample_state import (
    MediaSampleLifecycle,
    MediaSampleState,
    state_for_media_error,
)


TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION = 1

FILMSTRIP_DECODE_SOURCE_ORIGINAL = "original"
FILMSTRIP_DECODE_SOURCE_PROXY = "proxy"
"""Decode source kinds of one filmstrip sample (mirrors the resolver)."""

FILMSTRIP_PROXY_DECODE_FAILED_REASON = "proxy_decode_failed"
"""Fallback reason recorded when a verified proxy could not be decoded.

``movix.app.DecodeFallbackReason.PROXY_DECODE_FAILED`` uses the same token; the
app adapter verifies it so the vocabulary cannot drift.
"""


class TimelineFilmstripSamplePriority(IntEnum):
    """Closed scheduling order for Timeline filmstrip work.

    ``INTERACTIVE`` (P0) is the sample the user is looking at right now and is
    served before any queued visible work. ``VISIBLE`` (P1) is every other
    sample the accepted viewport plans. ``PREFETCH`` (P2) is a neighbouring
    viewport the consumer asked for ahead of the current scroll; it is always
    served last and never blocks a visible cell.

    A work is additionally ordered by phase: a work that still owes its
    temporary keyframe images ranks before every work that is refining, so a
    new viewport can be filled while a previous viewport is still being
    refined.
    """

    INTERACTIVE = 0
    VISIBLE = 1
    PREFETCH = 2


class TimelineFilmstripSampleQuality(IntEnum):
    """Closed quality grades of one delivered filmstrip sample.

    ``ACCURATE`` is the exact frame covering the requested presentation time
    and is the only grade that may be published as ``READY``.
    ``KEYFRAME_PREVIEW`` is a genuinely decoded sync picture of the requested
    source region, and ``NEIGHBOUR_PREVIEW`` pixels were decoded for a
    different, nearby sample of the same Asset/Stream/revision/display size:
    the artifact then carries the exact origin identity and the origin frame's
    presentation time, so a temporary image can never masquerade as an exact
    sample.
    """

    ACCURATE = 0
    KEYFRAME_PREVIEW = 1
    NEIGHBOUR_PREVIEW = 2


_DEFAULT_CACHE_ENTRIES = 2_048
_DEFAULT_CACHE_BYTES = 64 * 1024 * 1024
_DEFAULT_PENDING_WORKS = 128
_DEFAULT_IDLE_DECODERS = 2
_DEFAULT_DISK_CACHE_BYTES = 256 * 1024 * 1024
_QUEUE_FULL_FAILURE_CODE = "media_filmstrip_queue_full"


class TimelineFilmstripDecodeSourceKind(str, Enum):
    """Closed vocabulary of the physical file a sample was decoded from."""

    ORIGINAL = FILMSTRIP_DECODE_SOURCE_ORIGINAL
    PROXY = FILMSTRIP_DECODE_SOURCE_PROXY


@dataclass(frozen=True, slots=True)
class TimelineFilmstripStreamFacts:
    """Fresh physical video facts of one observed stream.

    This is the media-side projection of the facts the decode-source resolver
    verifies a proxy against; the app adapter maps it 1:1 without ``movix.media``
    depending on ``movix.app``. ``None`` means the consumer did not observe the
    stream, so no proxy may be bound to it.
    """

    container_stream_index: int
    format_stream_id: int | None
    coded_width_pixels: int
    coded_height_pixels: int
    pixel_aspect_ratio: Fraction
    presentation_start: Time
    duration: Time | None
    frame_rate_mode: str
    declared_frame_rate: Fraction | None
    display_rotation_degrees_cw: int = 0
    mirrored_horizontally: bool = False
    color_primaries: str | None = None
    color_transfer: str | None = None
    color_matrix: str | None = None
    color_range: str | None = None

    def __post_init__(self) -> None:
        if (
            isinstance(self.container_stream_index, bool)
            or not isinstance(self.container_stream_index, int)
            or self.container_stream_index < 0
        ):
            raise ValueError(
                "container_stream_index must be a non-negative integer"
            )
        if self.format_stream_id is not None and (
            isinstance(self.format_stream_id, bool)
            or not isinstance(self.format_stream_id, int)
        ):
            raise TypeError("format_stream_id must be an integer or None")
        for name in ("coded_width_pixels", "coded_height_pixels"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")
        if (
            not isinstance(self.pixel_aspect_ratio, Fraction)
            or self.pixel_aspect_ratio <= 0
        ):
            raise ValueError("pixel_aspect_ratio must be a positive Fraction")
        if not isinstance(self.presentation_start, Time):
            raise TypeError("presentation_start must be a Time")
        if self.duration is not None and not isinstance(self.duration, Time):
            raise TypeError("duration must be a Time or None")
        if self.presentation_start < Time.zero():
            raise ValueError("presentation_start must be non-negative")
        if self.frame_rate_mode not in ("constant", "variable", "unknown"):
            raise ValueError("frame_rate_mode must be a cadence token")
        if self.declared_frame_rate is not None and (
            not isinstance(self.declared_frame_rate, Fraction)
            or self.declared_frame_rate <= 0
        ):
            raise ValueError(
                "declared_frame_rate must be a positive Fraction or None"
            )
        if self.display_rotation_degrees_cw not in (0, 90, 180, 270):
            raise ValueError("display rotation must be 0, 90, 180 or 270")
        if not isinstance(self.mirrored_horizontally, bool):
            raise TypeError("mirrored_horizontally must be a boolean")
        for name in (
            "color_primaries",
            "color_transfer",
            "color_matrix",
            "color_range",
        ):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a string or None")


@dataclass(frozen=True, slots=True)
class TimelineFilmstripDecodeBinding:
    """One fixed decode source of a filmstrip work with full provenance.

    The binding is resolved once per work and never changes inside it: every
    pixel a work publishes was decoded from exactly this file, with this cached
    identity. Provenance is part of the sample's cache identity, so ORIGINAL and
    PROXY pixels can never share a cache entry, and a stale proxy revision can
    never stand in for the current one.

    ``decode_file`` is ``None`` only for ``ORIGINAL``: the original path is then
    decoded against its accepted observation baseline (the strongest identity
    the media already owns). A proxy always carries the verified derived-file
    descriptor it must be validated against.
    """

    kind: TimelineFilmstripDecodeSourceKind
    source_identity: str
    original_media_revision: str
    stream_binding: ContainerStreamBinding
    raster_scale: Fraction
    derived_width_pixels: int
    derived_height_pixels: int
    decode_file: SampleDecodeFile | None = None
    proxy_revision: str | None = None
    proxy_spec: ProxySpec | None = None
    generator_version: int | None = None
    fallback_reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, TimelineFilmstripDecodeSourceKind):
            raise TypeError(
                "kind must be a TimelineFilmstripDecodeSourceKind"
            )
        _require_identity(self.source_identity, "source_identity")
        _require_identity(
            self.original_media_revision, "original_media_revision"
        )
        if not isinstance(self.stream_binding, ContainerStreamBinding):
            raise TypeError("stream_binding must be a ContainerStreamBinding")
        if not isinstance(self.raster_scale, Fraction):
            raise TypeError("raster_scale must be a Fraction")
        if self.raster_scale <= 0 or self.raster_scale > 1:
            raise ValueError("raster_scale must be in (0, 1]")
        _require_display_size(
            self.derived_width_pixels, "derived_width_pixels"
        )
        _require_display_size(
            self.derived_height_pixels, "derived_height_pixels"
        )
        if self.decode_file is not None and not isinstance(
            self.decode_file, SampleDecodeFile
        ):
            raise TypeError("decode_file must be a SampleDecodeFile or None")
        if self.generator_version is not None and (
            isinstance(self.generator_version, bool)
            or not isinstance(self.generator_version, int)
            or self.generator_version < 1
        ):
            raise ValueError("generator_version must be a positive integer")
        if self.kind is TimelineFilmstripDecodeSourceKind.PROXY:
            if self.decode_file is None:
                raise ValueError("a proxy binding carries its decode file")
            if self.fallback_reason is not None:
                raise ValueError("a proxy binding carries no fallback reason")
            _require_identity(self.proxy_revision, "proxy_revision")
            if not isinstance(self.proxy_spec, ProxySpec):
                raise ValueError("a proxy binding carries its proxy spec")
            if self.generator_version is None:
                raise ValueError("a proxy binding carries its generator")
            if self.generator_version != self.proxy_spec.generator_version:
                raise ValueError(
                    "generator_version must equal the proxy spec version"
                )
            return
        if self.decode_file is not None:
            raise ValueError(
                "an original binding decodes the original Asset path"
            )
        if self.raster_scale != 1:
            raise ValueError("an original binding has raster_scale 1")
        for name in ("proxy_revision", "proxy_spec", "generator_version"):
            if getattr(self, name) is not None:
                raise ValueError(
                    f"an original binding carries no {name}"
                )
        if self.fallback_reason is not None:
            _require_identity(self.fallback_reason, "fallback_reason")

    @property
    def is_proxy(self) -> bool:
        return self.kind is TimelineFilmstripDecodeSourceKind.PROXY

    @classmethod
    def original(
        cls,
        identity: TimelineFilmstripSampleIdentity,
        *,
        fallback_reason: str | None = None,
    ) -> TimelineFilmstripDecodeBinding:
        """The provenance of pixels decoded from the original Asset path."""

        return cls(
            kind=TimelineFilmstripDecodeSourceKind.ORIGINAL,
            source_identity=(
                f"original:{identity.asset_id}:{identity.media_revision}"
            ),
            original_media_revision=str(identity.media_revision),
            stream_binding=identity.binding,
            raster_scale=Fraction(1),
            derived_width_pixels=identity.display_width_pixels,
            derived_height_pixels=identity.display_height_pixels,
            fallback_reason=fallback_reason,
        )


class TimelineFilmstripDecodeSourcePort(Protocol):
    """Runtime authority that binds one filmstrip work to a decode source.

    Implemented by ``movix.app.RuntimeDecodeSourceResolver``'s adapter; the
    media owner only ever calls it on a worker thread, once per work, and treats
    every failure as a typed fallback to the original media.
    """

    def resolve_filmstrip_decode_source(
        self,
        identity: TimelineFilmstripSampleIdentity,
        *,
        original_path: Path,
        latest_source_time: Time,
        proxy_mode: ProxyMode = ProxyMode.AUTO,
    ) -> TimelineFilmstripDecodeBinding | None:
        ...


@dataclass(frozen=True, slots=True)
class TimelineFilmstripCacheKey:
    """Derived-pixel cache identity: the sample plus its decode provenance."""

    identity: TimelineFilmstripSampleIdentity
    decode_source: TimelineFilmstripDecodeBinding

    def __post_init__(self) -> None:
        if not isinstance(self.identity, TimelineFilmstripSampleIdentity):
            raise TypeError("identity must be a sample identity")
        if not isinstance(
            self.decode_source, TimelineFilmstripDecodeBinding
        ):
            raise TypeError("decode_source must be a decode binding")
        if (
            self.decode_source.derived_width_pixels,
            self.decode_source.derived_height_pixels,
        ) != (
            self.identity.display_width_pixels,
            self.identity.display_height_pixels,
        ):
            raise ValueError(
                "decode provenance must keep the sample display size"
            )


@dataclass(frozen=True, slots=True)
class TimelineFilmstripSampleIdentity:
    """Cacheable sample identity without any consumer scope or generation.

    Two Clips that resolve to the same Asset/Stream/revision/time and display
    specification share this identity, so derived pixels can be reused across
    Clips and labels. Acceptance is decided separately from the request.
    """

    asset_id: str
    stream_id: str
    target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding
    media_revision: int
    revision_signature: ExpectedMediaBaseline
    source_presentation_time: Time
    presentation_offset: Time
    display_transform: VideoDisplayTransform
    display_width_pixels: int
    display_height_pixels: int
    implementation_revision: int
    stream_facts: TimelineFilmstripStreamFacts | None = None

    def __post_init__(self) -> None:
        _require_identity(self.asset_id, "asset_id")
        _require_identity(self.stream_id, "stream_id")
        if not isinstance(self.target, LocalSemanticMediaTarget):
            raise TypeError("target must be a LocalSemanticMediaTarget")
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
        if self.binding.kind is not StreamKind.VIDEO:
            raise ValueError("filmstrip binding must be video")
        _require_revision(self.media_revision, "media_revision")
        if not isinstance(self.revision_signature, ExpectedMediaBaseline):
            raise TypeError(
                "revision_signature must be an ExpectedMediaBaseline"
            )
        if not isinstance(self.source_presentation_time, Time):
            raise TypeError("source_presentation_time must be a Time")
        if not isinstance(self.presentation_offset, Time):
            raise TypeError("presentation_offset must be a Time")
        if self.source_presentation_time < self.presentation_offset:
            raise ValueError(
                "sample time must be on the Asset presentation timeline"
            )
        if not isinstance(self.display_transform, VideoDisplayTransform):
            raise TypeError("display_transform must be a VideoDisplayTransform")
        _require_display_size(self.display_width_pixels, "display_width_pixels")
        _require_display_size(
            self.display_height_pixels,
            "display_height_pixels",
        )
        _require_positive_revision(
            self.implementation_revision,
            "implementation_revision",
        )
        signature = _signature_for_binding(
            self.revision_signature,
            self.binding,
        )
        if signature is None:
            raise ValueError(
                "fresh observation does not contain the requested binding"
            )
        if signature.presentation_offset != self.presentation_offset:
            raise ValueError(
                "requested presentation offset differs from fresh observation"
            )
        if signature.display_transform != self.display_transform:
            raise ValueError(
                "requested display transform differs from fresh observation"
            )
        if self.stream_facts is not None:
            if not isinstance(self.stream_facts, TimelineFilmstripStreamFacts):
                raise TypeError(
                    "stream_facts must be TimelineFilmstripStreamFacts or None"
                )
            if (
                self.stream_facts.container_stream_index
                != self.binding.container_stream_index
            ):
                raise ValueError(
                    "stream facts must describe the bound stream"
                )

    @property
    def source(self) -> VideoSampleSource:
        return VideoSampleSource(
            target=self.target,
            binding=self.binding,
            revision_signature=self.revision_signature,
            presentation_offset=self.presentation_offset,
            display_transform=self.display_transform,
        )


@dataclass(frozen=True, slots=True)
class TimelineFilmstripSampleRequest:
    """One consumer-scoped request for an exact, cacheable sample identity.

    ``priority`` orders queued work only: a running decode is never presented
    as preempted, and every request keeps its own acceptance identity.
    """

    scope: MediaObservationScope
    generation: int
    identity: TimelineFilmstripSampleIdentity
    priority: TimelineFilmstripSamplePriority = (
        TimelineFilmstripSamplePriority.VISIBLE
    )
    progressive: bool = False
    nearby_source_tolerance: Time | None = None
    # Session-only consumer policy of the tab that asks for this sample. It is
    # part of the work group so an ``off`` consumer never joins a work that
    # decodes a proxy, and a ``force`` consumer never claims an original run.
    proxy_mode: ProxyMode = ProxyMode.AUTO

    def __post_init__(self) -> None:
        if not isinstance(self.progressive, bool):
            raise TypeError("progressive must be a bool")
        if not isinstance(self.proxy_mode, ProxyMode):
            raise TypeError("proxy_mode must be a ProxyMode")
        if not isinstance(self.scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        _require_revision(self.generation, "generation")
        if not isinstance(self.identity, TimelineFilmstripSampleIdentity):
            raise TypeError(
                "identity must be a TimelineFilmstripSampleIdentity"
            )
        if not isinstance(self.priority, TimelineFilmstripSamplePriority):
            raise TypeError(
                "priority must be a TimelineFilmstripSamplePriority"
            )
        if self.nearby_source_tolerance is not None:
            if not isinstance(self.nearby_source_tolerance, Time):
                raise TypeError(
                    "nearby_source_tolerance must be a Time or None"
                )
            if self.nearby_source_tolerance <= Time.zero():
                raise ValueError(
                    "nearby_source_tolerance must be positive"
                )
            if not self.progressive:
                raise ValueError(
                    "nearby reuse requires a progressive subscription"
                )


@dataclass(frozen=True, slots=True)
class TimelineFilmstripSampleArtifact:
    """Decoded pixels with actual PTS and an explicit quality grade.

    ``identity`` is always the exact requested sample. For a
    ``NEIGHBOUR_PREVIEW`` the pixels belong to ``origin_identity`` and
    ``source_presentation_time`` is that origin frame's real presentation time,
    so the temporary image's actual source and quality stay traceable.
    """

    identity: TimelineFilmstripSampleIdentity
    source_presentation_time: Time
    width_pixels: int
    height_pixels: int
    rgb_bytes: bytes
    quality: TimelineFilmstripSampleQuality = (
        TimelineFilmstripSampleQuality.ACCURATE
    )
    origin_identity: TimelineFilmstripSampleIdentity | None = None
    decode_source: TimelineFilmstripDecodeBinding | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.quality, TimelineFilmstripSampleQuality):
            raise TypeError(
                "quality must be a TimelineFilmstripSampleQuality"
            )
        if not isinstance(self.identity, TimelineFilmstripSampleIdentity):
            raise TypeError(
                "identity must be a TimelineFilmstripSampleIdentity"
            )
        if not isinstance(self.source_presentation_time, Time):
            raise TypeError("source_presentation_time must be a Time")
        if self.source_presentation_time < Time.zero():
            raise ValueError("source_presentation_time must be non-negative")
        _require_positive_pixels(self.width_pixels, "width_pixels")
        _require_positive_pixels(self.height_pixels, "height_pixels")
        if not isinstance(self.rgb_bytes, bytes):
            raise TypeError("rgb_bytes must be bytes")
        if len(self.rgb_bytes) != self.width_pixels * self.height_pixels * 3:
            raise ValueError("rgb_bytes must contain exactly RGB24 pixels")
        if self.quality is TimelineFilmstripSampleQuality.NEIGHBOUR_PREVIEW:
            _require_neighbour_origin(self)
        elif self.origin_identity is not None:
            raise ValueError(
                "only a neighbour preview carries an origin identity"
            )
        if self.decode_source is not None and not isinstance(
            self.decode_source, TimelineFilmstripDecodeBinding
        ):
            raise TypeError(
                "decode_source must be a TimelineFilmstripDecodeBinding or None"
            )

    @property
    def is_preview(self) -> bool:
        """Whether these pixels are a temporary image, not exact evidence."""

        return self.quality is not TimelineFilmstripSampleQuality.ACCURATE

    @property
    def decode_source_kind(self) -> str | None:
        """Physical source of these pixels (``original``/``proxy``)."""

        if self.decode_source is None:
            return None
        return self.decode_source.kind.value

    @property
    def decode_source_identity(self) -> str | None:
        return (
            None
            if self.decode_source is None
            else self.decode_source.source_identity
        )

    @property
    def proxy_revision(self) -> str | None:
        return (
            None
            if self.decode_source is None
            else self.decode_source.proxy_revision
        )

    @property
    def cache_key(self) -> TimelineFilmstripCacheKey | None:
        """Cache identity of these pixels, or ``None`` without provenance."""

        if self.decode_source is None:
            return None
        return TimelineFilmstripCacheKey(self.identity, self.decode_source)

    @property
    def byte_size(self) -> int:
        return len(self.rgb_bytes)


@dataclass(frozen=True, slots=True)
class TimelineFilmstripSampleResult:
    """Result that never exposes decoder exceptions or media bytes in text."""

    request: TimelineFilmstripSampleRequest
    state: MediaSampleState
    artifact: TimelineFilmstripSampleArtifact | None = None
    failure_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.request, TimelineFilmstripSampleRequest):
            raise TypeError("request must be a filmstrip sample request")
        if not isinstance(self.state, MediaSampleState):
            raise TypeError("state must be a MediaSampleState")
        if self.artifact is not None and (
            not isinstance(self.artifact, TimelineFilmstripSampleArtifact)
            or self.artifact.identity != self.request.identity
        ):
            raise ValueError("artifact must belong to the exact sample identity")
        if self.state is MediaSampleState.READY:
            if self.artifact is None or self.failure_code is not None:
                raise ValueError(
                    "ready result requires an artifact and no failure"
                )
            if self.artifact.is_preview:
                raise ValueError("ready result requires an accurate artifact")
        elif (
            self.state is MediaSampleState.LOADING and self.artifact is not None
        ):
            if (
                not self.request.progressive
                or not self.artifact.is_preview
                or self.failure_code is not None
            ):
                raise ValueError("loading pixels must be a progressive preview")
        elif self.artifact is not None:
            raise ValueError("non-ready result cannot contain an artifact")
        if self.failure_code is not None:
            _require_identity(self.failure_code, "failure_code")


@dataclass(frozen=True, slots=True)
class TimelineFilmstripSampleSubscription:
    """Opaque subscription identity returned by the filmstrip owner."""

    subscription_id: str
    request: TimelineFilmstripSampleRequest

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, TimelineFilmstripSampleRequest):
            raise TypeError("request must be a filmstrip sample request")


@dataclass(frozen=True, slots=True)
class TimelineFilmstripSampleDelivery:
    """Immutable terminal or pending delivery for one exact subscription."""

    subscription_id: str
    request: TimelineFilmstripSampleRequest
    lifecycle: MediaSampleLifecycle
    result: TimelineFilmstripSampleResult

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, TimelineFilmstripSampleRequest):
            raise TypeError("request must be a filmstrip sample request")
        if not isinstance(self.lifecycle, MediaSampleLifecycle):
            raise TypeError("lifecycle must be a MediaSampleLifecycle")
        if not isinstance(self.result, TimelineFilmstripSampleResult):
            raise TypeError("result must be a filmstrip sample result")
        if self.result.request != self.request:
            raise ValueError("delivery result must belong to its request")
        if self.lifecycle is MediaSampleLifecycle.PENDING:
            if self.result.state is not MediaSampleState.LOADING:
                raise ValueError("pending delivery requires loading state")
        elif self.lifecycle is MediaSampleLifecycle.READY:
            if self.result.state is not MediaSampleState.READY:
                raise ValueError("ready delivery requires ready state")
        elif self.lifecycle is MediaSampleLifecycle.FAILED:
            if self.result.state in {
                MediaSampleState.LOADING,
                MediaSampleState.READY,
            }:
                raise ValueError(
                    "failed delivery requires a terminal failure state"
                )
        elif self.result.state not in {
            MediaSampleState.CANCELLED,
            MediaSampleState.STALE,
            MediaSampleState.CLOSED,
        }:
            raise ValueError("terminated delivery requires its matching state")


@dataclass(slots=True)
class _Subscriber:
    subscription: TimelineFilmstripSampleSubscription
    continuation: Callable[[TimelineFilmstripSampleDelivery], None]
    pending: TimelineFilmstripSampleDelivery


@dataclass(slots=True)
class _Work:
    token: str
    source: VideoSampleSource
    identities: tuple[TimelineFilmstripSampleIdentity, ...]
    cancel_event: Event
    subscribers: dict[str, _Subscriber]
    decoded: set[TimelineFilmstripSampleIdentity]
    priority: TimelineFilmstripSamplePriority = (
        TimelineFilmstripSamplePriority.VISIBLE
    )
    future: Future[None] | None = None
    previews: dict[
        TimelineFilmstripSampleIdentity, TimelineFilmstripSampleArtifact
    ] = field(default_factory=dict)
    neighbour_previews: set[TimelineFilmstripSampleIdentity] = field(
        default_factory=set
    )
    preview_complete: bool = False
    progressive: bool = False
    prefetch: bool = False
    # Fixed once per run, before any pixel is produced: the physical decode
    # source of every identity this work owes. ``None`` means "not resolved
    # yet". ``proxy_disabled`` makes the next run resolve the original instead
    # of retrying a proxy that already failed to produce pixels.
    decode_source: TimelineFilmstripDecodeBinding | None = None
    proxy_disabled: bool = False
    proxy_mode: ProxyMode = ProxyMode.AUTO

    @property
    def order(self) -> tuple[int, int]:
        """Scheduling rank: phase first, then consumer priority."""

        owed_preview = self.progressive and not self.preview_complete
        return (0 if owed_preview else 1, int(self.priority))


class TimelineFilmstripOwner:
    """Bounded, deduplicating owner of Timeline filmstrip sample pixels."""

    def __init__(
        self,
        *,
        max_workers: int = 1,
        max_pending_works: int = _DEFAULT_PENDING_WORKS,
        max_cache_entries: int = _DEFAULT_CACHE_ENTRIES,
        max_cache_bytes: int = _DEFAULT_CACHE_BYTES,
        max_idle_decoders: int = _DEFAULT_IDLE_DECODERS,
        disk_cache_directory: Path | None = None,
        max_disk_cache_bytes: int = _DEFAULT_DISK_CACHE_BYTES,
        decode_source_port: TimelineFilmstripDecodeSourcePort | None = None,
    ) -> None:
        if isinstance(max_workers, bool) or not isinstance(max_workers, int):
            raise TypeError("max_workers must be an integer")
        if max_workers < 1 or max_workers > 2:
            raise ValueError("max_workers must be between 1 and 2")
        if (
            isinstance(max_pending_works, bool)
            or not isinstance(max_pending_works, int)
            or max_pending_works < 1
        ):
            raise ValueError("max_pending_works must be a positive integer")
        if (
            isinstance(max_cache_entries, bool)
            or not isinstance(max_cache_entries, int)
            or max_cache_entries < 1
        ):
            raise ValueError("max_cache_entries must be a positive integer")
        if (
            isinstance(max_cache_bytes, bool)
            or not isinstance(max_cache_bytes, int)
            or max_cache_bytes < 1
        ):
            raise ValueError("max_cache_bytes must be a positive integer")
        if (
            isinstance(max_idle_decoders, bool)
            or not isinstance(max_idle_decoders, int)
            or max_idle_decoders < 0
        ):
            raise ValueError(
                "max_idle_decoders must be a non-negative integer"
            )
        if disk_cache_directory is not None and not isinstance(
            disk_cache_directory, Path
        ):
            raise TypeError("disk_cache_directory must be a Path or None")
        if decode_source_port is not None and not hasattr(
            decode_source_port, "resolve_filmstrip_decode_source"
        ):
            raise TypeError(
                "decode_source_port must implement "
                "resolve_filmstrip_decode_source"
            )
        if (
            isinstance(max_disk_cache_bytes, bool)
            or not isinstance(max_disk_cache_bytes, int)
            or max_disk_cache_bytes < 1
        ):
            raise ValueError(
                "max_disk_cache_bytes must be a positive integer"
            )
        self._lock = RLock()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="movix-media-filmstrip",
        )
        self._max_workers = max_workers
        self._max_pending_works = max_pending_works
        self._max_cache_entries = max_cache_entries
        self._max_cache_bytes = max_cache_bytes
        self._max_idle_decoders = max_idle_decoders
        # Open containers kept warm for the same bound stream. Timeline
        # scrolling and deferred plan completion reuse them instead of
        # re-opening and re-validating the container per work.
        self._idle_decoders: OrderedDict[
            VideoSampleSource,
            VideoSampleDecoder,
        ] = OrderedDict()
        # Every warm decoder remembers which observation scopes kept it: one
        # warm 4K decoder holds the codec thread-frame pool plus its pending
        # and previous frames (hundreds of MB), so closing the owning tab must
        # release it instead of leaving it in a count-bounded pool.
        self._idle_decoder_scopes: dict[
            VideoSampleSource,
            set[MediaObservationScope],
        ] = {}
        self._cache: OrderedDict[
            TimelineFilmstripCacheKey,
            TimelineFilmstripSampleArtifact,
        ] = OrderedDict()
        self._cache_bytes = 0
        # Per source-group index of cached keys, so a neighbour lookup is
        # bounded by one Asset/Stream/revision/decode-source/display-size group
        # instead of scanning the whole LRU for every cell.
        self._cache_groups: dict[
            tuple[object, ...], set[TimelineFilmstripCacheKey]
        ] = {}
        self._decode_source_port = decode_source_port
        self._memory_cache_hit_count = 0
        self._cache_miss_count = 0
        self._cache_eviction_count = 0
        self._proxy_sample_count = 0
        self._original_sample_count = 0
        self._proxy_preview_count = 0
        self._proxy_fallback_count = 0
        self._proxy_decode_failure_count = 0
        self._disk_cache = (
            None
            if disk_cache_directory is None
            else FilmstripDiskCache(
                disk_cache_directory,
                max_bytes=max_disk_cache_bytes,
            )
        )
        self._disk_cache_hit_count = 0
        self._disk_cache_write_count = 0
        self._disk_cache_failure_count = 0
        self._works: dict[str, _Work] = {}
        self._inflight: dict[
            tuple[TimelineFilmstripSampleIdentity, ProxyMode], _Work
        ] = {}
        self._waiting: dict[
            TimelineFilmstripSamplePriority,
            deque[_Work],
        ] = {
            priority: deque()
            for priority in TimelineFilmstripSamplePriority
        }
        self._running: set[str] = set()
        self._decoder_open_count = 0
        self._cancelled_subscription_count = 0
        self._capacity_listeners: dict[str, Callable[[], None]] = {}
        self._subscribers: dict[
            str, tuple[_Work, _Subscriber]
        ] = {}
        self._closed = False

    @property
    def worker_limit(self) -> int:
        return self._max_workers

    @property
    def pending_work_capacity(self) -> int:
        return self._max_pending_works

    @property
    def cache_capacity(self) -> int:
        return self._max_cache_entries

    @property
    def cache_byte_capacity(self) -> int:
        return self._max_cache_bytes

    @property
    def cache_size(self) -> int:
        with self._lock:
            return len(self._cache)

    @property
    def cache_bytes(self) -> int:
        with self._lock:
            return self._cache_bytes

    @property
    def active_work_count(self) -> int:
        with self._lock:
            return len(self._works)

    @property
    def waiting_work_count(self) -> int:
        """Works scheduled in the owner's own bounded wait queue."""

        with self._lock:
            return sum(len(queue) for queue in self._waiting.values())

    @property
    def decoder_open_count(self) -> int:
        """Physical containers opened; warm decoder reuse does not count."""

        with self._lock:
            return self._decoder_open_count

    @property
    def cancelled_subscription_count(self) -> int:
        """Subscriptions revoked by cancel/stale/close, queued ones included."""

        with self._lock:
            return self._cancelled_subscription_count

    @property
    def running_work_count(self) -> int:
        """Works actually submitted to the thread pool executor."""

        with self._lock:
            return len(self._running)

    @property
    def executor_queue_depth(self) -> int:
        """Real callable depth inside the thread pool's own queue."""

        return self._executor._work_queue.qsize()

    @property
    def active_subscription_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    @property
    def disk_cache_enabled(self) -> bool:
        return self._disk_cache is not None

    @property
    def disk_cache_hit_count(self) -> int:
        """Samples served from the on-disk derived cache (no decode)."""

        with self._lock:
            return self._disk_cache_hit_count

    @property
    def disk_cache_write_count(self) -> int:
        """Accurate samples published to the on-disk derived cache."""

        with self._lock:
            return self._disk_cache_write_count

    @property
    def disk_cache_failure_count(self) -> int:
        """Cache read/write failures; every one falls back to decoding."""

        with self._lock:
            return self._disk_cache_failure_count

    def disk_cache_usage(self) -> tuple[int, int]:
        """Return ``(entries, bytes)`` of the on-disk cache by scanning it.

        Diagnostic only: it performs file I/O, so callers must not run it on the
        GUI thread.
        """

        cache = self._disk_cache
        if cache is None:
            return (0, 0)
        return cache.usage()

    def clear_disk_cache(self) -> None:
        """Delete every cached derived sample (best effort, worker safe)."""

        cache = self._disk_cache
        if cache is None:
            return
        cache.clear()
        with self._lock:
            self._disk_cache_hit_count = 0
            self._disk_cache_write_count = 0
            self._disk_cache_failure_count = 0

    @property
    def memory_cache_hit_count(self) -> int:
        """Samples served from the in-memory derived cache (no decode)."""

        with self._lock:
            return self._memory_cache_hit_count

    @property
    def proxy_fallback_count(self) -> int:
        """Works whose proxy could not be used and fell back to the original."""

        with self._lock:
            return self._proxy_fallback_count

    def decode_source_statistics(self) -> dict[str, int]:
        """Diagnostic view of decode-source, cache-hit and eviction counters."""

        with self._lock:
            return {
                "proxy_accurate_samples": self._proxy_sample_count,
                "original_accurate_samples": self._original_sample_count,
                "proxy_preview_samples": self._proxy_preview_count,
                "proxy_fallbacks": self._proxy_fallback_count,
                "proxy_decode_failures": self._proxy_decode_failure_count,
                "memory_cache_hits": self._memory_cache_hit_count,
                "disk_cache_hits": self._disk_cache_hit_count,
                "cache_misses": self._cache_miss_count,
                "cache_evictions": self._cache_eviction_count,
                "decoder_opens": self._decoder_open_count,
                "cached_entries": len(self._cache),
                "cached_bytes": self._cache_bytes,
            }

    def subscribe(
        self,
        request: TimelineFilmstripSampleRequest,
        continuation: Callable[[TimelineFilmstripSampleDelivery], None],
    ) -> TimelineFilmstripSampleSubscription:
        return self.subscribe_batch((request,), continuation)[0]

    def subscribe_batch(
        self,
        requests: tuple[TimelineFilmstripSampleRequest, ...],
        continuation: Callable[[TimelineFilmstripSampleDelivery], None],
    ) -> tuple[TimelineFilmstripSampleSubscription, ...]:
        if not isinstance(requests, tuple) or not requests:
            raise ValueError("requests must be a non-empty tuple")
        if any(
            not isinstance(request, TimelineFilmstripSampleRequest)
            for request in requests
        ):
            raise TypeError("requests must contain filmstrip sample requests")
        if not callable(continuation):
            raise TypeError("continuation must be callable")

        subscriptions: list[
            TimelineFilmstripSampleSubscription | None
        ] = [None] * len(requests)
        immediate: list[
            tuple[
                Callable[[TimelineFilmstripSampleDelivery], None],
                TimelineFilmstripSampleDelivery,
            ]
        ] = []
        pending: dict[
            tuple[object, ...],
            list[TimelineFilmstripSampleSubscription],
        ] = {}
        pending_group_by_identity: dict[
            TimelineFilmstripSampleIdentity,
            tuple[object, ...],
        ] = {}
        with self._lock:
            self._ensure_open()
            for index, request in enumerate(requests):
                subscription = TimelineFilmstripSampleSubscription(
                    subscription_id=f"media-filmstrip-{uuid4().hex}",
                    request=request,
                )
                subscriptions[index] = subscription
                identity = request.identity
                # Cached pixels are never trusted on the caller's thread: a
                # cache hit becomes a bounded background verify+serve work.
                work = self._inflight.get((identity, request.proxy_mode))
                if work is not None and identity not in work.decoded:
                    # An identity already in flight is served by the same work,
                    # so a cell that was only prefetched and then became
                    # visible must promote that work instead of waiting behind
                    # its background rank (and its non-progressive phase).
                    self._promote_work_locked(work, request)
                    pending_delivery = _pending_delivery(subscription)
                    preview = work.previews.get(identity)
                    if request.progressive and preview is not None:
                        pending_delivery = _delivery(
                            subscription, MediaSampleLifecycle.PENDING,
                            _result(request, MediaSampleState.LOADING,
                                    artifact=preview),
                        )
                        immediate.append((continuation, pending_delivery))
                    subscriber = _Subscriber(
                        subscription,
                        continuation,
                        pending_delivery,
                    )
                    work.subscribers[subscription.subscription_id] = subscriber
                    self._subscribers[subscription.subscription_id] = (
                        work,
                        subscriber,
                    )
                    continue
                mode_key = (identity, request.proxy_mode)
                group_key = pending_group_by_identity.get(mode_key)
                if group_key is None:
                    group_key = (
                        _group_key(identity),
                        request.priority,
                        request.proxy_mode,
                    )
                    # A prefetch work must never share a decoder run with the
                    # viewport the user is actually looking at.
                    if request.priority is (
                        TimelineFilmstripSamplePriority.PREFETCH
                    ):
                        group_key = (*group_key, "prefetch")
                    pending_group_by_identity[mode_key] = group_key
                pending.setdefault(group_key, []).append(subscription)
            for grouped in pending.values():
                if len(self._works) >= self._max_pending_works:
                    # Hard submission bound: refuse the whole group as a
                    # retryable capacity backpressure, not a media failure.
                    for subscription in grouped:
                        immediate.append(
                            (
                                continuation,
                                _delivery(
                                    subscription,
                                    MediaSampleLifecycle.FAILED,
                                    _result(
                                        subscription.request,
                                        MediaSampleState.UNSUPPORTED,
                                        failure_code=_QUEUE_FULL_FAILURE_CODE,
                                    ),
                                ),
                            )
                        )
                    continue
                first = grouped[0]
                source = first.request.identity.source
                # One decoder serves this work sequentially, so plan the
                # identities in source order: forward decoding then continues
                # the open run instead of seeking back per sample.
                identities = tuple(
                    sorted(
                        dict.fromkeys(
                            item.request.identity for item in grouped
                        ),
                        key=lambda identity: (
                            identity.source_presentation_time.to_fraction()
                        ),
                    )
                )
                work = _Work(
                    token=f"media-filmstrip-work-{uuid4().hex}",
                    source=source,
                    identities=identities,
                    cancel_event=Event(),
                    subscribers={},
                    decoded=set(),
                    priority=first.request.priority,
                    progressive=any(
                        item.request.progressive for item in grouped
                    ),
                    prefetch=(
                        first.request.priority
                        is TimelineFilmstripSamplePriority.PREFETCH
                    ),
                    proxy_mode=first.request.proxy_mode,
                )
                self._works[work.token] = work
                for subscription in grouped:
                    subscriber = _Subscriber(
                        subscription,
                        continuation,
                        _pending_delivery(subscription),
                    )
                    work.subscribers[subscription.subscription_id] = subscriber
                    self._subscribers[subscription.subscription_id] = (
                        work,
                        subscriber,
                    )
                    self._inflight[
                        (
                            subscription.request.identity,
                            subscription.request.proxy_mode,
                        )
                    ] = work
                self._submit_locked(work)
        for callback, delivery in immediate:
            _invoke_callback(callback, delivery)
        resolved = tuple(
            subscription
            for subscription in subscriptions
            if subscription is not None
        )
        if len(resolved) != len(requests):
            raise RuntimeError("filmstrip subscription ordering is inconsistent")
        return resolved

    def _cached_revision_is_current(
        self,
        identity: TimelineFilmstripSampleIdentity,
        decode_source: TimelineFilmstripDecodeBinding,
    ) -> bool:
        """Re-validate cached pixels against the current file revision.

        This always runs on a bounded worker, never on the caller's thread. A
        proxy-bound cache entry is only trusted while the derived payload still
        has the stat identity and stream facts of its verified binding, so a
        deleted, replaced or re-generated proxy is a natural miss.
        """

        decode_file = decode_source.decode_file
        try:
            if decode_file is None:
                stat_result = _stat_regular_file(
                    _path_from_target(identity.target)
                )
                _ensure_revision(identity.revision_signature, stat_result)
                return True
            _ensure_decode_file_current(decode_file)
        except Exception:
            return False
        return True

    def _promote_work_locked(
        self,
        work: _Work,
        request: TimelineFilmstripSampleRequest,
    ) -> None:
        """Raise an in-flight work to the rank and phase of a new subscriber.

        Prefetch work is planned ahead of the scroll, so the cells it holds
        become visible as soon as the user actually scrolls into them. Serving
        those cells from the background rank would keep them blank for as long
        as a refinement lasts, and a non-progressive work would never deliver a
        temporary image at all. Promotion is acceptance-neutral: subscribers,
        identities, cache keys and cancellation are unchanged; only the
        scheduling rank, the background gate and the temporary-image phase
        follow the more interactive subscriber.
        """

        if self._closed or work.cancel_event.is_set():
            return
        if self._works.get(work.token) is not work:
            return
        if request.progressive and not work.progressive:
            work.progressive = True
            work.preview_complete = False
        if request.priority < work.priority:
            if work.token not in self._running:
                for queue in self._waiting.values():
                    if work in queue:
                        queue.remove(work)
                        break
                self._waiting[request.priority].append(work)
            work.priority = request.priority
        if work.priority is not TimelineFilmstripSamplePriority.PREFETCH:
            # A promoted viewport cell is foreground work: it no longer defers
            # to an interactive decode lease and no longer shares the prefetch
            # decode run.
            work.prefetch = False

    def _submit_locked(self, work: _Work) -> None:
        """Submit at most ``max_workers`` callables to the executor."""

        if len(self._running) >= self._max_workers:
            self._waiting[work.priority].append(work)
            return
        self._start_locked(work)

    def _start_locked(self, work: _Work) -> None:
        work.future = self._executor.submit(
            self._run_work_and_finish,
            work,
        )
        self._running.add(work.token)

    def _next_waiting_locked(self) -> _Work | None:
        """Take the best-ranked queued work, FIFO inside one rank.

        Rank is ``(phase, priority)``: temporary keyframe images of any
        viewport before accurate refinement, and the current interaction before
        the rest of the viewport. A running work is never reported as
        preempted; it yields its own slot between identities when a better
        ranked work is waiting (see ``_yield_slot_locked``).
        """

        best: _Work | None = None
        best_order: tuple[int, int] | None = None
        for priority in TimelineFilmstripSamplePriority:
            for work in self._waiting[priority]:
                order = work.order
                if best_order is None or order < best_order:
                    best = work
                    best_order = order
        if best is None:
            return None
        self._waiting[best.priority].remove(best)
        return best

    def _has_better_ranked_waiting_locked(self, work: _Work) -> bool:
        """Whether a queued work outranks ``work`` and should get its slot."""

        limit = work.order
        for queue in self._waiting.values():
            for queued in queue:
                if queued.order < limit:
                    return True
        return False

    def _yield_slot_locked(self, work: _Work) -> bool:
        """Hand the execution slot to a better ranked queued work.

        A work keeps its decoded identities and subscribers; only the worker is
        released. Nothing is delivered or failed here, so a partial refinement
        can never be mistaken for a finished one.
        """

        if self._closed or work.cancel_event.is_set():
            return False
        if self._works.get(work.token) is not work:
            return False
        if not _has_undecoded(work):
            # Nothing left to decode: finishing is cheaper than a requeue.
            return False
        if not self._has_better_ranked_waiting_locked(work):
            return False
        self._running.discard(work.token)
        self._waiting[work.priority].append(work)
        self._pump_locked()
        return True

    def _pump_locked(self) -> None:
        while len(self._running) < self._max_workers:
            work = self._next_waiting_locked()
            if work is None:
                return
            self._start_locked(work)

    def observe(
        self,
        subscription: TimelineFilmstripSampleSubscription,
    ) -> TimelineFilmstripSampleDelivery | None:
        if not isinstance(subscription, TimelineFilmstripSampleSubscription):
            raise TypeError(
                "subscription must be a TimelineFilmstripSampleSubscription"
            )
        with self._lock:
            entry = self._subscribers.get(subscription.subscription_id)
            if entry is None or entry[1].subscription != subscription:
                return None
            return entry[1].pending

    def cancel(
        self,
        subscription: TimelineFilmstripSampleSubscription,
    ) -> bool:
        return self._terminate(
            subscription,
            MediaSampleLifecycle.CANCELLED,
            MediaSampleState.CANCELLED,
        )

    def mark_stale(
        self,
        subscription: TimelineFilmstripSampleSubscription,
    ) -> bool:
        return self._terminate(
            subscription,
            MediaSampleLifecycle.STALE,
            MediaSampleState.STALE,
        )

    def close_scope(self, scope: MediaObservationScope) -> int:
        """Close one observation scope's work and its warm decoders.

        A warm decoder is only useful to the scopes that sampled it. When a tab
        (scope) closes, a decoder nothing else references must go back to the
        operating system instead of staying in the count-bounded warm pool,
        where its codec thread-frame and pending/preview frames would outlive
        the tab that caused them.
        """

        if not isinstance(scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        with self._lock:
            targets = tuple(
                entry[1].subscription
                for entry in self._subscribers.values()
                if entry[1].subscription.request.scope == scope
            )
        terminated = sum(
            self._terminate(
                subscription,
                MediaSampleLifecycle.CLOSED,
                MediaSampleState.CLOSED,
            )
            for subscription in targets
        )
        self._release_decoders_unless(
            lambda remaining: {
                value for value in remaining if value != scope
            }
        )
        return terminated

    def close_tab(self, tab_id: str) -> None:
        """Release every warm decoder recorded for one closed project tab.

        The Timeline consumer knows its tab identity, not necessarily the last
        observation scope it used, so a closed tab is matched on ``tab_id``.
        A tab identity is never reused, so this cannot release a decoder that a
        still-open tab samples.
        """

        if not isinstance(tab_id, str) or not tab_id:
            raise ValueError("tab_id must be a non-empty string")
        self._release_decoders_unless(
            lambda remaining: {
                value for value in remaining if value.tab_id != tab_id
            }
        )

    def _release_decoders_unless(
        self,
        keep: Callable[
            [frozenset[MediaObservationScope]],
            set[MediaObservationScope],
        ],
    ) -> None:
        """Keep only warm decoders whose remaining scopes satisfy ``keep``."""

        released: list[VideoSampleDecoder] = []
        with self._lock:
            for source, scopes in tuple(self._idle_decoder_scopes.items()):
                remaining = keep(frozenset(scopes))
                if remaining:
                    self._idle_decoder_scopes[source] = set(remaining)
                    continue
                del self._idle_decoder_scopes[source]
                decoder = self._idle_decoders.pop(source, None)
                if decoder is not None:
                    released.append(decoder)
        for decoder in released:
            decoder.close()

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()
            self._cache_groups.clear()
            self._cache_bytes = 0

    def close(self) -> None:
        with self._lock:
            targets = tuple(
                entry[1].subscription
                for entry in self._subscribers.values()
            )
        for subscription in targets:
            self._terminate(
                subscription,
                MediaSampleLifecycle.CLOSED,
                MediaSampleState.CLOSED,
            )
        with self._lock:
            if self._closed:
                return
            self._closed = True
            for work in tuple(self._works.values()):
                work.cancel_event.set()
                if work.future is not None:
                    work.future.cancel()
            self._works.clear()
            self._inflight.clear()
            self._waiting.clear()
            self._running.clear()
            self._capacity_listeners.clear()
            self._subscribers.clear()
            self._cache.clear()
            self._cache_groups.clear()
            self._cache_bytes = 0
            idle_decoders = tuple(self._idle_decoders.values())
            self._idle_decoders.clear()
            self._idle_decoder_scopes.clear()
            self._executor.shutdown(wait=False, cancel_futures=True)
        for decoder in idle_decoders:
            decoder.close()

    def _run_work_and_finish(self, work: _Work) -> None:
        decoder: VideoSampleDecoder | None = None
        decoder_is_reusable = False
        # The observation scopes that asked for these pixels are captured before
        # the run: a subscriber that leaves mid-run must still be recorded, or
        # the warm decoder would be attributed to nobody and released early.
        work_scopes = _work_scopes(work)
        failure_code: str | None = None
        yielded = False
        proxy_failed = False
        preview_phase = work.progressive and not work.preview_complete
        decode_source = self._resolve_decode_source(work)
        source = _source_for_decode_source(work.source, decode_source)
        try:
            if preview_phase:
                # Fill still-missing cells from nearby accurate cached samples
                # before spending the decoder: a scroll or zoom then keeps
                # pictures on screen instead of blank cells, and the cells that
                # already own a temporary image do not decode a sync picture
                # again below.
                for callback, delivery in self._deliver_neighbour_previews(
                    work
                ):
                    _invoke_callback(callback, delivery)
            for identity in work.identities:
                if work.cancel_event.is_set():
                    break
                if identity in work.decoded:
                    # Resumed after yielding: this cell is already published.
                    continue
                if not _wants(work, identity):
                    # Every subscriber for this cell left the plan. Its
                    # cancellation must stop the decode here instead of using
                    # a worker on pixels no consumer can draw.
                    continue
                if preview_phase and identity in work.previews:
                    # A neighbouring cached image (or an earlier temporary
                    # image of this cell) is already on screen; the exact
                    # refinement below owns the remaining work.
                    continue
                served = self._serve_cached_sample(
                    work, identity, decode_source
                )
                if served is not None:
                    for callback, delivery in served:
                        _invoke_callback(callback, delivery)
                    continue
                if decoder is None:
                    try:
                        decoder = self._acquire_decoder(
                            source,
                            work.cancel_event,
                        )
                    except Exception:
                        # A verified proxy that cannot even be opened (deleted,
                        # replaced or undecodable between resolution and use)
                        # falls back to the original media instead of leaving
                        # the strip blank. Nothing was published from it, and
                        # the retry is a fresh work with a fresh binding.
                        if decode_source.is_proxy:
                            proxy_failed = True
                            break
                        raise
                # The accepted viewport is what the user is looking at, so its
                # decode step holds the interactive priority for as long as it
                # runs; a neighbouring-viewport prefetch is background work and
                # defers to any interactive decode already in flight.
                if work.prefetch:
                    # A neighbouring-viewport prefetch is background work: it
                    # yields to an interactive decode and stays parked while a
                    # Preview interaction pauses background decode. Visible
                    # cells the user is looking at never pass through here, so
                    # a paused verification scan cannot freeze the Timeline.
                    wait_for_background_decode_turn(
                        cancel_event=work.cancel_event
                    )
                try:
                    with interactive_decode_priority(
                        "timeline_filmstrip_prefetch"
                        if work.prefetch
                        else "timeline_filmstrip_visible"
                    ):
                        if preview_phase:
                            sample = decoder.decode_keyframe_preview(
                                identity.source_presentation_time
                            )
                        else:
                            sample = decoder.decode_at(
                                identity.source_presentation_time
                            )
                except (SampleDecodeCancelled, CancelledError):
                    break
                except MediaError as error:
                    if preview_phase:
                        # An unavailable sync picture does not decide whether
                        # accurate decoding can succeed. No pixels are invented.
                        continue
                    if decode_source.is_proxy:
                        proxy_failed = True
                        break
                    failure_code = error.code
                    break
                except Exception:
                    if preview_phase:
                        continue
                    if decode_source.is_proxy:
                        proxy_failed = True
                        break
                    failure_code = "media_decode_failed"
                    break
                try:
                    # Validate the media revision again before publishing this
                    # sample so a file that changed during decode can never be
                    # delivered as current evidence. For a proxy this re-proves
                    # the derived payload's stat identity.
                    decoder.ensure_revision_current()
                    artifact = self._build_artifact(
                        identity, sample, decoder, decode_source
                    )
                    if preview_phase:
                        artifact = replace(
                            artifact,
                            quality=(
                                TimelineFilmstripSampleQuality
                                .KEYFRAME_PREVIEW
                            ),
                        )
                except MediaError as error:
                    if decode_source.is_proxy and not preview_phase:
                        proxy_failed = True
                        break
                    failure_code = error.code
                    break
                if not preview_phase:
                    # Accurate pixels are the only ones written to the derived
                    # disk cache; a temporary image never impersonates them.
                    self._write_disk_cached(artifact)
                record = self._record_sample
                if preview_phase:
                    record = self._record_preview
                for callback, delivery in record(
                    work, identity, artifact
                ):
                    _invoke_callback(callback, delivery)
                # Refinement of a wide viewport is many long-GOP decodes. Hand
                # the worker over as soon as a newer viewport owes temporary
                # images instead of holding it for the whole group.
                with self._lock:
                    if self._yield_slot_locked(work):
                        yielded = True
                        break
            decoder_is_reusable = failure_code is None and not proxy_failed
        except MediaError as error:
            failure_code = error.code
        except (SampleDecodeCancelled, CancelledError):
            # A cancellation can interrupt the frame selection run, so the
            # decoder is closed instead of reused: the next work must start from
            # a proven seek rather than inherit a partial run. This costs one
            # container open and keeps the exact-frame invariant intact.
            pass
        except Exception:
            # Never leave subscribers hanging on an unexpected failure: report
            # it as a typed decode failure so the cell shows its honest state
            # instead of staying pending forever.
            failure_code = "media_decode_failed"
        finally:
            if decoder is not None:
                # A work that was cancelled or went stale (tab close, viewport
                # revoke) must not refill the warm pool: its scope may already
                # be closed, and a decoder kept warm then would outlive the tab
                # that caused it with no consumer left to release it.
                self._release_decoder(
                    source,
                    decoder,
                    reusable=(
                        decoder_is_reusable and not work.cancel_event.is_set()
                    ),
                    scopes=work_scopes,
                )
            rescheduled = yielded
            if (
                proxy_failed and not yielded
                and not work.cancel_event.is_set()
            ):
                rescheduled = self._retry_without_proxy(work)
            if (
                not rescheduled and not yielded and preview_phase
                and failure_code is None and not work.cancel_event.is_set()
            ):
                with self._lock:
                    if (
                        self._works.get(work.token) is work and not self._closed
                        and not work.cancel_event.is_set() and work.subscribers
                        and _has_undecoded(work)
                    ):
                        work.preview_complete = True
                        self._running.discard(work.token)
                        self._waiting[work.priority].append(work)
                        self._pump_locked()
                        rescheduled = True
            if not rescheduled:
                for callback, delivery in self._finish_work(work, failure_code):
                    _invoke_callback(callback, delivery)

    def _resolve_decode_source(
        self,
        work: _Work,
    ) -> TimelineFilmstripDecodeBinding:
        """Resolve this work's decode binding once, before any pixel exists.

        Runs on the work's own worker thread: checking a proxy payload checksum
        is real file I/O, so it must never run on the consumer's thread. Every
        failure (no port, unusable proxy, incompatible facts, an unavailable
        path, a proxy that already failed inside this work) resolves to the
        original Asset path with a typed provenance record, so a cell is never
        left waiting for a proxy that cannot serve it.
        """

        identity = work.identities[0]
        latest = max(
            (
                item.source_presentation_time
                for item in work.identities
            ),
            default=identity.source_presentation_time,
        )
        binding: TimelineFilmstripDecodeBinding | None = None
        port = self._decode_source_port
        if port is not None and not work.proxy_disabled:
            try:
                binding = port.resolve_filmstrip_decode_source(
                    identity,
                    original_path=_path_from_target(identity.target),
                    latest_source_time=latest,
                    proxy_mode=work.proxy_mode,
                )
            except Exception:
                binding = None
        if binding is not None and not isinstance(
            binding, TimelineFilmstripDecodeBinding
        ):
            binding = None
        if work.proxy_disabled:
            binding = None
            reason = FILMSTRIP_PROXY_DECODE_FAILED_REASON
        else:
            reason = None if binding is None else binding.fallback_reason
        if binding is not None and not _binding_matches_identity(
            binding, identity
        ):
            # A binding for another stream, another derived raster or an
            # unlabelled derived file can never describe these pixels.
            binding = None
        if binding is None:
            binding = TimelineFilmstripDecodeBinding.original(
                identity, fallback_reason=reason
            )
        work.decode_source = binding
        if not binding.is_proxy and binding.fallback_reason is not None:
            with self._lock:
                self._proxy_fallback_count += 1
        return binding

    def _retry_without_proxy(self, work: _Work) -> bool:
        """Re-run this work's remaining cells from the original media.

        The proxy is only retried when it produced nothing at all, and only
        once: the follow-up run resolves a fresh binding with the proxy
        disabled, so a broken derived file can never make the Timeline blank
        and can never alternate between two sources inside one decode run.
        """

        with self._lock:
            if work.decode_source is not None and work.decode_source.is_proxy:
                self._proxy_decode_failure_count += 1
            work.proxy_disabled = True
            work.decode_source = None
            if (
                self._closed or self._works.get(work.token) is not work
                or not work.subscribers or work.cancel_event.is_set()
                or not _has_undecoded(work)
            ):
                return False
            self._running.discard(work.token)
            self._waiting[work.priority].append(work)
            self._pump_locked()
            return True

    def _record_preview(
        self, work: _Work, identity: TimelineFilmstripSampleIdentity,
        artifact: TimelineFilmstripSampleArtifact,
    ) -> list[tuple[Callable[[TimelineFilmstripSampleDelivery], None],
                    TimelineFilmstripSampleDelivery]]:
        callbacks = []
        with self._lock:
            if (
                self._closed or work.cancel_event.is_set()
                or self._works.get(work.token) is not work
            ):
                return callbacks
            work.previews[identity] = artifact
            if (
                artifact.decode_source is not None
                and artifact.decode_source.is_proxy
            ):
                self._proxy_preview_count += 1
            for subscriber in work.subscribers.values():
                request = subscriber.subscription.request
                if request.identity != identity or not request.progressive:
                    continue
                delivery = _delivery(
                    subscriber.subscription, MediaSampleLifecycle.PENDING,
                    _result(
                        request, MediaSampleState.LOADING, artifact=artifact
                    ),
                )
                subscriber.pending = delivery
                callbacks.append((subscriber.continuation, delivery))
        return callbacks

    def _acquire_decoder(
        self,
        source: VideoSampleSource,
        cancel_event: Event,
    ) -> VideoSampleDecoder:
        """Take the warm decoder for this bound stream or open a new one.

        A retained decoder is only reused after its file revision is re-proven
        on this worker thread; a stale or unreadable one is closed and replaced
        instead of failing the work. The work's own cancel event is rebound so
        reuse can never inherit an earlier work's cancellation.
        """

        with self._lock:
            decoder = self._idle_decoders.pop(source, None)
            self._idle_decoder_scopes.pop(source, None)
        if decoder is not None:
            try:
                if decoder.cancel_event is not cancel_event:
                    decoder.use_cancel_event(cancel_event)
                decoder.ensure_revision_current()
            except Exception:
                decoder.close()
                decoder = None
        if decoder is None:
            with self._lock:
                self._decoder_open_count += 1
            return VideoSampleDecoder(source, cancel_event)
        return decoder

    def _release_decoder(
        self,
        source: VideoSampleSource,
        decoder: VideoSampleDecoder,
        *,
        reusable: bool,
        scopes: frozenset[MediaObservationScope] = frozenset(),
    ) -> None:
        """Return a healthy decoder to the bounded warm pool or close it."""

        evicted: list[VideoSampleDecoder] = []
        with self._lock:
            if (
                not reusable
                or self._closed
                or self._max_idle_decoders <= 0
            ):
                keep = False
            else:
                existing = self._idle_decoders.pop(source, None)
                if existing is not None:
                    evicted.append(existing)
                self._idle_decoders[source] = decoder
                # The record describes the work that last used this decoder, so
                # closing a scope that no longer uses it cannot keep it warm.
                self._idle_decoder_scopes[source] = set(scopes)
                while len(self._idle_decoders) > self._max_idle_decoders:
                    _key, oldest = self._idle_decoders.popitem(last=False)
                    self._idle_decoder_scopes.pop(_key, None)
                    evicted.append(oldest)
                keep = True
            if not keep:
                self._idle_decoder_scopes.pop(source, None)
        if not keep:
            decoder.close()
        for stale in evicted:
            stale.close()

    def _serve_cached_sample(
        self,
        work: _Work,
        identity: TimelineFilmstripSampleIdentity,
        decode_source: TimelineFilmstripDecodeBinding,
    ) -> list[
        tuple[
            Callable[[TimelineFilmstripSampleDelivery], None],
            TimelineFilmstripSampleDelivery,
        ]
    ] | None:
        """Serve one cell from the derived caches or return ``None``.

        Memory first, then the bounded on-disk cache. Both are keyed by the
        sample identity *plus* the resolved decode provenance, so original and
        proxy pixels can never serve each other, and both are only trusted
        after the current file revision is re-proven on this worker thread, so
        a changed file can never be served from stale derived pixels. The
        returned list may be empty when the work was revoked meanwhile; that
        still means the cell is resolved and no decoder should run for it.
        """

        cache_key = TimelineFilmstripCacheKey(identity, decode_source)
        cached = self._peek_cached(cache_key)
        if cached is not None:
            if not self._cached_revision_is_current(identity, decode_source):
                self._drop_cached(cache_key)
                return None
            with self._lock:
                self._memory_cache_hit_count += 1
            return self._record_sample(work, identity, cached)
        with self._lock:
            self._cache_miss_count += 1
        if self._disk_cache is None:
            return None
        if not self._cached_revision_is_current(identity, decode_source):
            # The file changed or disappeared since it was observed: decode
            # (and fail honestly) instead of trusting a derived file.
            return None
        restored = self._read_disk_cached(cache_key)
        if restored is None:
            return None
        self._store(cache_key, restored)
        return self._record_sample(work, identity, restored)

    def _peek_cached(
        self,
        cache_key: TimelineFilmstripCacheKey,
    ) -> TimelineFilmstripSampleArtifact | None:
        with self._lock:
            return self._cache.get(cache_key)

    def _drop_cached(
        self,
        cache_key: TimelineFilmstripCacheKey,
    ) -> None:
        with self._lock:
            existing = self._cache.pop(cache_key, None)
            if existing is not None:
                self._cache_bytes -= existing.byte_size
                self._discard_group_member(cache_key)
                if self._cache_bytes < 0:
                    self._cache_bytes = 0

    def _nearby_cached_artifact(
        self,
        identity: TimelineFilmstripSampleIdentity,
        decode_source: TimelineFilmstripDecodeBinding,
        tolerance: Time,
    ) -> TimelineFilmstripSampleArtifact | None:
        """Nearest accurate cached sample of the same source group within reach.

        Only the exact same Asset/Stream/revision/presentation offset/display
        transform/display size *and* decode provenance group qualifies, so a
        temporary image can never come from another Asset, an old revision,
        another colour/display interpretation or another decode source. The
        distance is bounded by the caller's exact tolerance (one planned grid
        step), which keeps one image from being stretched over arbitrary
        distant cells.
        """

        limit = tolerance.to_fraction()
        if limit <= 0:
            return None
        target = identity.source_presentation_time.to_fraction()
        with self._lock:
            members = self._cache_groups.get(
                _neighbour_group_key(identity, decode_source)
            )
            if not members:
                return None
            best: TimelineFilmstripSampleArtifact | None = None
            best_distance: Fraction | None = None
            for candidate in members:
                if candidate.identity == identity:
                    continue
                artifact = self._cache.get(candidate)
                if (
                    artifact is None
                    or artifact.quality
                    is not TimelineFilmstripSampleQuality.ACCURATE
                ):
                    continue
                distance = abs(
                    candidate.identity.source_presentation_time.to_fraction()
                    - target
                )
                if distance > limit:
                    continue
                if best_distance is None or distance < best_distance:
                    best = artifact
                    best_distance = distance
            return best

    def _deliver_neighbour_previews(
        self,
        work: _Work,
    ) -> list[
        tuple[
            Callable[[TimelineFilmstripSampleDelivery], None],
            TimelineFilmstripSampleDelivery,
        ]
    ]:
        """Fill still-missing cells from nearby accurate cached samples.

        This is a pure cache read on the worker: no decoder is opened, so a
        scroll or zoom that reveals new cells keeps pictures on screen while
        the exact refinement is still queued. Cells that already own a
        temporary image and non-progressive subscribers are left untouched.
        """

        callbacks: list[
            tuple[
                Callable[[TimelineFilmstripSampleDelivery], None],
                TimelineFilmstripSampleDelivery,
            ]
        ] = []
        decode_source = work.decode_source
        if decode_source is None:
            return callbacks
        for identity in work.identities:
            if work.cancel_event.is_set():
                break
            if identity in work.decoded or identity in work.previews:
                continue
            tolerance = _neighbour_tolerance(work, identity)
            if tolerance is None:
                continue
            nearest = self._nearby_cached_artifact(
                identity, decode_source, tolerance
            )
            if nearest is None:
                continue
            artifact = replace(
                nearest,
                identity=identity,
                quality=TimelineFilmstripSampleQuality.NEIGHBOUR_PREVIEW,
                origin_identity=nearest.identity,
                decode_source=decode_source,
            )
            work.neighbour_previews.add(identity)
            callbacks.extend(
                self._record_preview(work, identity, artifact)
            )
        return callbacks

    def _disk_cache_key(
        self,
        cache_key: TimelineFilmstripCacheKey,
    ) -> str:
        """Derived-cache key: sample identity plus full decode provenance.

        The key therefore separates original from proxy pixels and every proxy
        revision/spec/generator from the next, so a stale derived image can
        never be served for the current decode source.
        """

        return hashlib.sha256(repr(cache_key).encode("utf-8")).hexdigest()

    def _read_disk_cached(
        self,
        cache_key: TimelineFilmstripCacheKey,
    ) -> TimelineFilmstripSampleArtifact | None:
        """Read one accurate sample from the derived disk cache (worker only)."""

        identity = cache_key.identity
        cache = self._disk_cache
        if cache is None:
            return None
        try:
            payload = cache.read(
                self._disk_cache_key(cache_key),
                width=identity.display_width_pixels,
                height=identity.display_height_pixels,
            )
        except (OSError, ValueError):
            payload = None
        if payload is None:
            return None
        (rgb_bytes, time_value, time_scale) = payload
        try:
            artifact = TimelineFilmstripSampleArtifact(
                identity=identity,
                source_presentation_time=Time(time_value, time_scale),
                width_pixels=identity.display_width_pixels,
                height_pixels=identity.display_height_pixels,
                rgb_bytes=rgb_bytes,
                decode_source=cache_key.decode_source,
            )
        except (TypeError, ValueError):
            with self._lock:
                self._disk_cache_failure_count += 1
            return None
        with self._lock:
            self._disk_cache_hit_count += 1
        return artifact

    def _write_disk_cached(
        self,
        artifact: TimelineFilmstripSampleArtifact,
    ) -> None:
        """Publish one accurate sample to the derived disk cache (worker only)."""

        cache = self._disk_cache
        if cache is None:
            return
        decode_source = artifact.decode_source
        if decode_source is None:
            # Without provenance the pixels cannot be bound to a decode
            # source, so they are never published as derived evidence.
            return
        cache_key = TimelineFilmstripCacheKey(artifact.identity, decode_source)
        with self._lock:
            if self._closed:
                return
        try:
            published = cache.write(
                self._disk_cache_key(cache_key),
                width=artifact.width_pixels,
                height=artifact.height_pixels,
                rgb_bytes=artifact.rgb_bytes,
                time_value=artifact.source_presentation_time.value,
                time_scale=artifact.source_presentation_time.timescale,
            )
        except (OSError, ValueError):
            published = False
        with self._lock:
            if published:
                self._disk_cache_write_count += 1
            else:
                self._disk_cache_failure_count += 1

    @staticmethod
    def _build_artifact(
        identity: TimelineFilmstripSampleIdentity,
        sample: DecodedVideoSample,
        decoder: VideoSampleDecoder,
        decode_source: TimelineFilmstripDecodeBinding,
    ) -> TimelineFilmstripSampleArtifact:
        resized, width, height = resize_rgb_to_cover(
            sample.rgb_bytes,
            sample.width_pixels,
            sample.height_pixels,
            decoder.pixel_aspect_ratio,
            identity.display_transform,
            identity.display_width_pixels,
            identity.display_height_pixels,
            decoder.cancel_event,
        )
        return TimelineFilmstripSampleArtifact(
            identity=identity,
            source_presentation_time=sample.source_presentation_time,
            width_pixels=width,
            height_pixels=height,
            rgb_bytes=resized,
            decode_source=decode_source,
        )

    def _record_sample(
        self,
        work: _Work,
        identity: TimelineFilmstripSampleIdentity,
        artifact: TimelineFilmstripSampleArtifact,
    ) -> list[
        tuple[
            Callable[[TimelineFilmstripSampleDelivery], None],
            TimelineFilmstripSampleDelivery,
        ]
    ]:
        callbacks = []
        with self._lock:
            if (
                self._closed or identity in work.decoded
                or work.cancel_event.is_set()
                or self._works.get(work.token) is not work
            ):
                return callbacks
            work.decoded.add(identity)
            work.previews.pop(identity, None)
            decode_source = artifact.decode_source
            if decode_source is not None:
                self._store(
                    TimelineFilmstripCacheKey(identity, decode_source),
                    artifact,
                )
                if decode_source.is_proxy:
                    self._proxy_sample_count += 1
                else:
                    self._original_sample_count += 1
            for subscription_id, subscriber in tuple(
                work.subscribers.items()
            ):
                if subscriber.subscription.request.identity != identity:
                    continue
                work.subscribers.pop(subscription_id, None)
                self._subscribers.pop(subscription_id, None)
                callbacks.append(
                    (
                        subscriber.continuation,
                        _delivery(
                            subscriber.subscription,
                            MediaSampleLifecycle.READY,
                            _result(
                                subscriber.subscription.request,
                                MediaSampleState.READY,
                                artifact=artifact,
                            ),
                        ),
                    )
                )
        return callbacks

    def _finish_work(
        self,
        work: _Work,
        failure_code: str | None,
    ) -> list[
        tuple[
            Callable[[TimelineFilmstripSampleDelivery], None],
            TimelineFilmstripSampleDelivery,
        ]
    ]:
        callbacks = []
        with self._lock:
            released = self._drop_work_locked(work, finishing=True)
            for subscription_id, subscriber in tuple(
                work.subscribers.items()
            ):
                work.subscribers.pop(subscription_id, None)
                self._subscribers.pop(subscription_id, None)
                if failure_code is None:
                    if work.cancel_event.is_set():
                        lifecycle = MediaSampleLifecycle.CANCELLED
                        state = MediaSampleState.CANCELLED
                    else:
                        lifecycle = MediaSampleLifecycle.FAILED
                        state = MediaSampleState.DECODE_FAILURE
                else:
                    lifecycle = MediaSampleLifecycle.FAILED
                    state = state_for_media_error(failure_code)
                callbacks.append(
                    (
                        subscriber.continuation,
                        _delivery(
                            subscriber.subscription,
                            lifecycle,
                            _result(
                                subscriber.subscription.request,
                                state,
                                failure_code=failure_code,
                            ),
                        ),
                    )
                )
        if released:
            self._notify_capacity()
        return callbacks

    def _store(
        self,
        cache_key: TimelineFilmstripCacheKey,
        artifact: TimelineFilmstripSampleArtifact,
    ) -> None:
        existing = self._cache.pop(cache_key, None)
        if existing is not None:
            self._cache_bytes -= existing.byte_size
            self._discard_group_member(cache_key)
        self._cache[cache_key] = artifact
        self._cache_groups.setdefault(
            _neighbour_group_key(
                cache_key.identity, cache_key.decode_source
            ),
            set(),
        ).add(cache_key)
        self._cache_bytes += artifact.byte_size
        while (
            len(self._cache) > self._max_cache_entries
            or self._cache_bytes > self._max_cache_bytes
        ):
            evicted_key, evicted = self._cache.popitem(last=False)
            self._cache_eviction_count += 1
            self._cache_bytes -= evicted.byte_size
            self._discard_group_member(evicted_key)
        if self._cache_bytes < 0:
            self._cache_bytes = 0

    def _discard_group_member(
        self,
        cache_key: TimelineFilmstripCacheKey,
    ) -> None:
        """Drop one key from the neighbour index (caller holds the lock)."""

        key = _neighbour_group_key(
            cache_key.identity, cache_key.decode_source
        )
        members = self._cache_groups.get(key)
        if members is None:
            return
        members.discard(cache_key)
        if not members:
            self._cache_groups.pop(key, None)

    def _drop_work_locked(self, work: _Work, *, finishing: bool = False) -> bool:
        """Revoke acceptance and release the execution slot honestly.

        Acceptance (owner index, inflight lookup) is always revoked now. A work
        that has already been handed to the executor keeps its physical slot
        until its wrapper actually runs and reaches ``_finish_work``; this is
        why the slot is never reclaimed via ``Future.cancel()``. Only a work
        still held in the owner's own wait deque is removed synchronously.

        Returns ``True`` only when capacity was actually released, so callers
        do not emit spurious capacity notifications on a mere revocation.
        """

        self._works.pop(work.token, None)
        for identity in work.identities:
            key = (identity, work.proxy_mode)
            if self._inflight.get(key) is work:
                self._inflight.pop(key, None)
        if work.token in self._running:
            if not finishing:
                # Already submitted: its executor queue object is only removed
                # when a worker pops it. Keep the slot (and the cancel flag
                # that revokes acceptance) so no new callable is queued behind
                # it; the wrapper releases the slot after it exits.
                return False
            self._running.discard(work.token)
            self._pump_locked()
            return True
        for queue in self._waiting.values():
            for index, queued in enumerate(queue):
                if queued is work:
                    del queue[index]
                    return True
        return False

    def add_capacity_listener(
        self,
        listener: Callable[[], None],
    ) -> str:
        """Register a lifecycle-scoped capacity notification callback.

        The callback may be invoked from any owner thread whenever a work or
        execution slot frees, letting a consumer wake still-valid requests
        without user interaction.
        """

        if not callable(listener):
            raise TypeError("listener must be callable")
        token = f"media-filmstrip-listener-{uuid4().hex}"
        with self._lock:
            self._ensure_open()
            self._capacity_listeners[token] = listener
        return token

    def remove_capacity_listener(self, token: str) -> bool:
        with self._lock:
            return self._capacity_listeners.pop(token, None) is not None

    def _notify_capacity(self) -> None:
        with self._lock:
            listeners = tuple(self._capacity_listeners.values())
        for listener in listeners:
            try:
                listener()
            except Exception:
                continue

    def _terminate(
        self,
        subscription: TimelineFilmstripSampleSubscription,
        lifecycle: MediaSampleLifecycle,
        state: MediaSampleState,
    ) -> bool:
        if not isinstance(subscription, TimelineFilmstripSampleSubscription):
            raise TypeError(
                "subscription must be a TimelineFilmstripSampleSubscription"
            )
        with self._lock:
            entry = self._subscribers.pop(
                subscription.subscription_id,
                None,
            )
            if entry is None or entry[1].subscription != subscription:
                return False
            work, subscriber = entry
            self._cancelled_subscription_count += 1
            work.subscribers.pop(subscription.subscription_id, None)
            released = False
            if not work.subscribers:
                work.cancel_event.set()
                # Revoke acceptance immediately. A work still in the owner's
                # wait deque is removed synchronously; one already submitted
                # to the executor keeps its slot and releases it when the
                # wrapper actually runs and reaches _finish_work.
                released = self._drop_work_locked(work)
        if released:
            self._notify_capacity()
        _invoke_callback(
            subscriber.continuation,
            _delivery(
                subscription,
                lifecycle,
                _result(subscription.request, state),
            ),
        )
        return True

    def prefetch_identity_count(self) -> int:
        """Works currently held only for neighbouring-viewport prefetch."""

        with self._lock:
            return sum(
                1 for work in self._works.values() if work.prefetch
            )

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("timeline filmstrip owner is closed")


def _wants(work: _Work, identity: TimelineFilmstripSampleIdentity) -> bool:
    """Whether any remaining subscriber of ``work`` still wants this cell."""

    return any(
        subscriber.subscription.request.identity == identity
        for subscriber in work.subscribers.values()
    )


def _work_scopes(work: _Work) -> frozenset[MediaObservationScope]:
    """Observation scopes that asked for this work's pixels."""

    return frozenset(
        subscriber.subscription.request.scope
        for subscriber in work.subscribers.values()
    )


def _has_undecoded(work: _Work) -> bool:
    """Whether ``work`` still owes pixels for at least one wanted cell."""

    return any(
        identity not in work.decoded and _wants(work, identity)
        for identity in work.identities
    )


def _group_key(
    identity: TimelineFilmstripSampleIdentity,
) -> tuple[object, ...]:
    """Source group one decode run may serve in one work.

    Everything that decides the resolved decode source and the derived raster
    is part of the group, so one work can never mix two provenance records or
    two display sizes: Asset identity, bound stream, file revision, the facts a
    proxy is verified against, presentation mapping, display transform and the
    planned cell size.
    """

    return (
        identity.asset_id,
        identity.target,
        identity.binding,
        identity.revision_signature,
        identity.stream_facts,
        identity.presentation_offset,
        identity.display_transform,
        identity.display_width_pixels,
        identity.display_height_pixels,
    )


def _neighbour_group_key(
    identity: TimelineFilmstripSampleIdentity,
    decode_source: TimelineFilmstripDecodeBinding,
) -> tuple[object, ...]:
    """Source group a temporary neighbour image may be borrowed from.

    It is the decode/group key plus the exact file revision, the resolved decode
    provenance and the sample implementation revision: pixels of another Asset,
    another revision, another colour/display interpretation, another decode
    source or an incompatible raster size never qualify.
    """

    return (
        *_group_key(identity),
        identity.media_revision,
        identity.implementation_revision,
        _decode_source_key(decode_source),
    )


def _binding_matches_identity(
    binding: TimelineFilmstripDecodeBinding,
    identity: TimelineFilmstripSampleIdentity,
) -> bool:
    """Whether a resolved binding can describe this exact sample request."""

    if binding.stream_binding != identity.binding:
        return False
    if (
        binding.derived_width_pixels,
        binding.derived_height_pixels,
    ) != (
        identity.display_width_pixels,
        identity.display_height_pixels,
    ):
        return False
    decode_file = binding.decode_file
    return decode_file is None or decode_file.kind == FILMSTRIP_DECODE_SOURCE_PROXY


def _decode_source_key(
    decode_source: TimelineFilmstripDecodeBinding,
) -> tuple[object, ...]:
    """Everything that makes two decode sources physically different."""

    return (
        decode_source.kind,
        decode_source.source_identity,
        decode_source.original_media_revision,
        decode_source.proxy_revision,
        (
            None
            if decode_source.proxy_spec is None
            else decode_source.proxy_spec.identity
        ),
        decode_source.generator_version,
        decode_source.raster_scale,
        decode_source.derived_width_pixels,
        decode_source.derived_height_pixels,
        decode_source.fallback_reason,
        (
            None
            if decode_source.decode_file is None
            else (
                str(decode_source.decode_file.path),
                decode_source.decode_file.byte_size,
                decode_source.decode_file.modified_time_ns,
            )
        ),
    )


def _source_for_decode_source(
    source: VideoSampleSource,
    decode_source: TimelineFilmstripDecodeBinding,
) -> VideoSampleSource:
    """The physical source this work decodes from (original or verified proxy).

    The original Asset target and its accepted revision baseline stay the
    engineering identity of the media; only the file the decoder opens changes.
    """

    if decode_source.decode_file is None:
        return source
    return replace(source, decode_file=decode_source.decode_file)


def _ensure_decode_file_current(decode_file: SampleDecodeFile) -> None:
    """Re-prove that a verified derived payload still has its stat identity."""

    stat_result = _stat_regular_file(decode_file.path)
    if (
        stat_result.st_size != decode_file.byte_size
        or stat_result.st_mtime_ns != decode_file.modified_time_ns
    ):
        raise _media_error(
            "media_revision_changed",
            "Derived decode file differs from the verified binding",
        )


def _neighbour_tolerance(
    work: _Work,
    identity: TimelineFilmstripSampleIdentity,
) -> Time | None:
    """Largest neighbour distance any subscriber of this cell allows."""

    tolerance: Time | None = None
    for subscriber in work.subscribers.values():
        request = subscriber.subscription.request
        if request.identity != identity or not request.progressive:
            continue
        candidate = request.nearby_source_tolerance
        if candidate is None:
            continue
        if tolerance is None or candidate > tolerance:
            tolerance = candidate
    return tolerance


def _require_neighbour_origin(
    artifact: TimelineFilmstripSampleArtifact,
) -> None:
    """Validate that a neighbour temporary image stays traceable and honest."""

    origin = artifact.origin_identity
    if not isinstance(origin, TimelineFilmstripSampleIdentity):
        raise ValueError("neighbour preview requires an origin identity")
    if origin == artifact.identity:
        raise ValueError("neighbour preview requires a different sample")
    if (
        origin.display_width_pixels,
        origin.display_height_pixels,
    ) != (artifact.width_pixels, artifact.height_pixels):
        raise ValueError("neighbour preview must keep the display size")
    if artifact.source_presentation_time > origin.source_presentation_time:
        # The borrowed pixels always come from the origin sample's own decoded
        # frame, which covers (and so never exceeds) its requested time.
        raise ValueError(
            "neighbour preview must record the origin frame time"
        )
    if artifact.decode_source is None:
        raise ValueError("neighbour preview requires decode provenance")
    if _neighbour_group_key(origin, artifact.decode_source) != (
        _neighbour_group_key(artifact.identity, artifact.decode_source)
    ):
        raise ValueError(
            "neighbour preview must share the sample source group"
        )


def _result(
    request: TimelineFilmstripSampleRequest,
    state: MediaSampleState,
    *,
    artifact: TimelineFilmstripSampleArtifact | None = None,
    failure_code: str | None = None,
) -> TimelineFilmstripSampleResult:
    return TimelineFilmstripSampleResult(
        request=request,
        state=state,
        artifact=artifact,
        failure_code=failure_code,
    )


def _delivery(
    subscription: TimelineFilmstripSampleSubscription,
    lifecycle: MediaSampleLifecycle,
    result: TimelineFilmstripSampleResult,
) -> TimelineFilmstripSampleDelivery:
    return TimelineFilmstripSampleDelivery(
        subscription_id=subscription.subscription_id,
        request=subscription.request,
        lifecycle=lifecycle,
        result=result,
    )


def _pending_delivery(
    subscription: TimelineFilmstripSampleSubscription,
) -> TimelineFilmstripSampleDelivery:
    return _delivery(
        subscription,
        MediaSampleLifecycle.PENDING,
        _result(subscription.request, MediaSampleState.LOADING),
    )


def _invoke_callback(
    callback: Callable[[TimelineFilmstripSampleDelivery], None],
    delivery: TimelineFilmstripSampleDelivery,
) -> None:
    try:
        callback(delivery)
    except Exception:
        return


def _require_identity(value: object, name: str) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")


def _require_revision(value: object, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


def _require_positive_revision(value: object, name: str) -> None:
    _require_revision(value, name)
    if value == 0:
        raise ValueError(f"{name} must be positive")


def _require_positive_pixels(value: object, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")


def _require_display_size(value: object, name: str) -> None:
    _require_positive_pixels(value, name)
    if value > 4_096:
        raise ValueError(f"{name} must not exceed 4096")


__all__ = [
    "FILMSTRIP_DECODE_SOURCE_ORIGINAL",
    "FILMSTRIP_DECODE_SOURCE_PROXY",
    "FILMSTRIP_PROXY_DECODE_FAILED_REASON",
    "TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION",
    "TimelineFilmstripCacheKey",
    "TimelineFilmstripDecodeBinding",
    "TimelineFilmstripDecodeSourceKind",
    "TimelineFilmstripDecodeSourcePort",
    "TimelineFilmstripOwner",
    "TimelineFilmstripSampleArtifact",
    "TimelineFilmstripSampleDelivery",
    "TimelineFilmstripSampleIdentity",
    "TimelineFilmstripSamplePriority",
    "TimelineFilmstripSampleQuality",
    "TimelineFilmstripSampleRequest",
    "TimelineFilmstripSampleResult",
    "TimelineFilmstripSampleSubscription",
    "TimelineFilmstripStreamFacts",
    "default_timeline_filmstrip_cache_root",
]
