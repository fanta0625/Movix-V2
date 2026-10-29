"""Shared DSP gain, channel selection and unsaturated sample-peak meters."""

from array import array
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import wave

import pytest

from movix.core import ContainerStreamBinding, StreamKind, Time, TimeRange
from movix.media import (
    AudioMixContribution, AudioMixRequest, AudioOutputSpec, AudioSampleFormat,
    MediaError, decode_and_mix_audio,
)
from movix.media._native import load_native_module


def test_native_gain_and_meter_after_same_track_cancellation() -> None:
    mixer = load_native_module().NativeAudioMixer()
    positive = array("f", [0.75, -0.5, 0.25, -0.25]).tobytes()
    negative = array("f", [-0.75, 0.5, -0.25, 0.25]).tobytes()
    pcm, meters = mixer.mix_controlled_pcm(
        [positive, negative, positive],
        [
            ("A", "a", 0.0, None, None, None),
            ("A", "b", 0.0, None, None, None),
            ("B", "c", 6.020599913279624, None, None, None),
        ],
        None,
        0,
        2, 48_000, 2, "float32", 1,
    )
    samples = array("f")
    samples.frombytes(pcm)
    assert list(samples) == pytest.approx([1, -1, 0.5, -0.5])
    first = dict(meters[0])
    assert first["A"] == [0, 0]
    assert first["B"] == pytest.approx([1.5, 1])
    assert first[""] == pytest.approx([1.5, 1])
    assert dict(meters[1])[""] == pytest.approx([0.5, 0.5])


def _source(path: Path, channels: int = 2) -> AudioMixContribution:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(48_000)
        output.writeframes(
            array("h", [8192, -16384][:channels] * 480).tobytes(),
        )
    return AudioMixContribution(
        path, TimeRange(Time.zero(), Time(1, 100)),
        ContainerStreamBinding(0, StreamKind.AUDIO, None),
        Time.zero(), 48_000, track_id="A",
    )


def test_real_decode_selects_channels_and_applies_gain(
    tmp_path: Path,
) -> None:
    source = _source(tmp_path / "stereo.wav")
    spec = AudioOutputSpec(48_000, 2, AudioSampleFormat.FLOAT32)
    request = AudioMixRequest(source.source_range, spec, (
        replace(source, channels=(1, 0), level_db=Fraction(-6)),
    ))
    mixed = decode_and_mix_audio(request)
    samples = array("f")
    samples.frombytes(mixed.payload)
    gain = 10 ** (-6 / 20)
    assert list(samples[:4]) == pytest.approx(
        [-0.5 * gain, 0.25 * gain] * 2, abs=1e-6,
    )
    peaks = dict(mixed.blocks[0].meter_peaks)
    assert peaks["A"] == pytest.approx([0.5 * gain, 0.25 * gain])
    assert peaks[""] == peaks["A"]


def test_missing_physical_channel_is_typed_failure(tmp_path: Path) -> None:
    source = replace(_source(tmp_path / "mono.wav", 1), channels=(1, 1))
    with pytest.raises(MediaError) as raised:
        decode_and_mix_audio(AudioMixRequest(
            source.source_range,
            AudioOutputSpec(48_000, 2, AudioSampleFormat.FLOAT32), (source,),
        ))
    assert raised.value.code == "media_audio_layout_unsupported"


def test_multichannel_requires_explicit_indices_and_selects_exact_channels(
    tmp_path: Path,
) -> None:
    path = tmp_path / "four-channel.wav"
    with wave.open(str(path), "wb") as output:
        output.setnchannels(4)
        output.setsampwidth(2)
        output.setframerate(48_000)
        output.writeframes(
            array("h", [1024, 2048, 4096, -8192] * 480).tobytes(),
        )
    source = AudioMixContribution(
        path, TimeRange(Time.zero(), Time(1, 100)),
        ContainerStreamBinding(0, StreamKind.AUDIO, None),
        Time.zero(), 48_000, track_id="A",
    )
    spec = AudioOutputSpec(48_000, 2, AudioSampleFormat.FLOAT32)
    with pytest.raises(MediaError) as raised:
        decode_and_mix_audio(AudioMixRequest(
            source.source_range, spec, (source,),
        ))
    assert raised.value.code == "media_audio_layout_unsupported"
    mixed = decode_and_mix_audio(AudioMixRequest(
        source.source_range, spec, (replace(source, channels=(3, 2)),),
    ))
    samples = array("f")
    samples.frombytes(mixed.payload)
    assert list(samples[:4]) == pytest.approx([-0.25, 0.125] * 2)
