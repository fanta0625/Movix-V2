"""Native Project editing tests for atomic slip and slide.

Migrated to the sole composite ``Clip -> Element`` model: ``SlipClipEdit`` and
``SlideClipEdit`` each produce exactly one history entry, act on every Element
of the addressed Clip, reject locked participants atomically and round-trip
through undo/redo and save/reopen.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    ElementKind,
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
)
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core._project_codec import project_from_bytes, project_to_bytes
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
        confirmed_stream_ids=("video-0", "audio-0"),
    )


def _place_video(editor, *, clip_id: str, at: Time, source_start: Time, duration: Time):
    clip = assemble_clip(
        clip_id=clip_id,
        name=clip_id,
        at=at,
        components=(
            PlacementComponent(
                f"{clip_id}-element",
                "asset-1",
                "video-0",
                ElementKind.VIDEO,
                TimeRange(source_start, duration),
                stream_duration=Time.seconds(30),
            ),
        ),
    )
    editor.insert_clip("track-v1", clip)


def _place_pair(editor, *, prefix: str, at: Time):
    clip = assemble_clip(
        clip_id=f"{prefix}-v",
        name=f"{prefix}-v",
        at=at,
        components=(
            PlacementComponent(
                f"{prefix}-v-element",
                "asset-1",
                "video-0",
                ElementKind.VIDEO,
                TimeRange(Time.seconds(2), Time.seconds(4)),
                stream_duration=Time.seconds(30),
            ),
            PlacementComponent(
                f"{prefix}-a-element",
                "asset-1",
                "audio-0",
                ElementKind.AUDIO,
                TimeRange(Time.seconds(2), Time.seconds(4)),
                stream_duration=Time.seconds(30),
            ),
        ),
    )
    editor.insert_clip("track-v1", clip)


def _make_single_project(*, three_clips: bool = True) -> Project:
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
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    _place_video(
        editor, clip_id="clip-v1", at=Time.seconds(0),
        source_start=Time.seconds(2), duration=Time.seconds(4),
    )
    _place_video(
        editor, clip_id="clip-v2", at=Time.seconds(4),
        source_start=Time.seconds(8), duration=Time.seconds(2),
    )
    if three_clips:
        _place_video(
            editor, clip_id="clip-v3", at=Time.seconds(6),
            source_start=Time.seconds(12), duration=Time.seconds(3),
        )
    return project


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
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    _place_pair(editor, prefix="p1", at=Time.seconds(0))
    _place_pair(editor, prefix="p2", at=Time.seconds(4))
    _place_pair(editor, prefix="p3", at=Time.seconds(8))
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
    clip = timeline.get_clip("clip-v1")
    assert clip.elements[0].source_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )
    assert clip.timeline_range == TimeRange(Time.seconds(0), Time.seconds(4))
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
    assert timeline.get_clip("clip-v1").elements[0].source_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )


def test_slip_linked_shifts_both_members_once() -> None:
    _, session = stage_session(project=_make_linked_project())
    result = _execute(session, SlipClipEdit("p1-v", Time.seconds(2)))
    assert result.status is ProjectEditStatus.COMMITTED
    clip = session.observe().project.timeline.get_clip("p1-v")
    assert [element.source_range for element in clip.elements] == [
        TimeRange(Time.seconds(4), Time.seconds(4)),
        TimeRange(Time.seconds(4), Time.seconds(4)),
    ]
    assert clip.timeline_range == TimeRange(Time.seconds(0), Time.seconds(4))
    assert result.observation.history.entry_count == 1


def test_slip_rejects_locked_owner_track_atomically() -> None:
    _, session = stage_session(project=_make_linked_project())
    assert _execute(session, SetTrackLockEdit("track-v1", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(session, SlipClipEdit("p1-v", Time.seconds(1)))
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == entries_before


def test_slip_undo_redo_round_trip() -> None:
    _, session = stage_session(project=_make_single_project())
    _execute(session, SlipClipEdit("clip-v1", Time.seconds(1)))
    undo = session.editing.undo(expected=session.observe().editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("clip-v1").elements[0].source_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )
    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("clip-v1").elements[0].source_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )


def test_slip_survives_save_reopen() -> None:
    _, session = stage_session(project=_make_single_project())
    _execute(session, SlipClipEdit("clip-v1", Time.seconds(1)))
    project = session.observe().project
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    payload = project_to_bytes(project, target_context=context)
    reloaded = project_from_bytes(payload, source_context=context)
    clip = reloaded.timeline.get_clip("clip-v1")
    assert clip.elements[0].source_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )
    assert clip.timeline_range == TimeRange(Time.seconds(0), Time.seconds(4))


# ------------------------------------------------------------------------ slide


def test_slide_commits_one_history_entry() -> None:
    _, session = stage_session(project=_make_single_project())
    result = _execute(session, SlideClipEdit("clip-v2", Time.seconds(1)))
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert timeline.get_clip("clip-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(2)
    )
    assert timeline.get_clip("clip-v3").timeline_range == TimeRange(
        Time.seconds(7), Time.seconds(2)
    )
    assert result.observation.history.entry_count == 1


def test_slide_no_op_at_zero_delta() -> None:
    _, session = stage_session(project=_make_single_project())
    result = _execute(session, SlideClipEdit("clip-v2", Time.zero()))
    assert result.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == 0


def test_slide_requires_both_neighbours() -> None:
    project = _make_single_project(three_clips=False)
    _, session = stage_session(project=project)
    entries_before = session.observe().editing.history.entry_count
    result = _execute(session, SlideClipEdit("clip-v2", Time.seconds(1)))
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == entries_before


def test_slide_linked_adjusts_all_members_once() -> None:
    _, session = stage_session(project=_make_linked_project())
    result = _execute(session, SlideClipEdit("p2-v", Time.seconds(1)))
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("p1-v").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert timeline.get_clip("p2-v").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(4)
    )
    assert timeline.get_clip("p3-v").timeline_range == TimeRange(
        Time.seconds(9), Time.seconds(3)
    )
    assert result.observation.history.entry_count == 1


def test_slide_rejects_locked_owner_track_atomically() -> None:
    _, session = stage_session(project=_make_linked_project())
    assert _execute(session, SetTrackLockEdit("track-v1", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(session, SlideClipEdit("p2-v", Time.seconds(1)))
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == entries_before
    timeline = session.observe().project.timeline
    assert timeline.get_clip("p2-v").timeline_range == TimeRange(
        Time.seconds(4), Time.seconds(4)
    )


def test_slide_undo_redo_round_trip() -> None:
    _, session = stage_session(project=_make_single_project())
    _execute(session, SlideClipEdit("clip-v2", Time.seconds(1)))
    undo = session.editing.undo(expected=session.observe().editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("clip-v2").timeline_range == TimeRange(
        Time.seconds(4), Time.seconds(2)
    )
    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_clip("clip-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(2)
    )


def test_slide_survives_save_reopen() -> None:
    _, session = stage_session(project=_make_linked_project())
    _execute(session, SlideClipEdit("p2-v", Time.seconds(1)))
    project = session.observe().project
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    payload = project_to_bytes(project, target_context=context)
    reloaded = project_from_bytes(payload, source_context=context)
    timeline = reloaded.timeline
    assert timeline.get_clip("p2-v").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(4)
    )
    assert timeline.get_clip("p3-v").timeline_range == TimeRange(
        Time.seconds(9), Time.seconds(3)
    )
    assert len(timeline.get_clip("p2-v").elements) == 2
