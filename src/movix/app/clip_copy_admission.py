"""Fresh media and handle admission for pasted Timeline transitions.

Owner: movix.app. A paste that copies Timeline transitions must prove that
the exact candidate cut still binds current media and that the required
handle frames decode, before anything is committed. This module orchestrates
that proof through the two owners that already exist:

* MediaObservationOwner delivers the fresh FULL_SCAN source facts the
  read-only transition inspector and the transition editor already use;
* TransitionHandleOwner performs the cancellable background decode of the
  extreme handle samples and freezes the TransitionAdmissionIdentity.

It adds no second validator, decoder or commit path: it only sequences the
existing owners, resolves the source mapping from the exact candidate graph
the commit will publish, and delivers one immutable admission (or one typed
failure/cancel/stale) to the caller. The Router rechecks every delivered
identity immediately before the single Project transaction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
from threading import RLock
from typing import Callable
from uuid import uuid4

from movix.core import (
    CoreError,
    EntityId,
    Project,
    Time,
    Transition,
    TransitionKind,
)
from movix.editing import ProjectEditVersion, build_paste_candidate
from movix.media import (
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationBatchSubscription,
    MediaObservationLifecycle,
    MediaObservationScope,
)

from ._transition_admission import (
    TransitionAdmissionIdentity,
    TransitionHandleDelivery,
    TransitionHandleFailure,
    TransitionHandleLifecycle,
    TransitionHandleOwner,
    TransitionHandleRequest,
    TransitionHandleSubscription,
    TransitionMediaRevision,
)
from ._transition_inspection import _cut_alignment
from ._transition_media_inspection import (
    _inspect_transition_media,
    _transition_media_request,
)
from .clip_copy import (
    ClipCopyCapture,
    ClipPasteKind,
    ClipPastePlan,
    paste_edit_for_plan,
    plan_clip_duplicate,
    plan_clip_paste,
)

__all__ = (
    "ClipPasteAdmission",
    "ClipPasteAdmissionDelivery",
    "ClipPasteAdmissionFailure",
    "ClipPasteAdmissionLifecycle",
    "ClipPasteAdmissionRequest",
    "ClipPasteAdmissionRunner",
    "begin_clip_paste_admission",
    "clip_paste_observation_scope",
    "prepare_clip_paste_admission",
    "transition_media_revisions",
)


_OBSERVATION_DELIVERY = "observation"
_HANDLE_DELIVERY = "handle"


class ClipPasteAdmissionLifecycle(str, Enum):
    READY = "ready"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


class ClipPasteAdmissionFailure(str, Enum):
    """Typed reasons a paste admission stops before any commit."""

    OBSERVATION_FAILED = "paste_admission_observation_failed"
    HANDLE_FAILED = "paste_admission_handle_failed"
    WORKER_UNAVAILABLE = "paste_admission_worker_unavailable"
    CANCELLED = "cancelled"
    STALE = "stale"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class ClipPasteAdmissionRequest:
    """Frozen admission inputs for one Paste or Duplicate.

    The request freezes the exact candidate graph the plan will publish, one
    fresh-observation batch per copied transition, the expected edit version
    and the observation scope the admission belongs to.
    """

    kind: ClipPasteKind
    session_id: EntityId
    expected: ProjectEditVersion
    scope: MediaObservationScope
    plan: ClipPastePlan
    candidate: Project
    observations: tuple[MediaObservationBatchRequest, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ClipPasteKind):
            raise TypeError("kind must be a ClipPasteKind")
        if not isinstance(self.session_id, str) or not self.session_id:
            raise ValueError("session_id must be a non-empty string")
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        if not isinstance(self.scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        if not isinstance(self.plan, ClipPastePlan):
            raise TypeError("plan must be a ClipPastePlan")
        if not isinstance(self.candidate, Project):
            raise TypeError("candidate must be a Project")
        if self.plan.kind is not self.kind:
            raise ValueError("request kind must match the plan kind")
        if self.plan.session_id != self.session_id:
            raise ValueError("request session must match the plan session")
        if self.candidate.id != self.expected.project_id:
            raise ValueError("candidate must belong to the expected Project")
        observations = tuple(self.observations)
        if any(
            not isinstance(item, MediaObservationBatchRequest)
            for item in observations
        ):
            raise TypeError("observations must be batch requests")
        if len(observations) != len(self.plan.transitions):
            raise ValueError("observations must cover every copied transition")
        object.__setattr__(self, "observations", observations)

    @property
    def digest(self) -> str:
        payload = repr(
            (
                self.kind,
                self.session_id,
                self.expected,
                self.scope,
                self.plan.digest,
                tuple(item.id for item in self.plan.transitions),
            )
        ).encode("utf-8")
        return sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class ClipPasteAdmission:
    """Delivered evidence that one frozen paste plan may commit.

    media carries the fresh observation identity each handle proof used;
    transitions carries one TransitionAdmissionIdentity per copied
    transition, rebound to the copied Clip identities and resolvable only
    against the exact candidate graph.
    """

    kind: ClipPasteKind
    request_digest: str
    session_id: EntityId
    expected: ProjectEditVersion
    scope: MediaObservationScope
    plan: ClipPastePlan
    media: tuple[TransitionMediaRevision, ...]
    transitions: tuple[TransitionAdmissionIdentity, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ClipPasteKind):
            raise TypeError("kind must be a ClipPasteKind")
        if not isinstance(self.request_digest, str) or not self.request_digest:
            raise ValueError("request_digest must be a non-empty string")
        if not isinstance(self.plan, ClipPastePlan):
            raise TypeError("plan must be a ClipPastePlan")
        if not isinstance(self.expected, ProjectEditVersion):
            raise TypeError("expected must be a ProjectEditVersion")
        media = tuple(self.media)
        if any(not isinstance(item, TransitionMediaRevision) for item in media):
            raise TypeError("media must contain TransitionMediaRevision values")
        transitions = tuple(self.transitions)
        if any(
            not isinstance(item, TransitionAdmissionIdentity)
            for item in transitions
        ):
            raise TypeError("transitions must contain admission identities")
        if [item.transition.id for item in transitions] != [
            item.id for item in self.plan.transitions
        ]:
            raise ValueError("identities must match the copied transitions")
        object.__setattr__(self, "media", media)
        object.__setattr__(self, "transitions", transitions)


@dataclass(frozen=True, slots=True)
class ClipPasteAdmissionDelivery:
    """One immutable admission result for one frozen request."""

    subscription_id: EntityId
    request: ClipPasteAdmissionRequest
    lifecycle: ClipPasteAdmissionLifecycle
    admission: ClipPasteAdmission | None = None
    failure: ClipPasteAdmissionFailure | None = None
    failure_detail: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.subscription_id, str) or not self.subscription_id:
            raise ValueError("subscription_id must be a non-empty string")
        if not isinstance(self.request, ClipPasteAdmissionRequest):
            raise TypeError("request must be a ClipPasteAdmissionRequest")
        if not isinstance(self.lifecycle, ClipPasteAdmissionLifecycle):
            raise TypeError("lifecycle must be a ClipPasteAdmissionLifecycle")
        if self.lifecycle is ClipPasteAdmissionLifecycle.READY:
            if self.admission is None or self.failure is not None:
                raise ValueError("ready delivery requires an admission")
            return
        if self.admission is not None or self.failure is None:
            raise ValueError("non-ready delivery requires a typed failure")


@dataclass(frozen=True, slots=True)
class ClipPasteAdmissionRunner:
    """Handle of one in-flight paste admission (identity + cancel token)."""

    subscription_id: EntityId
    request: ClipPasteAdmissionRequest
    _cancel: Callable[[], bool] = field(repr=False, compare=False)

    def cancel(self) -> bool:
        """Cancel this admission; a cancelled admission never commits."""

        return self._cancel()


def transition_media_revisions(
    delivery: MediaObservationBatchDelivery,
) -> tuple[TransitionMediaRevision, ...] | None:
    """Exact fresh media identity of one READY observation batch.

    Returns None when any member carries no observed media, so an incomplete
    delivery can never be used as admission evidence.
    """

    from movix.media import AssetObservedMedia

    revisions: list[TransitionMediaRevision] = []
    for member in delivery.members:
        result = member.result
        if not isinstance(result, AssetObservedMedia):
            return None
        revisions.append(
            TransitionMediaRevision(
                member.request.asset_id,
                member.revision,
                member.evidence_id,
                member.evidence_set_id,
                result.revision_signature,
            )
        )
    return tuple(sorted(revisions, key=lambda value: value.asset_id))


def _transition_clip_ids(transition: Transition) -> tuple[EntityId, ...]:
    """Clip identities the transition binds, in inspector check order."""

    if transition.kind is TransitionKind.CROSS_DISSOLVE:
        assert transition.right_clip_id is not None
        return (transition.left_clip_id, transition.right_clip_id)
    return (transition.left_clip_id,)


class _ClipPasteAdmissionOrchestrator:
    """Sequences the existing observation and handle owners for one paste."""

    def __init__(
        self,
        *,
        observation_owner: object,
        handle_owner: TransitionHandleOwner,
        request: ClipPasteAdmissionRequest,
        continuation: Callable[[ClipPasteAdmissionDelivery], None],
    ) -> None:
        self._observation_owner = observation_owner
        self._handle_owner = handle_owner
        self._continuation = continuation
        self._lock = RLock()
        self._terminal = False
        self._index = 0
        # One owner call at a time may be in flight. The owners can deliver a
        # terminal result synchronously from inside submit()/subscribe_batch
        # (a failed native cancel token is the concrete case), which would run
        # the next step before its subscription is registered and drop the
        # result. Such deliveries are queued and replayed as soon as the call
        # returned and the subscription is stored.
        self._calling = 0
        self._deferred: list[tuple[str, object]] = []
        self._media: list[TransitionMediaRevision] = []
        self._identities: list[TransitionAdmissionIdentity] = []
        self._observation_subscription: (
            MediaObservationBatchSubscription | None
        ) = None
        self._handle_subscription: TransitionHandleSubscription | None = None
        self.runner = ClipPasteAdmissionRunner(
            f"clip-paste-admission-{uuid4().hex}",
            request,
            _cancel=self.cancel,
        )

    @property
    def request(self) -> ClipPasteAdmissionRequest:
        return self.runner.request

    def start(self) -> None:
        self._start_next()

    def cancel(self) -> bool:
        return self._terminate(ClipPasteAdmissionLifecycle.STALE)

    def close(self) -> bool:
        return self._terminate(ClipPasteAdmissionLifecycle.CLOSED)

    def _terminate(self, lifecycle: ClipPasteAdmissionLifecycle) -> bool:
        with self._lock:
            if self._terminal:
                return False
            self._terminal = True
            observation_subscription = self._observation_subscription
            handle_subscription = self._handle_subscription
            self._observation_subscription = None
            self._handle_subscription = None
            failure = (
                ClipPasteAdmissionFailure.CANCELLED
                if lifecycle is ClipPasteAdmissionLifecycle.CANCELLED
                else ClipPasteAdmissionFailure.CLOSED
                if lifecycle is ClipPasteAdmissionLifecycle.CLOSED
                else ClipPasteAdmissionFailure.STALE
            )
            delivery = ClipPasteAdmissionDelivery(
                self.runner.subscription_id,
                self.runner.request,
                lifecycle,
                failure=failure,
                failure_detail=lifecycle.value,
            )
        self._retire(observation_subscription, handle_subscription)
        self._deliver(delivery)
        return True

    def _deliver(self, delivery: ClipPasteAdmissionDelivery) -> None:
        try:
            self._continuation(delivery)
        except BaseException:
            return

    def _retire(
        self,
        observation_subscription: MediaObservationBatchSubscription | None,
        handle_subscription: TransitionHandleSubscription | None,
    ) -> None:
        if observation_subscription is not None:
            self._retire_batch(observation_subscription)
        if handle_subscription is not None:
            self._retire_handle(handle_subscription)

    def _retire_batch(
        self,
        subscription: MediaObservationBatchSubscription,
    ) -> None:
        try:
            self._observation_owner.mark_batch_stale(subscription)
        except Exception:
            pass

    def _retire_handle(
        self,
        subscription: TransitionHandleSubscription,
    ) -> None:
        try:
            self._handle_owner.mark_stale(subscription)
        except Exception:
            pass

    def _fail(
        self,
        failure: ClipPasteAdmissionFailure,
        detail: str | None = None,
    ) -> None:
        with self._lock:
            if self._terminal:
                return
            self._terminal = True
            observation_subscription = self._observation_subscription
            handle_subscription = self._handle_subscription
            self._observation_subscription = None
            self._handle_subscription = None
            delivery = ClipPasteAdmissionDelivery(
                self.runner.subscription_id,
                self.runner.request,
                ClipPasteAdmissionLifecycle.FAILED,
                failure=failure,
                failure_detail=detail,
            )
        self._retire(observation_subscription, handle_subscription)
        self._deliver(delivery)

    def _start_next(self) -> None:
        """Advance to the next transition, or publish the READY result."""

        with self._lock:
            if self._terminal:
                return
            request = self.runner.request
            index = self._index
            transitions = request.plan.transitions
            ready: ClipPasteAdmissionDelivery | None = None
            observation_request = None
            if index >= len(transitions):
                self._terminal = True
                media = tuple(
                    sorted(
                        {value.signature: value for value in self._media}.values(),
                        key=lambda value: value.asset_id,
                    )
                )
                ready = ClipPasteAdmissionDelivery(
                    self.runner.subscription_id,
                    request,
                    ClipPasteAdmissionLifecycle.READY,
                    admission=ClipPasteAdmission(
                        request.kind,
                        request.digest,
                        request.session_id,
                        request.expected,
                        request.scope,
                        request.plan,
                        media,
                        tuple(self._identities),
                    ),
                )
            else:
                observation_request = request.observations[index]
        if ready is not None:
            self._deliver(ready)
            return
        self._subscribe_observation(observation_request)

    def _subscribe_observation(
        self,
        observation_request: MediaObservationBatchRequest,
    ) -> None:
        """Subscribe one fresh observation batch and register its handle.

        The owner may deliver the batch synchronously from inside
        ``subscribe_batch``; that delivery is deferred until the subscription
        is stored, so a terminal owner result can never be dropped and the
        next step can never run against an unregistered subscription.
        """

        with self._lock:
            if self._terminal:
                return
            self._calling += 1
        try:
            subscription = self._observation_owner.subscribe_batch(
                observation_request,
                self._on_observation,
            )
        except Exception:
            with self._lock:
                self._calling -= 1
            self._fail(
                ClipPasteAdmissionFailure.WORKER_UNAVAILABLE,
                "observation",
            )
            self._drain_deferred()
            return
        with self._lock:
            self._calling -= 1
            retire: MediaObservationBatchSubscription | None = None
            if self._terminal:
                retire = subscription
            else:
                self._observation_subscription = subscription
        if retire is not None:
            self._retire_batch(retire)
        self._drain_deferred()

    def _submit_handle(self, handle_request: TransitionHandleRequest) -> None:
        """Submit one handle proof and register its subscription.

        ``TransitionHandleOwner.submit`` reports a failed native cancel token
        synchronously, before it returns the subscription; deferring that
        delivery keeps the single FAILED terminal result instead of silently
        dropping it.
        """

        with self._lock:
            if self._terminal:
                return
            self._calling += 1
        try:
            subscription = self._handle_owner.submit(
                handle_request,
                self._on_handle,
            )
        except Exception:
            with self._lock:
                self._calling -= 1
            self._fail(ClipPasteAdmissionFailure.WORKER_UNAVAILABLE, "handle")
            self._drain_deferred()
            return
        with self._lock:
            self._calling -= 1
            retire: TransitionHandleSubscription | None = None
            if self._terminal:
                retire = subscription
            else:
                self._handle_subscription = subscription
        if retire is not None:
            self._retire_handle(retire)
        self._drain_deferred()

    def _accept_delivery(self, kind: str, delivery: object) -> bool:
        """True when a callback may run now, False when it was deferred."""

        with self._lock:
            if self._calling == 0:
                return True
            if self._terminal:
                return False
            self._deferred.append((kind, delivery))
        return False

    def _drain_deferred(self) -> None:
        """Replay deliveries that arrived while an owner call was running."""

        while True:
            with self._lock:
                if self._calling or self._terminal or not self._deferred:
                    return
                kind, delivery = self._deferred.pop(0)
            if kind == _OBSERVATION_DELIVERY:
                self._on_observation(delivery)
            else:
                self._on_handle(delivery)

    def _on_observation(self, delivery: object) -> None:
        if not self._accept_delivery(_OBSERVATION_DELIVERY, delivery):
            return
        with self._lock:
            if self._terminal:
                return
            subscription = self._observation_subscription
            if (
                subscription is None
                or not isinstance(delivery, MediaObservationBatchDelivery)
                or delivery.subscription_id != subscription.subscription_id
                or delivery.request != subscription.request
            ):
                return
            self._observation_subscription = None
            request = self.runner.request
            transition = request.plan.transitions[self._index]
        if delivery.lifecycle is not MediaObservationLifecycle.READY:
            self._fail(
                ClipPasteAdmissionFailure.OBSERVATION_FAILED,
                delivery.lifecycle.value,
            )
            return
        inspection = _inspect_transition_media(
            request.candidate,
            _transition_clip_ids(transition),
            transition.duration_frames,
            _cut_alignment(transition.alignment),
            scope=request.scope,
            delivery=delivery,
            kind=transition.kind,
        )
        if inspection.reason is not None:
            self._fail(
                ClipPasteAdmissionFailure.OBSERVATION_FAILED,
                inspection.reason,
            )
            return
        media = transition_media_revisions(delivery)
        if media is None:
            self._fail(
                ClipPasteAdmissionFailure.OBSERVATION_FAILED,
                "evidence_incomplete",
            )
            return
        with self._lock:
            if self._terminal:
                return
            self._media.extend(media)
        try:
            handle_request = TransitionHandleRequest(
                request.scope,
                request.expected,
                transition,
                request.candidate,
                media,
            )
        except Exception:
            self._fail(ClipPasteAdmissionFailure.WORKER_UNAVAILABLE, "handle")
            return
        self._submit_handle(handle_request)

    def _on_handle(self, delivery: object) -> None:
        if not self._accept_delivery(_HANDLE_DELIVERY, delivery):
            return
        with self._lock:
            if self._terminal:
                return
            subscription = self._handle_subscription
            if (
                subscription is None
                or not isinstance(delivery, TransitionHandleDelivery)
                or delivery.subscription_id != subscription.subscription_id
                or delivery.request != subscription.request
            ):
                return
            self._handle_subscription = None
        if delivery.lifecycle is TransitionHandleLifecycle.READY:
            with self._lock:
                if self._terminal:
                    return
                self._identities.append(delivery.identity)
                self._index += 1
            self._start_next()
            return
        if delivery.lifecycle is TransitionHandleLifecycle.CANCELLED:
            self._terminate(ClipPasteAdmissionLifecycle.CANCELLED)
            return
        if delivery.lifecycle is TransitionHandleLifecycle.STALE:
            self._terminate(ClipPasteAdmissionLifecycle.STALE)
            return
        if delivery.lifecycle is TransitionHandleLifecycle.CLOSED:
            self._terminate(ClipPasteAdmissionLifecycle.CLOSED)
            return
        failure = delivery.failure
        self._fail(
            ClipPasteAdmissionFailure.HANDLE_FAILED,
            (
                TransitionHandleFailure.WORKER_FAILED.value
                if failure is None
                else failure.value
            ),
        )


def clip_paste_observation_scope(
    session: object,
    *,
    tab_id: EntityId,
    session_id: EntityId,
    runtime_id: EntityId,
    runtime_generation: int,
) -> MediaObservationScope | None:
    """Fresh observation scope for one tab, or None when it is not ready.

    The scope is the same uninterpreted consumer identity the Media
    Observation owner already requires for Relink and for the transition
    editor; this helper only packs the ProjectSession facts into it.
    """

    try:
        state = session.observe().state  # type: ignore[attr-defined]
        context = session._observe_source_context()  # type: ignore[attr-defined]
        return MediaObservationScope(
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            project_id=state.project_id,
            project_revision=state.project_revision,
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
        )
    except (RuntimeError, TypeError, ValueError):
        return None


def prepare_clip_paste_admission(
    *,
    project: Project,
    capture: ClipCopyCapture,
    session_id: EntityId,
    kind: ClipPasteKind,
    at: Time | None,
    target_track_id: EntityId | None,
    expected: ProjectEditVersion,
    scope: MediaObservationScope,
) -> ClipPasteAdmissionRequest | str:
    """Freeze one paste plan, its candidate graph and its observation work.

    Returns the frozen request, or the typed reason string the planner uses
    when the plan itself cannot be built. Building the candidate here
    guarantees the handle proof resolves the source mapping of exactly the
    graph the commit will publish.
    """

    if not isinstance(project, Project):
        return "target_project_closed"
    if not isinstance(capture, ClipCopyCapture):
        return "selection_stale"
    if kind is ClipPasteKind.PASTE:
        if at is None:
            return "invalid_time"
        if target_track_id is None:
            return "paste_target_missing"
        plan = plan_clip_paste(
            project=project,
            capture=capture,
            session_id=session_id,
            at=at,
            target_track_id=target_track_id,
        )
    else:
        plan = plan_clip_duplicate(
            project=project,
            capture=capture,
            session_id=session_id,
        )
    if isinstance(plan, str):
        return plan
    try:
        candidate = build_paste_candidate(
            project,
            paste_edit_for_plan(plan),
        )
    except CoreError as error:
        return error.code.value
    observations = tuple(
        _transition_media_request(
            candidate,
            _transition_clip_ids(transition),
            scope,
            kind=transition.kind,
        )
        for transition in plan.transitions
    )
    return ClipPasteAdmissionRequest(
        kind,
        session_id,
        expected,
        scope,
        plan,
        candidate,
        observations,
    )


def begin_clip_paste_admission(
    *,
    observation_owner: object,
    handle_owner: TransitionHandleOwner,
    request: ClipPasteAdmissionRequest,
    continuation: Callable[[ClipPasteAdmissionDelivery], None],
) -> ClipPasteAdmissionRunner:
    """Start the fresh-media and handle-decode admission for one paste.

    The continuation receives exactly one terminal delivery, including when an
    existing owner reports its failure synchronously from inside ``submit`` or
    ``subscribe_batch``; such a delivery is replayed once the subscription is
    registered, never dropped and never retried. A request whose plan copies no
    transition becomes ready immediately, so a paste without transitions never
    waits for media work.
    """

    if not isinstance(request, ClipPasteAdmissionRequest):
        raise TypeError("request must be a ClipPasteAdmissionRequest")
    if not isinstance(handle_owner, TransitionHandleOwner):
        raise TypeError("handle_owner must be a TransitionHandleOwner")
    if not callable(continuation):
        raise TypeError("continuation must be callable")
    orchestrator = _ClipPasteAdmissionOrchestrator(
        observation_owner=observation_owner,
        handle_owner=handle_owner,
        request=request,
        continuation=continuation,
    )
    orchestrator.start()
    return orchestrator.runner
