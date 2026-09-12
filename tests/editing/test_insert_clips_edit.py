"""Native Project editing tests for InsertClipsEdit and atomic Insert."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import TimelineEditCoordinator
from movix.core import (
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    CoreError,
    ErrorCode,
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
    InsertClipsEdit,
    ProjectEditingErrorCode,
    ProjectEditStatus,
)
from tests.app.test_track_add_remove import stage_session


def _make_project(
    confirmed_stream_ids: tuple[str, ...] = ("video-0", "audio-0"),
) -> Project:
    project = Project.create(
        name="Insert Test Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")

    project.add_asset(
        asset_id="asset-1",
        name="Test Media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/test.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                frame_rate=FrameRate(30, 1),
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                presentation_offset=Time.seconds(1),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
            VideoStream(
                id="video-unconfirmed",
                duration=Time.seconds(10),
                frame_rate=FrameRate(30, 1),
                presentation_offset=Time.zero(),
                binding=ContainerStreamBinding(2, StreamKind.VIDEO, 3),
            ),
        ),
        confirmed_stream_ids=confirmed_stream_ids,
    )
    return project


def test_empty_sequence_insert_at_zero() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    source_range = TimeRange(start=Time.seconds(2), duration=Time.seconds(5))
    result = coordinator.insert(
        asset_id="asset-1",
        source_range=source_range,
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    proj = session.observe().project
    timeline = proj.timeline

    v_track = timeline.get_track("track-v1")
    a_track = timeline.get_track("track-a1")
    assert len(v_track.items) == 1
    assert len(a_track.items) == 1

    v_clip = v_track.items[0]
    a_clip = a_track.items[0]
    assert v_clip.timeline_range == TimeRange(Time.zero(), Time.seconds(5))
    assert a_clip.timeline_range == TimeRange(Time.zero(), Time.seconds(5))
    assert v_clip.source_range == TimeRange(Time.seconds(1), Time.seconds(5))
    assert a_clip.source_range == TimeRange(Time.seconds(1), Time.seconds(5))

    links = timeline.av_clip_links
    assert len(links) == 1
    assert links[0].video_clip_id == v_clip.id
    assert links[0].audio_clip_id == a_clip.id

    assert timeline.duration == Time.seconds(5)


def test_empty_sequence_insert_at_non_zero() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    source_range = TimeRange(start=Time.seconds(2), duration=Time.seconds(5))
    result = coordinator.insert(
        asset_id="asset-1",
        source_range=source_range,
        record_time=Time.seconds(3),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    v_clip = timeline.get_track("track-v1").items[0]
    assert v_clip.timeline_range == TimeRange(Time.seconds(3), Time.seconds(5))
    assert timeline.duration == Time.seconds(8)


def test_non_empty_insert_displaces_participating_tracks() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    # Add extra tracks: V2 (sync_locked=True), A2 (sync_locked=False)
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2", sync_locked=True)
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2", sync_locked=False)

    # Place initial clips:
    # V1: clip_v1_early [0, 10s), clip_v1_late [10s, 20s)
    # A1: clip_a1_early [0, 10s), clip_a1_late [10s, 20s)
    # V2 (sync_locked): clip_v2_late [12s, 18s)
    # A2 (sync_locked=False): clip_a2_late [10s, 20s)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(10)),
        clip_id="clip-v1-early",
    )
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(10),
        source_range=TimeRange(Time.zero(), Time.seconds(10)),
        clip_id="clip-v1-late",
    )
    editor.insert_media_clip(
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(10)),
        clip_id="clip-a1-early",
    )
    editor.insert_media_clip(
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.seconds(10),
        source_range=TimeRange(Time.zero(), Time.seconds(10)),
        clip_id="clip-a1-late",
    )
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(12),
        source_range=TimeRange(Time.zero(), Time.seconds(6)),
        clip_id="clip-v2-late",
    )
    editor.insert_media_clip(
        track_id="track-a2",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.seconds(10),
        source_range=TimeRange(Time.zero(), Time.seconds(10)),
        clip_id="clip-a2-late",
    )

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    # Insert 4s duration at record_time = 10s
    insert_duration = Time.seconds(4)
    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), insert_duration),
        record_time=Time.seconds(10),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
        video_clip_id="new-v",
        audio_clip_id="new-a",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline

    # V1 checks
    v1_items = timeline.get_track("track-v1").items
    assert len(v1_items) == 3
    assert v1_items[0].id == "clip-v1-early"
    assert v1_items[0].timeline_range == TimeRange(Time.zero(), Time.seconds(10))
    assert v1_items[1].id == "new-v"
    assert v1_items[1].timeline_range == TimeRange(Time.seconds(10), insert_duration)
    assert v1_items[2].id == "clip-v1-late"
    assert v1_items[2].timeline_range == TimeRange(Time.seconds(14), Time.seconds(10))

    # A1 checks
    a1_items = timeline.get_track("track-a1").items
    assert len(a1_items) == 3
    assert a1_items[0].id == "clip-a1-early"
    assert a1_items[0].timeline_range == TimeRange(Time.zero(), Time.seconds(10))
    assert a1_items[1].id == "new-a"
    assert a1_items[1].timeline_range == TimeRange(Time.seconds(10), insert_duration)
    assert a1_items[2].id == "clip-a1-late"
    assert a1_items[2].timeline_range == TimeRange(Time.seconds(14), Time.seconds(10))

    # V2 checks (sync_locked=True): clip-v2-late was at 12s, shifted by 4s to 16s
    v2_items = timeline.get_track("track-v2").items
    assert len(v2_items) == 1
    assert v2_items[0].id == "clip-v2-late"
    assert v2_items[0].timeline_range == TimeRange(Time.seconds(16), Time.seconds(6))

    # A2 checks (sync_locked=False, non-target): must NOT be shifted!
    a2_items = timeline.get_track("track-a2").items
    assert len(a2_items) == 1
    assert a2_items[0].id == "clip-a2-late"
    assert a2_items[0].timeline_range == TimeRange(Time.seconds(10), Time.seconds(10))


def test_video_only_insert() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(5),
        source_range=TimeRange(Time.zero(), Time.seconds(5)),
        clip_id="v1-late",
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(3)),
        record_time=Time.seconds(5),
        video_track_id="track-v1",
        video_stream_id="video-0",
        video_clip_id="v1-new",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    v_track = timeline.get_track("track-v1")
    assert len(v_track.items) == 2
    assert v_track.items[0].id == "v1-new"
    assert v_track.items[0].timeline_range == TimeRange(Time.seconds(5), Time.seconds(3))
    assert v_track.items[1].id == "v1-late"
    assert v_track.items[1].timeline_range == TimeRange(Time.seconds(8), Time.seconds(5))
    assert len(timeline.get_track("track-a1").items) == 0


def test_audio_only_insert() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(4)),
        record_time=Time.seconds(2),
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
        audio_clip_id="a1-new",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    a_track = timeline.get_track("track-a1")
    assert len(a_track.items) == 1
    assert a_track.items[0].id == "a1-new"
    assert a_track.items[0].timeline_range == TimeRange(Time.seconds(2), Time.seconds(4))
    assert len(timeline.get_track("track-v1").items) == 0


def test_insert_rejected_when_target_track_locked() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_track_lock("track-v1", locked=True)

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(5)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value


def test_insert_rejected_when_sync_locked_track_with_clips_to_shift_is_locked() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V2", kind=TrackKind.VIDEO, track_id="track-v2", sync_locked=True, locked=True)
    # V2 has a clip at 10s that needs to be shifted
    editor.insert_media_clip(
        track_id="track-v2",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(10),
        source_range=TimeRange(Time.zero(), Time.seconds(5)),
        clip_id="v2-late",
    )

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        record_time=Time.seconds(5),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value


def test_insert_rejected_when_linked_companion_cannot_shift() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="A2", kind=TrackKind.AUDIO, track_id="track-a2", sync_locked=False)
    # Create linked pair between V1 and A2 at 10s
    editor.insert_linked_av_clips(
        video_track_id="track-v1",
        audio_track_id="track-a2",
        asset_id="asset-1",
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(10),
        asset_source_range=TimeRange(Time.seconds(1), Time.seconds(5)),
        video_clip_id="v-linked",
        audio_clip_id="a-linked",
        link_id="link-va",
    )

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    # Insert into V1 at record_time = 5s
    # V1 will shift v-linked (start 10s >= 5s), but A2 is sync_locked=False and non-target,
    # so a-linked cannot shift. This must be atomically rejected!
    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(3)),
        record_time=Time.seconds(5),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.LINKED_EDIT_REQUIRED.value


def test_insert_rejected_when_clip_collision() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    # Clip straddling record_time = 5s: [0s, 10s)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(10)),
        clip_id="straddle-clip",
    )

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    # Insert at 5s: cannot split without ripple/blade; must reject on collision
    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(3)),
        record_time=Time.seconds(5),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.CLIP_OVERLAP.value


def test_insert_undo_redo_and_save_reopen() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(10),
        source_range=TimeRange(Time.zero(), Time.seconds(5)),
        clip_id="orig-v",
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    # 1. Insert
    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        record_time=Time.seconds(10),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
        video_clip_id="new-v",
        audio_clip_id="new-a",
        link_id="new-link",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    committed_project = session.observe().project

    v_clip_id = "new-v"
    a_clip_id = "new-a"
    link_id = "new-link"

    # 2. Undo
    undo_result = session.editing.undo(expected=session.observe().editing.version)
    assert undo_result.status is ProjectEditStatus.COMMITTED
    undone_timeline = session.observe().project.timeline
    assert len(undone_timeline.get_track("track-v1").items) == 1
    assert undone_timeline.get_track("track-v1").items[0].id == "orig-v"
    assert undone_timeline.get_track("track-v1").items[0].timeline_range.start == Time.seconds(10)
    assert len(undone_timeline.get_track("track-a1").items) == 0
    assert len(undone_timeline.av_clip_links) == 0

    # 3. Redo
    redo_result = session.editing.redo(expected=session.observe().editing.version)
    assert redo_result.status is ProjectEditStatus.COMMITTED
    redone_timeline = session.observe().project.timeline
    assert len(redone_timeline.get_track("track-v1").items) == 2
    assert redone_timeline.get_track("track-v1").items[0].id == v_clip_id
    assert redone_timeline.get_track("track-v1").items[1].id == "orig-v"
    assert redone_timeline.get_track("track-v1").items[1].timeline_range.start == Time.seconds(14)
    assert len(redone_timeline.av_clip_links) == 1

    # 4. Save / Reopen
    target_context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/test.movix")
    saved_bytes = target_project_to_v04_bytes(
        session.observe().project,
        target_context=target_context,
    )
    reopened = target_project_from_v04_bytes(
        saved_bytes,
        source_context=target_context,
    )
    assert len(reopened.timeline.get_track("track-v1").items) == 2
    assert len(reopened.timeline.get_track("track-a1").items) == 1
    assert len(reopened.timeline.av_clip_links) == 1
    assert reopened.timeline.get_track("track-v1").items[0].id == v_clip_id
    assert reopened.timeline.get_track("track-v1").items[1].id == "orig-v"
    assert reopened.timeline.get_track("track-v1").items[1].timeline_range.start == Time.seconds(14)


def test_insert_rejected_when_stream_not_confirmed() -> None:
    project = _make_project(confirmed_stream_ids=("video-0",))
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(start=Time.seconds(2), duration=Time.seconds(5)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.ENTITY_NOT_FOUND.value


def test_insert_rejected_when_video_stream_is_audio_stream() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(start=Time.seconds(2), duration=Time.seconds(5)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="audio-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.TRACK_TYPE_MISMATCH.value


def test_insert_rejected_when_video_track_is_audio_track() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(start=Time.seconds(2), duration=Time.seconds(5)),
        record_time=Time.zero(),
        video_track_id="track-a1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.TRACK_TYPE_MISMATCH.value


def test_insert_rejected_when_audio_stream_is_video_stream() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(start=Time.seconds(2), duration=Time.seconds(5)),
        record_time=Time.zero(),
        audio_track_id="track-a1",
        audio_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.TRACK_TYPE_MISMATCH.value


def test_insert_rejected_when_audio_track_is_video_track() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(start=Time.seconds(2), duration=Time.seconds(5)),
        record_time=Time.zero(),
        audio_track_id="track-v1",
        audio_stream_id="audio-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.TRACK_TYPE_MISMATCH.value


def test_insert_rejected_when_source_out_of_bounds() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    # Starts before presentation_offset (1s)
    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(start=Time.zero(), duration=Time.seconds(5)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.SOURCE_OUT_OF_BOUNDS.value


def test_insert_invalid_shift_participation_rejected_without_side_effects() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        name="S1",
        kind=TrackKind.SUBTITLE,
        track_id="track-s1",
        sync_locked=False,
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    before = session.observe()
    result = coordinator.insert(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
        sync_locked_track_ids=("track-s1",),
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.INVALID_OPERATION.value
    assert result.error.details.get("entity_id") == "track-s1"

    after = session.observe()
    assert after.semantic_snapshot == before.semantic_snapshot
    assert after.editing.history == before.editing.history
    assert after.state.project_revision == before.state.project_revision
    assert after.state.session_revision == before.state.session_revision
    assert after.state.is_dirty == before.state.is_dirty
