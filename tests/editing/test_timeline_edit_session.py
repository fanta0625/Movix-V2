from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from movix.core import CoreError, ErrorCode, Time, TimeRange, TrackKind
from movix.editing import (
    DeleteClipCommand,
    EditingError,
    SplitClipCommand,
    TimelineEditSession,
)
from movix.editing._snapshots import (
    FrozenJSONDict,
    FrozenJSONList,
    freeze_json,
    thaw_json,
)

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


def test_delete_media_clip_undo_redo_restores_snapshot_and_core_sort_order() -> None:
    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-before",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(0),
        source_range=TimeRange(Time.seconds(0), Time.seconds(1)),
    )
    target = scenario.editor.insert_media_clip(
        clip_id="clip-delete",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(2),
        source_range=TimeRange(Time.seconds(5), Time.seconds(1)),
        name="Delete me",
        metadata={"movix.test": {"tags": ["a", "b"]}},
    )
    scenario.editor.insert_media_clip(
        clip_id="clip-after",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(4),
        source_range=TimeRange(Time.seconds(10), Time.seconds(1)),
    )
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    assert session.delete(target.id).accepted
    command = session.history.entries[0].command
    assert isinstance(command, DeleteClipCommand)
    assert command.track_id == scenario.video_track.id
    assert command.deleted.clip_id == target.id
    assert command.deleted.thaw_metadata() == {"movix.test": {"tags": ["a", "b"]}}
    assert session.undo().accepted
    assert _item(scenario, target.id) == target
    assert _track_item_ids(scenario, scenario.video_track.id) == [
        "clip-before",
        "clip-delete",
        "clip-after",
    ]
    assert session.redo().accepted
    assert not _has_item(scenario, target.id)


def test_delete_text_clip_is_undoable_and_redoable() -> None:
    scenario = make_scenario()
    clip = scenario.editor.insert_text_clip(
        clip_id="text-delete",
        track_id=scenario.subtitle_track.id,
        text="Delete subtitle",
        timeline_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        name="Subtitle",
        metadata={"movix.test": {"language": "zh"}},
    )
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    assert session.delete(clip.id).accepted
    assert session.undo().accepted
    assert _item(scenario, clip.id) == clip
    assert session.redo().accepted
    assert not _has_item(scenario, clip.id)


def test_split_media_clip_undo_redo_preserves_the_right_clip_id() -> None:
    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    assert session.split(CLIP_ID, at=Time.seconds(1)).accepted
    command = session.history.entries[0].command
    assert isinstance(command, SplitClipCommand)
    right_id = command.right_after.clip_id
    assert command.left_after.timeline_range == TimeRange(Time.zero(), Time.seconds(1))
    assert command.right_after.timeline_range == TimeRange(Time.seconds(1), Time.seconds(1))
    assert command.right_after.source_range == TimeRange(Time.seconds(1), Time.seconds(1))

    assert session.undo().accepted
    assert _item_range(scenario) == TimeRange(Time.zero(), Time.seconds(2))
    assert session.redo().accepted
    assert _has_item(scenario, right_id)
    assert session.undo().accepted
    assert session.redo().accepted
    assert _has_item(scenario, right_id)


def test_split_text_clip_snapshots_are_undoable_and_redoable() -> None:
    scenario = make_scenario()
    clip = scenario.editor.insert_text_clip(
        clip_id="text-split",
        track_id=scenario.subtitle_track.id,
        text="Keep text",
        timeline_range=TimeRange(Time.zero(), Time.seconds(2)),
        metadata={"movix.test": {"caption": ["one"]}},
    )
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    assert session.split(clip.id, at=Time.seconds(1)).accepted
    command = session.history.entries[0].command
    assert isinstance(command, SplitClipCommand)
    assert command.left_after.text == "Keep text"
    assert command.right_after.text == "Keep text"
    assert command.left_after.metadata == command.right_after.metadata
    assert session.undo().accepted
    assert _item(scenario, clip.id) == clip
    assert session.redo().accepted
    assert _has_item(scenario, command.right_after.clip_id)


def test_freeze_json_is_deeply_immutable_deterministic_and_thawable() -> None:
    source = {
        "plugin.test": {"enabled": True},
        "movix.test": {"items": [{"name": "first"}, "second"]},
    }
    equivalent = {
        "movix.test": {"items": [{"name": "first"}, "second"]},
        "plugin.test": {"enabled": True},
    }

    frozen = freeze_json(source)
    assert isinstance(frozen, FrozenJSONDict)
    assert frozen == freeze_json(equivalent)
    nested_items = frozen.items[0][1]
    assert isinstance(nested_items, FrozenJSONDict)
    assert isinstance(nested_items.items[0][1], FrozenJSONList)
    with pytest.raises(FrozenInstanceError):
        frozen.items = ()  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        nested_items.items = ()  # type: ignore[misc]

    source["movix.test"]["items"][0]["name"] = "changed"
    thawed = thaw_json(frozen)
    assert thawed == {
        "movix.test": {"items": [{"name": "first"}, "second"]},
        "plugin.test": {"enabled": True},
    }
    thawed["movix.test"]["items"].append("third")  # type: ignore[index]
    assert thaw_json(frozen) == {
        "movix.test": {"items": [{"name": "first"}, "second"]},
        "plugin.test": {"enabled": True},
    }


def test_unrelated_external_clip_changes_do_not_block_delete_or_split_history() -> None:
    scenario = _make_scenario_with_video_clip()
    unrelated = scenario.editor.insert_media_clip(
        clip_id="clip-unrelated",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(3), Time.seconds(1)),
    )
    delete_session = TimelineEditSession(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    assert delete_session.delete(CLIP_ID).accepted
    scenario.editor.move(unrelated.id, new_start=Time.seconds(4))
    assert delete_session.undo().accepted

    split_session = TimelineEditSession(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    assert split_session.split(CLIP_ID, at=Time.seconds(1)).accepted
    scenario.editor.move(unrelated.id, new_start=Time.seconds(5))
    assert split_session.undo().accepted
    assert split_session.redo().accepted


def test_split_undo_rejects_changed_participating_clips_as_history_conflicts() -> None:
    actions = ("move", "trim", "track", "replace", "delete")
    for action in actions:
        scenario = _make_scenario_with_video_clip()
        session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)
        assert session.split(CLIP_ID, at=Time.seconds(1)).accepted
        command = session.history.entries[0].command
        assert isinstance(command, SplitClipCommand)
        right_id = command.right_after.clip_id
        if action == "move":
            scenario.editor.move(right_id, new_start=Time.seconds(2))
        elif action == "trim":
            scenario.editor.trim_end(right_id, Time.seconds("1.04"))
        elif action == "track":
            target_track = scenario.editor.add_track(name="V2", kind=TrackKind.VIDEO)
            scenario.editor.move(right_id, new_start=Time.seconds(1), target_track_id=target_track.id)
        elif action == "replace":
            scenario.editor.delete_clip(right_id)
            scenario.editor.insert_media_clip(
                clip_id=right_id,
                track_id=scenario.video_track.id,
                asset_id=scenario.asset.id,
                stream_id="video-0",
                at=Time.seconds(1),
                source_range=TimeRange(Time.seconds(5), Time.seconds(1)),
            )
        else:
            scenario.editor.delete_clip(right_id)
        before = scenario.project.to_dict()

        result = session.undo()

        assert not result.accepted, action
        assert isinstance(result.error, EditingError), action
        assert result.error.code == "history_conflict", action
        assert session.history.cursor == 1, action
        assert scenario.project.to_dict() == before, action


def test_delete_undo_rejects_id_collision_and_core_rejection_without_history_changes() -> None:
    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)
    assert session.delete(CLIP_ID).accepted
    scenario.editor.insert_media_clip(
        clip_id=CLIP_ID,
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
    )
    before_collision = scenario.project.to_dict()

    collision = session.undo()

    assert not collision.accepted
    assert isinstance(collision.error, EditingError)
    assert collision.error.code == "history_conflict"
    assert session.history.cursor == 1
    assert scenario.project.to_dict() == before_collision

    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)
    assert session.delete(CLIP_ID).accepted
    scenario.editor.insert_media_clip(
        clip_id="clip-blocker",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(1),
        source_range=TimeRange(Time.seconds(5), Time.seconds(1)),
    )
    before_rejection = scenario.project.to_dict()
    saved_cursor = session.history.saved_cursor

    rejected = session.undo()

    assert not rejected.accepted
    assert rejected.error is not None
    assert rejected.error.code is ErrorCode.CLIP_OVERLAP
    assert session.history.cursor == 1
    assert session.history.saved_cursor == saved_cursor
    assert scenario.project.to_dict() == before_rejection


def test_split_redo_id_collision_is_a_history_conflict() -> None:
    scenario = _make_scenario_with_video_clip()
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)
    assert session.split(CLIP_ID, at=Time.seconds(1)).accepted
    command = session.history.entries[0].command
    assert isinstance(command, SplitClipCommand)
    assert session.undo().accepted
    scenario.editor.insert_media_clip(
        clip_id=command.right_after.clip_id,
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(5), Time.seconds(1)),
    )
    before = scenario.project.to_dict()

    result = session.redo()

    assert not result.accepted
    assert isinstance(result.error, EditingError)
    assert result.error.code == "history_conflict"
    assert session.history.cursor == 0
    assert scenario.project.to_dict() == before


def test_structural_edit_after_undo_discards_redo_and_invalidates_save_baseline() -> None:
    scenario = _make_scenario_with_video_clip()
    other = scenario.editor.insert_media_clip(
        clip_id="clip-other",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(3), Time.seconds(1)),
    )
    session = TimelineEditSession(project=scenario.project, timeline_id=scenario.timeline.id)

    assert session.delete(CLIP_ID).accepted
    session.mark_saved()
    assert session.undo().accepted
    assert session.move(other.id, new_start=Time.seconds(4)).accepted

    assert not session.can_redo
    assert session.history.saved_cursor is None
    assert session.is_dirty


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


def _item(scenario, clip_id: str):
    return scenario.project.get_timeline(scenario.timeline.id).get_item(clip_id)


def _has_item(scenario, clip_id: str) -> bool:
    try:
        _item(scenario, clip_id)
    except CoreError:
        return False
    return True


def _track_item_ids(scenario, track_id: str) -> list[str]:
    return [
        item.id
        for item in scenario.project.get_timeline(scenario.timeline.id)
        .get_track(track_id)
        .items
    ]
