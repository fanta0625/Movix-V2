from __future__ import annotations

from dataclasses import dataclass
from threading import Lock

from movix.core import EntityId
from movix.editing import (
    MoveClipEdit,
    MoveClipsEdit,
    ProjectEditResult,
    ProjectEditStatus,
)
from movix.ui import MoveClipIntent, RippleTrimClipEndIntent, RippleTrimClipStartIntent, RollTrimIntent, SlideClipIntent, SlipClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.ui.viewmodel import TimelineViewModel

from .timeline_editing import (
    TimelineEditCoordinator,
    _TimelineBatchMovePlan,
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
                    edit = self._coordinator._apply_move_batch_at(
                        self._selection_move_operation(intent),
                        expected=self._correlation.editing_version,
                    )
                else:
                    edit = self._coordinator._apply_drag_intent_at(
                        intent,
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

    def _selection_move_operation(
        self,
        intent: MoveClipIntent,
    ) -> MoveClipsEdit:
        """Expand one frozen gesture into the complete atomic move batch."""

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
