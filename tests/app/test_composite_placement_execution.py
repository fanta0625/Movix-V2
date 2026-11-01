"""Q1-A placement plan -> one composite history entry (``OPEN-087``).

End-to-end at the app layer: the Source patch AUDIO multi-selection is resolved
into a frozen composite placement plan and committed as exactly one history
entry on the shared editing engine, with exact Undo/Redo. The production owner
of the session lifecycle is the app ``ProjectSession``; this module covers the
plan + transaction/engine chain.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app.placement import resolve_placement_plan
from movix.app.source_range import SourceRange, SourceRangeSession
from movix.app.target_patch import (
    PatchComponent,
    SourceAvailability,
    SourceComponent,
    TargetPatchSession,
)
from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    CoreError,
    ErrorCode,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    StreamKind,
    Time,
    TimeRange,
    VideoStream,
)
from movix.core._clip import TrackKind, ElementKind
from movix.core import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.editing._edits import PlaceClipsEdit
from movix.editing._project_history import ProjectEditStatus
from tests.core.support import local_media_target, video_baseline_for
from tests.editing.composite_support import (
    CompositeEngineState,
    execute,
    fresh_state,
    redo,
    undo,
)

_EDIT_RATE = FrameRate(25)
_SESSION_ID = "session-1"


def _seconds(value: str | int | Fraction) -> Time:
    return Time.seconds(value)


def _range(start: str | int | Fraction, duration: str | int | Fraction) -> TimeRange:
    return TimeRange(_seconds(start), _seconds(duration))


_WINDOW = _range(2, 58)


def _streams():
    return (
        VideoStream(
            "stream-v",
            Time.seconds(60),
            frame_rate=_EDIT_RATE,
            presentation_offset=Time.zero(),
            binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
        ),
        AudioStream(
            "stream-a1", Time.seconds(60), 48000, presentation_offset=Time.seconds(1)
        ),
        AudioStream(
            "stream-a2", Time.seconds(60), 48000, presentation_offset=Time.seconds(2)
        ),
    )


def _asset() -> Asset:
    return Asset(
        "asset-1",
        "Camera",
        local_media_target("media/camera.mov"),
        _streams(),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(60),
            frame_rate=_EDIT_RATE,
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )


def _availability() -> SourceAvailability:
    windows = {
        "stream-v": _WINDOW,
        "stream-a1": _WINDOW,
        "stream-a2": _WINDOW,
    }
    return SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(PatchComponent.VIDEO, ("stream-v",), None, True),
            SourceComponent(
                PatchComponent.AUDIO, ("stream-a1", "stream-a2"), None, True
            ),
        ),
        common_range=_WINDOW,
        source_range=None,
        stream_ranges=tuple(windows.items()),
    )


def _session() -> TargetPatchSession:
    session = TargetPatchSession()
    session.set_patch(
        "asset-1",
        PatchComponent.VIDEO,
        enabled=True,
        target_track_id="track-v",
        stream_id="stream-v",
    )
    session.set_patch(
        "asset-1",
        PatchComponent.AUDIO,
        enabled=True,
        target_track_id="track-v",
        stream_id="stream-a1",
    )
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a2"))
    return session


def _project() -> Project:
    project = Project.create(
        name="Placement",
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
        streams=_streams(),
        expected_media_baseline=video_baseline_for(
            duration=Time.seconds(60),
            frame_rate=_EDIT_RATE,
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-v", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-v")
    return project


def _plan():
    return resolve_placement_plan(
        session=_session(),
        asset=_asset(),
        availability=_availability(),
        range_session=SourceRangeSession(),
        at=_seconds(100),
        track_id="track-v",
        clip_id="clip-1",
        video_element_id="element-v",
        audio_element_ids={
            "stream-a1": "element-a1",
            "stream-a2": "element-a2",
        },
        name="Shot",
    )


def _operation(plan) -> PlaceClipsEdit:
    return PlaceClipsEdit(
        components=plan.components,
        clip_id=plan.clip_id,
        name=plan.name,
        track_id=plan.track_id,
        at=plan.at,
        primary_element_id=plan.primary_element_id,
    )


def test_plan_freezes_video_then_stable_audio_order() -> None:
    plan = _plan()
    assert [item.kind for item in plan.components] == [
        ElementKind.VIDEO,
        ElementKind.AUDIO,
        ElementKind.AUDIO,
    ]
    assert [item.stream_id for item in plan.components] == [
        "stream-v",
        "stream-a1",
        "stream-a2",
    ]
    assert plan.primary_element_id == "element-v"
    assert plan.audio_element_ids == ("element-a1", "element-a2")
    assert all(item.element_id != item.stream_id for item in plan.components)


def test_execute_two_audio_placement_is_one_entry_with_exact_undo_redo() -> None:
    state = fresh_state(_project(), session_id=_SESSION_ID)
    base_snapshot = create_project_semantic_snapshot(state.project)

    placed = execute(
        state,
        _operation(_plan()),
        entry_id="entry-1",
        prepare_id="prepare-1",
    )
    assert isinstance(placed, CompositeEngineState)
    assert len(placed.history.entries) == 1
    assert placed.revision == 1

    clips = placed.project.timeline.clips
    assert len(clips) == 1
    clip = clips[0]
    assert clip.id == "clip-1"
    assert clip.timeline_range.start == _seconds(100)
    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
    ]
    assert clip.primary_element_id == "element-v"
    by_id = {element.id: element for element in clip.elements}
    # Presentation window [2s, 60s); stream-local range subtracts the offset.
    assert by_id["element-v"].source_range.start == _seconds(2)
    assert by_id["element-a1"].source_range.start == _seconds(1)
    assert by_id["element-a2"].source_range.start == _seconds(0)
    after_snapshot = create_project_semantic_snapshot(placed.project)

    undone = undo(placed, prepare_id="prepare-2")
    assert isinstance(undone, CompositeEngineState)
    assert create_project_semantic_snapshot(undone.project) == base_snapshot
    assert undone.project.timeline.clips == ()

    redone = redo(undone, prepare_id="prepare-3")
    assert isinstance(redone, CompositeEngineState)
    assert create_project_semantic_snapshot(redone.project) == after_snapshot


def test_invalid_audio_selection_rejects_before_any_edit() -> None:
    session = _session()
    session.set_audio_selection("asset-1", ("stream-a1", "stream-a3"))
    state = fresh_state(_project(), session_id=_SESSION_ID)
    before = create_project_semantic_snapshot(state.project)
    with pytest.raises(CoreError) as info:
        resolve_placement_plan(
            session=session,
            asset=_asset(),
            availability=_availability(),
            range_session=SourceRangeSession(),
            at=_seconds(100),
            track_id="track-v",
            clip_id="clip-1",
            video_element_id="element-v",
            audio_element_ids={
                "stream-a1": "element-a1",
                "stream-a3": "element-a3",
            },
        )
    assert info.value.code is ErrorCode.ENTITY_NOT_FOUND
    assert create_project_semantic_snapshot(state.project) == before
    assert state.history.entries == ()


def _multi_audio_components():
    return _plan().components


def test_append_request_consumes_two_audio_in_one_entry() -> None:
    from movix.editing._edits import AppendClipsEdit

    state = fresh_state(_project(), session_id=_SESSION_ID)
    appended = execute(
        state,
        AppendClipsEdit(
            components=_multi_audio_components(),
            clip_id="clip-1",
            name="Shot",
            track_id="track-v",
            primary_element_id="element-v",
        ),
        entry_id="entry-append",
        prepare_id="prepare-append",
    )
    assert isinstance(appended, CompositeEngineState)
    assert len(appended.history.entries) == 1
    clip = appended.project.timeline.get_clip("clip-1")
    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
    ]


def test_insert_request_consumes_two_audio_in_one_entry() -> None:
    from movix.editing._edits import InsertClipsEdit

    state = fresh_state(_project(), session_id=_SESSION_ID)
    inserted = execute(
        state,
        InsertClipsEdit(
            components=_multi_audio_components(),
            clip_id="clip-1",
            name="Shot",
            track_id="track-v",
            at=_seconds(100),
            primary_element_id="element-v",
        ),
        entry_id="entry-insert",
        prepare_id="prepare-insert",
    )
    assert isinstance(inserted, CompositeEngineState)
    assert len(inserted.history.entries) == 1
    clip = inserted.project.timeline.get_clip("clip-1")
    assert clip.timeline_range.start == _seconds(100)
    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
    ]


def test_overwrite_request_consumes_two_audio_in_one_entry() -> None:
    from movix.editing._edits import OverwriteClipsEdit

    state = fresh_state(_project(), session_id=_SESSION_ID)
    overwritten = execute(
        state,
        OverwriteClipsEdit(
            components=_multi_audio_components(),
            clip_id="clip-1",
            name="Shot",
            track_id="track-v",
            at=_seconds(100),
            primary_element_id="element-v",
        ),
        entry_id="entry-overwrite",
        prepare_id="prepare-overwrite",
    )
    assert isinstance(overwritten, CompositeEngineState)
    assert len(overwritten.history.entries) == 1
    clip = overwritten.project.timeline.get_clip("clip-1")
    assert [element.id for element in clip.elements] == [
        "element-v",
        "element-a1",
        "element-a2",
    ]


def test_same_asset_placed_twice_gets_distinct_element_identities() -> None:
    """Element identity is instance identity, never derived from stream_id."""

    first = _plan()
    second = resolve_placement_plan(
        session=_session(),
        asset=_asset(),
        availability=_availability(),
        range_session=SourceRangeSession(),
        at=_seconds(100),
        track_id="track-v",
        clip_id="clip-2",
        video_element_id="element-v-2",
        audio_element_ids={
            "stream-a1": "element-a1-2",
            "stream-a2": "element-a2-2",
        },
    )
    assert first.clip_id != second.clip_id
    assert set(first.audio_element_ids).isdisjoint(second.audio_element_ids)
    assert first.video_element_ids != second.video_element_ids
