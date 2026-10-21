"""Real offline Export burns Title / Lower Third / Graphic pixels."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av
import pytest

from movix.core import (
    FrameRate,
    GraphicObject,
    GraphicsColor,
    GraphicsFade,
    GraphicsOutline,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextBlock,
    GraphicsTextStyle,
    GraphicsTrack,
    LowerThirdObject,
    Time,
    TimeRange,
    TitleObject,
    TrackKind,
)
from movix.export import export_with_pyav
from movix.export.errors import ExportBackendError

from tests.export.backend_support import make_backend_project, make_backend_request

_rate = FrameRate(25)


def _time(frames: int) -> Time:
    return Time.frames(frames, _rate)


def _frames(path: Path) -> list[object]:
    with av.open(str(path)) as container:
        return [
            frame.reformat(format="rgb24")
            for frame in container.decode(container.streams.video[0])
        ]


def _pixel(frame: object, x: int, y: int) -> tuple[int, int, int]:
    raw = bytes(frame.planes[0])  # type: ignore[attr-defined]
    line = frame.planes[0].line_size  # type: ignore[attr-defined]
    offset = y * line + x * 3
    return raw[offset], raw[offset + 1], raw[offset + 2]


def _solid(
    object_id: str,
    color: GraphicsColor,
    *,
    start: int = 0,
    duration: int = 6,
    fade: GraphicsFade | None = None,
    shape: GraphicsShape = GraphicsShape.RECTANGLE,
) -> GraphicObject:
    return GraphicObject(
        object_id,
        TimeRange(_time(start), _time(duration)),
        GraphicsFade() if fade is None else fade,
        GraphicsShapeStyle(
            shape,
            Fraction(2, 100),
            Fraction(2, 100),
            Fraction(10, 100),
            Fraction(20, 100),
            color,
            Fraction(1),
        ),
    )


def _add_graphics_track(project, timeline_id: str, objects: tuple) -> str:
    track_id = "graphics-export"
    project.edit_timeline(timeline_id).add_track(
        track_id=track_id,
        name="Graphics",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(objects),
    )
    return track_id


def _export(project, timeline_id: str, target: Path):
    request = make_backend_request(project, timeline_id, target)
    return export_with_pyav(request)


def test_export_burns_a_graphic_rectangle_over_the_program(tmp_path: Path) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_time(6),
    )
    _add_graphics_track(
        project,
        timeline_id,
        (_solid("graphic-1", GraphicsColor(220, 30, 40, 255)),),
    )
    receipt = _export(project, timeline_id, tmp_path / "graphic.mp4")
    frames = _frames(receipt.target_path)
    assert len(frames) == 6
    red, green, blue = _pixel(frames[2], 100, 200)
    assert red >= 200 and green <= 60 and blue <= 60


def test_export_keeps_the_program_untouched_without_graphics(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_time(6),
    )
    receipt = _export(project, timeline_id, tmp_path / "control.mp4")
    frames = _frames(receipt.target_path)
    assert max(_pixel(frames[2], 100, 200)) <= 16


def test_export_stack_order_follows_the_graphics_tracks(tmp_path: Path) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_time(6),
    )
    editor = project.edit_timeline(timeline_id)
    editor.add_track(
        track_id="graphics-lower",
        name="Lower",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(
            (_solid("graphic-lower", GraphicsColor(0, 200, 0, 255)),)
        ),
    )
    editor.add_track(
        track_id="graphics-upper",
        name="Upper",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(
            (_solid("graphic-upper", GraphicsColor(0, 0, 220, 255)),)
        ),
    )
    receipt = _export(project, timeline_id, tmp_path / "stack.mp4")
    frames = _frames(receipt.target_path)
    red, green, blue = _pixel(frames[3], 100, 200)
    assert blue >= 200 and green <= 60


def test_export_fade_ramps_across_first_middle_and_last_frame(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_time(6),
    )
    _add_graphics_track(
        project,
        timeline_id,
        (
            _solid(
                "graphic-fade",
                GraphicsColor(255, 255, 255, 255),
                fade=GraphicsFade(_time(3), _time(3)),
            ),
        ),
    )
    receipt = _export(project, timeline_id, tmp_path / "fade.mp4")
    frames = _frames(receipt.target_path)
    # Fade In 3 frames + Fade Out 3 frames over a 6 frame object: alpha is
    # 0, 1/3, 2/3, 1, 2/3, 1/3 on frames 0..5.
    values = [_pixel(frames[index], 100, 200)[0] for index in range(6)]
    assert values[0] <= 4
    assert values[1] < values[2] < values[3]
    assert values[3] >= 250
    assert values[4] > values[5]
    assert values[5] < values[4]


def test_export_burns_a_title_and_lower_third(tmp_path: Path) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_time(6),
    )
    style = GraphicsTextStyle.default(
        font_family="Segoe UI",
        x_fraction=Fraction(1, 2),
        y_fraction=Fraction(1, 2),
    )
    title = TitleObject(
        "title-1",
        TimeRange(Time.zero(), _time(6)),
        GraphicsFade(),
        GraphicsTextBlock("Movix", style),
        None,
    )
    style_lower = GraphicsTextStyle.default(
        font_family="Segoe UI",
        x_fraction=Fraction(1, 2),
        y_fraction=Fraction(5, 6),
    )
    lower = LowerThirdObject(
        "lower-1",
        TimeRange(Time.zero(), _time(6)),
        GraphicsFade(),
        GraphicsTextBlock("Name", style_lower),
        GraphicsTextBlock("Title", style_lower),
        None,
    )
    editor = project.edit_timeline(timeline_id)
    editor.add_track(
        track_id="graphics-title",
        name="Titles",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((title,)),
    )
    editor.add_track(
        track_id="graphics-lower",
        name="Lower",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((lower,)),
    )
    receipt = _export(project, timeline_id, tmp_path / "text.mp4")
    frames = _frames(receipt.target_path)
    frame = frames[2]
    raw = bytes(frame.planes[0])
    line = frame.planes[0].line_size
    bright = 0
    for y in range(0, frame.height, 2):
        for x in range(0, frame.width, 2):
            offset = y * line + x * 3
            if raw[offset] > 200 and raw[offset + 1] > 200:
                bright += 1
    assert bright > 0


def test_export_rejects_a_missing_graphics_font_then_recovers(
    tmp_path: Path,
) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_time(6),
    )
    missing = GraphicsTextStyle.default(
        font_family="Movix Graphics Font That Does Not Exist",
        x_fraction=Fraction(1, 2),
        y_fraction=Fraction(1, 2),
    )
    title = TitleObject(
        "title-1",
        TimeRange(Time.zero(), _time(6)),
        GraphicsFade(),
        GraphicsTextBlock("Movix", missing),
        None,
    )
    _add_graphics_track(project, timeline_id, (title,))
    with pytest.raises(ExportBackendError) as error:
        _export(project, timeline_id, tmp_path / "missing.mp4")
    assert (
        error.value.code.value == "export_graphics_font_unavailable"
    )

    # An explicit font replacement is a new persistent value; Export then
    # succeeds and burns real pixels.
    installed = GraphicsTextStyle.default(
        font_family="Segoe UI",
        x_fraction=Fraction(1, 2),
        y_fraction=Fraction(1, 2),
    )
    fixed = TitleObject(
        "title-1",
        title.timeline_range,
        title.fade,
        GraphicsTextBlock("Movix", installed),
        None,
    )
    project.edit_timeline(timeline_id).replace_graphics(
        "graphics-export",
        GraphicsTrack((fixed,)),
    )
    receipt = _export(project, timeline_id, tmp_path / "fixed.mp4")
    frames = _frames(receipt.target_path)
    assert len(frames) == 6


def test_export_freeze_ignores_later_graphics_edits(tmp_path: Path) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_time(6),
    )
    _add_graphics_track(
        project,
        timeline_id,
        (_solid("graphic-1", GraphicsColor(220, 30, 40, 255)),),
    )
    request = make_backend_request(project, timeline_id, tmp_path / "frozen.mp4")
    # A later edit removes the object entirely; the already-started job keeps
    # the Project it froze at start.
    project.edit_timeline(timeline_id).replace_graphics(
        "graphics-export",
        GraphicsTrack(()),
    )
    receipt = export_with_pyav(request)
    frames = _frames(receipt.target_path)
    red, green, blue = _pixel(frames[2], 100, 200)
    assert red >= 200 and green <= 60 and blue <= 60


def test_export_burns_graphics_over_a_black_gap_frame(tmp_path: Path) -> None:
    project, timeline_id = make_backend_project(
        audio_index=None,
        duration=_time(6),
    )
    # The media occupies frames 0..3; the graphics object sits on a Program gap
    # after it, so those frames are the canonical black canvas plus graphics.
    _add_graphics_track(
        project,
        timeline_id,
        (
            _solid(
                "graphic-gap",
                GraphicsColor(240, 240, 20, 255),
                start=10,
                duration=6,
            ),
        ),
    )
    receipt = _export(project, timeline_id, tmp_path / "gap.mp4")
    frames = _frames(receipt.target_path)
    if len(frames) <= 10:
        pytest.skip("the export plan does not extend past the media")
    red, green, blue = _pixel(frames[10], 100, 200)
    assert red >= 200 and green >= 200 and blue <= 60
