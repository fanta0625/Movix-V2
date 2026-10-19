"""Real PyAV Export consumes the same four-mode shared compositor.

The offline backend decodes each ordered layer, calls the one shared
``movix.media` compositor and only then encodes. This test exports overlapping
video layers at a middle frame and compares the decoded output with the shared
compositor fed by PyAV-decoded copies of the exact source frames.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av
import pytest

from movix.core import (
    ClipBlendMode,
    ClipCompositing,
    ClipTransform,
    ConformPolicy,
    FrameRate,
    ProgramCanvas,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
)
from movix.core._clip import Clip, VideoElement
from movix.export import export_with_pyav
from movix.media import CanvasCompositorLayer, compose_program_canvas_layers
from tests.export.backend_support import (
    MEDIA_ROOT,
    make_backend_project,
    make_backend_request,
)

_DURATION = Time.frames(6, FrameRate(25))
_TOP_SOURCE_START = Time.seconds(Fraction(1, 5))
_MEDIA_NAME = "export_bt709_multistream.mp4"


def _tight_rgb24(rgb: object) -> bytes:
    width = rgb.width * 3
    plane = rgb.planes[0]
    payload = bytes(plane)
    output = bytearray()
    for row in range(rgb.height):
        start = row * plane.line_size
        output.extend(payload[start : start + width])
    return bytes(output)


def _fixture_frames(indexes: tuple[int, ...]) -> dict[int, bytes]:
    with av.open(str(MEDIA_ROOT / _MEDIA_NAME)) as container:
        frames = list(container.decode(container.streams.video[0]))
    return {
        index: _tight_rgb24(frames[index].reformat(format="rgb24"))
        for index in indexes
    }


def _export(blend: ClipBlendMode, target: Path) -> Path:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_DURATION,
    )
    editor = project.edit_timeline(timeline_id)
    top_track = editor.add_track(
        track_id="v2", name="V2", kind=TrackKind.MEDIA
    )
    element = VideoElement(
        "top-element",
        "asset-selected",
        "video-selected",
        TimeRange(_TOP_SOURCE_START, _DURATION),
        TimeRange(Time.zero(), _DURATION),
        ConformPolicy.NONE,
    )
    editor.insert_clip(
        top_track.id,
        Clip(
            "top-video",
            "top-video",
            TimeRange(Time.zero(), _DURATION),
            (element,),
            primary_element_id=element.id,
            compositing=ClipCompositing(blend_mode=blend),
        ),
    )
    request = make_backend_request(project, timeline_id, target)
    return export_with_pyav(request).target_path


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


def _expected_center(blend: ClipBlendMode) -> tuple[int, int, int]:
    # Middle export frame 2 samples bottom frame 2 and top frame 7.
    frames = _fixture_frames((2, 7))
    layers = (
        CanvasCompositorLayer(
            frames[2],
            160,
            96,
            VideoDisplayTransform(),
            Fraction(1, 1),
            ClipTransform(),
            Fraction(1),
            ClipBlendMode.NORMAL,
        ),
        CanvasCompositorLayer(
            frames[7],
            160,
            96,
            VideoDisplayTransform(),
            Fraction(1, 1),
            ClipTransform(),
            Fraction(1),
            blend,
        ),
    )
    canvas = compose_program_canvas_layers(
        ProgramCanvas(1_920, 1_080, Fraction(1, 1)), layers
    )
    offset = (1_080 // 2) * 1_920 * 3 + (1_920 // 2) * 3
    return tuple(canvas[offset : offset + 3])  # type: ignore[return-value]


def _distance(left: tuple[int, int, int], right: tuple[int, int, int]) -> int:
    return max(abs(a - b) for a, b in zip(left, right))


@pytest.mark.parametrize(
    "blend",
    (
        ClipBlendMode.NORMAL,
        ClipBlendMode.MULTIPLY,
        ClipBlendMode.SCREEN,
        ClipBlendMode.OVERLAY,
    ),
)
def test_export_middle_frame_matches_shared_blend(
    tmp_path: Path, blend: ClipBlendMode
) -> None:
    path = _export(blend, tmp_path / f"blend-{blend.value}.mp4")
    actual = _output_center(path, 2)
    expected = _expected_center(blend)
    # RGB24 -> BT.709 limited yuv420p -> H.264 -> RGB24 loses a bounded amount;
    # a Normal fallback would be far outside this channel tolerance.
    assert _distance(actual, expected) <= 12, (blend, actual, expected)


def test_export_modes_are_not_a_normal_fallback(tmp_path: Path) -> None:
    outs = {
        blend: _output_center(
            _export(blend, tmp_path / f"mode-{blend.value}.mp4"), 2
        )
        for blend in (
            ClipBlendMode.NORMAL,
            ClipBlendMode.MULTIPLY,
            ClipBlendMode.SCREEN,
            ClipBlendMode.OVERLAY,
        )
    }
    normal = outs[ClipBlendMode.NORMAL]
    assert _distance(outs[ClipBlendMode.MULTIPLY], normal) > 15
    assert _distance(outs[ClipBlendMode.SCREEN], normal) > 15
    assert _distance(outs[ClipBlendMode.OVERLAY], normal) > 15
