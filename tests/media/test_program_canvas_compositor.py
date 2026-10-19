"""Focused tests for the shared `movix.media` Program compositor entry.

These assert the Effects / Compositing Contract §6.4/§6.5 normalized sampling
behavior through the production `movix.media` pure-value entry: identity,
layer order, transparent (non-clamped) edges, black background, Clip
translation, rotation and canonical parameter validation.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    ClipBlendMode,
    ClipTransform,
    ProgramCanvas,
    VideoDisplayTransform,
)
from movix.media import (
    CanvasCompositorLayer,
    compose_program_canvas_layers,
)


def _layer(
    raster: bytes,
    width: int,
    height: int,
    *,
    display: VideoDisplayTransform | None = None,
    par: Fraction = Fraction(1),
    transform: ClipTransform | None = None,
    opacity: Fraction = Fraction(1),
    blend: ClipBlendMode = ClipBlendMode.NORMAL,
) -> CanvasCompositorLayer:
    return CanvasCompositorLayer(
        raster,
        width,
        height,
        display or VideoDisplayTransform(),
        par,
        transform or ClipTransform(),
        opacity,
        blend,
    )


def _canvas(width: int = 4, height: int = 3, par: Fraction = Fraction(1)) -> ProgramCanvas:
    return ProgramCanvas(width, height, par)


def _rgb_grid(width: int, height: int) -> bytes:
    payload = bytearray()
    for y in range(height):
        for x in range(width):
            payload.extend(((x * 10 + y) % 256, (x + y * 10) % 256, (x + y) * 7 % 256))
    return bytes(payload)


def test_identity_is_byte_exact() -> None:
    source = _rgb_grid(4, 3)
    output = compose_program_canvas_layers(_canvas(), [_layer(source, 4, 3)])
    assert output == source


def test_translation_moves_pixels_and_leaves_black_background() -> None:
    source = _rgb_grid(4, 3)
    transform = ClipTransform(position_x=Fraction(2), position_y=Fraction(1))
    output = compose_program_canvas_layers(
        _canvas(), [_layer(source, 4, 3, transform=transform)]
    )
    for y in range(3):
        for x in range(4):
            offset = (y * 4 + x) * 3
            source_x = x - 2
            source_y = y - 1
            if 0 <= source_x < 4 and 0 <= source_y < 3:
                src = (source_y * 4 + source_x) * 3
                assert output[offset : offset + 3] == source[src : src + 3]
            else:
                assert output[offset : offset + 3] == b"\x00\x00\x00"


def test_layers_compose_bottom_to_top_with_normal_opacity() -> None:
    lower = _layer(bytes([0, 0, 200]), 1, 1)
    upper = _layer(bytes([100, 0, 0]), 1, 1, opacity=Fraction(1, 2))
    output = compose_program_canvas_layers(_canvas(1, 1), [lower, upper])
    assert output == bytes([50, 0, 100])


def test_transparent_edge_does_not_fill_black() -> None:
    lower = _layer(bytes([0, 0, 255, 0, 0, 255]), 2, 1)
    # Shift a black dot left by 1/4 pixel: 75% coverage over the first pixel.
    dot = _layer(
        bytes([0, 0, 0]),
        1,
        1,
        transform=ClipTransform(position_x=Fraction(-1, 4)),
    )
    output = compose_program_canvas_layers(_canvas(2, 1), [lower, dot])
    assert output[0:3] == bytes([0, 0, 64])
    assert output[3:6] == bytes([0, 0, 191])


def test_fully_uncovered_canvas_is_black() -> None:
    layer = _layer(
        bytes([255, 255, 255]),
        1,
        1,
        transform=ClipTransform(position_x=Fraction(10)),
    )
    output = compose_program_canvas_layers(_canvas(2, 2), [layer])
    assert output == bytes(2 * 2 * 3)


def test_quarter_turn_clip_rotation_keeps_center_pixel() -> None:
    transform = ClipTransform(rotation_degrees_cw=Fraction(90))
    output = compose_program_canvas_layers(
        _canvas(1, 1), [_layer(bytes([40, 50, 60]), 1, 1, transform=transform)]
    )
    assert output == bytes([40, 50, 60])


def test_display_transform_runs_before_clip_transform() -> None:
    # 1x2 top black / bottom white; clockwise 90 becomes a 2x1 white/black row.
    output = compose_program_canvas_layers(
        _canvas(2, 1),
        [_layer(bytes([0, 0, 0, 255, 255, 255]), 1, 2, display=VideoDisplayTransform(rotation_degrees_cw=90))],
    )
    assert output == bytes([255, 255, 255, 0, 0, 0])


def test_canvas_pixel_aspect_scales_the_output_raster() -> None:
    layer = _layer(bytes([1, 2, 3]), 1, 1)
    output = compose_program_canvas_layers(_canvas(1, 1, Fraction(2)), [layer])
    # Output raster is round(1 * 2) x 1; an anamorphic canvas stretches the
    # single source pixel across both columns.
    assert len(output) == 2 * 1 * 3


@pytest.mark.parametrize(
    ("mode", "expected"),
    (
        (ClipBlendMode.NORMAL, bytes([100, 200, 150])),
        (ClipBlendMode.MULTIPLY, bytes([78, 78, 29])),
        (ClipBlendMode.SCREEN, bytes([222, 222, 171])),
        (ClipBlendMode.OVERLAY, bytes([188, 157, 59])),
    ),
)
def test_blend_modes_use_the_documented_formulas(
    mode: ClipBlendMode, expected: bytes
) -> None:
    lower = _layer(bytes([200, 100, 50]), 1, 1)
    upper = _layer(bytes([100, 200, 150]), 1, 1, blend=mode)
    output = compose_program_canvas_layers(_canvas(1, 1), [lower, upper])
    assert output == expected


def test_blend_modes_respect_clip_opacity() -> None:
    lower = _layer(bytes([200, 100, 50]), 1, 1)
    upper = _layer(
        bytes([100, 200, 150]),
        1,
        1,
        opacity=Fraction(1, 2),
        blend=ClipBlendMode.MULTIPLY,
    )
    output = compose_program_canvas_layers(_canvas(1, 1), [lower, upper])
    assert output == bytes([139, 89, 40])


def test_blend_over_the_transparent_black_background_keeps_source() -> None:
    layer = _layer(bytes([10, 20, 30]), 1, 1, blend=ClipBlendMode.MULTIPLY)
    output = compose_program_canvas_layers(_canvas(1, 1), [layer])
    assert output == bytes([10, 20, 30])


def test_unknown_blend_token_is_rejected() -> None:
    with pytest.raises(TypeError):
        CanvasCompositorLayer(
            bytes([0, 0, 0]),
            1,
            1,
            VideoDisplayTransform(),
            Fraction(1),
            ClipTransform(),
            Fraction(1),
            "multiply",  # type: ignore[arg-type]
        )


def test_raster_must_be_tightly_packed() -> None:
    with pytest.raises(ValueError):
        CanvasCompositorLayer(
            bytes(5),
            1,
            1,
            VideoDisplayTransform(),
            Fraction(1),
            ClipTransform(),
            Fraction(1),
        )


def test_layers_must_be_compositor_layers() -> None:
    with pytest.raises(TypeError):
        compose_program_canvas_layers(_canvas(), [object()])  # type: ignore[list-item]
