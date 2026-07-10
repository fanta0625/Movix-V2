from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from movix.core import CoreError, EntityId, MediaClip, Project, Time, TimelineEditor

from .commands import (
    ClipEditState,
    EditCommand,
    HistoryEntry,
    MoveClipCommand,
    TrimClipEndCommand,
    TrimClipStartCommand,
)
from .history import EditHistory


@dataclass(frozen=True, slots=True)
class EditingError(Exception):
    code: str
    message: str

    def __post_init__(self) -> None:
        Exception.__init__(self, self.message)


@dataclass(frozen=True, slots=True)
class EditSessionResult:
    accepted: bool
    error: CoreError | EditingError | None = None


class TimelineEditSession:
    def __init__(self, *, project: Project, timeline_id: EntityId) -> None:
        self._project = project
        self._timeline_id = project.get_timeline(timeline_id).id
        self._history = EditHistory()

    @property
    def history(self) -> EditHistory:
        return self._history

    @property
    def can_undo(self) -> bool:
        return self._history.can_undo

    @property
    def can_redo(self) -> bool:
        return self._history.can_redo

    @property
    def is_dirty(self) -> bool:
        return self._history.is_dirty

    def move(
        self,
        clip_id: EntityId,
        *,
        new_start: Time,
        target_track_id: EntityId | None = None,
    ) -> EditSessionResult:
        return self._perform(
            clip_id,
            MoveClipCommand,
            lambda editor: editor.move(
                clip_id,
                new_start=new_start,
                target_track_id=target_track_id,
            ),
        )

    def trim_start(self, clip_id: EntityId, *, new_start: Time) -> EditSessionResult:
        return self._perform(
            clip_id,
            TrimClipStartCommand,
            lambda editor: editor.trim_start(clip_id, new_start),
        )

    def trim_end(self, clip_id: EntityId, *, new_end: Time) -> EditSessionResult:
        return self._perform(
            clip_id,
            TrimClipEndCommand,
            lambda editor: editor.trim_end(clip_id, new_end),
        )

    def undo(self) -> EditSessionResult:
        entry = self._history.undo_entry()
        if entry is None:
            return EditSessionResult(
                False,
                EditingError("nothing_to_undo", "No edit is available to undo"),
            )
        return self._replay(entry.command, reverse=True)

    def redo(self) -> EditSessionResult:
        entry = self._history.redo_entry()
        if entry is None:
            return EditSessionResult(
                False,
                EditingError("nothing_to_redo", "No edit is available to redo"),
            )
        return self._replay(entry.command, reverse=False)

    def mark_saved(self) -> None:
        self._history.mark_saved()

    def _perform(
        self,
        clip_id: EntityId,
        command_type: Callable[
            [EntityId, EntityId, ClipEditState, ClipEditState], EditCommand
        ],
        operation: Callable[[TimelineEditor], object],
    ) -> EditSessionResult:
        try:
            before = self._state(clip_id)
            operation(self._project.edit_timeline(self._timeline_id))
            after = self._state(clip_id)
        except CoreError as error:
            return EditSessionResult(False, error)
        if before != after:
            self._history.record(
                HistoryEntry(command_type(self._timeline_id, clip_id, before, after))
            )
        return EditSessionResult(True)

    def _replay(self, command: EditCommand, *, reverse: bool) -> EditSessionResult:
        expected = command.after if reverse else command.before
        try:
            current = self._state(command.clip_id)
        except CoreError:
            return EditSessionResult(
                False,
                EditingError(
                    "history_conflict",
                    "Current Clip state does not match the history entry",
                ),
            )
        if current != expected:
            return EditSessionResult(
                False,
                EditingError(
                    "history_conflict",
                    "Current Clip state does not match the history entry",
                ),
            )
        try:
            (command.revert if reverse else command.apply)(
                self._project.edit_timeline(self._timeline_id)
            )
        except CoreError as error:
            return EditSessionResult(False, error)
        if reverse:
            self._history.complete_undo()
        else:
            self._history.complete_redo()
        return EditSessionResult(True)

    def _state(self, clip_id: EntityId) -> ClipEditState:
        timeline = self._project.get_timeline(self._timeline_id)
        for track in timeline.tracks:
            for item in track.items:
                if item.id == clip_id:
                    return ClipEditState(
                        track.id,
                        item.timeline_range,
                        item.source_range if isinstance(item, MediaClip) else None,
                    )
        timeline.get_item(clip_id)
        raise AssertionError("Timeline.get_item must reject a Clip absent from all tracks")


__all__ = ["EditingError", "EditSessionResult", "TimelineEditSession"]