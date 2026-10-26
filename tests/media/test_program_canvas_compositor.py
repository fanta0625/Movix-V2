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
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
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
    effects: tuple[ClipEffect, ...] = (),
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
        effects=effects,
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


def _reversed_columns(payload: bytes, width: int, height: int) -> bytes:
    """Return the same image with its pixel columns mirrored per row."""

    output = bytearray()
    for row in range(height):
        for column in reversed(range(width)):
            offset = (row * width + column) * 3
            output.extend(payload[offset : offset + 3])
    return bytes(output)


def test_clip_mirror_flips_the_picture_in_place() -> None:
    source = _rgb_grid(4, 3)
    plain = compose_program_canvas_layers(_canvas(), [_layer(source, 4, 3)])
    mirrored = compose_program_canvas_layers(
        _canvas(),
        [_layer(source, 4, 3, transform=ClipTransform(mirror_horizontal=True))],
    )

    # No geometry change: the object keeps the same display extent and centre,
    # and every output column is the horizontally symmetric source column.
    assert mirrored == _reversed_columns(plain, 4, 3)


def test_clip_mirror_is_independent_from_the_source_display_mirror() -> None:
    source = _rgb_grid(4, 3)
    plain = compose_program_canvas_layers(_canvas(), [_layer(source, 4, 3)])
    both = compose_program_canvas_layers(
        _canvas(),
        [
            _layer(
                source,
                4,
                3,
                display=VideoDisplayTransform(mirrored_horizontally=True),
                transform=ClipTransform(mirror_horizontal=True),
            )
        ],
    )

    # The source metadata mirror and the Clip-owned mirror are two independent
    # facts at two different stages; two flips restore the original picture.
    assert both == plain
    source_only = compose_program_canvas_layers(
        _canvas(),
        [
            _layer(
                source,
                4,
                3,
                display=VideoDisplayTransform(mirrored_horizontally=True),
            )
        ],
    )
    assert source_only != plain


def test_clip_mirror_runs_after_the_effect_stack_and_before_scale() -> None:
    source = bytes((10, 0, 0, 20, 0, 0))
    crop = ClipEffect(
        id="crop-1",
        kind=ClipEffectKind.CROP,
        params=CropEffectParams(left=Fraction(1, 2), top=Fraction(0),
                                right=Fraction(0), bottom=Fraction(0)),
    )
    def render(*, mirrored: bool) -> bytes:
        return compose_program_canvas_layers(
            _canvas(4, 1),
            [
                _layer(
                    source,
                    2,
                    1,
                    transform=ClipTransform(
                        scale=Fraction(2), mirror_horizontal=mirrored
                    ),
                    effects=(crop,),
                )
            ],
        )

    plain = render(mirrored=False)
    output = render(mirrored=True)

    # Crop keeps the source display right half (the 20 pixel); the mirror then
    # moves that kept content to the left and scale 2 enlarges it. If the
    # mirror ran before the effect stack the cropped-away half would reappear
    # on the right instead of staying transparent.
    assert output == _reversed_columns(plain, 4, 1)
    assert output[0:3] == bytes((15, 0, 0))
    assert output[9:12] == bytes((0, 0, 0))


def test_clip_mirror_composes_with_source_par_around_the_display_centre() -> None:
    source = bytes((10, 0, 0, 20, 0, 0))
    plain_layer = _layer(source, 2, 1, par=Fraction(2))
    plain = compose_program_canvas_layers(_canvas(4, 1), [plain_layer])
    mirrored = compose_program_canvas_layers(
        _canvas(4, 1),
        [_layer(source, 2, 1, par=Fraction(2),
                transform=ClipTransform(mirror_horizontal=True))],
    )

    # Source PAR expands the display extent to four square pixels; the mirror
    # is applied around that display centre, so the result is the exact
    # horizontal reversal of the unmirrored columns (no double PAR division).
    assert mirrored == _reversed_columns(plain, 4, 1)
    assert mirrored != plain


def test_mirrored_canvas_sized_layer_in_a_stack_is_not_an_identity_copy() -> None:
    # The multi-layer accumulation path has an identity copy shortcut for a
    # canvas-sized opaque layer. A mirrored layer is a flipped picture, so it
    # must not take that shortcut.
    lower = _layer(bytes(12), 4, 1)
    upper = _layer(
        bytes((10, 0, 0, 20, 0, 0, 30, 0, 0, 40, 0, 0)),
        4,
        1,
        transform=ClipTransform(mirror_horizontal=True),
    )

    output = compose_program_canvas_layers(_canvas(4, 1), [lower, upper])

    assert output == bytes((40, 0, 0, 30, 0, 0, 20, 0, 0, 10, 0, 0))
