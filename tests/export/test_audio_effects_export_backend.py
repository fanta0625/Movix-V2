"""Real Export audio runs the Element chain and the Program limiter.

Owner: ``movix.export``. The offline backend runs the real PyAV decoder, the
shared Rust DSP and the real AAC encoder over a generated tone; the exported
file is decoded again and measured. Preview and Export therefore share one
executable chain instead of a second export-only effect path: the shared mixer's
own PCM is compared with the decoded export inside a bounded tolerance that
covers AAC loss.
"""

from __future__ import annotations

from array import array
from dataclasses import replace
from fractions import Fraction
import math
import os
from pathlib import Path
import wave

import pytest

import av

from movix.core import (
    AudioCompressor,
    ContainerStreamBinding,
    StreamKind,
    AudioElementEffects,
    AudioElementMix,
    AudioEqBand,
    AudioEqualizer,
    AudioLimiter,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._clip import AudioElement, Clip
from movix.export import export_with_pyav
from movix.media import (
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    probe_local_media,
)

from .backend_support import make_backend_request

_RATE = 48_000
_WINDOW_SAMPLES = 2_400  # 50 ms at the 48 kHz output grid


def _file_identity(stat: os.stat_result) -> str | None:
    device = getattr(stat, "st_dev", None)
    inode = getattr(stat, "st_ino", None)
    if (
        isinstance(device, bool)
        or not isinstance(device, int)
        or isinstance(inode, bool)
        or not isinstance(inode, int)
    ):
        return None
    return f"{device}:{inode}"


def _tone_wav(directory: Path, *, amplitude: int = 12_000) -> Path:
    path = directory / "audio-effects-tone.wav"
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(_RATE)
        output.writeframes(
            array(
                "h",
                [
                    int(amplitude * math.sin(2 * math.pi * 440 * index / _RATE))
                    for index in range(_RATE)
                ],
            ).tobytes()
        )
    return path


def _tone_project(
    directory: Path,
    *,
    mix: AudioElementMix | None = None,
    limiter: AudioLimiter | None = None,
    amplitude: int = 12_000,
) -> tuple[Project, str]:
    path = _tone_wav(directory, amplitude=amplitude)
    stat = path.stat()
    probe = probe_local_media(
        path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = Project.create(
        name="Audio effects export",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            audio_limiter=limiter if limiter is not None else AudioLimiter(),
        ),
        project_id="audio-effects-export",
        sequence_id="audio-effects-sequence",
        timeline_id="audio-effects-timeline",
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="audio-effects-asset",
        name="Audio effects tone",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS
            if os.name == "nt"
            else MediaPathFlavor.POSIX,
            str(path.resolve()).replace("\\", "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=_file_identity(stat),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={0: "audio-effects-stream"},
        confirmed_stream_ids=("audio-effects-stream",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="a1", name="A1", kind=TrackKind.MEDIA)
    element = AudioElement(
        "audio-effects-element",
        asset.id,
        "audio-effects-stream",
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.zero(), Time.seconds(1)),
        mix=mix if mix is not None else AudioElementMix(),
    )
    editor.insert_clip(
        "a1",
        Clip(
            "audio-effects-clip",
            "Audio effects tone",
            TimeRange(Time.zero(), Time.seconds(1)),
            (element,),
            primary_element_id=element.id,
        ),
    )
    return project, project.timeline.id


def _left_channel(path: Path) -> list[float]:
    """Decode the exported left channel without any downmix gain."""

    samples = array("f")
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        layout = stream.codec_context.layout.name
        resampler = av.AudioResampler(format="flt", layout=layout, rate=_RATE)
        for decoded in container.decode(stream):
            for frame in resampler.resample(decoded):
                block = array("f")
                block.frombytes(bytes(frame.planes[0])[: frame.samples * 4])
                samples.extend(block)
        for frame in resampler.resample(None):
            block = array("f")
            block.frombytes(bytes(frame.planes[0])[: frame.samples * 4])
            samples.extend(block)
    channels = 2 if layout != "mono" else 1
    return list(samples[::channels])


def _decode_windows(path: Path) -> list[float]:
    samples = _left_channel(path)
    return [
        (
            sum(value * value for value in samples[start : start + _WINDOW_SAMPLES])
            / _WINDOW_SAMPLES
        )
        ** 0.5
        for start in range(
            0, len(samples) - _WINDOW_SAMPLES + 1, _WINDOW_SAMPLES
        )
    ]


def _peaks(path: Path) -> float:
    return max(abs(value) for value in _left_channel(path))


def test_real_export_applies_the_element_equalizer(tmp_path: Path) -> None:
    boost = AudioElementMix(
        effects=AudioElementEffects(
            equalizer=AudioEqualizer(
                peaking=AudioEqBand(Fraction(440), Fraction(6), Fraction(1))
            )
        )
    )
    plain_project, plain_timeline = _tone_project(tmp_path)
    boosted_project, boosted_timeline = _tone_project(tmp_path, mix=boost)
    plain = export_with_pyav(
        make_backend_request(
            plain_project, plain_timeline, tmp_path / "effects-plain.mp4"
        )
    )
    boosted = export_with_pyav(
        make_backend_request(
            boosted_project, boosted_timeline, tmp_path / "effects-eq.mp4"
        )
    )
    plain_windows = _decode_windows(Path(plain.target_path))
    boosted_windows = _decode_windows(Path(boosted.target_path))
    middle = slice(8, 16)
    plain_rms = sum(plain_windows[middle]) / len(plain_windows[middle])
    boosted_rms = sum(boosted_windows[middle]) / len(boosted_windows[middle])
    measured = 20 * math.log10(boosted_rms / plain_rms)
    assert measured == pytest.approx(6.0, abs=0.6)


def test_real_export_applies_the_compressor(tmp_path: Path) -> None:
    squashed = AudioElementMix(
        effects=AudioElementEffects(
            compressor=AudioCompressor(
                threshold_db=Fraction(-24),
                ratio=Fraction(8),
                attack_ms=Fraction(5),
                release_ms=Fraction(100),
                knee_db=Fraction(0),
                makeup_db=Fraction(0),
            )
        )
    )
    plain_project, plain_timeline = _tone_project(tmp_path)
    squashed_project, squashed_timeline = _tone_project(
        tmp_path, mix=squashed
    )
    plain = export_with_pyav(
        make_backend_request(
            plain_project, plain_timeline, tmp_path / "effects-comp-plain.mp4"
        )
    )
    compressed = export_with_pyav(
        make_backend_request(
            squashed_project,
            squashed_timeline,
            tmp_path / "effects-comp.mp4",
        )
    )
    plain_windows = _decode_windows(Path(plain.target_path))
    compressed_windows = _decode_windows(Path(compressed.target_path))
    middle = slice(8, 16)
    plain_rms = sum(plain_windows[middle]) / len(plain_windows[middle])
    compressed_rms = sum(compressed_windows[middle]) / len(
        compressed_windows[middle]
    )
    # The source peaks near -8.7 dBFS: 15.3 dB over a -24 dB threshold at 8:1
    # is about 13.4 dB of reduction, so the export is much quieter.
    assert 20 * math.log10(compressed_rms / plain_rms) < -8.0


def test_real_export_bounds_the_program_peak_with_the_limiter(
    tmp_path: Path,
) -> None:
    limiter = AudioLimiter(
        ceiling_db=Fraction(-6), release_ms=Fraction(50), enabled=True
    )
    limited_project, limited_timeline = _tone_project(
        tmp_path, limiter=limiter, amplitude=32_000
    )
    receipt = export_with_pyav(
        make_backend_request(
            limited_project, limited_timeline, tmp_path / "effects-limit.mp4"
        )
    )
    peak = _peaks(Path(receipt.target_path))
    # AAC adds a little overshoot around the ceiling; the raw sample peak must
    # still be near the -6 dBFS ceiling instead of full scale.
    assert peak == pytest.approx(10 ** (-6 / 20), abs=0.06)
    assert peak < 0.7


def test_real_export_matches_the_shared_preview_mix(tmp_path: Path) -> None:
    """Export and the shared Preview mix execute the same chain."""

    from movix.media import (
        AudioMixContribution,
        AudioMixRequest,
        AudioOutputSpec,
        AudioSampleFormat,
        decode_and_mix_audio,
        local_media_path,
    )

    boost = AudioElementMix(
        effects=AudioElementEffects(
            equalizer=AudioEqualizer(
                peaking=AudioEqBand(Fraction(440), Fraction(4), Fraction(1))
            ),
            compressor=AudioCompressor(
                threshold_db=Fraction(-18), ratio=Fraction(3)
            ),
        )
    )
    limiter = AudioLimiter(
        ceiling_db=Fraction(-2), release_ms=Fraction(40), enabled=True
    )
    project, timeline = _tone_project(tmp_path, mix=boost, limiter=limiter)
    clip = project.timeline.get_clip("audio-effects-clip")
    element = clip.elements[0]
    receipt = export_with_pyav(
        make_backend_request(project, timeline, tmp_path / "effects-shared.mp4")
    )
    exported = _decode_windows(Path(receipt.target_path))

    asset = project.get_asset(element.asset_id)
    preview = decode_and_mix_audio(
        AudioMixRequest(
            TimeRange(Time.zero(), Time.seconds(1)),
            AudioOutputSpec(48_000, 2, AudioSampleFormat.FLOAT32),
            (
                AudioMixContribution(
                    media_path=local_media_path(asset.semantic_media_target),
                    source_range=TimeRange(Time.zero(), Time.seconds(1)),
                    binding=ContainerStreamBinding(
                        0, StreamKind.AUDIO, None
                    ),
                    physical_first_presentation_time=Time.zero(),
                    source_sample_rate=48_000,
                    effects=element.mix.effects,
                    clip_id=clip.id,
                    element_id=element.id,
                ),
            ),
            block_target=Time(1, 50),
            limiter=limiter,
        )
    )
    samples = array("f")
    samples.frombytes(preview.payload)
    mono = [
        (samples[index] + samples[index + 1]) / 2
        for index in range(0, len(samples), 2)
    ]
    preview_windows = [
        (
            sum(
                value * value
                for value in mono[start : start + _WINDOW_SAMPLES]
            )
            / _WINDOW_SAMPLES
        )
        ** 0.5
        for start in range(
            0, len(mono) - _WINDOW_SAMPLES + 1, _WINDOW_SAMPLES
        )
    ]
    # Compare the steady middle: the export carries the AAC encoder's priming
    # delay, so window indices are offset by the codec and only the level and
    # shape are compared, never bytes.
    preview_mid = preview_windows[8:16]
    export_mid = exported[8:16]
    for preview_rms, export_rms in zip(preview_mid, export_mid):
        assert export_rms == pytest.approx(preview_rms, rel=0.15), (
            preview_mid,
            export_mid,
        )
