"""Shared native Caption layout/rasterization oracles.

The tests assert the public movix.media behavior: system font observation,
missing-glyph reporting, deterministic CJK/Latin multi-line rendering, the
background/outline/shadow/alignment/position semantics, and that the standalone
caption paint and the shared compositor use the same native implementation.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    CaptionAlignment,
    CaptionBackground,
    CaptionColor,
    CaptionFont,
    CaptionOutline,
    CaptionPosition,
    CaptionShadow,
    CaptionStyle,
    ClipTransform,
    ProgramCanvas,
    VideoDisplayTransform,
)
from movix.media import (
    CanvasCompositorLayer,
    CaptionPaint,
    CaptionPaintReport,
    MediaError,
    caption_font_families,
    caption_missing_glyphs,
    compose_program_canvas_layers,
    observe_caption_font,
    paint_caption_on_canvas,
)
from movix.media._native import native_module_available

pytestmark = pytest.mark.skipif(
    not native_module_available(),
    reason="the native caption extension is not built",
)

_CANVAS_WIDTH = 320
_CANVAS_HEIGHT = 180
# Families a normal desktop install of each supported host platform provides.
# The assertions below are about system font discovery, so they must name fonts
# the host can actually have instead of assuming a Windows font set.
_COMMON_FAMILIES = (
    "Arial",
    "Segoe UI",
    "Calibri",
    "Microsoft YaHei UI",
    "Microsoft YaHei",
    "DejaVu Sans",
    "Liberation Sans",
    "Noto Sans",
    "Cantarell",
)


def _canvas() -> ProgramCanvas:
    return ProgramCanvas(_CANVAS_WIDTH, _CANVAS_HEIGHT, Fraction(1))


def _black(canvas: ProgramCanvas | None = None) -> bytes:
    canvas = canvas or _canvas()
    return bytes(
        int(canvas.width_pixels) * int(canvas.height_pixels) * 3
    )


def _family_map() -> dict[str, str]:
    return {family.lower(): family for family in caption_font_families()}


def _first_common_font() -> CaptionFont:
    families = _family_map()
    for candidate in _COMMON_FAMILIES:
        canonical = families.get(candidate.lower())
        if canonical is not None:
            return CaptionFont(canonical)
    pytest.skip("no common host caption font is installed")


def _font_covering(text: str) -> CaptionFont:
    families = _family_map()
    for candidate in _COMMON_FAMILIES:
        canonical = families.get(candidate.lower())
        if canonical is None:
            continue
        font = CaptionFont(canonical)
        if not caption_missing_glyphs(font, [text]):
            return font
    for canonical in families.values():
        font = CaptionFont(canonical)
        if not caption_missing_glyphs(font, [text]):
            return font
    pytest.skip("no installed font covers the test text")


def _font_missing(text: str) -> CaptionFont | None:
    families = _family_map()
    for candidate in ("Arial", "Segoe UI", "Calibri"):
        canonical = families.get(candidate.lower())
        if canonical is None:
            continue
        font = CaptionFont(canonical)
        if caption_missing_glyphs(font, [text]):
            return font
    return None


def _style(
    font: CaptionFont,
    *,
    size_fraction: Fraction = Fraction(1, 10),
    color: CaptionColor = CaptionColor(255, 255, 255, 255),
    alignment: CaptionAlignment = CaptionAlignment.CENTER,
    outline: CaptionOutline | None = None,
    shadow: CaptionShadow | None = None,
    background: CaptionBackground | None = None,
    position: CaptionPosition | None = None,
    max_width_fraction: Fraction = Fraction(9, 10),
) -> CaptionStyle:
    return CaptionStyle(
        font=font,
        size_fraction=size_fraction,
        color=color,
        alignment=alignment,
        outline=outline or CaptionOutline(enabled=False),
        shadow=shadow or CaptionShadow(),
        background=background or CaptionBackground(),
        position=position or CaptionPosition(Fraction(1, 2), Fraction(1, 2)),
        max_width_fraction=max_width_fraction,
    )


def _bbox(payload: bytes, predicate) -> tuple[int, int, int, int] | None:
    left = _CANVAS_WIDTH
    right = 0
    top = _CANVAS_HEIGHT
    bottom = 0
    found = False
    for y in range(_CANVAS_HEIGHT):
        for x in range(_CANVAS_WIDTH):
            offset = (y * _CANVAS_WIDTH + x) * 3
            red, green, blue = payload[offset : offset + 3]
            if predicate(red, green, blue):
                found = True
                left = min(left, x)
                right = max(right, x)
                top = min(top, y)
                bottom = max(bottom, y)
    return (left, top, right, bottom) if found else None


def _white_bbox(payload: bytes) -> tuple[int, int, int, int] | None:
    return _bbox(
        payload,
        lambda red, green, blue: red > 200 and green > 200 and blue > 200,
    )


def _red_bbox(payload: bytes) -> tuple[int, int, int, int] | None:
    return _bbox(
        payload,
        lambda red, green, blue: red > 120 and green < 90 and blue < 90,
    )


def _non_black(payload: bytes) -> bool:
    return any(payload)


def test_font_families_are_sorted_and_include_common_host_fonts() -> None:
    families = caption_font_families()
    assert families
    assert families == tuple(sorted(set(families)))
    lowered = {family.lower() for family in families}
    assert lowered & {name.lower() for name in _COMMON_FAMILIES}


def test_observe_known_and_unknown_font() -> None:
    font = _first_common_font()
    observation = observe_caption_font(font)
    assert observation.available
    assert observation.resolved_family
    assert observation.matched_weight in range(1, 1001)
    assert isinstance(observation.matched_italic, bool)

    missing = observe_caption_font(
        CaptionFont("Movix Caption Font That Does Not Exist")
    )
    assert not missing.available
    assert missing.resolved_family is None

    observed = observe_caption_font(
        CaptionFont(font.family, weight=900, italic=True)
    )
    assert observed.available
    assert observed.matched_weight in range(1, 1001)
    assert isinstance(observed.matched_italic, bool)


def test_cjk_latin_multiline_render_is_bounded_and_deterministic() -> None:
    font = _font_covering("你好Movix字幕")
    style = _style(
        font,
        size_fraction=Fraction(1, 10),
        position=CaptionPosition(Fraction(1, 2), Fraction(1, 2)),
        max_width_fraction=Fraction(9, 10),
    )
    paint = CaptionPaint("你好\nMovix 字幕", style)
    canvas = _canvas()
    first, report = paint_caption_on_canvas(_black(canvas), canvas, paint)
    second, second_report = paint_caption_on_canvas(
        _black(canvas), canvas, paint
    )

    assert isinstance(report, CaptionPaintReport)
    assert report.painted
    assert not report.missing_glyphs
    assert report.resolved_family
    assert report.layout_height == round(2 * 1.2 * 18)
    assert first == second
    assert report == second_report
    assert _non_black(first)
    white = _white_bbox(first)
    assert white is not None
    left, top, right, bottom = white
    assert 0 <= left <= right < _CANVAS_WIDTH
    assert 0 <= top <= bottom < _CANVAS_HEIGHT
    corners = (
        (0, 0),
        (_CANVAS_WIDTH - 1, 0),
        (0, _CANVAS_HEIGHT - 1),
        (_CANVAS_WIDTH - 1, _CANVAS_HEIGHT - 1),
    )
    for x, y in corners:
        offset = (y * _CANVAS_WIDTH + x) * 3
        assert first[offset : offset + 3] == b"\x00\x00\x00"


def test_cjk_automatic_wrap_stays_within_max_width() -> None:
    font = _font_covering("你好世界字幕测试")
    style = _style(
        font,
        size_fraction=Fraction(1, 10),
        max_width_fraction=Fraction(1, 5),
    )
    payload, report = paint_caption_on_canvas(
        _black(), _canvas(), CaptionPaint("你好世界字幕测试你好世界", style)
    )
    assert payload
    assert report.layout_width <= _CANVAS_WIDTH // 5
    assert report.layout_height > round(1.2 * 18)


def test_paint_caption_on_canvas_matches_compose_with_empty_layers() -> None:
    font = _font_covering("Movix Caption 字幕")
    style = _style(
        font,
        size_fraction=Fraction(1, 9),
        outline=CaptionOutline(enabled=True, width_fraction=Fraction(1, 200)),
        shadow=CaptionShadow(
            enabled=True,
            offset_x_fraction=Fraction(3, 1000),
            offset_y_fraction=Fraction(3, 1000),
        ),
        background=CaptionBackground(
            enabled=True, padding_fraction=Fraction(1, 125)
        ),
    )
    paint = CaptionPaint("Movix Caption\n第二行", style)
    canvas = _canvas()
    standalone, _ = paint_caption_on_canvas(_black(canvas), canvas, paint)
    composed = compose_program_canvas_layers(canvas, (), caption=paint)
    assert standalone == composed


def test_missing_glyphs_are_reported_and_not_silently_substituted() -> None:
    font = _font_missing("中文")
    if font is None:
        pytest.skip("no installed Latin font lacks CJK coverage")
    missing = caption_missing_glyphs(font, ["中文"])
    assert ord("中") in missing
    assert ord("文") in missing
    assert missing == tuple(sorted(set(missing)))

    style = _style(font)
    paint = CaptionPaint("中文", style, allow_fallback=False)
    canvas = _canvas()
    payload, report = paint_caption_on_canvas(_black(canvas), canvas, paint)
    assert report.missing_glyphs
    assert set(report.missing_glyphs) == set(missing)
    assert not report.used_fallback
    assert payload == _black(canvas)

    fallback_paint = CaptionPaint("中文", style, allow_fallback=True)
    fallback_payload, fallback_report = paint_caption_on_canvas(
        _black(canvas), canvas, fallback_paint
    )
    assert fallback_report.painted
    if fallback_report.used_fallback:
        assert _non_black(fallback_payload)


def test_background_padding_is_drawn_behind_the_text_block() -> None:
    font = _font_covering("A")
    style = _style(
        font,
        background=CaptionBackground(
            enabled=True,
            color=CaptionColor(0, 0, 255, 255),
            padding_fraction=Fraction(4, 180),
        ),
    )
    payload, report = paint_caption_on_canvas(
        _black(), _canvas(), CaptionPaint("A", style)
    )
    blue = _bbox(
        payload,
        lambda red, green, blue: blue > 200 and red < 80 and green < 80,
    )
    assert blue is not None
    block_left = int(_CANVAS_WIDTH / 2 - report.layout_width / 2)
    block_top = int(_CANVAS_HEIGHT / 2 - report.layout_height / 2)
    inside_x = max(block_left - 3, 0)
    inside_y = max(block_top, 0)
    offset = (inside_y * _CANVAS_WIDTH + inside_x) * 3
    assert payload[offset : offset + 3] == b"\x00\x00\xff"
    outside_x = max(block_left - 8, 0)
    if outside_x < inside_x:
        offset = (inside_y * _CANVAS_WIDTH + outside_x) * 3
        assert payload[offset : offset + 3] == b"\x00\x00\x00"


def test_outline_expands_the_glyph_bbox() -> None:
    font = _font_covering("L")
    plain_style = _style(font, size_fraction=Fraction(1, 8))
    plain, _ = paint_caption_on_canvas(
        _black(), _canvas(), CaptionPaint("L", plain_style)
    )
    plain_bbox = _white_bbox(plain)
    assert plain_bbox is not None

    outlined_style = _style(
        font,
        size_fraction=Fraction(1, 8),
        outline=CaptionOutline(
            enabled=True,
            width_fraction=Fraction(3, 200),
            color=CaptionColor(255, 0, 0, 255),
        ),
    )
    outlined, _ = paint_caption_on_canvas(
        _black(), _canvas(), CaptionPaint("L", outlined_style)
    )
    outlined_bbox = _red_bbox(outlined)
    assert outlined_bbox is not None
    assert outlined_bbox[0] < plain_bbox[0]
    assert outlined_bbox[1] < plain_bbox[1]
    assert outlined_bbox[2] > plain_bbox[2]
    assert outlined_bbox[3] > plain_bbox[3]


def test_shadow_is_a_hard_offset_copy_of_the_glyph_mask() -> None:
    font = _font_covering("L")
    style = _style(
        font,
        size_fraction=Fraction(1, 8),
        shadow=CaptionShadow(
            enabled=True,
            offset_x_fraction=Fraction(6, 180),
            offset_y_fraction=Fraction(4, 180),
            color=CaptionColor(255, 0, 0, 255),
        ),
    )
    payload, _ = paint_caption_on_canvas(
        _black(), _canvas(), CaptionPaint("L", style)
    )
    shadow_bbox = _red_bbox(payload)
    glyph_bbox = _white_bbox(payload)
    assert shadow_bbox is not None
    assert glyph_bbox is not None
    assert shadow_bbox[0] == glyph_bbox[0] + 6
    assert shadow_bbox[1] == glyph_bbox[1] + 4


def test_alignment_and_position_move_the_text_block() -> None:
    font = _font_covering("MW")
    left_style = _style(
        font,
        size_fraction=Fraction(1, 8),
        alignment=CaptionAlignment.LEFT,
        position=CaptionPosition(Fraction(1, 2), Fraction(1, 2)),
    )
    left, left_report = paint_caption_on_canvas(
        _black(), _canvas(), CaptionPaint("MW\nii", left_style)
    )
    left_bbox = _white_bbox(left)
    assert left_bbox is not None
    assert abs(left_bbox[0] - (_CANVAS_WIDTH // 2)) <= 4

    center_style = _style(
        font,
        size_fraction=Fraction(1, 8),
        alignment=CaptionAlignment.CENTER,
    )
    center, center_report = paint_caption_on_canvas(
        _black(), _canvas(), CaptionPaint("MW\nii", center_style)
    )
    center_bbox = _white_bbox(center)
    assert center_bbox is not None
    assert abs((center_bbox[0] + center_bbox[2]) / 2 - _CANVAS_WIDTH / 2) <= 5
    assert center_report.layout_width == left_report.layout_width

    right_style = _style(
        font,
        size_fraction=Fraction(1, 8),
        alignment=CaptionAlignment.RIGHT,
    )
    right, _ = paint_caption_on_canvas(
        _black(), _canvas(), CaptionPaint("MW\nii", right_style)
    )
    right_bbox = _white_bbox(right)
    assert right_bbox is not None
    assert abs(right_bbox[2] - (_CANVAS_WIDTH // 2)) <= 4

    moved_style = _style(
        font,
        size_fraction=Fraction(1, 8),
        alignment=CaptionAlignment.LEFT,
        position=CaptionPosition(Fraction(1, 4), Fraction(1, 2)),
    )
    moved, _ = paint_caption_on_canvas(
        _black(), _canvas(), CaptionPaint("MW\nii", moved_style)
    )
    moved_bbox = _white_bbox(moved)
    assert moved_bbox is not None
    assert moved_bbox[0] < left_bbox[0] - 40


def test_caption_errors_are_typed_media_errors() -> None:
    font = _first_common_font()
    style = _style(font)
    with pytest.raises(MediaError) as too_long:
        CaptionPaint("A" * 2049, style)
    assert too_long.value.code == "caption_text_too_long"

    with pytest.raises(MediaError) as missing_font:
        paint_caption_on_canvas(
            _black(),
            _canvas(),
            CaptionPaint(
                "A",
                _style(CaptionFont("Movix Caption Font That Does Not Exist")),
            ),
        )
    assert missing_font.value.code == "caption_font_missing"

    with pytest.raises(MediaError) as missing_glyph_font:
        caption_missing_glyphs(
            CaptionFont("Movix Caption Font That Does Not Exist"), ["A"]
        )
    assert missing_glyph_font.value.code == "caption_font_missing"

    with pytest.raises(MediaError) as bad_canvas:
        paint_caption_on_canvas(
            b"\x00\x00", _canvas(), CaptionPaint("A", style)
        )
    assert bad_canvas.value.code == "caption_canvas_invalid"


def test_caption_overlays_an_existing_video_layer() -> None:
    font = _font_covering("Movix")
    canvas = _canvas()
    red = bytes((255, 0, 0)) * (_CANVAS_WIDTH * _CANVAS_HEIGHT)
    layer = CanvasCompositorLayer(
        red,
        _CANVAS_WIDTH,
        _CANVAS_HEIGHT,
        VideoDisplayTransform(),
        Fraction(1),
        ClipTransform(),
        Fraction(1),
    )
    style = _style(font, size_fraction=Fraction(1, 8))
    paint = CaptionPaint("Movix", style)
    video_only = compose_program_canvas_layers(canvas, (layer,))
    composed = compose_program_canvas_layers(canvas, (layer,), caption=paint)
    assert video_only != composed
    assert _white_bbox(composed) is not None


def test_compose_without_caption_keeps_the_black_canvas() -> None:
    canvas = _canvas()
    assert compose_program_canvas_layers(canvas, ()) == _black(canvas)
