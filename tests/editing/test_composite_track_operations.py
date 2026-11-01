"""Composite Track/Element control operations through the shared engine."""

from __future__ import annotations

from fractions import Fraction
from dataclasses import replace

import pytest

from movix.core import (
    ContainerStreamBinding,
    StreamKind,
    AudioStream,
    Clip,
    CoreError,
    ErrorCode,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    VideoStream,
)
from movix.core._clip import TrackKind, ElementKind
from movix.core._placement import PlacementComponent
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.editing._edits import (
    PlaceClipsEdit,
    RemoveTrackEdit,
    RenameTrackEdit,
    ReorderTrackEdit,
    SetElementMuteEdit,
    SetMainMediaTrackEdit,
    SetTrackLockEdit,
    SetTrackMuteEdit,
    SetTrackSoloEdit,
    SetTrackSyncLockEdit,
)
from movix.editing._project_history import ProjectEditStatus
from tests.core.support import (
    insert_caption_track,
    local_media_target,
    video_baseline_for,
)
from tests.editing.composite_support import (
    CompositeEngineState,
    execute,
    fresh_state,
    redo,
    undo,
)

_EDIT_RATE = FrameRate(25)
_VIDEO_OFFSET = Time.seconds(1)
_A1_OFFSET = Time.seconds(2)
_SESSION_ID = "session-1"
_counter = {"n": 0}


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _project() -> Project:
    project = Project.create(
        name="Tracks",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(20),
            presentation_offset=_VIDEO_OFFSET,
            frame_rate=_EDIT_RATE,
            container_stream_index=0,
        ),
        streams=(
            VideoStream(
                "stream-v",
                Time.seconds(20),
                frame_rate=_EDIT_RATE,
                presentation_offset=_VIDEO_OFFSET,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                "stream-a1",
                Time.seconds(20),
                48000,
                presentation_offset=_A1_OFFSET,
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-1")
    editor.add_track(track_id="track-2", name="M2", kind=TrackKind.MEDIA)
    insert_caption_track(editor, track_id="cap-1", name="C1")
    return project


def _next():
    _counter["n"] += 1
    return _counter["n"]


def _run(state, operation):
    n = _next()
    return execute(
        state, operation, entry_id=f"entry-{n}", prepare_id=f"prepare-{n}"
    )


def _state_with_clip() -> CompositeEngineState:
    state = fresh_state(_project(), session_id=_SESSION_ID)
    placed = _run(
        state,
        PlaceClipsEdit(
            components=(
                PlacementComponent(
                    "element-v",
                    "asset-1",
                    "stream-v",
                    ElementKind.VIDEO,
                    TimeRange(_seconds(1), _seconds(4)),
                    presentation_offset=_VIDEO_OFFSET,
                    stream_duration=Time.seconds(20),
                ),
                PlacementComponent(
                    "element-a1",
                    "asset-1",
                    "stream-a1",
                    ElementKind.AUDIO,
                    TimeRange(_seconds(3), _seconds(4)),
                    presentation_offset=_A1_OFFSET,
                    stream_duration=Time.seconds(20),
                ),
            ),
            clip_id="clip-1",
            name="Shot",
            track_id="track-1",
            at=_seconds(100),
        ),
    )
    assert isinstance(placed, CompositeEngineState)
    return placed


def _reversible(operation, check):
    state = _state_with_clip()
    before = create_project_semantic_snapshot(state.project)
    changed = _run(state, operation)
    assert isinstance(changed, CompositeEngineState)
    check(changed)
    undone = undo(changed, prepare_id=f"prepare-{_next()}")
    assert isinstance(undone, CompositeEngineState)
    assert create_project_semantic_snapshot(undone.project) == before
    redone = redo(undone, prepare_id=f"prepare-{_next()}")
    assert isinstance(redone, CompositeEngineState)


def test_rename_reorder_are_single_entry_and_reversible() -> None:
    _reversible(
        RenameTrackEdit("track-2", "Renamed"),
        lambda state: state.project.timeline.get_track("track-2").name == "Renamed",
    )
    _reversible(
        ReorderTrackEdit("track-2", 0),
        lambda state: state.project.timeline.tracks[0].id == "track-2",
    )


def test_lock_sync_mute_solo_are_reversible() -> None:
    _reversible(
        SetTrackLockEdit("track-1", True),
        lambda state: state.project.timeline.get_track("track-1").locked is True,
    )
    _reversible(
        SetTrackSyncLockEdit("track-2", False),
        lambda state: state.project.timeline.get_track("track-2").sync_locked
        is False,
    )
    _reversible(
        SetTrackMuteEdit("track-2", True),
        lambda state: state.project.timeline.get_track("track-2").muted is True,
    )
    _reversible(
        SetTrackSoloEdit("track-2", True),
        lambda state: state.project.timeline.get_track("track-2").soloed is True,
    )


def test_unlocked_empty_track_removal_is_reversible() -> None:
    _reversible(
        RemoveTrackEdit("track-2"),
        lambda state: all(
            track.id != "track-2" for track in state.project.timeline.tracks
        ),
    )


def test_locked_track_removal_is_rejected_without_change() -> None:
    state = _run(_state_with_clip(), SetTrackLockEdit("track-2", True))
    assert isinstance(state, CompositeEngineState)
    before = create_project_semantic_snapshot(state.project)
    result = _run(state, RemoveTrackEdit("track-2"))
    assert not isinstance(result, CompositeEngineState)
    assert result.status is ProjectEditStatus.REJECTED
    assert create_project_semantic_snapshot(state.project) == before
    assert state.project.timeline.get_track("track-2").locked is True


def test_locked_track_mute_and_solo_are_rejected_without_change() -> None:
    state = _run(_state_with_clip(), SetTrackLockEdit("track-1", True))
    assert isinstance(state, CompositeEngineState)
    before = create_project_semantic_snapshot(state.project)
    for operation in (
        SetTrackMuteEdit("track-1", True),
        SetTrackSoloEdit("track-1", True),
    ):
        result = _run(state, operation)
        assert not isinstance(result, CompositeEngineState)
        assert result.status is ProjectEditStatus.REJECTED
        assert create_project_semantic_snapshot(state.project) == before
    track = state.project.timeline.get_track("track-1")
    assert track.locked is True
    assert track.muted is False
    assert track.soloed is False


def test_caption_track_mute_is_rejected_without_change() -> None:
    state = _state_with_clip()
    before = create_project_semantic_snapshot(state.project)
    result = _run(state, SetTrackMuteEdit("cap-1", True))
    assert not isinstance(result, CompositeEngineState)
    assert result.status is ProjectEditStatus.REJECTED
    assert create_project_semantic_snapshot(state.project) == before


def test_element_mute_is_reversible_and_video_rejects() -> None:
    _reversible(
        SetElementMuteEdit("clip-1", "element-a1", True),
        lambda state: state.project.timeline.get_clip("clip-1")
        .element("element-a1")
        .muted
        is True,
    )
    state = _state_with_clip()
    before = create_project_semantic_snapshot(state.project)
    result = _run(state, SetElementMuteEdit("clip-1", "element-v", True))
    assert not isinstance(result, CompositeEngineState)
    assert result.status is ProjectEditStatus.REJECTED
    assert create_project_semantic_snapshot(state.project) == before


def test_set_main_media_track_is_reversible_and_undo_restores() -> None:
    state = _state_with_clip()
    before = create_project_semantic_snapshot(state.project)
    changed = _run(state, SetMainMediaTrackEdit("track-2"))
    assert isinstance(changed, CompositeEngineState)
    assert changed.project.sequence.main_media_track_id == "track-2"
    undone = undo(changed, prepare_id=f"prepare-{_next()}")
    assert isinstance(undone, CompositeEngineState)
    assert undone.project.sequence.main_media_track_id == "track-1"
    assert create_project_semantic_snapshot(undone.project) == before


def test_set_main_track_compacts_all_clips_in_one_reversible_edit() -> None:
    state = _state_with_clip()
    editor = state.project.edit_timeline(state.project.timeline.id)
    first = state.project.timeline.get_clip("clip-1")
    elements = tuple(
        replace(element, id=f"second-{element.id}")
        for element in first.elements
    )
    editor.insert_clip("track-1", Clip(
        id="clip-2",
        name=first.name,
        timeline_range=TimeRange(
            Time.seconds(110), first.timeline_range.duration,
        ),
        elements=elements,
        primary_element_id=f"second-{first.primary_element_id}",
        compositing=first.compositing,
    ))
    editor.set_main_media_track(None)
    before = create_project_semantic_snapshot(state.project)
    original = state.project.timeline.get_track("track-1").items
    changed = _run(state, SetMainMediaTrackEdit("track-1"))
    assert isinstance(changed, CompositeEngineState)
    assert changed.revision == state.revision + 1
    clips = changed.project.timeline.get_track("track-1").items
    assert [clip.timeline_range.start for clip in clips] == [
        Time.zero(), first.timeline_range.duration,
    ]
    for old, new in zip(original, clips, strict=True):
        assert new.id == old.id
        assert new.elements == old.elements
        assert new.timeline_range.duration == old.timeline_range.duration
    assert changed.project.timeline.get_track("track-2") == (
        state.project.timeline.get_track("track-2")
    )
    undone = undo(changed, prepare_id=f"prepare-{_next()}")
    assert isinstance(undone, CompositeEngineState)
    assert create_project_semantic_snapshot(undone.project) == before
    redone = redo(undone, prepare_id=f"prepare-{_next()}")
    assert isinstance(redone, CompositeEngineState)
    assert create_project_semantic_snapshot(redone.project) == (
        create_project_semantic_snapshot(changed.project)
    )


def test_set_main_track_rejects_locked_compaction_without_side_effects() -> None:
    state = _state_with_clip()
    editor = state.project.edit_timeline(state.project.timeline.id)
    editor.set_main_media_track(None)
    editor.set_track_locked("track-1", True)
    before = create_project_semantic_snapshot(state.project)
    result = _run(state, SetMainMediaTrackEdit("track-1"))
    assert not isinstance(result, CompositeEngineState)
    assert result.status is ProjectEditStatus.REJECTED
    assert create_project_semantic_snapshot(state.project) == before


@pytest.mark.parametrize("track_id", ["track-1", None])
def test_main_track_repeat_or_clear_preserves_existing_gaps(
    track_id: str | None,
) -> None:
    state = _state_with_clip()
    before = state.project.timeline
    result = _run(state, SetMainMediaTrackEdit(track_id))
    if track_id is None:
        assert isinstance(result, CompositeEngineState)
        assert result.project.timeline == before
    else:
        assert not isinstance(result, CompositeEngineState)
        assert result.status is ProjectEditStatus.NO_OP
