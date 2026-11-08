"""Media-owned representative thumbnail artifacts and bounded decoding."""

from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass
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

from ._decode_budget import wait_for_background_decode_turn
from ._frame_sampling import (
    SampleDecodeCancelled,
    VideoSampleDecoder,
    VideoSampleSource,
    _signature_for_binding,
    resize_rgb_to_fit,
)
from .errors import MediaError, _media_error
from .observation_owner import MediaObservationScope
from .sample_state import (
    MediaSampleLifecycle,
    MediaSampleState,
    state_for_media_error,
)


REPRESENTATIVE_THUMBNAIL_IMPLEMENTATION_REVISION = 1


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
    state: MediaSampleState
    artifact: RepresentativeThumbnailArtifact | None = None
    failure_code: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.request, RepresentativeThumbnailRequest):
            raise TypeError("request must be a RepresentativeThumbnailRequest")
        if not isinstance(self.state, MediaSampleState):
            raise TypeError("state must be a MediaSampleState")
        if self.artifact is not None and (
            not isinstance(self.artifact, RepresentativeThumbnailArtifact)
            or self.artifact.request != self.request
        ):
            raise ValueError("artifact must belong to the exact request")
        if self.state is MediaSampleState.READY:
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
    lifecycle: MediaSampleLifecycle
    result: RepresentativeThumbnailResult

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, RepresentativeThumbnailRequest):
            raise TypeError("request must be a RepresentativeThumbnailRequest")
        if not isinstance(self.lifecycle, MediaSampleLifecycle):
            raise TypeError(
                "lifecycle must be a MediaSampleLifecycle"
            )
        if not isinstance(self.result, RepresentativeThumbnailResult):
            raise TypeError("result must be a RepresentativeThumbnailResult")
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
    subscription: RepresentativeThumbnailSubscription
    continuation: Callable[[RepresentativeThumbnailDelivery], None]
    delivery: RepresentativeThumbnailDelivery


@dataclass(slots=True)
class _Work:
    request: RepresentativeThumbnailRequest
    cancel_event: Event
    subscribers: dict[str, _Subscriber]
    future: Future[None] | None = None


# The shared sampling module owns the cooperative cancellation marker; this
# module keeps its historical private name for the owner's existing catch.
_ThumbnailDecodeCancelled = SampleDecodeCancelled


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
                    MediaSampleLifecycle.READY,
                    _result(
                        request,
                        MediaSampleState.READY,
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
                    MediaSampleLifecycle.PENDING,
                    _result(request, MediaSampleState.LOADING),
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
            MediaSampleLifecycle.CANCELLED,
            MediaSampleState.CANCELLED,
        )

    def mark_stale(
        self,
        subscription: RepresentativeThumbnailSubscription,
    ) -> bool:
        return self._terminate(
            subscription,
            MediaSampleLifecycle.STALE,
            MediaSampleState.STALE,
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
                MediaSampleLifecycle.CLOSED,
                MediaSampleState.CLOSED,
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
                state_for_media_error(error.code),
                error.code,
            )
        except Exception:
            self._finish_work(
                work,
                None,
                MediaSampleState.DECODE_FAILURE,
                "media_decode_failed",
            )
        else:
            self._finish_work(
                work,
                artifact,
                MediaSampleState.READY,
                None,
            )

    def _finish_work(
        self,
        work: _Work,
        artifact: RepresentativeThumbnailArtifact | None,
        state: MediaSampleState,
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
                        MediaSampleLifecycle.READY
                        if state is MediaSampleState.READY
                        else MediaSampleLifecycle.FAILED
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
        lifecycle: MediaSampleLifecycle,
        state: MediaSampleState,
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
    source = VideoSampleSource(
        target=request.target,
        binding=request.binding,
        revision_signature=request.revision_signature,
        presentation_offset=request.presentation_offset,
        display_transform=request.display_transform,
    )
    with VideoSampleDecoder(source, cancel_event) as decoder:
        decoder.validate_first_frame()
        # A Media Panel card thumbnail is background work: it never competes
        # with an interactive Program or Timeline decode, and it stays parked
        # while Preview pauses background decode. The wait watches this work's
        # cancel event, so cancelling an observation never blocks here.
        wait_for_background_decode_turn(cancel_event=cancel_event)
        sample = decoder.decode_at(request.source_time)
        resized, output_width, output_height = resize_rgb_to_fit(
            sample.rgb_bytes,
            sample.width_pixels,
            sample.height_pixels,
            decoder.pixel_aspect_ratio,
            request.display_transform,
            request.display_width_pixels,
            request.display_height_pixels,
            cancel_event,
        )
        decoder.ensure_revision_current()
    return RepresentativeThumbnailArtifact(
        request=request,
        source_presentation_time=sample.source_presentation_time,
        width_pixels=output_width,
        height_pixels=output_height,
        rgb_bytes=resized,
    )


def _result(
    request: RepresentativeThumbnailRequest,
    state: MediaSampleState,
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
    lifecycle: MediaSampleLifecycle,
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
    "MediaSampleLifecycle",
    "RepresentativeThumbnailOwner",
    "RepresentativeThumbnailRequest",
    "RepresentativeThumbnailResult",
    "MediaSampleState",
    "RepresentativeThumbnailSubscription",
]
