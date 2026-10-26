"""Real Export audio follows the Clip-owned fade envelope.

Owner: ``movix.export``. The offline backend runs the real PyAV decoder, the
shared Rust DSP and the real AAC encoder over a generated constant-amplitude
tone; the exported file is decoded again and compared with the same pipeline
without a fade. Because the source is a steady tone, the windowed RMS ratio is
the fade gain itself. Lossy AAC is compared over bounded windows with
tolerance, never byte-for-byte.
"""

from __future__ import annotations

from array import array
from fractions import Fraction
import math
import os
from pathlib import Path
import wave

import pytest

import av

from movix.core import (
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
from movix.core import ClipAudioFade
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
_FADE = Fraction(1, 2)
_WINDOW_SAMPLES = 480  # 10 ms at the 48 kHz output grid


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


def _tone_wav(directory: Path) -> Path:
    path = directory / "fade-tone.wav"
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(_RATE)
        output.writeframes(
            array(
                "h",
                [
                    int(12_000 * math.sin(2 * math.pi * 440 * index / _RATE))
                    for index in range(_RATE)
                ],
            ).tobytes()
        )
    return path


def _tone_project(
    directory: Path, *, fade: ClipAudioFade | None
) -> tuple[Project, str]:
    path = _tone_wav(directory)
    stat = path.stat()
    probe = probe_local_media(
        path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    project = Project.create(
        name="Fade export",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25), ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="fade-export",
        sequence_id="fade-sequence",
        timeline_id="fade-timeline",
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="fade-tone-asset",
        name="Fade tone",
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
        stream_ids={0: "fade-tone-audio"},
        confirmed_stream_ids=("fade-tone-audio",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="a1", name="A1", kind=TrackKind.MEDIA)
    element = AudioElement(
        "fade-tone-element",
        asset.id,
        "fade-tone-audio",
        TimeRange(Time.zero(), Time.seconds(1)),
        TimeRange(Time.zero(), Time.seconds(1)),
    )
    editor.insert_clip(
        "a1",
        Clip(
            "fade-tone-clip",
            "Fade tone",
            TimeRange(Time.zero(), Time.seconds(1)),
            (element,),
            primary_element_id=element.id,
            audio_fade=fade,
        ),
    )
    return project, project.timeline.id


def _decode_envelope(path: Path) -> list[float]:
    samples = array("f")
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=_RATE)
        for decoded in container.decode(stream):
            for frame in resampler.resample(decoded):
                block = array("f")
                block.frombytes(bytes(frame.planes[0])[: frame.samples * 4])
                samples.extend(block)
        for frame in resampler.resample(None):
            block = array("f")
            block.frombytes(bytes(frame.planes[0])[: frame.samples * 4])
            samples.extend(block)
    envelope = []
    for start in range(0, len(samples) - _WINDOW_SAMPLES + 1, _WINDOW_SAMPLES):
        window = samples[start : start + _WINDOW_SAMPLES]
        envelope.append(
            (sum(value * value for value in window) / len(window)) ** 0.5
        )
    return envelope


def _gain_at(seconds: float) -> float:
    head = min(1.0, seconds / float(_FADE))
    tail = min(1.0, (1.0 - seconds) / float(_FADE))
    return max(0.0, head) * max(0.0, tail)


def test_real_exported_audio_follows_the_clip_fade(tmp_path: Path) -> None:
    half_second = Time.seconds(_FADE)
    fade = ClipAudioFade(fade_in=half_second, fade_out=half_second)
    plain_project, plain_timeline = _tone_project(tmp_path, fade=None)
    faded_project, faded_timeline = _tone_project(tmp_path, fade=fade)

    plain_receipt = export_with_pyav(
        make_backend_request(
            plain_project, plain_timeline, tmp_path / "fade-plain.mp4"
        )
    )
    faded_receipt = export_with_pyav(
        make_backend_request(
            faded_project, faded_timeline, tmp_path / "fade-applied.mp4"
        )
    )
    plain = _decode_envelope(Path(plain_receipt.target_path))
    faded = _decode_envelope(Path(faded_receipt.target_path))
    assert len(plain) >= 95 and len(faded) >= 95

    # A constant-amplitude source makes the windowed RMS ratio the fade gain.
    # The 0.5 s head/tail ramps mean 0.2 at 0.1 s, 0.5 at 0.25 s, 1.0 in the
    # middle, 0.5 at 0.75 s and 0.2 at 0.9 s. The tolerance covers AAC
    # quantization and the codec's fixed priming delay, which both exports share.
    for at in (0.1, 0.25, 0.5, 0.75, 0.9):
        index = int(round(at * _RATE / _WINDOW_SAMPLES))
        assert plain[index] > 0.05, (at, plain[index])
        ratio = faded[index] / plain[index]
        assert ratio == pytest.approx(_gain_at(at), abs=0.08), (
            at,
            ratio,
            _gain_at(at),
        )

    # The exported result ramps up and back down instead of only differing.
    def ratio(at: float) -> float:
        index = int(round(at * _RATE / _WINDOW_SAMPLES))
        return faded[index] / plain[index]

    assert ratio(0.1) < ratio(0.35) < ratio(0.5)
    assert ratio(0.9) < ratio(0.65) < ratio(0.5)

    with av.open(str(faded_receipt.target_path)) as container:
        assert len(container.streams.audio) == 1
        assert container.streams.audio[0].rate == _RATE
