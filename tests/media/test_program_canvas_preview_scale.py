"""Preview raster tier projection through the one shared ``movix.media`` entry.

A preview tier is a derived execution parameter: ``raster_scale`` scales the
canvas width and height ratio (and therefore every quantity the contract
defines in canvas or source display pixels must follow it), while the Program
canvas, the Clip geometry values and the effect order stay the program truth.
Export always uses ``raster_scale = 1``.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    ProgramCanvas,
    VideoDisplayTransform,
)
from movix.media import (
    CanvasCompositorLayer,
    compose_program_canvas_layers,
)


def _canvas(
    width: int = 8,
    height: int = 8,
    par: Fraction = Fraction(1),
) -> ProgramCanvas:
    return ProgramCanvas(width, height, par)


def _half_red_half_blue(width: int, height: int) -> bytes:
    payload = bytearray()
    for _row in range(height):
        for column in range(width):
            if column < width // 2:
                payload.extend((255, 0, 0))
            else:
                payload.extend((0, 0, 255))
    return bytes(payload)


def _layer(
    raster: bytes,
    width: int,
    height: int,
    *,
    transform: ClipTransform | None = None,
    effects: tuple[ClipEffect, ...] = (),
) -> CanvasCompositorLayer:
    return CanvasCompositorLayer(
        raster,
        width,
        height,
        VideoDisplayTransform(),
        Fraction(1),
        transform or ClipTransform(),
        Fraction(1),
        effects=effects,
    )


def _first_blue_column(payload: bytes, width: int, height: int) -> int:
    row = height // 2
    for column in range(width):
        index = (row * width + column) * 3
        if payload[index] < 128 and payload[index + 2] > 128:
            return column
    raise AssertionError("no blue region in the composed raster")


def test_preview_scale_is_a_width_and_height_ratio() -> None:
    canvas = _canvas(8, 8)
    full = compose_program_canvas_layers(canvas, ())
    half = compose_program_canvas_layers(canvas, (), raster_scale=Fraction(1, 2))
    quarter = compose_program_canvas_layers(canvas, (), raster_scale=Fraction(1, 4))
    assert len(full) == 8 * 8 * 3
    assert len(half) == 4 * 4 * 3
    assert len(quarter) == 2 * 2 * 3
    assert set(full) == {0}
    assert set(half) == {0}


def test_preview_scale_applies_the_exact_canvas_pixel_aspect() -> None:
    canvas = _canvas(720, 576, Fraction(4, 3))
    # round(720 * 4/3) = 960 canonical width; the half tier scales the exact
    # extent once, so it is 480 x 288 and not round(960 * 1/2) with a second
    # rounding artefact.
    assert len(compose_program_canvas_layers(canvas, ())) == 960 * 576 * 3
    assert (
        len(compose_program_canvas_layers(canvas, (), raster_scale=Fraction(1, 2)))
        == 480 * 288 * 3
    )


def test_preview_scale_preserves_normalized_composition() -> None:
    full = compose_program_canvas_layers(
        _canvas(8, 8),
        [_layer(_half_red_half_blue(8, 8), 8, 8)],
    )
    half = compose_program_canvas_layers(
        _canvas(8, 8),
        [_layer(_half_red_half_blue(4, 4), 4, 4)],
        raster_scale=Fraction(1, 2),
    )
    assert _first_blue_column(full, 8, 8) == 4
    assert _first_blue_column(half, 4, 4) == 2


def test_preview_scale_projects_canvas_pixel_clip_position() -> None:
    full = compose_program_canvas_layers(
        _canvas(8, 8),
        [
            _layer(
                _half_red_half_blue(8, 8),
                8,
                8,
                transform=ClipTransform(position_x=Fraction(2)),
            )
        ],
    )
    half = compose_program_canvas_layers(
        _canvas(8, 8),
        [
            _layer(
                _half_red_half_blue(4, 4),
                4,
                4,
                transform=ClipTransform(position_x=Fraction(1)),
            )
        ],
        raster_scale=Fraction(1, 2),
    )
    # 2 canvas pixels at the full tier and 1 at the half tier are the same
    # normalized offset, so the red/blue boundary keeps its normalized x.
    assert _first_blue_column(full, 8, 8) == 6
    assert _first_blue_column(half, 4, 4) == 3


def test_preview_scale_projects_the_source_display_blur_radius() -> None:
    def blurred(width: int, height: int) -> CanvasCompositorLayer:
        return _layer(
            _half_red_half_blue(width, height),
            width,
            height,
            effects=(
                ClipEffect(
                    "blur-1",
                    ClipEffectKind.BLUR,
                    params=_blur_params(),
                ),
            ),
        )

    full = compose_program_canvas_layers(_canvas(64, 16), [blurred(64, 16)])
    half = compose_program_canvas_layers(
        _canvas(64, 16),
        [blurred(32, 8)],
        raster_scale=Fraction(1, 2),
    )
    full_width = _blended_columns(full, 64, 16)
    half_width = _blended_columns(half, 32, 8)
    assert full_width > 0
    assert abs(half_width - full_width / 2) <= 1


def _blur_params():
    from movix.core import BlurEffectParams

    return BlurEffectParams(Fraction(4))


def _blended_columns(payload: bytes, width: int, height: int) -> int:
    row = height // 2
    count = 0
    for column in range(width):
        index = (row * width + column) * 3
        red = payload[index]
        blue = payload[index + 2]
        if 0 < red < 255 and 0 < blue < 255:
            count += 1
    return count


@pytest.mark.parametrize(
    "scale",
    (Fraction(0), Fraction(-1, 2), Fraction(3, 2)),
)
def test_preview_scale_must_stay_inside_the_supported_range(scale: Fraction) -> None:
    with pytest.raises(ValueError):
        compose_program_canvas_layers(_canvas(), (), raster_scale=scale)


def test_preview_scale_must_be_an_exact_fraction() -> None:
    with pytest.raises(TypeError):
        compose_program_canvas_layers(
            _canvas(),
            (),
            raster_scale=0.5,  # type: ignore[arg-type]
        )
