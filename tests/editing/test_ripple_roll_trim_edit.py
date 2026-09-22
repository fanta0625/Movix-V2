"""Native Project editing tests for atomic ripple and roll trim.

Migrated to the sole composite ``Clip -> Element`` model: ``RippleTrimClipStartEdit``,
``RippleTrimClipEndEdit`` and ``RollTrimEdit`` each produce exactly one history
entry, honour sync-lock track participation, reject locked participants
atomically and round-trip through undo/redo and save/reopen.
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
    RippleTrimClipEndEdit,
    RippleTrimClipStartEdit,
    RollTrimEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session

_ASSET_RANGE = TimeRange(Time.seconds(2), Time.seconds(4))


def _place_video(editor, *, track_id, clip_id, at, source=TimeRange(Time.seconds(2), Time.seconds(4))):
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
                source,
                stream_duration=Time.seconds(30),
            ),
        ),
    )
    editor.insert_clip(track_id, clip)


def _place_pair(editor, *, prefix, at):
    clip = assemble_clip(
        clip_id=prefix,
        name=prefix,
        at=at,
        components=(
            PlacementComponent(
                f"{prefix}-v",
                "asset-1",
                "video-0",
                ElementKind.VIDEO,
                _ASSET_RANGE,
                stream_duration=Time.seconds(30),
            ),
            PlacementComponent(
                f"{prefix}-a",
                "asset-1",
                "audio-0",
                ElementKind.AUDIO,
                _ASSET_RANGE,
                stream_duration=Time.seconds(30),
            ),
        ),
    )
    editor.insert_clip("track-v1", clip)


def _make_project(*, linked: bool = False, second_pair: bool = False, single: bool = False) -> Project:
    project = Project.create(
        name="Ripple Roll Edit",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Ripple media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/ripple.mov",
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
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-a1")
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    if linked:
        _place_pair(editor, prefix="clip-v1", at=Time.seconds(0))
        if second_pair and not single:
            _place_pair(editor, prefix="clip-v2", at=Time.seconds(4))
    else:
        _place_video(editor, track_id="track-v1", clip_id="clip-v1", at=Time.seconds(0))
        if not single:
            _place_video(editor, track_id="track-v1", clip_id="clip-v2", at=Time.seconds(4))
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


def _ranges(session, *clip_ids):
    timeline = session.observe().project.timeline
    return tuple(timeline.get_clip(clip_id).timeline_range for clip_id in clip_ids)


# ------------------------------------------------------------------ ripple single


def test_ripple_trim_end_commits_one_history_entry() -> None:
    _, session = stage_session(project=_make_project())
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v1", "clip-v2") == (
        TimeRange(Time.seconds(0), Time.seconds(2)),
        TimeRange(Time.seconds(2), Time.seconds(4)),
    )
    assert result.observation.history.entry_count == 1
    assert result.observation.history.can_undo is True


def test_ripple_trim_end_undo_redo_round_trip() -> None:
    _, session = stage_session(project=_make_project())
    _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    undo = session.editing.undo(expected=session.observe().editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v2") == (
        TimeRange(Time.seconds(4), Time.seconds(4)),
    )
    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v2") == (
        TimeRange(Time.seconds(2), Time.seconds(4)),
    )


def test_ripple_trim_start_commits_and_pins_clip_start() -> None:
    _, session = stage_session(project=_make_project())
    result = _execute(
        session,
        RippleTrimClipStartEdit("clip-v1", Time.seconds(1)),
        name="Ripple trim start",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    trimmed = timeline.get_clip("clip-v1")
    assert trimmed.timeline_range == TimeRange(Time.seconds(0), Time.seconds(3))
    assert trimmed.elements[0].source_range == TimeRange(
        Time.seconds(3), Time.seconds(3)
    )
    assert timeline.get_clip("clip-v2").timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )


def test_ripple_trim_only_shifts_sync_locked_non_locked_tracks() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    _place_video(
        editor,
        track_id="track-v2",
        clip_id="clip-v2-other",
        at=Time.seconds(6),
        source=TimeRange(Time.seconds(0), Time.seconds(2)),
    )
    editor.set_track_sync_locked("track-v2", False)
    _, session = stage_session(project=project)
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v2-other") == (
        TimeRange(Time.seconds(6), Time.seconds(2)),
    )


def test_ripple_trim_shifts_sync_locked_track() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    _place_video(
        editor,
        track_id="track-v2",
        clip_id="clip-v2-other",
        at=Time.seconds(6),
        source=TimeRange(Time.seconds(0), Time.seconds(2)),
    )
    _, session = stage_session(project=project)
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v2-other") == (
        TimeRange(Time.seconds(4), Time.seconds(2)),
    )


def test_ripple_trim_rejects_locked_primary_track_atomically() -> None:
    _, session = stage_session(project=_make_project())
    assert _execute(session, SetTrackLockEdit("track-v1", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _ranges(session, "clip-v1") == (
        TimeRange(Time.seconds(0), Time.seconds(4)),
    )
    assert session.observe().editing.history.entry_count == entries_before


def test_ripple_trim_rejects_locked_sync_locked_track_atomically() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    _place_video(
        editor,
        track_id="track-v2",
        clip_id="clip-v2-other",
        at=Time.seconds(6),
        source=TimeRange(Time.seconds(0), Time.seconds(2)),
    )
    _, session = stage_session(project=project)
    assert _execute(session, SetTrackLockEdit("track-v2", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _ranges(session, "clip-v1", "clip-v2-other") == (
        TimeRange(Time.seconds(0), Time.seconds(4)),
        TimeRange(Time.seconds(6), Time.seconds(2)),
    )
    assert session.observe().editing.history.entry_count == entries_before


def test_ripple_trim_no_op_when_end_unchanged() -> None:
    _, session = stage_session(project=_make_project())
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(4)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.NO_OP
    assert session.observe().editing.history.entry_count == 0


# ------------------------------------------------------------------ ripple linked


def test_ripple_trim_linked_pair_moves_both_companions() -> None:
    _, session = stage_session(project=_make_project(linked=True, second_pair=True))
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v1", "clip-v2") == (
        TimeRange(Time.seconds(0), Time.seconds(2)),
        TimeRange(Time.seconds(2), Time.seconds(4)),
    )
    timeline = session.observe().project.timeline
    assert len(timeline.get_clip("clip-v1").elements) == 2
    assert len(timeline.get_clip("clip-v2").elements) == 2
    assert result.observation.history.entry_count == 1


def test_ripple_trim_linked_rejects_locked_owner_track_atomically() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    assert _execute(session, SetTrackLockEdit("track-v1", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert _ranges(session, "clip-v1") == (
        TimeRange(Time.seconds(0), Time.seconds(4)),
    )
    assert session.observe().editing.history.entry_count == entries_before


# ---------------------------------------------------------------------- roll trim


def test_roll_trim_commits_one_history_entry() -> None:
    _, session = stage_session(project=_make_project())
    result = _execute(session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim")
    assert result.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v1", "clip-v2") == (
        TimeRange(Time.seconds(0), Time.seconds(5)),
        TimeRange(Time.seconds(5), Time.seconds(3)),
    )
    assert result.observation.history.entry_count == 1


def test_roll_trim_preserves_total_duration() -> None:
    _, session = stage_session(project=_make_project())
    _execute(session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim")
    timeline = session.observe().project.timeline
    total = Time.zero()
    for item in timeline.get_track("track-v1").items:
        total = total + item.timeline_range.duration
    assert total == Time.seconds(8)


def test_roll_trim_undo_redo_round_trip() -> None:
    _, session = stage_session(project=_make_project())
    _execute(session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim")
    undo = session.editing.undo(expected=session.observe().editing.version)
    assert undo.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v1") == (
        TimeRange(Time.seconds(0), Time.seconds(4)),
    )
    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v1") == (
        TimeRange(Time.seconds(0), Time.seconds(5)),
    )


def test_roll_trim_rejects_locked_track_atomically() -> None:
    _, session = stage_session(project=_make_project())
    assert _execute(session, SetTrackLockEdit("track-v1", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim")
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == entries_before


def test_roll_trim_rejects_gap_between_clips() -> None:
    project = _make_project(single=True)
    _, session = stage_session(project=project)
    result = _execute(session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim")
    assert result.status is ProjectEditStatus.REJECTED


def test_roll_trim_linked_pair_commits_once() -> None:
    _, session = stage_session(project=_make_project(linked=True, second_pair=True))
    result = _execute(session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim")
    assert result.status is ProjectEditStatus.COMMITTED
    assert _ranges(session, "clip-v1", "clip-v2") == (
        TimeRange(Time.seconds(0), Time.seconds(5)),
        TimeRange(Time.seconds(5), Time.seconds(3)),
    )
    timeline = session.observe().project.timeline
    assert len(timeline.get_clip("clip-v1").elements) == 2
    assert len(timeline.get_clip("clip-v2").elements) == 2
    assert result.observation.history.entry_count == 1


# ------------------------------------------------------------- save / reopen


def test_ripple_trim_survives_save_reopen() -> None:
    _, session = stage_session(project=_make_project())
    _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    project = session.observe().project
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    payload = project_to_bytes(project, target_context=context)
    reloaded = project_from_bytes(payload, source_context=context)
    timeline = reloaded.timeline
    assert timeline.get_clip("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(2)
    )
    assert timeline.get_clip("clip-v2").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )


def test_roll_trim_survives_save_reopen() -> None:
    _, session = stage_session(project=_make_project(linked=True, second_pair=True))
    _execute(session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim")
    project = session.observe().project
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    payload = project_to_bytes(project, target_context=context)
    reloaded = project_from_bytes(payload, source_context=context)
    timeline = reloaded.timeline
    assert timeline.get_clip("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert timeline.get_clip("clip-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(3)
    )
    assert len(timeline.get_clip("clip-v1").elements) == 2
    assert len(timeline.get_clip("clip-v2").elements) == 2
