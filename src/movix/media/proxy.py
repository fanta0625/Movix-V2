"""Runtime proxy media for heavy sources (4K and above).

Owner: ``movix.media``. A proxy is a derived, deletable, *runtime* artefact: it
lets Preview, Timeline thumbnails and background analysis decode a small,
editing-friendly file instead of a long-GOP 4K original. It is never a Project
fact:

* the original Asset remains the only engineering media identity; no proxy path,
  state or parameter ever enters the Project, history, dirty, revision or
  recovery state, and this module has no Project dependency at all;
* Export always reads the original media with the full-quality path, so a
  proxy can never change exported pixels, timing or colour;
* every proxy is bound to the original media revision **and** the generator
  version and parameters that produced it; when the original changes, the proxy
  becomes invalid immediately and is never used to stand in for the new file;
* a proxy is only ever *usable* after its own file was probed again and the
  resulting facts were proven equivalent to the original media. A proxy whose
  metadata is missing, truncated, checksum-mismatched or fact-incompatible is a
  typed state and can never supply "wrong but plausible" pixels;
* generation failure keeps the original path in use. A failed or missing proxy
  is a typed state, never a silent fallback to a second production route;
* the cache directory has an explicit byte quota with least-recently-used
  eviction, and deleting it only costs re-generation.

The encoder is an injected, cancellable callable (see
:func:`generate_proxy_media`), so this module never blocks a UI thread and never
runs two decoders for one preview.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
from threading import Event, RLock
from uuid import uuid4

from .probe import (
    CadenceProbeMode,
    MediaProbe,
    ProbedVideoStream,
    probe_local_media,
)

PROXY_GENERATOR_VERSION = 3
"""Implementation version of the proxy generator and its parameters.

Any change to the encode ladder, container, decoder or filter graph must bump
this, which invalidates every proxy produced by the older implementation.
Version 2 replaced the fixed ``720p`` target height with the bounded output
raster rule (:func:`plan_proxy_spec`), so version 1 proxies are not reusable.
"""

PROXY_MAX_GOP_FRAMES = 15
"""Longest GOP a proxy may contain: seeking must stay editing-friendly."""

PROXY_CODEC = "h264"
DEFAULT_PROXY_QUOTA_BYTES = 8 * 1024 * 1024 * 1024
PROXY_FRAME_COUNT_TOLERANCE = 1
"""Largest accepted tail difference between original and proxy frame counts."""

_PROXY_SUFFIX = ".proxy.mp4"
_METADATA_SUFFIX = ".proxy.json"
_TEMPORARY_SUFFIX = ".tmp"
PROXY_METADATA_VERSION = 3

PROXY_RASTER_ALIGNMENT = 2
"""Encoded proxy dimensions must be a multiple of this (4:2:0 alignment)."""

_ORIGINAL_COLOR_CODEC_VALUES = {
    # The colour vocabulary this codebase's PyAV boundary actually recognizes
    # (``movix.media._pyav`` classifies only these tokens; anything else stays
    # an opaque ``code_<n>`` token). A proxy must carry the original's
    # interpretation, so the same tokens are written onto the encoded stream
    # instead of leaving the proxy untagged.
    "primaries": {"bt709": 1},
    "transfer": {"bt709": 1},
    "matrix": {"bt709": 1},
    "range": {"limited": 1, "full": 2},
}

PROXY_SOURCE_RASTER_INVALID = "proxy_source_raster_invalid"
PROXY_OUTPUT_RASTER_TOO_SMALL = "proxy_output_raster_too_small"


class ProxyState(str, Enum):
    """Closed lifecycle of one runtime proxy."""

    UNAVAILABLE = "unavailable"
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"
    STALE = "stale"


class ProxyGenerationError(RuntimeError):
    """Typed failure of one proxy generation run.

    The message is the stable failure token, so callers record it as the typed
    ``failed`` state instead of inventing a second product route. A cancelled
    run is reported with :data:`PROXY_GENERATION_CANCELLED`.
    """

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail or code


PROXY_GENERATION_CANCELLED = "proxy_generation_cancelled"
PROXY_GENERATION_ENCODE_FAILED = "proxy_generation_encode_failed"
PROXY_GENERATION_PROBE_FAILED = "proxy_generation_probe_failed"
PROXY_GENERATION_NOT_EQUIVALENT = "proxy_generation_not_equivalent"


@dataclass(frozen=True, slots=True)
class ProxyOutputBounds:
    """Largest display raster a proxy may occupy (never exceeded).

    The bound is a box, not a fixed raster: a landscape, portrait or ultra-wide
    source is scaled down by its own display aspect ratio, so no source is ever
    stretched to a single shape and no small source is ever upscaled.
    """

    max_width: int
    max_height: int

    def __post_init__(self) -> None:
        for name in ("max_width", "max_height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < PROXY_RASTER_ALIGNMENT:
                raise ValueError(f"{name} must be at least the encoder alignment")
            if value % PROXY_RASTER_ALIGNMENT != 0:
                raise ValueError(f"{name} must be encoder aligned")

    @property
    def identity(self) -> str:
        return f"{self.max_width}x{self.max_height}"


DEFAULT_PROXY_OUTPUT_BOUNDS = ProxyOutputBounds(1280, 720)
"""First-version proxy output box: 720p-class pixels at the source aspect.

1280x720 is the smallest box that keeps a full-HD-sized project preview
representative at every aspect ratio while staying cheap to decode. It is an
editing aid, never an Export target: Export always reads the original media.
"""


@dataclass(frozen=True, slots=True)
class ProxySpec:
    """Exact encode specification of one proxy.

    ``output_bounds`` is the only raster rule; the concrete encode raster is
derived per source by :func:`plan_proxy_spec`, because a single fixed raster
would stretch portrait and ultra-wide sources and would upscale small ones.
    """

    output_bounds: ProxyOutputBounds = DEFAULT_PROXY_OUTPUT_BOUNDS
    codec: str = PROXY_CODEC
    gop_frames: int = PROXY_MAX_GOP_FRAMES
    generator_version: int = PROXY_GENERATOR_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.output_bounds, ProxyOutputBounds):
            raise TypeError("output_bounds must be a ProxyOutputBounds")
        for name, value in (
            ("gop_frames", self.gop_frames),
            ("generator_version", self.generator_version),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < 1:
                raise ValueError(f"{name} must be positive")
        if not isinstance(self.codec, str) or not self.codec:
            raise ValueError("codec must be a non-empty string")
        if self.gop_frames > PROXY_MAX_GOP_FRAMES:
            raise ValueError("proxy GOP must stay editing-friendly (<= 15)")

    @property
    def identity(self) -> str:
        """Stable digest of every encode parameter."""

        payload = (
            f"{self.codec}|{self.output_bounds.identity}|{self.gop_frames}|"
            f"{self.generator_version}"
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ProxyOutputRaster:
    """The exact encoded raster one source's proxy is written at."""

    width: int
    height: int

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} must be an integer")
            if value < PROXY_RASTER_ALIGNMENT:
                raise ValueError(f"{name} must be at least the encoder alignment")
            if value % PROXY_RASTER_ALIGNMENT != 0:
                raise ValueError(f"{name} must be encoder aligned")


@dataclass(frozen=True, slots=True)
class ProxySpecPlan:
    """Whether one source can be proxied, and at which exact raster.

    ``spec`` and ``output_raster`` are both set when the source is encodable;
    otherwise ``rejection`` carries the typed token that explains why not (for
    example a one-pixel-wide source that cannot satisfy 4:2:0 alignment). This
    is a raster/encoder question only: whether a proxy is *wanted* is decided
    by the trigger policy in :mod:`movix.media.proxy_policy`.
    """

    spec: ProxySpec | None
    output_raster: ProxyOutputRaster | None
    rejection: str | None

    def __post_init__(self) -> None:
        if (self.spec is None) != (self.output_raster is None):
            raise ValueError("a proxy plan has both a spec and a raster or neither")
        if self.spec is not None and self.rejection is not None:
            raise ValueError("an encodable proxy plan has no rejection")
        if self.spec is None and not self.rejection:
            raise ValueError("an unusable proxy plan carries a typed rejection")

    @property
    def encodable(self) -> bool:
        return self.spec is not None and self.output_raster is not None


@dataclass(frozen=True, slots=True)
class ProxyMediaFacts:
    """Probed facts of one video file, used to prove proxy equivalence.

    The facts are the *consumable* media contract: where presentation starts,
    how long it is, how many frames it carries, its cadence, display transform,
    pixel aspect ratio and colour interpretation. They deliberately exclude
    everything a proxy may legitimately change: coded raster, bitrate, codec,
    GOP structure and (within one frame) the tail frame count.
    """

    presentation_start: Fraction
    duration: Fraction | None
    frame_rate_mode: str
    declared_frame_rate: Fraction | None
    frame_count: int | None
    display_transform: str
    pixel_aspect_ratio: Fraction
    color_primaries: str | None
    color_transfer: str | None
    color_matrix: str | None
    color_range: str | None
    coded_width: int
    coded_height: int
    cadence_complete: bool = True
    container_stream_index: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.presentation_start, Fraction):
            raise TypeError("presentation_start must be a Fraction")
        if self.duration is not None and not isinstance(self.duration, Fraction):
            raise TypeError("duration must be a Fraction or None")
        if self.duration is not None and self.duration <= 0:
            raise ValueError("duration must be positive")
        if self.frame_rate_mode not in ("constant", "variable", "unknown"):
            raise ValueError("frame_rate_mode must be a cadence token")
        if self.declared_frame_rate is not None:
            if not isinstance(self.declared_frame_rate, Fraction):
                raise TypeError("declared_frame_rate must be a Fraction or None")
            if self.declared_frame_rate <= 0:
                raise ValueError("declared_frame_rate must be positive")
        if self.frame_count is not None and (
            isinstance(self.frame_count, bool) or self.frame_count < 0
        ):
            raise ValueError("frame_count must be a non-negative integer or None")
        if not isinstance(self.display_transform, str):
            raise TypeError("display_transform must be a string token")
        if (
            not isinstance(self.pixel_aspect_ratio, Fraction)
            or self.pixel_aspect_ratio <= 0
        ):
            raise ValueError("pixel_aspect_ratio must be a positive Fraction")
        for name in ("color_primaries", "color_transfer", "color_matrix",
                     "color_range"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be a string or None")
        for name in ("coded_width", "coded_height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        if not isinstance(self.cadence_complete, bool):
            raise TypeError("cadence_complete must be a boolean")
        if (
            isinstance(self.container_stream_index, bool)
            or not isinstance(self.container_stream_index, int)
            or self.container_stream_index < 0
        ):
            raise ValueError(
                "container_stream_index must be a non-negative integer"
            )

    @property
    def pts_monotonic(self) -> bool:
        """Whether a complete scan proved strictly increasing presentation PTS."""

        return self.cadence_complete and self.frame_rate_mode != "unknown"

    @property
    def frame_duration(self) -> Fraction | None:
        rate = self.declared_frame_rate
        if rate is not None and rate > 0:
            return 1 / rate
        if self.duration is not None and self.frame_count:
            return self.duration / self.frame_count
        return None

    def payload(self) -> dict[str, object]:
        return {
            "presentation_start": _fraction_payload(self.presentation_start),
            "duration": _optional_fraction_payload(self.duration),
            "frame_rate_mode": self.frame_rate_mode,
            "declared_frame_rate": _optional_fraction_payload(
                self.declared_frame_rate
            ),
            "frame_count": self.frame_count,
            "display_transform": self.display_transform,
            "pixel_aspect_ratio": _fraction_payload(self.pixel_aspect_ratio),
            "color_primaries": self.color_primaries,
            "color_transfer": self.color_transfer,
            "color_matrix": self.color_matrix,
            "color_range": self.color_range,
            "coded_width": self.coded_width,
            "coded_height": self.coded_height,
            "cadence_complete": self.cadence_complete,
            "container_stream_index": self.container_stream_index,
        }

    @classmethod
    def from_payload(cls, payload: object) -> ProxyMediaFacts:
        if not isinstance(payload, dict):
            raise ValueError("proxy facts must be an object")
        try:
            return cls(
                presentation_start=_fraction_value(payload["presentation_start"]),
                duration=_optional_fraction_value(payload["duration"]),
                frame_rate_mode=str(payload["frame_rate_mode"]),
                declared_frame_rate=_optional_fraction_value(
                    payload["declared_frame_rate"]
                ),
                frame_count=_optional_int(payload["frame_count"]),
                display_transform=str(payload["display_transform"]),
                pixel_aspect_ratio=_fraction_value(payload["pixel_aspect_ratio"]),
                color_primaries=_optional_str(payload["color_primaries"]),
                color_transfer=_optional_str(payload["color_transfer"]),
                color_matrix=_optional_str(payload["color_matrix"]),
                color_range=_optional_str(payload["color_range"]),
                coded_width=int(payload["coded_width"]),
                coded_height=int(payload["coded_height"]),
                cadence_complete=bool(payload["cadence_complete"]),
                container_stream_index=int(payload["container_stream_index"]),
            )
        except (KeyError, TypeError) as error:
            raise ValueError("proxy facts payload is incomplete") from error


PROXY_IMPLIED_COLOR_RANGE = "limited"
"""The colour range an untagged proxy is decoded as.

Every proxy this module writes is 8-bit 4:2:0 H.264; such a stream can only
signal a *full*-range interpretation by declaring it, so a proxy without a
range tag is decoded as limited (MPEG) by the same shared decoder path the
original takes. That is why an explicitly limited original and an untagged
proxy are the same interpretation, while primaries/transfer/matrix still have
to match exactly: they cannot be inferred.
"""


@dataclass(frozen=True, slots=True)
class ProxyEquivalence:
    """Result of comparing original and proxy facts."""

    compatible: bool
    mismatches: tuple[str, ...]
    presentation_start_shift: Fraction
    duration_delta: Fraction
    normalized: tuple[str, ...] = ()
    """Fields whose value is implied by the proxy format, not copied verbatim."""

    def __post_init__(self) -> None:
        if not isinstance(self.compatible, bool):
            raise TypeError("compatible must be a boolean")
        if self.compatible and self.mismatches:
            raise ValueError("a compatible proxy has no mismatches")
        if any(not isinstance(item, str) or not item for item in self.normalized):
            raise TypeError("normalized must be non-empty field tokens")


def proxy_facts_from_probe(
    probe: MediaProbe,
    *,
    container_stream_index: int = 0,
    frame_count: int | None = None,
) -> ProxyMediaFacts:
    """Extract the equivalence facts of one probed video stream."""

    if not isinstance(probe, MediaProbe):
        raise TypeError("probe must be a MediaProbe")
    stream = None
    for candidate in probe.streams:
        if candidate.container_stream_index != container_stream_index:
            continue
        if isinstance(candidate, ProbedVideoStream):
            stream = candidate
            break
    if stream is None:
        raise ValueError(
            f"Probe has no video stream at index {container_stream_index}"
        )
    diagnostics = [
        diagnostic
        for diagnostic in probe.diagnostics
        if diagnostic.code == "cadence_scan_result"
        and diagnostic.container_stream_index == container_stream_index
    ]
    if probe.cadence_probe_mode is CadenceProbeMode.FULL_SCAN:
        cadence_complete = bool(diagnostics) and all(
            dict(diagnostic.details).get("complete") == "true"
            for diagnostic in diagnostics
        )
    else:
        cadence_complete = False
    rate = stream.frame_rate
    declared = None if rate is None else Fraction(rate.numerator, rate.denominator)
    transform = stream.display_transform
    return ProxyMediaFacts(
        presentation_start=stream.first_presentation_time.to_fraction(),
        duration=None if stream.duration is None else stream.duration.to_fraction(),
        frame_rate_mode=stream.frame_rate_mode.value,
        declared_frame_rate=declared,
        frame_count=frame_count,
        display_transform=_display_transform_token(transform),
        pixel_aspect_ratio=(
            Fraction(1)
            if stream.pixel_aspect_ratio is None
            else stream.pixel_aspect_ratio
        ),
        color_primaries=stream.color.primaries,
        color_transfer=stream.color.transfer,
        color_matrix=stream.color.matrix,
        color_range=(
            None if stream.color.range is None else stream.color.range.value
        ),
        coded_width=int(stream.coded_width_pixels or 0),
        coded_height=int(stream.coded_height_pixels or 0),
        cadence_complete=cadence_complete,
        container_stream_index=stream.container_stream_index,
    )


def compare_proxy_facts(
    original: ProxyMediaFacts,
    proxy: ProxyMediaFacts,
) -> ProxyEquivalence:
    """Prove that a proxy presents the same consumable media as the original.

    Everything a proxy may change (coded raster, bitrate, codec, GOP structure
    and, within one frame, its tail frame count) is excluded. Everything a
    consumer depends on (presentation start mapping, duration, cadence, display
    transform, pixel aspect ratio and colour interpretation) must match.
    """

    if not isinstance(original, ProxyMediaFacts):
        raise TypeError("original must be ProxyMediaFacts")
    if not isinstance(proxy, ProxyMediaFacts):
        raise TypeError("proxy must be ProxyMediaFacts")
    mismatches: list[str] = []
    if not proxy.pts_monotonic:
        mismatches.append("presentation_pts_not_monotonic")
    if proxy.frame_rate_mode not in ("constant", "variable"):
        mismatches.append("proxy_cadence_unknown")
    if (
        original.frame_rate_mode != "unknown"
        and original.frame_rate_mode != proxy.frame_rate_mode
    ):
        mismatches.append("frame_rate_mode")
    if (
        original.declared_frame_rate is not None
        and proxy.declared_frame_rate is not None
        and original.declared_frame_rate != proxy.declared_frame_rate
    ):
        mismatches.append("declared_frame_rate")
    if original.display_transform != proxy.display_transform:
        mismatches.append("display_transform")
    if original.pixel_aspect_ratio != proxy.pixel_aspect_ratio:
        mismatches.append("pixel_aspect_ratio")
    normalized: list[str] = []
    for name in ("color_primaries", "color_transfer", "color_matrix"):
        if getattr(original, name) != getattr(proxy, name):
            mismatches.append(name)
    if original.color_range != proxy.color_range:
        if (
            proxy.color_range is None
            and original.color_range == PROXY_IMPLIED_COLOR_RANGE
        ):
            # Narrow, format-implied normalization: an untagged 8-bit 4:2:0
            # H.264 proxy is decoded as limited exactly like the tagged
            # original. No other colour field is inferred.
            normalized.append("color_range")
        else:
            mismatches.append("color_range")
    frame_duration = proxy.frame_duration
    duration_delta = Fraction(0)
    if original.duration is not None and proxy.duration is not None:
        duration_delta = proxy.duration - original.duration
        tolerance = frame_duration if frame_duration is not None else Fraction(0)
        if abs(duration_delta) > tolerance:
            mismatches.append("duration")
    elif original.duration is not None and proxy.duration is None:
        mismatches.append("duration_unknown")
    if (
        original.frame_count is not None
        and proxy.frame_count is not None
        and abs(original.frame_count - proxy.frame_count)
        > PROXY_FRAME_COUNT_TOLERANCE
    ):
        mismatches.append("frame_count")
    shift = proxy.presentation_start - original.presentation_start
    if shift not in (Fraction(0), -original.presentation_start):
        # A proxy either preserves the original presentation start or rebases
        # it to the asset origin; any other shift is not a provable mapping.
        mismatches.append("presentation_start")
    return ProxyEquivalence(
        compatible=not mismatches,
        mismatches=tuple(mismatches),
        presentation_start_shift=shift,
        duration_delta=duration_delta,
        normalized=tuple(normalized),
    )


@dataclass(frozen=True, slots=True)
class ProxyMetadata:
    """Everything a runtime consumer must know about one published proxy."""

    original_path: Path
    media_revision: str
    spec: ProxySpec
    generator_version: int
    facts: ProxyMediaFacts
    original_facts: ProxyMediaFacts
    byte_size: int
    payload_checksum: str
    metadata_checksum: str
    frame_count: int | None = None
    presentation_start_shift: Fraction = Fraction(0)
    _proxy_revision: str = field(default="", compare=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "original_path", Path(self.original_path))
        if not isinstance(self.media_revision, str) or not self.media_revision:
            raise ValueError("media_revision must be a non-empty string")
        if not isinstance(self.spec, ProxySpec):
            raise TypeError("spec must be a ProxySpec")
        if self.generator_version != self.spec.generator_version:
            raise ValueError(
                "generator_version must equal the spec generator version"
            )
        if not isinstance(self.facts, ProxyMediaFacts):
            raise TypeError("facts must be ProxyMediaFacts")
        if not isinstance(self.original_facts, ProxyMediaFacts):
            raise TypeError("original_facts must be ProxyMediaFacts")
        if isinstance(self.byte_size, bool) or self.byte_size < 1:
            raise ValueError("byte_size must be a positive integer")
        for name in ("payload_checksum", "metadata_checksum"):
            value = getattr(self, name)
            if not isinstance(value, str) or len(value) != 64:
                raise ValueError(f"{name} must be a sha256 hex digest")
        if not isinstance(self.presentation_start_shift, Fraction):
            raise TypeError("presentation_start_shift must be a Fraction")
        payload = (
            f"{self.metadata_checksum}|{self.payload_checksum}|"
            f"{self.spec.identity}|{_normalized_path(self.original_path)}|"
            f"{self.media_revision}"
        )
        object.__setattr__(
            self,
            "_proxy_revision",
            hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        )

    @property
    def proxy_revision(self) -> str:
        """Stable identity of these proxy bytes plus their verified facts.

        Derived once at construction: a consumer that compares it per demand
        (the decode-source verification) must not re-normalize the path and
        re-hash the identity for every displayed frame.
        """

        return self._proxy_revision

    def payload(self) -> dict[str, object]:
        return {
            "version": PROXY_METADATA_VERSION,
            "original": _normalized_path(self.original_path),
            "media_revision": self.media_revision,
            "spec": _spec_payload(self.spec),
            "generator_version": self.generator_version,
            "facts": self.facts.payload(),
            "original_facts": self.original_facts.payload(),
            "bytes": self.byte_size,
            "frame_count": self.frame_count,
            "presentation_start_shift": _fraction_payload(
                self.presentation_start_shift
            ),
            "payload_sha256": self.payload_checksum,
            "metadata_checksum": self.metadata_checksum,
        }

    @classmethod
    def from_payload(cls, payload: object) -> ProxyMetadata:
        if not isinstance(payload, dict):
            raise ValueError("proxy metadata must be an object")
        try:
            raw_spec = payload["spec"]
            if not isinstance(raw_spec, dict):
                raise ValueError("proxy spec must be an object")
            spec = ProxySpec(
                output_bounds=ProxyOutputBounds(
                    max_width=int(raw_spec["output_max_width"]),
                    max_height=int(raw_spec["output_max_height"]),
                ),
                codec=str(raw_spec["codec"]),
                gop_frames=int(raw_spec["gop_frames"]),
                generator_version=int(raw_spec["generator_version"]),
            )
            metadata = cls(
                original_path=Path(str(payload["original"])),
                media_revision=str(payload["media_revision"]),
                spec=spec,
                generator_version=int(payload["generator_version"]),
                facts=ProxyMediaFacts.from_payload(payload["facts"]),
                original_facts=ProxyMediaFacts.from_payload(
                    payload["original_facts"]
                ),
                byte_size=int(payload["bytes"]),
                payload_checksum=str(payload["payload_sha256"]),
                metadata_checksum=str(payload.get("metadata_checksum", "")),
                frame_count=_optional_int(payload.get("frame_count")),
                presentation_start_shift=_fraction_value(
                    payload.get("presentation_start_shift", "0/1")
                ),
            )
        except (KeyError, TypeError) as error:
            raise ValueError("proxy metadata payload is incomplete") from error
        return metadata


@dataclass(frozen=True, slots=True)
class ProxyBinding:
    """One original media revision bound to one exact proxy specification.

    ``key`` is the content identity of the binding: the normalized original
    path, the media revision and the exact proxy spec. It is derived once at
    construction, because resolving a path on every read made one Preview
    frame's decode-source resolution pay the same filesystem work several
    times. The value is never written and never enters the Project.
    """

    original_path: Path
    media_revision: str
    spec: ProxySpec
    _key: str = field(default="", compare=False, repr=False)

    def __post_init__(self) -> None:
        try:
            path = Path(self.original_path)
        except TypeError as error:
            raise TypeError("original_path must be path-like") from error
        object.__setattr__(self, "original_path", path)
        if not isinstance(self.media_revision, str) or not self.media_revision:
            raise ValueError("media_revision must be a non-empty string")
        if not isinstance(self.spec, ProxySpec):
            raise TypeError("spec must be a ProxySpec")
        payload = (
            f"{_normalized_path(path)}|{self.media_revision}|"
            f"{self.spec.identity}"
        )
        object.__setattr__(
            self, "_key", hashlib.sha256(payload.encode("utf-8")).hexdigest()
        )

    @property
    def key(self) -> str:
        return self._key


@dataclass(frozen=True, slots=True)
class ProxyRecord:
    """Typed state of one proxy plus the original it belongs to."""

    binding: ProxyBinding
    state: ProxyState
    path: Path | None = None
    failure: str | None = None
    byte_size: int = 0
    metadata: ProxyMetadata | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.binding, ProxyBinding):
            raise TypeError("binding must be a ProxyBinding")
        if not isinstance(self.state, ProxyState):
            raise TypeError("state must be a ProxyState")
        if (self.state is ProxyState.READY) != (self.path is not None):
            raise ValueError("only a ready proxy carries a path")
        if self.state is ProxyState.READY and self.metadata is None:
            raise ValueError("a ready proxy carries its verified metadata")
        if self.state is ProxyState.FAILED and not self.failure:
            raise ValueError("a failed proxy carries a failure code")

    @property
    def usable(self) -> bool:
        return self.state is ProxyState.READY and self.metadata is not None

    @property
    def proxy_revision(self) -> str | None:
        return None if self.metadata is None else self.metadata.proxy_revision


@dataclass(frozen=True, slots=True)
class ProxyGenerationPlan:
    """Everything one generator run needs; no Project state is involved."""

    binding: ProxyBinding
    source_path: Path
    target_path: Path
    metadata_path: Path

    def __post_init__(self) -> None:
        if not isinstance(self.binding, ProxyBinding):
            raise TypeError("binding must be a ProxyBinding")

    @property
    def spec(self) -> ProxySpec:
        return self.binding.spec


@dataclass(frozen=True, slots=True)
class ProxyQuotaSnapshot:
    """Diagnostic view of the proxy cache directory."""

    entries: int
    bytes_used: int
    byte_quota: int


def default_proxy_cache_root() -> Path | None:
    """Per-user derived proxy directory, or ``None`` when unavailable."""

    override = os.environ.get("MOVIX_PROXY_DIR")
    if override:
        return Path(override)
    try:
        home = Path.home()
    except (RuntimeError, KeyError):  # pragma: no cover - defensive
        return None
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / "Movix" / "proxies"
    return home / ".local" / "share" / "movix" / "proxies"


def plan_proxy_spec(
    coded_width: int,
    coded_height: int,
    *,
    rotation_degrees_cw: int = 0,
    pixel_aspect_ratio: Fraction = Fraction(1),
    bounds: ProxyOutputBounds = DEFAULT_PROXY_OUTPUT_BOUNDS,
) -> ProxySpecPlan:
    """Derive the exact proxy raster of one source, or the typed reason not to.

    The rule is one rule for every source, not a list of known resolutions:

    * the *displayed* size (coded raster with the Core display rotation applied)
      is fitted inside ``bounds`` by one uniform scale, so landscape, portrait
      and ultra-wide sources all keep their own aspect ratio;
    * a source that already fits the box is encoded at its own raster (never
      upscaled), because a short-GOP proxy is still easier to seek;
    * the result is floored to the encoder alignment (4:2:0 needs even
      dimensions), which is the only shape change allowed here;
    * a source that cannot produce an aligned raster is a typed rejection
      instead of a silently stretched or odd-sized proxy.

    The pixel aspect ratio is preserved by the caller (and verified by
    :func:`compare_proxy_facts`), so a uniform coded scale keeps the displayed
    geometry of the original exactly proportional.
    """

    for name, value in (("coded_width", coded_width), ("coded_height", coded_height)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError(f"{name} must be an integer")
        if value <= 0:
            raise ValueError(f"{name} must be positive")
    if rotation_degrees_cw not in (0, 90, 180, 270):
        raise ValueError("display rotation must be 0, 90, 180 or 270")
    if not isinstance(pixel_aspect_ratio, Fraction) or isinstance(
        pixel_aspect_ratio, bool
    ):
        raise TypeError("pixel_aspect_ratio must be an exact Fraction")
    if pixel_aspect_ratio <= 0:
        raise ValueError("pixel_aspect_ratio must be positive")
    if not isinstance(bounds, ProxyOutputBounds):
        raise TypeError("bounds must be a ProxyOutputBounds")
    if coded_width < PROXY_RASTER_ALIGNMENT or (
        coded_height < PROXY_RASTER_ALIGNMENT
    ):
        return ProxySpecPlan(None, None, PROXY_SOURCE_RASTER_INVALID)
    if rotation_degrees_cw in (90, 270):
        display_width, display_height = coded_height, coded_width
    else:
        display_width, display_height = coded_width, coded_height
    scale = min(
        Fraction(bounds.max_width, display_width),
        Fraction(bounds.max_height, display_height),
        Fraction(1),
    )
    width = _align_down(coded_width * scale)
    height = _align_down(coded_height * scale)
    if width < PROXY_RASTER_ALIGNMENT or height < PROXY_RASTER_ALIGNMENT:
        return ProxySpecPlan(None, None, PROXY_OUTPUT_RASTER_TOO_SMALL)
    return ProxySpecPlan(
        spec=ProxySpec(output_bounds=bounds),
        output_raster=ProxyOutputRaster(width, height),
        rejection=None,
    )


def _align_down(value: Fraction) -> int:
    """Largest encoder-aligned integer not above ``value``."""

    whole = value.numerator // value.denominator
    return whole - (whole % PROXY_RASTER_ALIGNMENT)


def proxy_spec_plan_for_facts(
    facts: ProxyMediaFacts,
    *,
    bounds: ProxyOutputBounds = DEFAULT_PROXY_OUTPUT_BOUNDS,
) -> ProxySpecPlan:
    """The proxy plan of one already-probed set of original media facts."""

    if not isinstance(facts, ProxyMediaFacts):
        raise TypeError("facts must be ProxyMediaFacts")
    if facts.coded_width < 1 or facts.coded_height < 1:
        return ProxySpecPlan(None, None, PROXY_SOURCE_RASTER_INVALID)
    rotation = _rotation_from_display_transform(facts.display_transform)
    return plan_proxy_spec(
        facts.coded_width,
        facts.coded_height,
        rotation_degrees_cw=rotation,
        pixel_aspect_ratio=facts.pixel_aspect_ratio,
        bounds=bounds,
    )


def _rotation_from_display_transform(token: str) -> int:
    for rotation in (0, 90, 180, 270):
        if token.startswith(f"rotate-{rotation}"):
            return rotation
    return 0


class ProxyMediaOwner:
    """Runtime owner of proxy bindings, typed state and the on-disk quota."""

    def __init__(
        self,
        directory: Path | None = None,
        *,
        byte_quota: int = DEFAULT_PROXY_QUOTA_BYTES,
        use_default_directory: bool = True,
    ) -> None:
        if directory is None and use_default_directory:
            directory = default_proxy_cache_root()
        if directory is not None and not isinstance(directory, Path):
            raise TypeError("directory must be a Path or None")
        if isinstance(byte_quota, bool) or not isinstance(byte_quota, int):
            raise TypeError("byte_quota must be an integer")
        if byte_quota < 1:
            raise ValueError("byte_quota must be positive")
        self._lock = RLock()
        self._directory = directory
        self._byte_quota = byte_quota
        self._records: dict[str, ProxyRecord] = {}
        # Published file identity of a READY record: the size/mtime stamp of
        # its derived payload *and* its metadata document.  A consumer that
        # asks for the same binding every display frame (Program Preview asks
        # once per demand) only pays two stats; any change to either file falls
        # back to the full read, checksum and fact validation below.
        self._identities: dict[
            str, tuple[tuple[int, int], tuple[int, int]]
        ] = {}

    @property
    def directory(self) -> Path | None:
        return self._directory

    @property
    def byte_quota(self) -> int:
        return self._byte_quota

    def plan(self, binding: ProxyBinding) -> ProxyGenerationPlan | None:
        """The exact paths one generator run must write; ``None`` without a dir."""

        if not isinstance(binding, ProxyBinding):
            raise TypeError("binding must be a ProxyBinding")
        directory = self._directory
        if directory is None:
            return None
        key = binding.key
        return ProxyGenerationPlan(
            binding=binding,
            source_path=binding.original_path,
            target_path=directory / f"{key}{_PROXY_SUFFIX}",
            metadata_path=directory / f"{key}{_METADATA_SUFFIX}",
        )

    def record(self, binding: ProxyBinding) -> ProxyRecord:
        """Current typed state of one binding (revalidating a READY one)."""

        if not isinstance(binding, ProxyBinding):
            raise TypeError("binding must be a ProxyBinding")
        key = binding.key
        with self._lock:
            cached = self._records.get(key)
            identity = self._identities.get(key)
        if cached is not None and cached.state in (
            ProxyState.GENERATING,
            ProxyState.FAILED,
        ):
            return cached
        if (
            cached is not None
            and cached.state is ProxyState.READY
            and cached.path is not None
            and identity is not None
            and self._file_identity(binding) == identity
        ):
            # Both derived files are unchanged since the full validation that
            # produced this record, so the parsed metadata and payload checksum
            # it carries are still the on-disk truth.
            return cached
        before = self._file_identity(binding)
        discovered = self._read_state(binding)
        after = self._file_identity(binding)
        stable = None if after is None or after != before else after
        with self._lock:
            self._records[key] = discovered
            if discovered.state is ProxyState.READY and stable is not None:
                self._identities[key] = stable
            else:
                self._identities.pop(key, None)
            return discovered

    def _file_identity(
        self,
        binding: ProxyBinding,
    ) -> tuple[tuple[int, int], tuple[int, int]] | None:
        """Size/mtime identity of one binding's published derived files."""

        plan = self.plan(binding)
        if plan is None:
            return None
        metadata_stamp = _stat_stamp(plan.metadata_path)
        if metadata_stamp is None:
            return None
        payload_stamp = _stat_stamp(plan.target_path)
        if payload_stamp is None:
            return None
        return (metadata_stamp, payload_stamp)

    def mark_generating(self, binding: ProxyBinding) -> ProxyRecord:
        record = ProxyRecord(binding, ProxyState.GENERATING)
        with self._lock:
            self._records[binding.key] = record
            self._identities.pop(binding.key, None)
        return record

    def mark_ready(
        self,
        binding: ProxyBinding,
        path: Path,
        *,
        byte_size: int | None = None,
    ) -> ProxyRecord:
        """Publish one generated proxy (its metadata is already on disk)."""

        plan = self.plan(binding)
        if plan is None:
            raise ValueError("a proxy owner without a directory cannot be ready")
        metadata = read_proxy_metadata(plan)
        if metadata is None:
            raise ValueError("a ready proxy requires published metadata")
        size = plan.target_path.stat().st_size
        if byte_size is not None and byte_size != size:
            raise ValueError("byte size does not match the published payload")
        record = ProxyRecord(
            binding,
            ProxyState.READY,
            Path(path),
            byte_size=size,
            metadata=metadata,
        )
        identity = self._file_identity(binding)
        with self._lock:
            self._records[binding.key] = record
            if identity is None:
                self._identities.pop(binding.key, None)
            else:
                self._identities[binding.key] = identity
        return record

    def mark_failed(self, binding: ProxyBinding, failure: str) -> ProxyRecord:
        if not isinstance(failure, str) or not failure:
            raise ValueError("failure must be a non-empty string")
        record = ProxyRecord(binding, ProxyState.FAILED, failure=failure)
        with self._lock:
            self._records[binding.key] = record
            self._identities.pop(binding.key, None)
        return record

    def invalidate(self, original_path: Path) -> tuple[ProxyBinding, ...]:
        """Drop every proxy of one original (a revision change or removal).

        Only proxies of that exact original are removed; another file's derived
        media is never touched. Returns the bindings that were invalidated.
        """

        normalized = _normalized_path(Path(original_path))
        dropped: list[ProxyBinding] = []
        with self._lock:
            for key, record in tuple(self._records.items()):
                if _normalized_path(record.binding.original_path) != normalized:
                    continue
                del self._records[key]
                self._identities.pop(key, None)
                dropped.append(record.binding)
        for binding in dropped:
            self._delete_files(binding)
        return tuple(dropped)

    def resolve(self, binding: ProxyBinding) -> Path | None:
        """The usable proxy path, or ``None`` (never the original)."""

        record = self.record(binding)
        return record.path if record.usable else None

    def snapshot(self) -> ProxyQuotaSnapshot:
        entries = 0
        total = 0
        if self._directory is not None:
            for path in self._iter_payloads():
                try:
                    total += path.stat().st_size
                except OSError:
                    continue
                entries += 1
        return ProxyQuotaSnapshot(entries, total, self._byte_quota)

    def enforce_quota(self) -> int:
        """Evict least-recently-used proxies until the byte quota holds.

        Returns the number of evicted payloads. Best effort: an unavailable
        directory is not an error, because the proxy cache is optional.
        """

        directory = self._directory
        if directory is None:
            return 0
        files: list[tuple[float, int, Path]] = []
        total = 0
        for path in self._iter_payloads():
            try:
                stat_result = path.stat()
            except OSError:
                continue
            files.append((stat_result.st_mtime, stat_result.st_size, path))
            total += stat_result.st_size
        if total <= self._byte_quota:
            return 0
        files.sort(key=lambda item: item[0])
        evicted = 0
        with self._lock:
            keys = dict(self._records)
        for _mtime, size, path in files:
            if total <= self._byte_quota:
                break
            if self._discard(path):
                metadata = path.with_name(
                    path.name.replace(_PROXY_SUFFIX, _METADATA_SUFFIX)
                )
                self._discard(metadata)
                total -= size
                evicted += 1
                for key, record in tuple(keys.items()):
                    if record.path == path:
                        with self._lock:
                            self._records.pop(key, None)
        return evicted

    def close(self) -> None:
        with self._lock:
            self._records.clear()

    def _read_state(self, binding: ProxyBinding) -> ProxyRecord:
        plan = self.plan(binding)
        if plan is None:
            return ProxyRecord(binding, ProxyState.UNAVAILABLE)
        try:
            with plan.metadata_path.open("rb") as handle:
                raw = handle.read()
        except OSError:
            return ProxyRecord(binding, ProxyState.UNAVAILABLE)
        try:
            document = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            return ProxyRecord(binding, ProxyState.STALE)
        if not isinstance(document, dict):
            return ProxyRecord(binding, ProxyState.STALE)
        declared = document.get("metadata_checksum")
        if declared is not None and declared != _metadata_checksum(document):
            return ProxyRecord(binding, ProxyState.STALE)
        try:
            metadata = ProxyMetadata.from_payload(document)
        except ValueError:
            return ProxyRecord(binding, ProxyState.STALE)
        if metadata.metadata_checksum != _metadata_checksum(document):
            return ProxyRecord(binding, ProxyState.STALE)
        valid = (
            document.get("version") == PROXY_METADATA_VERSION
            and _normalized_path(metadata.original_path)
            == _normalized_path(binding.original_path)
            and metadata.media_revision == binding.media_revision
            and metadata.spec == binding.spec
        )
        if not valid:
            return ProxyRecord(binding, ProxyState.STALE)
        try:
            size = plan.target_path.stat().st_size
        except OSError:
            return ProxyRecord(binding, ProxyState.STALE)
        if size < 1 or size != metadata.byte_size:
            return ProxyRecord(binding, ProxyState.STALE)
        return ProxyRecord(
            binding,
            ProxyState.READY,
            plan.target_path,
            byte_size=size,
            metadata=metadata,
        )

    def _delete_files(self, binding: ProxyBinding) -> None:
        plan = self.plan(binding)
        if plan is None:
            return
        self._discard(plan.target_path)
        self._discard(plan.metadata_path)

    def _iter_payloads(self):
        directory = self._directory
        if directory is None:
            return
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if entry.name.endswith(_PROXY_SUFFIX) and entry.is_file():
                        yield Path(entry.path)
        except OSError:
            return

    @staticmethod
    def _discard(path: Path) -> bool:
        try:
            path.unlink()
            return True
        except OSError:
            return False


def read_proxy_metadata(plan: ProxyGenerationPlan) -> ProxyMetadata | None:
    """Read and checksum-validate one published metadata document."""

    if not isinstance(plan, ProxyGenerationPlan):
        raise TypeError("plan must be a ProxyGenerationPlan")
    binding = plan.binding
    try:
        raw = plan.metadata_path.read_bytes()
    except OSError:
        return None
    try:
        document = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(document, dict):
        return None
    if document.get("version") != PROXY_METADATA_VERSION:
        return None
    try:
        metadata = ProxyMetadata.from_payload(document)
    except ValueError:
        return None
    if metadata.metadata_checksum != _metadata_checksum(document):
        return None
    if _normalized_path(metadata.original_path) != _normalized_path(
        binding.original_path
    ):
        return None
    if metadata.media_revision != binding.media_revision:
        return None
    if metadata.spec != binding.spec:
        return None
    return metadata


def build_proxy_metadata(
    plan: ProxyGenerationPlan,
    *,
    facts: ProxyMediaFacts,
    original_facts: ProxyMediaFacts,
    byte_size: int,
    payload_checksum: str,
    frame_count: int | None = None,
    presentation_start_shift: Fraction | None = None,
) -> ProxyMetadata:
    """Build the exact metadata document of one verified proxy."""

    if not isinstance(plan, ProxyGenerationPlan):
        raise TypeError("plan must be a ProxyGenerationPlan")
    if not isinstance(facts, ProxyMediaFacts):
        raise TypeError("facts must be ProxyMediaFacts")
    if not isinstance(original_facts, ProxyMediaFacts):
        raise TypeError("original_facts must be ProxyMediaFacts")
    shift = (
        facts.presentation_start - original_facts.presentation_start
        if presentation_start_shift is None
        else Fraction(presentation_start_shift)
    )
    provisional = ProxyMetadata(
        original_path=plan.binding.original_path,
        media_revision=plan.binding.media_revision,
        spec=plan.spec,
        generator_version=plan.spec.generator_version,
        facts=facts,
        original_facts=original_facts,
        byte_size=byte_size,
        payload_checksum=payload_checksum,
        metadata_checksum="0" * 64,
        frame_count=frame_count,
        presentation_start_shift=shift,
    )
    document = provisional.payload()
    checksum = _metadata_checksum(document)
    return ProxyMetadata(
        original_path=provisional.original_path,
        media_revision=provisional.media_revision,
        spec=provisional.spec,
        generator_version=provisional.generator_version,
        facts=provisional.facts,
        original_facts=provisional.original_facts,
        byte_size=provisional.byte_size,
        payload_checksum=provisional.payload_checksum,
        metadata_checksum=checksum,
        frame_count=provisional.frame_count,
        presentation_start_shift=provisional.presentation_start_shift,
    )


def publish_proxy_metadata(
    plan: ProxyGenerationPlan,
    metadata: ProxyMetadata | None = None,
    *,
    byte_size: int | None = None,
    facts: ProxyMediaFacts | None = None,
    original_facts: ProxyMediaFacts | None = None,
    payload_checksum: str | None = None,
    frame_count: int | None = None,
) -> ProxyMetadata:
    """Atomically publish the metadata of one completed proxy.

    The metadata is written after the payload exists and before the owner may
    report ``READY``, so a reader never sees a usable proxy without its exact
    source revision, verified facts and generator version.
    """

    if not isinstance(plan, ProxyGenerationPlan):
        raise TypeError("plan must be a ProxyGenerationPlan")
    if metadata is None:
        if facts is None or original_facts is None:
            raise ValueError(
                "publishing proxy metadata requires verified facts"
            )
        if byte_size is None:
            byte_size = plan.target_path.stat().st_size
        if payload_checksum is None:
            payload_checksum = sha256_file(plan.target_path)
        metadata = build_proxy_metadata(
            plan,
            facts=facts,
            original_facts=original_facts,
            byte_size=int(byte_size),
            payload_checksum=payload_checksum,
            frame_count=frame_count,
        )
    if not isinstance(metadata, ProxyMetadata):
        raise TypeError("metadata must be a ProxyMetadata")
    document = metadata.payload()
    directory = plan.metadata_path.parent
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / f".{plan.metadata_path.stem}.{uuid4().hex}.tmp"
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            handle.write(json.dumps(document, sort_keys=True))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, plan.metadata_path)
    except OSError:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return metadata


def sha256_file(path: Path, *, chunk_size: int = 1 << 20) -> str:
    """Content identity of one file (streaming, bounded memory)."""

    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def generate_proxy_media(
    plan: ProxyGenerationPlan,
    *,
    cancel_event: Event | None = None,
    progress: Callable[[str], None] | None = None,
    original_facts: ProxyMediaFacts | None = None,
) -> Path:
    """Encode one proxy, prove it equivalent and publish it atomically.

    The function is blocking by design: the caller owns the worker thread and
    the cancellation event, and must never call it on a UI thread.

    Publish order is fixed and observable:

    1. encode into a temporary file;
    2. close (flush) the temporary file;
    3. probe the temporary proxy again, with a complete cadence scan;
    4. build the temporary metadata document;
    5. prove the metadata matches the probe *and* the original media facts;
    6. ``os.replace`` the payload, then atomically publish the metadata.

    Only after that may the caller record ``READY``. Any failure removes the
    incomplete temporary payload and raises a typed
    :class:`ProxyGenerationError`; the original media stays the decode source
    and no partially written proxy is ever visible.
    """

    if not isinstance(plan, ProxyGenerationPlan):
        raise TypeError("plan must be a ProxyGenerationPlan")
    try:
        import av
        from av.video.reformatter import ColorRange as AvColorRange
    except ModuleNotFoundError as error:  # pragma: no cover - optional
        raise ProxyGenerationError(
            "proxy_generation_unavailable",
            "PyAV is required to generate proxy media",
        ) from error

    def cancelled() -> bool:
        return cancel_event is not None and cancel_event.is_set()

    plan.target_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = plan.target_path.with_name(
        f".{plan.target_path.stem}.{uuid4().hex}{_TEMPORARY_SUFFIX}.mp4"
    )
    source = av.open(str(plan.source_path))
    output = None
    written = 0
    published = False
    original_probe = None
    try:
        if cancelled():
            raise ProxyGenerationError(PROXY_GENERATION_CANCELLED)
        video = next(
            (stream for stream in source.streams if stream.type == "video"),
            None,
        )
        if video is None:
            raise ProxyGenerationError(
                PROXY_GENERATION_ENCODE_FAILED,
                "source has no video stream to proxy",
            )
        source_width = int(video.codec_context.width)
        source_height = int(video.codec_context.height)
        # The encode raster is derived from the original's own display size, so
        # portrait and ultra-wide sources keep their aspect and a source that
        # already fits the box is never upscaled. A source that cannot produce
        # an encoder-aligned proxy is a typed failure, not a stretched file.
        if original_facts is None:
            original_probe = probe_local_media(
                plan.source_path,
                cadence_probe_mode=CadenceProbeMode.NONE,
                cancel_event=cancel_event,
            )
            original_facts = proxy_facts_from_probe(original_probe)
        raster_plan = proxy_spec_plan_for_facts(
            original_facts,
            bounds=plan.spec.output_bounds,
        )
        if raster_plan.spec is None or raster_plan.output_raster is None:
            raise ProxyGenerationError(
                raster_plan.rejection or PROXY_OUTPUT_RASTER_TOO_SMALL,
                "the source raster cannot be encoded as a proxy",
            )
        target_width = raster_plan.output_raster.width
        target_height = raster_plan.output_raster.height
        frame_rate = video.average_rate or video.guessed_rate or 25

        output = av.open(
            str(temporary),
            mode="w",
            format="mp4",
            options={"movflags": "+faststart"},
        )
        out_stream = output.add_stream(plan.spec.codec, rate=frame_rate)
        # Keep variable-rate timestamps distinct across the encode and mux.
        out_stream.codec_context.time_base = video.time_base
        out_stream.time_base = video.time_base
        out_stream.width = target_width
        out_stream.height = target_height
        out_stream.pix_fmt = "yuv420p"
        out_stream.options = {
            "g": str(plan.spec.gop_frames),
            "keyint_min": str(plan.spec.gop_frames),
            "sc_threshold": "0",
            "preset": "veryfast",
            "crf": "23",
        }
        # The proxy must present the same colour interpretation as the original.
        # Unrecognized tokens stay unwritten and are then rejected by the
        # equivalence proof instead of being silently dropped.
        _apply_original_color(out_stream, original_facts)
        range_options = {}
        if original_facts.color_range == "full":
            range_options = {
                "src_color_range": AvColorRange.JPEG,
                "dst_color_range": AvColorRange.JPEG,
            }
        for frame in source.decode(video):
            if cancelled():
                raise ProxyGenerationError(PROXY_GENERATION_CANCELLED)
            converted = frame.reformat(
                width=target_width,
                height=target_height,
                format="yuv420p",
                **range_options,
            )
            converted.pts = frame.pts
            converted.time_base = frame.time_base
            for packet in out_stream.encode(converted):
                output.mux(packet)
            written += 1
            if progress is not None and written % 120 == 0:
                progress("encoding")
        for packet in out_stream.encode(None):
            output.mux(packet)
        output.close()
        output = None
        if cancelled():
            raise ProxyGenerationError(PROXY_GENERATION_CANCELLED)
    except ProxyGenerationError:
        _close_output(output)
        _discard_path(temporary)
        raise
    except BaseException as error:
        _close_output(output)
        _discard_path(temporary)
        raise ProxyGenerationError(
            (
                PROXY_GENERATION_CANCELLED
                if cancelled()
                else PROXY_GENERATION_ENCODE_FAILED
            ),
            str(error),
        ) from error
    finally:
        source.close()
    try:
        if cancelled():
            raise ProxyGenerationError(PROXY_GENERATION_CANCELLED)
        # Step 3: the proxy file itself is probed again, with complete cadence
        # evidence, before any metadata can describe it.
        proxy_probe = probe_local_media(
            temporary,
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
            cancel_event=cancel_event,
        )
        proxy_facts = proxy_facts_from_probe(
            proxy_probe,
            frame_count=written,
        )
        equivalence = compare_proxy_facts(original_facts, proxy_facts)
        if not equivalence.compatible:
            raise ProxyGenerationError(
                PROXY_GENERATION_NOT_EQUIVALENT,
                ",".join(equivalence.mismatches),
            )
        payload_checksum = sha256_file(temporary)
        byte_size = temporary.stat().st_size
        # Step 4 and 5: build the metadata, then prove it re-parses to exactly
        # the same verified facts it was built from.
        metadata = build_proxy_metadata(
            plan,
            facts=proxy_facts,
            original_facts=original_facts,
            byte_size=byte_size,
            payload_checksum=payload_checksum,
            frame_count=written,
            presentation_start_shift=equivalence.presentation_start_shift,
        )
        reread = ProxyMetadata.from_payload(metadata.payload())
        if reread.facts != metadata.facts or reread.spec != metadata.spec:
            raise ProxyGenerationError(
                PROXY_GENERATION_NOT_EQUIVALENT,
                "metadata does not round-trip",
            )
        # Step 6: publish the payload, then the metadata, each atomically.
        os.replace(temporary, plan.target_path)
        published = True
        publish_proxy_metadata(plan, metadata)
    except ProxyGenerationError:
        _discard_path(temporary)
        if published:
            _discard_path(plan.target_path)
        raise
    except BaseException as error:
        _discard_path(temporary)
        if published:
            _discard_path(plan.target_path)
        code = (
            PROXY_GENERATION_CANCELLED
            if cancelled()
            else PROXY_GENERATION_PROBE_FAILED
        )
        raise ProxyGenerationError(code, str(error)) from error
    return plan.target_path


def _apply_original_color(out_stream: object, facts: ProxyMediaFacts) -> None:
    """Write the original colour interpretation onto the encoded stream."""

    context = getattr(out_stream, "codec_context", None)
    if context is None:  # pragma: no cover - defensive
        return
    for token, attributes in (
        (facts.color_primaries, (("color_primaries", "primaries"),)),
        (facts.color_transfer, (("color_trc", "transfer"),)),
        (facts.color_matrix, (("colorspace", "matrix"),)),
        (
            facts.color_range,
            (("color_range", "range"),),
        ),
    ):
        if token is None:
            continue
        for attribute, table in attributes:
            value = _ORIGINAL_COLOR_CODEC_VALUES[table].get(token)
            if value is None:
                continue
            try:
                setattr(context, attribute, value)
            except (AttributeError, ValueError):  # pragma: no cover - defensive
                continue


def _close_output(output: object) -> None:
    if output is None:
        return
    try:
        output.close()
    except Exception:  # pragma: no cover - defensive
        pass


def _discard_path(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _spec_payload(spec: ProxySpec) -> dict[str, object]:
    return {
        "codec": spec.codec,
        "output_max_width": spec.output_bounds.max_width,
        "output_max_height": spec.output_bounds.max_height,
        "gop_frames": spec.gop_frames,
        "generator_version": spec.generator_version,
    }


def _display_transform_token(transform: object) -> str:
    rotation = int(getattr(transform, "rotation_degrees_cw", 0))
    mirrored = bool(getattr(transform, "mirrored_horizontally", False))
    suffix = "-mirror" if mirrored else ""
    return f"rotate-{rotation}{suffix}"


def _metadata_checksum(document: dict[str, object]) -> str:
    body = {
        key: value
        for key, value in document.items()
        if key != "metadata_checksum"
    }
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _fraction_payload(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def _optional_fraction_payload(value: Fraction | None) -> str | None:
    return None if value is None else _fraction_payload(value)


def _fraction_value(value: object) -> Fraction:
    if isinstance(value, Fraction):
        return value
    if not isinstance(value, str) or "/" not in value:
        raise ValueError("a fraction must be written as 'numerator/denominator'")
    numerator, _, denominator = value.partition("/")
    return Fraction(int(numerator), int(denominator))


def _optional_fraction_value(value: object) -> Fraction | None:
    return None if value is None else _fraction_value(value)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    return int(value)  # type: ignore[arg-type]


def _optional_str(value: object) -> str | None:
    return None if value is None else str(value)


def _normalized_path(path: Path) -> str:
    try:
        return str(path.resolve(strict=False)).replace("\\", "/").lower()
    except OSError:  # pragma: no cover - defensive
        return str(path).replace("\\", "/").lower()


def _stat_stamp(path: Path) -> tuple[int, int] | None:
    """Size/mtime identity of one derived file, or ``None`` when unreadable."""

    try:
        result = path.stat()
    except OSError:
        return None
    return (int(result.st_size), int(result.st_mtime_ns))


__all__ = [
    "DEFAULT_PROXY_OUTPUT_BOUNDS",
    "DEFAULT_PROXY_QUOTA_BYTES",
    "PROXY_FRAME_COUNT_TOLERANCE",
    "PROXY_GENERATOR_VERSION",
    "PROXY_GENERATION_CANCELLED",
    "PROXY_GENERATION_ENCODE_FAILED",
    "PROXY_GENERATION_NOT_EQUIVALENT",
    "PROXY_GENERATION_PROBE_FAILED",
    "PROXY_IMPLIED_COLOR_RANGE",
    "PROXY_MAX_GOP_FRAMES",
    "PROXY_METADATA_VERSION",
    "PROXY_OUTPUT_RASTER_TOO_SMALL",
    "PROXY_RASTER_ALIGNMENT",
    "PROXY_SOURCE_RASTER_INVALID",
    "ProxyBinding",
    "ProxyEquivalence",
    "ProxyGenerationError",
    "ProxyGenerationPlan",
    "ProxyMediaFacts",
    "ProxyMediaOwner",
    "ProxyMetadata",
    "ProxyOutputBounds",
    "ProxyOutputRaster",
    "ProxyQuotaSnapshot",
    "ProxyRecord",
    "ProxySpec",
    "ProxySpecPlan",
    "ProxyState",
    "build_proxy_metadata",
    "compare_proxy_facts",
    "default_proxy_cache_root",
    "generate_proxy_media",
    "plan_proxy_spec",
    "proxy_facts_from_probe",
    "proxy_spec_plan_for_facts",
    "publish_proxy_metadata",
    "read_proxy_metadata",
    "sha256_file",
]
