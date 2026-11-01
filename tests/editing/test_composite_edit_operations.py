"""Composite move/trim/slip/slide/split/delete through the shared engine.

Every operation is one history entry and Undo restores the exact graph, proving
the element algebra is reachable from the formal composite operation layer.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ContainerStreamBinding,
    StreamKind,
    AudioStream,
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
    DeleteClipEdit,
    MoveClipEdit,
    PlaceClipsEdit,
    SlideClipEdit,
    SlipClipEdit,
    SplitClipEdit,
    TrimClipEndEdit,
    TrimClipStartEdit,
)
from movix.editing._project_history import ProjectEditStatus
from tests.core.support import (
    local_media_target,
    video_baseline_for,
)
from tests.editing.composite_support import CompositeEngineState, execute, fresh_state, redo, undo

_EDIT_RATE = FrameRate(25)
_VIDEO_OFFSET = Time.seconds(1)
_A1_OFFSET = Time.seconds(2)
_A2_OFFSET = Time.seconds(Fraction(5, 2))

_SESSION_ID = "session-1"
_counter = {"n": 0}


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _project() -> Project:
    project = Project.create(
        name="Edits",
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
            AudioStream(
                "stream-a2",
                Time.seconds(20),
                48000,
                presentation_offset=_A2_OFFSET,
            ),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-1")
    return project


def _video(element_id="element-v", *, at=1, duration=4) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        "stream-v",
        ElementKind.VIDEO,
        TimeRange(_seconds(at), _seconds(duration)),
        presentation_offset=_VIDEO_OFFSET,
        stream_duration=Time.seconds(20),
    )


def _audio(element_id, stream_id, offset, *, at=3, duration=4) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        "asset-1",
        stream_id,
        ElementKind.AUDIO,
        TimeRange(_seconds(at), _seconds(duration)),
        presentation_offset=offset,
        stream_duration=Time.seconds(20),
    )


def _place(components, *, clip_id, at) -> PlaceClipsEdit:
    return PlaceClipsEdit(
        components=tuple(components),
        clip_id=clip_id,
        name="Shot",
        track_id="track-1",
        at=_seconds(at),
    )


def _next_id() -> int:
    _counter["n"] += 1
    return _counter["n"]


def _run(state, operation):
    n = _next_id()
    return execute(
        state, operation, entry_id=f"entry-{n}", prepare_id=f"prepare-{n}"
    )


def _placed_state() -> CompositeEngineState:
    state = fresh_state(_project(), session_id=_SESSION_ID)
    placed = _run(
        state,
        _place(
            (
                _video(),
                _audio("element-a1", "stream-a1", _A1_OFFSET),
                _audio("element-a2", "stream-a2", _A2_OFFSET),
            ),
            clip_id="clip-1",
            at=100,
        ),
    )
    assert isinstance(placed, CompositeEngineState)
    return placed


def _undo_redo(state, before_snapshot):
    undone = undo(state, prepare_id=f"prepare-{_next_id()}")
    assert isinstance(undone, CompositeEngineState)
    assert create_project_semantic_snapshot(undone.project) == before_snapshot
    redone = redo(undone, prepare_id=f"prepare-{_next_id()}")
    assert isinstance(redone, CompositeEngineState)
    return redone


def test_move_keeps_elements_and_undo_restores() -> None:
    state = _placed_state()
    before = create_project_semantic_snapshot(state.project)
    moved = _run(state, MoveClipEdit("clip-1", "track-1", _seconds(200)))
    assert isinstance(moved, CompositeEngineState)
    clip = moved.project.timeline.get_clip("clip-1")
    assert clip.timeline_range.start == _seconds(200)
    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
    ]
    _undo_redo(moved, before)


def test_trim_start_shifts_element_sources_and_undo_restores() -> None:
    state = _placed_state()
    before = create_project_semantic_snapshot(state.project)
    trimmed = _run(state, TrimClipStartEdit("clip-1", _seconds(101)))
    assert isinstance(trimmed, CompositeEngineState)
    clip = trimmed.project.timeline.get_clip("clip-1")
    assert clip.timeline_range.start == _seconds(101)
    by_id = {element.id: element for element in clip.elements}
    assert by_id["element-v"].source_range.start == _seconds(1)
    _undo_redo(trimmed, before)


def test_trim_end_and_delete_and_slip_are_reversible() -> None:
    state = _placed_state()
    placed = create_project_semantic_snapshot(state.project)

    trimmed = _run(state, TrimClipEndEdit("clip-1", _seconds(103)))
    assert isinstance(trimmed, CompositeEngineState)
    assert trimmed.project.timeline.get_clip("clip-1").timeline_range.duration == (
        _seconds(3)
    )
    trimmed_snapshot = create_project_semantic_snapshot(trimmed.project)
    restored = _undo_redo(trimmed, placed)
    assert create_project_semantic_snapshot(restored.project) == trimmed_snapshot

    slipped = _run(restored, SlipClipEdit("clip-1", _seconds(1)))
    assert isinstance(slipped, CompositeEngineState)
    assert slipped.project.timeline.get_clip("clip-1").timeline_range == TimeRange(
        _seconds(100), _seconds(3)
    )
    slipped_snapshot = create_project_semantic_snapshot(slipped.project)
    restored2 = _undo_redo(slipped, trimmed_snapshot)
    assert create_project_semantic_snapshot(restored2.project) == slipped_snapshot

    deleted = _run(restored2, DeleteClipEdit("clip-1"))
    assert isinstance(deleted, CompositeEngineState)
    assert deleted.project.timeline.clips == ()
    undone = undo(deleted, prepare_id=f"prepare-{_next_id()}")
    assert isinstance(undone, CompositeEngineState)
    assert create_project_semantic_snapshot(undone.project) == slipped_snapshot


def test_split_produces_two_clips_and_undo_restores_exact() -> None:
    state = _placed_state()
    before = create_project_semantic_snapshot(state.project)
    split = _run(
        state,
        SplitClipEdit(
            "clip-1", _seconds(102), "clip-1-right", ("element-v-r",)
        ),
    )
    assert isinstance(split, CompositeEngineState)
    ids = [clip.id for clip in split.project.timeline.clips]
    assert ids == ["clip-1", "clip-1-right"]
    left = split.project.timeline.get_clip("clip-1")
    right = split.project.timeline.get_clip("clip-1-right")
    assert [element.id for element in left.elements] == ["element-v"]
    assert [element.id for element in right.elements] == [
        "element-v-r",
        "element-a1",
        "element-a2",
    ]
    assert left.primary_element_id == "element-v"
    assert right.primary_element_id == "element-v-r"
    _undo_redo(split, before)


def test_slide_moves_clip_and_compensates_neighbours() -> None:
    state = fresh_state(_project(), session_id=_SESSION_ID)
    state = _run(state, _place((_video("element-l"),), clip_id="clip-0", at=96))
    state = _run(state, _place((_video("element-v1"),), clip_id="clip-1", at=100))
    state = _run(state, _place((_video("element-v2"),), clip_id="clip-2", at=104))
    assert isinstance(state, CompositeEngineState)
    before = create_project_semantic_snapshot(state.project)

    slid = _run(state, SlideClipEdit("clip-1", _seconds(1)))
    assert isinstance(slid, CompositeEngineState)
    assert slid.project.timeline.get_clip("clip-1").timeline_range.start == _seconds(
        101
    )
    assert slid.project.timeline.get_clip("clip-2").timeline_range.start == _seconds(
        105
    )
    _undo_redo(slid, before)
