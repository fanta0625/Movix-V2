"""The one millisecond time text of the desktop panels.

Preview record ranges, the Source Monitor readout, voiceover durations and the
media-removal summary all print ``[-][HH:]MM:SS.mmm`` from this one format:
hours are omitted while zero, the millisecond field is a single half-up
rounding of the exact value and a negative time keeps its sign.  It is a
technical readout, so it is never translated, and it is not the frame timecode
of ``movix.ui._timecode``.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import FrameRate, Time
from movix.ui._timecode import _format_timecode
from movix.ui.qt._time_text import format_milliseconds_time


@pytest.mark.parametrize(
    ("time", "expected"),
    [
        (Time.zero(), "00:00.000"),
        (Time(1, 2), "00:00.500"),
        (Time(1, 25), "00:00.040"),
        (Time(59_999, 1_000), "00:59.999"),
        # The hour field appears only when it is non-zero.
        (Time(3_600, 1), "01:00:00.000"),
        (Time(3_661_500, 1_000), "01:01:01.500"),
        (Time(86_399_999, 1_000), "23:59:59.999"),
        # Half-up on the exact value: 0.5 ms rounds up, 0.1 ms does not.
        (Time(1, 2_000), "00:00.001"),
        (Time(1, 10_000), "00:00.000"),
        (Time(3, 2_000), "00:00.002"),
        # A negative time keeps its sign before the fields.
        (Time(-1, 25), "-00:00.040"),
        (Time(-1, 3), "-00:00.333"),
        (Time(-3_661_500, 1_000), "-01:01:01.500"),
        # Exact rationals never drift into float artefacts.
        (Time(1_000, 1), "16:40.000"),
    ],
)
def test_millisecond_text_rounds_half_up_and_keeps_its_fields(
    time: Time,
    expected: str,
) -> None:
    assert format_milliseconds_time(time) == expected


def test_millisecond_text_is_not_the_frame_timecode() -> None:
    time = Time(1, 25)

    # Two different readouts of the same instant: this rule is a millisecond
    # description of the time, the timecode is a frame label of one edit rate.
    assert format_milliseconds_time(time) == "00:00.040"
    assert _format_timecode(time, FrameRate(25)) == "00:00:00:01"


def test_millisecond_text_requires_a_time() -> None:
    with pytest.raises(TypeError):
        format_milliseconds_time(1.5)  # type: ignore[arg-type]
