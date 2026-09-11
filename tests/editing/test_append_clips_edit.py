"""Native Project editing tests for AppendClipsEdit and atomic Append."""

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
    AppendClipsEdit,
    ProjectEditingErrorCode,
    ProjectEditStatus,
)
from tests.app.test_track_add_remove import stage_session


def _make_project(
    confirmed_stream_ids: tuple[str, ...] = ("video-0", "audio-0"),
) -> Project:
    project = Project.create(
        name="Append Test Project",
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
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 1),
            ),
        ),
        confirmed_stream_ids=confirmed_stream_ids,
    )
    return project


def test_empty_sequence_append_linked_av() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    source_range = TimeRange(start=Time.seconds(2), duration=Time.seconds(5))
    result = coordinator.append(
        asset_id="asset-1",
        source_range=source_range,
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.duration == Time.seconds(5)

    v_track = timeline.get_track("track-v1")
    a_track = timeline.get_track("track-a1")
    assert len(v_track.items) == 1
    assert len(a_track.items) == 1

    v_clip = v_track.items[0]
    a_clip = a_track.items[0]

    # Shared timeline start at 0
    assert v_clip.timeline_range.start == Time.zero()
    assert v_clip.timeline_range.duration == Time.seconds(5)
    assert a_clip.timeline_range.start == Time.zero()
    assert a_clip.timeline_range.duration == Time.seconds(5)

    # Local source range start = presentation start (2s) - offset (1s) = 1s
    assert v_clip.source_range.start == Time.seconds(1)
    assert v_clip.source_range.duration == Time.seconds(5)
    assert a_clip.source_range.start == Time.seconds(1)
    assert a_clip.source_range.duration == Time.seconds(5)

    # AVClipLink connects them
    assert len(timeline.av_clip_links) == 1
    link = timeline.av_clip_links[0]
    assert link.video_clip_id == v_clip.id
    assert link.audio_clip_id == a_clip.id

    # History entry metadata impact_summary has video primary
    history = result.observation.history
    assert history.entry_count == 1
    assert history.next_undo is not None
    assert history.next_undo.impact_summary == (v_clip.id, a_clip.id)


def test_non_empty_sequence_append_at_content_eos() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    # Insert existing video clip 0 to 4s, audio clip 0 to 6s
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(4)),
    )
    editor.insert_media_clip(
        track_id="track-a1",
        asset_id="asset-1",
        stream_id="audio-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(6)),
    )
    assert project.timeline.duration == Time.seconds(6)

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    source_range = TimeRange(start=Time.seconds(2), duration=Time.seconds(3))
    result = coordinator.append(
        asset_id="asset-1",
        source_range=source_range,
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline

    v_track = timeline.get_track("track-v1")
    a_track = timeline.get_track("track-a1")
    assert len(v_track.items) == 2
    assert len(a_track.items) == 2

    # Second clip starts strictly at content EOS (6s)
    new_v = v_track.items[1]
    new_a = a_track.items[1]
    assert new_v.timeline_range.start == Time.seconds(6)
    assert new_v.timeline_range.duration == Time.seconds(3)
    assert new_a.timeline_range.start == Time.seconds(6)
    assert new_a.timeline_range.duration == Time.seconds(3)
    assert timeline.duration == Time.seconds(9)


def test_video_only_append() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    source_range = TimeRange(start=Time.seconds(1), duration=Time.seconds(4))
    result = coordinator.append(
        asset_id="asset-1",
        source_range=source_range,
        video_track_id="track-v1",
        video_stream_id="video-0",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 1
    assert len(timeline.get_track("track-a1").items) == 0
    assert len(timeline.av_clip_links) == 0

    v_clip = timeline.get_track("track-v1").items[0]
    assert result.observation.history.next_undo is not None
    assert result.observation.history.next_undo.impact_summary == (v_clip.id,)


def test_audio_only_append() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    source_range = TimeRange(start=Time.seconds(1), duration=Time.seconds(4))
    result = coordinator.append(
        asset_id="asset-1",
        source_range=source_range,
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 0
    assert len(timeline.get_track("track-a1").items) == 1
    assert len(timeline.av_clip_links) == 0

    a_clip = timeline.get_track("track-a1").items[0]
    assert result.observation.history.next_undo is not None
    assert result.observation.history.next_undo.impact_summary == (a_clip.id,)


def test_incompatible_framerate_video_conforms_nearest_frame() -> None:
    project = _make_project()
    # Add asset with 25fps video (timeline is 30fps)
    project.add_asset(
        asset_id="asset-25fps",
        name="25fps Media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/25fps.mov",
        ),
        streams=(
            VideoStream(
                id="v-25",
                duration=Time.seconds(10),
                frame_rate=FrameRate(25, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
        confirmed_stream_ids=("v-25",),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        asset_id="asset-25fps",
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        video_track_id="track-v1",
        video_stream_id="v-25",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    clip = session.observe().project.timeline.get_track("track-v1").items[0]
    assert clip.conform is ConformPolicy.NEAREST_FRAME


def test_append_rejected_when_target_track_locked() -> None:
    project = _make_project()
    project.edit_timeline(project.timeline.id).set_track_lock("track-v1", True)

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        asset_id="asset-1",
        source_range=TimeRange(start=Time.seconds(2), duration=Time.seconds(5)),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value

    # Invariants: 0 mutations, history unchanged, dirty unchanged
    obs = session.observe()
    assert len(obs.project.timeline.get_track("track-v1").items) == 0
    assert len(obs.project.timeline.get_track("track-a1").items) == 0
    assert obs.editing.history.entry_count == 0


def test_append_rejected_when_target_track_not_found() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.append(
        asset_id="asset-1",
        source_range=TimeRange(start=Time.seconds(2), duration=Time.seconds(5)),
        video_track_id="non-existent-track",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.ENTITY_NOT_FOUND.value


def test_append_rejected_when_source_out_of_bounds() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    # Starts before presentation_offset (1s)
    result = coordinator.append(
        asset_id="asset-1",
        source_range=TimeRange(start=Time.zero(), duration=Time.seconds(5)),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.SOURCE_OUT_OF_BOUNDS.value


def test_append_undo_redo_and_save_reopen() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    source_range = TimeRange(start=Time.seconds(2), duration=Time.seconds(4))
    result = coordinator.append(
        asset_id="asset-1",
        source_range=source_range,
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    committed_project = session.observe().project

    v_clip_id = committed_project.timeline.get_track("track-v1").items[0].id
    a_clip_id = committed_project.timeline.get_track("track-a1").items[0].id
    link_id = committed_project.timeline.av_clip_links[0].id

    # 1. Undo removes both clips and link
    undo_result = session.editing.undo(expected=session.observe().editing.version)
    assert undo_result.status is ProjectEditStatus.COMMITTED
    undone_timeline = session.observe().project.timeline
    assert len(undone_timeline.get_track("track-v1").items) == 0
    assert len(undone_timeline.get_track("track-a1").items) == 0
    assert len(undone_timeline.av_clip_links) == 0
    assert undone_timeline.duration == Time.zero()

    # 2. Redo restores both clips and link with identical identities
    redo_result = session.editing.redo(expected=session.observe().editing.version)
    assert redo_result.status is ProjectEditStatus.COMMITTED
    redone_timeline = session.observe().project.timeline
    assert len(redone_timeline.get_track("track-v1").items) == 1
    assert len(redone_timeline.get_track("track-a1").items) == 1
    assert len(redone_timeline.av_clip_links) == 1

    assert redone_timeline.get_track("track-v1").items[0].id == v_clip_id
    assert redone_timeline.get_track("track-a1").items[0].id == a_clip_id
    assert redone_timeline.av_clip_links[0].id == link_id

    # 3. Save / Reopen preserves exact identities, times, and link
    target_context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/test.movix")
    saved_bytes = target_project_to_v04_bytes(
        session.observe().project,
        target_context=target_context,
    )
    reopened = target_project_from_v04_bytes(
        saved_bytes,
        source_context=target_context,
    )
    assert len(reopened.timeline.get_track("track-v1").items) == 1
    assert len(reopened.timeline.get_track("track-a1").items) == 1
    assert len(reopened.timeline.av_clip_links) == 1
    assert reopened.timeline.get_track("track-v1").items[0].id == v_clip_id
    assert reopened.timeline.get_track("track-a1").items[0].id == a_clip_id
    assert reopened.timeline.av_clip_links[0].id == link_id
    assert reopened.timeline.duration == Time.seconds(4)


def test_append_rejected_when_stream_not_confirmed() -> None:
    # Unconfirm audio-0: only video-0 is confirmed
    project = _make_project(confirmed_stream_ids=("video-0",))
    assert project.get_asset("asset-1").confirmed_stream_ids == ("video-0",)

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    initial_rev = session.observe().editing.version.project_revision
    initial_dirty = session.observe().state.is_dirty

    # Attempt to append unconfirmed audio-0
    result = coordinator.append(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRANSACTION_FAILED
    assert result.error.cause_code == ErrorCode.ENTITY_NOT_FOUND.value

    # Invariants strictly preserved: 0 mutations, history unchanged, dirty unchanged
    obs = session.observe()
    assert obs.editing.history.entry_count == 0
    assert obs.editing.version.project_revision == initial_rev
    assert obs.state.is_dirty == initial_dirty
    assert len(obs.project.timeline.get_track("track-a1").items) == 0


def test_append_rejected_when_video_stream_is_audio_stream() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    initial_rev = session.observe().editing.version.project_revision

    # video_track_id is V1, but video_stream_id points to AudioStream "audio-0"
    result = coordinator.append(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        video_track_id="track-v1",
        video_stream_id="audio-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.TRACK_TYPE_MISMATCH.value

    obs = session.observe()
    assert obs.editing.history.entry_count == 0
    assert obs.editing.version.project_revision == initial_rev
    assert len(obs.project.timeline.get_track("track-v1").items) == 0


def test_append_rejected_when_video_track_is_audio_track() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    initial_rev = session.observe().editing.version.project_revision

    # video_track_id is set to audio track "track-a1", with audio stream
    result = coordinator.append(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        video_track_id="track-a1",
        video_stream_id="audio-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.TRACK_TYPE_MISMATCH.value

    obs = session.observe()
    assert obs.editing.history.entry_count == 0
    assert obs.editing.version.project_revision == initial_rev
    assert len(obs.project.timeline.get_track("track-a1").items) == 0


def test_append_rejected_when_audio_stream_is_video_stream() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    initial_rev = session.observe().editing.version.project_revision

    # audio_track_id is A1, but audio_stream_id points to VideoStream "video-0"
    result = coordinator.append(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        audio_track_id="track-a1",
        audio_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.TRACK_TYPE_MISMATCH.value

    obs = session.observe()
    assert obs.editing.history.entry_count == 0
    assert obs.editing.version.project_revision == initial_rev
    assert len(obs.project.timeline.get_track("track-a1").items) == 0


def test_append_rejected_when_audio_track_is_video_track() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    initial_rev = session.observe().editing.version.project_revision

    # audio_track_id is set to video track "track-v1", with audio stream
    result = coordinator.append(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        audio_track_id="track-v1",
        audio_stream_id="audio-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.TRACK_TYPE_MISMATCH.value

    obs = session.observe()
    assert obs.editing.history.entry_count == 0
    assert obs.editing.version.project_revision == initial_rev
    assert len(obs.project.timeline.get_track("track-v1").items) == 0
