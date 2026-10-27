"""A confirmed voiceover recording exports through the real backend.

Owner: ``movix.export``. The recording is created by the app owner from injected
PCM, admitted and placed by the one product transaction, and then rendered by the
real PyAV backend. The exported file is decoded again, so this checks that the
recording became ordinary Project audio at the placed programme position instead
of a UI-only artifact. The microphone itself is still replaced by injected PCM.
"""

from __future__ import annotations

import math
import struct
from array import array
from fractions import Fraction
from pathlib import Path

import av
import pytest

from movix.app import TimelineEditCoordinator
from movix.app.target_patch import MediaDropNewTrack
from movix.app.voiceover import (
    VoiceoverDevice,
    VoiceoverFormat,
    VoiceoverOwner,
    VoiceoverRecorder,
    admit_voiceover_audio,
    plan_voiceover_placement,
)
from movix.core import (
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TrackKind,
)
from movix.export import export_with_pyav
from tests.app.test_track_add_remove import stage_session
from tests.export.backend_support import make_backend_request

_RATE = 48_000
_OWNER = VoiceoverOwner("tab-export", "session-export")
_PLACE_AT = Time(1, 2)
_WINDOW_SAMPLES = 480  # 10 ms on the exported 48 kHz grid


class _FakePort:
    def devices(self) -> tuple[VoiceoverDevice, ...]:
        return (VoiceoverDevice("mic-1", "Test Microphone"),)

    def open(self, device_key: str, capture_id: int) -> VoiceoverFormat:
        return VoiceoverFormat(_RATE, 1)

    def close(self) -> None:
        return None


def _tone(frames: int, *, amplitude: int = 12_000) -> bytes:
    return array(
        "h",
        [
            int(amplitude * math.sin(2 * math.pi * 440 * index / _RATE))
            for index in range(frames)
        ],
    ).tobytes()


def _record(directory: Path, frames: int):
    recorder = VoiceoverRecorder(directory / "recordings", _FakePort())
    started = recorder.begin(_OWNER, "mic-1")
    assert started.capture_id is not None
    recorder.append_pcm(started.capture_id, _tone(frames))
    candidate = recorder.stop(_OWNER)
    assert candidate is not None
    return recorder, candidate


def _voiced_project(directory: Path) -> tuple[Project, str]:
    recorder, candidate = _record(directory, _RATE)
    project = Project.create(
        name="Voiceover export",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25), ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="voiceover-export",
        sequence_id="voiceover-sequence",
        timeline_id="voiceover-timeline",
    )
    coordinator = TimelineEditCoordinator(
        project_session=stage_session(suffix="voiceover-export", project=project)[1]
    )
    initial = coordinator.observe()
    admission = admit_voiceover_audio(
        candidate=candidate, project=initial.project, name="Voiceover take",
    )
    track_id = "track-voice"
    placement = plan_voiceover_placement(
        project=initial.project,
        asset=admission.asset,
        at=_PLACE_AT,
        track_id=track_id,
    )
    result = coordinator.place(
        request=placement.request,
        at=placement.at,
        new_tracks=(
            MediaDropNewTrack(track_id=track_id, kind=TrackKind.MEDIA, name=""),
        ),
        expected=initial.editing.version,
        import_assets=(admission.asset,),
        name="Add voiceover",
    )
    assert result.status.value == "committed"
    observed = coordinator.observe()
    assert candidate.path.is_file() is True
    return observed.project, observed.project.timeline.id


def _decode_mono(path: Path) -> list[float]:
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
    return list(samples)


def _rms(samples: list[float], at: float) -> float:
    start = int(round(at * _RATE))
    window = samples[start : start + _WINDOW_SAMPLES]
    if not window:
        return 0.0
    return (sum(value * value for value in window) / len(window)) ** 0.5


def test_confirmed_recording_exports_at_its_placed_position(
    tmp_path: Path,
) -> None:
    project, timeline_id = _voiced_project(tmp_path)
    target = tmp_path / "voiceover.mp4"
    receipt = export_with_pyav(make_backend_request(project, timeline_id, target))
    exported = Path(receipt.target_path)
    assert exported.is_file()
    with av.open(str(exported)) as container:
        assert container.streams.audio
        assert container.streams.audio[0].rate == _RATE
        duration = float(container.duration / av.time_base)
    # 0.5 s of leading silence plus the 1 s recording.
    assert duration == pytest.approx(1.5, abs=0.1)

    samples = _decode_mono(exported)
    assert len(samples) >= int(1.4 * _RATE)
    # Nothing before the placed Clip, a real tone inside it.
    assert _rms(samples, 0.1) < 0.01
    assert _rms(samples, 0.4) < 0.01
    assert _rms(samples, 1.0) > 0.05
    assert _rms(samples, 1.3) > 0.05
