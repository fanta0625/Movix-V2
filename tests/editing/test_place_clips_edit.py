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
    AddTrackEdit,
    PlaceClipsEdit,
    ProjectEditingErrorCode,
    ProjectEditRequest,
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


def _make_untracked_project() -> Project:
    project = Project.create(
        name="Empty Timeline Place Project",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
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
                presentation_offset=Time.zero(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                presentation_offset=Time.zero(),
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 1),
            ),
        ),
        confirmed_stream_ids=("video-0", "audio-0"),
    )
    return project


def _place_operation(**overrides: object) -> PlaceClipsEdit:
    values: dict[str, object] = {
        "asset_id": "asset-1",
        "source_range": TimeRange(Time.zero(), Time.seconds(2)),
        "at": Time.seconds(1),
        "video_track_id": "new-v",
        "video_stream_id": "video-0",
        "audio_track_id": "new-a",
        "audio_stream_id": "audio-0",
        "video_clip_id": "clip-v",
        "audio_clip_id": "clip-a",
        "link_id": "link-1",
    }
    values.update(overrides)
    return PlaceClipsEdit(**values)  # type: ignore[arg-type]


def test_add_track_and_place_is_one_atomic_undoable_entry() -> None:
    _, session = stage_session(project=_make_untracked_project())
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                AddTrackEdit(kind=TrackKind.VIDEO, name="V1", track_id="new-v"),
                AddTrackEdit(kind=TrackKind.AUDIO, name="A1", track_id="new-a"),
                _place_operation(),
            ),
            name="Place into new tracks",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    state = session.observe()
    assert state.editing.history.entry_count == 1
    timeline = state.project.timeline
    assert [track.name for track in timeline.tracks] == ["V1", "A1"]
    assert timeline.get_track("new-v").items[0].id == "clip-v"
    assert timeline.get_track("new-a").items[0].id == "clip-a"
    assert timeline.find_av_clip_link_for_clip("clip-v") is not None

    session.editing.undo(expected=session.observe().editing.version)
    assert tuple(session.observe().project.timeline.tracks) == ()
    session.editing.redo(expected=session.observe().editing.version)
    restored = session.observe().project.timeline
    assert [track.id for track in restored.tracks] == ["new-v", "new-a"]
    assert restored.get_track("new-a").items[0].id == "clip-a"
    assert restored.find_av_clip_link_for_clip("clip-v") is not None


def test_add_track_must_precede_the_placement_in_the_request() -> None:
    _, session = stage_session(project=_make_untracked_project())
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                _place_operation(),
                AddTrackEdit(kind=TrackKind.VIDEO, name="V1", track_id="new-v"),
            ),
            name="Invalid ordering",
        )
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert (
        result.error.code is ProjectEditingErrorCode.INVALID_REQUEST
    )
    assert tuple(session.observe().project.timeline.tracks) == ()


def test_add_track_composite_only_permits_place_clips() -> None:
    _, session = stage_session(project=_make_project())
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                AddTrackEdit(kind=TrackKind.VIDEO, name="V2", track_id="new-v2"),
                PlaceClipsEdit(
                    asset_id="asset-1",
                    source_range=TimeRange(Time.seconds(1), Time.seconds(2)),
                    at=Time.seconds(1),
                    video_track_id="new-v2",
                    video_stream_id="video-0",
                    video_clip_id="clip-v2",
                ),
            ),
            name="Place a video only into a new track",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert session.observe().editing.history.entry_count == 1
    assert [track.name for track in session.observe().project.timeline.tracks] == [
        "V1",
        "V2",
        "A1",
    ]


def test_add_track_composite_rejects_other_track_operations() -> None:
    _, session = stage_session(project=_make_project())
    observation = session.observe()
    result = session.editing.execute(
        ProjectEditRequest(
            expected=observation.editing.version,
            operations=(
                AddTrackEdit(kind=TrackKind.VIDEO, name="V2", track_id="new-v2"),
                PlaceClipsEdit(
                    asset_id="asset-1",
                    source_range=TimeRange(Time.zero(), Time.seconds(2)),
                    at=Time.seconds(1),
                    video_track_id="new-v2",
                    video_stream_id="video-0",
                    video_clip_id="clip-v2",
                ),
                # A second, non-placement graph operation must not ride along.
                PlaceClipsEdit(
                    asset_id="asset-1",
                    source_range=TimeRange(Time.zero(), Time.seconds(1)),
                    at=Time.seconds(5),
                    video_track_id="new-v2",
                    video_stream_id="video-0",
                    video_clip_id="clip-v3",
                ),
            ),
            name="Two placements with a new track",
        )
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert session.observe().editing.history.entry_count == 0
    assert "new-v2" not in [
        track.id for track in session.observe().project.timeline.tracks
    ]
