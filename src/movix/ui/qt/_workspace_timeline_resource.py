from __future__ import annotations

from dataclasses import dataclass
try:
    from PySide6.QtCore import QObject, Qt, Signal, Slot
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Timeline viewer."
        ) from error
    raise

from movix.app.media_observation_planning import (
    _TimelineMediaObservationPlan,
    _build_timeline_media_observation_plan,
    _classify_timeline_media_against_asset,
)
from movix.core import Project
from movix.media import (
    MediaObservationBatchDelivery,
    MediaObservationBatchSubscription,
    MediaObservationLifecycle,
    MediaObservationOwner,
)
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderEnvelope,
    _TimelineResourceVisual,
    _make_timeline_resource_visual,
)


@dataclass(frozen=True, slots=True)
class _TimelineResourceAcceptanceGate:
    """Private identity gate for one exact Timeline batch subscription."""

    generation: int
    plan: _TimelineMediaObservationPlan
    subscription_id: str


@dataclass(frozen=True, slots=True)
class _TimelineAcceptedEvidence:
    """Private owner evidence retained only for the accepted visual envelope."""

    evidence_set_id: str
    revision: int
    members: tuple[tuple[str, str, str | None, int], ...]


class _TimelineResourceSignals(QObject):
    delivery = Signal(object)


class _WorkspaceTimelineResourceRuntime(QObject):
    """Per-label Timeline consumer of the Workspace media observation owner."""

    def __init__(
        self,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        project: Project,
        project_revision: int,
        session: object,
        render_owner: object,
        render_view: object,
        observation_owner: MediaObservationOwner,
        parent: object,
    ) -> None:
        super().__init__(parent)
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        if not isinstance(observation_owner, MediaObservationOwner):
            raise TypeError("observation_owner must be a MediaObservationOwner")
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = runtime_generation
        self._project = project
        self._sequence_id = project.sequence.id
        self._timeline_id = project.sequence.timeline_id
        self._project_revision = _revision(project_revision, "project_revision")
        self._session = session
        self._render_owner = render_owner
        self._render_view = render_view
        self._observation_owner = observation_owner
        self._signals = _TimelineResourceSignals(self)
        self._signals.delivery.connect(
            self._accept_delivery,
            Qt.ConnectionType.QueuedConnection,
        )
        self._closed = False
        self._active = False
        self._generation = 0
        self._plan: _TimelineMediaObservationPlan | None = None
        self._subscription: MediaObservationBatchSubscription | None = None
        self._gate: _TimelineResourceAcceptanceGate | None = None
        self._accepted_evidence: _TimelineAcceptedEvidence | None = None
        self._start(project, self._project_revision)

    @property
    def is_closed(self) -> bool:
        return self._closed

    @property
    def is_active(self) -> bool:
        return self._active and not self._closed

    @property
    def plan(self) -> _TimelineMediaObservationPlan | None:
        return self._plan

    @property
    def subscription(self) -> MediaObservationBatchSubscription | None:
        return self._subscription

    @property
    def accepted_evidence(self) -> _TimelineAcceptedEvidence | None:
        return self._accepted_evidence

    @property
    def resource_visuals(self) -> tuple[_TimelineResourceVisual, ...]:
        envelope = getattr(self._render_owner, "envelope", None)
        if not isinstance(envelope, _TimelineRenderEnvelope):
            return ()
        return envelope.snapshot.resource_visuals

    def refresh_project(self, project: Project, project_revision: int) -> None:
        if self._closed:
            raise RuntimeError("Timeline resource runtime is closed")
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        self.revoke(stale=True)
        if project.id != self._project.id:
            raise ValueError("Timeline resource Project identity cannot change")
        if (
            project.sequence.id != self._sequence_id
            or project.sequence.timeline_id != self._timeline_id
        ):
            raise ValueError("Timeline resource Sequence identity cannot change")
        self._project = project
        self._project_revision = _revision(project_revision, "project_revision")
        self._start(project, self._project_revision)

    def activate(self, project: Project, project_revision: int) -> None:
        if self._closed:
            raise RuntimeError("Timeline resource runtime is closed")
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        if (
            project.id != self._project.id
            or project.sequence.id != self._sequence_id
            or project.sequence.timeline_id != self._timeline_id
        ):
            self.revoke(stale=True)
            raise ValueError("Timeline resource identity cannot change")
        if self._active:
            return
        self._project = project
        self._project_revision = _revision(project_revision, "project_revision")
        self._start(project, self._project_revision)

    def revoke(self, *, stale: bool = True) -> None:
        if self._closed and not self._active:
            return
        self._generation += 1
        self._active = False
        subscription = self._subscription
        self._subscription = None
        self._gate = None
        self._accepted_evidence = None
        if subscription is None:
            return
        if stale:
            self._observation_owner.mark_batch_stale(subscription)
        else:
            self._observation_owner.cancel_batch(subscription)

    def close(self) -> None:
        if self._closed:
            return
        self.revoke(stale=False)
        self._closed = True
        self._plan = None

    def _start(
        self,
        project: Project,
        project_revision: int,
    ) -> None:
        self._generation += 1
        generation = self._generation
        context = self._session._observe_source_context()
        plan = _build_timeline_media_observation_plan(
            project,
            session_id=self._session_id,
            project_revision=project_revision,
            tab_id=self._tab_id,
            runtime_id=self._runtime_id,
            runtime_generation=self._runtime_generation,
            source_context_id=context.source_context_id,
            source_context_revision=context.source_context_revision,
        )
        self._plan = plan
        self._active = True
        self._accepted_evidence = None
        self._reset_pending_visuals()
        try:
            subscription = self._observation_owner.subscribe_batch(
                plan.request,
                self._signals.delivery.emit,
            )
        except BaseException:
            self._active = False
            self._plan = None
            raise
        if (
            self._closed
            or not self._active
            or generation != self._generation
        ):
            self._observation_owner.mark_batch_stale(subscription)
            return
        self._subscription = subscription
        self._gate = _TimelineResourceAcceptanceGate(
            generation=generation,
            plan=plan,
            subscription_id=subscription.subscription_id,
        )

    @Slot(object)
    def _accept_delivery(self, delivery: object) -> None:
        gate = self._gate
        subscription = self._subscription
        if gate is None or subscription is None:
            return
        if not isinstance(delivery, MediaObservationBatchDelivery):
            return
        if delivery.subscription_id != gate.subscription_id:
            return
        if delivery.request != gate.plan.request:
            return
        if delivery.lifecycle not in (
            MediaObservationLifecycle.READY,
            MediaObservationLifecycle.FAILED,
        ):
            return
        if delivery.revision is None or gate.generation != self._generation:
            return
        if not self._current_scope_matches(gate):
            self.revoke(stale=True)
            return
        try:
            members = self._validated_members(delivery, gate.plan)
            visuals = self._resource_visuals_for_delivery(
                gate.plan,
                members,
            )
            evidence = _TimelineAcceptedEvidence(
                evidence_set_id=delivery.evidence_set_id,
                revision=delivery.revision,
                members=tuple(
                    (
                        member.request.asset_id,
                        member.evidence_set_id,
                        member.evidence_id,
                        member.revision,
                    )
                    for member in delivery.members
                ),
            )
        except (TypeError, ValueError, KeyError):
            return
        self._subscription = None
        self._gate = None
        owner_envelope = getattr(self._render_owner, "envelope", None)
        if not isinstance(owner_envelope, _TimelineRenderEnvelope):
            return
        accepted = self._render_owner.publish_resource_visuals(
            visuals,
            expected_renderer_epoch=self._render_owner.renderer_epoch,
            expected_render_generation=self._render_owner.render_generation,
        )
        if accepted is None:
            return
        if not self._render_view._set_render_envelope(accepted):
            return
        self._accepted_evidence = evidence

    def _current_scope_matches(
        self,
        gate: _TimelineResourceAcceptanceGate,
    ) -> bool:
        scope = gate.plan.scope
        if (
            gate.plan.sequence_id != self._sequence_id
            or gate.plan.timeline_id != self._timeline_id
        ):
            return False
        try:
            context = self._session._observe_source_context()
            if (
                context.session_id != scope.session_id
                or context.source_context_id != scope.source_context_id
                or context.source_context_revision
                != scope.source_context_revision
            ):
                return False
            observe = getattr(self._session, "observe", None)
            if not callable(observe):
                return True
            current = observe()
            state = current.state
            current_project = current.project
            if not isinstance(current_project, Project):
                return False
            if (
                state.session_id != scope.session_id
                or state.project_id != scope.project_id
                or state.sequence_id != gate.plan.sequence_id
                or state.project_revision != scope.project_revision
                or current_project.id != scope.project_id
                or current_project.sequence.id != gate.plan.sequence_id
                or current_project.sequence.timeline_id != gate.plan.timeline_id
            ):
                return False
            current_plan = _build_timeline_media_observation_plan(
                current_project,
                session_id=scope.session_id,
                project_revision=scope.project_revision,
                tab_id=scope.tab_id,
                runtime_id=scope.runtime_id,
                runtime_generation=scope.runtime_generation,
                source_context_id=scope.source_context_id,
                source_context_revision=scope.source_context_revision,
            )
        except Exception:
            return False
        return (
            current_plan.sequence_id == gate.plan.sequence_id
            and current_plan.timeline_id == gate.plan.timeline_id
            and current_plan.clip_asset_ids == gate.plan.clip_asset_ids
            and current_plan.clip_bindings == gate.plan.clip_bindings
            and current_plan.request == gate.plan.request
        )

    @staticmethod
    def _validated_members(
        delivery: MediaObservationBatchDelivery,
        plan: _TimelineMediaObservationPlan,
    ) -> dict[str, object]:
        expected_asset_ids = plan.asset_ids
        members = delivery.members
        if tuple(member.request.asset_id for member in members) != expected_asset_ids:
            raise ValueError("Timeline batch members do not cover exact Assets")
        if tuple(member.request for member in members) != plan.request.requests:
            raise ValueError("Timeline member request is not the planned request")
        for member in members:
            if member.request.scope != plan.scope:
                raise ValueError("Timeline member scope is stale")
            if not member.evidence_set_id or member.revision < 0:
                raise ValueError("Timeline member evidence is invalid")
        return {member.request.asset_id: member for member in members}

    def _resource_visuals_for_delivery(
        self,
        plan: _TimelineMediaObservationPlan,
        members: dict[str, object],
    ) -> tuple[_TimelineResourceVisual, ...]:
        projection = getattr(self._render_owner, "projection", None)
        if projection is None:
            raise ValueError("Timeline render projection is unavailable")
        by_visual_key: dict[str, _TimelineResourceVisual] = {}
        for clip_binding in plan.clip_bindings:
            visual_key = projection._resolve_visual_key(clip_binding.clip_id)
            member = members.get(clip_binding.asset_id)
            if member is None:
                raise ValueError("Timeline delivery is missing a planned Asset")
            if member.request.asset_id != clip_binding.asset_id:
                raise ValueError("Timeline delivery Asset identity is stale")
            asset = self._project.get_asset(clip_binding.asset_id)
            classification = _classify_timeline_media_against_asset(
                asset_baseline=asset.expected_media_baseline,
                observation=member.result,
                failure=member.failure,
                expected_asset_id=clip_binding.asset_id,
                expected_binding=clip_binding.binding,
            )
            by_visual_key[visual_key] = _make_timeline_resource_visual(
                visual_key,
                token=classification.token,
                status_text=classification.status_text,
            )
        return tuple(
            by_visual_key[visual.visual_key]
            for visual in projection.snapshot.resource_visuals
        )

    def _reset_pending_visuals(self) -> None:
        envelope = getattr(self._render_owner, "envelope", None)
        if not isinstance(envelope, _TimelineRenderEnvelope):
            return
        pending = tuple(
            _make_timeline_resource_visual(
                visual.visual_key,
                token="pending",
                status_text="Checking media",
            )
            for visual in envelope.snapshot.resource_visuals
        )
        accepted = self._render_owner.publish_resource_visuals(
            pending,
            expected_renderer_epoch=self._render_owner.renderer_epoch,
            expected_render_generation=self._render_owner.render_generation,
        )
        if accepted is not None:
            self._render_view._set_render_envelope(accepted)


def _revision(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


__all__: list[str] = []
