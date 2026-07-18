from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from movix.core import (
    CoreError,
    EntityId,
    LinkedAVSplitIds,
    MediaClip,
    Project,
    Time,
    TimeRange,
    TimelineEditor,
)

from ._snapshots import (
    AVClipLinkSnapshot,
    ClipSnapshot,
    LinkedAVSnapshot,
    PlacedClipSnapshot,
)
from .commands import (
    ClipEditState,
    DeleteClipCommand,
    DeleteLinkedAVCommand,
    EditCommand,
    HistoryEntry,
    MoveClipCommand,
    MoveLinkedAVCommand,
    SplitClipCommand,
    SplitLinkedAVCommand,
    TrimClipEndCommand,
    TrimClipStartCommand,
    TrimLinkedAVEndCommand,
    TrimLinkedAVStartCommand,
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
    def __init__(
        self,
        *,
        project: Project,
        timeline_id: EntityId,
        persistent_mutation_guard: Callable[[], EditingError | None] | None = None,
        persistent_change_callback: Callable[[], None] | None = None,
    ) -> None:
        self._project = project
        self._timeline_id = project.get_timeline(timeline_id).id
        self._history = EditHistory()
        if persistent_mutation_guard is not None and not callable(
            persistent_mutation_guard
        ):
            raise TypeError("persistent_mutation_guard must be callable or None")
        if persistent_change_callback is not None and not callable(
            persistent_change_callback
        ):
            raise TypeError("persistent_change_callback must be callable or None")
        self._persistent_mutation_guard = persistent_mutation_guard
        self._persistent_change_callback = persistent_change_callback

    @property
    def project(self) -> Project:
        return self._project

    @property
    def timeline_id(self) -> EntityId:
        return self._timeline_id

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
        blocked = self._guard_persistent_mutation()
        if blocked is not None:
            return blocked
        try:
            linked = self._linked_snapshot_for_clip(clip_id)
        except CoreError as error:
            return EditSessionResult(False, error)
        if linked is not None:
            target_video_track_id = None
            target_audio_track_id = None
            if target_track_id is not None:
                if clip_id == linked.video.clip.clip_id:
                    target_video_track_id = target_track_id
                else:
                    target_audio_track_id = target_track_id
            return self._perform_linked(
                linked,
                MoveLinkedAVCommand,
                lambda editor: editor.move_linked_av(
                    linked.link.link_id,
                    new_start=new_start,
                    target_video_track_id=target_video_track_id,
                    target_audio_track_id=target_audio_track_id,
                ),
            )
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
        blocked = self._guard_persistent_mutation()
        if blocked is not None:
            return blocked
        try:
            linked = self._linked_snapshot_for_clip(clip_id)
        except CoreError as error:
            return EditSessionResult(False, error)
        if linked is not None:
            return self._perform_linked(
                linked,
                TrimLinkedAVStartCommand,
                lambda editor: editor.trim_linked_av_start(
                    linked.link.link_id,
                    new_start,
                ),
            )
        return self._perform(
            clip_id,
            TrimClipStartCommand,
            lambda editor: editor.trim_start(clip_id, new_start),
        )

    def trim_end(self, clip_id: EntityId, *, new_end: Time) -> EditSessionResult:
        blocked = self._guard_persistent_mutation()
        if blocked is not None:
            return blocked
        try:
            linked = self._linked_snapshot_for_clip(clip_id)
        except CoreError as error:
            return EditSessionResult(False, error)
        if linked is not None:
            return self._perform_linked(
                linked,
                TrimLinkedAVEndCommand,
                lambda editor: editor.trim_linked_av_end(
                    linked.link.link_id,
                    new_end,
                ),
            )
        return self._perform(
            clip_id,
            TrimClipEndCommand,
            lambda editor: editor.trim_end(clip_id, new_end),
        )

    def delete(self, clip_id: EntityId) -> EditSessionResult:
        blocked = self._guard_persistent_mutation()
        if blocked is not None:
            return blocked
        try:
            linked = self._linked_snapshot_for_clip(clip_id)
        except CoreError as error:
            return EditSessionResult(False, error)
        if linked is not None:
            try:
                self._project.edit_timeline(self._timeline_id).delete_linked_av(
                    linked.link.link_id
                )
            except CoreError as error:
                return EditSessionResult(False, error)
            self._history.record(
                HistoryEntry(
                    DeleteLinkedAVCommand(
                        timeline_id=self._timeline_id,
                        deleted=linked,
                    )
                )
            )
            self._notify_persistent_change()
            return EditSessionResult(True)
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
        self._notify_persistent_change()
        return EditSessionResult(True)

    def split(self, clip_id: EntityId, *, at: Time) -> EditSessionResult:
        blocked = self._guard_persistent_mutation()
        if blocked is not None:
            return blocked
        try:
            linked = self._linked_snapshot_for_clip(clip_id)
        except CoreError as error:
            return EditSessionResult(False, error)
        if linked is not None:
            try:
                result = self._project.edit_timeline(
                    self._timeline_id
                ).split_linked_av(linked.link.link_id, at)
                left_after = self._linked_snapshot(result.left.link.id)
                right_after = self._linked_snapshot(result.right.link.id)
            except CoreError as error:
                return EditSessionResult(False, error)
            right_ids = LinkedAVSplitIds(
                right_video_clip_id=result.right.video.id,
                right_audio_clip_id=result.right.audio.id,
                right_link_id=result.right.link.id,
            )
            self._history.record(
                HistoryEntry(
                    SplitLinkedAVCommand(
                        timeline_id=self._timeline_id,
                        split_at=at,
                        before=linked,
                        left_after=left_after,
                        right_after=right_after,
                        right_ids=right_ids,
                    )
                )
            )
            self._notify_persistent_change()
            return EditSessionResult(True)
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
        self._notify_persistent_change()
        return EditSessionResult(True)

    def undo(self) -> EditSessionResult:
        blocked = self._guard_persistent_mutation()
        if blocked is not None:
            return blocked
        entry = self._history.undo_entry()
        if entry is None:
            return EditSessionResult(
                False,
                EditingError("nothing_to_undo", "No edit is available to undo"),
            )
        return self._replay(entry.command, reverse=True)

    def redo(self) -> EditSessionResult:
        blocked = self._guard_persistent_mutation()
        if blocked is not None:
            return blocked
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
            self._notify_persistent_change()
        return EditSessionResult(True)

    def _perform_linked(
        self,
        before: LinkedAVSnapshot,
        command_type: Callable[
            [EntityId, LinkedAVSnapshot, LinkedAVSnapshot], EditCommand
        ],
        operation: Callable[[TimelineEditor], object],
    ) -> EditSessionResult:
        try:
            operation(self._project.edit_timeline(self._timeline_id))
            after = self._linked_snapshot(before.link.link_id)
        except CoreError as error:
            return EditSessionResult(False, error)
        if before != after:
            self._history.record(
                HistoryEntry(command_type(self._timeline_id, before, after))
            )
            self._notify_persistent_change()
        return EditSessionResult(True)

    def _replay(self, command: EditCommand, *, reverse: bool) -> EditSessionResult:
        if isinstance(command, DeleteLinkedAVCommand):
            return self._replay_linked_delete(command, reverse=reverse)
        if isinstance(command, SplitLinkedAVCommand):
            return self._replay_linked_split(command, reverse=reverse)
        if isinstance(
            command,
            (MoveLinkedAVCommand, TrimLinkedAVStartCommand, TrimLinkedAVEndCommand),
        ):
            return self._replay_linked_edit(command, reverse=reverse)
        if isinstance(command, DeleteClipCommand):
            return self._replay_delete(command, reverse=reverse)
        if isinstance(command, SplitClipCommand):
            return self._replay_split(command, reverse=reverse)
        return self._replay_clip_edit(command, reverse=reverse)

    def _replay_linked_edit(
        self,
        command: (
            MoveLinkedAVCommand
            | TrimLinkedAVStartCommand
            | TrimLinkedAVEndCommand
        ),
        *,
        reverse: bool,
    ) -> EditSessionResult:
        expected = command.after if reverse else command.before
        if not self._matches_linked_snapshot(expected):
            return self._history_conflict()
        try:
            (command.revert if reverse else command.apply)(
                self._project.edit_timeline(self._timeline_id)
            )
        except CoreError as error:
            return EditSessionResult(False, error)
        target = command.before if reverse else command.after
        if not self._matches_linked_snapshot(target):
            raise AssertionError("Linked A/V edit replay must reach its target state")
        return self._complete_replay(reverse=reverse)

    def _replay_linked_delete(
        self,
        command: DeleteLinkedAVCommand,
        *,
        reverse: bool,
    ) -> EditSessionResult:
        deleted = command.deleted
        if reverse:
            if (
                self._clip_exists(deleted.video.clip.clip_id)
                or self._clip_exists(deleted.audio.clip.clip_id)
                or self._link_exists(deleted.link.link_id)
                or not self._track_exists(deleted.video.track_id)
                or not self._track_exists(deleted.audio.track_id)
            ):
                return self._history_conflict()
            try:
                self._restore_linked_snapshot(deleted)
            except CoreError as error:
                return EditSessionResult(False, error)
            if not self._matches_linked_snapshot(deleted):
                raise AssertionError("Linked delete undo must restore the deleted pair")
        else:
            if not self._matches_linked_snapshot(deleted):
                return self._history_conflict()
            try:
                self._project.edit_timeline(
                    self._timeline_id
                ).delete_linked_av(deleted.link.link_id)
            except CoreError as error:
                return EditSessionResult(False, error)
            if (
                self._clip_exists(deleted.video.clip.clip_id)
                or self._clip_exists(deleted.audio.clip.clip_id)
                or self._link_exists(deleted.link.link_id)
            ):
                raise AssertionError("Linked delete redo must remove the pair")
        return self._complete_replay(reverse=reverse)

    def _replay_linked_split(
        self,
        command: SplitLinkedAVCommand,
        *,
        reverse: bool,
    ) -> EditSessionResult:
        editor = self._project.edit_timeline(self._timeline_id)
        if reverse:
            if not (
                self._matches_linked_snapshot(command.left_after)
                and self._matches_linked_snapshot(command.right_after)
            ):
                return self._history_conflict()
            try:
                editor.merge_linked_av_split(
                    command.left_after.link.link_id,
                    command.right_after.link.link_id,
                )
            except CoreError as error:
                return EditSessionResult(False, error)
            if not self._matches_linked_snapshot(command.before):
                raise AssertionError("Linked split undo must restore the original pair")
        else:
            if (
                not self._matches_linked_snapshot(command.before)
                or self._clip_exists(command.right_ids.right_video_clip_id)
                or self._clip_exists(command.right_ids.right_audio_clip_id)
                or self._link_exists(command.right_ids.right_link_id)
            ):
                return self._history_conflict()
            try:
                editor.split_linked_av(
                    command.before.link.link_id,
                    command.split_at,
                    right_ids=command.right_ids,
                )
            except CoreError as error:
                return EditSessionResult(False, error)
            if not (
                self._matches_linked_snapshot(command.left_after)
                and self._matches_linked_snapshot(command.right_after)
            ):
                raise AssertionError("Linked split redo must restore both pairs")
        return self._complete_replay(reverse=reverse)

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
        self._notify_persistent_change()
        return EditSessionResult(True)

    def _notify_persistent_change(self) -> None:
        if self._persistent_change_callback is not None:
            self._persistent_change_callback()

    def _guard_persistent_mutation(self) -> EditSessionResult | None:
        guard = self._persistent_mutation_guard
        if guard is None:
            return None
        error = guard()
        if error is None:
            return None
        if not isinstance(error, EditingError):
            raise TypeError(
                "persistent_mutation_guard must return EditingError or None"
            )
        return EditSessionResult(False, error)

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

    def _restore_linked_snapshot(self, snapshot: LinkedAVSnapshot) -> None:
        video = snapshot.video.clip
        audio = snapshot.audio.clip
        if (
            video.clip_type != "media"
            or audio.clip_type != "media"
            or video.asset_id is None
            or audio.asset_id is None
            or video.asset_id != audio.asset_id
            or video.stream_id is None
            or audio.stream_id is None
            or video.source_range is None
            or audio.source_range is None
            or video.conform is None
        ):
            raise AssertionError("Linked A/V snapshot must contain a complete media pair")
        asset = self._project.get_asset(video.asset_id)
        video_stream = asset.get_stream(video.stream_id)
        asset_source_range = TimeRange(
            start=video_stream.presentation_offset + video.source_range.start,
            duration=video.source_range.duration,
        )
        self._project.edit_timeline(self._timeline_id).insert_linked_av_clips(
            video_track_id=snapshot.video.track_id,
            audio_track_id=snapshot.audio.track_id,
            asset_id=video.asset_id,
            video_stream_id=video.stream_id,
            audio_stream_id=audio.stream_id,
            at=video.timeline_range.start,
            asset_source_range=asset_source_range,
            video_clip_id=video.clip_id,
            audio_clip_id=audio.clip_id,
            link_id=snapshot.link.link_id,
            video_conform=video.conform,
            video_name=video.name,
            audio_name=audio.name,
            video_metadata=video.thaw_metadata(),
            audio_metadata=audio.thaw_metadata(),
        )

    def _linked_snapshot_for_clip(
        self,
        clip_id: EntityId,
    ) -> LinkedAVSnapshot | None:
        timeline = self._project.get_timeline(self._timeline_id)
        link = timeline.find_av_clip_link_for_clip(clip_id)
        return None if link is None else self._linked_snapshot(link.id)

    def _linked_snapshot(self, link_id: EntityId) -> LinkedAVSnapshot:
        timeline = self._project.get_timeline(self._timeline_id)
        link = timeline.get_av_clip_link(link_id)
        video_track_id, video = self._snapshot(link.video_clip_id)
        audio_track_id, audio = self._snapshot(link.audio_clip_id)
        if video.clip_type != "media" or audio.clip_type != "media":
            raise AssertionError("AVClipLink members must be MediaClips")
        return LinkedAVSnapshot(
            link=AVClipLinkSnapshot.from_link(link),
            video=PlacedClipSnapshot(video_track_id, video),
            audio=PlacedClipSnapshot(audio_track_id, audio),
        )

    def _matches_linked_snapshot(self, expected: LinkedAVSnapshot) -> bool:
        try:
            current = self._linked_snapshot(expected.link.link_id)
        except CoreError:
            return False
        return current == expected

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

    def _link_exists(self, link_id: EntityId) -> bool:
        try:
            self._project.get_timeline(self._timeline_id).get_av_clip_link(link_id)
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
