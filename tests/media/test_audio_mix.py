"""Shared program-audio mixing determinism and real-decode coverage.

The reduced DSP must sum the complete ordered contribution set at unity gain,
never average, never select one contribution and never wrap an integer sample.
Contributions are decoded into a headroom-preserving normalized float32 domain,
summed in float64, and converted to the requested output format only once at the
end. These tests use synthetic PCM oracles, real float WAV inputs written on the
fly, and the tracked media fixtures.
"""

from __future__ import annotations

import importlib.util
from array import array
from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange
from movix.media import (
    AudioDecodeCancelled,
    AudioMixContribution,
    AudioMixRequest,
    AudioOutputSpec,
    AudioSampleFormat,
    MediaError,
    PyAVAudioDecodeRequest,
    decode_and_mix_audio,
    decode_audio_with_pyav,
    mix_pcm_payloads,
)

PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
pytestmark = pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason='PyAV is not installed; run python -m pip install -e ".[media]"',
)
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"

_INT16_STEREO = AudioOutputSpec(48_000, 2, AudioSampleFormat.INT16)
_FLOAT32_MONO = AudioOutputSpec(48_000, 1, AudioSampleFormat.FLOAT32)
_UINT8_MONO = AudioOutputSpec(48_000, 1, AudioSampleFormat.UINT8)
_TONE_BINDING = ContainerStreamBinding(1, StreamKind.AUDIO, 2)


def _float32_payload(*values: float) -> bytes:
    return array("f", values).tobytes()


def _int16_payload(*values: int) -> bytes:
    return array("h", values).tobytes()


def _int16_values(payload: bytes) -> list[int]:
    samples = array("h")
    samples.frombytes(payload)
    return list(samples)


def _float32_values(payload: bytes) -> list[float]:
    samples = array("f")
    samples.frombytes(payload)
    return list(samples)


def test_mix_pcm_payloads_sums_ordered_contributions_not_average_or_first() -> None:
    first = _float32_payload(0.5, -1.0, 0.25, -0.125)
    second = _float32_payload(0.25, -0.5, -0.125, 0.5)

    mixed = mix_pcm_payloads(
        (first, second),
        frame_count=2,
        output_spec=_INT16_STEREO,
    )

    assert _int16_values(mixed) == [24_576, -32_768, 4_096, 12_288]


def test_mix_pcm_payloads_preserves_headroom_before_final_quantization() -> None:
    above_full_scale = _float32_payload(1.5)
    negative = _float32_payload(-0.75)

    assert _float32_values(
        mix_pcm_payloads(
            (above_full_scale, negative),
            frame_count=1,
            output_spec=_FLOAT32_MONO,
        )
    ) == [0.75]
    assert _int16_values(
        mix_pcm_payloads(
            (above_full_scale, negative),
            frame_count=1,
            output_spec=AudioOutputSpec(
                48_000,
                1,
                AudioSampleFormat.INT16,
            ),
        )
    ) == [24_576]


def test_mix_pcm_payloads_inverted_contributions_cancel_after_summing() -> None:
    positive = _float32_payload(1.5, 0.6)
    negative = _float32_payload(-1.5, -0.6)

    mixed = _int16_values(
        mix_pcm_payloads(
            (positive, negative),
            frame_count=2,
            output_spec=AudioOutputSpec(
                48_000,
                1,
                AudioSampleFormat.INT16,
            ),
        )
    )

    assert mixed == [0, 0]


def test_mix_pcm_payloads_saturates_and_never_wraps_integer_samples() -> None:
    high = _float32_payload(1.5, 0.5, -1.5, -0.5)
    low = _float32_payload(1.5, -0.5, -1.5, 0.5)

    mixed = _int16_values(
        mix_pcm_payloads(
            (high, low),
            frame_count=2,
            output_spec=_INT16_STEREO,
        )
    )

    assert mixed == [32_767, 0, -32_768, 0]


def test_mix_pcm_payloads_three_contributions_are_not_duplicated() -> None:
    payloads = (
        _float32_payload(0.1, 0.2),
        _float32_payload(0.2, 0.3),
        _float32_payload(0.3, 0.4),
    )

    mixed = _int16_values(
        mix_pcm_payloads(payloads, frame_count=1, output_spec=_INT16_STEREO)
    )

    assert mixed == [19_661, 29_491]


def test_mix_pcm_payloads_zero_contributions_is_canonical_silence() -> None:
    mixed = mix_pcm_payloads((), frame_count=3, output_spec=_INT16_STEREO)
    assert len(mixed) == 3 * 4
    assert set(mixed) <= {0}


def test_mix_pcm_payloads_single_contribution_is_quantized_once() -> None:
    payload = _float32_payload(-0.5, 0.25, 1.0, -1.5)
    mixed = _int16_values(
        mix_pcm_payloads(
            (payload,),
            frame_count=2,
            output_spec=_INT16_STEREO,
        )
    )
    assert mixed == [-16_384, 8_192, 32_767, -32_768]


def test_mix_pcm_payloads_float32_clamps_to_full_scale() -> None:
    first = _float32_payload(0.5, -0.75, 0.9)
    second = _float32_payload(0.25, -0.5, 0.5)
    mixed = _float32_values(
        mix_pcm_payloads(
            (first, second),
            frame_count=3,
            output_spec=_FLOAT32_MONO,
        )
    )
    assert [round(value, 6) for value in mixed] == [0.75, -1.0, 1.0]


def test_mix_pcm_payloads_uint8_keeps_unsigned_center() -> None:
    first = _float32_payload(0.5625, 0.0, -1.0)
    second = _float32_payload(0.5625, 0.5625, -1.0)
    mixed = mix_pcm_payloads(
        (first, second),
        frame_count=3,
        output_spec=_UINT8_MONO,
    )
    assert list(mixed) == [255, 200, 0]


def test_mix_pcm_payloads_rejects_payload_length_mismatch() -> None:
    with pytest.raises(MediaError) as raised:
        mix_pcm_payloads(
            (b"\x00" * 4,),
            frame_count=2,
            output_spec=_INT16_STEREO,
        )
    assert raised.value.code == "media_audio_mix_invalid"


def test_decode_and_mix_audio_matches_sum_of_exact_contributions() -> None:
    timeline_range = TimeRange(Time.zero(), Time(1, 2))
    first = _tone_contribution(Time.zero(), Time(1, 2))
    second = _tone_contribution(Time.seconds(1), Time(1, 2))

    mixed = decode_and_mix_audio(
        AudioMixRequest(timeline_range, _INT16_STEREO, (first, second))
    )

    first_segment = _decode_contribution(first, timeline_range)
    second_segment = _decode_contribution(second, timeline_range)
    expected = mix_pcm_payloads(
        (_payload(first_segment), _payload(second_segment)),
        frame_count=mixed.frame_count,
        output_spec=_INT16_STEREO,
    )

    assert mixed.payload == expected
    assert mixed.payload != _payload(first_segment)
    assert mixed.payload != _payload(second_segment)


def test_decode_and_mix_audio_preserves_above_full_scale_headroom(
    tmp_path: Path,
) -> None:
    positive = _write_float_wav(tmp_path / "positive.wav", 1.5)
    negative = _write_float_wav(tmp_path / "negative.wav", -0.75)
    timeline_range = TimeRange(Time.zero(), Time(1, 10))
    contributions = (
        AudioMixContribution(
            positive,
            timeline_range,
            ContainerStreamBinding(0, StreamKind.AUDIO, None),
            Time.zero(),
            48_000,
        ),
        AudioMixContribution(
            negative,
            timeline_range,
            ContainerStreamBinding(0, StreamKind.AUDIO, None),
            Time.zero(),
            48_000,
        ),
    )

    mixed = decode_and_mix_audio(
        AudioMixRequest(timeline_range, _FLOAT32_MONO, contributions)
    )
    samples = _float32_values(mixed.payload)

    assert samples[:8] == pytest.approx([0.75] * 8, abs=1e-6)
    assert samples[-8:] == pytest.approx([0.75] * 8, abs=1e-6)


def test_decode_and_mix_audio_three_contributions_use_one_exact_grid() -> None:
    timeline_range = TimeRange(Time.zero(), Time(1, 4))
    contributions = (
        _tone_contribution(Time.zero(), Time(1, 4)),
        _tone_contribution(Time.seconds(1), Time(1, 4)),
        _tone_contribution(Time.seconds(2), Time(1, 4)),
    )

    mixed = decode_and_mix_audio(
        AudioMixRequest(timeline_range, _INT16_STEREO, contributions)
    )

    payloads = tuple(
        _payload(_decode_contribution(contribution, timeline_range))
        for contribution in contributions
    )
    assert mixed.payload == mix_pcm_payloads(
        payloads,
        frame_count=mixed.frame_count,
        output_spec=_INT16_STEREO,
    )


def test_decode_and_mix_audio_is_independent_of_block_partitioning() -> None:
    timeline_range = TimeRange(Time.zero(), Time(1, 2))
    contribution = _tone_contribution(Time.zero(), Time(1, 2))

    coarse = decode_and_mix_audio(
        AudioMixRequest(
            timeline_range,
            _INT16_STEREO,
            (contribution,),
            block_target=Time(1, 50),
        )
    )
    fine = decode_and_mix_audio(
        AudioMixRequest(
            timeline_range,
            _INT16_STEREO,
            (contribution,),
            block_target=Time(1, 500),
        )
    )

    assert coarse.payload == fine.payload
    assert coarse.frame_count == fine.frame_count
    assert fine.blocks[-1].output_end_frame == coarse.blocks[-1].output_end_frame
    assert len(fine.blocks) > len(coarse.blocks)


def test_decode_and_mix_audio_subranges_match_the_continuous_mix_slice() -> None:
    contribution = _tone_contribution(Time.zero(), Time.seconds(1))
    continuous = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), Time.seconds(1)),
            _INT16_STEREO,
            (contribution,),
        )
    )
    left = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), Time(1, 2)),
            _INT16_STEREO,
            (_tone_contribution(Time.zero(), Time(1, 2)),),
        )
    )
    right = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time(1, 2), Time(1, 2)),
            _INT16_STEREO,
            (_tone_contribution(Time(1, 2), Time(1, 2)),),
        )
    )

    assert left.payload + right.payload == continuous.payload


def test_decode_and_mix_audio_zero_contributions_is_canonical_silence() -> None:
    mixed = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), Time(1, 10)),
            _INT16_STEREO,
            (),
        )
    )
    assert mixed.frame_count == 4_800
    assert set(mixed.payload) <= {0}


def test_decode_and_mix_audio_rejects_mismatched_contribution_duration() -> None:
    with pytest.raises(MediaError) as raised:
        AudioMixRequest(
            TimeRange(Time.zero(), Time(1, 2)),
            _INT16_STEREO,
            (_tone_contribution(Time.zero(), Time(1, 4)),),
        )
    assert raised.value.code == "media_audio_mix_invalid"


def test_decode_and_mix_audio_fails_the_whole_chunk_when_a_contribution_fails() -> None:
    timeline_range = TimeRange(Time.zero(), Time(1, 2))
    good = _tone_contribution(Time.zero(), Time(1, 2))
    missing = AudioMixContribution(
        MEDIA_ROOT / "missing-audio-contribution.mp4",
        TimeRange(Time.zero(), Time(1, 2)),
        _TONE_BINDING,
        Time.zero(),
        48_000,
    )

    with pytest.raises(MediaError) as raised:
        decode_and_mix_audio(
            AudioMixRequest(timeline_range, _INT16_STEREO, (good, missing))
        )

    assert raised.value.code == "media_file_missing"


def test_decode_and_mix_audio_cancellation_is_not_a_media_failure() -> None:
    request = AudioMixRequest(
        TimeRange(Time.zero(), Time(1, 2)),
        _INT16_STEREO,
        (_tone_contribution(Time.zero(), Time(1, 2)),),
    )
    with pytest.raises(AudioDecodeCancelled):
        decode_and_mix_audio(request, cancelled=lambda: True)


def test_decode_and_mix_audio_resamples_different_source_rates_consistently() -> None:
    binding = ContainerStreamBinding(3, StreamKind.AUDIO, 4)
    timeline_range = TimeRange(Time.zero(), Time(1, 10))
    first = AudioMixContribution(
        MEDIA_ROOT / "av_multistream.mp4",
        TimeRange(Time.zero(), Time(1, 10)),
        binding,
        Time.zero(),
        44_100,
    )
    second = AudioMixContribution(
        MEDIA_ROOT / "av_multistream.mp4",
        TimeRange(Time(1, 20), Time(1, 10)),
        binding,
        Time.zero(),
        44_100,
    )

    mixed = decode_and_mix_audio(
        AudioMixRequest(timeline_range, _INT16_STEREO, (first, second))
    )

    payloads = tuple(
        _payload(_decode_contribution(contribution, timeline_range))
        for contribution in (first, second)
    )
    assert mixed.payload == mix_pcm_payloads(
        payloads,
        frame_count=mixed.frame_count,
        output_spec=_INT16_STEREO,
    )


def test_decode_and_mix_audio_is_repeatable_for_one_frozen_input() -> None:
    timeline_range = TimeRange(Time.zero(), Time(1, 2))
    contributions = (
        _tone_contribution(Time.zero(), Time(1, 2)),
        _tone_contribution(Time.seconds(1), Time(1, 2)),
    )
    request = AudioMixRequest(timeline_range, _INT16_STEREO, contributions)

    first = decode_and_mix_audio(request)
    second = decode_and_mix_audio(request)

    assert first.payload == second.payload


def _write_float_wav(path: Path, value: float) -> Path:
    import av

    path.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(path), mode="w", format="wav") as container:
        stream = container.add_stream("pcm_f32le", rate=48_000)
        stream.layout = "mono"
        samples = 4_800
        frame = av.AudioFrame(format="flt", layout="mono", samples=samples)
        frame.planes[0].update(array("f", [value] * samples).tobytes())
        frame.sample_rate = 48_000
        frame.time_base = Fraction(1, 48_000)
        frame.pts = 0
        for packet in stream.encode(frame):
            container.mux(packet)
        for packet in stream.encode(None):
            container.mux(packet)
    return path


def _tone_contribution(source_start: Time, duration: Time) -> AudioMixContribution:
    return AudioMixContribution(
        MEDIA_ROOT / "av_sync_preview.mp4",
        TimeRange(source_start, duration),
        _TONE_BINDING,
        Time.zero(),
        48_000,
    )


def _decode_contribution(
    contribution: AudioMixContribution,
    timeline_range: TimeRange,
):
    return decode_audio_with_pyav(
        PyAVAudioDecodeRequest(
            media_path=contribution.media_path,
            timeline_range=timeline_range,
            source_range=contribution.source_range,
            binding=contribution.binding,
            physical_first_presentation_time=(
                contribution.physical_first_presentation_time
            ),
            source_sample_rate=contribution.source_sample_rate,
            output_spec=AudioOutputSpec(
                48_000,
                2,
                AudioSampleFormat.FLOAT32,
            ),
            block_target=Time(1, 50),
        )
    )


def _payload(segment) -> bytes:
    return b"".join(block.payload for block in segment.blocks)
