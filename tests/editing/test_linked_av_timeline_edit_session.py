from __future__ import annotations

from dataclasses import replace

import pytest

from movix.core import ErrorCode, FrameRate, Time, TimeRange, TrackKind
from movix.editing import (
    DeleteLinkedAVCommand,
    EditingError,
    LinkedAVSnapshot,
    MoveLinkedAVCommand,
    SplitLinkedAVCommand,
    TimelineEditSession,
    TrimLinkedAVEndCommand,
    TrimLinkedAVStartCommand,
)

from tests.core.support import make_linked_av_scenario


@pytest.mark.parametrize(
    ("video_bound", "audio_bound", "selected_clip_id"),
    [
        (True, True, "clip-video-left"),
        (False, False, "clip-audio-left"),
        (True, False, "clip-video-left"),
        (False, True, "clip-audio-left"),
    ],
)
def test_selected_member_moves_one_link_with_one_history_entry(
    video_bound: bool,
    audio_bound: bool,
    selected_clip_id: str,
) -> None:
    scenario = make_linked_av_scenario(
        video_bound=video_bound,
        audio_bound=audio_bound,
    )
    session = TimelineEditSession(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )

    moved = session.move(selected_clip_id, new_start=Time.seconds(5))

    assert moved.accepted
    assert session.history.cursor == 1
    assert len(session.history.entries) == 1
    command = session.history.entries[0].command
    assert isinstance(command, MoveLinkedAVCommand)
    assert isinstance(command.before, LinkedAVSnapshot)
    assert _pair_range(scenario.project).start == Time.seconds(5)
    assert session.undo().accepted
    assert _pair_range(scenario.project).start == Time.zero()
    assert session.redo().accepted
    assert _pair_range(scenario.project).start == Time.seconds(5)


def test_linked_noop_does_not_record_or_clear_redo() -> None:
    scenario = make_linked_av_scenario()
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")
    assert session.move("clip-video-left", new_start=Time.seconds(5)).accepted
    assert session.undo().accepted

    noop = session.move("clip-audio-left", new_start=Time.zero())

    assert noop.accepted
    assert session.history.cursor == 0
    assert len(session.history.entries) == 1
    assert session.can_redo
    assert not session.is_dirty


def test_linked_move_maps_selected_member_target_to_its_track_role() -> None:
    scenario = make_linked_av_scenario()
    video_target = scenario.editor.add_track(
        track_id="track-v2",
        name="V2",
        kind=TrackKind.VIDEO,
    )
    audio_target = scenario.editor.add_track(
        track_id="track-a2",
        name="A2",
        kind=TrackKind.AUDIO,
    )
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")

    assert session.move(
        "clip-video-left",
        new_start=Time.seconds(5),
        target_track_id=video_target.id,
    ).accepted
    command = session.history.entries[0].command
    assert isinstance(command, MoveLinkedAVCommand)
    assert command.after.video.track_id == "track-v2"
    assert command.after.audio.track_id == "track-a1"
    assert session.undo().accepted
    assert session.move(
        "clip-audio-left",
        new_start=Time.seconds(5),
        target_track_id=audio_target.id,
    ).accepted
    second = session.history.entries[-1].command
    assert isinstance(second, MoveLinkedAVCommand)
    assert second.after.video.track_id == "track-v1"
    assert second.after.audio.track_id == "track-a2"


def test_linked_trim_commands_preserve_exact_30000_1001_audio_time() -> None:
    rate = FrameRate(30_000, 1_001)
    asset_start = Time.seconds(1) + Time.frames(30, rate)
    duration = Time.frames(120, rate)
    scenario = make_linked_av_scenario(
        edit_rate=rate,
        source_rate=rate,
        asset_start=asset_start,
        duration=duration,
    )
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")
    frame = Time.frames(1, rate)

    assert session.trim_start("clip-audio-left", new_start=frame).accepted
    start_command = session.history.entries[-1].command
    assert isinstance(start_command, TrimLinkedAVStartCommand)
    audio = scenario.project.get_timeline("timeline-1").get_item("clip-audio-left")
    assert audio.source_range.start == asset_start + frame
    assert session.trim_end(
        "clip-video-left",
        new_end=duration - frame,
    ).accepted
    assert isinstance(
        session.history.entries[-1].command,
        TrimLinkedAVEndCommand,
    )
    assert session.undo().accepted
    assert session.undo().accepted
    restored = scenario.project.get_timeline("timeline-1").get_item(
        "clip-audio-left"
    )
    assert restored.source_range == TimeRange(asset_start, duration)
    assert session.redo().accepted
    assert session.redo().accepted


def test_linked_delete_restores_pair_metadata_and_ids_atomically() -> None:
    scenario = make_linked_av_scenario()
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")

    assert session.delete("clip-audio-left").accepted
    command = session.history.entries[0].command
    assert isinstance(command, DeleteLinkedAVCommand)
    assert command.deleted.video.clip.thaw_metadata() == {
        "movix.test": {"take": 1}
    }
    assert command.deleted.audio.clip.thaw_metadata() == {
        "movix.test": {"channels": [1, 2]}
    }
    assert scenario.project.get_timeline("timeline-1").av_clip_links == ()
    assert session.undo().accepted
    timeline = scenario.project.get_timeline("timeline-1")
    assert timeline.get_av_clip_link("link-left").video_clip_id == "clip-video-left"
    assert session.redo().accepted
    assert timeline is not scenario.project.get_timeline("timeline-1")
    assert scenario.project.get_timeline("timeline-1").av_clip_links == ()


def test_linked_split_redo_reuses_all_three_right_ids() -> None:
    scenario = make_linked_av_scenario()
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")

    assert session.split("clip-video-left", at=Time.seconds(2)).accepted
    command = session.history.entries[0].command
    assert isinstance(command, SplitLinkedAVCommand)
    expected_ids = command.right_ids
    for _ in range(3):
        assert session.undo().accepted
        assert session.redo().accepted
        timeline = scenario.project.get_timeline("timeline-1")
        assert timeline.get_item(expected_ids.right_video_clip_id)
        assert timeline.get_item(expected_ids.right_audio_clip_id)
        assert timeline.get_av_clip_link(expected_ids.right_link_id)


def test_linked_split_redo_right_id_collision_is_history_conflict() -> None:
    scenario = make_linked_av_scenario()
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")
    assert session.split("clip-video-left", at=Time.seconds(2)).accepted
    command = session.history.entries[0].command
    assert isinstance(command, SplitLinkedAVCommand)
    assert session.undo().accepted
    scenario.editor.insert_media_clip(
        clip_id=command.right_ids.right_video_clip_id,
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(5),
        source_range=TimeRange(Time.seconds(10), Time.seconds(1)),
    )
    before = scenario.project.to_dict()

    result = session.redo()

    assert not result.accepted
    assert isinstance(result.error, EditingError)
    assert result.error.code == "history_conflict"
    assert scenario.project.to_dict() == before
    assert session.history.cursor == 0


def test_split_command_rejects_right_snapshot_id_mismatch() -> None:
    scenario = make_linked_av_scenario()
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")
    assert session.split("clip-video-left", at=Time.seconds(2)).accepted
    command = session.history.entries[0].command
    assert isinstance(command, SplitLinkedAVCommand)

    with pytest.raises(ValueError, match="right snapshot"):
        replace(
            command,
            right_ids=replace(
                command.right_ids,
                right_link_id="different-right-link",
            ),
        )


def test_linked_participant_change_is_history_conflict_and_atomic() -> None:
    scenario = make_linked_av_scenario()
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")
    assert session.move("clip-video-left", new_start=Time.seconds(5)).accepted
    scenario.editor.trim_linked_av_end("link-left", Time.seconds(8))
    before_project = scenario.project.to_dict()
    before_entries = session.history.entries
    before_saved_cursor = session.history.saved_cursor

    result = session.undo()

    assert not result.accepted
    assert isinstance(result.error, EditingError)
    assert result.error.code == "history_conflict"
    assert scenario.project.to_dict() == before_project
    assert session.history.entries == before_entries
    assert session.history.cursor == 1
    assert session.history.saved_cursor == before_saved_cursor


def test_linked_edit_after_undo_discards_redo_and_invalidates_saved_branch() -> None:
    scenario = make_linked_av_scenario()
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")
    assert session.move("clip-video-left", new_start=Time.seconds(5)).accepted
    assert session.trim_end("clip-audio-left", new_end=Time.seconds(8)).accepted
    session.mark_saved()
    assert session.history.saved_cursor == 2
    assert session.undo().accepted

    assert session.trim_start(
        "clip-video-left",
        new_start=Time.seconds(6),
    ).accepted

    assert not session.can_redo
    assert session.history.cursor == 2
    assert session.history.saved_cursor is None
    assert session.is_dirty


def test_unrelated_clip_change_is_not_direct_conflict_but_overlap_stays_atomic() -> None:
    scenario = make_linked_av_scenario()
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")
    assert session.move("clip-video-left", new_start=Time.seconds(5)).accepted
    scenario.editor.insert_media_clip(
        clip_id="unrelated-video",
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(10), Time.seconds(1)),
    )
    before = scenario.project.to_dict()

    result = session.undo()

    assert not result.accepted
    assert result.error is not None
    assert result.error.code is ErrorCode.CLIP_OVERLAP
    assert scenario.project.to_dict() == before
    assert session.history.cursor == 1


def test_unrelated_non_overlapping_change_allows_linked_undo() -> None:
    scenario = make_linked_av_scenario()
    session = TimelineEditSession(project=scenario.project, timeline_id="timeline-1")
    assert session.move("clip-audio-left", new_start=Time.seconds(5)).accepted
    scenario.editor.insert_media_clip(
        clip_id="unrelated-video",
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(10),
        source_range=TimeRange(Time.seconds(10), Time.seconds(1)),
    )

    assert session.undo().accepted
    assert _pair_range(scenario.project).start == Time.zero()
    assert scenario.project.get_timeline("timeline-1").get_item("unrelated-video")


def _pair_range(project):
    timeline = project.get_timeline("timeline-1")
    video = timeline.get_item("clip-video-left")
    audio = timeline.get_item("clip-audio-left")
    assert video.timeline_range == audio.timeline_range
    return video.timeline_range
