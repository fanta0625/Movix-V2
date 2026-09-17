from __future__ import annotations

from dataclasses import dataclass, replace
from threading import Lock

from movix.core import EntityId
from movix.app.magnetic import (
    MagneticPlanRejection,
    magnetic_move_out_bounds,
    plan_magnetic_move,
)
from movix.editing import (
    MoveClipEdit,
    MoveClipsEdit,
    ProjectEditResult,
    ProjectEditStatus,
    ProjectEditingError,
    ProjectEditingErrorCode,
)
from movix.ui import MoveClipIntent, RippleTrimClipEndIntent, RippleTrimClipStartIntent, RollTrimIntent, SlideClipIntent, SlipClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.ui.viewmodel import TimelineViewModel

from .timeline_editing import (
    TimelineEditCoordinator,
    _TimelineBatchMovePlan,
    _TimelineBatchMoveTarget,
    _TimelineMoveBounds,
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
    def move_bounds(self) -> _TimelineMoveBounds:
        return self._move_plan.original_bounds

    @property
    def move_plan(self) -> _TimelineBatchMovePlan:
        return self._move_plan

    def cancel(self) -> _WorkspaceTimelineDragResult:
        with self._lock:
            if self._terminal is None:
                self._terminal = self._rejected("Timeline drag was cancelled")
            return self._terminal

    def commit(self, intent: _TimelineDragIntent) -> _WorkspaceTimelineDragResult:
        if not isinstance(intent, (MoveClipIntent, TrimClipStartIntent, TrimClipEndIntent, RippleTrimClipStartIntent, RippleTrimClipEndIntent, RollTrimIntent, SlipClipIntent, SlideClipIntent)):
            raise TypeError("intent must be a typed Timeline drag intent")
        with self._lock:
            if self._terminal is not None:
                return self._terminal

            def execute() -> tuple[ProjectEditResult, TimelineViewModel | None]:
                if isinstance(intent, MoveClipIntent):
                    magnetic = self._magnetic_move_operation(intent)
                    if isinstance(magnetic, ProjectEditResult):
                        edit = magnetic
                    elif magnetic is not None:
                        edit = self._coordinator.execute(
                            *magnetic,
                            name="Magnetic move main track",
                            expected=self._correlation.editing_version,
                        )
                    else:
                        edit = self._coordinator._apply_move_batch_at(
                            self._selection_move_operation(intent),
                            expected=self._correlation.editing_version,
                        )
                else:
                    edit = self._coordinator._apply_drag_intent_at(
                        self._magnetic_drag_intent(intent),
                        expected=self._correlation.editing_version,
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
            if edit.error is not None:
                rejection_code = edit.error.cause_code or edit.error.code.value
            self._terminal = _WorkspaceTimelineDragResult(
                drag_id=self.drag_id,
                tab_id=self._correlation.target.tab_id,
                committed=edit.status is ProjectEditStatus.COMMITTED,
                view_model=view_model,
                message=message,
                rejection_code=rejection_code,
            )
            return self._terminal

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

    def _main_video_track_id(self) -> EntityId | None:
        correlation = self._correlation
        if not correlation.magnetic_enabled:
            return None
        if correlation.main_video_track_id is None:
            return None
        observation = self._coordinator.observe()
        if observation.project is None:
            return None
        return correlation.main_video_track_id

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

        main_track_id = self._main_video_track_id()
        if main_track_id is None:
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
        ):
            return None
        observation = self._coordinator.observe()
        if observation.project is None:
            return None
        plan = plan_magnetic_move(
            timeline=observation.project.timeline,
            main_track_id=main_track_id,
            primary_clip_id=intent.clip_id,
            selected_clip_ids=self._correlation.selected_clip_ids,
            target_track_id=intent.target_track_id,
            at=intent.new_start,
        )
        if isinstance(plan, MagneticPlanRejection):
            return ProjectEditResult(
                status=ProjectEditStatus.REJECTED,
                error=ProjectEditingError.from_details(
                    ProjectEditingErrorCode.TRANSACTION_FAILED,
                    plan.message,
                    {"reason": plan.code.value},
                ),
            )
        if not plan:
            return ProjectEditResult(status=ProjectEditStatus.NO_OP)
        return plan

    def _magnetic_drag_intent(self, intent: _TimelineDragIntent) -> _TimelineDragIntent:
        """Route main-Track edge trims to the app ripple rule when magnetic."""

        main_track_id = self._main_video_track_id()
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
        plan = self._move_plan
        delta = intent.new_start - plan.primary_start
        return MoveClipsEdit(
            tuple(
                MoveClipEdit(
                    clip_id=member.clip_id,
                    new_start=member.start + delta,
                    target_track_id=(
                        intent.target_track_id
                        if member.clip_id == plan.primary_clip_id
                        else None
                    ),
                )
                for member in plan.members
            )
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
            magnetic_main_track_id=(
                correlation.main_video_track_id
                if correlation.magnetic_enabled
                else None
            ),
        )
        if move_plan is not None and correlation.magnetic_enabled:
            move_plan = _apply_magnetic_move_out_bounds(
                move_plan,
                coordinator=coordinator,
                correlation=correlation,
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
            and correlation.main_video_track_id is not None
            and move_plan.primary_track_id == correlation.main_video_track_id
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


def _apply_magnetic_move_out_bounds(
    plan: _TimelineBatchMovePlan,
    *,
    coordinator: TimelineEditCoordinator,
    correlation: _TimelineDragCorrelation,
) -> _TimelineBatchMovePlan:
    """Give a magnetic move-out target lane its same final-state bounds.

    The target lane participates in the source compaction under the exact
    ``sync_locked`` rule the commit uses, so the press-time exact-move bounds
    are replaced with :func:`magnetic_move_out_bounds` for every non-main
    target. A lane with no legal interval is dropped instead of promising a
    drop the commit would reject.
    """

    main_track_id = correlation.main_video_track_id
    if main_track_id is None or plan.primary_track_id != main_track_id:
        return plan
    observation = coordinator.observe()
    project = observation.project
    if project is None:
        return plan
    targets: list[_TimelineBatchMoveTarget] = []
    for target in plan.targets:
        if target.track_id == main_track_id:
            targets.append(target)
            continue
        bounds = magnetic_move_out_bounds(
            timeline=project.timeline,
            main_track_id=main_track_id,
            primary_clip_id=plan.primary_clip_id,
            selected_clip_ids=correlation.selected_clip_ids,
            target_track_id=target.track_id,
        )
        if bounds is None:
            continue
        targets.append(
            _TimelineBatchMoveTarget(
                track_id=target.track_id,
                start_min=bounds[0],
                start_max=bounds[1],
            )
        )
    if not any(target.track_id == plan.primary_track_id for target in targets):
        return plan
    return replace(plan, targets=tuple(targets))


__all__: list[str] = []
