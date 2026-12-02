"""Paste/Duplicate presentation of the shared transition media admission.

Owner: movix.app. A paste that copies Timeline transitions must prove that
the exact candidate cut still binds current media and that the required
handle frames decode, before anything is committed. The sequencing belongs to
:mod:`movix.app._transition_admission` (one fresh observation, one extended
handle proof, one terminal delivery); this module only freezes the paste
request, maps the delivered result onto the paste vocabulary and keeps the
public paste API stable.

It adds no second validator, decoder or commit path: the shared sequencer
resolves the source mapping from the exact candidate graph the commit will
publish, and the Router rechecks every delivered identity immediately before
the single Project transaction.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from hashlib import sha256
from typing import Callable

from movix.core import (
    CoreError,
    EntityId,
    Project,
    Time,
    Transition,
)
from movix.editing import ProjectEditVersion, build_paste_candidate
from movix.media import (
    MediaObservationBatchRequest,
    MediaObservationScope,
)

from ._transition_admission import (
    TransitionAdmissionIdentity,
    TransitionHandleOwner,
    TransitionMediaAdmissionDelivery,
    TransitionMediaAdmissionFailure,
    TransitionMediaAdmissionLifecycle,
    TransitionMediaRevision,
    begin_transition_media_admission,
    prepare_transition_media_admission,
    transition_media_revisions,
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


def _paste_failure(
    failure: TransitionMediaAdmissionFailure,
) -> ClipPasteAdmissionFailure:
    """Map one generic admission failure onto the paste vocabulary."""

    return {
        TransitionMediaAdmissionFailure.OBSERVATION_FAILED:
            ClipPasteAdmissionFailure.OBSERVATION_FAILED,
        TransitionMediaAdmissionFailure.HANDLE_FAILED:
            ClipPasteAdmissionFailure.HANDLE_FAILED,
        TransitionMediaAdmissionFailure.WORKER_UNAVAILABLE:
            ClipPasteAdmissionFailure.WORKER_UNAVAILABLE,
        TransitionMediaAdmissionFailure.CANCELLED:
            ClipPasteAdmissionFailure.CANCELLED,
        TransitionMediaAdmissionFailure.STALE:
            ClipPasteAdmissionFailure.STALE,
        TransitionMediaAdmissionFailure.CLOSED:
            ClipPasteAdmissionFailure.CLOSED,
    }[failure]


def _paste_lifecycle(
    lifecycle: TransitionMediaAdmissionLifecycle,
) -> ClipPasteAdmissionLifecycle:
    """Map one generic admission lifecycle onto the paste vocabulary."""

    return {
        TransitionMediaAdmissionLifecycle.READY:
            ClipPasteAdmissionLifecycle.READY,
        TransitionMediaAdmissionLifecycle.FAILED:
            ClipPasteAdmissionLifecycle.FAILED,
        TransitionMediaAdmissionLifecycle.CANCELLED:
            ClipPasteAdmissionLifecycle.CANCELLED,
        TransitionMediaAdmissionLifecycle.STALE:
            ClipPasteAdmissionLifecycle.STALE,
        TransitionMediaAdmissionLifecycle.CLOSED:
            ClipPasteAdmissionLifecycle.CLOSED,
    }[lifecycle]


class _ClipPasteAdmissionMapper:
    """Presents the one transition admission in the paste vocabulary.

    The sequencing, the fresh observation and the handle decode belong to
    :mod:`movix.app._transition_admission`; this class only rebinds one
    delivered result to the frozen paste request. A terminal result is
    delivered exactly once, even when an owner answered synchronously from
    inside the begin call.
    """

    def __init__(
        self,
        request: ClipPasteAdmissionRequest,
        continuation: Callable[[ClipPasteAdmissionDelivery], None],
    ) -> None:
        self._request = request
        self._continuation = continuation
        self._terminal = False

    def __call__(self, delivery: TransitionMediaAdmissionDelivery) -> None:
        if self._terminal:
            return
        self._terminal = True
        request = self._request
        if delivery.lifecycle is TransitionMediaAdmissionLifecycle.READY:
            evidence = delivery.admission
            if evidence is None:  # pragma: no cover - DTO invariant
                return
            result = ClipPasteAdmissionDelivery(
                delivery.subscription_id,
                request,
                ClipPasteAdmissionLifecycle.READY,
                admission=ClipPasteAdmission(
                    request.kind,
                    request.digest,
                    request.session_id,
                    request.expected,
                    request.scope,
                    request.plan,
                    evidence.media,
                    evidence.transitions,
                ),
            )
        else:
            failure = delivery.failure
            if failure is None:  # pragma: no cover - DTO invariant
                return
            result = ClipPasteAdmissionDelivery(
                delivery.subscription_id,
                request,
                _paste_lifecycle(delivery.lifecycle),
                failure=_paste_failure(failure),
                failure_detail=delivery.failure_detail,
            )
        try:
            self._continuation(result)
        except BaseException:
            return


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
    observations = prepare_transition_media_admission(
        candidate,
        tuple(plan.transitions),
        scope=scope,
        expected=expected,
    ).observations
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
    runner = begin_transition_media_admission(
        observation_owner=observation_owner,
        handle_owner=handle_owner,
        request=prepare_transition_media_admission(
            request.candidate,
            tuple(request.plan.transitions),
            scope=request.scope,
            expected=request.expected,
        ),
        continuation=_ClipPasteAdmissionMapper(request, continuation),
    )
    return ClipPasteAdmissionRunner(
        runner.subscription_id,
        request,
        _cancel=runner.cancel,
    )
