"""App-level frozen ripple/roll bounds and atomic drag commit tests."""

from __future__ import annotations
from tests.core.support import insert_av_clip, insert_media_clip

from fractions import Fraction

import pytest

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
from movix.ui import (
    RippleTrimClipEndIntent,
    RippleTrimClipStartIntent,
    RollTrimIntent,
)
from tests.app.test_track_add_remove import stage_session


def _add_media(project: Project) -> None:
    project.add_asset(
        asset_id="asset-1",
        name="Ripple media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX, "/media/ripple.mov"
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


def _make_project(*, linked: bool = False, two_pairs: bool = False) -> Project:
    project = Project.create(
        name="Ripple Roll App",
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
    editor.add_track(name="V2", kind=TrackKind.MEDIA, track_id="track-v2")
    if linked:
        insert_av_clip(editor,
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
        if two_pairs:
            insert_av_clip(editor,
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
            source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
            clip_id="clip-v2",
        )
    return project


def _coordinator(**kwargs) -> TimelineEditCoordinator:
    _, session = stage_session(project=_make_project(**kwargs))
    return TimelineEditCoordinator(project_session=session)


def _item(coordinator: TimelineEditCoordinator, clip_id: str):
    return coordinator.observe().project.timeline.get_clip(clip_id)


# ------------------------------------------------------------------ ripple bounds


def test_ripple_trim_bounds_include_sync_locked_tracks() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    bounds = coordinator._ripple_trim_bounds_at(
        "clip-v1", expected=observation.editing.version
    )
    assert bounds is not None
    assert bounds.clip_id == "clip-v1"
    # V2 (sync-locked by default) participates
    assert "track-v2" in bounds.shift_track_ids
    # A1 also sync-locked by default
    assert "track-a1" in bounds.shift_track_ids
    # End bounds governed by the 20s stream: 4s + (20-6)s = 18s
    assert bounds.end_max == Time.seconds(18)
    assert bounds.start_max == Time(119, 30)
    assert bounds.end_min == Time(1, 30)


def test_ripple_trim_bounds_reject_stale_revision() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    coordinator.set_track_sync_locked("track-v2", False)
    assert (
        coordinator._ripple_trim_bounds_at(
            "clip-v1", expected=observation.editing.version
        )
        is None
    )


# ------------------------------------------------------------------ ripple commit


def test_ripple_trim_end_commit_is_one_entry() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        RippleTrimClipEndIntent("clip-v1", Time.seconds(2)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.is_dirty is True
    assert after.state.project_revision == observation.state.project_revision + 1
    assert _item(coordinator, "clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(2)
    )
    assert _item(coordinator, "clip-v2").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )


def test_ripple_trim_start_commit_pins_start() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        RippleTrimClipStartIntent("clip-v1", Time.seconds(1)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _item(coordinator, "clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(3)
    )
    assert _item(coordinator, "clip-v2").timeline_range == TimeRange(
        Time.seconds(3), Time.seconds(4)
    )


def test_ripple_trim_linked_commit_moves_both_tracks() -> None:
    coordinator = _coordinator(linked=True, two_pairs=True)
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        RippleTrimClipEndIntent("clip-v1", Time.seconds(2)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    assert _item(coordinator, "clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(2)
    )
    assert _item(coordinator, "clip-v2").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )
    # The shifted second composite Clip keeps both Elements together.
    assert len(_item(coordinator, "clip-v2").elements) == 2


# -------------------------------------------------------------------- roll bounds


def test_roll_trim_bounds_require_adjacent_right_clip() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    bounds = coordinator._roll_trim_bounds_at(
        "clip-v1", expected=observation.editing.version
    )
    assert bounds is not None
    assert bounds.clip_id == "clip-v1"
    assert bounds.right_clip_id == "clip-v2"
    # delta_max: right Clip must retain one frame (4s - 1/30s); left source
    # handle allows far more (20s - 6s).
    assert bounds.delta_max == Time(119, 30)
    # delta_min: right source start is 2s, left can shrink to one frame.
    assert bounds.delta_min == Time(-60, 30)


def test_roll_trim_bounds_none_when_no_right_clip() -> None:
    project = _make_project()
    project.edit_timeline(project.timeline.id).remove_clip("clip-v2")
    _, session = stage_session(project=project)
    coordinator = TimelineEditCoordinator(project_session=session)
    observation = coordinator.observe()
    assert (
        coordinator._roll_trim_bounds_at(
            "clip-v1", expected=observation.editing.version
        )
        is None
    )


def test_roll_trim_bounds_reject_stale_revision() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    coordinator.set_track_sync_locked("track-v2", False)
    assert (
        coordinator._roll_trim_bounds_at(
            "clip-v1", expected=observation.editing.version
        )
        is None
    )


# -------------------------------------------------------------------- roll commit


def test_roll_trim_commit_is_one_entry() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        RollTrimIntent("clip-v1", Time.seconds(1)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert after.state.project_revision == observation.state.project_revision + 1
    assert _item(coordinator, "clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert _item(coordinator, "clip-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(3)
    )


def test_roll_trim_linked_commit_once() -> None:
    coordinator = _coordinator(linked=True, two_pairs=True)
    observation = coordinator.observe()
    result = coordinator._apply_drag_intent_at(
        RollTrimIntent("clip-v1", Time.seconds(1)),
        expected=observation.editing.version,
    )
    assert result.status is ProjectEditStatus.COMMITTED
    after = coordinator.observe()
    assert after.editing.history.entry_count == 1
    assert _item(coordinator, "clip-v1").timeline_range == TimeRange(
        Time.seconds(0), Time.seconds(5)
    )
    assert _item(coordinator, "clip-v2").timeline_range == TimeRange(
        Time.seconds(5), Time.seconds(3)
    )


def test_ripple_trim_undo_redo_via_app_ops() -> None:
    coordinator = _coordinator()
    observation = coordinator.observe()
    coordinator._apply_drag_intent_at(
        RippleTrimClipEndIntent("clip-v1", Time.seconds(2)),
        expected=observation.editing.version,
    )
    undo = coordinator.project_editing.undo(
        expected=coordinator.observe().editing.version
    )
    assert undo.status is ProjectEditStatus.COMMITTED
    assert _item(coordinator, "clip-v2").timeline_range == TimeRange(
        Time.seconds(4), Time.seconds(4)
    )
    redo = coordinator.project_editing.redo(
        expected=coordinator.observe().editing.version
    )
    assert redo.status is ProjectEditStatus.COMMITTED
    assert _item(coordinator, "clip-v2").timeline_range == TimeRange(
        Time.seconds(2), Time.seconds(4)
    )
