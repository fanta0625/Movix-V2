"""Native Project editing tests for atomic ripple and roll trim.

Verifies that ``RippleTrimClipStartEdit``, ``RippleTrimClipEndEdit`` and
``RollTrimEdit`` each produce exactly one history entry, honour sync-lock
track participation, reject locked participants atomically and round-trip
through undo/redo and save/reopen.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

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
    RippleTrimClipEndEdit,
    RippleTrimClipStartEdit,
    RollTrimEdit,
    SetTrackLockEdit,
)
from tests.app.test_track_add_remove import stage_session


def _make_project(*, linked: bool = False, second_pair: bool = False) -> Project:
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
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2")
    if linked:
        editor.insert_linked_av_clips(
            video_track_id="track-v1",
            audio_track_id="track-a1",
            asset_id="asset-1",
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.seconds(0),
            asset_source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
            video_clip_id="clip-v1",
            audio_clip_id="clip-a1",
            link_id="link-1",
        )
        if second_pair:
            editor.insert_linked_av_clips(
                video_track_id="track-v1",
                audio_track_id="track-a1",
                asset_id="asset-1",
                video_stream_id="video-0",
                audio_stream_id="audio-0",
                at=Time.seconds(4),
                asset_source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
                video_clip_id="clip-v2",
                audio_clip_id="clip-a2",
                link_id="link-2",
            )
    else:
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
            source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
            clip_id="clip-v2",
        )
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


# ------------------------------------------------------------------ ripple single


def test_ripple_trim_end_commits_one_history_entry() -> None:
    _, session = stage_session(project=_make_project())
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(2)
    )
    # Downstream Clip shifts left by -2s
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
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
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(4), Time.seconds(4)
    )
    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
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
    trimmed = timeline.get_item("clip-v1")
    assert trimmed.timeline_range == TimeRange(Time.seconds(0), Time.seconds(3))
    assert trimmed.source_range == TimeRange(Time.seconds(3), Time.seconds(3))
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )


def test_ripple_trim_only_shifts_sync_locked_non_locked_tracks() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    # Independent Clip on V2 at a later time
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(6),
        source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        clip_id="clip-v2-other",
    )
    # Disable sync lock on V2 so it must not move
    editor.set_track_sync_lock("track-v2", False)
    _, session = stage_session(project=project)
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v2-other").timeline_range == TimeRange(
        Time.seconds(6), Time.seconds(2)
    )


def test_ripple_trim_shifts_sync_locked_track() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(6),
        source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        clip_id="clip-v2-other",
    )
    # sync_locked defaults to True
    _, session = stage_session(project=project)
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    # Late Clip on V2 shifts left by -2s
    assert timeline.get_item("clip-v2-other").timeline_range == TimeRange(
        Time.seconds(4), Time.seconds(2)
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
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(4)
    )
    assert session.observe().editing.history.entry_count == entries_before


def test_ripple_trim_rejects_locked_sync_locked_track_atomically() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(6),
        source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
        clip_id="clip-v2-other",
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
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(4)
    )
    assert timeline.get_item("clip-v2-other").timeline_range == TimeRange(
        Time.seconds(6), Time.seconds(2)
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
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(2)
    )
    assert timeline.get_item("clip-a1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(2)
    )
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )
    assert timeline.get_item("clip-a2").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )
    assert result.observation.history.entry_count == 1


def test_ripple_trim_linked_rejects_locked_companion_atomically() -> None:
    _, session = stage_session(project=_make_project(linked=True))
    assert _execute(session, SetTrackLockEdit("track-a1", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    assert result.status is ProjectEditStatus.REJECTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(4)
    )
    assert session.observe().editing.history.entry_count == entries_before


# ---------------------------------------------------------------------- roll trim


def test_roll_trim_commits_one_history_entry() -> None:
    _, session = stage_session(project=_make_project())
    result = _execute(
        session,
        RollTrimEdit("clip-v1", Time.seconds(1)),
        name="Roll trim",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    left = timeline.get_item("clip-v1")
    right = timeline.get_item("clip-v2")
    assert left.timeline_range == TimeRange(Time.seconds(0), Time.seconds(5))
    assert right.timeline_range == TimeRange(Time.seconds(5), Time.seconds(3))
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
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(4)
    )
    redo = session.editing.redo(expected=session.observe().editing.version)
    assert redo.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )


def test_roll_trim_rejects_locked_track_atomically() -> None:
    _, session = stage_session(project=_make_project())
    assert _execute(session, SetTrackLockEdit("track-v1", True)).status is (
        ProjectEditStatus.COMMITTED
    )
    entries_before = session.observe().editing.history.entry_count
    result = _execute(
        session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim"
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == entries_before


def test_roll_trim_rejects_gap_between_clips() -> None:
    project = _make_project()
    # Remove the right Clip to create a gap-free single Clip; roll must reject
    editor = project.edit_timeline(project.timeline.id)
    editor.delete_clip("clip-v2")
    _, session = stage_session(project=project)
    result = _execute(
        session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim"
    )
    assert result.status is ProjectEditStatus.REJECTED


def test_roll_trim_linked_pair_commits_once() -> None:
    _, session = stage_session(project=_make_project(linked=True, second_pair=True))
    result = _execute(
        session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim"
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert timeline.get_item("clip-a1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(3)
    )
    assert timeline.get_item("clip-a2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(3)
    )
    assert result.observation.history.entry_count == 1


# ------------------------------------------------------------- save / reopen


def test_ripple_trim_survives_save_reopen(tmp_path) -> None:
    _, session = stage_session(project=_make_project())
    _execute(
        session,
        RippleTrimClipEndEdit("clip-v1", Time.seconds(2)),
        name="Ripple trim end",
    )
    project = session.observe().project
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    payload = target_project_to_v04_bytes(project, target_context=context)
    reloaded = target_project_from_v04_bytes(payload, source_context=context)
    timeline = reloaded.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(2)
    )
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )


def test_roll_trim_survives_save_reopen() -> None:
    _, session = stage_session(project=_make_project(linked=True, second_pair=True))
    _execute(session, RollTrimEdit("clip-v1", Time.seconds(1)), name="Roll trim")
    project = session.observe().project
    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/project/Edit.movix")
    payload = target_project_to_v04_bytes(project, target_context=context)
    reloaded = target_project_from_v04_bytes(payload, source_context=context)
    timeline = reloaded.timeline
    assert timeline.get_item("clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert timeline.get_item("clip-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(3)
    )
    # links preserved
    assert timeline.find_av_clip_link_for_clip("clip-v1") is not None
    assert timeline.find_av_clip_link_for_clip("clip-v2") is not None
