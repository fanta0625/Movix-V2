from __future__ import annotations

from dataclasses import dataclass
from threading import Lock

from movix.core import EntityId
from movix.editing import ProjectEditResult, ProjectEditStatus
from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent
from movix.ui.viewmodel import TimelineViewModel

from .timeline_editing import TimelineEditCoordinator
from .workspace import Workspace, WorkspaceOperationError
from .workspace_commands import (
    WorkspaceCommandRouter,
    WorkspaceCommandTarget,
    _TimelineDragCorrelation,
)


_TimelineDragIntent = MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent


@dataclass(frozen=True, slots=True)
class _WorkspaceTimelineDragResult:
    drag_id: EntityId
    tab_id: EntityId
    committed: bool
    view_model: TimelineViewModel | None = None
    message: str | None = None


class _WorkspaceTimelineDragBinding:
    """Opaque, single-use binding for one exact Timeline gesture."""

    __slots__ = ("_correlation", "_coordinator", "_lock", "_router", "_terminal")

    def __init__(
        self,
        *,
        router: WorkspaceCommandRouter,
        correlation: _TimelineDragCorrelation,
        coordinator: TimelineEditCoordinator,
    ) -> None:
        self._router = router
        self._correlation = correlation
        self._coordinator = coordinator
        self._lock = Lock()
        self._terminal: _WorkspaceTimelineDragResult | None = None

    @property
    def drag_id(self) -> EntityId:
        return self._correlation.drag_id

    def cancel(self) -> _WorkspaceTimelineDragResult:
        with self._lock:
            if self._terminal is None:
                self._terminal = self._rejected("Timeline drag was cancelled")
            return self._terminal

    def commit(self, intent: _TimelineDragIntent) -> _WorkspaceTimelineDragResult:
        if not isinstance(intent, (MoveClipIntent, TrimClipStartIntent, TrimClipEndIntent)):
            raise TypeError("intent must be a typed Timeline drag intent")
        with self._lock:
            if self._terminal is not None:
                return self._terminal

            def execute() -> tuple[ProjectEditResult, TimelineViewModel | None]:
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
                self._terminal = self._rejected("Timeline drag origin is stale")
                return self._terminal
            edit, view_model = raw
            message = None if edit.error is None else edit.error.message
            self._terminal = _WorkspaceTimelineDragResult(
                self.drag_id,
                self._correlation.target.tab_id,
                edit.status is ProjectEditStatus.COMMITTED,
                view_model,
                message,
            )
            return self._terminal

    def _rejected(self, message: str) -> _WorkspaceTimelineDragResult:
        return _WorkspaceTimelineDragResult(
            self.drag_id,
            self._correlation.target.tab_id,
            False,
            None,
            message,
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
        return _WorkspaceTimelineDragBinding(
            router=self._router,
            correlation=correlation,
            coordinator=coordinator,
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
