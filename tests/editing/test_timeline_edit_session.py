from __future__ import annotations

from movix.core import ErrorCode, Time, TimeRange, TrackKind
from movix.editing import EditingError, TimelineEditSession

from tests.core.support import make_scenario


CLIP_ID = "clip-video"


def test_move_undo_and_redo_replay_through_timeline_editor() -> None:
    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)
    target_track = scenario.editor.add_track(
        track_id="track-v2", name="V2", kind=TrackKind.VIDEO
    )

    moved = session.move(
        CLIP_ID,
        new_start=Time.seconds(3),
        target_track_id=target_track.id,
    )
    undone = session.undo()
    redone = session.redo()

    assert moved.accepted
    assert undone.accepted
    assert redone.accepted
    item = scenario.project.get_timeline(scenario.timeline.id).get_item(CLIP_ID)
    assert item.timeline_range.start == Time.seconds(3)
    assert _track_id_for_clip(scenario, CLIP_ID) == target_track.id
    assert session.history.cursor == 1
    assert session.can_undo
    assert not session.can_redo

def test_trim_start_and_trim_end_are_individually_undoable_and_redoable() -> None:
    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    assert session.trim_start(CLIP_ID, new_start=Time.seconds(1)).accepted
    assert _item_range(scenario) == TimeRange(Time.seconds(1), Time.seconds(1))
    assert session.undo().accepted
    assert _item_range(scenario) == TimeRange(Time.zero(), Time.seconds(2))
    assert session.redo().accepted
    assert _item_range(scenario) == TimeRange(Time.seconds(1), Time.seconds(1))

    assert session.undo().accepted
    assert session.trim_end(CLIP_ID, new_end=Time.seconds(1)).accepted
    assert _item_range(scenario) == TimeRange(Time.zero(), Time.seconds(1))
    assert session.undo().accepted
    assert _item_range(scenario) == TimeRange(Time.zero(), Time.seconds(2))
    assert session.redo().accepted
    assert _item_range(scenario) == TimeRange(Time.zero(), Time.seconds(1))


def test_dirty_state_is_derived_from_history_cursor_and_save_baseline() -> None:
    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    assert not session.is_dirty
    assert session.move(CLIP_ID, new_start=Time.seconds(1)).accepted
    assert session.is_dirty
    session.mark_saved()
    assert session.history.saved_cursor == 1
    assert not session.is_dirty

    assert session.move(CLIP_ID, new_start=Time.seconds(2)).accepted
    assert session.is_dirty
    assert session.undo().accepted
    assert not session.is_dirty
    assert session.redo().accepted
    assert session.is_dirty


def test_new_edit_after_undo_discards_redo_branch_and_invalidates_removed_save_baseline() -> None:
    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    assert session.move(CLIP_ID, new_start=Time.seconds(1)).accepted
    assert session.move(CLIP_ID, new_start=Time.seconds(2)).accepted
    session.mark_saved()
    assert session.history.saved_cursor == 2

    assert session.undo().accepted
    assert session.move(CLIP_ID, new_start=Time.seconds(3)).accepted

    assert len(session.history.entries) == 2
    assert not session.can_redo
    assert session.history.saved_cursor is None
    assert session.is_dirty


def test_undo_rejects_external_project_change_as_history_conflict() -> None:
    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    assert session.move(CLIP_ID, new_start=Time.seconds(2)).accepted
    scenario.editor.move(CLIP_ID, new_start=Time.seconds(3))

    result = session.undo()

    assert not result.accepted
    assert isinstance(result.error, EditingError)
    assert result.error.code == "history_conflict"
    assert session.history.cursor == 1
    assert _item_range(scenario).start == Time.seconds(3)


def test_rejected_edit_does_not_create_history_entry() -> None:
    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    result = session.trim_start(CLIP_ID, new_start=Time.seconds(-1))

    assert not result.accepted
    assert result.error is not None
    assert result.error.code is ErrorCode.INVALID_TIME_RANGE
    assert session.history.entries == ()
    assert not session.is_dirty


def _make_scenario_with_video_clip():
    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id=CLIP_ID,
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    return scenario


def _item_range(scenario) -> TimeRange:
    return scenario.project.get_timeline(scenario.timeline.id).get_item(CLIP_ID).timeline_range


def _track_id_for_clip(scenario, clip_id: str) -> str:
    for track in scenario.project.get_timeline(scenario.timeline.id).tracks:
        if any(item.id == clip_id for item in track.items):
            return track.id
    raise AssertionError(f"Clip {clip_id} was not found")