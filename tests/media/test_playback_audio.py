from __future__ import annotations

import importlib.util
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
        video_index=0,
        video_format_id=1,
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


def test_fractional_timeline_source_phase_44100_to_48000_is_rebased() -> None:
    timeline_start = Time(1, 30_000)
    source_start = Time(1, 88_200)
    request = _multistream_request(
        audio_index=3,
        audio_format_id=4,
        video_index=2,
        video_format_id=3,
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
        presentation_offset=Time(1, 4),
        linked_video_presentation_offset=Time.zero(),
        declared_sample_rate=48_000,
        binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
        linked_video_binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
        output_spec=AudioOutputSpec(44_100, 1, AudioSampleFormat.FLOAT32),
    )

    decoded = decode_audio_with_pyav(request)

    assert decoded.physical_first_presentation_time == Time(1, 4)
    assert decoded.linked_video_first_presentation_time == Time.zero()
    assert decoded.first_rebased_input_time == timeline_start - source_start
    assert decoded.window.output_start_frame == 2
    assert decoded.window.output_end_frame == 8_822
    assert len(b"".join(block.payload for block in decoded.blocks)) == 8_820 * 4


def test_adjacent_partitions_keep_output_and_source_phase_continuous() -> None:
    first = _multistream_request(
        audio_index=3,
        audio_format_id=4,
        video_index=2,
        video_format_id=3,
        source_rate=44_100,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )
    second = _multistream_request(
        audio_index=3,
        audio_format_id=4,
        video_index=2,
        video_format_id=3,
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


@pytest.mark.parametrize(
    ("binding", "expected_code"),
    [
        (None, "media_binding_missing"),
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
        video_index=0,
        video_format_id=1,
        source_rate=48_000,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )
    request = PyAVAudioDecodeRequest(
        media_path=request.media_path,
        timeline_range=request.timeline_range,
        source_range=request.source_range,
        presentation_offset=request.presentation_offset,
        linked_video_presentation_offset=request.linked_video_presentation_offset,
        declared_sample_rate=request.declared_sample_rate,
        binding=binding,
        linked_video_binding=request.linked_video_binding,
        output_spec=request.output_spec,
    )

    with pytest.raises(MediaError) as raised:
        decode_audio_with_pyav(request)

    assert raised.value.code == expected_code


def test_offline_rate_and_presentation_offset_fail_structurally() -> None:
    base = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        video_index=0,
        video_format_id=1,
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
            _replace_request(base, declared_sample_rate=44_100),
            "media_audio_sample_rate_mismatch",
        ),
        (
            _replace_request(base, presentation_offset=Time(1, 4)),
            "media_presentation_offset_mismatch",
        ),
    ):
        with pytest.raises(MediaError) as raised:
            decode_audio_with_pyav(request)
        assert raised.value.code == expected


def test_cancellation_is_not_reported_as_media_failure() -> None:
    request = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        video_index=0,
        video_format_id=1,
        source_rate=48_000,
        timeline_start=Time.zero(),
        source_start=Time.zero(),
        duration=Time(1, 10),
    )

    with pytest.raises(AudioDecodeCancelled):
        decode_audio_with_pyav(request, cancelled=lambda: True)


def test_linked_admission_calls_exact_audio_execution_once_after_validation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        video_index=0,
        video_format_id=1,
        source_rate=48_000,
        timeline_start=Time(1, 96_000),
        source_start=Time(1, 96_000),
        duration=Time(1, 96_000),
    )
    window = playback_audio_module.resolve_audio_sample_window(
        timeline_range=request.timeline_range,
        source_range=request.source_range,
        source_sample_rate=48_000,
        output_spec=request.output_spec,
    )
    calls: list[dict[str, object]] = []

    def execute_exact_audio(
        **kwargs: object,
    ) -> playback_audio_module._ExactAudioDecodeResult:
        calls.append(kwargs)
        return playback_audio_module._ExactAudioDecodeResult(
            window=window,
            phase_time_base=Time(1, 48_000).to_fraction(),
            first_rebased_input_time=None,
            blocks=(),
        )

    monkeypatch.setattr(
        playback_audio_module,
        "_decode_exact_audio_stream_with_pyav",
        execute_exact_audio,
    )

    decoded = decode_audio_with_pyav(request)

    assert len(calls) == 1
    assert set(calls[0]) == {
        "av",
        "container",
        "audio_stream",
        "audio_binding",
        "physical_first_presentation_time",
        "source_sample_rate",
        "timeline_range",
        "source_range",
        "output_spec",
        "block_target",
        "cancelled",
    }
    assert calls[0]["audio_binding"] == request.binding
    assert getattr(calls[0]["audio_stream"], "index") == 1
    assert decoded.physical_first_presentation_time == Time.zero()
    assert decoded.linked_video_first_presentation_time == Time.zero()

    mismatched = _replace_request(request, presentation_offset=Time(1, 4))
    with pytest.raises(MediaError) as raised:
        decode_audio_with_pyav(mismatched)

    assert raised.value.code == "media_presentation_offset_mismatch"
    assert len(calls) == 1


def test_zero_output_window_returns_empty_without_resampler_loop() -> None:
    request = _multistream_request(
        audio_index=1,
        audio_format_id=2,
        video_index=0,
        video_format_id=1,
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
    video_index: int,
    video_format_id: int,
    source_rate: int,
    timeline_start: Time,
    source_start: Time,
    duration: Time,
) -> PyAVAudioDecodeRequest:
    return PyAVAudioDecodeRequest(
        media_path=MEDIA_ROOT / "av_multistream.mp4",
        timeline_range=TimeRange(timeline_start, duration),
        source_range=TimeRange(source_start, duration),
        presentation_offset=Time.zero(),
        linked_video_presentation_offset=Time.zero(),
        declared_sample_rate=source_rate,
        binding=ContainerStreamBinding(
            audio_index,
            StreamKind.AUDIO,
            audio_format_id,
        ),
        linked_video_binding=ContainerStreamBinding(
            video_index,
            StreamKind.VIDEO,
            video_format_id,
        ),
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
        "presentation_offset": request.presentation_offset,
        "linked_video_presentation_offset": request.linked_video_presentation_offset,
        "declared_sample_rate": request.declared_sample_rate,
        "binding": request.binding,
        "linked_video_binding": request.linked_video_binding,
        "output_spec": request.output_spec,
        "block_target": request.block_target,
    }
    values.update(changes)
    return PyAVAudioDecodeRequest(**values)
