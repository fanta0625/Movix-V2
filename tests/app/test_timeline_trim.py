"""App-level frozen trim bounds and atomic bidirectional trim commit tests."""

from __future__ import annotations

from fractions import Fraction

from movix.app import TimelineEditCoordinator
from movix.core import (
    AudioStream,
    ContainerStreamBinding,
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
from movix.editing import ProjectEditStatus
from movix.ui import TrimClipEndIntent, TrimClipStartIntent
from tests.app.test_track_add_remove import stage_session


def _add_media(
    project: Project,
    *,
    video_duration: Time = Time.seconds(10),
    audio_duration: Time = Time.seconds(10),
) -> None:
    project.add_asset(
        asset_id="asset-1",
        name="Trim media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/trim.mov",
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=video_duration,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=audio_duration,
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )


def _make_project(
    *,
    linked: bool,
    source_start: Time = Time.seconds(1),
    video_duration: Time = Time.seconds(10),
    audio_duration: Time = Time.seconds(10),
    video_neighbor: TimeRange | None = None,
    audio_neighbor: TimeRange | None = None,
) -> Project:
    project = Project.create(
        name="Timeline Trim",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(30, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    _add_media(
        project,
        video_duration=video_duration,
        audio_duration=audio_duration,
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.VIDEO, track_id="track-v1")
    editor.add_track(name="A1", kind=TrackKind.AUDIO, track_id="track-a1")
    source_range = TimeRange(source_start, Time.seconds(2))
    if linked:
        editor.insert_linked_av_clips(
            video_track_id="track-v1",
            audio_track_id="track-a1",
            asset_id="asset-1",
            video_stream_id="video-0",
            audio_stream_id="audio-0",
            at=Time.seconds(2),
            asset_source_range=source_range,
            video_clip_id="clip-v1",
            audio_clip_id="clip-a1",
            link_id="link-1",
        )
    else:
        editor.insert_media_clip(
            track_id="track-v1",
            asset_id="asset-1",
            stream_id="video-0",
            at=Time.seconds(2),
            source_range=source_range,
            clip_id="clip-v1",
        )
    for track_id, neighbor in (
        ("track-v1", video_neighbor),
        ("track-a1", audio_neighbor),
    ):
        if neighbor is None:
            continue
        editor.insert_media_clip(
            track_id=track_id,
            asset_id="asset-1",
            stream_id="video-0" if track_id == "track-v1" else "audio-0",
            at=neighbor.start,
            source_range=TimeRange(Time.seconds(1), neighbor.duration),
            clip_id=f"clip-neighbor-{track_id}",
        )
    return project


def _coordinator(**kwargs) -> TimelineEditCoordinator:
    _, session = stage_session(project=_make_project(**kwargs))
    return TimelineEditCoordinator(project_session=session)


def _item(coordinator: TimelineEditCoordinator, clip_id: str):
    return coordinator.observe().project.timeline.get_item(clip_id)


def test_trim_bounds_use_source_track_and_minimum_duration() -> None:
    coordinator = _coordinator(
        linked=False,
        source_start=Time.seconds(3),
        video_neighbor=TimeRange(Time.seconds(8), Time.seconds(1)),
    )
    observation = coordinator.observe()

    bounds = coordinator._trim_bounds_at(
        "clip-v1",
        expected=observation.editing.version,
    )

    assert bounds is not None
    assert bounds.clip_id == "clip-v1"
    # Outward start extension may move the Timeline start back two seconds to
    # sequence start because the Clip source starts three seconds in at 2s.
    assert bounds.start_min == Time.zero()
    assert bounds.start_max == Time(119, 30)
    assert bounds.end_min == Time(61, 30)
    # Outward end extension is limited by the following neighbor at 8s.
    assert bounds.end_max == Time.seconds(8)


def test_linked_trim_bounds_intersect_both_members() -> None:
    coordinator = _coordinator(
        linked=True,
        audio_duration=Time.seconds(6),
        audio_neighbor=TimeRange(Time.zero(), Time(3, 2)),
    )
    observation = coordinator.observe()

    bounds = coordinator._trim_bounds_at(
        "clip-v1",
        expected=observation.editing.version,
    )

    assert bounds is not None
    assert bounds.clip_id == "clip-v1"
    # The Audio member's preceding neighbor at 1.5s bounds the pair start even
    # though the Video member could move back to 1s.
    assert bounds.start_min == Time(3, 2)
    # The shorter Audio stream (6s) bounds the pair end before the Video
    # stream (10s) does: 4s + (6s - 3s) = 7s.
    assert bounds.end_max == Time.seconds(7)


def test_trim_bounds_reject_stale_revision() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    assert (
        coordinator.set_track_sync_lock("track-v1", False).status
        is ProjectEditStatus.COMMITTED
    )
    assert (
        coordinator._trim_bounds_at(
            "clip-v1",
            expected=observation.editing.version,
        )
        is None
    )


def test_trim_start_commit_updates_source_mapping_once() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        TrimClipStartIntent("clip-v1", Time.seconds(2) + Time(15, 30)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert after.editing.history.cursor == 1
    assert after.state.is_dirty is True
    assert after.state.project_revision == observation.state.project_revision + 1
    item = _item(coordinator, "clip-v1")
    assert item.timeline_range == TimeRange(Time(75, 30), Time(45, 30))
    assert item.source_range == TimeRange(Time(45, 30), Time(45, 30))


def test_trim_end_outward_stops_at_source_duration() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        TrimClipEndIntent("clip-v1", Time.seconds(11)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    item = _item(coordinator, "clip-v1")
    # Clip timeline start 2s, source start 1s, stream duration 10s -> the
    # largest legal end is 10s at source end, i.e. Timeline 11s.
    assert item.source_range.end == Time.seconds(10)
    assert item.timeline_range.end == Time.seconds(11)


def test_linked_trim_keeps_common_range_and_link() -> None:
    coordinator = _coordinator(linked=True)
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        TrimClipEndIntent("clip-v1", Time.seconds(3)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    video = _item(coordinator, "clip-v1")
    audio = _item(coordinator, "clip-a1")
    assert video.timeline_range == audio.timeline_range
    assert video.timeline_range == TimeRange(Time.seconds(2), Time.seconds(1))
    assert (
        after.project.timeline.find_av_clip_link_for_clip("clip-v1") is not None
    )


def test_trim_rejects_locked_member_track_atomically() -> None:
    coordinator = _coordinator(linked=True)
    assert (
        coordinator.set_track_lock("track-a1", True).status
        is ProjectEditStatus.COMMITTED
    )
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        TrimClipEndIntent("clip-v1", Time.seconds(3)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert after.project.timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )
    assert after.project.timeline.get_item("clip-a1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )


def test_trim_rejects_collision_atomically() -> None:
    coordinator = _coordinator(
        linked=False,
        video_neighbor=TimeRange(Time.seconds(4), Time.seconds(2)),
    )
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        TrimClipEndIntent("clip-v1", Time.seconds(5)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 0
    assert after.project.timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )
    assert after.project.timeline.get_item("clip-neighbor-track-v1").timeline_range == (
        TimeRange(Time.seconds(4), Time.seconds(2))
    )


def test_trim_rejects_stale_revision_without_mutation() -> None:
    coordinator = _coordinator(linked=False)
    observation = coordinator.observe()
    assert (
        coordinator.set_track_sync_lock("track-v1", False).status
        is ProjectEditStatus.COMMITTED
    )
    result = coordinator._apply_drag_intent_at(
        TrimClipEndIntent("clip-v1", Time.seconds(3)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert after.project.timeline.get_item("clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )


def test_trim_undo_redo_and_noop() -> None:
    coordinator = _coordinator(linked=False)
    no_op = coordinator._apply_drag_intent_at(
        TrimClipStartIntent("clip-v1", Time.seconds(2)),
        expected=coordinator.observe().editing.version,
    )
    assert no_op.status is ProjectEditStatus.NO_OP
    assert coordinator.observe().editing.history.entry_count == 0

    observation = coordinator.observe()
    committed = coordinator._apply_drag_intent_at(
        TrimClipEndIntent("clip-v1", Time.seconds(3)),
        expected=observation.editing.version,
    )
    assert committed.status is ProjectEditStatus.COMMITTED
    assert coordinator.project_editing.undo(
        expected=coordinator.observe().editing.version
    ) is not None
    assert _item(coordinator, "clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(2))
    )
    assert coordinator.observe().state.is_dirty is False
    assert coordinator.project_editing.redo(
        expected=coordinator.observe().editing.version
    ) is not None
    assert _item(coordinator, "clip-v1").timeline_range == (
        TimeRange(Time.seconds(2), Time.seconds(1))
    )
