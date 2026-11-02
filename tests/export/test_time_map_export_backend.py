"""Real PyAV Export honours the Clip time map (``TE-UC-001``/``TE-UC-002``).

Owner: ``movix.export``. Preview and Export share one program -> source mapping
and one shared audio DSP, so this module proves the exported *pixels* and *PCM*
follow the speed and the freeze policy:

* the asymmetric fixture encodes its source frame index in a yellow progress
  bar, so frame mapping is read back from exported pixels instead of re-deriving
  the production formula;
* the A/V fixture carries a 1 kHz tone burst and a white flash at every second
  start, so a speed change can be checked for A/V sync and pitch preservation;
* a freeze interval must hold one frame and carry no audio at all.
"""

from __future__ import annotations

import math
from array import array
from fractions import Fraction
from pathlib import Path

import av
import pytest

from movix.core import (
    ClipCompositing,
    FrameRate,
    Project,
    Time,
    TimeRange,
    Timeline,
    TrackKind,
    Transition,
    TransitionAlignment,
    TransitionColor,
    TransitionKind,
)
from movix.core._clip import Clip, VideoElement
from movix.export import export_with_pyav
from tests.export.backend_support import (
    make_backend_project,
    make_backend_request,
)

_RATE = FrameRate(25)
_AV_FIXTURE = "av_sync_preview.mp4"
_BAR_FIXTURE = "export_bt709_asymmetric.mp4"
_AV_BINDING = (1, 2)


def _frames(count: int) -> Time:
    return Time.frames(count, _RATE)


def _export(
    target: Path,
    *,
    media_name: str,
    duration: Time,
    source_start: Time = Time.zero(),
    speed: Fraction = Fraction(1),
    audio: bool = False,
) -> Path:
    project, timeline_id = make_backend_project(
        media_name=media_name,
        audio_index=_AV_BINDING[0] if audio else None,
        audio_format_id=_AV_BINDING[1],
        audio_rate=48_000,
        duration=duration,
        source_start=source_start,
        speed=speed,
    )
    request = make_backend_request(project, timeline_id, target)
    return export_with_pyav(request).target_path


def _decode_frames(path: Path) -> list:
    with av.open(str(path)) as container:
        return [
            frame.reformat(format="rgb24")
            for frame in container.decode(container.streams.video[0])
        ]


def _plane_bytes(frame: object) -> tuple[bytes, int, int, int]:
    return (
        bytes(frame.planes[0]),
        frame.width,
        frame.height,
        frame.planes[0].line_size,
    )


def _is_bar_pixel(red: int, green: int, blue: int) -> bool:
    return red > 170 and green > 140 and blue < 150


def _picture_box(frame: object) -> tuple[int, int, int, int]:
    """Bounding box of the non-black picture inside the exported canvas.

    The shared compositor shows the small fixture at its own display size,
    centred on the Program canvas, so every measurement below is relative to
    this box instead of the letterbox.
    """

    raw, width, height, stride = _plane_bytes(frame)
    xs: list[int] = []
    ys: list[int] = []
    for y in range(0, height, 2):
        row = y * stride
        for x in range(0, width, 2):
            offset = row + x * 3
            if raw[offset] > 24 or raw[offset + 1] > 24 or raw[offset + 2] > 24:
                xs.append(x)
                ys.append(y)
    assert xs and ys, "the exported frame has no picture"
    return min(xs), max(xs), min(ys), max(ys)


def _bar_right_edge(frame: object) -> int:
    """Right edge of the yellow progress bar, relative to the picture box."""

    raw, width, height, stride = _plane_bytes(frame)
    left, right, top, bottom = _picture_box(frame)
    band_top = top + (bottom - top) * 4 // 5
    edge = -1
    for y in range(band_top, bottom + 1):
        row = y * stride
        for x in range(left, right + 1):
            offset = row + x * 3
            if _is_bar_pixel(raw[offset], raw[offset + 1], raw[offset + 2]):
                edge = max(edge, x - left)
    assert edge >= 0, "the exported frame lost the progress bar"
    return edge


def _picture_luma(frame: object) -> float:
    """Mean luma of the picture area only (letterbox ignored)."""

    raw, width, height, stride = _plane_bytes(frame)
    left, right, top, bottom = _picture_box(frame)
    total = 0.0
    count = 0
    for y in range(top, bottom + 1):
        row = y * stride
        for x in range(left, right + 1):
            offset = row + x * 3
            total += (
                0.299 * raw[offset]
                + 0.587 * raw[offset + 1]
                + 0.114 * raw[offset + 2]
            )
            count += 1
    return total / count


def _pcm(path: Path) -> array:
    samples = array("h")
    with av.open(str(path)) as container:
        if not container.streams.audio:
            return samples
        resampler = av.AudioResampler(format="s16", layout="mono", rate=48_000)
        for decoded in container.decode(container.streams.audio[0]):
            for frame in resampler.resample(decoded):
                payload = bytes(frame.planes[0])[: frame.samples * 2]
                block = array("h")
                block.frombytes(payload)
                samples.extend(block)
        for frame in resampler.resample(None):
            payload = bytes(frame.planes[0])[: frame.samples * 2]
            block = array("h")
            block.frombytes(payload)
            samples.extend(block)
    return samples


def _tone_energy(samples: array, start: float, end: float, frequency: float) -> float:
    first = max(0, int(start * 48_000))
    last = min(len(samples), int(end * 48_000))
    window = samples[first:last]
    if not window:
        return 0.0
    coefficient = 2.0 * math.cos(2.0 * math.pi * frequency / 48_000)
    s1 = 0.0
    s2 = 0.0
    for value in window:
        s0 = value / 32_768.0 + coefficient * s1 - s2
        s2 = s1
        s1 = s0
    return math.hypot(
        s1 - s2 * math.cos(2 * math.pi * frequency / 48_000),
        s2 * math.sin(2 * math.pi * frequency / 48_000),
    )


def _rms(samples: array, start: float, end: float) -> float:
    first = max(0, int(start * 48_000))
    last = min(len(samples), int(end * 48_000))
    window = samples[first:last]
    if not window:
        return 0.0
    return math.sqrt(sum((value / 32_768.0) ** 2 for value in window) / len(window))


# ---------------------------------------------------------------------------
# Video mapping (progress bar = source frame index)
# ---------------------------------------------------------------------------


def test_speed_maps_exported_frames_through_the_source_bar(
    tmp_path: Path,
) -> None:
    one_x = _decode_frames(
        _export(
            tmp_path / "bar_1x.mp4",
            media_name=_BAR_FIXTURE,
            duration=_frames(6),
        )
    )
    assert len(one_x) == 6
    baseline = [_bar_right_edge(frame) for frame in one_x]
    # The bar grows monotonically with the source frame index.
    assert baseline == sorted(baseline)
    assert len(set(baseline)) == 6

    two_x = _decode_frames(
        _export(
            tmp_path / "bar_2x.mp4",
            media_name=_BAR_FIXTURE,
            duration=_frames(6),
            speed=Fraction(2),
        )
    )
    assert len(two_x) == 3
    for index, frame in enumerate(two_x):
        assert abs(_bar_right_edge(frame) - baseline[2 * index]) <= 2

    half_x = _decode_frames(
        _export(
            tmp_path / "bar_half.mp4",
            media_name=_BAR_FIXTURE,
            duration=_frames(6),
            speed=Fraction(1, 2),
        )
    )
    assert len(half_x) == 12
    for index, frame in enumerate(half_x):
        assert abs(_bar_right_edge(frame) - baseline[index // 2]) <= 2

    # Back at 1x the untouched source window exports every frame again.
    restored = _decode_frames(
        _export(
            tmp_path / "bar_1x_restored.mp4",
            media_name=_BAR_FIXTURE,
            duration=_frames(6),
            speed=Fraction(1),
        )
    )
    assert len(restored) == 6
    for index, frame in enumerate(restored):
        assert abs(_bar_right_edge(frame) - baseline[index]) <= 2


# ---------------------------------------------------------------------------
# A/V sync and pitch (tone burst + flash at every second)
# ---------------------------------------------------------------------------


def test_speed_keeps_av_sync_and_pitch_in_the_real_export(
    tmp_path: Path,
) -> None:
    one_x = _export(
        tmp_path / "av_1x.mp4",
        media_name=_AV_FIXTURE,
        duration=_frames(25),
        source_start=Time.seconds(1),
        audio=True,
    )
    one_x_frames = _decode_frames(one_x)
    one_x_pcm = _pcm(one_x)
    # The fixture flashes white and starts its 1 kHz burst at every second.
    assert len(one_x_frames) == 25
    assert _picture_luma(one_x_frames[0]) > 120
    assert _picture_luma(one_x_frames[2]) < 90
    assert _tone_energy(one_x_pcm, 0.0, 0.035, 1_000.0) > 0.05
    assert _rms(one_x_pcm, 0.2, 0.4) < 0.01

    two_x = _export(
        tmp_path / "av_2x.mp4",
        media_name=_AV_FIXTURE,
        duration=_frames(25),
        source_start=Time.seconds(1),
        speed=Fraction(2),
        audio=True,
    )
    two_x_frames = _decode_frames(two_x)
    two_x_pcm = _pcm(two_x)
    assert len(two_x_frames) == 12
    # Program 0 is still the first source frame: flash and burst stay aligned.
    assert _picture_luma(two_x_frames[0]) > 120
    assert _tone_energy(two_x_pcm, 0.0, 0.02, 1_000.0) > 0.02
    # Pitch is preserved: the burst is shorter but still 1 kHz, not 2 kHz.
    near = _tone_energy(two_x_pcm, 0.0, 0.03, 1_000.0)
    doubled = _tone_energy(two_x_pcm, 0.0, 0.03, 2_000.0)
    assert near > 4 * doubled
    # The burst is compressed by the speed and then the track is silent again.
    assert _rms(two_x_pcm, 0.1, 0.4) < 0.01

    half_x = _export(
        tmp_path / "av_half.mp4",
        media_name=_AV_FIXTURE,
        duration=_frames(25),
        source_start=Time.seconds(1),
        speed=Fraction(1, 2),
        audio=True,
    )
    half_frames = _decode_frames(half_x)
    half_pcm = _pcm(half_x)
    assert len(half_frames) == 50
    assert _picture_luma(half_frames[0]) > 120
    assert _tone_energy(half_pcm, 0.0, 0.06, 1_000.0) > 0.05
    assert _tone_energy(half_pcm, 0.0, 0.06, 2_000.0) * 4 < _tone_energy(
        half_pcm, 0.0, 0.06, 1_000.0
    )
    assert _rms(half_pcm, 0.3, 0.6) < 0.01


# ---------------------------------------------------------------------------
# Freeze frame
# ---------------------------------------------------------------------------


def _freeze_project(*, duration: Time, freeze: Time):
    project, timeline_id = make_backend_project(
        media_name=_AV_FIXTURE,
        audio_index=_AV_BINDING[0],
        audio_format_id=_AV_BINDING[1],
        audio_rate=48_000,
        duration=duration,
        source_start=Time.seconds(1),
    )
    editor = project.edit_timeline(timeline_id)
    editor.create_freeze_frame(
        "video-left",
        Time.zero(),
        freeze,
        new_clip_id="freeze-clip",
        new_element_id="freeze-element",
        right_clip_id="freeze-right",
        new_right_element_ids=("freeze-right-video", "freeze-right-audio"),
    )
    return project, timeline_id


def test_freeze_holds_one_frame_and_silences_the_interval(
    tmp_path: Path,
) -> None:
    baseline = _export(
        tmp_path / "freeze_baseline.mp4",
        media_name=_AV_FIXTURE,
        duration=_frames(25),
        source_start=Time.seconds(1),
        audio=True,
    )
    baseline_frames = _decode_frames(baseline)
    baseline_pcm = _pcm(baseline)
    assert _picture_luma(baseline_frames[0]) > 120
    assert _tone_energy(baseline_pcm, 0.0, 0.035, 1_000.0) > 0.05

    project, timeline_id = _freeze_project(
        duration=_frames(25), freeze=_frames(10)
    )
    request = make_backend_request(project, timeline_id, tmp_path / "freeze.mp4")
    exported = export_with_pyav(request).target_path
    frames = _decode_frames(exported)
    pcm = _pcm(exported)

    # The freeze occupies [0, 0.4s); the original Clip follows it untouched.
    assert len(frames) == 35
    held = {
        _plane_bytes(frame)[0] for frame in frames[:10]
    }
    assert len(held) == 1
    assert _picture_luma(frames[0]) > 120
    # The interval carries no audio at all, and the burst is not looped.
    assert _rms(pcm, 0.0, 0.38) < 0.005
    # The tail resumes the original mapping right after the freeze.
    assert _picture_luma(frames[10]) > 120
    assert _tone_energy(pcm, 0.40, 0.435, 1_000.0) > 0.05


# ---------------------------------------------------------------------------
# Speed + transition
# ---------------------------------------------------------------------------


def _transition_project(*, speed: Fraction):
    project, timeline_id = make_backend_project(
        media_name="export_bt709_multistream.mp4",
        audio_index=None,
        duration=_frames(10),
        speed=speed,
    )
    program_duration = project.timeline.get_clip("video-left").timeline_range
    cut = program_duration.end
    right_duration = _frames(10)
    gradient = VideoElement(
        "video-right-element",
        "asset-selected",
        "video-selected",
        TimeRange(_frames(20), right_duration),
        TimeRange(Time.zero(), right_duration),
    )
    editor = project.edit_timeline(timeline_id)
    editor.insert_clip(
        "v1",
        Clip(
            "video-right",
            "video-right",
            TimeRange(cut, right_duration),
            (gradient,),
            primary_element_id=gradient.id,
            compositing=ClipCompositing(),
        ),
    )
    transition = Transition(
        "transition-speed",
        TransitionKind.CROSS_DISSOLVE,
        "v1",
        "video-left",
        4,
        TransitionAlignment.CENTER,
        right_clip_id="video-right",
    )
    timeline = project.timeline
    project._replace_timeline(
        Timeline(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(transition,),
        )
    )
    return project, timeline_id, cut


def _center_rgb(frame: object) -> tuple[int, int, int]:
    raw, width, height, stride = _plane_bytes(frame)
    offset = (height // 2) * stride + (width // 2) * 3
    return (raw[offset], raw[offset + 1], raw[offset + 2])


def test_speed_clip_participates_in_a_cross_dissolve_export(
    tmp_path: Path,
) -> None:
    one_x_project, one_x_timeline, one_x_cut = _transition_project(
        speed=Fraction(1)
    )
    one_x = export_with_pyav(
        make_backend_request(
            one_x_project, one_x_timeline, tmp_path / "trans_1x.mp4"
        )
    ).target_path
    one_x_frames = _decode_frames(one_x)
    one_x_mid_index = one_x_cut.to_fraction() * _RATE.numerator
    one_x_mid = _center_rgb(one_x_frames[4])
    del one_x_mid_index

    two_x_project, two_x_timeline, two_x_cut = _transition_project(
        speed=Fraction(2)
    )
    assert two_x_cut == _frames(5)
    two_x = export_with_pyav(
        make_backend_request(
            two_x_project, two_x_timeline, tmp_path / "trans_2x.mp4"
        )
    ).target_path
    two_x_frames = _decode_frames(two_x)
    two_x_mid = _center_rgb(two_x_frames[4])

    # Both exports complete with the same transition geometry, but the outgoing
    # side now plays the mapped (2x) source frames, so the blend differs.
    assert len(one_x_frames) >= 14
    assert len(two_x_frames) >= 9
    assert one_x_mid != two_x_mid
    # The midpoint is a real blend of two different layers, not one layer.
    outgoing = _center_rgb(one_x_frames[0])
    incoming = _center_rgb(two_x_frames[-1])
    for channel in range(3):
        low = min(outgoing[channel], incoming[channel])
        high = max(outgoing[channel], incoming[channel])
        assert low - 12 <= one_x_mid[channel] <= high + 12
        assert low - 12 <= two_x_mid[channel] <= high + 12


def _fade_speed_project() -> tuple[Project, str]:
    """One 100-frame source Clip at 2x plus a centered fade-to-color."""

    project, timeline_id = make_backend_project(
        media_name="export_bt709_multistream.mp4",
        audio_index=None,
        duration=_frames(100),
        speed=Fraction(2),
    )
    timeline = project.timeline
    transition = Transition(
        "fade-speed",
        TransitionKind.FADE_TO_COLOR,
        "v1",
        "video-left",
        10,
        TransitionAlignment.CENTER,
        color=TransitionColor(10, 20, 30),
    )
    project._replace_timeline(
        Timeline(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(transition,),
        )
    )
    return project, timeline_id


def test_speed_clip_maps_fade_transition_frames_in_the_real_export(
    tmp_path: Path,
) -> None:
    """A fade layer must show the time-mapped source frame, not the 1x frame."""

    plain = _decode_frames(
        _export(
            tmp_path / "fade_plain_2x.mp4",
            media_name="export_bt709_multistream.mp4",
            duration=_frames(100),
            speed=Fraction(2),
        )
    )
    assert len(plain) == 50

    project, timeline_id = _fade_speed_project()
    faded = _decode_frames(
        export_with_pyav(
            make_backend_request(
                project, timeline_id, tmp_path / "fade_speed_2x.mp4"
            )
        ).target_path
    )
    assert len(faded) == 50

    # The first fade frame carries the full picture weight, so it must show the
    # same 2x source frame as the un-transitioned export at that Program time.
    # The previous 1x mapping showed the source frame at Program frame 20.
    mapped = _picture_luma(plain[40])
    transitioned = _picture_luma(faded[40])
    unmapped = _picture_luma(plain[20])
    assert abs(transitioned - mapped) <= 3.0
    assert abs(transitioned - unmapped) > 10.0
