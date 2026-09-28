from __future__ import annotations

import importlib.util
import struct
from pathlib import Path

import pytest

import movix.media.playback_audio as playback_audio_module
from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange
from movix.media import (
    AudioDecodeCancelled,
    AudioOutputSpec,
    AudioSampleFormat,
    MediaError,
    PyAVAudioDecodeRequest,
    decode_audio_with_pyav,
)


PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
pytestmark = pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def test_real_decode_uses_absolute_grid_and_bounded_contiguous_blocks() -> None:
    request = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        source_rate=48_000,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 4),
    )

    decoded = decode_audio_with_pyav(request)

    assert decoded.window.output_start_frame == 0
    assert decoded.window.output_end_frame == 12_000
    assert decoded.first_rebased_input_time == Time.zero()
    assert decoded.phase_time_base == Time(1, 48_000).to_fraction()
    assert decoded.blocks[0].output_start_frame == 0
    assert decoded.blocks[-1].output_end_frame == 12_000
    assert all(
        left.output_end_frame == right.output_start_frame
        for left, right in zip(decoded.blocks, decoded.blocks[1:])
    )
    assert all(block.output_frame_count <= 960 for block in decoded.blocks)
    assert sum(len(block.payload) for block in decoded.blocks) == 12_000 * 4


def test_real_decode_quantizes_samples_to_the_requested_format() -> None:
    """Integer targets must be the quantization of the float32 decode.

    Regression for a decoder that resampled to float32 but sliced the integer
    target's byte count, silently emitting float32 bytes labeled as int16.
    """

    base = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        source_rate=48_000,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )
    float_segment = decode_audio_with_pyav(
        _replace_request(
            base,
            output_spec=AudioOutputSpec(
                48_000,
                2,
                AudioSampleFormat.FLOAT32,
            ),
        )
    )
    float_payload = b"".join(block.payload for block in float_segment.blocks)
    samples = struct.unpack(f"<{len(float_payload) // 4}f", float_payload)
    assert any(value != 0.0 for value in samples)

    def round_half_away(value: float) -> int:
        return int(value + 0.5) if value >= 0 else int(value - 0.5)

    int16 = decode_audio_with_pyav(
        _replace_request(
            base,
            output_spec=AudioOutputSpec(48_000, 2, AudioSampleFormat.INT16),
        )
    )
    expected_int16 = b"".join(
        struct.pack(
            "<h",
            max(-32_768, min(32_767, round_half_away(value * 32_768.0))),
        )
        for value in samples
    )
    assert b"".join(block.payload for block in int16.blocks) == expected_int16

    int32 = decode_audio_with_pyav(
        _replace_request(
            base,
            output_spec=AudioOutputSpec(48_000, 2, AudioSampleFormat.INT32),
        )
    )
    expected_int32 = b"".join(
        struct.pack(
            "<i",
            max(
                -2_147_483_648,
                min(
                    2_147_483_647,
                    round_half_away(value * 2_147_483_648.0),
                ),
            ),
        )
        for value in samples
    )
    assert b"".join(block.payload for block in int32.blocks) == expected_int32

    uint8 = decode_audio_with_pyav(
        _replace_request(
            base,
            output_spec=AudioOutputSpec(48_000, 2, AudioSampleFormat.UINT8),
        )
    )
    expected_uint8 = bytes(
        max(0, min(255, round_half_away(value * 128.0) + 128))
        for value in samples
    )
    assert b"".join(block.payload for block in uint8.blocks) == expected_uint8


def test_fractional_timeline_source_phase_44100_to_48000_is_rebased() -> None:
    timeline_start = Time(1, 30_000)
    source_start = Time(1, 88_200)
    request = _multistream_request(
        audio_index=3,
        audio_format_id=4,
        source_rate=44_100,
        timeline_start=timeline_start,
        source_start=source_start,
        duration=Time(1, 5),
    )

    decoded = decode_audio_with_pyav(request)

    assert decoded.window.output_start_frame == 2
    assert decoded.window.output_end_frame == 9_602
    assert decoded.first_rebased_input_time == timeline_start - source_start
    assert decoded.phase_time_base == Time(1, 35_280_000).to_fraction()
    for output_frame in (2, 3, 9_601):
        assert decoded.window.source_time_for_output_frame(output_frame) == (
            source_start
            + (
                Time(output_frame, 48_000)
                - timeline_start
            )
        )


def test_nonzero_physical_first_pts_and_48000_to_44100_phase() -> None:
    timeline_start = Time(1, 30_000)
    source_start = Time(1, 88_200)
    request = PyAVAudioDecodeRequest(
        media_path=MEDIA_ROOT / "av_cfr_offset.mp4",
        timeline_range=TimeRange(timeline_start, Time(1, 5)),
        source_range=TimeRange(source_start, Time(1, 5)),
        binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
        physical_first_presentation_time=Time(1, 4),
        source_sample_rate=48_000,
        output_spec=AudioOutputSpec(44_100, 1, AudioSampleFormat.FLOAT32),
    )

    decoded = decode_audio_with_pyav(request)

    assert decoded.physical_first_presentation_time == Time(1, 4)
    assert decoded.first_rebased_input_time == timeline_start - source_start
    assert decoded.window.output_start_frame == 2
    assert decoded.window.output_end_frame == 8_822
    assert len(b"".join(block.payload for block in decoded.blocks)) == 8_820 * 4


def test_adjacent_partitions_keep_output_and_source_phase_continuous() -> None:
    first = _multistream_request(
        audio_index=3,
        audio_format_id=4,
        source_rate=44_100,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )
    second = _multistream_request(
        audio_index=3,
        audio_format_id=4,
        source_rate=44_100,
        timeline_start=Time(1, 10),
        source_start=Time(1, 10),
        duration=Time(1, 10),
    )

    decoded_first = decode_audio_with_pyav(first)
    decoded_second = decode_audio_with_pyav(second)

    assert (
        decoded_first.window.output_end_frame
        == decoded_second.window.output_start_frame
    )
    boundary = decoded_second.window.output_start_frame
    assert decoded_second.window.source_time_for_output_frame(boundary) == Time(1, 10)
    assert (
        decoded_first.blocks[-1].output_end_frame
        == decoded_second.blocks[0].output_start_frame
    )


def test_consecutive_decodes_reuse_one_bounded_native_session() -> None:
    """Continuous playback must not re-open the same container per chunk.

    The Preview worker owns one long-lived ``NativeAudioMixer``; consecutive
    segments of the same source reuse the open demuxer so the one-time
    container parse (and its benign metadata warnings) is not repeated, and
    the number of live file handles stays bounded.
    """

    from movix.media._native import load_native_module

    module = load_native_module()
    mixer = module.NativeAudioMixer()
    first = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        source_rate=48_000,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )
    second = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        source_rate=48_000,
        timeline_start=Time(1, 10),
        source_start=Time(1, 10),
        duration=Time(1, 10),
    )

    first_decoded = decode_audio_with_pyav(first, mixer=mixer)
    second_decoded = decode_audio_with_pyav(second, mixer=mixer)

    assert mixer.sessions_opened == 1
    assert mixer.retained_sessions == 1
    # Reuse must not change the decoded samples: a fresh decoder is created
    # per decode and the seek/flush/phase path is identical.
    assert first_decoded.window.output_frame_count == 4_800
    assert second_decoded.window.output_frame_count == 4_800
    mixer.close()
    assert mixer.retained_sessions == 0
    # A different binding for the same file is a different session.
    other = _multistream_request(
        audio_index=3,
        audio_format_id=4,
        source_rate=44_100,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )
    decode_audio_with_pyav(other, mixer=mixer)
    assert mixer.sessions_opened == 2


@pytest.mark.parametrize(
    ("binding", "expected_code"),
    [
        (
            ContainerStreamBinding(3, StreamKind.AUDIO, 999),
            "media_binding_id_mismatch",
        ),
        (
            ContainerStreamBinding(2, StreamKind.AUDIO, 3),
            "media_binding_kind_mismatch",
        ),
    ],
)
def test_binding_failure_never_falls_back(binding, expected_code: str) -> None:
    request = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        source_rate=48_000,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )
    request = PyAVAudioDecodeRequest(
        media_path=request.media_path,
        timeline_range=request.timeline_range,
        source_range=request.source_range,
        binding=binding,
        physical_first_presentation_time=request.physical_first_presentation_time,
        source_sample_rate=request.source_sample_rate,
        output_spec=request.output_spec,
    )

    with pytest.raises(MediaError) as raised:
        decode_audio_with_pyav(request)

    assert raised.value.code == expected_code


def test_offline_rate_and_approved_first_pts_fail_structurally() -> None:
    base = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        source_rate=48_000,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )

    for request, expected in (
        (
            _replace_request(base, media_path=MEDIA_ROOT / "offline-audio.mp4"),
            "media_file_missing",
        ),
        (
            _replace_request(base, source_sample_rate=44_100),
            "media_audio_sample_rate_mismatch",
        ),
        (
            _replace_request(base, physical_first_presentation_time=Time(1, 4)),
            "media_audio_timing_unavailable",
        ),
    ):
        with pytest.raises(MediaError) as raised:
            decode_audio_with_pyav(request)
        assert raised.value.code == expected


def test_cancellation_is_not_reported_as_media_failure() -> None:
    request = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        source_rate=48_000,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )

    with pytest.raises(AudioDecodeCancelled):
        decode_audio_with_pyav(request, cancelled=lambda: True)


def test_native_decode_segment_is_called_once_with_the_exact_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        source_rate=48_000,
        timeline_start=Time(1, 96_000),
        source_start=Time(1, 96_000),
        duration=Time(1, 96_000),
    )
    calls: list[object] = []

    class _FakeContribution:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

    class _FakeDemand:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = kwargs

    class _FakeSegmentResult:
        output_start_frame = 0
        output_end_frame = 0
        phase_time_base_num = 1
        phase_time_base_den = 48_000
        first_rebased_input_time_num = None
        first_rebased_input_time_den = None
        blocks: tuple[object, ...] = ()

    class _FakeMixer:
        def decode_segment(self, demand: object, cancelled: object = None) -> object:
            calls.append(demand)
            return _FakeSegmentResult()

    class _FakeNativeModule:
        NativeAudioContribution = _FakeContribution
        NativeAudioDemand = _FakeDemand

        def NativeAudioMixer(self) -> _FakeMixer:
            return _FakeMixer()

    monkeypatch.setattr(
        playback_audio_module,
        "load_native_module",
        lambda: _FakeNativeModule(),
    )

    decoded = decode_audio_with_pyav(request)

    assert len(calls) == 1
    demand = calls[0]
    assert demand.kwargs["timeline_start_num"] == 1
    assert demand.kwargs["timeline_start_den"] == 96_000
    assert demand.kwargs["timeline_duration_num"] == 1
    assert demand.kwargs["timeline_duration_den"] == 96_000
    assert demand.kwargs["output_sample_rate"] == 48_000
    assert demand.kwargs["output_channel_count"] == 2
    assert demand.kwargs["output_sample_format"] == "int16"
    contribution = demand.kwargs["contributions"][0]
    assert contribution.kwargs["container_stream_index"] == 1
    assert contribution.kwargs["format_stream_id"] == 2
    assert contribution.kwargs["binding_kind"] == "audio"
    assert decoded.physical_first_presentation_time == Time.zero()

def test_zero_output_window_returns_empty_without_resampler_loop() -> None:
    request = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        source_rate=48_000,
        timeline_start=Time(1, 96_000),
        source_start=Time(1, 96_000),
        duration=Time(1, 96_000),
    )

    decoded = decode_audio_with_pyav(request)

    assert decoded.window.output_frame_count == 0
    assert decoded.blocks == ()
    assert decoded.first_rebased_input_time is None


def _multistream_request(
    *,
    audio_index: int,
    audio_format_id: int,
    source_rate: int,
    timeline_start: Time,
    source_start: Time,
    duration: Time,
) -> PyAVAudioDecodeRequest:
    return PyAVAudioDecodeRequest(
        media_path=MEDIA_ROOT / "av_multistream.mp4",
        timeline_range=TimeRange(timeline_start, duration),
        source_range=TimeRange(source_start, duration),
        binding=ContainerStreamBinding(
            audio_index,
            StreamKind.AUDIO,
            audio_format_id,
        ),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=source_rate,
        output_spec=AudioOutputSpec(48_000, 2, AudioSampleFormat.INT16),
    )


def _replace_request(
    request: PyAVAudioDecodeRequest,
    **changes,
) -> PyAVAudioDecodeRequest:
    values = {
        "media_path": request.media_path,
        "timeline_range": request.timeline_range,
        "source_range": request.source_range,
        "binding": request.binding,
        "physical_first_presentation_time": request.physical_first_presentation_time,
        "source_sample_rate": request.source_sample_rate,
        "output_spec": request.output_spec,
        "block_target": request.block_target,
    }
    values.update(changes)
    return PyAVAudioDecodeRequest(**values)
