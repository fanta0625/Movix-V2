from __future__ import annotations

from dataclasses import FrozenInstanceError

import pytest

from movix.app import PreviewCoordinator, TimelineEditCoordinator
from movix.core import ErrorCode, Time, TimeRange
from movix.ui import (
    MoveClipIntent,
    PreviewError,
    PreviewErrorKind,
    PreviewFrame,
    PreviewStatus,
)

from tests.core.support import make_scenario


def test_content_builds_immutable_request_from_visible_core_layer() -> None:
    scenario = _scenario_with_video(at=Time.seconds(1), source_start=Time.seconds(5))
    coordinator = PreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )

    state = coordinator.seek(Time.seconds(2))

    assert state.status == PreviewStatus.LOADING
    assert state.request is not None
    assert state.resolution is not None
    assert state.request.generation == state.generation
    assert state.request.timeline_id == "timeline-1"
    assert state.request.timeline_time == Time.seconds(2)
    assert state.request.track_id == "track-v1"
    assert state.request.clip_id == "clip-video"
    assert state.request.asset_id == "asset-1"
    assert state.request.stream_id == "video-0"
    assert state.request.uri == "media/camera-a.mp4"
    assert state.request.source_time == Time.seconds(6)
    assert state.request.sample_time == Time.seconds(6)
    assert state.request.source_frame == 150
    with pytest.raises(FrozenInstanceError):
        state.request.uri = "changed"  # type: ignore[misc]


def test_gap_and_outside_do_not_build_media_requests() -> None:
    scenario = _scenario_with_video(at=Time.seconds(1), duration=Time.seconds(2))
    scenario.editor.insert_text_clip(
        track_id=scenario.subtitle_track.id,
        clip_id="duration-marker",
        text="extends timeline",
        timeline_range=TimeRange(Time.seconds(4), Time.seconds(1)),
    )
    coordinator = PreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )

    gap = coordinator.seek(Time.zero())
    outside = coordinator.seek(Time.seconds(5))

    assert gap.status == PreviewStatus.GAP
    assert gap.request is None
    assert gap.resolution is not None
    assert outside.status == PreviewStatus.OUTSIDE
    assert outside.request is None
    assert outside.resolution is not None


def test_core_error_becomes_preview_error_without_project_or_history_changes() -> None:
    scenario = _scenario_with_video()
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    before = scenario.project.to_dict()

    state = coordinator.preview.seek(Time.seconds(-1))

    assert state.status == PreviewStatus.ERROR
    assert state.request is None
    assert state.resolution is None
    assert state.error is not None
    assert state.error.kind == PreviewErrorKind.CORE
    assert state.error.code == ErrorCode.INVALID_TIME.value
    assert scenario.project.to_dict() == before
    assert not coordinator.is_dirty
    assert not coordinator.can_undo
    assert not coordinator.can_redo


def test_play_pause_seek_and_advance_use_exact_edit_rate_alignment() -> None:
    scenario = _scenario_with_video(duration=Time.seconds(2))
    coordinator = PreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )

    sought = coordinator.seek(Time(3, 100))
    playing = coordinator.play()
    advanced = coordinator.advance()
    paused = coordinator.pause()

    assert sought.playhead == Time.frames(1, scenario.timeline.edit_rate)
    assert playing.is_playing
    assert advanced.playhead == Time.frames(2, scenario.timeline.edit_rate)
    assert advanced.is_playing
    assert not paused.is_playing
    assert all(
        isinstance(value, Time)
        for value in (sought.playhead, advanced.playhead, paused.playhead)
    )


def test_play_at_timeline_end_restarts_from_zero() -> None:
    scenario = _scenario_with_video(duration=Time.seconds(2))
    coordinator = PreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    ended = coordinator.seek(Time.seconds(2))

    restarted = coordinator.play()

    assert ended.status == PreviewStatus.OUTSIDE
    assert not ended.is_playing
    assert restarted.generation > ended.generation
    assert restarted.playhead == Time.zero()
    assert restarted.is_playing
    assert restarted.status == PreviewStatus.LOADING
    assert restarted.request is not None
    assert restarted.request.timeline_time == Time.zero()


def test_generation_increments_and_stale_success_or_error_is_discarded() -> None:
    scenario = _scenario_with_video(duration=Time.seconds(2))
    coordinator = PreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    first = coordinator.state
    second = coordinator.seek(Time.frames(1, scenario.timeline.edit_rate))
    assert first.request is not None
    assert second.request is not None
    assert second.generation > first.generation

    stale_frame = PreviewFrame(
        generation=first.generation,
        clip_id=first.request.clip_id,
        label="stale frame",
    )
    stale_error = PreviewError(
        generation=first.generation,
        kind=PreviewErrorKind.MEDIA,
        code="stale_error",
        message="stale error",
    )

    assert coordinator.accept_frame(stale_frame) is second
    assert coordinator.accept_error(stale_error) is second
    assert coordinator.state.status == PreviewStatus.LOADING

    current_frame = PreviewFrame(
        generation=second.generation,
        clip_id=second.request.clip_id,
        label="current frame",
    )
    accepted = coordinator.accept_frame(current_frame)

    assert accepted.status == PreviewStatus.FRAME
    assert accepted.frame == current_frame
    assert coordinator.accept_error(
        PreviewError(
            generation=second.generation,
            kind=PreviewErrorKind.MEDIA,
            code="late_error",
            message="late error after success",
        )
    ) is accepted


def test_current_generation_frame_with_wrong_clip_id_is_discarded() -> None:
    scenario = _scenario_with_video(duration=Time.seconds(2))
    coordinator = PreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    loading = coordinator.state
    assert loading.status == PreviewStatus.LOADING
    assert loading.request is not None

    wrong_clip_frame = PreviewFrame(
        generation=loading.generation,
        clip_id="wrong-clip",
        label="wrong clip frame",
    )

    result = coordinator.accept_frame(wrong_clip_frame)

    assert result is loading
    assert result.status == PreviewStatus.LOADING
    assert result.request is loading.request
    assert result.request.clip_id == "clip-video"
    assert result.frame is None
    assert result.error is None


def test_edit_undo_redo_re_resolve_current_project_and_clear_old_frame() -> None:
    scenario = _scenario_with_video(duration=Time.seconds(2))
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    initial = coordinator.preview.state
    assert initial.request is not None
    coordinator.preview.accept_frame(
        PreviewFrame(initial.generation, initial.request.clip_id, "initial")
    )

    moved = coordinator.apply_move_intent(
        MoveClipIntent("clip-video", Time.seconds(3))
    )
    undone = coordinator.undo()
    redone = coordinator.redo()

    assert moved.accepted
    assert moved.preview_state.status == PreviewStatus.GAP
    assert moved.preview_state.frame is None
    assert undone.accepted
    assert undone.preview_state.status == PreviewStatus.LOADING
    assert undone.preview_state.request is not None
    assert undone.preview_state.request.clip_id == "clip-video"
    assert redone.accepted
    assert redone.preview_state.status == PreviewStatus.GAP
    assert initial.generation < moved.preview_state.generation
    assert moved.preview_state.generation < undone.preview_state.generation
    assert undone.preview_state.generation < redone.preview_state.generation


def test_rejected_edit_re_resolves_preview_and_discards_old_async_results() -> None:
    scenario = _scenario_with_video(duration=Time.seconds(2))
    scenario.editor.insert_media_clip(
        clip_id="clip-blocker",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
    )
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    loading = coordinator.preview.state
    assert loading.request is not None
    current_frame = PreviewFrame(
        generation=loading.generation,
        clip_id=loading.request.clip_id,
        label="current frame",
    )
    accepted_frame = coordinator.preview.accept_frame(current_frame)
    assert accepted_frame.status == PreviewStatus.FRAME

    before_project = scenario.project.to_dict()
    before_cursor = coordinator._session.history.cursor  # type: ignore[attr-defined]
    before_dirty = coordinator.is_dirty
    before_can_undo = coordinator.can_undo
    before_can_redo = coordinator.can_redo

    rejected = coordinator.apply_move_intent(
        MoveClipIntent("clip-video", Time.seconds(4))
    )

    assert not rejected.accepted
    assert rejected.error is not None
    assert rejected.error.code == ErrorCode.CLIP_OVERLAP
    assert scenario.project.to_dict() == before_project
    assert coordinator._session.history.cursor == before_cursor  # type: ignore[attr-defined]
    assert coordinator.is_dirty == before_dirty
    assert coordinator.can_undo == before_can_undo
    assert coordinator.can_redo == before_can_redo
    assert rejected.preview_state.generation > accepted_frame.generation
    assert rejected.preview_state.status == PreviewStatus.LOADING
    assert rejected.preview_state.request is not None
    assert rejected.preview_state.request.clip_id == "clip-video"
    assert rejected.preview_state.frame is None
    assert rejected.preview_state.error is None

    old_error = PreviewError(
        generation=accepted_frame.generation,
        kind=PreviewErrorKind.MEDIA,
        code="old_error",
        message="old async error",
    )
    assert coordinator.preview.accept_frame(current_frame) is rejected.preview_state
    assert coordinator.preview.accept_error(old_error) is rejected.preview_state
    assert coordinator.preview.state.status == PreviewStatus.LOADING
    assert coordinator.preview.state.frame is None
    assert coordinator.preview.state.error is None


def test_close_invalidates_requests_and_clears_all_transient_state() -> None:
    scenario = _scenario_with_video()
    coordinator = PreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )
    before_close = coordinator.state
    closed = coordinator.close()

    assert closed.status == PreviewStatus.CLOSED
    assert closed.generation > before_close.generation
    assert not closed.is_playing
    assert closed.resolution is None
    assert closed.request is None
    assert closed.frame is None
    assert closed.error is None
    assert coordinator.close() is closed
    with pytest.raises(RuntimeError, match="closed"):
        coordinator.refresh()


def _scenario_with_video(
    *,
    at: Time = Time.zero(),
    source_start: Time = Time.zero(),
    duration: Time = Time.seconds(3),
):
    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-video",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=at,
        source_range=TimeRange(source_start, duration),
        name="Hero shot",
    )
    return scenario
