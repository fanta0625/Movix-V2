from __future__ import annotations

from dataclasses import dataclass

from movix.core import EntityId, LinkedAVSplitIds, Time, TimeRange, TimelineEditor

from ._snapshots import ClipSnapshot, LinkedAVSnapshot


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


@dataclass(frozen=True, slots=True)
class MoveLinkedAVCommand:
    timeline_id: EntityId
    before: LinkedAVSnapshot
    after: LinkedAVSnapshot

    def __post_init__(self) -> None:
        _ensure_same_link_identity(self.before, self.after)

    def apply(self, editor: TimelineEditor) -> None:
        _move_linked_to(editor, self.after)

    def revert(self, editor: TimelineEditor) -> None:
        _move_linked_to(editor, self.before)


@dataclass(frozen=True, slots=True)
class TrimLinkedAVStartCommand:
    timeline_id: EntityId
    before: LinkedAVSnapshot
    after: LinkedAVSnapshot

    def __post_init__(self) -> None:
        _ensure_same_link_identity(self.before, self.after)

    def apply(self, editor: TimelineEditor) -> None:
        editor.trim_linked_av_start(
            self.before.link.link_id,
            self.after.video.clip.timeline_range.start,
        )

    def revert(self, editor: TimelineEditor) -> None:
        editor.trim_linked_av_start(
            self.before.link.link_id,
            self.before.video.clip.timeline_range.start,
        )


@dataclass(frozen=True, slots=True)
class TrimLinkedAVEndCommand:
    timeline_id: EntityId
    before: LinkedAVSnapshot
    after: LinkedAVSnapshot

    def __post_init__(self) -> None:
        _ensure_same_link_identity(self.before, self.after)

    def apply(self, editor: TimelineEditor) -> None:
        editor.trim_linked_av_end(
            self.before.link.link_id,
            self.after.video.clip.timeline_range.end,
        )

    def revert(self, editor: TimelineEditor) -> None:
        editor.trim_linked_av_end(
            self.before.link.link_id,
            self.before.video.clip.timeline_range.end,
        )


@dataclass(frozen=True, slots=True)
class DeleteLinkedAVCommand:
    timeline_id: EntityId
    deleted: LinkedAVSnapshot


@dataclass(frozen=True, slots=True)
class SplitLinkedAVCommand:
    timeline_id: EntityId
    split_at: Time
    before: LinkedAVSnapshot
    left_after: LinkedAVSnapshot
    right_after: LinkedAVSnapshot
    right_ids: LinkedAVSplitIds

    def __post_init__(self) -> None:
        _ensure_same_link_identity(self.before, self.left_after)
        if (
            self.right_after.video.clip.clip_id
            != self.right_ids.right_video_clip_id
            or self.right_after.audio.clip.clip_id
            != self.right_ids.right_audio_clip_id
            or self.right_after.link.link_id != self.right_ids.right_link_id
        ):
            raise ValueError(
                "SplitLinkedAVCommand right snapshot must match right_ids"
            )


def _move_linked_to(editor: TimelineEditor, target: LinkedAVSnapshot) -> None:
    editor.move_linked_av(
        target.link.link_id,
        new_start=target.video.clip.timeline_range.start,
        target_video_track_id=target.video.track_id,
        target_audio_track_id=target.audio.track_id,
    )


def _ensure_same_link_identity(
    before: LinkedAVSnapshot,
    after: LinkedAVSnapshot,
) -> None:
    if before.link != after.link:
        raise ValueError("Linked A/V command snapshots must identify the same link")


EditCommand = (
    MoveClipCommand
    | TrimClipStartCommand
    | TrimClipEndCommand
    | DeleteClipCommand
    | SplitClipCommand
    | MoveLinkedAVCommand
    | TrimLinkedAVStartCommand
    | TrimLinkedAVEndCommand
    | DeleteLinkedAVCommand
    | SplitLinkedAVCommand
)


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    command: EditCommand


__all__ = [
    "ClipEditState",
    "ClipSnapshot",
    "DeleteLinkedAVCommand",
    "DeleteClipCommand",
    "EditCommand",
    "HistoryEntry",
    "MoveClipCommand",
    "MoveLinkedAVCommand",
    "SplitClipCommand",
    "SplitLinkedAVCommand",
    "TrimClipEndCommand",
    "TrimClipStartCommand",
    "TrimLinkedAVEndCommand",
    "TrimLinkedAVStartCommand",
]
