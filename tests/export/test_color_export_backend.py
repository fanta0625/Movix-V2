"""Real PyAV Export applies the Clip grade and declares BT.709 limited."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av
import pytest

from movix.core import (
    Clip,
    ClipColorAdjustments,
    ClipCompositing,
    ClipTransform,
    FrameRate,
    ProgramCanvas,
    Time,
    VideoDisplayTransform,
)
from movix.export import export_with_pyav
from movix.export._pyav_backend import _Rgb24LayerConverter, _source_range_state
from movix.export.validation import SourceColorFieldState
from movix.media import CanvasCompositorLayer, compose_program_canvas_layers
from tests.export.backend_support import (
    MEDIA_ROOT,
    make_backend_project,
    make_backend_request,
)

_DURATION = Time.frames(6, FrameRate(25))
_MEDIA_NAME = "export_bt709_multistream.mp4"
_GRADE = ClipColorAdjustments(
    exposure_stops=Fraction(2),
    saturation=Fraction(1, 2),
)


def _tight_rgb24(frame: object) -> bytes:
    width = frame.width * 3
    plane = frame.planes[0]
    payload = bytes(plane)
    output = bytearray()
    for row in range(frame.height):
        start = row * plane.line_size
        output.extend(payload[start : start + width])
    return bytes(output)


@pytest.mark.parametrize("pixel_format", ("yuv420p", "yuvj420p"))
@pytest.mark.parametrize("level", (0, 16, 128, 218, 235, 255))
def test_full_range_source_preserves_gray_levels(
    pixel_format: str, level: int
) -> None:
    frame = av.VideoFrame(64, 64, pixel_format)
    frame.time_base = Fraction(1, 25)
    frame.color_range = 2
    for plane, code in zip(frame.planes, (level, 128, 128)):
        plane.update(bytes([code]) * plane.buffer_size)
    assert _source_range_state(2, pixel_format) is SourceColorFieldState.TARGET
    converter = _Rgb24LayerConverter(av, frame)
    assert _tight_rgb24(converter.convert(frame)) == bytes([level]) * (64 * 64 * 3)


def _source_frames(indexes: tuple[int, ...]) -> dict[int, bytes]:
    with av.open(str(MEDIA_ROOT / _MEDIA_NAME)) as container:
        frames = list(container.decode(container.streams.video[0]))
    return {
        index: _tight_rgb24(frames[index].reformat(format="rgb24"))
        for index in indexes
    }


def _graded_project(color: ClipColorAdjustments):
    project, timeline_id = make_backend_project(
        audio_index=None, duration=_DURATION
    )
    editor = project.edit_timeline(timeline_id)
    clip = project.timeline.get_clip("video-left")
    editor.remove_clip(clip.id)
    editor.insert_clip(
        "v1",
        Clip(
            clip.id,
            clip.name,
            clip.timeline_range,
            clip.elements,
            primary_element_id=clip.primary_element_id,
            compositing=ClipCompositing(),
            color=color,
        ),
    )
    return project, timeline_id


def _export(target: Path, color: ClipColorAdjustments) -> tuple[Path, object]:
    project, timeline_id = _graded_project(color)
    request = make_backend_request(project, timeline_id, target)
    plan = request.plan
    path = export_with_pyav(request).target_path
    return path, plan


def _output_center(path: Path, frame_index: int) -> tuple[int, int, int]:
    with av.open(str(path)) as container:
        frames = list(container.decode(container.streams.video[0]))
    rgb = frames[frame_index].reformat(format="rgb24")
    plane = rgb.planes[0]
    x = rgb.width // 2
    y = rgb.height // 2
    payload = bytes(plane)
    offset = y * plane.line_size + x * 3
    return tuple(payload[offset : offset + 3])  # type: ignore[return-value]


def _expected_center(color: ClipColorAdjustments) -> tuple[int, int, int]:
    # Middle export frame 2 samples source frame 2.
    frames = _source_frames((2,))
    layer = CanvasCompositorLayer(
        frames[2],
        160,
        96,
        VideoDisplayTransform(),
        Fraction(1),
        ClipTransform(),
        Fraction(1),
        color=color,
    )
    canvas = compose_program_canvas_layers(
        ProgramCanvas(1_920, 1_080, Fraction(1)), (layer,)
    )
    offset = (1_080 // 2) * 1_920 * 3 + (1_920 // 2) * 3
    return tuple(canvas[offset : offset + 3])  # type: ignore[return-value]


def _distance(left, right) -> int:
    return max(abs(a - b) for a, b in zip(left, right))


def test_export_freezes_and_applies_the_clip_grade(tmp_path: Path) -> None:
    path, plan = _export(tmp_path / "graded.mp4", _GRADE)

    source = next(
        segment.video_layers[0]
        for segment in plan.segments
        if segment.video_layers
    )
    assert source.color == _GRADE
    actual = _output_center(path, 2)
    expected = _expected_center(_GRADE)
    assert _distance(actual, expected) <= 14, (actual, expected)


def test_export_grade_changes_pixels_from_neutral(tmp_path: Path) -> None:
    graded, _plan = _export(tmp_path / "graded.mp4", _GRADE)
    neutral, _plan2 = _export(
        tmp_path / "neutral.mp4", ClipColorAdjustments()
    )
    assert _distance(
        _output_center(graded, 2), _output_center(neutral, 2)
    ) > 25


def test_output_file_declares_bt709_limited_metadata(tmp_path: Path) -> None:
    path, _plan = _export(tmp_path / "metadata.mp4", _GRADE)
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        context = stream.codec_context
        assert context.color_primaries == 1
        assert context.color_trc == 1
        assert context.colorspace == 1
        assert context.color_range == 1
        assert context.width == 1_920
        assert context.height == 1_080
