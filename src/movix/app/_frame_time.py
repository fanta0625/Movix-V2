"""Exact edit-rate frame quantization for app-owned time proposals.

Owner: ``movix.app``. A *program* boundary (Clip container, video/subtitle
Element absolute range) must land on the Project edit-rate grid, while *source*
time stays exact (``Sequence / Program Model §15.5``). This module owns the one
implementation of that conversion so placement, trim bounds and range
resolution cannot drift:

* :func:`floor_time_to_frame` moves a time value inward to the last whole frame;
* :func:`ceil_time_to_frame` moves it outward to the first whole frame;
* :func:`align_window_to_edit_rate` floors only the duration of a half-open
  window, preserving its start, so a placed window never extends past the
  requested source window and never needs media beyond it.

The arithmetic is exact ``Fraction`` arithmetic; no float and no epsilon is
used, and a value already on the grid is returned unchanged.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import FrameRate, Time, TimeRange

__all__ = (
    "align_window_to_edit_rate",
    "ceil_time_to_frame",
    "floor_time_to_frame",
)


def floor_time_to_frame(value: Time, edit_rate: FrameRate) -> Time:
    """The greatest edit-rate frame boundary at or before ``value``."""

    frame_position = value.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    frame_count = frame_position.numerator // frame_position.denominator
    return Time.frames(frame_count, edit_rate)


def ceil_time_to_frame(value: Time, edit_rate: FrameRate) -> Time:
    """The least edit-rate frame boundary at or after ``value``."""

    frame_position = value.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    frame_count = -(-frame_position.numerator // frame_position.denominator)
    return Time.frames(frame_count, edit_rate)


def align_window_to_edit_rate(
    window: TimeRange,
    *,
    edit_rate: FrameRate,
) -> TimeRange | None:
    """The largest whole-edit-frame sub-window of ``window``, start preserved.

    Floors the duration to a whole number of edit frames so the window end lands
    on the grid. Returns ``None`` when the window covers less than one edit
    frame, so the caller reports the range as unusable instead of building a
    zero-length Clip or Element.
    """

    if not isinstance(window, TimeRange):
        raise TypeError("window must be a TimeRange")
    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    # An already aligned window is returned unchanged so its exact ``Time``
    # encoding is preserved (no gratuitous timescale rewrite).
    if edit_rate.is_aligned(window.duration):
        return window
    aligned_duration = floor_time_to_frame(window.duration, edit_rate)
    if aligned_duration <= Time.zero():
        return None
    return TimeRange(start=window.start, duration=aligned_duration)
