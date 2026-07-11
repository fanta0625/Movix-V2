from __future__ import annotations

from dataclasses import dataclass

from movix.core import EntityId, Time, TimeRange, TimelineEditor

from ._snapshots import ClipSnapshot


@dataclass(frozen=True, slots=True)
class ClipEditState:
    track_id: EntityId
    timeline_range: TimeRange
    source_range: TimeRange | None


@dataclass(frozen=True, slots=True)
class MoveClipCommand:
    timeline_id: EntityId
    clip_id: EntityId
    before: ClipEditState
    after: ClipEditState

    def apply(self, editor: TimelineEditor) -> None:
        editor.move(self.clip_id, new_start=self.after.timeline_range.start, target_track_id=self.after.track_id)

    def revert(self, editor: TimelineEditor) -> None:
        editor.move(self.clip_id, new_start=self.before.timeline_range.start, target_track_id=self.before.track_id)


@dataclass(frozen=True, slots=True)
class TrimClipStartCommand:
    timeline_id: EntityId
    clip_id: EntityId
    before: ClipEditState
    after: ClipEditState

    def apply(self, editor: TimelineEditor) -> None:
        editor.trim_start(self.clip_id, self.after.timeline_range.start)

    def revert(self, editor: TimelineEditor) -> None:
        editor.trim_start(self.clip_id, self.before.timeline_range.start)


@dataclass(frozen=True, slots=True)
class TrimClipEndCommand:
    timeline_id: EntityId
    clip_id: EntityId
    before: ClipEditState
    after: ClipEditState

    def apply(self, editor: TimelineEditor) -> None:
        editor.trim_end(self.clip_id, self.after.timeline_range.end)

    def revert(self, editor: TimelineEditor) -> None:
        editor.trim_end(self.clip_id, self.before.timeline_range.end)


@dataclass(frozen=True, slots=True)
class DeleteClipCommand:
    timeline_id: EntityId
    track_id: EntityId
    deleted: ClipSnapshot


@dataclass(frozen=True, slots=True)
class SplitClipCommand:
    timeline_id: EntityId
    track_id: EntityId
    split_at: Time
    before: ClipSnapshot
    left_after: ClipSnapshot
    right_after: ClipSnapshot


EditCommand = (
    MoveClipCommand
    | TrimClipStartCommand
    | TrimClipEndCommand
    | DeleteClipCommand
    | SplitClipCommand
)


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    command: EditCommand


__all__ = [
    "ClipEditState",
    "ClipSnapshot",
    "DeleteClipCommand",
    "EditCommand",
    "HistoryEntry",
    "MoveClipCommand",
    "SplitClipCommand",
    "TrimClipEndCommand",
    "TrimClipStartCommand",
]
