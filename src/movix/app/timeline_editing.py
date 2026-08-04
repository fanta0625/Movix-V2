from __future__ import annotations

from movix.core import EntityId, Time
from movix.editing.project_edits import (
    MoveClipEdit,
    ProjectEditOperation,
    ProjectEditRequest,
    ReplaceProgramSettingsEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
)
from movix.editing.project_result import ProjectEditResult
from movix.editing.project_session import ProjectEditSession
from movix.editing.project_session import ProjectEditVersion
from movix.ui import (
    MoveClipIntent,
    TrimClipEndIntent,
    TrimClipStartIntent,
)
from movix.ui.viewmodel import TimelineViewModel

from .project_session import ProjectSession, ProjectSessionObservation


class TimelineEditCoordinator:
    """Translate Timeline UI intents for one exact ProjectSession.

    The coordinator owns no Project, history, baseline or revision.  Every
    operation observes and commits through the stable editing façade held by
    the exact ProjectSession.
    """

    __slots__ = (
        "_editing",
        "_project_session",
        "_pixels_per_second",
        "_ruler_height",
        "_tick_interval",
        "_track_gap",
        "_track_height",
    )

    def __init__(
        self,
        *,
        project_session: ProjectSession,
        pixels_per_second: int = 100,
        track_height: int = 64,
        track_gap: int = 4,
        ruler_height: int = 32,
        tick_interval: Time = Time.seconds(1),
    ) -> None:
        if not isinstance(project_session, ProjectSession):
            raise TypeError("project_session must be a ProjectSession")
        self._project_session = project_session
        self._editing = project_session.editing
        self._pixels_per_second = pixels_per_second
        self._track_height = track_height
        self._track_gap = track_gap
        self._ruler_height = ruler_height
        self._tick_interval = tick_interval

    @property
    def session_id(self) -> EntityId:
        return self._project_session.session_id

    @property
    def project_editing(self) -> ProjectEditSession:
        return self._editing

    def observe(self) -> ProjectSessionObservation:
        return self._project_session.observe()

    def build_view_model(self) -> TimelineViewModel:
        observation = self.observe()
        project = observation.project
        if project is None:
            raise RuntimeError("closed ProjectSession has no Timeline view")
        return TimelineViewModel.from_timeline(
            project.timeline,
            edit_rate=project.sequence.program_settings.edit_rate,
            pixels_per_second=self._pixels_per_second,
            track_height=self._track_height,
            track_gap=self._track_gap,
            ruler_height=self._ruler_height,
            tick_interval=self._tick_interval,
        )

    def execute(
        self,
        *operations: ProjectEditOperation,
        name: str,
        impact_summary: tuple[str, ...] = (),
        transaction_id: EntityId | None = None,
    ) -> ProjectEditResult:
        observation = self.observe()
        return self._editing.execute(
            ProjectEditRequest(
                expected=observation.editing.version,
                operations=tuple(operations),
                name=name,
                impact_summary=impact_summary,
                transaction_id=transaction_id,
            )
        )

    def apply_move_intent(self, intent: MoveClipIntent) -> ProjectEditResult:
        if not isinstance(intent, MoveClipIntent):
            raise TypeError("intent must be a MoveClipIntent")
        return self.execute(
            MoveClipEdit(
                clip_id=intent.clip_id,
                new_start=intent.new_start,
                target_track_id=intent.target_track_id,
            ),
            name="Move clip",
            impact_summary=(intent.clip_id,),
        )

    def apply_trim_start_intent(
        self, intent: TrimClipStartIntent
    ) -> ProjectEditResult:
        if not isinstance(intent, TrimClipStartIntent):
            raise TypeError("intent must be a TrimClipStartIntent")
        return self.execute(
            TrimClipStartEdit(intent.clip_id, intent.new_start),
            name="Trim clip start",
            impact_summary=(intent.clip_id,),
        )

    def apply_trim_end_intent(
        self, intent: TrimClipEndIntent
    ) -> ProjectEditResult:
        if not isinstance(intent, TrimClipEndIntent):
            raise TypeError("intent must be a TrimClipEndIntent")
        return self.execute(
            TrimClipEndEdit(intent.clip_id, intent.new_end),
            name="Trim clip end",
            impact_summary=(intent.clip_id,),
        )

    def _apply_drag_intent_at(
        self,
        intent: MoveClipIntent | TrimClipStartIntent | TrimClipEndIntent,
        *,
        expected: ProjectEditVersion,
    ) -> ProjectEditResult:
        """Translate one exact drag intent using its drag-start edit version."""

        if isinstance(intent, MoveClipIntent):
            operation = MoveClipEdit(
                clip_id=intent.clip_id,
                new_start=intent.new_start,
                target_track_id=intent.target_track_id,
            )
            name = "Move clip"
        elif isinstance(intent, TrimClipStartIntent):
            operation = TrimClipStartEdit(intent.clip_id, intent.new_start)
            name = "Trim clip start"
        elif isinstance(intent, TrimClipEndIntent):
            operation = TrimClipEndEdit(intent.clip_id, intent.new_end)
            name = "Trim clip end"
        else:
            raise TypeError("intent must be a typed Timeline drag intent")
        return self._editing.execute(
            ProjectEditRequest(
                expected=expected,
                operations=(operation,),
                name=name,
                impact_summary=(intent.clip_id,),
            )
        )

    def replace_program_settings(
        self,
        operation: ReplaceProgramSettingsEdit,
    ) -> ProjectEditResult:
        if not isinstance(operation, ReplaceProgramSettingsEdit):
            raise TypeError("operation must be a ReplaceProgramSettingsEdit")
        return self.execute(
            operation,
            name="Replace program settings",
            impact_summary=("program_settings",),
        )


__all__ = ["TimelineEditCoordinator"]
