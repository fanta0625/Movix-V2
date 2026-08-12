"""Asynchronous, bounded ownership for physical media observations.

The owner deliberately knows only Core/media values.  A physical work is
shared by its immutable target/location key, while every consumer keeps an
independent subscription, scope, and continuation.
"""

from __future__ import annotations

from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from enum import Enum
import logging
from threading import Event, RLock
from typing import Callable
from uuid import uuid4

from movix.core import LocalSemanticMediaTarget

from ._expected_media_observation import (
    AssetMediaObservation,
    AssetObservedMedia,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    MediaLocationObservation,
    MediaObservationReason,
    observe_media_target,
)
from .probe import CadenceProbeMode, _MediaProbeCancelled


_LOGGER = logging.getLogger(__name__)


class MediaObservationLifecycle(str, Enum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


class MediaObservationFailureReason(str, Enum):
    UNSUPPORTED_LOCATOR = "unsupported_locator"
    TARGET_NOT_ADDRESSABLE_ON_HOST = "target_not_addressable_on_host"
    INVALID_LOCATION = "invalid_location"
    MEDIA_FILE_MISSING = "media_file_missing"
    MEDIA_ACCESS_DENIED = "media_access_denied"
    MEDIA_NOT_FILE = "media_not_file"
    MEDIA_OPEN_FAILED = "media_open_failed"
    MEDIA_PROBE_FAILED = "media_probe_failed"
    MEDIA_DEPENDENCY_MISSING = "media_dependency_missing"
    OBSERVATION_CHANGED = "observation_changed"
    CADENCE_EVIDENCE_INCOMPLETE = "cadence_evidence_incomplete"
    WORKER_FAILED = "worker_failed"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class MediaObservationScope:
    """Uninterpreted consumer identity with no app or Qt type."""

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    project_id: str
    project_revision: int
    source_context_id: str
    source_context_revision: int

    def __post_init__(self) -> None:
        for field_name in (
            "tab_id",
            "session_id",
            "runtime_id",
            "project_id",
            "source_context_id",
        ):
            _require_identity(getattr(self, field_name), field_name)
        for field_name in (
            "runtime_generation",
            "project_revision",
            "source_context_revision",
        ):
            _require_revision(getattr(self, field_name), field_name)


@dataclass(frozen=True, slots=True)
class MediaObservationRequest:
    asset_id: str
    target: LocalSemanticMediaTarget
    location: MediaLocationObservation | None
    scope: MediaObservationScope
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.FULL_SCAN

    def __post_init__(self) -> None:
        _require_identity(self.asset_id, "asset_id")
        if not isinstance(self.target, LocalSemanticMediaTarget):
            raise TypeError("target must be a LocalSemanticMediaTarget")
        if self.location is not None and not isinstance(
            self.location,
            MediaLocationObservation,
        ):
            raise TypeError("location must be a MediaLocationObservation or None")
        if not isinstance(self.scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        if self.cadence_probe_mode is not CadenceProbeMode.FULL_SCAN:
            raise ValueError(
                "MediaObservationOwner accepts only FULL_SCAN evidence"
            )

    @property
    def work_key(self) -> MediaObservationWorkKey:
        return MediaObservationWorkKey(
            target=self.target,
            resolved_location_key=(
                None
                if self.location is None
                else self.location.resolved_location_key
            ),
            cadence_probe_mode=self.cadence_probe_mode,
        )


@dataclass(frozen=True, slots=True)
class MediaObservationWorkKey:
    """Physical request identity; consumer and asset identity are excluded."""

    target: LocalSemanticMediaTarget
    resolved_location_key: str | None
    cadence_probe_mode: CadenceProbeMode

    def __post_init__(self) -> None:
        if not isinstance(self.target, LocalSemanticMediaTarget):
            raise TypeError("target must be a LocalSemanticMediaTarget")
        if self.resolved_location_key is not None:
            _require_identity(self.resolved_location_key, "resolved_location_key")
        if self.cadence_probe_mode is not CadenceProbeMode.FULL_SCAN:
            raise ValueError("MediaObservationWorkKey requires FULL_SCAN")


@dataclass(frozen=True, slots=True)
class _MediaObservationSubscription:
    subscription_id: str
    request: MediaObservationRequest
    work_key: MediaObservationWorkKey

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, MediaObservationRequest):
            raise TypeError("request must be a MediaObservationRequest")
        if self.work_key != self.request.work_key:
            raise ValueError("subscription work_key must match request")


@dataclass(frozen=True, slots=True)
class MediaObservationFailure:
    reason: MediaObservationFailureReason
    message: str

    def __post_init__(self) -> None:
        if not isinstance(self.reason, MediaObservationFailureReason):
            raise TypeError("reason must be a MediaObservationFailureReason")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("message must be a non-empty string")


@dataclass(frozen=True, slots=True)
class MediaObservationDelivery:
    """One immutable subscription result delivered to a consumer."""

    subscription_id: str
    request: MediaObservationRequest
    work_key: MediaObservationWorkKey
    lifecycle: MediaObservationLifecycle
    evidence_id: str | None
    evidence_set_id: str
    revision: int
    result: AssetMediaObservation | None = None
    failure: MediaObservationFailure | None = None

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, MediaObservationRequest):
            raise TypeError("request must be a MediaObservationRequest")
        if self.work_key != self.request.work_key:
            raise ValueError("delivery work_key must match request")
        if not isinstance(self.lifecycle, MediaObservationLifecycle):
            raise TypeError("lifecycle must be a MediaObservationLifecycle")
        _require_identity(self.evidence_set_id, "evidence_set_id")
        if isinstance(self.revision, bool) or not isinstance(self.revision, int):
            raise TypeError("revision must be an integer")
        if self.revision < 0:
            raise ValueError("revision must be non-negative")
        if self.evidence_id is not None:
            _require_identity(self.evidence_id, "evidence_id")
        if self.result is not None and not isinstance(
            self.result,
            (AssetObservedMedia, AssetUnavailableMedia, AssetUnresolvedMedia),
        ):
            raise TypeError("result must be a closed AssetMediaObservation")
        if self.result is not None and self.result.asset_id != self.request.asset_id:
            raise ValueError("delivery result asset_id must match request")
        if self.failure is not None and not isinstance(
            self.failure,
            MediaObservationFailure,
        ):
            raise TypeError("failure must be a MediaObservationFailure")
        if self.lifecycle is MediaObservationLifecycle.PENDING:
            if self.evidence_id is not None or self.result is not None or self.failure:
                raise ValueError("pending delivery cannot carry terminal evidence")
        elif self.lifecycle is MediaObservationLifecycle.READY:
            if self.evidence_id is None or not isinstance(self.result, AssetObservedMedia):
                raise ValueError("ready delivery requires complete evidence")
            if self.failure is not None:
                raise ValueError("ready delivery cannot carry failure")
        elif self.lifecycle is MediaObservationLifecycle.FAILED:
            if self.evidence_id is None or self.failure is None:
                raise ValueError("failed delivery requires typed failure evidence")
            if self.failure.reason in _TERMINAL_FAILURE_REASONS:
                raise ValueError("failed delivery cannot carry terminal reason")
            if self.result is None:
                if self.failure.reason is not MediaObservationFailureReason.WORKER_FAILED:
                    raise ValueError(
                        "failed delivery without result requires worker_failed"
                    )
            else:
                if not isinstance(
                    self.result,
                    (AssetUnavailableMedia, AssetUnresolvedMedia),
                ):
                    raise ValueError(
                        "failed delivery result must be unavailable or unresolved"
                    )
                if self.failure.reason.value != self.result.reason.value:
                    raise ValueError(
                        "failed delivery reason must match observation reason"
                    )
        else:
            expected_reason = {
                MediaObservationLifecycle.CANCELLED: MediaObservationFailureReason.CANCELLED,
                MediaObservationLifecycle.STALE: MediaObservationFailureReason.STALE,
                MediaObservationLifecycle.CLOSED: MediaObservationFailureReason.CLOSED,
            }[self.lifecycle]
            if (
                self.evidence_id is not None
                or self.result is not None
                or self.failure is None
                or self.failure.reason is not expected_reason
            ):
                raise ValueError(
                    "cancelled, stale, and closed delivery require only matching reason"
                )


@dataclass(frozen=True, slots=True)
class MediaObservationBatchRequest:
    """Frozen, exact Asset request set for one consumer observation batch."""

    requests: tuple[MediaObservationRequest, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.requests, tuple):
            raise TypeError("requests must be a tuple")
        if any(
            not isinstance(value, MediaObservationRequest)
            for value in self.requests
        ):
            raise TypeError("requests must contain MediaObservationRequest values")
        asset_ids = tuple(value.asset_id for value in self.requests)
        if asset_ids != tuple(sorted(asset_ids)):
            raise ValueError("batch requests must be sorted by asset_id")
        if len(set(asset_ids)) != len(asset_ids):
            raise ValueError("batch requests must contain unique Asset ids")
        if self.requests and any(
            value.scope != self.requests[0].scope for value in self.requests[1:]
        ):
            raise ValueError("batch requests must share one exact scope")

    @property
    def scope(self) -> MediaObservationScope | None:
        return None if not self.requests else self.requests[0].scope


@dataclass(frozen=True, slots=True)
class MediaObservationBatchSubscription:
    subscription_id: str
    request: MediaObservationBatchRequest

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, MediaObservationBatchRequest):
            raise TypeError("request must be a MediaObservationBatchRequest")


@dataclass(frozen=True, slots=True)
class MediaObservationBatchDelivery:
    """Immutable aggregate snapshot; member provenance remains per physical work."""

    subscription_id: str
    request: MediaObservationBatchRequest
    lifecycle: MediaObservationLifecycle
    evidence_set_id: str
    revision: int | None
    members: tuple[MediaObservationDelivery, ...]

    def __post_init__(self) -> None:
        _require_identity(self.subscription_id, "subscription_id")
        if not isinstance(self.request, MediaObservationBatchRequest):
            raise TypeError("request must be a MediaObservationBatchRequest")
        if not isinstance(self.lifecycle, MediaObservationLifecycle):
            raise TypeError("lifecycle must be a MediaObservationLifecycle")
        _require_identity(self.evidence_set_id, "evidence_set_id")
        if self.revision is not None:
            _require_revision(self.revision, "revision")
        if not isinstance(self.members, tuple):
            raise TypeError("members must be a tuple")
        if any(
            not isinstance(value, MediaObservationDelivery)
            for value in self.members
        ):
            raise TypeError("members must contain MediaObservationDelivery values")
        expected_asset_ids = tuple(
            value.asset_id for value in self.request.requests
        )
        actual_asset_ids = tuple(
            value.request.asset_id for value in self.members
        )
        if actual_asset_ids != expected_asset_ids:
            raise ValueError("batch members must exactly cover sorted Asset requests")
        if self.lifecycle is MediaObservationLifecycle.READY:
            if self.revision is None or any(
                value.lifecycle is not MediaObservationLifecycle.READY
                for value in self.members
            ):
                raise ValueError("ready batch requires all ready members")
        elif self.lifecycle is MediaObservationLifecycle.FAILED:
            if self.revision is None or not any(
                value.lifecycle is MediaObservationLifecycle.FAILED
                for value in self.members
            ) or any(
                value.lifecycle
                not in (
                    MediaObservationLifecycle.READY,
                    MediaObservationLifecycle.FAILED,
                )
                for value in self.members
            ):
                raise ValueError("failed batch requires terminal ready or failed members")
        elif self.revision is not None:
            raise ValueError("non-final batch lifecycle cannot carry a revision")


@dataclass(slots=True)
class _Subscriber:
    subscription: _MediaObservationSubscription
    continuation: Callable[[MediaObservationDelivery], None] | None
    delivery: MediaObservationDelivery


@dataclass(slots=True)
class _Work:
    key: MediaObservationWorkKey
    request: MediaObservationRequest
    evidence_set_id: str
    cancel_event: Event
    subscribers: dict[str, _Subscriber]
    future: Future[None] | None = None


@dataclass(slots=True)
class _Batch:
    subscription: MediaObservationBatchSubscription
    continuation: Callable[[MediaObservationBatchDelivery], None] | None
    evidence_set_id: str
    child_subscriptions: dict[str, _MediaObservationSubscription]
    members: dict[str, MediaObservationDelivery]
    delivery: MediaObservationBatchDelivery | None


class MediaObservationOwner:
    """The single async physical-observation owner for one Workspace."""

    def __init__(self, *, max_workers: int = 2) -> None:
        if isinstance(max_workers, bool) or not isinstance(max_workers, int):
            raise TypeError("max_workers must be an integer")
        if max_workers < 1 or max_workers > 8:
            raise ValueError("max_workers must be between 1 and 8")
        self._lock = RLock()
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="movix-media-observation",
        )
        self._max_workers = max_workers
        self._works: dict[MediaObservationWorkKey, _Work] = {}
        self._subscribers: dict[str, _Subscriber] = {}
        self._batches: dict[str, _Batch] = {}
        self._revision = 0
        self._batch_revision = 0
        self._closed = False

    @property
    def worker_limit(self) -> int:
        return self._max_workers

    @property
    def revision(self) -> int:
        with self._lock:
            return self._revision

    @property
    def batch_revision(self) -> int:
        with self._lock:
            return self._batch_revision

    @property
    def active_work_count(self) -> int:
        with self._lock:
            return len(self._works)

    @property
    def active_subscription_count(self) -> int:
        with self._lock:
            return sum(
                1
                for subscriber in self._subscribers.values()
                if subscriber.delivery.lifecycle is MediaObservationLifecycle.PENDING
            )

    @property
    def active_batch_count(self) -> int:
        with self._lock:
            return sum(
                1
                for batch in self._batches.values()
                if batch.delivery is not None
                and batch.delivery.lifecycle is MediaObservationLifecycle.PENDING
            )

    @property
    def closed(self) -> bool:
        with self._lock:
            return self._closed

    def subscribe_batch(
        self,
        request: MediaObservationBatchRequest,
        continuation: Callable[[MediaObservationBatchDelivery], None],
    ) -> MediaObservationBatchSubscription:
        if not isinstance(request, MediaObservationBatchRequest):
            raise TypeError("request must be a MediaObservationBatchRequest")
        if not callable(continuation):
            raise TypeError("continuation must be callable")
        subscription = MediaObservationBatchSubscription(
            subscription_id=f"media-batch-subscription-{uuid4().hex}",
            request=request,
        )
        callback: Callable[[MediaObservationBatchDelivery], None] | None = None
        delivery: MediaObservationBatchDelivery | None = None
        with self._lock:
            self._ensure_open()
            batch = _Batch(
                subscription=subscription,
                continuation=continuation,
                evidence_set_id=f"media-batch-evidence-set-{uuid4().hex}",
                child_subscriptions={},
                members={},
                delivery=None,
            )
            self._batches[subscription.subscription_id] = batch
            for request_item in request.requests:
                child = self._subscribe_work_locked(
                    request_item,
                    lambda value, batch_id=subscription.subscription_id: self._on_batch_member(
                        batch_id,
                        value,
                    ),
                    start=False,
                )
                batch.child_subscriptions[request_item.asset_id] = child
                subscriber = self._subscribers.get(child.subscription_id)
                if subscriber is not None:
                    batch.members[request_item.asset_id] = subscriber.delivery
            batch.delivery = _batch_delivery(
                batch,
                MediaObservationLifecycle.PENDING,
                revision=None,
            )
            children_to_start = tuple(batch.child_subscriptions.values())
            if not request.requests:
                self._batch_revision += 1
                final = _batch_delivery(
                    batch,
                    MediaObservationLifecycle.READY,
                    revision=self._batch_revision,
                )
                batch.delivery = final
                callback = batch.continuation
                self._drop_batch_state_locked(batch)
                delivery = final
            for child in children_to_start:
                work = self._works.get(child.work_key)
                if work is not None and work.future is None:
                    self._start_work_locked(work)
        if callback is not None and delivery is not None:
            _invoke_batch_callback(callback, delivery)
        return subscription

    def observe_batch(
        self,
        subscription: MediaObservationBatchSubscription,
    ) -> MediaObservationBatchDelivery:
        if not isinstance(subscription, MediaObservationBatchSubscription):
            raise TypeError(
                "subscription must be a MediaObservationBatchSubscription"
            )
        with self._lock:
            batch = self._batches.get(subscription.subscription_id)
            if (
                batch is None
                or batch.subscription != subscription
                or batch.delivery is None
                or batch.delivery.lifecycle is not MediaObservationLifecycle.PENDING
            ):
                raise ValueError("subscription is not owned by this pending batch")
            return batch.delivery

    def cancel_batch(self, subscription: MediaObservationBatchSubscription) -> bool:
        return self._terminate_batch(subscription, MediaObservationLifecycle.CANCELLED)

    def mark_batch_stale(
        self,
        subscription: MediaObservationBatchSubscription,
    ) -> bool:
        return self._terminate_batch(subscription, MediaObservationLifecycle.STALE)

    def _subscribe_work_locked(
        self,
        request: MediaObservationRequest,
        continuation: Callable[[MediaObservationDelivery], None],
        *,
        start: bool = True,
    ) -> _MediaObservationSubscription:
        subscription = _MediaObservationSubscription(
            subscription_id=f"media-work-subscription-{uuid4().hex}",
            request=request,
            work_key=request.work_key,
        )
        work = self._works.get(subscription.work_key)
        if work is None:
            work = _Work(
                key=subscription.work_key,
                request=request,
                evidence_set_id=f"media-work-evidence-set-{uuid4().hex}",
                cancel_event=Event(),
                subscribers={},
            )
            self._works[subscription.work_key] = work
        delivery = _pending_delivery(subscription, work, self._revision)
        subscriber = _Subscriber(subscription, continuation, delivery)
        work.subscribers[subscription.subscription_id] = subscriber
        self._subscribers[subscription.subscription_id] = subscriber
        if start:
            self._start_work_locked(work)
        return subscription

    def _start_work_locked(self, work: _Work) -> None:
        if work.future is not None:
            return
        # The submitted task performs the finish itself, so the finish (and any
        # consumer continuation) always runs on an executor worker thread and
        # never synchronously on a caller thread while the owner lock is held.
        work.future = self._executor.submit(self._run_work_and_finish, work)

    def _observe_work(
        self,
        subscription: _MediaObservationSubscription,
    ) -> MediaObservationDelivery:
        subscriber = self._subscriber(subscription)
        with self._lock:
            return subscriber.delivery

    def _cancel_work(self, subscription: _MediaObservationSubscription) -> bool:
        return self._terminate_work(subscription, MediaObservationLifecycle.CANCELLED)

    def _mark_work_stale(self, subscription: _MediaObservationSubscription) -> bool:
        return self._terminate_work(subscription, MediaObservationLifecycle.STALE)

    def close_scope(self, scope: MediaObservationScope) -> int:
        if not isinstance(scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        with self._lock:
            subscriptions = [
                batch.subscription
                for batch in self._batches.values()
                if batch.delivery is not None
                and batch.delivery.lifecycle is MediaObservationLifecycle.PENDING
                and batch.subscription.request.scope == scope
            ]
        return sum(
            self._terminate_batch(subscription, MediaObservationLifecycle.CLOSED)
            for subscription in subscriptions
        )

    def close(self) -> None:
        with self._lock:
            subscriptions = [
                batch.subscription
                for batch in self._batches.values()
                if batch.delivery is not None
                and batch.delivery.lifecycle is MediaObservationLifecycle.PENDING
            ]
        for subscription in subscriptions:
            self._terminate_batch(subscription, MediaObservationLifecycle.CLOSED)
        with self._lock:
            if self._closed:
                return
            self._closed = True
            for work in tuple(self._works.values()):
                work.cancel_event.set()
                if work.future is not None:
                    work.future.cancel()
                work.subscribers.clear()
            self._works.clear()
            self._subscribers.clear()
            self._executor.shutdown(wait=False, cancel_futures=True)

    def _on_batch_member(
        self,
        batch_subscription_id: str,
        delivery: MediaObservationDelivery,
    ) -> None:
        callback: Callable[[MediaObservationBatchDelivery], None] | None = None
        final: MediaObservationBatchDelivery | None = None
        with self._lock:
            batch = self._batches.get(batch_subscription_id)
            if batch is None or batch.delivery is None:
                return
            if batch.delivery.lifecycle is not MediaObservationLifecycle.PENDING:
                return
            batch.members[delivery.request.asset_id] = delivery
            if any(
                value.lifecycle is MediaObservationLifecycle.PENDING
                for value in batch.members.values()
            ):
                batch.delivery = _batch_delivery(
                    batch,
                    MediaObservationLifecycle.PENDING,
                    revision=None,
                )
                return
            self._batch_revision += 1
            lifecycle = (
                MediaObservationLifecycle.FAILED
                if any(
                    value.lifecycle is MediaObservationLifecycle.FAILED
                    for value in batch.members.values()
                )
                else MediaObservationLifecycle.READY
            )
            final = _batch_delivery(
                batch,
                lifecycle,
                revision=self._batch_revision,
            )
            batch.delivery = final
            callback = batch.continuation
            self._drop_batch_state_locked(batch)
        if callback is not None and final is not None:
            _invoke_batch_callback(callback, final)

    def _terminate_batch(
        self,
        subscription: MediaObservationBatchSubscription,
        lifecycle: MediaObservationLifecycle,
    ) -> bool:
        if lifecycle not in (
            MediaObservationLifecycle.CANCELLED,
            MediaObservationLifecycle.STALE,
            MediaObservationLifecycle.CLOSED,
        ):
            raise ValueError("termination lifecycle is not cancellable")
        child_callbacks: list[
            tuple[Callable[[MediaObservationDelivery], None], MediaObservationDelivery]
        ] = []
        callback: Callable[[MediaObservationBatchDelivery], None] | None = None
        final: MediaObservationBatchDelivery | None = None
        with self._lock:
            batch = self._batches.get(subscription.subscription_id)
            if (
                batch is None
                or batch.subscription != subscription
                or batch.delivery is None
                or batch.delivery.lifecycle is not MediaObservationLifecycle.PENDING
            ):
                return False
            for asset_id, child in batch.child_subscriptions.items():
                terminated = self._terminate_work_locked(child, lifecycle)
                if terminated is None:
                    continue
                delivery, child_callback = terminated
                batch.members[asset_id] = delivery
                if child_callback is not None:
                    child_callbacks.append((child_callback, delivery))
            final = _batch_delivery(batch, lifecycle, revision=None)
            batch.delivery = final
            callback = batch.continuation
            self._drop_batch_state_locked(batch)
        _invoke_callbacks(child_callbacks)
        if callback is not None and final is not None:
            _invoke_batch_callback(callback, final)
        return True

    def _drop_batch_state_locked(self, batch: _Batch) -> None:
        """Drop owner-held batch state after publishing its immutable snapshot."""
        self._batches.pop(batch.subscription.subscription_id, None)
        batch.continuation = None
        batch.child_subscriptions.clear()
        batch.members.clear()

    def _run_work(self, work: _Work) -> AssetMediaObservation:
        if work.cancel_event.is_set():
            raise CancelledError()
        try:
            observation = observe_media_target(
                "media-observation-work",
                work.request.target,
                location=work.request.location,
                cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
                cancel_event=work.cancel_event,
            )
        except _MediaProbeCancelled as error:
            raise CancelledError() from error
        if work.cancel_event.is_set():
            raise CancelledError()
        return observation

    def _run_work_and_finish(self, work: _Work) -> None:
        try:
            observation = self._run_work(work)
        except CancelledError:
            # Cancellation always removes the work from _works first, so there
            # is no delivery to publish for a cancelled work.
            return
        except Exception:
            _LOGGER.exception("Media observation worker failed")
            observation = None
        self._finish_work(work, observation)

    def _finish_work(
        self,
        work: _Work,
        observation: AssetMediaObservation | None,
    ) -> None:
        callbacks: list[tuple[Callable[[MediaObservationDelivery], None], MediaObservationDelivery]] = []
        with self._lock:
            if self._closed or self._works.get(work.key) is not work:
                return
            if not work.subscribers:
                self._works.pop(work.key, None)
                return
            failure = (
                None
                if observation is not None
                else MediaObservationFailure(
                    MediaObservationFailureReason.WORKER_FAILED,
                    "Media observation worker failed",
                )
            )
            self._revision += 1
            revision = self._revision
            evidence_id = f"media-evidence-{uuid4().hex}"
            subscribers = tuple(work.subscribers.values())
            self._works.pop(work.key, None)
            for subscriber in subscribers:
                request = subscriber.subscription.request
                try:
                    result = (
                        _retarget_observation(observation, request)
                        if observation is not None
                        else None
                    )
                    if isinstance(result, AssetObservedMedia):
                        delivery = _terminal_delivery(
                            subscriber.subscription,
                            work,
                            MediaObservationLifecycle.READY,
                            revision,
                            evidence_id=evidence_id,
                            result=result,
                        )
                    else:
                        typed_failure = failure or _failure_from_observation(result)
                        delivery = _terminal_delivery(
                            subscriber.subscription,
                            work,
                            MediaObservationLifecycle.FAILED,
                            revision,
                            evidence_id=evidence_id,
                            result=result,
                            failure=typed_failure,
                        )
                except Exception:
                    _LOGGER.exception("Media observation delivery construction failed")
                    delivery = _terminal_delivery(
                        subscriber.subscription,
                        work,
                        MediaObservationLifecycle.FAILED,
                        revision,
                        evidence_id=evidence_id,
                        failure=MediaObservationFailure(
                            MediaObservationFailureReason.WORKER_FAILED,
                            "Media observation worker failed",
                        ),
                    )
                subscriber.delivery = delivery
                if subscriber.continuation is not None:
                    callbacks.append((subscriber.continuation, delivery))
                subscriber.continuation = None
                work.subscribers.pop(subscriber.subscription.subscription_id, None)
                self._subscribers.pop(subscriber.subscription.subscription_id, None)
        _invoke_callbacks(callbacks)

    def _terminate_work(
        self,
        subscription: _MediaObservationSubscription,
        lifecycle: MediaObservationLifecycle,
    ) -> bool:
        if lifecycle not in (
            MediaObservationLifecycle.CANCELLED,
            MediaObservationLifecycle.STALE,
            MediaObservationLifecycle.CLOSED,
        ):
            raise ValueError("termination lifecycle is not cancellable")
        callback: Callable[[MediaObservationDelivery], None] | None = None
        delivery: MediaObservationDelivery | None = None
        with self._lock:
            terminated = self._terminate_work_locked(subscription, lifecycle)
            if terminated is None:
                return False
            delivery, callback = terminated
        if callback is not None and delivery is not None:
            _invoke_callbacks(((callback, delivery),))
        return True

    def _terminate_work_locked(
        self,
        subscription: _MediaObservationSubscription,
        lifecycle: MediaObservationLifecycle,
    ) -> tuple[
        MediaObservationDelivery,
        Callable[[MediaObservationDelivery], None] | None,
    ] | None:
        subscriber = self._subscribers.get(subscription.subscription_id)
        if (
            subscriber is None
            or subscriber.subscription != subscription
            or subscriber.delivery.lifecycle is not MediaObservationLifecycle.PENDING
        ):
            return None
        work = self._works.get(subscription.work_key)
        if work is None:
            return None
        work.subscribers.pop(subscription.subscription_id, None)
        reason = MediaObservationFailureReason(lifecycle.value)
        delivery = _terminal_delivery(
            subscription,
            work,
            lifecycle,
            self._revision,
            reason=reason,
            message=f"Media observation {lifecycle.value}",
        )
        subscriber.delivery = delivery
        callback = subscriber.continuation
        subscriber.continuation = None
        self._subscribers.pop(subscription.subscription_id, None)
        if not work.subscribers:
            work.cancel_event.set()
            self._works.pop(work.key, None)
            if work.future is not None:
                work.future.cancel()
        return delivery, callback

    def _subscriber(self, subscription: _MediaObservationSubscription) -> _Subscriber:
        if not isinstance(subscription, _MediaObservationSubscription):
            raise TypeError("subscription must be an owner-internal work subscription")
        with self._lock:
            subscriber = self._subscribers.get(subscription.subscription_id)
            if (
                subscriber is None
                or subscriber.subscription != subscription
                or subscriber.delivery.lifecycle is not MediaObservationLifecycle.PENDING
            ):
                raise ValueError("subscription is not owned by this owner")
            return subscriber

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("MediaObservationOwner is closed")


def _pending_delivery(
    subscription: _MediaObservationSubscription,
    work: _Work,
    revision: int,
) -> MediaObservationDelivery:
    return MediaObservationDelivery(
        subscription_id=subscription.subscription_id,
        request=subscription.request,
        work_key=subscription.work_key,
        lifecycle=MediaObservationLifecycle.PENDING,
        evidence_id=None,
        evidence_set_id=work.evidence_set_id,
        revision=revision,
    )


def _terminal_delivery(
    subscription: _MediaObservationSubscription,
    work: _Work,
    lifecycle: MediaObservationLifecycle,
    revision: int,
    *,
    evidence_id: str | None = None,
    result: AssetMediaObservation | None = None,
    failure: MediaObservationFailure | None = None,
    reason: MediaObservationFailureReason | None = None,
    message: str | None = None,
) -> MediaObservationDelivery:
    if failure is None and reason is not None:
        failure = MediaObservationFailure(reason, message or reason.value)
    return MediaObservationDelivery(
        subscription_id=subscription.subscription_id,
        request=subscription.request,
        work_key=subscription.work_key,
        lifecycle=lifecycle,
        evidence_id=(
            evidence_id
            if evidence_id is not None
            else (
                None
                if lifecycle in (
                    MediaObservationLifecycle.CANCELLED,
                    MediaObservationLifecycle.STALE,
                    MediaObservationLifecycle.CLOSED,
                )
                else f"media-evidence-{uuid4().hex}"
            )
        ),
        evidence_set_id=work.evidence_set_id,
        revision=revision,
        result=result,
        failure=failure,
    )


def _batch_delivery(
    batch: _Batch,
    lifecycle: MediaObservationLifecycle,
    *,
    revision: int | None,
) -> MediaObservationBatchDelivery:
    return MediaObservationBatchDelivery(
        subscription_id=batch.subscription.subscription_id,
        request=batch.subscription.request,
        lifecycle=lifecycle,
        evidence_set_id=batch.evidence_set_id,
        revision=revision,
        members=tuple(
            batch.members[request.asset_id]
            for request in batch.subscription.request.requests
        ),
    )


def _retarget_observation(
    observation: AssetMediaObservation,
    request: MediaObservationRequest,
) -> AssetMediaObservation:
    if isinstance(observation, AssetObservedMedia):
        return replace(
            observation,
            asset_id=request.asset_id,
            location=request.location or observation.location,
        )
    if isinstance(observation, (AssetUnavailableMedia, AssetUnresolvedMedia)):
        return replace(
            observation,
            asset_id=request.asset_id,
            location=(
                request.location
                if observation.location is not None
                else None
            ),
        )
    raise TypeError("observation must be a closed AssetMediaObservation")


def _failure_from_observation(
    observation: AssetMediaObservation | None,
) -> MediaObservationFailure:
    if observation is None:
        return MediaObservationFailure(
            MediaObservationFailureReason.WORKER_FAILED,
            "Media observation worker failed",
        )
    if isinstance(observation, (AssetUnavailableMedia, AssetUnresolvedMedia)):
        reason = MediaObservationFailureReason(observation.reason.value)
        return MediaObservationFailure(reason, observation.reason.value)
    raise TypeError("ready observation cannot be converted to failure")


def _invoke_callbacks(
    callbacks: tuple[
        tuple[Callable[[MediaObservationDelivery], None], MediaObservationDelivery],
        ...,
    ]
    | list[tuple[Callable[[MediaObservationDelivery], None], MediaObservationDelivery]],
) -> None:
    for continuation, delivery in callbacks:
        try:
            continuation(delivery)
        except Exception:
            # A consumer continuation cannot corrupt owner state or worker reuse.
            _LOGGER.exception("Media observation continuation failed")


def _invoke_batch_callback(
    continuation: Callable[[MediaObservationBatchDelivery], None],
    delivery: MediaObservationBatchDelivery,
) -> None:
    try:
        continuation(delivery)
    except Exception:
        _LOGGER.exception("Media observation batch continuation failed")


def _require_identity(value: object, field_name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")


def _require_revision(value: object, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(
            f"{field_name} must be a non-bool non-negative integer"
        )


_TERMINAL_FAILURE_REASONS = frozenset(
    {
        MediaObservationFailureReason.CANCELLED,
        MediaObservationFailureReason.STALE,
        MediaObservationFailureReason.CLOSED,
    }
)


__all__ = [
    "MediaObservationBatchDelivery",
    "MediaObservationBatchRequest",
    "MediaObservationBatchSubscription",
    "MediaObservationDelivery",
    "MediaObservationFailure",
    "MediaObservationFailureReason",
    "MediaObservationLifecycle",
    "MediaObservationOwner",
    "MediaObservationRequest",
    "MediaObservationScope",
    "MediaObservationWorkKey",
]
