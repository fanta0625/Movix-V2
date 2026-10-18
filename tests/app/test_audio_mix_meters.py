"""Meter acceptance follows consumed audio, never worker decode-ahead."""

from dataclasses import replace

from movix.app import PlaybackStatus
from movix.core import Time
from tests.app.test_av_preview_coordinator import _linked_harness


def test_meter_uses_consumed_frame_and_rejects_old_generation() -> None:
    harness = _linked_harness()
    coordinator = harness.coordinator
    coordinator.play()
    coordinator.accept_video_frame(harness.video_decoder.complete_next())
    result = harness.audio_decoder.complete_next()
    blocks = tuple(replace(
        block, meter_peaks=(("", (0.25 + index, 0.5)),),
    ) for index, block in enumerate(result.blocks))
    result = replace(result, blocks=blocks)
    coordinator.accept_pcm_buffered(result)
    assert coordinator.state.audio_meter_peaks == ()
    observed = coordinator.accept_audio_device_observation(
        harness.device.advance_frames(1),
    )
    assert observed.playback_status is PlaybackStatus.PLAYING
    assert observed.audio_meter_peaks == (("", (0.25, 0.5)),)
    if len(blocks) > 1:
        observed = coordinator.accept_audio_device_observation(
            harness.device.advance_frames(blocks[1].output_start_frame),
        )
        assert observed.audio_meter_peaks == (("", (1.25, 0.5)),)
    coordinator.seek(Time(1, 2))
    assert coordinator.state.audio_meter_peaks == ()
    frozen = coordinator.state
    coordinator.accept_pcm_buffered(result)
    assert coordinator.state == frozen
