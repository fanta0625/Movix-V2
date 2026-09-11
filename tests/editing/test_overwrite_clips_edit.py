"""Native Project editing tests for OverwriteClipsEdit and atomic Overwrite."""

from __future__ import annotations

from fractions import Fraction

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
    OverwriteClipsEdit,
    ProjectEditingErrorCode,
    ProjectEditStatus,
)
from tests.app.test_track_add_remove import stage_session


def _make_project(
    confirmed_stream_ids: tuple[str, ...] = ("video-0", "audio-0"),
) -> Project:
    project = Project.create(
        name="Overwrite Test Project",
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


def test_overwrite_empty_sequence_places_linked_pair() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(5)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )

    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    video = timeline.get_track("track-v1").items[0]
    audio = timeline.get_track("track-a1").items[0]
    assert video.timeline_range == TimeRange(Time.zero(), Time.seconds(5))
    assert audio.timeline_range == TimeRange(Time.zero(), Time.seconds(5))
    assert video.source_range == TimeRange(Time.seconds(1), Time.seconds(5))
    assert len(timeline.av_clip_links) == 1
    assert timeline.av_clip_links[0].video_clip_id == video.id


def test_overwrite_crosses_clip_boundary_and_keeps_after_content() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(1), Time.seconds(6)),
        clip_id="clip-v1",
    )
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(6),
        source_range=TimeRange(Time.seconds(1), Time.seconds(4)),
        clip_id="clip-v2",
    )

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        record_time=Time.seconds(4),
        video_track_id="track-v1",
        video_stream_id="video-0",
        video_clip_id="new-v",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    items = timeline.get_track("track-v1").items
    assert [item.id for item in items] == ["clip-v1", "new-v", items[2].id]
    assert items[0].timeline_range == TimeRange(Time.zero(), Time.seconds(4))
    assert items[1].timeline_range == TimeRange(Time.seconds(4), Time.seconds(4))
    # clip-v2 is trimmed to start at 8s, keeping identity, and nothing is shifted.
    assert items[2].id == "clip-v2"
    assert items[2].timeline_range == TimeRange(Time.seconds(8), Time.seconds(2))
    assert timeline.duration == Time.seconds(10)


def test_video_only_overwrite() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(3)),
        record_time=Time.seconds(2),
        video_track_id="track-v1",
        video_stream_id="video-0",
        video_clip_id="new-v",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert [item.id for item in timeline.get_track("track-v1").items] == ["new-v"]
    assert timeline.get_track("track-a1").items == ()


def test_audio_only_overwrite() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(1), Time.seconds(4)),
        record_time=Time.seconds(2),
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
        audio_clip_id="new-a",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert [item.id for item in timeline.get_track("track-a1").items] == ["new-a"]
    assert timeline.get_track("track-v1").items == ()


def test_overwrite_rejected_when_target_track_locked() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.set_track_lock("track-v1", locked=True)

    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.TRACK_LOCKED
    assert result.error.cause_code == ErrorCode.TRACK_LOCKED.value


def test_overwrite_rejected_when_source_out_of_bounds() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.zero(), Time.seconds(5)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.SOURCE_OUT_OF_BOUNDS.value


def test_overwrite_rejected_when_stream_not_confirmed() -> None:
    project = _make_project(confirmed_stream_ids=("video-0",))
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.ENTITY_NOT_FOUND.value


def test_overwrite_rejected_when_component_role_mismatch() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        record_time=Time.zero(),
        video_track_id="track-a1",
        video_stream_id="video-0",
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.cause_code == ErrorCode.TRACK_TYPE_MISMATCH.value


def test_overwrite_stale_revision_rejected_without_side_effects() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    stale_version = session.observe().editing.version

    coordinator.add_track(kind=TrackKind.VIDEO, name="V2")
    assert session.observe().editing.version.project_revision == 1

    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        record_time=Time.zero(),
        video_track_id="track-v1",
        video_stream_id="video-0",
        expected=stale_version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    assert result.error is not None
    assert result.error.code is ProjectEditingErrorCode.PROJECT_STALE
    assert session.observe().editing.history.entry_count == 1


def test_overwrite_undo_redo_and_save_reopen() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.insert_media_clip(
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(1), Time.seconds(10)),
        clip_id="orig-v",
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)

    result = coordinator.overwrite(
        asset_id="asset-1",
        source_range=TimeRange(Time.seconds(2), Time.seconds(3)),
        record_time=Time.seconds(2),
        video_track_id="track-v1",
        video_stream_id="video-0",
        audio_track_id="track-a1",
        audio_stream_id="audio-0",
        video_clip_id="new-v",
        audio_clip_id="new-a",
        link_id="new-link",
    )
    assert result.status is ProjectEditStatus.COMMITTED
    timeline = session.observe().project.timeline
    assert [item.id for item in timeline.get_track("track-v1").items] == [
        "orig-v",
        "new-v",
        timeline.get_track("track-v1").items[2].id,
    ]
    assert len(timeline.av_clip_links) == 1

    assert (
        session.editing.undo(expected=session.observe().editing.version).status
        is ProjectEditStatus.COMMITTED
    )
    undone = session.observe().project.timeline
    assert [item.id for item in undone.get_track("track-v1").items] == ["orig-v"]
    assert undone.get_track("track-v1").items[0].timeline_range == (
        TimeRange(Time.zero(), Time.seconds(10))
    )
    assert undone.get_track("track-a1").items == ()
    assert undone.av_clip_links == ()

    assert (
        session.editing.redo(expected=session.observe().editing.version).status
        is ProjectEditStatus.COMMITTED
    )
    redone = session.observe().project.timeline
    assert len(redone.get_track("track-v1").items) == 3
    assert len(redone.av_clip_links) == 1

    context = ProjectDocumentContext(MediaPathFlavor.POSIX, "/test.movix")
    reopened = target_project_from_v04_bytes(
        target_project_to_v04_bytes(
            session.observe().project,
            target_context=context,
        ),
        source_context=context,
    )
    assert len(reopened.timeline.get_track("track-v1").items) == 3
    assert len(reopened.timeline.get_track("track-a1").items) == 1
    assert len(reopened.timeline.av_clip_links) == 1


def test_overwrite_requires_at_least_one_component() -> None:
    project = _make_project()
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    with pytest.raises(ValueError, match="at least one video or audio component"):
        coordinator.overwrite(
            asset_id="asset-1",
            source_range=TimeRange(Time.seconds(1), Time.seconds(3)),
            record_time=Time.zero(),
        )


def test_overwrite_clips_edit_validates_payload() -> None:
    with pytest.raises(ValueError, match="at least one"):
        OverwriteClipsEdit(
            asset_id="asset-1",
            source_range=TimeRange(Time.zero(), Time.seconds(3)),
            record_time=Time.zero(),
        )
    with pytest.raises(TypeError, match="record_time must be a Time"):
        OverwriteClipsEdit(
            asset_id="asset-1",
            source_range=TimeRange(Time.zero(), Time.seconds(3)),
            record_time="0",  # type: ignore[arg-type]
            video_track_id="track-v1",
            video_stream_id="video-0",
        )
