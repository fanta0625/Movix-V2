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


# -- per-character reveal ------------------------------------------------


def _reveal(
    preset: str,
    frames: int = 10,
    easing: str = "linear",
):
    from movix.core import (
        GraphicsTextAnimation,
        GraphicsTextAnimationEasing,
        GraphicsTextAnimationPreset,
    )

    return GraphicsTextAnimation(
        GraphicsTextAnimationPreset(preset),
        _time(frames),
        GraphicsTextAnimationEasing(easing),
    )


def _animated_title(text: str, animation, *, family: str | None = None) -> TitleObject:
    style = _style(family=family)
    return TitleObject(
        "title-animated",
        _range(25),
        GraphicsFade(),
        GraphicsTextBlock(text, style),
        None,
        animation,
    )


def _bright_pixels(payload: bytes) -> int:
    return sum(
        1
        for index in range(0, len(payload), 3)
        if payload[index] > 200
        and payload[index + 1] > 200
        and payload[index + 2] > 200
    )


def _paint_at(title: TitleObject, frames: int):
    painted, report = paint_graphics_on_canvas(
        _canvas_bytes(_CANVAS),
        _CANVAS,
        _paint(
            GraphicsObjectPaint(
                title,
                Fraction(1),
                reveal_elapsed=_time(frames),
            )
        ),
    )
    assert report.painted_objects == 1
    return _bright_pixels(painted)


def test_per_character_fade_reveals_progressively_and_is_deterministic() -> None:
    title = _animated_title("ABCDE", _reveal("fade"))
    counts = [_paint_at(title, frames) for frames in (0, 2, 5, 8, 9, 12)]
    assert counts[0] == 0
    assert counts == sorted(counts)
    assert counts[-1] > counts[0]
    assert _paint_at(title, 12) == counts[-1]
    full = _paint_at(_animated_title("ABCDE", None), 12)
    assert counts[-1] == full


def test_per_character_appear_snaps_clusters_in_order() -> None:
    title = _animated_title("ABCDE", _reveal("appear"))
    counts = [_paint_at(title, frames) for frames in (0, 2, 5, 8, 9, 12)]
    assert counts[0] > 0
    assert counts == sorted(counts)
    assert counts[-1] == _paint_at(_animated_title("ABCDE", None), 12)


def test_easing_changes_the_reveal_schedule() -> None:
    linear = _animated_title("ABCDE", _reveal("fade", easing="linear"))
    eased = _animated_title("ABCDE", _reveal("fade", easing="ease_out"))
    assert _paint_at(eased, 5) > _paint_at(linear, 5)
    ease_in = _animated_title("ABCDE", _reveal("fade", easing="ease_in"))
    assert _paint_at(ease_in, 5) < _paint_at(linear, 5)


def test_whitespace_clusters_do_not_consume_a_reveal_slot() -> None:
    # "A B" has two visible clusters; at half progress both are on. If the space
    # consumed a slot the second line would still be hidden.  The oracle is the
    # same text without the animation: comparing pixel coverage against a
    # different string ("AB") would depend on the host font's kerning, which
    # moves the same glyphs by sub-pixel offsets on another platform.
    spaced = _animated_title("A B", _reveal("appear"))
    revealed = _paint_at(spaced, 5)
    assert revealed == _paint_at(_animated_title("A B", None), 5)
    assert _paint_at(spaced, 0) < revealed


def test_combining_mark_cluster_reveals_as_one_slot() -> None:
    # "e" + U+0301 + "x" is two grapheme clusters; per-code-unit cutting would
    # reveal the accent as a third slot and leave "x" hidden at half progress.
    composed = _animated_title("e\u0301x", _reveal("appear"))
    assert _paint_at(composed, 5) == _paint_at(
        _animated_title("e\u0301x", None), 5
    )


def test_emoji_cluster_reveals_without_a_code_unit_cut() -> None:
    import pytest

    from movix.core import CaptionFont
    from movix.media import caption_font_families, caption_missing_glyphs

    sample = "\U0001f642\U0001f642"
    family = None
    for candidate in caption_font_families():
        if not caption_missing_glyphs(CaptionFont(candidate), [sample]):
            family = candidate
            break
    if family is None:
        pytest.skip("no installed font covers the emoji fixture")
    animated = _animated_title(sample, _reveal("appear"), family=family)
    hidden = _paint_at(animated, 0)
    revealed = _paint_at(animated, 5)
    full = _paint_at(_animated_title(sample, None, family=family), 5)
    assert revealed > hidden
    assert revealed == full
