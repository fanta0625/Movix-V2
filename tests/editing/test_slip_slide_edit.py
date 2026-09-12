"""Native Project editing tests for atomic slip and slide.

Verifies that ``SlipClipEdit`` and ``SlideClipEdit`` each produce exactly one
history entry, resolve the linked A/V closure, reject locked participants
atomically and round-trip through undo/redo and save/reopen.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    target_project_from_v04_bytes,
    target_project_to_v04_bytes,
)
from movix.editing import (
    ProjectEditRequest,
    ProjectEditStatus,
    SetTrackLockEdit,
    SlideClipEdit,
    SlipClipEdit,
)
from tests.app.test_track_add_remove import stage_session


def _add_media(project: Project) -> None:
    project.add_asset(
        asset_id="asset-1",
        name="Slip slide media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/slip-slide.mov"
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(30),
                frame_rate=FrameRate(30, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(30),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )


def _make_single_project() -> Project:
    project = Project.create(
        name="Slip Slide Edit",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    _add_media(project)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(0),
        source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        clip_id="clip-v1",
    )
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(4),
        source_range=TimeRange(Time.seconds(8), Time.seconds(2)),
        clip_id="clip-v2",
    )
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(6),
        source_range=TimeRange(Time.seconds(12), Time.seconds(3)),
        clip_id="clip-v3",
    )
    return project


def _insert_pair(editor, *, prefix: str, at: Time, index: int) -> None:
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a1",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=at,
        asset_source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        video_clip_id=f"{prefix}-v{index}",
        audio_clip_id=f"{prefix}-a{index}",
        link_id=f"{prefix}-link{index}",
    )


def _make_linked_project() -> Project:
    project = Project.create(
        name="Slip Slide Linked",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    _add_media(project)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    _insert_pair(editor, prefix="p1", at=Time.seconds(0), index=1)
    _insert_pair(editor, prefix="p2", at=Time.seconds(4), index=2)
    _insert_pair(editor, prefix="p3", at=Time.seconds(8), index=3)
    return project


def _execute(session, operation, *, name="Timeline edit"):
    observation = session.observe()
    return session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(operation,),
            name=name,
        )
    )


# ------------------------------------------------------------------------- slip


def test_slip_commits_one_history_entry() -> None:
    _, session = stage_session(project=_make_single_project())
    result = _execute(session, SlipClipEdit("clip-v1", Time.seconds(1)))
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").source_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(4)
    )
    assert result.observation.history.entry_count == 1


def test_slip_no_op_at_zero_delta() -> None:
    _, session = stage_session(project=_make_single_project())
    result = _execute(session, SlipClipEdit("clip-v1", Time.zero()))
    assert result.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == 0


def test_slip_out_of_bounds_rejects_atomically() -> None:
    _, session = stage_session(project=_make_single_project())
    entries_before = session.observe().editing.history.entry_count
    result = _execute(session, SlipClipEdit("clip-v1", Time.seconds(-5)))
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == entries_before
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").source_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )


def test_slip_linked_shifts_both_members_once() -> None:
    _, session = stage_session(project=_make_linked_project())
    result = _execute(session, SlipClipEdit("p1-v1", Time.seconds(2)))
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("p1-v1").source_range == TimeRange(
        Time.seconds(4), Time.seconds(4)
    )
    assert timeline.get_item("p1-a1").source_range == TimeRange(
        Time.seconds(4), Time.seconds(4)
    )
    assert timeline.get_item("p1-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(4)
    )
    assert result.observation.history.entry_count == 1


def test_slip_linked_rejects_locked_companion_atomically() -> None:
    _, session = stage_session(project=_make_linked_project())
    assert _execute(session, SetTrackLockEdit("track-a1", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(session, SlipClipEdit("p1-v1", Time.seconds(1)))
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == entries_before


def test_slip_undo_redo_round_trip() -> None:
    _, session = stage_session(project=_make_single_project())
    _execute(session, SlipClipEdit("clip-v1", Time.seconds(1)))
    undo = session.editing.undo(expected=session.observe().editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").source_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )
    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").source_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )


def test_slip_survives_save_reopen() -> None:
    _, session = stage_session(project=_make_single_project())
    _execute(session, SlipClipEdit("clip-v1", Time.seconds(1)))
    project = session.observe().project
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    payload = target_project_to_v04_bytes(project, target_context=context)
    reloaded = target_project_from_v04_bytes(payload, source_context=context)
    assert reloaded.timeline.get_item("clip-v1").source_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )
    assert reloaded.timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(4)
    )


# ------------------------------------------------------------------------ slide


def test_slide_commits_one_history_entry() -> None:
    _, session = stage_session(project=_make_single_project())
    result = _execute(session, SlideClipEdit("clip-v2", Time.seconds(1)))
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(2)
    )
    assert timeline.get_item("clip-v3").timeline_range == TimeRange(
        Time.seconds(7), Time.seconds(2)
    )
    assert result.observation.history.entry_count == 1


def test_slide_no_op_at_zero_delta() -> None:
    _, session = stage_session(project=_make_single_project())
    result = _execute(session, SlideClipEdit("clip-v2", Time.zero()))
    assert result.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == 0


def test_slide_requires_both_neighbours() -> None:
    project = _make_single_project()
    project.edit_timeline(project.timeline.id).delete_clip("clip-v3")
    _, session = stage_session(project=project)
    entries_before = session.observe().editing.history.entry_count
    result = _execute(session, SlideClipEdit("clip-v2", Time.seconds(1)))
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == entries_before


def test_slide_linked_adjusts_all_members_once() -> None:
    _, session = stage_session(project=_make_linked_project())
    result = _execute(session, SlideClipEdit("p2-v2", Time.seconds(1)))
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("p1-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert timeline.get_item("p1-a1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert timeline.get_item("p2-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(4)
    )
    assert timeline.get_item("p3-v3").timeline_range == TimeRange(
        Time.seconds(9), Time.seconds(3)
    )
    assert timeline.get_item("p3-a3").timeline_range == TimeRange(
        Time.seconds(9), Time.seconds(3)
    )
    assert result.observation.history.entry_count == 1


def test_slide_linked_rejects_locked_audio_track_atomically() -> None:
    _, session = stage_session(project=_make_linked_project())
    assert _execute(session, SetTrackLockEdit("track-a1", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(session, SlideClipEdit("p2-v2", Time.seconds(1)))
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == entries_before
    timeline = session.observe().project.timeline
    assert timeline.get_item("p2-v2").timeline_range == TimeRange(
        Time.seconds(4), Time.seconds(4)
    )


def test_slide_undo_redo_round_trip() -> None:
    _, session = stage_session(project=_make_single_project())
    _execute(session, SlideClipEdit("clip-v2", Time.seconds(1)))
    undo = session.editing.undo(expected=session.observe().editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(4), Time.seconds(2)
    )
    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(2)
    )


def test_slide_survives_save_reopen() -> None:
    _, session = stage_session(project=_make_linked_project())
    _execute(session, SlideClipEdit("p2-v2", Time.seconds(1)))
    project = session.observe().project
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    payload = target_project_to_v04_bytes(project, target_context=context)
    reloaded = target_project_from_v04_bytes(payload, source_context=context)
    timeline = reloaded.timeline
    assert timeline.get_item("p2-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(4)
    )
    assert timeline.get_item("p3-v3").timeline_range == TimeRange(
        Time.seconds(9), Time.seconds(3)
    )
    assert timeline.find_av_clip_link_for_clip("p2-v2") is not None
