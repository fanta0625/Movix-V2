"""Source display geometry facts for placement and frame-size fitting.

Owner: ``movix.core``. This module owns the one exact conversion from admitted
media facts (coded raster, sample pixel aspect ratio, Core display transform) to
a **source display extent** expressed in square display pixels, and the canvas
display extent the Program Monitor, the shared compositor and every composition
overlay already use ([Effects Contract §3.1/§6.4]).

The facts used here are the same ones the shared pixel stage consumes:

* the display transform is the Core ``VideoDisplayTransform`` (mirror first,
  then a 90/180/270 quarter turn); a quarter turn swaps the raster axes;
* the source pixel aspect ratio scales the display axis exactly once;
* the canvas display grid is ``(width_pixels × pixel_aspect_ratio) ×
  height_pixels``.

Scalars stay exact ``Fraction`` values: an equal-aspect source and canvas
produce exactly ``1``, a 160×96 source in a 1920×1080 canvas produces exactly
``Fraction(45, 4)``. Nothing here rounds, clamps or consults a decoded preview
frame, a thumbnail raster, a window size or a DPI scale: those describe how the
canvas is *observed*, not what the source is.

Frame-size fitting is pure geometry: :func:`frame_fit_scale` returns the largest
uniform scale that keeps the whole source picture inside the canvas (letterbox
or pillarbox), :func:`frame_fill_scale` the smallest one that covers the canvas
(cropping the overflow). Callers own the surrounding policy — which values are
persisted, which refusals are reported and how existing Crop/rotation/animation
are treated — so this module never mutates a Project and never becomes a second
Transform owner.
"""

from __future__ import annotations

from fractions import Fraction

from ._sequence_program import ProgramCanvas
from ._expected_media_baseline import PhysicalStreamSignature
from .enums import StreamKind
from .models import Asset, VideoDisplayTransform, VideoStream

__all__ = (
    "canvas_display_extent",
    "frame_fill_scale",
    "frame_fit_scale",
    "physical_video_display_extent",
    "source_display_extent",
    "video_source_display_extent",
)


def source_display_extent(
    coded_width_pixels: int,
    coded_height_pixels: int,
    pixel_aspect_ratio: Fraction,
    display_transform: VideoDisplayTransform,
) -> tuple[Fraction, Fraction]:
    """Return the source display ``(width, height)`` in square display pixels.

    Mirrors the shared compositor geometry ([Effects Contract §6.4]): the Core
    display transform is applied first (its 90/270 quarter turn swaps the raster
    axes), then the source PAR applies exactly once to the pre-rotation
    horizontal axis, which is the display height after a quarter turn.
    """

    for value, name in (
        (coded_width_pixels, "coded_width_pixels"),
        (coded_height_pixels, "coded_height_pixels"),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    if not isinstance(pixel_aspect_ratio, Fraction) or pixel_aspect_ratio <= 0:
        raise ValueError("pixel_aspect_ratio must be a positive Fraction")
    if not isinstance(display_transform, VideoDisplayTransform):
        raise TypeError("display_transform must be a VideoDisplayTransform")
    quarter_turn = display_transform.rotation_degrees_cw in (90, 270)
    width = Fraction(coded_width_pixels)
    height = Fraction(coded_height_pixels)
    if quarter_turn:
        # After the quarter turn the raster is H x W; PAR scales the original
        # horizontal axis, now the display height.
        return height, width * pixel_aspect_ratio
    return width * pixel_aspect_ratio, height


def canvas_display_extent(canvas: ProgramCanvas) -> tuple[Fraction, Fraction]:
    """Return the canvas display ``(width, height)`` in square display pixels."""

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    return (
        Fraction(canvas.width_pixels) * canvas.pixel_aspect_ratio,
        Fraction(canvas.height_pixels),
    )


def physical_video_display_extent(
    physical: PhysicalStreamSignature,
    stream: VideoStream,
) -> tuple[Fraction, Fraction] | None:
    """Return one admitted physical video stream's display extent, or ``None``.

    ``physical`` is a Core ``PhysicalStreamSignature`` — the same value type an
    ``ExpectedMediaBaseline`` and a fresh media observation both use — so the
    placement default reads the identical facts whichever of the two supplied
    them. The coded raster and the sample pixel aspect ratio come from the
    physical stream; the Core ``VideoDisplayTransform`` (the observed one when
    present, else the persisted stream value) supplies the display orientation.
    """

    if not isinstance(physical, PhysicalStreamSignature):
        raise TypeError("physical must be a PhysicalStreamSignature")
    if not isinstance(stream, VideoStream):
        raise TypeError("stream must be a VideoStream")
    if (
        physical.kind is not StreamKind.VIDEO
        or physical.coded_width_pixels is None
        or physical.coded_height_pixels is None
    ):
        return None
    pixel_aspect_ratio = physical.pixel_aspect_ratio or Fraction(1, 1)
    display_transform = physical.display_transform or stream.display_transform
    return source_display_extent(
        physical.coded_width_pixels,
        physical.coded_height_pixels,
        pixel_aspect_ratio,
        display_transform,
    )


def video_source_display_extent(
    asset: Asset,
    stream: VideoStream,
) -> tuple[Fraction, Fraction] | None:
    """Return one video stream's persisted admitted display extent, or ``None``.

    The extent is derived only from admitted media facts: the bound physical
    stream of the Asset's ``ExpectedMediaBaseline`` supplies the coded raster and
    the sample pixel aspect ratio, and the Core ``VideoDisplayTransform``
    supplies the display orientation. ``None`` means the Asset cannot prove its
    own source geometry — a thumbnail raster, a decoded preview frame or a
    square-pixel guess is never substituted for it.
    """

    if not isinstance(asset, Asset):
        raise TypeError("asset must be an Asset")
    if not isinstance(stream, VideoStream):
        raise TypeError("stream must be a VideoStream")
    baseline = asset.expected_media_baseline
    binding = stream.binding
    if baseline is None or binding is None:
        return None
    physical = next(
        (
            candidate
            for candidate in baseline.physical_streams
            if candidate.container_stream_index
            == binding.container_stream_index
            and candidate.kind is StreamKind.VIDEO
        ),
        None,
    )
    if physical is None:
        return None
    return physical_video_display_extent(physical, stream)


def _uniform_scale(
    canvas: ProgramCanvas,
    source: tuple[Fraction, Fraction],
    *,
    largest: bool,
) -> Fraction:
    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    try:
        source_width, source_height = source
    except (TypeError, ValueError):
        raise TypeError(
            "source must be a (width, height) display extent pair"
        ) from None
    for value, name in (
        (source_width, "source_width"),
        (source_height, "source_height"),
    ):
        if not isinstance(value, Fraction) or isinstance(value, bool):
            raise TypeError(f"{name} must be an exact Fraction")
        if value <= 0:
            raise ValueError(f"{name} must be positive")
    canvas_width, canvas_height = canvas_display_extent(canvas)
    horizontal = canvas_width / source_width
    vertical = canvas_height / source_height
    return max(horizontal, vertical) if largest else min(horizontal, vertical)


def frame_fit_scale(
    canvas: ProgramCanvas,
    source: tuple[Fraction, Fraction],
) -> Fraction:
    """Return the uniform scale showing the whole source inside the canvas."""

    return _uniform_scale(canvas, source, largest=False)


def frame_fill_scale(
    canvas: ProgramCanvas,
    source: tuple[Fraction, Fraction],
) -> Fraction:
    """Return the uniform scale covering the canvas with the source."""

    return _uniform_scale(canvas, source, largest=True)
