"""Shared DSP of the Element insert chain and the Program limiter.

Evidence here is measured on the *shared* mixed PCM that Preview and Export
consume, and compared with independent oracles: a sine at the band centre must
gain exactly the band gain, a constant-amplitude signal must settle on the
static compressor curve, every output sample must stay under the limiter
ceiling, and splitting a window into two adjacent requests must produce exactly
the same samples as processing it at once.
"""

from __future__ import annotations

from array import array
from dataclasses import replace
from fractions import Fraction
from math import log10, pi, sin
from pathlib import Path
import wave

import pytest

from movix.core import (
    AudioCompressor,
    AudioElementEffects,
    AudioEqBand,
    AudioEqualizer,
    AudioLimiter,
    ContainerStreamBinding,
    StreamKind,
    Time,
    TimeRange,
)
from movix.media import (
    AudioMixContribution,
    AudioMixRequest,
    AudioOutputSpec,
    AudioSampleFormat,
    create_audio_mix_session,
    decode_and_mix_audio,
    decode_audio_effects,
    decode_audio_limiter,
    encode_audio_effects,
    encode_audio_limiter,
)

SPEC = AudioOutputSpec(48_000, 2, AudioSampleFormat.FLOAT32)


def _wav(path: Path, samples: list[float], *, channels: int = 2) -> Path:
    frames = array("h")
    for value in samples:
        quantized = max(-32_768, min(32_767, round(value * 32_767)))
        for _ in range(channels):
            frames.append(quantized)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(48_000)
        output.writeframes(frames.tobytes())
    return path


def _contribution(
    path: Path,
    duration: Time,
    *,
    effects: AudioElementEffects | None = None,
    element_id: str = "element",
) -> AudioMixContribution:
    return AudioMixContribution(
        path,
        TimeRange(Time.zero(), duration),
        ContainerStreamBinding(0, StreamKind.AUDIO, None),
        Time.zero(),
        48_000,
        track_id="track",
        clip_id="clip",
        element_id=element_id,
        effects=effects,
    )


def _sine(frequency: float, amplitude: float, seconds: float) -> list[float]:
    frames = int(48_000 * seconds)
    return [
        amplitude * sin(2 * pi * frequency * index / 48_000)
        for index in range(frames)
    ]


def _decode(payload: bytes) -> list[float]:
    samples = array("f")
    samples.frombytes(payload)
    # One mono figure per frame keeps the oracles simple.
    return [
        (samples[index] + samples[index + 1]) / 2
        for index in range(0, len(samples), 2)
    ]


def _rms(values: list[float]) -> float:
    return (sum(value * value for value in values) / len(values)) ** 0.5


def test_peaking_band_gain_is_measured_on_the_shared_pcm(tmp_path: Path) -> None:
    duration = Time.seconds(2)
    source = _sine(1_000.0, 0.5, 2.0)
    path = _wav(tmp_path / "tone.wav", source)
    effects = AudioElementEffects(
        equalizer=AudioEqualizer(
            peaking=AudioEqBand(Fraction(1_000), Fraction(6), Fraction(1))
        )
    )
    mixed = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), duration),
            SPEC,
            (_contribution(path, duration, effects=effects),),
        )
    )
    samples = _decode(mixed.payload)
    # Discard the filter settling region before measuring.
    measured = 20 * log10(_rms(samples[24_000:]) / _rms(source[24_000:]))
    assert measured == pytest.approx(6.0, abs=0.15)


def test_compressor_steady_state_follows_the_static_curve(
    tmp_path: Path,
) -> None:
    duration = Time.seconds(2)
    amplitude = 10 ** (-10 / 20)
    source = [amplitude] * 96_000
    path = _wav(tmp_path / "constant.wav", source)
    compressor = AudioCompressor(
        threshold_db=Fraction(-20),
        ratio=Fraction(4),
        attack_ms=Fraction(5),
        release_ms=Fraction(100),
        knee_db=Fraction(0),
        makeup_db=Fraction(0),
    )
    mixed = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), duration),
            SPEC,
            (
                _contribution(
                    path,
                    duration,
                    effects=AudioElementEffects(compressor=compressor),
                ),
            ),
        )
    )
    samples = _decode(mixed.payload)
    # -10 dBFS peak, -20 dB threshold, 4:1 -> 7.5 dB of gain reduction.
    measured = 20 * log10(samples[-1] / amplitude)
    assert measured == pytest.approx(-7.5, abs=0.1)


def test_program_limiter_holds_the_ceiling_instead_of_clipping(
    tmp_path: Path,
) -> None:
    duration = Time.seconds(1)
    source = _sine(200.0, 0.98, 1.0)
    path = _wav(tmp_path / "loud.wav", source)
    limiter = AudioLimiter(
        ceiling_db=Fraction(-6), release_ms=Fraction(50), enabled=True
    )
    mixed = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), duration),
            SPEC,
            (_contribution(path, duration),),
            limiter=limiter,
        )
    )
    samples = _decode(mixed.payload)
    ceiling = 10 ** (-6 / 20)
    assert max(abs(value) for value in samples) <= ceiling + 1e-6
    # Integer saturation would clamp whole spans at 1.0; the limiter instead
    # keeps the waveform shape below the ceiling.
    assert max(abs(value) for value in samples) > ceiling * 0.95


def test_bypass_and_absent_effects_are_sample_identical(tmp_path: Path) -> None:
    duration = Time.seconds(1)
    source = _sine(440.0, 0.3, 1.0)
    path = _wav(tmp_path / "tone.wav", source)
    plain = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), duration),
            SPEC,
            (_contribution(path, duration),),
        )
    )
    bypassed = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), duration),
            SPEC,
            (
                _contribution(
                    path,
                    duration,
                    effects=AudioElementEffects(
                        equalizer=AudioEqualizer(
                            peaking=AudioEqBand(
                                Fraction(1_000), Fraction(9), Fraction(1)
                            ),
                            enabled=False,
                        ),
                        compressor=AudioCompressor(enabled=False),
                    ),
                ),
            ),
        )
    )
    flat = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), duration),
            SPEC,
            (
                _contribution(
                    path,
                    duration,
                    effects=AudioElementEffects(
                        equalizer=AudioEqualizer(),
                        compressor=AudioCompressor(ratio=Fraction(1)),
                    ),
                ),
            ),
        )
    )
    assert bypassed.payload == plain.payload
    assert flat.payload == plain.payload


def test_adjacent_windows_equal_one_continuous_window(tmp_path: Path) -> None:
    total = Time.seconds(1)
    source = _sine(300.0, 0.4, 1.0)
    path = _wav(tmp_path / "tone.wav", source)
    effects = AudioElementEffects(
        equalizer=AudioEqualizer(
            low_shelf=AudioEqBand(Fraction(120), Fraction(5), Fraction(7, 10))
        ),
        compressor=AudioCompressor(
            threshold_db=Fraction(-24),
            ratio=Fraction(3),
            attack_ms=Fraction(5),
            release_ms=Fraction(80),
        ),
    )
    limiter = AudioLimiter(
        ceiling_db=Fraction(-3), release_ms=Fraction(60), enabled=True
    )
    whole = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), total),
            SPEC,
            (_contribution(path, total, effects=effects),),
            limiter=limiter,
        )
    )
    session = create_audio_mix_session()
    first = Time.seconds(Fraction(1, 2))
    split = []
    for window in (
        TimeRange(Time.zero(), first),
        TimeRange(first, total - first),
    ):
        mixed = decode_and_mix_audio(
            AudioMixRequest(
                window,
                SPEC,
                (
                    replace(
                        _contribution(path, window.duration, effects=effects),
                        source_range=TimeRange(
                            window.start, window.duration
                        ),
                    ),
                ),
                limiter=limiter,
            ),
            mixer=session,
        )
        split.extend(_decode(mixed.payload))
    together = _decode(whole.payload)
    assert len(split) == len(together)
    assert split == pytest.approx(together, abs=1e-6)


def test_a_new_session_restarts_the_documented_zero_state(
    tmp_path: Path,
) -> None:
    """A seek (new session) starts from zero state, not from a held gain."""

    delay = Time.seconds(1)
    total = Time.seconds(2)
    source = [0.9] * (48_000 * 2)
    path = _wav(tmp_path / "constant.wav", source)
    limiter = AudioLimiter(
        ceiling_db=Fraction(-6), release_ms=Fraction(500), enabled=True
    )
    window = TimeRange(delay, Time.seconds(1))
    fresh = decode_and_mix_audio(
        AudioMixRequest(
            window,
            SPEC,
            (
                replace(
                    _contribution(path, window.duration),
                    source_range=TimeRange(Time.zero(), window.duration),
                ),
            ),
            limiter=limiter,
        )
    )
    # A 0.9 full-scale constant with a -6 dBFS ceiling is limited to exactly the
    # ceiling on the very first frame: the fresh session holds no older gain.
    ceiling = 10 ** (-6 / 20)
    assert _decode(fresh.payload)[0] == pytest.approx(ceiling, abs=1e-5)


def test_effect_transport_round_trip_is_exact() -> None:
    effects = AudioElementEffects(
        equalizer=AudioEqualizer(
            peaking=AudioEqBand(Fraction(1_000), Fraction(5, 2), Fraction(3, 2))
        ),
        compressor=AudioCompressor(threshold_db=Fraction(-18), ratio=Fraction(4)),
    )
    assert decode_audio_effects(encode_audio_effects(effects)) == effects
    assert encode_audio_effects(None) is None
    assert decode_audio_effects(None) is None
    limiter = AudioLimiter(Fraction(-1, 2), Fraction(80), True)
    assert decode_audio_limiter(encode_audio_limiter(limiter)) == limiter
    assert decode_audio_limiter(None) is None
