from __future__ import annotations

from dataclasses import dataclass
from threading import Lock

from movix.core import EntityId, Time, Transition
from movix.core._timeline import Track
from movix.app.magnetic import (
    MagneticPlanCode,
    MagneticPlanRejection,
    plan_magnetic_move,
)
from movix.editing import (
    AddTrackEdit,
    MoveClipsEdit,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectEditingError,
    ProjectEditingErrorCode,
    RemoveTimelineTransitionEdit,
)
from movix.editing.project_edits import AddTrackEdit
from movix.ui import MoveClipIntent, RippleTrimClipEndIntent, RippleTrimClipStartIntent, RollTrimIntent, SlideClipIntent, SlipClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.ui.viewmodel import TimelineViewModel

from .timeline_editing import (
    TimelineEditCoordinator,
    _TimelineBatchMoveCandidate,
    _TimelineBatchMovePlan,
    _batch_move_operation,
    _TimelineRippleTrimBounds,
    _TimelineRollTrimBounds,
    _TimelineSlideBounds,
    _TimelineSlipBounds,
    _TimelineTrimBounds,
)
from .workspace import Workspace, WorkspaceOperationError
from .workspace_commands import (
    WorkspaceCommandRouter,
    WorkspaceCommandTarget,
    _TimelineDragCorrelation,
)


_TimelineDragIntent = MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent | RippleTrimClipStartIntent | RippleTrimClipEndIntent | RollTrimIntent | SlipClipIntent | SlideClipIntent


@dataclass(frozen=True, slots=True)
class _WorkspaceTimelineDragResult:
    drag_id: EntityId
    tab_id: EntityId
    committed: bool
    view_model: TimelineViewModel | None = None
    message: str | None = None
    rejection_code: str | None = None
    transition_ids: tuple[EntityId, ...] = ()
    transitions: tuple[Transition, ...] = ()


class _WorkspaceTimelineDragBinding:
    """Opaque, single-use binding for one exact Timeline gesture."""

    __slots__ = (
        "_correlation",
        "_coordinator",
        "_lock",
        "_router",
        "_terminal",
        "_move_plan",
        "_trim_bounds",
        "_ripple_trim_bounds",
        "_roll_trim_bounds",
        "_slip_bounds",
        "_slide_bounds",
    )

    def __init__(
        self,
        *,
        router: WorkspaceCommandRouter,
        correlation: _TimelineDragCorrelation,
        coordinator: TimelineEditCoordinator,
        move_plan: _TimelineBatchMovePlan,
        trim_bounds: _TimelineTrimBounds | None,
        ripple_trim_bounds: _TimelineRippleTrimBounds | None = None,
        roll_trim_bounds: _TimelineRollTrimBounds | None = None,
        slip_bounds: _TimelineSlipBounds | None = None,
        slide_bounds: _TimelineSlideBounds | None = None,
    ) -> None:
        self._router = router
        self._correlation = correlation
        self._coordinator = coordinator
        self._move_plan = move_plan
        self._trim_bounds = trim_bounds
        self._ripple_trim_bounds = ripple_trim_bounds
        self._roll_trim_bounds = roll_trim_bounds
        self._slip_bounds = slip_bounds
        self._slide_bounds = slide_bounds
        self._lock = Lock()
        self._terminal: _WorkspaceTimelineDragResult | None = None

    @property
    def drag_id(self) -> EntityId:
        return self._correlation.drag_id

    @property
    def trim_bounds(self) -> _TimelineTrimBounds | None:
        return self._trim_bounds

    @property
    def ripple_trim_bounds(self) -> _TimelineRippleTrimBounds | None:
        return self._ripple_trim_bounds

    @property
    def roll_trim_bounds(self) -> _TimelineRollTrimBounds | None:
        return self._roll_trim_bounds

    @property
    def slip_bounds(self) -> _TimelineSlipBounds | None:
        return self._slip_bounds

    @property
    def slide_bounds(self) -> _TimelineSlideBounds | None:
        return self._slide_bounds

    @property
    def move_plan(self) -> _TimelineBatchMovePlan:
        return self._move_plan

    def move_candidate(
        self,
        target_track_id: EntityId | None,
        new_start: object,
    ) -> _TimelineBatchMoveCandidate | None:
        """Evaluate the exact release candidate on the hovered Track.

        ``TE-REQ-056``: the Qt adapter calls this for every pointer candidate so
        the drag feedback reflects the current hovered Track and exact pointer
        time instead of a press-time single gap. It reads the frozen plan and
        the current revision only; it never writes Project or history.
        """

        if not isinstance(new_start, Time):
            return None
        return self._coordinator._batch_move_candidate_at(
            self._move_plan,
            target_track_id=target_track_id,
            new_start=new_start,
            expected=self._correlation.editing_version,
            magnetic_main_track_id=self._main_media_track_id(),
            magnetic_track_ids=self._correlation.magnetic_track_ids,
        )

    def cancel(self) -> _WorkspaceTimelineDragResult:
        with self._lock:
            if self._terminal is None:
                self._terminal = self._rejected("Timeline drag was cancelled")
            return self._terminal

    def vertical_scroll_target(self) -> WorkspaceCommandTarget | None:
        """Validate the exact live gesture before scrolling its viewport."""

        with self._lock:
            if self._terminal is not None:
                return None
            accepted, target = self._router._execute_timeline_drag(
                correlation=self._correlation,
                clip_id=self._correlation.primary_clip_id,
                callback=lambda: self._correlation.target,
            )
            return target if accepted else None

    def commit(
        self,
        intent: _TimelineDragIntent,
        *,
        remove_transition_ids: tuple[EntityId, ...] = (),
    ) -> _WorkspaceTimelineDragResult:
        if not isinstance(intent, (MoveClipIntent, TrimClipStartIntent, TrimClipEndIntent, RippleTrimClipStartIntent, RippleTrimClipEndIntent, RollTrimIntent, SlipClipIntent, SlideClipIntent)):
            raise TypeError("intent must be a typed Timeline drag intent")
        with self._lock:
            if self._terminal is not None:
                return self._terminal
            return self._commit_locked(intent, remove_transition_ids)

    def resolve_broken_transitions(
        self,
        intent: _TimelineDragIntent,
        transition_ids: tuple[EntityId, ...],
    ) -> _WorkspaceTimelineDragResult:
        """Retry one rejected gesture with explicit transition deletion.

        The caller has already shown the exact transition identities and asked
        the user to confirm. The removal and structural edit are submitted as
        one ProjectEditRequest, so there is no partial commit.
        """

        if not transition_ids:
            return self._rejected("No transition was selected for removal")
        with self._lock:
            self._terminal = None
            return self._commit_locked(intent, transition_ids)

    def _commit_locked(
        self,
        intent: _TimelineDragIntent,
        remove_transition_ids: tuple[EntityId, ...],
    ) -> _WorkspaceTimelineDragResult:
        removals = tuple(
            RemoveTimelineTransitionEdit(transition_id)
            for transition_id in remove_transition_ids
        )

        def execute() -> tuple[ProjectEditResult, TimelineViewModel | None]:
            if isinstance(intent, MoveClipIntent):
                new_track = self._move_plan.new_track
                if (
                    new_track is not None
                    and intent.target_track_id == new_track.id
                ):
                    edit = self._commit_new_track_move(intent, removals)
                    return edit, (
                        self._coordinator.build_view_model()
                        if edit.status is ProjectEditStatus.COMMITTED
                        else None
                    )
                magnetic = self._magnetic_move_operation(intent)
                if isinstance(magnetic, ProjectEditResult):
                    edit = magnetic
                elif magnetic is not None:
                    edit = self._coordinator.execute(
                        *removals,
                        *magnetic,
                        name="Magnetic move main track",
                        expected=self._correlation.editing_version,
                    )
                else:
                    edit = self._coordinator._apply_move_batch_at(
                        self._selection_move_operation(intent),
                        expected=self._correlation.editing_version,
                        remove_transition_operations=removals,
                    )
            else:
                edit = self._coordinator._apply_drag_intent_at(
                    self._magnetic_drag_intent(intent),
                    expected=self._correlation.editing_version,
                    remove_transition_operations=removals,
                )
            view_model = (
                self._coordinator.build_view_model()
                if edit.status in (ProjectEditStatus.COMMITTED, ProjectEditStatus.NO_OP)
                else None
            )
            return edit, view_model

        accepted, raw = self._router._execute_timeline_drag(
            correlation=self._correlation,
            clip_id=intent.clip_id,
            callback=execute,
        )
        if not accepted or raw is None:
            self._terminal = self._rejected(
                "Timeline drag origin is stale",
                rejection_code="timeline_drag_origin_stale",
            )
            return self._terminal
        edit, view_model = raw
        message = None if edit.error is None else edit.error.message
        rejection_code = None
        transition_ids: tuple[EntityId, ...] = ()
        transitions: tuple[Transition, ...] = ()
        if edit.error is not None:
            rejection_code = edit.error.cause_code or edit.error.code.value
            if edit.error.details.get("reason") == "transition_conflict":
                raw_ids = edit.error.details.get("transition_ids")
                if isinstance(raw_ids, (list, tuple)):
                    transition_ids = tuple(
                        value for value in raw_ids if isinstance(value, str)
                    )
                observation = self._coordinator.observe()
                project = observation.project
                if project is not None:
                    transitions = tuple(
                        transition
                        for transition in project.timeline.transitions
                        if transition.id in transition_ids
                    )
        self._terminal = _WorkspaceTimelineDragResult(
            drag_id=self.drag_id,
            tab_id=self._correlation.target.tab_id,
            committed=edit.status is ProjectEditStatus.COMMITTED,
            view_model=view_model,
            message=message,
            rejection_code=rejection_code,
            transition_ids=transition_ids,
            transitions=transitions,
        )
        return self._terminal

    def _commit_new_track_move(
        self,
        intent: MoveClipIntent,
        removals: tuple[RemoveTimelineTransitionEdit, ...] = (),
    ) -> ProjectEditResult:
        """Commit frozen new Tracks and the exact Move as one history entry."""

        track = self._move_plan.new_track
        candidate = self.move_candidate(
            intent.target_track_id, intent.new_start
        )
        if (
            track is None
            or candidate is None
            or candidate.blocker is not None
            or candidate.operation is None
        ):
            code = (
                "timeline_drag_origin_stale"
                if candidate is None
                else candidate.blocker or "invalid_move"
            )
            return ProjectEditResult(
                status=ProjectEditStatus.REJECTED,
                observation=self._coordinator.observe().editing,
                error=ProjectEditingError(
                    ProjectEditingErrorCode.TRANSACTION_FAILED,
                    "Timeline move cannot create a track",
                    cause_code=code,
                ),
            )
        added_tracks = (track,)
        if isinstance(track, Track):
            return self._coordinator.execute(
                *removals,
                AddTrackEdit(
                    kind=track.kind,
                    name=track.name,
                    track_id=track.id,
                ),
                candidate.operation,
                name="Move clip to new track",
                expected=self._correlation.editing_version,
            )
        return self._coordinator.execute(
            *removals,
            *(
                AddTrackEdit(
                    kind=added.kind,
                    name=added.name,
                    track_id=added.id,
                )
                for added in added_tracks
            ),
            candidate.operation,
            name="Move clip to new track",
            expected=self._correlation.editing_version,
        )

    def _rejected(
        self,
        message: str,
        *,
        rejection_code: str | None = None,
    ) -> _WorkspaceTimelineDragResult:
        return _WorkspaceTimelineDragResult(
            drag_id=self.drag_id,
            tab_id=self._correlation.target.tab_id,
            committed=False,
            view_model=None,
            message=message,
            rejection_code=rejection_code,
        )

    def _main_media_track_id(self) -> EntityId | None:
        correlation = self._correlation
        if correlation.main_media_track_id is None:
            return None
        observation = self._coordinator.observe()
        if observation.project is None:
            return None
        return correlation.main_media_track_id

    def _track_id_for(self, clip_id: EntityId) -> EntityId | None:
        observation = self._coordinator.observe()
        if observation.project is None:
            return None
        for track in observation.project.timeline.tracks:
            for item in track.items:
                if item.id == clip_id:
                    return track.id
        return None

    def _magnetic_move_operation(
        self,
        intent: MoveClipIntent,
    ) -> tuple | None | ProjectEditResult:
        """Route any main-Track move through the single app magnetic planner.

        Returns an operation tuple for one magnetic plan, ``None`` only when the
        gesture is genuinely outside magnetic scope (magnetic off, no main
        Track, or both source and target off the main Track and therefore a
        plain exact move), or a rejected result when the selection is an
        unsupported magnetic combination. A gesture that needs magnetic
        handling is never silently downgraded to a plain exact move.
        """

        main_track_id = self._main_media_track_id()
        magnetic_track_ids = self._correlation.magnetic_track_ids
        if main_track_id is None and not magnetic_track_ids:
            return None
        observation = self._coordinator.observe()
        if observation.project is None:
            return None
        primary_track_id = self._track_id_for(intent.clip_id)
        if primary_track_id is None:
            return None
        target_track_id = intent.target_track_id
        if target_track_id is None:
            target_track_id = primary_track_id
        if (
            primary_track_id != main_track_id
            and target_track_id != main_track_id
            and target_track_id not in magnetic_track_ids
        ):
            return None
        observation = self._coordinator.observe()
        if observation.project is None:
            return None
        plan = plan_magnetic_move(
            timeline=observation.project.timeline,
            main_track_id=main_track_id,
            magnetic_track_ids=magnetic_track_ids,
            primary_clip_id=intent.clip_id,
            selected_clip_ids=self._correlation.selected_clip_ids,
            target_track_id=intent.target_track_id,
            at=intent.new_start,
        )
        if isinstance(plan, MagneticPlanRejection):
            if plan.code is MagneticPlanCode.MOVE_NOT_MAGNETIC:
                # The target Track is not magnetic: keep the plain exact Move
                # so a collision is a structured refusal, not an automatic gap
                # search.
                return None
            # ``TE-REQ-107``: an unsupported magnetic combination is a
            # structured refusal, not an exception. The typed magnetic reason
            # rides on ``cause_code`` so the existing drag rejection feedback
            # shows it instead of the generic transaction code.
            return ProjectEditResult(
                status=ProjectEditStatus.REJECTED,
                observation=observation.editing,
                error=ProjectEditingError(
                    ProjectEditingErrorCode.TRANSACTION_FAILED,
                    plan.message,
                    details={"reason": plan.code.value},
                    cause_code=plan.code.value,
                ),
            )
        if not plan:
            # Invariant guard: the planner now submits an identity
            # ``MoveClipsEdit`` instead of an empty plan, so the single editing
            # transaction owner can report a real ``NO_OP``. A genuinely empty
            # batch is a cancelled gesture with zero side effects.
            return ProjectEditResult(
                status=ProjectEditStatus.CANCELLED,
                observation=observation.editing,
            )
        return plan

    def _magnetic_drag_intent(self, intent: _TimelineDragIntent) -> _TimelineDragIntent:
        """Route main-Track edge trims to the app ripple rule when magnetic."""

        main_track_id = self._main_media_track_id()
        if main_track_id is None:
            return intent
        if self._track_id_for(intent.clip_id) != main_track_id:
            return intent
        if isinstance(intent, TrimClipEndIntent):
            return RippleTrimClipEndIntent(intent.clip_id, intent.new_end)
        if isinstance(intent, TrimClipStartIntent):
            return RippleTrimClipStartIntent(intent.clip_id, intent.new_start)
        return intent

    def _selection_move_operation(
        self,
        intent: MoveClipIntent,
    ) -> MoveClipsEdit:
        return _batch_move_operation(
            self._move_plan,
            target_track_id=(
                self._move_plan.primary_track_id
                if intent.target_track_id is None
                else intent.target_track_id
            ),
            new_start=intent.new_start,
        )


class _WorkspaceTimelineDragOwner:
    """Private app composition boundary for exact per-tab Timeline editing."""

    def __init__(self, workspace: Workspace, router: WorkspaceCommandRouter) -> None:
        self._workspace = workspace
        self._router = router
        self._coordinators: dict[
            tuple[EntityId, EntityId, EntityId, int], TimelineEditCoordinator
        ] = {}

    def build_view_model(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
    ) -> TimelineViewModel:
        return self._coordinator(
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
        ).build_view_model()

    def begin(
        self,
        *,
        target: WorkspaceCommandTarget,
        drag_id: EntityId,
    ) -> _WorkspaceTimelineDragBinding | None:
        correlation = self._router._capture_timeline_drag(
            target=target,
            drag_id=drag_id,
        )
        if correlation is None:
            return None
        try:
            coordinator = self._coordinator(
                tab_id=target.tab_id,
                session_id=target.session_id,
                runtime_id=target.runtime_id,
                runtime_generation=target.runtime_generation,
            )
        except (WorkspaceOperationError, RuntimeError):
            return None
        move_plan = coordinator._batch_move_plan_at(
            correlation.primary_clip_id,
            correlation.selected_clip_ids,
            expected=correlation.editing_version,
        )
        trim_bounds = coordinator._trim_bounds_at(
            correlation.primary_clip_id,
            expected=correlation.editing_version,
        )
        ripple_trim_bounds = coordinator._ripple_trim_bounds_at(
            correlation.primary_clip_id,
            expected=correlation.editing_version,
        )
        roll_trim_bounds = coordinator._roll_trim_bounds_at(
            correlation.primary_clip_id,
            expected=correlation.editing_version,
        )
        slip_bounds = coordinator._slip_bounds_at(
            correlation.primary_clip_id,
            expected=correlation.editing_version,
        )
        slide_bounds = coordinator._slide_bounds_at(
            correlation.primary_clip_id,
            expected=correlation.editing_version,
        )
        if move_plan is None:
            return None
        if (
            correlation.magnetic_enabled
            and correlation.main_media_track_id is not None
            and move_plan.primary_track_id == correlation.main_media_track_id
            and ripple_trim_bounds is not None
        ):
            trim_bounds = _TimelineTrimBounds(
                clip_id=ripple_trim_bounds.clip_id,
                start_min=ripple_trim_bounds.start_min,
                start_max=ripple_trim_bounds.start_max,
                end_min=ripple_trim_bounds.end_min,
                end_max=ripple_trim_bounds.end_max,
            )
        return _WorkspaceTimelineDragBinding(
            router=self._router,
            correlation=correlation,
            coordinator=coordinator,
            move_plan=move_plan,
            trim_bounds=trim_bounds,
            ripple_trim_bounds=ripple_trim_bounds,
            roll_trim_bounds=roll_trim_bounds,
            slip_bounds=slip_bounds,
            slide_bounds=slide_bounds,
        )

    def retire(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
    ) -> None:
        self._coordinators.pop(
            (tab_id, session_id, runtime_id, runtime_generation),
            None,
        )

    def _coordinator(
        self,
        *,
        tab_id: EntityId,
        session_id: EntityId,
        runtime_id: EntityId,
        runtime_generation: int,
    ) -> TimelineEditCoordinator:
        key = (tab_id, session_id, runtime_id, runtime_generation)
        coordinator = self._coordinators.get(key)
        if coordinator is None:
            state = self._workspace.observe()
            tab = next((item for item in state.tabs if item.tab_id == tab_id), None)
            if (
                tab is None
                or tab.session_id != session_id
                or tab.runtime_id != runtime_id
                or tab.runtime_generation != runtime_generation
            ):
                raise RuntimeError("Timeline drag runtime identity is stale")
            session = self._workspace.get_project_session(
                tab_id=tab_id,
                session_id=session_id,
            )
            coordinator = TimelineEditCoordinator(project_session=session)
            self._coordinators[key] = coordinator
        return coordinator


__all__: list[str] = []
