"""Native constant-speed audio time-stretch tests (``TE-UC-001``).

Owner: ``tests.media``. The stretch runs in the single shared Rust DSP owner
behind Preview and Export, so these tests use the real audio fixture (a 1 kHz
tone burst every second), the real exact-Stream decode path and the real
``NativeAudioMixer`` bridge. They assert the observable product policy: the
Program length follows the speed, the tone keeps its pitch, and an unsupported
window is a typed failure instead of a silent fallback.
"""

from __future__ import annotations

import math
from array import array
from fractions import Fraction
from pathlib import Path

import pytest

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange
from movix.media import (
    AudioOutputSpec,
    AudioSampleFormat,
    PyAVAudioDecodeRequest,
    decode_audio_with_pyav,
)

MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
TONE_MEDIA = MEDIA_ROOT / "av_sync_preview.mp4"
TONE_BINDING = ContainerStreamBinding(1, StreamKind.AUDIO, 2)

_SAMPLE_RATE = 48_000
_OUTPUT = AudioOutputSpec(_SAMPLE_RATE, 1, AudioSampleFormat.FLOAT32)


def _rows(value: str | int) -> Time:
    return Time(Fraction(value) * _SAMPLE_RATE, _SAMPLE_RATE) if isinstance(
        value, str
    ) else Time(value, _SAMPLE_RATE)


def _decode(
    *,
    timeline_start: Time,
    timeline_duration: Time,
    source_start: Time,
    speed: Fraction,
):
    source_duration = Time.seconds(
        timeline_duration.to_fraction() * speed
    )
    return decode_audio_with_pyav(
        PyAVAudioDecodeRequest(
            media_path=TONE_MEDIA,
            timeline_range=TimeRange(timeline_start, timeline_duration),
            source_range=TimeRange(source_start, source_duration),
            binding=TONE_BINDING,
            physical_first_presentation_time=Time.zero(),
            source_sample_rate=_SAMPLE_RATE,
            output_spec=_OUTPUT,
            block_target=Time(1, 50),
            speed=speed,
        )
    )


def _samples(segment) -> list[float]:
    payload = b"".join(block.payload for block in segment.blocks)
    values = array("f")
    values.frombytes(payload)
    return list(values)


def _tone_energy(values: list[float], frequency: float) -> float:
    """Goertzel magnitude of one exact frequency over the given samples."""

    coefficient = 2.0 * math.cos(2.0 * math.pi * frequency / _SAMPLE_RATE)
    s1 = 0.0
    s2 = 0.0
    for value in values:
        s0 = value + coefficient * s1 - s2
        s2 = s1
        s1 = s0
    return math.hypot(s1 - s2 * math.cos(2 * math.pi * frequency / _SAMPLE_RATE),
                      s2 * math.sin(2 * math.pi * frequency / _SAMPLE_RATE))


def _dominant(values: list[float]) -> float:
    candidates = (250.0, 500.0, 1_000.0, 2_000.0, 4_000.0)
    return max(candidates, key=lambda value: _tone_energy(values, value))


def test_double_speed_halves_the_program_length_and_keeps_the_pitch() -> None:
    # Source second 1 carries the 1 kHz burst in its first 40 ms.
    one_x = _decode(
        timeline_start=Time(0, _SAMPLE_RATE),
        timeline_duration=Time(48_000, _SAMPLE_RATE),
        source_start=Time(48_000, _SAMPLE_RATE),
        speed=Fraction(1),
    )
    two_x = _decode(
        timeline_start=Time(0, _SAMPLE_RATE),
        timeline_duration=Time(24_000, _SAMPLE_RATE),
        source_start=Time(48_000, _SAMPLE_RATE),
        speed=Fraction(2),
    )

    assert one_x.window.output_frame_count == 48_000
    assert two_x.window.output_frame_count == 24_000
    assert one_x.window.speed == 1
    assert two_x.window.speed == 2

    reference = _samples(one_x)
    stretched = _samples(two_x)
    # The burst itself is compressed by two, so its samples must still be a
    # 1 kHz tone: a plain resample to half the rate would double the pitch.
    assert _dominant(reference[100:1_100]) == 1_000.0
    assert _dominant(stretched[100:600]) == 1_000.0
    assert _tone_energy(stretched[100:600], 2_000.0) < _tone_energy(
        stretched[100:600], 1_000.0
    )


def test_half_speed_doubles_the_program_length_with_the_same_pitch() -> None:
    half = _decode(
        timeline_start=Time(0, _SAMPLE_RATE),
        timeline_duration=Time(96_000, _SAMPLE_RATE),
        source_start=Time(48_000, _SAMPLE_RATE),
        speed=Fraction(1, 2),
    )

    assert half.window.output_frame_count == 96_000
    assert half.window.speed == Fraction(1, 2)
    values = _samples(half)
    assert _dominant(values[100:700]) == 1_000.0


def test_stretch_keeps_the_block_grid_contiguous() -> None:
    segment = _decode(
        timeline_start=Time(0, _SAMPLE_RATE),
        timeline_duration=Time(48_000, _SAMPLE_RATE),
        source_start=Time(48_000, _SAMPLE_RATE),
        speed=Fraction(3, 2),
    )

    cursor = segment.window.output_start_frame
    for block in segment.blocks:
        assert block.output_start_frame == cursor
        cursor = block.output_end_frame
    assert cursor == segment.window.output_end_frame


def test_stretch_rejects_an_unsupported_speed_ratio() -> None:
    with pytest.raises(Exception) as error:
        PyAVAudioDecodeRequest(
            media_path=TONE_MEDIA,
            timeline_range=TimeRange(
                Time(0, _SAMPLE_RATE), Time(48_000, _SAMPLE_RATE)
            ),
            source_range=TimeRange(
                Time(48_000, _SAMPLE_RATE), Time(48_000, _SAMPLE_RATE)
            ),
            binding=TONE_BINDING,
            physical_first_presentation_time=Time.zero(),
            source_sample_rate=_SAMPLE_RATE,
            output_spec=_OUTPUT,
            speed=Fraction(0, 1),
        )

    assert "speed" in str(error.value)


def test_adjacent_windows_join_without_a_gap() -> None:
    """Two demand windows of one contribution share the grain lattice."""

    first = _decode(
        timeline_start=Time(0, _SAMPLE_RATE),
        timeline_duration=Time(300, _SAMPLE_RATE),
        source_start=Time(48_000, _SAMPLE_RATE),
        speed=Fraction(2),
    )
    second = _decode(
        timeline_start=Time(300, _SAMPLE_RATE),
        timeline_duration=Time(300, _SAMPLE_RATE),
        source_start=Time(48_600, _SAMPLE_RATE),
        speed=Fraction(2),
    )

    assert first.window.output_end_frame == second.window.output_start_frame
    head = _samples(first)
    tail = _samples(second)
    assert len(head) == 300
    assert len(tail) == 300
    # The boundary sample must not collapse to zero: that is what a per-window
    # grain lattice would do (Hann weight 0 at every window head).
    assert abs(head[-1]) > 1e-4
    assert abs(tail[0]) > 1e-4
    assert abs(head[-1] - tail[0]) < 0.05
