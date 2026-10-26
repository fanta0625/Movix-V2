"""Shared DSP applies the Clip-owned audio fade envelope per sample.

Independent oracle: a constant-amplitude stereo WAV is mixed through the real
``decode_and_mix_audio`` path with a known Clip fade, and the delivered float32
samples are compared with the hand-computed linear ramp. The same envelope is
also checked to multiply with the accepted Element/Track gain.
"""

from array import array
from fractions import Fraction
from pathlib import Path
import wave

import pytest

from movix.core import (
    AudioFadeEnvelope,
    ClipAudioFade,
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
    decode_and_mix_audio,
)

_RATE = 48_000
_FRAMES = 480  # 10 ms
_AMPLITUDE = 8192  # 0.25 of the int16 full scale


def _source(path: Path) -> AudioMixContribution:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(_RATE)
        output.writeframes(
            array("h", [_AMPLITUDE, -_AMPLITUDE] * _FRAMES).tobytes()
        )
    return AudioMixContribution(
        path,
        TimeRange(Time.zero(), Time(_FRAMES, _RATE)),
        ContainerStreamBinding(0, StreamKind.AUDIO, None),
        Time.zero(),
        _RATE,
        track_id="A",
    )


def _mixed_samples(contribution: AudioMixContribution):
    spec = AudioOutputSpec(_RATE, 2, AudioSampleFormat.FLOAT32)
    request = AudioMixRequest(
        contribution.source_range, spec, (contribution,)
    )
    mixed = decode_and_mix_audio(request)
    samples = array("f")
    samples.frombytes(mixed.payload)
    return samples


def test_fade_ramp_is_applied_per_sample(tmp_path: Path) -> None:
    contribution = _source(tmp_path / "fade.wav")
    fade = AudioFadeEnvelope(
        fade=ClipAudioFade(
            fade_in=Time(240, _RATE), fade_out=Time(240, _RATE)
        ),
        clip_range=contribution.source_range,
    )
    samples = _mixed_samples(
        AudioMixContribution(
            contribution.media_path,
            contribution.source_range,
            contribution.binding,
            contribution.physical_first_presentation_time,
            contribution.source_sample_rate,
            track_id="A",
            fade=fade,
        )
    )

    level = _AMPLITUDE / 32_768
    # First frame is silent (gain 0 at the Clip start), the middle is unity and
    # the tail mirrors the head ramp.
    assert samples[0] == pytest.approx(0.0, abs=1e-6)
    assert samples[1] == pytest.approx(0.0, abs=1e-6)
    assert samples[240 * 2] == pytest.approx(level, abs=1e-4)
    assert samples[240 * 2 + 1] == pytest.approx(-level, abs=1e-4)
    # Frame 120 is halfway through the head ramp.
    assert samples[120 * 2] == pytest.approx(level * 0.5, abs=1e-4)
    # Frame 360 is halfway through the tail ramp.
    assert samples[360 * 2] == pytest.approx(level * 0.5, abs=1e-4)
    # The last delivered frame is one frame before the Clip end.
    last_gain = Fraction(1, 240)
    assert samples[(_FRAMES - 1) * 2] == pytest.approx(
        level * float(last_gain), abs=1e-4
    )


def test_fade_multiplies_with_the_accepted_level_gain(tmp_path: Path) -> None:
    contribution = _source(tmp_path / "fade-gain.wav")
    fade = AudioFadeEnvelope(
        fade=ClipAudioFade(fade_in=Time(240, _RATE)),
        clip_range=contribution.source_range,
    )
    samples = _mixed_samples(
        AudioMixContribution(
            contribution.media_path,
            contribution.source_range,
            contribution.binding,
            contribution.physical_first_presentation_time,
            contribution.source_sample_rate,
            track_id="A",
            level_db=Fraction(-6),
            fade=fade,
        )
    )
    level = (_AMPLITUDE / 32_768) * 10 ** (-6 / 20)
    # Frame 120 applies both the -6 dB gain and the half-way fade gain.
    assert samples[120 * 2] == pytest.approx(level * 0.5, abs=1e-4)
    # After the head ramp only the accepted gain remains.
    assert samples[300 * 2] == pytest.approx(level, abs=1e-4)
