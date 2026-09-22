"""App-level frozen slip/slide bounds and atomic drag commit tests."""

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
from movix.ui import SlideClipIntent, SlipClipIntent
from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_media_clip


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
                duration=Time.seconds(20),
                frame_rate=FrameRate(30, 1),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
            AudioStream(
                id="audio-0",
                duration=Time.seconds(20),
                sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
            ),
        ),
    )


def _make_project() -> Project:
    project = Project.create(
        name="Slip Slide App",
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
    insert_media_clip(editor, editor.project,
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(0),
        source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        clip_id="clip-v1",
    )
    insert_media_clip(editor, editor.project,
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(4),
        source_range=TimeRange(Time.seconds(8), Time.seconds(2)),
        clip_id="clip-v2",
    )
    insert_media_clip(editor, editor.project,
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.seconds(6),
        source_range=TimeRange(Time.seconds(12), Time.seconds(3)),
        clip_id="clip-v3",
    )
    return project


def _coordinator() -> TimelineEditCoordinator:
    _, session = stage_session(project=_make_project())
    return TimelineEditCoordinator(project_session=session)


def _item(coordinator: TimelineEditCoordinator, clip_id: str):
    return coordinator.observe().project.timeline.get_clip(clip_id)


# ------------------------------------------------------------------- slip bounds


def test_slip_bounds_use_available_source_handles() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    bounds = coordinator._slip_bounds_at(
        "clip-v1", expected=observation.editing.version
    )
    assert bounds is not None
    assert bounds.clip_id == "clip-v1"
    # Source starts at 2s so the delta can go back 2s.
    assert bounds.delta_min == Time(-60, 30)
    # Source ends at 6s in a 20s stream: 14s of forward handle.
    assert bounds.delta_max == Time.seconds(14)


def test_slip_bounds_none_when_no_handle_remains() -> None:
    project = _make_project()
    editor = project.edit_timeline(project.timeline.id)
    for clip_id in ("clip-v1", "clip-v2", "clip-v3"):
        editor.remove_clip(clip_id)
    insert_media_clip(editor, editor.project,
        track_id="track-v1",
        asset_id="asset-1",
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(20)),
        clip_id="clip-full",
    )
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    observation = coordinator.observe()
    bounds = coordinator._slip_bounds_at(
        "clip-full", expected=observation.editing.version
    )
    # The source window already fills the Stream in both directions.
    assert bounds is None


def test_slip_bounds_reject_stale_revision() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    coordinator.set_track_locked("track-v1", True)
    assert (
        coordinator._slip_bounds_at(
            "clip-v1", expected=observation.editing.version
        )
        is None
    )


# ------------------------------------------------------------------ slide bounds


def test_slide_bounds_intersect_both_neighbours() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    bounds = coordinator._slide_bounds_at(
        "clip-v2", expected=observation.editing.version
    )
    assert bounds is not None
    assert bounds.clip_id == "clip-v2"
    assert bounds.left_clip_ids == ("clip-v1",)
    assert bounds.right_clip_ids == ("clip-v3",)
    # Left source ends at 6s (14s handle); right Clip keeps one frame.
    assert bounds.delta_max == Time(89, 30)
    # Right source starts at 12s; left Clip keeps one frame.
    assert bounds.delta_min == Time(-119, 30)


def test_slide_bounds_none_without_adjacent_neighbour() -> None:
    project = _make_project()
    project.edit_timeline(project.timeline.id).remove_clip("clip-v3")
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    observation = coordinator.observe()
    assert (
        coordinator._slide_bounds_at(
            "clip-v2", expected=observation.editing.version
        )
        is None
    )


def test_slide_bounds_reject_stale_revision() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    coordinator.set_track_locked("track-v1", True)
    assert (
        coordinator._slide_bounds_at(
            "clip-v2", expected=observation.editing.version
        )
        is None
    )


# -------------------------------------------------------------------- commits


def test_slip_commit_is_one_entry() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        SlipClipIntent("clip-v1", Time.seconds(1)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.project_revision == observation.state.project_revision + 1
    assert after.state.is_dirty is True
    assert _item(coordinator, "clip-v1").elements[0].source_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )
    assert _item(coordinator, "clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(4)
    )


def test_slide_commit_is_one_entry() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        SlideClipIntent("clip-v2", Time.seconds(1)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.project_revision == observation.state.project_revision + 1
    assert _item(coordinator, "clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert _item(coordinator, "clip-v3").timeline_range == TimeRange(
        Time.seconds(7), Time.seconds(2)
    )


def test_stale_slip_commit_has_zero_side_effects() -> None:
    coordinator = _coordinator()
    coordinator.set_track_locked("track-v1", True)
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        SlipClipIntent("clip-v1", Time.seconds(1)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.REJECTED
    after = coordinator.observe()
    assert after.state.project_revision == observation.state.project_revision


def test_slip_undo_redo_via_app_ops() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    coordinator._apply_drag_intent_at(
        SlipClipIntent("clip-v1", Time.seconds(1)),
        expected=observation.editing.version,
    )
    undo = coordinator.project_editing.undo(
        expected=coordinator.observe().editing.version
    )
    assert undo.status is ProjectEditStatus.COMMITTED
    assert _item(coordinator, "clip-v1").elements[0].source_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )
    redo = coordinator.project_editing.redo(
        expected=coordinator.observe().editing.version
    )
    assert redo.status is ProjectEditStatus.COMMITTED
    assert _item(coordinator, "clip-v1").elements[0].source_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )
