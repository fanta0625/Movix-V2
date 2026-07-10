from __future__ import annotations

from dataclasses import dataclass
from os import PathLike
from pathlib import Path

from movix.core import CoreError, EntityId, Project, Time
from movix.ui import MoveClipIntent, TrimClipEndIntent, TrimClipStartIntent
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
        project_json_path: str | PathLike[str] | None = None,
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
        self._project_json_path = (
            None if project_json_path is None else Path(project_json_path)
        )
        self._is_dirty = False

    @property
    def project(self) -> Project:
        return self._project

    @property
    def timeline_id(self) -> EntityId:
        return self._timeline_id

    @property
    def project_json_path(self) -> Path | None:
        return self._project_json_path

    @property
    def can_save(self) -> bool:
        return self._project_json_path is not None

    @property
    def is_dirty(self) -> bool:
        return self._is_dirty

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

        self._is_dirty = True
        return TimelineEditResult(
            accepted=True,
            view_model=self.build_view_model(),
        )

    def apply_trim_start_intent(
        self, intent: TrimClipStartIntent
    ) -> TimelineEditResult:
        if not isinstance(intent, TrimClipStartIntent):
            raise TypeError("intent must be a TrimClipStartIntent")

        try:
            self._project.edit_timeline(self._timeline_id).trim_start(
                intent.clip_id,
                new_start=intent.new_start,
            )
        except CoreError as error:
            return TimelineEditResult(
                accepted=False,
                view_model=self.build_view_model(),
                error=error,
            )

        self._is_dirty = True
        return TimelineEditResult(
            accepted=True,
            view_model=self.build_view_model(),
        )

    def apply_trim_end_intent(self, intent: TrimClipEndIntent) -> TimelineEditResult:
        if not isinstance(intent, TrimClipEndIntent):
            raise TypeError("intent must be a TrimClipEndIntent")

        try:
            self._project.edit_timeline(self._timeline_id).trim_end(
                intent.clip_id,
                new_end=intent.new_end,
            )
        except CoreError as error:
            return TimelineEditResult(
                accepted=False,
                view_model=self.build_view_model(),
                error=error,
            )

        self._is_dirty = True
        return TimelineEditResult(
            accepted=True,
            view_model=self.build_view_model(),
        )

    def save_project(self) -> Path:
        if self._project_json_path is None:
            raise ValueError("project_json_path is required to save project")
        self._project.save_json(self._project_json_path)
        self._is_dirty = False
        return self._project_json_path


__all__ = [
    "TimelineEditCoordinator",
    "TimelineEditResult",
]
