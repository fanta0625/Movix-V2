"""Editing-level tests for atomic explicit-position placement."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import TimelineEditCoordinator
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
    ErrorCode,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.editing import (
    PlaceClipsEdit,
    ProjectEditingErrorCode,
    ProjectEditStatus,
)
from tests.app.test_track_add_remove import stage_session


def _make_project() -> Project:
    project = Project.create(
        name="Place Editing Project",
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
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    return project


def test_place_clips_edit_adds_linked_pair_at_explicit_position() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(5)),
        at=Time.seconds(4),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    video_items = timeline.get_track("track-v1").items
    audio_items = timeline.get_track("track-a1").items
    assert len(video_items) == 1 and len(audio_items) == 1
    assert video_items[0].timeline_range == TimeRange(Time.seconds(4), Time.seconds(5))
    assert audio_items[0].timeline_range == TimeRange(Time.seconds(4), Time.seconds(5))
    # Local source start honours the Stream presentation offset.
    assert video_items[0].source_range.start == Time.seconds(1)
    link = timeline.find_av_clip_link_for_clip(video_items[0].id)
    assert link is not None and link.audio_clip_id == audio_items[0].id
    history = result.observation.history
    assert history.entry_count == 1
    assert history.next_undo is not None
    assert history.next_undo.impact_summary == (video_items[0].id, audio_items[0].id)


def test_place_clips_edit_ignores_content_eos() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(1)),
        at=Time.seconds(5),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert timeline.duration == Time.seconds(6)
    placed = timeline.get_track("track-v1").items[1]
    assert placed.timeline_range.start == Time.seconds(5)


def test_place_clips_edit_collision_is_atomic() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(2),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    # The direct Core insert uses local source time with no presentation offset.
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
        at=Time.seconds(3),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.CLIP_OVERLAP.value
    timeline = session.observe().project.timeline
    # No half pair: the audio track stayed empty.
    assert len(timeline.get_track("track-a1").items) == 0
    assert len(timeline.get_track("track-v1").items) == 1


def test_place_clips_edit_locked_track_is_rejected() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_track_lock("track-v1", True)
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(1)),
        at=Time.seconds(1),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )

    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value
    assert session.observe().editing.history.entry_count == 0
    assert len(session.observe().project.timeline.get_track("track-v1").items) == 0


def test_place_clips_edit_requires_a_component_and_a_frame_aligned_time() -> None:
    with pytest.raises(ValueError, match="at least one video or audio component"):
        PlaceClipsEdit(
            asset_id="asset-1",
            source_range=TimeRange(Time.seconds(1), Time.seconds(1)),
            at=Time.zero(),
        )
    with pytest.raises(TypeError, match="at must be a Time"):
        PlaceClipsEdit(
            asset_id="asset-1",
            source_range=TimeRange(Time.seconds(1), Time.seconds(1)),
            at="0s",
            video_track_id="track-v1",
            video_stream_id="video-0",
        )
    with pytest.raises(ValueError, match="at must be non-negative"):
        PlaceClipsEdit(
            asset_id="asset-1",
            source_range=TimeRange(Time.seconds(1), Time.seconds(1)),
            at=Time(-1, 30),
            video_track_id="track-v1",
            video_stream_id="video-0",
        )


def test_place_clips_edit_undo_removes_the_placed_pair() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    coordinator.place(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(1)),
        at=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )
    assert len(session.observe().project.timeline.get_track("track-v1").items) == 1

    session.undo_editing(expected=session.observe().editing.version)
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 0
    assert len(timeline.get_track("track-a1").items) == 0
    assert len(timeline.av_clip_links) == 0

    session.redo_editing(expected=session.observe().editing.version)
    timeline = session.observe().project.timeline
    assert len(timeline.get_track("track-v1").items) == 1
    assert len(timeline.av_clip_links) == 1
