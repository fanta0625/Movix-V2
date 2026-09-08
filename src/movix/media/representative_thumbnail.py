"""Media-owned representative thumbnail artifacts and bounded decoding."""

from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
import os
from pathlib import Path
from stat import S_ISREG
from threading import Event, RLock
from types import ModuleType
from typing import Any, Callable
from uuid import uuid4

from movix.core import (
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    VideoDisplayTransform,
)

from ._pyav import (
    _display_transform,
    _frame_display_matrix,
    _frame_presentation_time,
    _load_pyav,
    _stream_header,
)
from .errors import MediaError, _media_error
from .observation_owner import MediaObservationScope
from .playback_audio import select_bound_pyav_stream


REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION = 1


class RepresentativeThumbnailState(str, Enum):
    """Closed presentation state for one representative thumbnail request."""

    LOADING = "loading"
    READY = "ready"
    AUDIO_ONLY = "audio_only"
    NO_REPRESENTATIVE_STREAM = "no_representative_stream"
    OFFLINE = "offline"
    CHANGED = "changed"
    UNBOUND = "unbound"
    BINDING_MISMATCH = "binding_mismatch"
    UNSUPPORTED = "unsupported"
    DECODE_FAILURE = "decode_failure"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


class RepresentativeThumbnailLifecycle(str, Enum):
    """Delivery lifecycle owned by the bounded thumbnail service."""

    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class RepresentativeThumbnailRequest:
    """Immutable identity for one exact representative image request."""

    scope: MediaObservationScope
    asset_id: str
    stream_id: str
    target: LocalSemanticMediaTarget
    binding: ContainerStreamBinding
    media_revision: int
    revision_signature: ExpectedMediaBaseline
    source_time: Time
    presentation_offset: Time
    display_transform: VideoDisplayTransform
    display_width_pixels: int
    display_height_pixels: int
    implementation_revision: int

    def __post_init__(self) -> None:
        if not isinstance(self.scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        _require_identity(self.asset_id, "asset_id")
        _require_identity(self.stream_id, "stream_id")
        if not isinstance(self.target, LocalSemanticMediaTarget):
            raise TypeError("target must be a LocalSemanticMediaTarget")
        if not isinstance(self.binding, ContainerStreamBinding):
            raise TypeError("binding must be a ContainerStreamBinding")
        if self.binding.kind is not StreamKind.VIDEO:
            raise _media_error(
                "media_binding_kind_mismatch",
                "Representative thumbnail binding must be video",
            )
        _require_revision(self.media_revision, "media_revision")
        if not isinstance(self.revision_signature, ExpectedMediaBaseline):
            raise TypeError(
                "revision_signature must be an ExpectedMediaBaseline"
            )
        if not isinstance(self.source_time, Time):
            raise TypeError("source_time must be a Time")
        if not isinstance(self.presentation_offset, Time):
            raise TypeError("presentation_offset must be a Time")
        if self.source_time < self.presentation_offset:
            raise ValueError(
                "source_time must be on the Asset presentation timeline"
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
            raise _media_error(
                "media_binding_mismatch",
                "Fresh observation does not contain the requested "
                "video binding",
                container_stream_index=self.binding.container_stream_index,
            )
        if signature.presentation_offset != self.presentation_offset:
            raise _media_error(
                "media_revision_changed",
                "Requested presentation offset differs from fresh observation",
                container_stream_index=self.binding.container_stream_index,
            )
        if signature.display_transform != self.display_transform:
            raise _media_error(
                "media_revision_changed",
                "Requested display transform differs from fresh observation",
                container_stream_index=self.binding.container_stream_index,
            )


@dataclass(frozen=True, slots=True)
class RepresentativeThumbnailArtifact:
    """Qt-free RGB artifact paired with its complete request identity."""

    request: RepresentativeThumbnailRequest
    source_presentation_time: Time
    width_pixels: int
    height_pixels: int
    rgb_bytes: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.request, RepresentativeThumbnailRequest):
            raise TypeError("request must be a RepresentativeThumbnailRequest")
        if not isinstance(self.source_presentation_time, Time):
            raise TypeError("source_presentation_time must be a Time")
        if self.source_presentation_time < Time.zero():
            raise ValueError("source_presentation_time must be non-negative")
        _require_positive_pixels(self.width_pixels, "width_pixels")
        _require_positive_pixels(self.height_pixels, "height_pixels")
        if not isinstance(self.rgb_bytes, bytes):
            raise TypeError("rgb_bytes must be bytes")
        expected_size = self.width_pixels * self.height_pixels * 3
        if len(self.rgb_bytes) != expected_size:
            raise ValueError("rgb_bytes must contain exactly RGB24 pixels")

    @property
    def asset_id(self) -> str:
        return self.request.asset_id

    @property
    def stream_id(self) -> str:
        return self.request.stream_id

    @property
    def binding(self) -> ContainerStreamBinding:
        return self.request.binding

    @property
    def media_revision(self) -> int:
        return self.request.media_revision

    @property
    def implementation_revision(self) -> int:
        return self.request.implementation_revision


@dataclass(frozen=True, slots=True)
class RepresentativeThumbnailResult:
    """Result that never exposes decoder exceptions or media bytes in text."""

    request: RepresentativeThumbnailRequest
    state: RepresentativeThumbnailState
    artifact: RepresentativeThumbnailArtifact | None = None
    failure_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.request, RepresentativeThumbnailRequest):
            raise TypeError("request must be a RepresentativeThumbnailRequest")
        if not isinstance(self.state, RepresentativeThumbnailState):
            raise TypeError("state must be a RepresentativeThumbnailState")
        if self.artifact is not None and (
            not isinstance(self.artifact, RepresentativeThumbnailArtifact)
            or self.artifact.request != self.request
        ):
            raise ValueError("artifact must belong to the exact request")
        if self.state is RepresentativeThumbnailState.READY:
            if self.artifact is None or self.failure_code is not None:
                raise ValueError(
                    "ready result requires an artifact and no failure"
                )
        elif self.artifact is not None:
            raise ValueError("non-ready result cannot contain an artifact")
        if self.failure_code is not None:
            _require_identity(self.failure_code, "failure_code")


@dataclass(frozen=True, slots=True)
class RepresentativeThumbnailSubscription:
    """Opaque subscription identity returned by the media thumbnail owner."""

    subscription_id: str
    request: RepresentativeThumbnailRequest

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, RepresentativeThumbnailRequest):
            raise TypeError("request must be a RepresentativeThumbnailRequest")


@dataclass(frozen=True, slots=True)
class RepresentativeThumbnailDelivery:
    """Immutable terminal or pending delivery for one exact subscription."""

    subscription_id: str
    request: RepresentativeThumbnailRequest
    lifecycle: RepresentativeThumbnailLifecycle
    result: RepresentativeThumbnailResult

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, RepresentativeThumbnailRequest):
            raise TypeError("request must be a RepresentativeThumbnailRequest")
        if not isinstance(self.lifecycle, RepresentativeThumbnailLifecycle):
            raise TypeError(
                "lifecycle must be a RepresentativeThumbnailLifecycle"
            )
        if not isinstance(self.result, RepresentativeThumbnailResult):
            raise TypeError("result must be a RepresentativeThumbnailResult")
        if self.result.request != self.request:
            raise ValueError("delivery result must belong to its request")
        if self.lifecycle is RepresentativeThumbnailLifecycle.PENDING:
            if self.result.state is not RepresentativeThumbnailState.LOADING:
                raise ValueError("pending delivery requires loading state")
        elif self.lifecycle is RepresentativeThumbnailLifecycle.READY:
            if self.result.state is not RepresentativeThumbnailState.READY:
                raise ValueError("ready delivery requires ready state")
        elif self.lifecycle is RepresentativeThumbnailLifecycle.FAILED:
            if self.result.state in {
                RepresentativeThumbnailState.LOADING,
                RepresentativeThumbnailState.READY,
            }:
                raise ValueError(
                    "failed delivery requires a terminal failure state"
                )
        elif self.result.state not in {
            RepresentativeThumbnailState.CANCELLED,
            RepresentativeThumbnailState.STALE,
            RepresentativeThumbnailState.CLOSED,
        }:
            raise ValueError("terminated delivery requires its matching state")


@dataclass(slots=True)
class _Subscriber:
    subscription: RepresentativeThumbnailSubscription
    continuation: Callable[[RepresentativeThumbnailDelivery], None]
    delivery: RepresentativeThumbnailDelivery


@dataclass(slots=True)
class _Work:
    request: RepresentativeThumbnailRequest
    cancel_event: Event
    subscribers: dict[str, _Subscriber]
    future: Future[None] | None = None


class _ThumbnailDecodeCancelled(Exception):
    """Internal cooperative cancellation marker."""


class RepresentativeThumbnailOwner:
    """Workspace-shared owner for bounded thumbnail artifacts."""

    def __init__(
        self,
        *,
        max_workers: int = 1,
        max_cache_entries: int = 128,
    ) -> None:
        if isinstance(max_workers, bool) or not isinstance(max_workers, int):
            raise TypeError("max_workers must be an integer")
        if max_workers < 1 or max_workers > 2:
            raise ValueError("max_workers must be between 1 and 2")
        if (
            isinstance(max_cache_entries, bool)
            or not isinstance(max_cache_entries, int)
            or max_cache_entries < 1
        ):
            raise ValueError("max_cache_entries must be a positive integer")
        self._lock = RLock()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="movix-media-thumbnail",
        )
        self._max_workers = max_workers
        self._max_cache_entries = max_cache_entries
        self._cache: OrderedDict[
            RepresentativeThumbnailRequest,
            RepresentativeThumbnailArtifact,
        ] = OrderedDict()
        self._works: dict[RepresentativeThumbnailRequest, _Work] = {}
        self._subscribers: dict[str, _Subscriber] = {}
        self._closed = False

    @property
    def worker_limit(self) -> int:
        return self._max_workers

    @property
    def cache_capacity(self) -> int:
        return self._max_cache_entries

    @property
    def cache_size(self) -> int:
        with self._lock:
            return len(self._cache)

    @property
    def active_work_count(self) -> int:
        with self._lock:
            return len(self._works)

    @property
    def active_subscription_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    def subscribe(
        self,
        request: RepresentativeThumbnailRequest,
        continuation: Callable[[RepresentativeThumbnailDelivery], None],
    ) -> RepresentativeThumbnailSubscription:
        if not isinstance(request, RepresentativeThumbnailRequest):
            raise TypeError("request must be a RepresentativeThumbnailRequest")
        if not callable(continuation):
            raise TypeError("continuation must be callable")
        subscription = RepresentativeThumbnailSubscription(
            subscription_id=f"media-thumbnail-subscription-{uuid4().hex}",
            request=request,
        )
        callback: (
            Callable[[RepresentativeThumbnailDelivery], None] | None
        ) = None
        delivery: RepresentativeThumbnailDelivery | None = None
        with self._lock:
            self._ensure_open()
            cached = self._cache.pop(request, None)
            if cached is not None:
                self._cache[request] = cached
                delivery = _delivery(
                    subscription,
                    RepresentativeThumbnailLifecycle.READY,
                    _result(
                        request,
                        RepresentativeThumbnailState.READY,
                        artifact=cached,
                    ),
                )
                callback = continuation
            else:
                work = self._works.get(request)
                if work is None:
                    work = _Work(request, Event(), {})
                    self._works[request] = work
                pending = _delivery(
                    subscription,
                    RepresentativeThumbnailLifecycle.PENDING,
                    _result(request, RepresentativeThumbnailState.LOADING),
                )
                subscriber = _Subscriber(subscription, continuation, pending)
                work.subscribers[subscription.subscription_id] = subscriber
                self._subscribers[subscription.subscription_id] = subscriber
                if work.future is None:
                    work.future = self._executor.submit(
                        self._run_work_and_finish,
                        work,
                    )
        if callback is not None and delivery is not None:
            _invoke_callback(callback, delivery)
        return subscription

    def observe(
        self,
        subscription: RepresentativeThumbnailSubscription,
    ) -> RepresentativeThumbnailDelivery:
        if not isinstance(subscription, RepresentativeThumbnailSubscription):
            raise TypeError(
                "subscription must be a RepresentativeThumbnailSubscription"
            )
        with self._lock:
            subscriber = self._subscribers.get(subscription.subscription_id)
            if (
                subscriber is None
                or subscriber.subscription != subscription
            ):
                raise ValueError(
                    "subscription is not owned by a pending thumbnail"
                )
            return subscriber.delivery

    def cancel(self, subscription: RepresentativeThumbnailSubscription) -> bool:
        return self._terminate(
            subscription,
            RepresentativeThumbnailLifecycle.CANCELLED,
            RepresentativeThumbnailState.CANCELLED,
        )

    def mark_stale(
        self,
        subscription: RepresentativeThumbnailSubscription,
    ) -> bool:
        return self._terminate(
            subscription,
            RepresentativeThumbnailLifecycle.STALE,
            RepresentativeThumbnailState.STALE,
        )

    def close_scope(self, scope: MediaObservationScope) -> int:
        if not isinstance(scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        with self._lock:
            subscriptions = tuple(
                subscriber.subscription
                for subscriber in self._subscribers.values()
                if subscriber.subscription.request.scope == scope
            )
        return sum(
            self._terminate(
                subscription,
                RepresentativeThumbnailLifecycle.CLOSED,
                RepresentativeThumbnailState.CLOSED,
            )
            for subscription in subscriptions
        )

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def close(self) -> None:
        with self._lock:
            subscriptions = tuple(
                subscriber.subscription
                for subscriber in self._subscribers.values()
            )
        for subscription in subscriptions:
            self._terminate(
                subscription,
                RepresentativeThumbnailLifecycle.CLOSED,
                RepresentativeThumbnailState.CLOSED,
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
            self._subscribers.clear()
            self._cache.clear()
            self._executor.shutdown(wait=False, cancel_futures=True)

    def _run_work_and_finish(self, work: _Work) -> None:
        try:
            artifact = _decode_representative_thumbnail(
                work.request,
                work.cancel_event,
            )
        except (_ThumbnailDecodeCancelled, CancelledError):
            return
        except MediaError as error:
            self._finish_work(
                work,
                None,
                _state_for_error(error.code),
                error.code,
            )
        except Exception:
            self._finish_work(
                work,
                None,
                RepresentativeThumbnailState.DECODE_FAILURE,
                "media_decode_failed",
            )
        else:
            self._finish_work(
                work,
                artifact,
                RepresentativeThumbnailState.READY,
                None,
            )

    def _finish_work(
        self,
        work: _Work,
        artifact: RepresentativeThumbnailArtifact | None,
        state: RepresentativeThumbnailState,
        failure_code: str | None,
    ) -> None:
        callbacks: list[
            tuple[
                Callable[[RepresentativeThumbnailDelivery], None],
                RepresentativeThumbnailDelivery,
            ]
        ] = []
        with self._lock:
            if self._closed or self._works.get(work.request) is not work:
                return
            self._works.pop(work.request, None)
            if artifact is not None:
                self._cache[work.request] = artifact
                self._cache.move_to_end(work.request)
                while len(self._cache) > self._max_cache_entries:
                    self._cache.popitem(last=False)
            subscribers = tuple(work.subscribers.values())
            work.subscribers.clear()
            for subscriber in subscribers:
                self._subscribers.pop(
                    subscriber.subscription.subscription_id,
                    None,
                )
                delivery = _delivery(
                    subscriber.subscription,
                    (
                        RepresentativeThumbnailLifecycle.READY
                        if state is RepresentativeThumbnailState.READY
                        else RepresentativeThumbnailLifecycle.FAILED
                    ),
                    _result(
                        work.request,
                        state,
                        artifact=artifact,
                        failure_code=failure_code,
                    ),
                )
                callbacks.append((subscriber.continuation, delivery))
        for callback, delivery in callbacks:
            _invoke_callback(callback, delivery)

    def _terminate(
        self,
        subscription: RepresentativeThumbnailSubscription,
        lifecycle: RepresentativeThumbnailLifecycle,
        state: RepresentativeThumbnailState,
    ) -> bool:
        if not isinstance(subscription, RepresentativeThumbnailSubscription):
            raise TypeError(
                "subscription must be a RepresentativeThumbnailSubscription"
            )
        with self._lock:
            subscriber = self._subscribers.pop(
                subscription.subscription_id,
                None,
            )
            if (
                subscriber is None
                or subscriber.subscription != subscription
            ):
                return False
            work = self._works.get(subscription.request)
            if work is None:
                return False
            work.subscribers.pop(subscription.subscription_id, None)
            if not work.subscribers:
                self._works.pop(subscription.request, None)
                work.cancel_event.set()
                if work.future is not None:
                    work.future.cancel()
        _invoke_callback(
            subscriber.continuation,
            _delivery(
                subscription,
                lifecycle,
                _result(subscription.request, state),
            ),
        )
        return True

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("representative thumbnail owner is closed")


def _decode_representative_thumbnail(
    request: RepresentativeThumbnailRequest,
    cancel_event: Event,
) -> RepresentativeThumbnailArtifact:
    path = _path_from_target(request.target)
    _check_cancelled(cancel_event)
    try:
        before = path.stat()
    except FileNotFoundError as error:
        raise _media_error(
            "media_file_missing",
            "Representative thumbnail media file is missing",
        ) from error
    except PermissionError as error:
        raise _media_error(
            "media_access_denied",
            "Representative thumbnail media file is inaccessible",
        ) from error
    except OSError as error:
        raise _media_error(
            "media_open_failed",
            "Representative thumbnail media file could not be inspected",
        ) from error
    if not S_ISREG(before.st_mode):
        raise _media_error(
            "media_not_file",
            "Representative thumbnail target is not a file",
        )
    _ensure_revision(request.revision_signature, before)

    av = _load_pyav()
    container = _open_input(av, path)
    try:
        _check_cancelled(cancel_event)
        stream = select_bound_pyav_stream(container, request.binding)
        header = _stream_header(stream)
        signature = _signature_for_binding(
            request.revision_signature,
            request.binding,
        )
        if signature is None:
            raise _media_error(
                "media_binding_mismatch",
                "Requested video stream is absent from fresh observation",
                container_stream_index=request.binding.container_stream_index,
            )
        _validate_current_stream(header, signature, request.binding)

        try:
            first_frame = next(container.decode(stream))
        except StopIteration as error:
            raise _media_error(
                "media_frame_unavailable",
                "Bound video stream has no decodable frame",
                container_stream_index=request.binding.container_stream_index,
            ) from error
        except (OSError, av.error.FFmpegError) as error:
            raise _media_error(
                "media_decode_failed",
                "Bound video stream could not be decoded",
                container_stream_index=request.binding.container_stream_index,
            ) from error
        _check_cancelled(cancel_event)
        _validate_first_frame(first_frame, header, signature, request.binding)

        time_base = header.time_base
        if time_base is None:
            raise _media_error(
                "media_timing_unavailable",
                "Bound video stream has no usable time base",
                container_stream_index=request.binding.container_stream_index,
            )
        target_physical_time = (
            signature.first_presentation_time.to_fraction()
            + request.source_time.to_fraction()
            - request.presentation_offset.to_fraction()
        )
        stream_start_timestamp = (
            stream.start_time
            if isinstance(stream.start_time, int)
            and not isinstance(stream.start_time, bool)
            else 0
        )
        stream_start_time = Fraction(stream_start_timestamp) * time_base
        seek_timestamp = stream_start_timestamp + _floor_fraction(
            (target_physical_time - stream_start_time) / time_base
        )
        try:
            container.seek(
                seek_timestamp,
                backward=True,
                any_frame=False,
                stream=stream,
            )
        except (OSError, av.error.FFmpegError) as error:
            raise _media_error(
                "media_seek_failed",
                "Representative thumbnail seek failed",
                container_stream_index=request.binding.container_stream_index,
            ) from error

        selected_frame: Any | None = None
        selected_time: Time | None = None
        previous_frame: Any | None = None
        previous_time: Time | None = None
        try:
            for frame in container.decode(stream):
                _check_cancelled(cancel_event)
                physical_time = _frame_presentation_time(frame)
                if physical_time is None:
                    continue
                source_time = Time.seconds(
                    physical_time
                    - signature.first_presentation_time.to_fraction()
                    + request.presentation_offset.to_fraction()
                )
                if source_time <= request.source_time:
                    previous_frame = frame
                    previous_time = source_time
                if source_time >= request.source_time:
                    if (
                        source_time == request.source_time
                        or previous_frame is None
                    ):
                        selected_frame = frame
                        selected_time = source_time
                    else:
                        selected_frame = previous_frame
                        selected_time = previous_time
                    break
        except (OSError, av.error.FFmpegError) as error:
            raise _media_error(
                "media_decode_failed",
                "Representative thumbnail frame decode failed",
                container_stream_index=request.binding.container_stream_index,
            ) from error
        if selected_frame is None and previous_frame is not None:
            selected_frame = previous_frame
            selected_time = previous_time
        if selected_frame is None or selected_time is None:
            raise _media_error(
                "media_frame_unavailable",
                "Bound video stream has no frame at the requested "
                "presentation time",
                container_stream_index=request.binding.container_stream_index,
            )
        rgb_bytes, width, height = _frame_to_rgb_bytes(selected_frame)
        if (
            width != signature.coded_width_pixels
            or height != signature.coded_height_pixels
        ):
            raise _media_error(
                "media_stream_fact_changed",
                "Decoded video dimensions differ from fresh observation",
                container_stream_index=request.binding.container_stream_index,
            )
        transformed, transformed_width, transformed_height = _transform_rgb(
            rgb_bytes,
            width,
            height,
            request.display_transform,
            cancel_event,
        )
        resized, output_width, output_height = _resize_rgb_to_fit(
            transformed,
            transformed_width,
            transformed_height,
            signature.pixel_aspect_ratio,
            request.display_transform,
            request.display_width_pixels,
            request.display_height_pixels,
            cancel_event,
        )
        _check_cancelled(cancel_event)
        try:
            after = path.stat()
        except OSError as error:
            raise _media_error(
                "media_revision_changed",
                "Media changed while decoding representative thumbnail",
            ) from error
        _ensure_revision(request.revision_signature, after)
        return RepresentativeThumbnailArtifact(
            request=request,
            source_presentation_time=selected_time,
            width_pixels=output_width,
            height_pixels=output_height,
            rgb_bytes=resized,
        )
    finally:
        container.close()


def _validate_current_stream(
    header: Any,
    signature: Any,
    binding: ContainerStreamBinding,
) -> None:
    if header.container_stream_index != binding.container_stream_index:
        raise _media_error(
            "media_binding_mismatch",
            "Selected physical stream index differs from the saved binding",
            container_stream_index=binding.container_stream_index,
        )
    if header.stream_type != StreamKind.VIDEO.value:
        raise _media_error(
            "media_binding_kind_mismatch",
            "Selected physical stream is not video",
            container_stream_index=binding.container_stream_index,
        )
    if header.format_stream_id != signature.format_stream_id:
        raise _media_error(
            "media_binding_mismatch",
            "Selected physical stream ID differs from fresh observation",
            container_stream_index=binding.container_stream_index,
        )
    if header.time_base != signature.time_base:
        raise _media_error(
            "media_stream_fact_changed",
            "Selected physical stream time base differs from fresh observation",
            container_stream_index=binding.container_stream_index,
        )
    if header.start_time is not None:
        header_start = Time.seconds(
            Fraction(header.start_time) * header.time_base
        )
        if header_start != signature.first_presentation_time:
            raise _media_error(
                "media_stream_fact_changed",
                "Selected physical stream start differs from fresh observation",
                container_stream_index=binding.container_stream_index,
            )
    for field_name in (
        "coded_width_pixels",
        "coded_height_pixels",
        "pixel_aspect_ratio",
    ):
        if getattr(header, field_name) != getattr(signature, field_name):
            raise _media_error(
                "media_stream_fact_changed",
                "Selected physical stream dimensions differ from fresh "
                "observation",
                container_stream_index=binding.container_stream_index,
            )
    actual_duration = None
    if header.duration is not None:
        actual_duration = Time.seconds(
            Fraction(header.duration) * header.time_base
        )
    if actual_duration != signature.duration:
        raise _media_error(
            "media_stream_fact_changed",
            "Selected physical stream duration differs from fresh "
            "observation",
            container_stream_index=binding.container_stream_index,
        )


def _validate_first_frame(
    frame: Any,
    header: Any,
    signature: Any,
    binding: ContainerStreamBinding,
) -> None:
    matrix = _frame_display_matrix(frame, binding.container_stream_index)
    actual_transform, _diagnostics = _display_transform(
        matrix,
        header.metadata,
        binding.container_stream_index,
    )
    if actual_transform != signature.display_transform:
        raise _media_error(
            "media_stream_fact_changed",
            "Video display transform differs from fresh observation",
            container_stream_index=binding.container_stream_index,
        )
    if header.start_time is None:
        first_time = _frame_presentation_time(frame)
        if (
            first_time is None
            or Time.seconds(first_time) != signature.first_presentation_time
        ):
            raise _media_error(
                "media_timing_unavailable",
                "Video first presentation time differs from fresh observation",
                container_stream_index=binding.container_stream_index,
            )


def _frame_to_rgb_bytes(frame: Any) -> tuple[bytes, int, int]:
    try:
        rgb_frame = frame.reformat(format="rgb24")
        width = int(rgb_frame.width)
        height = int(rgb_frame.height)
        plane = rgb_frame.planes[0]
        stride = int(plane.line_size)
        payload = bytes(plane)
    except Exception as error:
        raise _media_error(
            "media_image_conversion_failed",
            "Decoded video frame could not be converted to RGB",
        ) from error
    if width <= 0 or height <= 0 or stride < width * 3:
        raise _media_error(
            "media_image_conversion_failed",
            "Decoded video frame has invalid RGB dimensions",
        )
    row_size = width * 3
    if len(payload) < stride * height:
        raise _media_error(
            "media_image_conversion_failed",
            "Decoded video frame RGB payload is incomplete",
        )
    return b"".join(
        payload[row * stride : row * stride + row_size]
        for row in range(height)
    ), width, height


def _transform_rgb(
    payload: bytes,
    width: int,
    height: int,
    transform: VideoDisplayTransform,
    cancel_event: Event,
) -> tuple[bytes, int, int]:
    if transform.mirrored_horizontally:
        mirrored = bytearray(len(payload))
        for y in range(height):
            _check_cancelled(cancel_event)
            for x in range(width):
                source = (y * width + x) * 3
                target = (y * width + width - 1 - x) * 3
                mirrored[target : target + 3] = payload[source : source + 3]
        payload = bytes(mirrored)
    rotation = transform.rotation_degrees_cw
    if rotation == 0:
        return payload, width, height
    if rotation in (90, 270):
        output_width, output_height = height, width
    else:
        output_width, output_height = width, height
    output = bytearray(output_width * output_height * 3)
    for y in range(height):
        _check_cancelled(cancel_event)
        for x in range(width):
            if rotation == 90:
                output_x, output_y = height - 1 - y, x
            elif rotation == 180:
                output_x, output_y = width - 1 - x, height - 1 - y
            else:
                output_x, output_y = y, width - 1 - x
            source = (y * width + x) * 3
            target = (output_y * output_width + output_x) * 3
            output[target : target + 3] = payload[source : source + 3]
    return bytes(output), output_width, output_height


def _resize_rgb_to_fit(
    payload: bytes,
    width: int,
    height: int,
    pixel_aspect_ratio: Fraction,
    transform: VideoDisplayTransform,
    max_width: int,
    max_height: int,
    cancel_event: Event,
) -> tuple[bytes, int, int]:
    effective_aspect_ratio = (
        pixel_aspect_ratio
        if transform.rotation_degrees_cw in (0, 180)
        else Fraction(1, 1) / pixel_aspect_ratio
    )
    display_aspect = Fraction(width, height) * effective_aspect_ratio
    if Fraction(max_width, max_height) <= display_aspect:
        output_width = max_width
        output_height = max(
            1,
            _round_fraction(Fraction(max_width, 1) / display_aspect),
        )
    else:
        output_height = max_height
        output_width = max(
            1,
            _round_fraction(Fraction(max_height, 1) * display_aspect),
        )
    if (
        output_width == width
        and output_height == height
        and effective_aspect_ratio == 1
    ):
        return payload, width, height
    resized = bytearray(output_width * output_height * 3)
    for output_y in range(output_height):
        _check_cancelled(cancel_event)
        source_y = min(height - 1, output_y * height // output_height)
        for output_x in range(output_width):
            source_x = min(width - 1, output_x * width // output_width)
            source = (source_y * width + source_x) * 3
            target = (output_y * output_width + output_x) * 3
            resized[target : target + 3] = payload[source : source + 3]
    return bytes(resized), output_width, output_height


def _path_from_target(target: LocalSemanticMediaTarget) -> Path:
    host_flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    if target.path_flavor is not host_flavor:
        raise _media_error(
            "media_target_not_addressable",
            "Representative thumbnail target is not addressable on this host",
        )
    return Path(target.normalized_absolute_path)


def _open_input(av: ModuleType, path: Path) -> Any:
    try:
        return av.open(str(path), mode="r")
    except PermissionError as error:
        raise _media_error(
            "media_access_denied",
            "Representative thumbnail media file is inaccessible",
        ) from error
    except (OSError, av.error.FFmpegError) as error:
        raise _media_error(
            "media_open_failed",
            "Representative thumbnail media file could not be opened",
        ) from error
    except Exception as error:
        raise _media_error(
            "media_open_failed",
            "Representative thumbnail media file could not be opened",
        ) from error


def _signature_for_binding(
    baseline: ExpectedMediaBaseline,
    binding: ContainerStreamBinding,
) -> Any | None:
    for signature in baseline.physical_streams:
        if signature.container_stream_index != binding.container_stream_index:
            continue
        if signature.kind is not binding.kind:
            return None
        if (
            binding.format_stream_id is not None
            and signature.format_stream_id != binding.format_stream_id
        ):
            return None
        return signature
    return None


def _ensure_revision(
    baseline: ExpectedMediaBaseline,
    stat_result: os.stat_result,
) -> None:
    identity = _file_identity(stat_result)
    if (
        stat_result.st_size != baseline.size_bytes
        or stat_result.st_mtime_ns != baseline.modified_time_ns
        or (
            baseline.file_identity is not None
            and identity != baseline.file_identity
        )
    ):
        raise _media_error(
            "media_revision_changed",
            "Media revision differs from the accepted observation",
        )


def _file_identity(stat_result: os.stat_result) -> str | None:
    device = getattr(stat_result, "st_dev", None)
    inode = getattr(stat_result, "st_ino", None)
    if (
        isinstance(device, bool)
        or not isinstance(device, int)
        or isinstance(inode, bool)
        or not isinstance(inode, int)
    ):
        return None
    return f"{device}:{inode}"


def _state_for_error(code: str) -> RepresentativeThumbnailState:
    if code in {
        "media_file_missing",
        "media_access_denied",
        "media_not_file",
        "media_target_not_addressable",
    }:
        return RepresentativeThumbnailState.OFFLINE
    if code in {"media_revision_changed", "media_stream_fact_changed"}:
        return RepresentativeThumbnailState.CHANGED
    if code in {
        "media_binding_index_missing",
        "media_binding_kind_mismatch",
        "media_binding_id_mismatch",
        "media_binding_mismatch",
    }:
        return RepresentativeThumbnailState.BINDING_MISMATCH
    if code in {
        "media_dependency_missing",
        "unsupported_display_transform",
        "media_timing_unavailable",
    }:
        return RepresentativeThumbnailState.UNSUPPORTED
    return RepresentativeThumbnailState.DECODE_FAILURE


def _result(
    request: RepresentativeThumbnailRequest,
    state: RepresentativeThumbnailState,
    *,
    artifact: RepresentativeThumbnailArtifact | None = None,
    failure_code: str | None = None,
) -> RepresentativeThumbnailResult:
    return RepresentativeThumbnailResult(
        request=request,
        state=state,
        artifact=artifact,
        failure_code=failure_code,
    )


def _delivery(
    subscription: RepresentativeThumbnailSubscription,
    lifecycle: RepresentativeThumbnailLifecycle,
    result: RepresentativeThumbnailResult,
) -> RepresentativeThumbnailDelivery:
    return RepresentativeThumbnailDelivery(
        subscription_id=subscription.subscription_id,
        request=subscription.request,
        lifecycle=lifecycle,
        result=result,
    )


def _invoke_callback(
    callback: Callable[[RepresentativeThumbnailDelivery], None],
    delivery: RepresentativeThumbnailDelivery,
) -> None:
    try:
        callback(delivery)
    except Exception:
        # Consumer callbacks are observational and must not corrupt owner state.
        return


def _check_cancelled(cancel_event: Event) -> None:
    if cancel_event.is_set():
        raise _ThumbnailDecodeCancelled()


def _floor_fraction(value: Fraction) -> int:
    return value.numerator // value.denominator


def _round_fraction(value: Fraction) -> int:
    return (value.numerator * 2 + value.denominator) // (2 * value.denominator)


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
    "REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION",
    "RepresentativeThumbnailArtifact",
    "RepresentativeThumbnailDelivery",
    "RepresentativeThumbnailLifecycle",
    "RepresentativeThumbnailOwner",
    "RepresentativeThumbnailRequest",
    "RepresentativeThumbnailResult",
    "RepresentativeThumbnailState",
    "RepresentativeThumbnailSubscription",
]
