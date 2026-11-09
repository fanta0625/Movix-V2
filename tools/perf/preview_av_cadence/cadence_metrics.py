"""Pure cadence metrics for the opt-in Preview A/V cadence probe.

The probe measures application-level behaviour: which Program frames reached the
monitor state, when they reached it, and how much GUI time the owners around
them spent. Nothing here is physical present, swap-interval, DPI or sound
evidence, and nothing here needs Qt.
"""

from __future__ import annotations

from typing import Iterable


def _milliseconds(seconds: float) -> float:
    return round(seconds * 1000, 3)


def no_frame_delivery_gaps(
    window_start: float,
    window_end: float,
    frame_times: Iterable[float],
) -> dict[str, object]:
    """Return the intervals in which no new accepted frame arrived.

    The measured window is ``[window_start, window_end]``: sampling start up to
    the moment the measurement stopped. Every interval in which the monitor
    received no new accepted Program frame is reported, including the first one
    (window start to the first frame) and the last one (the final frame to the
    window end). A window without any frame therefore reports the whole window,
    and a window with one frame reports both edges instead of nothing.

    These are application-level new-frame delivery intervals, not the physical
    present interval of the display: a frame counted here reached the monitor
    state, which says nothing about when (or whether) the compositor presented
    it.
    """

    start = float(window_start)
    end = float(window_end)
    if end < start:
        raise ValueError("window_end must not precede window_start")
    inside = sorted(
        float(moment)
        for moment in frame_times
        if start <= float(moment) <= end
    )
    if not inside:
        gaps = [end - start]
        first_gap = end - start
        last_gap = end - start
        internal_max = None
    else:
        first_gap = inside[0] - start
        last_gap = end - inside[-1]
        internal = [
            inside[index] - inside[index - 1]
            for index in range(1, len(inside))
        ]
        gaps = [first_gap, *internal, last_gap]
        internal_max = max(internal) if internal else None
    return {
        "frame_count": len(inside),
        "first_frame_gap_ms": _milliseconds(first_gap),
        "internal_gap_max_ms": (
            None if internal_max is None else _milliseconds(internal_max)
        ),
        "last_frame_gap_ms": _milliseconds(last_gap),
        "longest_gap_without_new_frame_ms": _milliseconds(max(gaps)),
    }
