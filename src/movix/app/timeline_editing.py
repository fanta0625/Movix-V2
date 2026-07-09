from __future__ import annotations

from dataclasses import dataclass

from movix.core import CoreError, EntityId, Project, Time
from movix.ui import MoveClipIntent
from movix.ui.viewmodel import TimelineViewModel


@dataclass(frozen=True, slots=True)
class TimelineEditResult:
    accepted: bool
    view_model: TimelineViewModel
    error: CoreError | None = None

    def __post_init__(self) -> None:
        if self.accepted and self.error is not None:
            raise ValueError("accepted TimelineEditResult cannot include an error")
        if not self.accepted and self.error is None:
            raise ValueError("rejected TimelineEditResult requires an error")


class TimelineEditCoordinator:
    """Apply UI edit intents to a Core Project and rebuild display data."""

    def __init__(
        self,
        *,
        project: Project,
        timeline_id: EntityId,
        pixels_per_second: int = 100,
        track_height: int = 64,
        track_gap: int = 4,
        ruler_height: int = 32,
        tick_interval: Time = Time.seconds(1),
    ) -> None:
        if not isinstance(project, Project):
            raise TypeError("project must be a Project")
        timeline = project.get_timeline(timeline_id)
        self._project = project
        self._timeline_id = timeline.id
        self._pixels_per_second = pixels_per_second
        self._track_height = track_height
        self._track_gap = track_gap
        self._ruler_height = ruler_height
        self._tick_interval = tick_interval

    @property
    def project(self) -> Project:
        return self._project

    @property
    def timeline_id(self) -> EntityId:
        return self._timeline_id

    def build_view_model(self) -> TimelineViewModel:
        return TimelineViewModel.from_timeline(
            self._project.get_timeline(self._timeline_id),
            pixels_per_second=self._pixels_per_second,
            track_height=self._track_height,
            track_gap=self._track_gap,
            ruler_height=self._ruler_height,
            tick_interval=self._tick_interval,
        )

    def apply_move_intent(self, intent: MoveClipIntent) -> TimelineEditResult:
        if not isinstance(intent, MoveClipIntent):
            raise TypeError("intent must be a MoveClipIntent")

        try:
            self._project.edit_timeline(self._timeline_id).move(
                intent.clip_id,
                new_start=intent.new_start,
                target_track_id=intent.target_track_id,
            )
        except CoreError as error:
            return TimelineEditResult(
                accepted=False,
                view_model=self.build_view_model(),
                error=error,
            )

        return TimelineEditResult(
            accepted=True,
            view_model=self.build_view_model(),
        )


__all__ = [
    "TimelineEditCoordinator",
    "TimelineEditResult",
]
