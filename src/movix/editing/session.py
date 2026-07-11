from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from movix.core import CoreError, EntityId, MediaClip, Project, Time, TimelineEditor

from ._snapshots import ClipSnapshot
from .commands import (
    ClipEditState,
    DeleteClipCommand,
    EditCommand,
    HistoryEntry,
    MoveClipCommand,
    SplitClipCommand,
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

    def delete(self, clip_id: EntityId) -> EditSessionResult:
        try:
            track_id, deleted = self._snapshot(clip_id)
            self._project.edit_timeline(self._timeline_id).delete_clip(clip_id)
        except CoreError as error:
            return EditSessionResult(False, error)
        self._history.record(
            HistoryEntry(
                DeleteClipCommand(
                    timeline_id=self._timeline_id,
                    track_id=track_id,
                    deleted=deleted,
                )
            )
        )
        return EditSessionResult(True)

    def split(self, clip_id: EntityId, *, at: Time) -> EditSessionResult:
        try:
            track_id, before = self._snapshot(clip_id)
            result = self._project.edit_timeline(self._timeline_id).split(clip_id, at)
        except CoreError as error:
            return EditSessionResult(False, error)

        left_after = ClipSnapshot.from_item(result.left)
        right_after = ClipSnapshot.from_item(result.right)
        self._history.record(
            HistoryEntry(
                SplitClipCommand(
                    timeline_id=self._timeline_id,
                    track_id=track_id,
                    split_at=at,
                    before=before,
                    left_after=left_after,
                    right_after=right_after,
                )
            )
        )
        return EditSessionResult(True)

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
        if isinstance(command, DeleteClipCommand):
            return self._replay_delete(command, reverse=reverse)
        if isinstance(command, SplitClipCommand):
            return self._replay_split(command, reverse=reverse)
        return self._replay_clip_edit(command, reverse=reverse)

    def _replay_clip_edit(
        self,
        command: MoveClipCommand | TrimClipStartCommand | TrimClipEndCommand,
        *,
        reverse: bool,
    ) -> EditSessionResult:
        expected = command.after if reverse else command.before
        try:
            current = self._state(command.clip_id)
        except CoreError:
            return self._history_conflict()
        if current != expected:
            return self._history_conflict()
        try:
            (command.revert if reverse else command.apply)(
                self._project.edit_timeline(self._timeline_id)
            )
        except CoreError as error:
            return EditSessionResult(False, error)
        target = command.before if reverse else command.after
        if self._state(command.clip_id) != target:
            raise AssertionError("Clip edit replay must reach its target state")
        return self._complete_replay(reverse=reverse)

    def _replay_delete(
        self,
        command: DeleteClipCommand,
        *,
        reverse: bool,
    ) -> EditSessionResult:
        if reverse:
            if self._clip_exists(command.deleted.clip_id) or not self._track_exists(
                command.track_id
            ):
                return self._history_conflict()
            try:
                self._restore_snapshot(command.track_id, command.deleted)
            except CoreError as error:
                return EditSessionResult(False, error)
            if not self._matches_snapshot(command.track_id, command.deleted):
                raise AssertionError("Delete undo must restore the deleted Clip")
        else:
            if not self._matches_snapshot(command.track_id, command.deleted):
                return self._history_conflict()
            try:
                self._project.edit_timeline(self._timeline_id).delete_clip(
                    command.deleted.clip_id
                )
            except CoreError as error:
                return EditSessionResult(False, error)
            if self._clip_exists(command.deleted.clip_id):
                raise AssertionError("Delete redo must remove the deleted Clip")
        return self._complete_replay(reverse=reverse)

    def _replay_split(
        self,
        command: SplitClipCommand,
        *,
        reverse: bool,
    ) -> EditSessionResult:
        editor = self._project.edit_timeline(self._timeline_id)
        if reverse:
            if not (
                self._matches_snapshot(command.track_id, command.left_after)
                and self._matches_snapshot(command.track_id, command.right_after)
            ):
                return self._history_conflict()
            try:
                editor.merge_split(
                    command.left_after.clip_id,
                    command.right_after.clip_id,
                )
            except CoreError as error:
                return EditSessionResult(False, error)
            if not self._matches_snapshot(command.track_id, command.before):
                raise AssertionError("Split undo must restore the original Clip")
        else:
            if (
                not self._matches_snapshot(command.track_id, command.before)
                or self._clip_exists(command.right_after.clip_id)
            ):
                return self._history_conflict()
            try:
                result = editor.split(
                    command.before.clip_id,
                    command.split_at,
                    right_clip_id=command.right_after.clip_id,
                )
            except CoreError as error:
                return EditSessionResult(False, error)
            if (
                ClipSnapshot.from_item(result.left) != command.left_after
                or ClipSnapshot.from_item(result.right) != command.right_after
                or not self._matches_snapshot(command.track_id, command.left_after)
                or not self._matches_snapshot(command.track_id, command.right_after)
            ):
                raise AssertionError("Split redo must restore both split Clips")
        return self._complete_replay(reverse=reverse)

    def _complete_replay(self, *, reverse: bool) -> EditSessionResult:
        if reverse:
            self._history.complete_undo()
        else:
            self._history.complete_redo()
        return EditSessionResult(True)

    def _history_conflict(self) -> EditSessionResult:
        return EditSessionResult(
            False,
            EditingError(
                "history_conflict",
                "Current Clip state does not match the history entry",
            ),
        )

    def _restore_snapshot(
        self,
        track_id: EntityId,
        snapshot: ClipSnapshot,
    ) -> None:
        editor = self._project.edit_timeline(self._timeline_id)
        metadata = snapshot.thaw_metadata()
        if snapshot.clip_type == "media":
            if (
                snapshot.asset_id is None
                or snapshot.stream_id is None
                or snapshot.source_range is None
                or snapshot.conform is None
            ):
                raise AssertionError("MediaClip snapshot must be complete")
            editor.insert_media_clip(
                track_id=track_id,
                asset_id=snapshot.asset_id,
                stream_id=snapshot.stream_id,
                at=snapshot.timeline_range.start,
                source_range=snapshot.source_range,
                name=snapshot.name,
                conform=snapshot.conform,
                clip_id=snapshot.clip_id,
                metadata=metadata,
            )
            return
        if snapshot.clip_type == "text":
            if snapshot.text is None:
                raise AssertionError("TextClip snapshot must be complete")
            editor.insert_text_clip(
                track_id=track_id,
                text=snapshot.text,
                timeline_range=snapshot.timeline_range,
                name=snapshot.name,
                clip_id=snapshot.clip_id,
                metadata=metadata,
            )
            return
        raise AssertionError("ClipSnapshot type must be media or text")

    def _matches_snapshot(
        self,
        track_id: EntityId,
        expected: ClipSnapshot,
    ) -> bool:
        try:
            current_track_id, current = self._snapshot(expected.clip_id)
        except CoreError:
            return False
        return current_track_id == track_id and current == expected

    def _clip_exists(self, clip_id: EntityId) -> bool:
        try:
            self._snapshot(clip_id)
        except CoreError:
            return False
        return True

    def _track_exists(self, track_id: EntityId) -> bool:
        try:
            self._project.get_timeline(self._timeline_id).get_track(track_id)
        except CoreError:
            return False
        return True

    def _snapshot(self, clip_id: EntityId) -> tuple[EntityId, ClipSnapshot]:
        timeline = self._project.get_timeline(self._timeline_id)
        for track in timeline.tracks:
            for item in track.items:
                if item.id == clip_id:
                    return track.id, ClipSnapshot.from_item(item)
        timeline.get_item(clip_id)
        raise AssertionError("Timeline.get_item must reject a Clip absent from all tracks")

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
