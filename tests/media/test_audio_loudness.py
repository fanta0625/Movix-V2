"""Loudness measurement of one Audio Element window on the shared mix grid.

The measurement path must describe what the user hears, so these tests go
through the same ``decode_and_mix_audio`` call Preview and Export use. The
oracles are independent: a full-scale 1 kHz sine is the documented BS.1770
reference level, a 10x amplitude change must be exactly 20 LU, two identical
channels must add ~3 LU, silence and sub-block windows must produce no
integrated loudness instead of a very quiet number.
"""

from __future__ import annotations

from array import array
from dataclasses import replace
from fractions import Fraction
from math import pi, sin
from pathlib import Path
import wave

import pytest

from movix.core import (
    AudioCompressor,
    AudioElementEffects,
    AudioEqualizer,
    AudioEqBand,
    ContainerStreamBinding,
    StreamKind,
    Time,
    TimeRange,
)
from movix.media import (
    AudioLoudnessCancelled,
    AudioLoudnessJob,
    AudioLoudnessMeasurement,
    LOUDNESS_OUTPUT_SPEC,
    measure_audio_loudness,
)


def _wav(
    path: Path,
    *,
    seconds: Fraction,
    amplitude: float,
    frequency: float = 1_000.0,
    channels: int = 2,
) -> Path:
    frames = int(48_000 * seconds)
    samples = array("h")
    for index in range(frames):
        value = amplitude * sin(2 * pi * frequency * index / 48_000)
        quantized = max(-32_768, min(32_767, round(value * 32_767)))
        for _ in range(channels):
            samples.append(quantized)
    with wave.open(str(path), "wb") as output:
        output.setnchannels(channels)
        output.setsampwidth(2)
        output.setframerate(48_000)
        output.writeframes(samples.tobytes())
    return path


def _reference_measurement(job: AudioLoudnessJob) -> AudioLoudnessMeasurement:
    """Measure one Program-style contribution of the same job through the mixer.

    This is the independent reference for "the analysis PCM is the Program
    contribution": the request is built here from the job's own resolved values
    (source window, level, chain, fade, speed) and measured with the same native
    meter, never through the loudness module's own code path.
    """

    from movix.media import (
        AudioMixContribution,
        AudioMixRequest,
        decode_and_mix_audio,
    )
    from movix.media._native import load_native_module

    mixed = decode_and_mix_audio(
        AudioMixRequest(
            job.timeline_range,
            LOUDNESS_OUTPUT_SPEC,
            (
                AudioMixContribution(
                    media_path=job.media_path,
                    source_range=job.source_range,
                    binding=job.binding,
                    physical_first_presentation_time=(
                        job.physical_first_presentation_time
                    ),
                    source_sample_rate=job.source_sample_rate,
                    level_db=job.level_db,
                    channels=job.channels,
                    fade=job.fade,
                    effects=job.effects,
                    speed=job.speed,
                ),
            ),
            block_target=job.timeline_range.duration,
        )
    )
    meter = load_native_module().NativeLoudnessMeter(
        LOUDNESS_OUTPUT_SPEC.sample_rate, LOUDNESS_OUTPUT_SPEC.channel_count
    )
    meter.feed(mixed.payload)
    integrated, sample_peak, true_peak, blocks, gated = meter.finish()
    return AudioLoudnessMeasurement(
        integrated_lufs=integrated,
        sample_peak_db=sample_peak,
        true_peak_db=true_peak,
        block_count=int(blocks),
        gated_block_count=int(gated),
        timeline_range=job.timeline_range,
        duration=job.timeline_range.duration,
        level_db=job.level_db,
        clip_id=job.clip_id,
        element_id=job.element_id,
    )


def _job(
    path: Path,
    seconds: Fraction,
    *,
    channels: int = 2,
    effects: AudioElementEffects | None = None,
    level_db: Fraction = Fraction(0),
) -> AudioLoudnessJob:
    duration = Time.seconds(seconds)
    return AudioLoudnessJob(
        media_path=path,
        binding=ContainerStreamBinding(0, StreamKind.AUDIO, None),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=48_000,
        source_range=TimeRange(Time.zero(), duration),
        timeline_range=TimeRange(Time.zero(), duration),
        level_db=level_db,
        effects=effects,
        clip_id="clip",
        element_id="element",
    )


def test_steady_sine_matches_the_documented_reference_level(
    tmp_path: Path,
) -> None:
    path = _wav(tmp_path / "tone.wav", seconds=Fraction(4), amplitude=0.5)
    measurement = measure_audio_loudness(_job(path, Fraction(4)))
    # -6 dBFS sine: two identical channels, so ~-6 LUFS after K-weighting.
    assert measurement.integrated_lufs == pytest.approx(-6.02, abs=0.2)
    assert measurement.sample_peak_db == pytest.approx(-6.02, abs=0.1)
    assert measurement.true_peak_db >= measurement.sample_peak_db
    assert measurement.gated_block_count > 0
    assert measurement.clip_id == "clip"
    assert measurement.element_id == "element"


def test_ten_times_amplitude_is_twenty_lu(tmp_path: Path) -> None:
    loud = measure_audio_loudness(
        _job(_wav(tmp_path / "loud.wav", seconds=Fraction(4), amplitude=0.5),
             Fraction(4))
    )
    quiet = measure_audio_loudness(
        _job(_wav(tmp_path / "quiet.wav", seconds=Fraction(4), amplitude=0.05),
             Fraction(4))
    )
    assert (
        loud.integrated_lufs - quiet.integrated_lufs
    ) == pytest.approx(20.0, abs=0.3)


def test_silence_has_no_integrated_loudness(tmp_path: Path) -> None:
    path = _wav(tmp_path / "silence.wav", seconds=Fraction(3), amplitude=0.0)
    measurement = measure_audio_loudness(_job(path, Fraction(3)))
    assert measurement.integrated_lufs is None
    assert measurement.has_loudness is False
    assert measurement.gated_block_count == 0


def test_a_window_shorter_than_one_gating_block_reports_nothing(
    tmp_path: Path,
) -> None:
    path = _wav(tmp_path / "short.wav", seconds=Fraction(1, 5), amplitude=0.5)
    measurement = measure_audio_loudness(_job(path, Fraction(1, 5)))
    assert measurement.integrated_lufs is None
    assert measurement.block_count == 0


def test_the_element_chain_is_measured_not_a_second_decode_path(
    tmp_path: Path,
) -> None:
    path = _wav(tmp_path / "tone.wav", seconds=Fraction(4), amplitude=0.25)
    plain = measure_audio_loudness(_job(path, Fraction(4)))
    boosted = measure_audio_loudness(
        _job(
            path,
            Fraction(4),
            effects=AudioElementEffects(
                equalizer=AudioEqualizer(
                    peaking=AudioEqBand(
                        Fraction(1_000), Fraction(6), Fraction(1)
                    )
                )
            ),
        )
    )
    assert (
        boosted.integrated_lufs - plain.integrated_lufs
    ) == pytest.approx(6.0, abs=0.3)


def test_element_level_is_part_of_the_measurement(tmp_path: Path) -> None:
    path = _wav(tmp_path / "tone.wav", seconds=Fraction(4), amplitude=0.25)
    plain = measure_audio_loudness(_job(path, Fraction(4)))
    attenuated = measure_audio_loudness(
        _job(path, Fraction(4), level_db=Fraction(-12))
    )
    assert (
        plain.integrated_lufs - attenuated.integrated_lufs
    ) == pytest.approx(12.0, abs=0.2)


def test_cancellation_stops_the_measurement(tmp_path: Path) -> None:
    path = _wav(tmp_path / "tone.wav", seconds=Fraction(6), amplitude=0.4)
    with pytest.raises(AudioLoudnessCancelled):
        measure_audio_loudness(
            _job(path, Fraction(6)), cancelled=lambda: True
        )


@pytest.mark.parametrize("speed", (Fraction(2), Fraction(1, 2)))
def test_a_retimed_window_is_measured_over_its_exact_source_range(
    tmp_path: Path, speed: Fraction
) -> None:
    """2x and 0.5x Elements are analysable with an exact source mapping."""

    program_duration = Fraction(4)
    source_duration = Time.seconds(program_duration * speed)
    path = _wav(
        tmp_path / "tone.wav",
        seconds=source_duration.to_fraction(),
        amplitude=0.5,
    )
    job = AudioLoudnessJob(
        media_path=path,
        binding=ContainerStreamBinding(0, StreamKind.AUDIO, None),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=48_000,
        source_range=TimeRange(Time.zero(), source_duration),
        timeline_range=TimeRange(
            Time.zero(), Time.seconds(program_duration)
        ),
        speed=speed,
    )
    measurement = measure_audio_loudness(job)
    # The program window is 4 s long whatever the speed, and the whole source
    # range is consumed by the bounded chunks.
    assert measurement.duration == Time.seconds(program_duration)
    assert measurement.timeline_range == job.timeline_range
    assert measurement.has_loudness
    assert measurement.gated_block_count > 0
    # The measured PCM is the same Program contribution the shared mixer builds
    # for this Element window, so a retimed Element is measured over exactly the
    # source range it plays. Analysis consumes the window in bounded chunks, and
    # each chunk re-anchors the pitch-preserving stretch, so the tolerance covers
    # that documented grain boundary rather than a mapping difference.
    reference = _reference_measurement(job)
    assert measurement.integrated_lufs == pytest.approx(
        reference.integrated_lufs, abs=0.05
    )
    assert measurement.sample_peak_db == pytest.approx(
        reference.sample_peak_db, abs=0.05
    )
    assert measurement.block_count == reference.block_count


def test_a_retimed_job_with_a_mismatched_source_window_is_rejected(
    tmp_path: Path,
) -> None:
    path = _wav(tmp_path / "tone.wav", seconds=Fraction(4), amplitude=0.5)
    with pytest.raises(Exception):
        AudioLoudnessJob(
            media_path=path,
            binding=ContainerStreamBinding(0, StreamKind.AUDIO, None),
            physical_first_presentation_time=Time.zero(),
            source_sample_rate=48_000,
            source_range=TimeRange(Time.zero(), Time.seconds(4)),
            timeline_range=TimeRange(Time.zero(), Time.seconds(4)),
            speed=Fraction(2),
        )


def test_the_analysis_pcm_equals_the_program_contribution_with_a_clip_fade(
    tmp_path: Path,
) -> None:
    """The Clip fade is part of the measured PCM, not skipped by the analysis."""

    from movix.core import AudioFadeEnvelope, ClipAudioFade

    seconds = Fraction(1)
    path = _wav(tmp_path / "tone.wav", seconds=seconds, amplitude=0.5)
    fade = AudioFadeEnvelope(
        fade=ClipAudioFade(fade_in=Time(1, 2), fade_out=Time(1, 2)),
        clip_range=TimeRange(Time.zero(), Time.seconds(seconds)),
    )
    job = AudioLoudnessJob(
        media_path=path,
        binding=ContainerStreamBinding(0, StreamKind.AUDIO, None),
        physical_first_presentation_time=Time.zero(),
        source_sample_rate=48_000,
        source_range=TimeRange(Time.zero(), Time.seconds(seconds)),
        timeline_range=TimeRange(Time.zero(), Time.seconds(seconds)),
        fade=fade,
    )
    measured = measure_audio_loudness(job)
    reference = _reference_measurement(job)
    assert measured.integrated_lufs == pytest.approx(
        reference.integrated_lufs, abs=1e-6
    )
    assert measured.sample_peak_db == pytest.approx(
        reference.sample_peak_db, abs=1e-6
    )
    assert measured.true_peak_db == pytest.approx(
        reference.true_peak_db, abs=1e-6
    )
    # A faded window is quieter than the same tone without the envelope, which
    # proves the analysis is not silently ignoring the fade.
    unfaded = measure_audio_loudness(replace(job, fade=None))
    assert measured.integrated_lufs < unfaded.integrated_lufs - 2.0


def test_loudness_grid_is_the_program_delivery_grid() -> None:
    assert LOUDNESS_OUTPUT_SPEC.sample_rate == 48_000
    assert LOUDNESS_OUTPUT_SPEC.channel_count == 2
