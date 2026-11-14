"""The one exact display-raster derivation of a Program canvas.

The shared compositor, the shared caption stage, the shared graphics stage, the
animation-sticker raster and the Preview raster tiers all hand a consumer the
same picture extent: the output raster of one ``ProgramCanvas``, optionally at
one exact preview scale.  That extent is derived here once, so the rounding
rule, the canvas pixel aspect and the lower bound cannot drift between them.

The rule is pure exact arithmetic: the canvas display width is
``width_pixels × pixel_aspect_ratio``, the scale multiplies that exact extent
(never a pre-rounded pixel count), and one final half-up rounding produces each
integer dimension, which is never smaller than one pixel - the same derivation
the native raster path performs.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import ProgramCanvas, canvas_display_extent


def canvas_raster_size(
    canvas: ProgramCanvas,
    raster_scale: Fraction = Fraction(1),
) -> tuple[int, int]:
    """Return the exact ``(width, height)`` display raster of one canvas.

    ``raster_scale = 1`` is the canonical Program canvas raster Export always
    uses; a preview tier passes its exact derived scale and gets the same
    picture at that tier's extent.  A non-square canvas pixel aspect only ever
    stretches the display width, so a tier never changes the meaning of the
    canvas extent.
    """

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    if not isinstance(raster_scale, Fraction) or isinstance(
        raster_scale, bool
    ):
        raise TypeError("raster_scale must be an exact Fraction")
    if not Fraction(0) < raster_scale <= Fraction(1):
        raise ValueError("raster_scale must stay inside (0, 1]")
    display_width, display_height = canvas_display_extent(canvas)
    width = (display_width * raster_scale + Fraction(1, 2)).__floor__()
    height = (display_height * raster_scale + Fraction(1, 2)).__floor__()
    return max(1, int(width)), max(1, int(height))


__all__ = ["canvas_raster_size"]
