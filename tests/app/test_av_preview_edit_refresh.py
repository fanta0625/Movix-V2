from __future__ import annotations

from movix.app import (
    AVPreviewCoordinator,
    FakeAudioDecoder,
    FakeAudioDevice,
    FakePlaybackClock,
    FakeVideoDecoder,
    PlaybackStatus,
    TimelineEditCoordinator,
)
from movix.core import ErrorCode, Time, TimeRange
from movix.ui import MoveClipIntent

from tests.core.support import make_linked_av_scenario


def test_rejected_edit_refreshes_av_generation_and_resets_old_pcm_atomically() -> None:
    scenario = make_linked_av_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=Time.seconds(2),
    )
    scenario.editor.insert_media_clip(
        track_id=scenario.video_track.id,
        clip_id="clip-blocker",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(8), Time.seconds(2)),
    )
    av, device, audio_decoder, video_decoder = _make_av(scenario)
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
        av_preview=av,
    )
    av.play()
    av.accept_video_frame(video_decoder.complete_next())
    stale_pcm = audio_decoder.complete_next()
    old_generation = av.state.generation
    old_epoch = av.state.device_epoch
    before_project = scenario.project.to_dict()
    before_cursor = coordinator._session.history.cursor  # type: ignore[attr-defined]
    before_saved_cursor = coordinator._session.history.saved_cursor  # type: ignore[attr-defined]
    before_dirty = coordinator.is_dirty

    result = coordinator.apply_move_intent(
        MoveClipIntent(scenario.pair.video.id, Time.seconds(4))
    )

    assert not result.accepted
    assert result.error is not None
    assert result.error.code is ErrorCode.CLIP_OVERLAP
    assert result.av_preview_state is not None
    assert result.av_preview_state.generation == old_generation + 1
    assert result.av_preview_state.device_epoch == old_epoch + 1
    assert result.av_preview_state.requested_playing
    assert result.av_preview_state.playback_status is PlaybackStatus.BUFFERING
    assert result.preview_state.playhead == result.av_preview_state.video_time
    assert result.preview_state.is_playing
    assert coordinator.preview.state.playhead == result.av_preview_state.video_time
    assert not coordinator.preview.state.is_playing
    assert scenario.project.to_dict() == before_project
    assert coordinator._session.history.cursor == before_cursor  # type: ignore[attr-defined]
    assert coordinator._session.history.saved_cursor == before_saved_cursor  # type: ignore[attr-defined]
    assert coordinator.is_dirty == before_dirty
    assert old_epoch in device.discarded_epochs
    assert av.accept_pcm_buffered(stale_pcm) is result.av_preview_state
    assert device.queued_blocks == ()


def test_edit_undo_redo_each_refresh_new_av_generation() -> None:
    scenario = make_linked_av_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
        duration=Time.seconds(2),
    )
    av, _, _, _ = _make_av(scenario)
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
        av_preview=av,
    )
    initial_generation = av.state.generation

    moved = coordinator.apply_move_intent(
        MoveClipIntent(scenario.pair.video.id, Time.seconds(1))
    )
    undone = coordinator.undo()
    redone = coordinator.redo()

    assert moved.accepted and moved.av_preview_state is not None
    assert undone.accepted and undone.av_preview_state is not None
    assert redone.accepted and redone.av_preview_state is not None
    assert (
        initial_generation
        < moved.av_preview_state.generation
        < undone.av_preview_state.generation
        < redone.av_preview_state.generation
    )
    assert coordinator.is_dirty


def test_playback_device_failure_does_not_change_history_or_dirty_state() -> None:
    scenario = make_linked_av_scenario(
        source_rate=None,
        video_bound=True,
        audio_bound=True,
    )
    av, device, audio_decoder, video_decoder = _make_av(scenario)
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
        av_preview=av,
    )
    before_project = scenario.project.to_dict()
    before_cursor = coordinator._session.history.cursor  # type: ignore[attr-defined]
    before_saved_cursor = coordinator._session.history.saved_cursor  # type: ignore[attr-defined]

    av.play()
    av.accept_video_frame(video_decoder.complete_next())
    device.fail_next(
        "write",
        code="audio_output_io_failed",
        message="injected failure",
    )
    failed = av.accept_pcm_buffered(audio_decoder.complete_next())

    assert failed.playback_status is PlaybackStatus.ERROR
    assert scenario.project.to_dict() == before_project
    assert coordinator._session.history.cursor == before_cursor  # type: ignore[attr-defined]
    assert coordinator._session.history.saved_cursor == before_saved_cursor  # type: ignore[attr-defined]
    assert not coordinator.is_dirty
    assert not coordinator.can_undo
    assert not coordinator.can_redo


def test_legacy_only_timeline_coordinator_does_not_create_hidden_av_transport() -> None:
    scenario = make_linked_av_scenario(source_rate=None)
    coordinator = TimelineEditCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
    )

    assert coordinator.av_preview is None
    result = coordinator.apply_move_intent(
        MoveClipIntent(scenario.pair.video.id, Time.seconds(1))
    )
    assert result.av_preview_state is None


def _make_av(scenario):
    device = FakeAudioDevice()
    audio_decoder = FakeAudioDecoder()
    video_decoder = FakeVideoDecoder()
    av = AVPreviewCoordinator(
        project=scenario.project,
        timeline_id=scenario.timeline.id,
        clock=FakePlaybackClock(),
        audio_device=device,
        audio_decoder=audio_decoder,
        video_decoder=video_decoder,
    )
    return av, device, audio_decoder, video_decoder
