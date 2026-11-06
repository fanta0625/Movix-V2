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
from enum import IntEnum
from fractions import Fraction
import hashlib
from pathlib import Path
from threading import Event, RLock
from typing import Callable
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
    VideoSampleDecoder,
    VideoSampleSource,
    _ensure_revision,
    _path_from_target,
    _signature_for_binding,
    _stat_regular_file,
    resize_rgb_to_cover,
)
from .errors import MediaError
from .observation_owner import MediaObservationScope
from .sample_state import (
    MediaSampleLifecycle,
    MediaSampleState,
    state_for_media_error,
)


TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION = 1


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

    def __post_init__(self) -> None:
        if not isinstance(self.progressive, bool):
            raise TypeError("progressive must be a bool")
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

    @property
    def is_preview(self) -> bool:
        """Whether these pixels are a temporary image, not exact evidence."""

        return self.quality is not TimelineFilmstripSampleQuality.ACCURATE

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
            TimelineFilmstripSampleIdentity,
            TimelineFilmstripSampleArtifact,
        ] = OrderedDict()
        self._cache_bytes = 0
        # Per source-group index of cached identities, so a neighbour lookup is
        # bounded by one Asset/Stream/revision/display-size group instead of
        # scanning the whole LRU for every cell.
        self._cache_groups: dict[
            tuple[object, ...], set[TimelineFilmstripSampleIdentity]
        ] = {}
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
        self._inflight: dict[TimelineFilmstripSampleIdentity, _Work] = {}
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
                work = self._inflight.get(identity)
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
                group_key = pending_group_by_identity.get(identity)
                if group_key is None:
                    group_key = (_group_key(identity), request.priority)
                    # A prefetch work must never share a decoder run with the
                    # viewport the user is actually looking at.
                    if request.priority is (
                        TimelineFilmstripSamplePriority.PREFETCH
                    ):
                        group_key = (*group_key, "prefetch")
                    pending_group_by_identity[identity] = group_key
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
                    self._inflight[subscription.request.identity] = work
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
    ) -> bool:
        """Re-validate cached pixels against the current file revision.

        This always runs on a bounded worker, never on the caller's thread.
        """

        try:
            stat_result = _stat_regular_file(_path_from_target(identity.target))
            _ensure_revision(identity.revision_signature, stat_result)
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
        preview_phase = work.progressive and not work.preview_complete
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
                served = self._serve_cached_sample(work, identity)
                if served is not None:
                    for callback, delivery in served:
                        _invoke_callback(callback, delivery)
                    continue
                if decoder is None:
                    decoder = self._acquire_decoder(
                        work.source,
                        work.cancel_event,
                    )
                # The accepted viewport is what the user is looking at, so its
                # decode step holds the interactive priority for as long as it
                # runs; a neighbouring-viewport prefetch is background work and
                # defers to any interactive decode already in flight.
                if work.prefetch:
                    wait_for_background_decode_turn()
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
                    failure_code = error.code
                    break
                except Exception:
                    if preview_phase:
                        continue
                    failure_code = "media_decode_failed"
                    break
                try:
                    # Validate the media revision again before publishing this
                    # sample so a file that changed during decode can never be
                    # delivered as current evidence.
                    decoder.ensure_revision_current()
                    artifact = self._build_artifact(identity, sample, decoder)
                    if preview_phase:
                        artifact = replace(
                            artifact,
                            quality=(
                                TimelineFilmstripSampleQuality
                                .KEYFRAME_PREVIEW
                            ),
                        )
                except MediaError as error:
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
            decoder_is_reusable = failure_code is None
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
                    work.source,
                    decoder,
                    reusable=(
                        decoder_is_reusable and not work.cancel_event.is_set()
                    ),
                    scopes=work_scopes,
                )
            rescheduled = yielded
            if (
                not yielded and preview_phase and failure_code is None
                and not work.cancel_event.is_set()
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
    ) -> list[
        tuple[
            Callable[[TimelineFilmstripSampleDelivery], None],
            TimelineFilmstripSampleDelivery,
        ]
    ] | None:
        """Serve one cell from the derived caches or return ``None``.

        Memory first, then the bounded on-disk cache. Both are only trusted
        after the current file revision is re-proven on this worker thread, so
        a changed file can never be served from stale derived pixels. The
        returned list may be empty when the work was revoked meanwhile; that
        still means the cell is resolved and no decoder should run for it.
        """

        cached = self._peek_cached(identity)
        if cached is not None:
            if not self._cached_revision_is_current(identity):
                self._drop_cached(identity)
                return None
            return self._record_sample(work, identity, cached)
        if self._disk_cache is None:
            return None
        if not self._cached_revision_is_current(identity):
            # The file changed or disappeared since it was observed: decode
            # (and fail honestly) instead of trusting a derived file.
            return None
        restored = self._read_disk_cached(identity)
        if restored is None:
            return None
        self._store(identity, restored)
        return self._record_sample(work, identity, restored)

    def _peek_cached(
        self,
        identity: TimelineFilmstripSampleIdentity,
    ) -> TimelineFilmstripSampleArtifact | None:
        with self._lock:
            return self._cache.get(identity)

    def _drop_cached(
        self,
        identity: TimelineFilmstripSampleIdentity,
    ) -> None:
        with self._lock:
            existing = self._cache.pop(identity, None)
            if existing is not None:
                self._cache_bytes -= existing.byte_size
                self._discard_group_member(identity)
                if self._cache_bytes < 0:
                    self._cache_bytes = 0

    def _nearby_cached_artifact(
        self,
        identity: TimelineFilmstripSampleIdentity,
        tolerance: Time,
    ) -> TimelineFilmstripSampleArtifact | None:
        """Nearest accurate cached sample of the same source group within reach.

        Only the exact same Asset/Stream/revision/presentation offset/display
        transform/display size group qualifies, so a temporary image can never
        come from another Asset, an old revision or another colour/display
        interpretation. The distance is bounded by the caller's exact
        tolerance (one planned grid step), which keeps one image from being
        stretched over arbitrary distant cells.
        """

        limit = tolerance.to_fraction()
        if limit <= 0:
            return None
        target = identity.source_presentation_time.to_fraction()
        with self._lock:
            members = self._cache_groups.get(_neighbour_group_key(identity))
            if not members:
                return None
            best: TimelineFilmstripSampleArtifact | None = None
            best_distance: Fraction | None = None
            for candidate in members:
                if candidate == identity:
                    continue
                artifact = self._cache.get(candidate)
                if (
                    artifact is None
                    or artifact.quality
                    is not TimelineFilmstripSampleQuality.ACCURATE
                ):
                    continue
                distance = abs(
                    candidate.source_presentation_time.to_fraction() - target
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
        for identity in work.identities:
            if work.cancel_event.is_set():
                break
            if identity in work.decoded or identity in work.previews:
                continue
            tolerance = _neighbour_tolerance(work, identity)
            if tolerance is None:
                continue
            nearest = self._nearby_cached_artifact(identity, tolerance)
            if nearest is None:
                continue
            artifact = replace(
                nearest,
                identity=identity,
                quality=TimelineFilmstripSampleQuality.NEIGHBOUR_PREVIEW,
                origin_identity=nearest.identity,
            )
            work.neighbour_previews.add(identity)
            callbacks.extend(
                self._record_preview(work, identity, artifact)
            )
        return callbacks

    def _disk_cache_key(
        self,
        identity: TimelineFilmstripSampleIdentity,
    ) -> str:
        return hashlib.sha256(repr(identity).encode("utf-8")).hexdigest()

    def _read_disk_cached(
        self,
        identity: TimelineFilmstripSampleIdentity,
    ) -> TimelineFilmstripSampleArtifact | None:
        """Read one accurate sample from the derived disk cache (worker only)."""

        cache = self._disk_cache
        if cache is None:
            return None
        try:
            payload = cache.read(
                self._disk_cache_key(identity),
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
        with self._lock:
            if self._closed:
                return
        try:
            published = cache.write(
                self._disk_cache_key(artifact.identity),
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
            self._store(identity, artifact)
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
        identity: TimelineFilmstripSampleIdentity,
        artifact: TimelineFilmstripSampleArtifact,
    ) -> None:
        existing = self._cache.pop(identity, None)
        if existing is not None:
            self._cache_bytes -= existing.byte_size
            self._discard_group_member(identity)
        self._cache[identity] = artifact
        self._cache_groups.setdefault(
            _neighbour_group_key(identity), set()
        ).add(identity)
        self._cache_bytes += artifact.byte_size
        while (
            len(self._cache) > self._max_cache_entries
            or self._cache_bytes > self._max_cache_bytes
        ):
            evicted_identity, evicted = self._cache.popitem(last=False)
            self._cache_bytes -= evicted.byte_size
            self._discard_group_member(evicted_identity)
        if self._cache_bytes < 0:
            self._cache_bytes = 0

    def _discard_group_member(
        self,
        identity: TimelineFilmstripSampleIdentity,
    ) -> None:
        """Drop one identity from the neighbour index (caller holds the lock)."""

        key = _neighbour_group_key(identity)
        members = self._cache_groups.get(key)
        if members is None:
            return
        members.discard(identity)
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
            if self._inflight.get(identity) is work:
                self._inflight.pop(identity, None)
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
    return (
        identity.target,
        identity.binding,
        identity.revision_signature,
        identity.presentation_offset,
        identity.display_transform,
    )


def _neighbour_group_key(
    identity: TimelineFilmstripSampleIdentity,
) -> tuple[object, ...]:
    """Source group a temporary neighbour image may be borrowed from.

    It is the decode/group key plus the exact derived raster size and sample
    implementation revision: pixels of another Asset, another revision, another
    colour/display interpretation or an incompatible raster size never qualify.
    """

    return (
        *_group_key(identity),
        identity.media_revision,
        identity.display_width_pixels,
        identity.display_height_pixels,
        identity.implementation_revision,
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
    if _neighbour_group_key(origin) != _neighbour_group_key(artifact.identity):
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
    "TIMELINE_FILMSTRIP_IMPLEMENTATION_REVISION",
    "TimelineFilmstripOwner",
    "TimelineFilmstripSampleArtifact",
    "TimelineFilmstripSampleDelivery",
    "TimelineFilmstripSampleIdentity",
    "TimelineFilmstripSamplePriority",
    "TimelineFilmstripSampleQuality",
    "TimelineFilmstripSampleRequest",
    "TimelineFilmstripSampleResult",
    "TimelineFilmstripSampleSubscription",
    "default_timeline_filmstrip_cache_root",
]
