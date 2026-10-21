"""Shared Title / Graphics rasterizer: text, shapes, alpha and reliability."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    FrameRate,
    GraphicObject,
    GraphicsColor,
    GraphicsFade,
    GraphicsFont,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextBlock,
    GraphicsTextStyle,
    LowerThirdObject,
    ProgramCanvas,
    Time,
    TimeRange,
    TitleObject,
    graphics_fade_alpha,
)
from movix.media import (
    GraphicsObjectPaint,
    GraphicsPaint,
    caption_font_families,
    graphics_display_raster_size,
    graphics_font_reliability,
    paint_graphics_on_canvas,
    paint_graphics_preview_on_canvas,
    resolve_graphics_fonts_for_preview,
)

_rate = FrameRate(25)
_CANVAS = ProgramCanvas(128, 72, Fraction(1))


def _time(frames: int) -> Time:
    return Time.frames(frames, _rate)


def _range(duration: int = 25) -> TimeRange:
    return TimeRange(Time.zero(), _time(duration))


def _latin_family() -> str:
    families = caption_font_families()
    for candidate in ("Segoe UI", "Arial", "Calibri", "DejaVu Sans"):
        if candidate in families:
            return candidate
    return families[0]


def _style(
    *,
    family: str | None = None,
    x: Fraction = Fraction(1, 2),
    y: Fraction = Fraction(1, 4),
    size: Fraction = Fraction(1, 8),
) -> GraphicsTextStyle:
    base = GraphicsTextStyle.default(
        font_family=family or _latin_family(),
        x_fraction=x,
        y_fraction=y,
    )
    return type(base)(
        font=base.font,
        size_fraction=size,
        color=base.color,
        alignment=base.alignment,
        line_spacing=base.line_spacing,
        letter_spacing=base.letter_spacing,
        outline=base.outline,
        shadow=base.shadow,
        x_fraction=base.x_fraction,
        y_fraction=base.y_fraction,
        max_width_fraction=base.max_width_fraction,
    )


def _rectangle(color: GraphicsColor = GraphicsColor(0, 0, 255, 255)) -> GraphicsShapeStyle:
    return GraphicsShapeStyle(
        GraphicsShape.RECTANGLE,
        Fraction(0, 1),
        Fraction(0, 1),
        Fraction(1, 2),
        Fraction(1, 1),
        color,
    )


def _title(text: str = "Movix", **kwargs: object) -> TitleObject:
    style = _style(**kwargs)  # type: ignore[arg-type]
    return TitleObject(
        "title-1",
        _range(),
        GraphicsFade(),
        GraphicsTextBlock(text, style),
        _rectangle(),
    )


def _paint(*items: GraphicsObjectPaint) -> GraphicsPaint:
    return GraphicsPaint(objects=tuple(items))


def _pixel(payload: bytes, canvas: ProgramCanvas, x: int, y: int) -> tuple[int, int, int]:
    width, _ = graphics_display_raster_size(canvas)
    offset = (y * width + x) * 3
    return payload[offset], payload[offset + 1], payload[offset + 2]


def _canvas_bytes(canvas: ProgramCanvas) -> bytes:
    width, height = graphics_display_raster_size(canvas)
    return bytes(width * height * 3)


def test_title_paints_background_and_visible_text() -> None:
    canvas = _CANVAS
    title = _title("Hi")
    painted, report = paint_graphics_on_canvas(
        _canvas_bytes(canvas),
        canvas,
        _paint(GraphicsObjectPaint(title, Fraction(1))),
    )
    assert report.painted_objects == 1
    assert report.used_fallback is False
    assert _pixel(painted, canvas, 2, 60) == (0, 0, 255)
    assert _pixel(painted, canvas, 120, 2) == (0, 0, 0)
    white = sum(
        1
        for index in range(0, len(painted), 3)
        if painted[index] > 200 and painted[index + 1] > 200
    )
    assert white > 0


def test_fade_alpha_changes_the_painted_pixels() -> None:
    canvas = _CANVAS
    graphic = GraphicObject(
        "graphic-1",
        _range(),
        GraphicsFade(_time(10), Time.zero()),
        GraphicsShapeStyle.solid(GraphicsColor(255, 0, 0, 255)),
    )
    full, _ = paint_graphics_on_canvas(
        _canvas_bytes(canvas),
        canvas,
        _paint(GraphicsObjectPaint(graphic, Fraction(1))),
    )
    half, _ = paint_graphics_on_canvas(
        _canvas_bytes(canvas),
        canvas,
        _paint(GraphicsObjectPaint(graphic, Fraction(1, 2))),
    )
    assert _pixel(full, canvas, 10, 10) == (255, 0, 0)
    red, green, blue = _pixel(half, canvas, 10, 10)
    assert (red, green, blue) == (128, 0, 0)


def test_lower_third_paints_both_lines() -> None:
    lower = LowerThirdObject(
        "lower-1",
        _range(),
        GraphicsFade(),
        GraphicsTextBlock("Name", _style(y=Fraction(1, 4))),
        GraphicsTextBlock("Title", _style(y=Fraction(3, 4))),
        None,
    )
    painted, report = paint_graphics_on_canvas(
        _canvas_bytes(_CANVAS),
        _CANVAS,
        _paint(GraphicsObjectPaint(lower, Fraction(1))),
    )
    assert report.painted_objects == 1
    rows = set()
    width, _ = graphics_display_raster_size(_CANVAS)
    for index in range(0, len(painted), 3):
        if painted[index] > 200:
            rows.add((index // 3) // width)
    assert rows, "expected painted glyph rows"
    assert max(rows) - min(rows) > 4


def test_graphic_shapes_render_rectangle_ellipse_and_solid() -> None:
    canvas = _CANVAS
    width, height = graphics_display_raster_size(canvas)
    for kind in (GraphicsShape.RECTANGLE, GraphicsShape.ELLIPSE):
        shape = GraphicsShapeStyle(
            kind,
            Fraction(1, 4),
            Fraction(1, 4),
            Fraction(1, 2),
            Fraction(1, 2),
            GraphicsColor(0, 255, 0, 200),
        )
        graphic = GraphicObject("graphic-1", _range(), GraphicsFade(), shape)
        painted, report = paint_graphics_on_canvas(
            _canvas_bytes(canvas),
            canvas,
            _paint(GraphicsObjectPaint(graphic, Fraction(1))),
        )
        assert report.painted_objects == 1
        assert _pixel(painted, canvas, width // 2, height // 2) != (0, 0, 0)
        if kind is GraphicsShape.ELLIPSE:
            assert _pixel(painted, canvas, width // 4, height // 4) == (0, 0, 0)

    solid = GraphicObject(
        "graphic-2",
        _range(),
        GraphicsFade(),
        GraphicsShapeStyle.solid(GraphicsColor(9, 9, 9, 255)),
    )
    painted, _ = paint_graphics_on_canvas(
        _canvas_bytes(canvas),
        canvas,
        _paint(GraphicsObjectPaint(solid, Fraction(1))),
    )
    assert _pixel(painted, canvas, 0, 0) == (9, 9, 9)
    assert _pixel(painted, canvas, width - 1, height - 1) == (9, 9, 9)


def test_objects_are_painted_in_stack_order() -> None:
    canvas = _CANVAS
    back = GraphicObject(
        "graphic-back",
        _range(),
        GraphicsFade(),
        GraphicsShapeStyle.solid(GraphicsColor(255, 0, 0, 255)),
    )
    front = GraphicObject(
        "graphic-front",
        _range(),
        GraphicsFade(),
        GraphicsShapeStyle(
            GraphicsShape.RECTANGLE,
            Fraction(0, 1),
            Fraction(0, 1),
            Fraction(1, 2),
            Fraction(1, 2),
            GraphicsColor(0, 0, 255, 255),
        ),
    )
    painted, _ = paint_graphics_on_canvas(
        _canvas_bytes(canvas),
        canvas,
        _paint(
            GraphicsObjectPaint(back, Fraction(1)),
            GraphicsObjectPaint(front, Fraction(1)),
        ),
    )
    assert _pixel(painted, canvas, 2, 2) == (0, 0, 255)
    assert _pixel(painted, canvas, 100, 60) == (255, 0, 0)


def test_missing_glyphs_are_reported_without_substitution() -> None:
    families = caption_font_families()
    latin = None
    for candidate in ("Arial", "Segoe UI", "Calibri"):
        if candidate not in families:
            continue
        reliability = graphics_font_reliability(
            _paint(
                GraphicsObjectPaint(
                    _title("中文", family=candidate),
                    Fraction(1),
                )
            )
        )
        if reliability and reliability[0].missing_glyphs:
            latin = candidate
            break
    if latin is None:
        return
    title = _title("中文", family=latin)
    painted, report = paint_graphics_on_canvas(
        _canvas_bytes(_CANVAS),
        _CANVAS,
        _paint(GraphicsObjectPaint(title, Fraction(1))),
    )
    assert report.used_fallback is False
    assert report.missing_glyphs
    white = sum(
        1 for index in range(0, len(painted), 3) if painted[index] > 200
    )
    assert white == 0


def test_missing_family_is_reported_and_replaced_for_preview() -> None:
    title = _title("Movix", family="Movix Graphics Font That Does Not Exist")
    paint = _paint(GraphicsObjectPaint(title, Fraction(1)))
    reliability = graphics_font_reliability(paint)
    assert reliability[0].available is False

    preview = resolve_graphics_fonts_for_preview(paint)
    assert preview.restricted is True
    assert preview.resolutions[0].substituted is True
    effective = preview.resolutions[0].effective
    assert effective.family != "Movix Graphics Font That Does Not Exist"
    painted, report = paint_graphics_preview_on_canvas(
        _canvas_bytes(_CANVAS),
        _CANVAS,
        preview,
    )
    assert report.painted_objects == 1
    white = sum(
        1 for index in range(0, len(painted), 3) if painted[index] > 200
    )
    assert white > 0


def test_available_font_is_not_substituted() -> None:
    paint = _paint(
        GraphicsObjectPaint(_title("Movix"), Fraction(1)),
    )
    preview = resolve_graphics_fonts_for_preview(paint)
    assert preview.restricted is False
    assert preview.resolutions[0].substituted is False


def test_rendering_is_deterministic_for_identical_input() -> None:
    paint = _paint(GraphicsObjectPaint(_title("Movix"), Fraction(1)))
    first, _ = paint_graphics_on_canvas(_canvas_bytes(_CANVAS), _CANVAS, paint)
    second, _ = paint_graphics_on_canvas(_canvas_bytes(_CANVAS), _CANVAS, paint)
    assert first == second


def test_canvas_size_mismatch_is_rejected() -> None:
    import pytest

    from movix.media import MediaError

    with pytest.raises(MediaError):
        paint_graphics_on_canvas(
            b"",
            _CANVAS,
            _paint(GraphicsObjectPaint(_title(), Fraction(1))),
        )


def test_fade_policy_is_shared_with_the_renderer() -> None:
    graphic = GraphicObject(
        "graphic-1",
        _range(25),
        GraphicsFade(_time(5), _time(5)),
        GraphicsShapeStyle.solid(GraphicsColor(255, 255, 255, 255)),
    )
    alphas = [
        graphics_fade_alpha(graphic.timeline_range, graphic.fade, _time(frames))
        for frames in (0, 2, 5, 20, 22, 24)
    ]
    assert alphas == [
        Fraction(0),
        Fraction(2, 5),
        Fraction(1),
        Fraction(1),
        Fraction(3, 5),
        Fraction(1, 5),
    ]
    paint = _paint(GraphicsObjectPaint(graphic, alphas[1]))
    painted, _ = paint_graphics_on_canvas(_canvas_bytes(_CANVAS), _CANVAS, paint)
    red, _, _ = _pixel(painted, _CANVAS, 5, 5)
    assert 90 <= red <= 110
