"""The one exact Program canvas display-raster derivation.

The shared compositor, the caption stage, the graphics stage, the animation
sticker raster and the Preview raster tiers must agree on one extent: exact
``width × pixel_aspect_ratio × scale``, one final half-up rounding per axis
and never a raster smaller than one pixel.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app import canvas_display_raster_size, preview_display_raster_size
from movix.core import ProgramCanvas
from movix.media import (
    canvas_raster_size,
    caption_display_raster_size,
    graphics_display_raster_size,
)


def _canvas(
    width: int,
    height: int,
    pixel_aspect_ratio: Fraction = Fraction(1),
) -> ProgramCanvas:
    return ProgramCanvas(width, height, pixel_aspect_ratio)


def test_canonical_raster_uses_the_canvas_pixel_aspect() -> None:
    assert canvas_raster_size(_canvas(3_840, 2_088)) == (3_840, 2_088)
    # A non-square canvas pixel only stretches the display width.
    assert canvas_raster_size(
        _canvas(1_440, 1_080, Fraction(4, 3))
    ) == (1_920, 1_080)


@pytest.mark.parametrize(
    ("canvas", "scale", "expected"),
    [
        (_canvas(1_920, 1_080), Fraction(1, 2), (960, 540)),
        (_canvas(1_920, 1_080), Fraction(1, 4), (480, 270)),
        # Half a pixel rounds up, per axis and after the exact scale.
        (_canvas(3, 3), Fraction(1, 2), (2, 2)),
        (_canvas(1, 1, Fraction(3, 2)), Fraction(1), (2, 1)),
        # The scale multiplies the exact extent before the single rounding:
        # rounding the display width (2.5 -> 3) first and scaling that would
        # give a width of 2 instead of 1.  The pixel aspect only stretches the
        # width, so the height is the exact scaled 2.5 -> 3.
        (_canvas(5, 5, Fraction(1, 2)), Fraction(1, 2), (1, 3)),
        # A degenerate extent is never a zero-pixel raster.
        (_canvas(1, 1, Fraction(1, 4)), Fraction(1), (1, 1)),
        (_canvas(1, 1, Fraction(1, 4)), Fraction(1, 4), (1, 1)),
    ],
)
def test_preview_scale_rounds_once_after_scaling(
    canvas: ProgramCanvas,
    scale: Fraction,
    expected: tuple[int, int],
) -> None:
    assert canvas_raster_size(canvas, scale) == expected


@pytest.mark.parametrize(
    "consumer",
    [
        caption_display_raster_size,
        graphics_display_raster_size,
        canvas_display_raster_size,
    ],
)
def test_every_consumer_derives_the_same_canonical_extent(consumer) -> None:
    for canvas in (
        _canvas(3_840, 2_088),
        _canvas(1_440, 1_080, Fraction(4, 3)),
        _canvas(1, 1, Fraction(1, 4)),
    ):
        assert consumer(canvas) == canvas_raster_size(canvas)


def test_preview_tier_matches_the_media_derivation() -> None:
    canvas = _canvas(1_440, 1_080, Fraction(4, 3))

    assert preview_display_raster_size(
        canvas, Fraction(1, 2)
    ) == canvas_raster_size(canvas, Fraction(1, 2))


@pytest.mark.parametrize(
    "scale",
    [Fraction(0), Fraction(-1, 2), Fraction(3, 2)],
)
def test_out_of_range_scale_is_rejected(scale: Fraction) -> None:
    with pytest.raises(ValueError):
        canvas_raster_size(_canvas(1_920, 1_080), scale)


@pytest.mark.parametrize("scale", [1, 0.5, True])
def test_inexact_scale_is_rejected(scale: object) -> None:
    with pytest.raises(TypeError):
        canvas_raster_size(  # type: ignore[arg-type]
            _canvas(1_920, 1_080), scale
        )


def test_canvas_is_required() -> None:
    with pytest.raises(TypeError):
        canvas_raster_size(object())  # type: ignore[arg-type]
