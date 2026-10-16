from __future__ import annotations

from tests.core.support import local_media_target

from dataclasses import FrozenInstanceError
from fractions import Fraction

import pytest

import movix.app as app
from movix.app import (
    AudioDecodeContribution,
    AudioDecodeRequest,
    AudioDeviceRunState,
    FakeAudioDecoder,
    FakeAudioDevice,
    FakePlaybackClock,
    FakeVideoDecoder,
    PCMBlock,
    PlaybackErrorKind,
    PlaybackPortFailure,
)
from movix.core import (
    ClipBlendMode,
    ClipTransform,
    ConformPolicy,
    ContainerStreamBinding,
    ProgramCanvas,
    StreamKind,
    Time,
    TimeRange,
    VideoDisplayTransform,
)
from movix.program import (
    ProgramExecutionWindowVideo,
    ProgramExecutionWindowVideoSample,
    ProgramSourceKey,
)
from movix.media import AudioOutputSpec, AudioSampleFormat
from movix.ui import PreviewLayerRequest, PreviewRequest


def test_fake_clock_advances_only_by_exact_non_negative_time() -> None:
    clock = FakePlaybackClock(Time(1, 7))

    assert clock.advance(Time(2, 7)) == Time(3, 7)
    with pytest.raises(ValueError):
        clock.advance(Time(-1, 7))


def test_av_playback_api_is_public_and_pure_values_are_immutable() -> None:
    expected = {
        "AVPreviewCoordinator",
        "AVPreviewState",
        "AudioDeviceObservation",
        "FakeAudioDevice",
        "FakePlaybackClock",
        "MonotonicPlaybackClock",
        "PCMBlock",
        "PlaybackStatus",
    }
    assert expected <= set(app.__all__)
    assert all(getattr(app, name) is not None for name in expected)

    observation = app.AudioDeviceObservation(
        device_epoch=1,
        processed_duration=Time(1, 1_000_000),
        state=AudioDeviceRunState.ACTIVE,
    )
    with pytest.raises(FrozenInstanceError):
        observation.processed_duration = Time.zero()  # type: ignore[misc]


def test_fake_device_uses_internal_frames_but_exposes_duration_observation() -> None:
    device = FakeAudioDevice(_output_spec())
    device.reset(device_epoch=1, output_start_frame=101)
    device.write(_block(epoch=1, start=101, end=301))
    device.start(device_epoch=1)

    observation = device.advance_frames(137)

    assert observation.processed_duration == Time(137, 48_000)
    assert observation.state is AudioDeviceRunState.ACTIVE
    assert not hasattr(observation, "processed_frame_count")
    assert device.processed_duration == Time(137, 48_000)

    drained = device.drain()
    assert drained.state is AudioDeviceRunState.IDLE
    assert device.queued_blocks == ()


def test_fake_device_reset_discards_old_epoch_pcm_and_requires_continuity() -> None:
    device = FakeAudioDevice(_output_spec())
    device.reset(device_epoch=1, output_start_frame=0)
    old = _block(epoch=1, start=0, end=100)
    device.write(old)

    device.reset(device_epoch=2, output_start_frame=2_000)

    assert device.queued_blocks == ()
    assert device.discarded_epochs == (1,)
    with pytest.raises(PlaybackPortFailure) as stale:
        device.write(old)
    assert stale.value.code == "playback_stale_pcm"


def test_fake_audio_decoder_emits_bounded_continuous_marker_blocks() -> None:
    decoder = FakeAudioDecoder(block_target=Time(1, 50))
    request = _audio_request()
    decoder.request(request)

    result = decoder.complete_next(marker_byte=7)

    assert result.request_id == request.request_id
    assert result.blocks[0].output_start_frame == 0
    assert result.blocks[-1].output_end_frame == 12_000
    assert all(
        left.output_end_frame == right.output_start_frame
        for left, right in zip(result.blocks, result.blocks[1:])
    )
    assert max(block.output_frame_count for block in result.blocks) == 960
    assert set(result.blocks[0].payload) == {7}
    assert decoder.retained_tasks == 0


def test_fake_decoders_cancel_or_replace_pending_work_deterministically() -> None:
    audio = FakeAudioDecoder()
    audio_request = _audio_request()
    audio.request(audio_request)
    audio.cancel(generation=audio_request.generation)

    video = FakeVideoDecoder()
    first = _video_request(generation=3, timeline_time=Time.zero())
    second = _video_request(generation=3, timeline_time=Time(1, 25))
    video.request(first)
    video.request(second)

    assert audio.retained_tasks == 0
    assert audio.cancelled_requests == (audio_request,)
    assert video.pending_request == second
    assert video.cancelled_requests == (first,)


def test_fake_ports_inject_structured_failures() -> None:
    device = FakeAudioDevice(_output_spec())
    device.fail_next(
        "reset",
        code="audio_output_open_failed",
        message="injected open failure",
    )

    with pytest.raises(PlaybackPortFailure) as raised:
        device.reset(device_epoch=1, output_start_frame=0)

    assert raised.value.kind is PlaybackErrorKind.AUDIO_DEVICE
    assert raised.value.code == "audio_output_open_failed"


def _output_spec() -> AudioOutputSpec:
    return AudioOutputSpec(48_000, 2, AudioSampleFormat.INT16)


def _block(*, epoch: int, start: int, end: int) -> PCMBlock:
    return PCMBlock(
        generation=1,
        device_epoch=epoch,
        output_start_frame=start,
        output_end_frame=end,
        payload=bytes((end - start) * 4),
    )


def _audio_request() -> AudioDecodeRequest:
    return AudioDecodeRequest(
        generation=1,
        device_epoch=2,
        request_id=3,
        timeline_id="timeline-1",
        timeline_range=TimeRange(Time.zero(), Time(1, 4)),
        output_spec=_output_spec(),
        contributions=(
            AudioDecodeContribution(
                clip_id="clip-audio",
                asset_id="asset-1",
                stream_id="audio-0",
                media_target=local_media_target("media/camera.mp4"),
                source_range=TimeRange(Time.seconds(2), Time(1, 4)),
                physical_first_presentation_time=Time.zero(),
                source_sample_rate=48_000,
                binding=ContainerStreamBinding(1, StreamKind.AUDIO, 11),
            ),
        ),
    )


def _video_request(*, generation: int, timeline_time: Time) -> PreviewRequest:
    target = local_media_target("media/camera.mp4")
    binding = ContainerStreamBinding(0, StreamKind.VIDEO, 10)
    video = ProgramExecutionWindowVideo(
        track_id="track-v1",
        clip_id="clip-video",
        element_id="element-v1",
        source=ProgramSourceKey(asset_id="asset-1", stream_id="video-0", kind=StreamKind.VIDEO),
        timeline_range=TimeRange(Time.zero(), Time.seconds(10)),
        source_range=TimeRange(Time.zero(), Time.seconds(10)),
        conform=ConformPolicy.NONE,
        frame_rate=None,
        declared_duration=Time.seconds(10),
        display_transform=VideoDisplayTransform(),
        transform=ClipTransform(),
        opacity=Fraction(1, 1),
        blend_mode=ClipBlendMode.NORMAL,
        media_target=target,
        binding=binding,
        media_revision=0,
    )
    sample = ProgramExecutionWindowVideoSample(
        video=video,
        program_time=timeline_time,
        source_time=timeline_time,
        sample_time=timeline_time,
        source_frame=None,
    )
    return PreviewRequest(
        generation=generation,
        timeline_id="timeline-1",
        timeline_time=timeline_time,
        canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        layers=(
            PreviewLayerRequest(
                track_id="track-v1",
                clip_id="clip-video",
                element_id="element-v1",
                asset_id="asset-1",
                stream_id="video-0",
                media_target=target,
                binding=binding,
                source_revision=0,
                source_time=timeline_time,
                sample_time=timeline_time,
                source_frame=None,
                display_transform=VideoDisplayTransform(),
                transform=ClipTransform(),
                opacity=Fraction(1, 1),
                blend_mode=ClipBlendMode.NORMAL,
                window_sample=sample,
                source_pixel_aspect_ratio=Fraction(1, 1),
            ),
        ),
    )
