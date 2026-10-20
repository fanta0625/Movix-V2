"""Editing tests for the persistent Sequence point marker closed loop."""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    CoreError,
    ErrorCode,
    FrameRate,
    MarkerColor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    SequenceMarker,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.editing import (
    AddSequenceMarkerEdit,
    DeleteClipEdit,
    DeleteSequenceMarkerEdit,
    MoveClipEdit,
    MoveSequenceMarkerEdit,
    ProjectEditRequest,
    ProjectEditStatus,
    RecolorSequenceMarkerEdit,
    RenameSequenceMarkerEdit,
)
from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_media_clip, local_media_target


def _settings(rate: FrameRate = FrameRate(30, 1)) -> ProgramSettings:
    return ProgramSettings(rate, ProgramCanvas(1920, 1080, Fraction(1, 1)))


def _project() -> Project:
    return Project.create(
        name="Marker Edit",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=_settings(),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )


def _project_with_clip() -> Project:
    """Build one Project whose only content is a 5 s Media Clip."""

    project = _project()
    project.add_asset(
        asset_id="asset-1",
        name="Media",
        semantic_media_target=local_media_target("media/marker.mov"),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                frame_rate=FrameRate(30, 1),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id="track-v1",
        clip_id="clip-media-1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(5)),
    )
    return project


def _execute(session, operation, *, name: str = "Marker edit"):
    observation = session.observe()
    return session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(operation,),
            name=name,
        )
    )


def _markers(session) -> tuple[SequenceMarker, ...]:
    return session.observe().project.sequence.markers


def test_add_marker_commits_one_history_entry_and_round_trips_dirty() -> None:
    _, session = stage_session(project=_project())
    result = _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-1", Time.seconds(1), "Cue", MarkerColor.GREEN)),
        name="Add marker",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _markers(session) == (
        SequenceMarker("marker-1", Time.seconds(1), "Cue", MarkerColor.GREEN),
    )
    observation = session.observe()
    assert observation.state.is_dirty
    assert observation.editing.history.entry_count == 1
    assert observation.editing.history.cursor == 1

    undo = session.editing.undo(expected=observation.editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    assert _markers(session) == ()
    assert not session.observe().state.is_dirty

    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    assert _markers(session)[0].id == "marker-1"
    assert session.observe().state.is_dirty


def test_move_marker_changes_only_time_and_reorders() -> None:
    project = _project()
    _, session = stage_session(project=project)
    _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-a", Time.seconds(1), "A")),
    )
    _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-b", Time.seconds(2), "B")),
    )
    assert [m.id for m in _markers(session)] == ["marker-a", "marker-b"]

    result = _execute(
        session,
        MoveSequenceMarkerEdit("marker-a", Time.seconds(3)),
        name="Move marker",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _markers(session) == (
        SequenceMarker("marker-b", Time.seconds(2), "B", MarkerColor.DEFAULT),
        SequenceMarker("marker-a", Time.seconds(3), "A", MarkerColor.DEFAULT),
    )

    undo = session.editing.undo(expected=session.observe().editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    assert _markers(session) == (
        SequenceMarker("marker-a", Time.seconds(1), "A", MarkerColor.DEFAULT),
        SequenceMarker("marker-b", Time.seconds(2), "B", MarkerColor.DEFAULT),
    )


def test_rename_and_recolor_marker_preserve_time_and_identity() -> None:
    _, session = stage_session(project=_project())
    _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-a", Time.seconds(1), "A")),
    )
    rename = _execute(
        session,
        RenameSequenceMarkerEdit("marker-a", "Review"),
        name="Rename marker",
    )
    assert rename.status is ProjectEditStatus.COMMITTED
    recolor = _execute(
        session,
        RecolorSequenceMarkerEdit("marker-a", MarkerColor.MAGENTA),
        name="Recolor marker",
    )
    assert recolor.status is ProjectEditStatus.COMMITTED
    assert _markers(session) == (
        SequenceMarker("marker-a", Time.seconds(1), "Review", MarkerColor.MAGENTA),
    )


def test_delete_marker_removes_only_that_identity() -> None:
    _, session = stage_session(project=_project())
    _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-a", Time.seconds(1), "A")),
    )
    _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-b", Time.seconds(2), "B")),
    )
    result = _execute(
        session,
        DeleteSequenceMarkerEdit("marker-a"),
        name="Delete marker",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _markers(session) == (
        SequenceMarker("marker-b", Time.seconds(2), "B", MarkerColor.DEFAULT),
    )


def test_unknown_marker_operation_is_rejected_without_side_effects() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    result = _execute(
        session,
        MoveSequenceMarkerEdit("missing", Time.seconds(2)),
        name="Move marker",
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.project.sequence.markers == before.project.sequence.markers
    assert after.editing.version == before.editing.version
    assert after.editing.history.entry_count == 0
    assert not after.state.is_dirty


def test_misaligned_marker_edit_is_rejected_without_side_effects() -> None:
    _, session = stage_session(project=_project())
    before = session.observe()
    result = _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-a", Time(1, 100), "A")),
        name="Add marker",
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = session.observe()
    assert after.project.sequence.markers == ()
    assert after.editing.history.entry_count == 0


def test_duplicate_marker_identity_is_rejected() -> None:
    _, session = stage_session(project=_project())
    _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-a", Time.seconds(1), "A")),
    )
    result = _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-a", Time.seconds(2), "B")),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert len(_markers(session)) == 1


def test_markers_keep_absolute_time_across_clip_edits() -> None:
    _, session = stage_session(project=_project_with_clip())
    _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-tail", Time.seconds(8), "Tail")),
    )
    _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-head", Time.seconds(1), "Head")),
    )
    before = session.observe().project
    assert before.timeline.duration == Time.seconds(5)
    assert [m.time for m in before.sequence.markers] == [
        Time.seconds(1),
        Time.seconds(8),
    ]

    # Delete the only content; content EOS shrinks to zero but the markers keep
    # their original absolute Sequence time and are neither moved nor clamped.
    delete = _execute(
        session,
        DeleteClipEdit("clip-media-1"),
        name="Delete clip",
    )
    assert delete.status is ProjectEditStatus.COMMITTED
    after = session.observe().project
    assert after.timeline.duration == Time.zero()
    assert [m.time for m in after.sequence.markers] == [
        Time.seconds(1),
        Time.seconds(8),
    ]


def test_marker_edit_rejects_wrong_edit_rate_alignment_for_sequence() -> None:
    # A marker edited through the project must respect the Sequence edit rate.
    project = Project.create(
        name="Marker Edit",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=_settings(FrameRate(24, 1)),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    _, session = stage_session(project=project)
    result = _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-a", Time(1, 25), "A")),
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _markers(session) == ()


def test_move_clip_edit_does_not_touch_markers() -> None:
    _, session = stage_session(project=_project_with_clip())
    _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-tail", Time.seconds(4), "Tail")),
    )
    markers_before = _markers(session)
    result = _execute(
        session,
        MoveClipEdit("clip-media-1", "track-v1", Time.seconds(1)),
        name="Move clip",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _markers(session) == markers_before
    assert session.observe().project.timeline.duration == Time.seconds(6)


def test_marker_error_details_are_typed() -> None:
    _, session = stage_session(project=_project())
    result = _execute(
        session,
        AddSequenceMarkerEdit(SequenceMarker("marker-a", Time(1, 100), "A")),
    )
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.FRAME_MISALIGNED.value
