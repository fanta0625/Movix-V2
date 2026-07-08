from __future__ import annotations

from fractions import Fraction

from movix.core import FrameRate, Time


def pixel_x_to_time(
    x: int | Fraction,
    *,
    pixels_per_second: int,
    edit_rate: FrameRate,
) -> Time:
    """Convert timeline-content x pixels to nearest-frame Core Time.

    ``x`` is measured from the Timeline content origin, not from the scene
    origin. It must be exact UI geometry, so float inputs are rejected.
    Ties at exactly half a frame round to the later frame.
    """
    pixel_x = _exact_pixel_x(x)
    resolved_pixels_per_second = _positive_int(
        pixels_per_second,
        "pixels_per_second",
    )
    resolved_edit_rate = _frame_rate(edit_rate)

    seconds = pixel_x / resolved_pixels_per_second
    frame_position = seconds * Fraction(
        resolved_edit_rate.numerator,
        resolved_edit_rate.denominator,
    )
    frame_count = _nearest_frame_count(frame_position)
    return Time.frames(frame_count, resolved_edit_rate)


def _exact_pixel_x(value: int | Fraction) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise TypeError("x must be an int or Fraction; float is not accepted")
    return Fraction(value)


def _positive_int(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be a positive integer")
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def _frame_rate(value: FrameRate) -> FrameRate:
    if not isinstance(value, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    return value


def _nearest_frame_count(frame_position: Fraction) -> int:
    rounded = frame_position + Fraction(1, 2)
    return rounded.numerator // rounded.denominator


__all__ = [
    "pixel_x_to_time",
]