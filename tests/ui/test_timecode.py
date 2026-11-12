"""Frame-based timecode formatting and parsing (``PM-REQ-051``/``055``/``058``).

The single timecode owner is ``movix.ui._timecode``. These tests prove that the
label is a projection of an exact ``Time`` at the current ``FrameRate``, that
no ``30/1`` constant is baked into the format or the parser, and that every
rejection is a closed, explainable token instead of a guess.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import FrameRate, Time
from movix.ui._timecode import (
    TIMECODE_PROBLEM_DROP_FRAME_UNSUPPORTED,
    TIMECODE_PROBLEM_FIELD_OUT_OF_RANGE,
    TIMECODE_PROBLEM_FRAME_OUT_OF_RANGE,
    TIMECODE_PROBLEM_INVALID_TEXT,
    TIMECODE_PROBLEM_OUT_OF_RANGE,
    _format_timecode,
    _parse_timecode,
    _timecode_label_rate,
)


_RATE_30 = FrameRate(30, 1)
_RATE_25 = FrameRate(25, 1)


@pytest.mark.parametrize(
    ("time", "rate", "label"),
    (
        (Time.zero(), _RATE_30, "00:00:00:00"),
        (Time.frames(1, _RATE_30), _RATE_30, "00:00:00:01"),
        (Time.frames(29, _RATE_30), _RATE_30, "00:00:00:29"),
        (Time.frames(30, _RATE_30), _RATE_30, "00:00:01:00"),
        (Time.frames(30 * 60, _RATE_30), _RATE_30, "00:01:00:00"),
        (Time.frames(30 * 3600, _RATE_30), _RATE_30, "01:00:00:00"),
        # Sequence EOS is a normal position: it must read like any other frame.
        (Time.frames(900, _RATE_30), _RATE_30, "00:00:30:00"),
        (Time(3, 1), _RATE_30, "00:00:03:00"),
    ),
)
def test_program_position_labels_cover_zero_frames_and_boundaries(
    time: Time,
    rate: FrameRate,
    label: str,
) -> None:
    assert _format_timecode(time, rate) == label


@pytest.mark.parametrize(
    ("rate", "frame_count", "label"),
    (
        # The frame field is the current rate's own frame count, never 30.
        (FrameRate(24, 1), 23, "00:00:00:23"),
        (FrameRate(24, 1), 24, "00:00:01:00"),
        (FrameRate(25, 1), 24, "00:00:00:24"),
        (FrameRate(25, 1), 25, "00:00:01:00"),
        (FrameRate(50, 1), 49, "00:00:00:49"),
        (FrameRate(50, 1), 50, "00:00:01:00"),
        (FrameRate(60, 1), 59, "00:00:00:59"),
        # Fractional rates keep the standard non-drop integer label rate.
        (FrameRate(24_000, 1_001), 23, "00:00:00:23"),
        (FrameRate(24_000, 1_001), 24, "00:00:01:00"),
        (FrameRate(30_000, 1_001), 29, "00:00:00:29"),
        (FrameRate(30_000, 1_001), 30, "00:00:01:00"),
        (FrameRate(60_000, 1_001), 59, "00:00:00:59"),
        (FrameRate(60_000, 1_001), 60, "00:00:01:00"),
    ),
)
def test_labels_follow_the_current_edit_rate_instead_of_30fps(
    rate: FrameRate,
    frame_count: int,
    label: str,
) -> None:
    assert _format_timecode(Time.frames(frame_count, rate), rate) == label


def test_label_rate_is_the_smallest_integer_seconds_grid() -> None:
    assert _timecode_label_rate(FrameRate(30, 1)) == 30
    assert _timecode_label_rate(FrameRate(25, 1)) == 25
    assert _timecode_label_rate(FrameRate(24_000, 1_001)) == 24
    assert _timecode_label_rate(FrameRate(30_000, 1_001)) == 30
    assert _timecode_label_rate(FrameRate(60_000, 1_001)) == 60


def test_a_time_off_the_frame_grid_floors_to_its_own_frame() -> None:
    # 1/2 s is frame 12.5 at 25 fps: the label reports the frame that owns the
    # instant instead of rounding the position away.
    assert _format_timecode(Time(1, 2), _RATE_25) == "00:00:00:12"
    assert _format_timecode(Time(-1, 25), _RATE_25) == "-00:00:00:01"


@pytest.mark.parametrize(
    ("rate", "text", "expected"),
    (
        (_RATE_25, "00:00:00:00", Time.zero()),
        (_RATE_25, "00:00:05:12", Time.frames(137, _RATE_25)),
        # Shorter forms are the same logical position as their long form.
        (_RATE_25, "05:12", Time.frames(137, _RATE_25)),
        (_RATE_25, "00:05:12", Time.frames(137, _RATE_25)),
        (_RATE_25, "  00:00:05:12  ", Time.frames(137, _RATE_25)),
        (_RATE_30, "00:00:01:00", Time.frames(30, _RATE_30)),
        (_RATE_30, "00:01:00:00", Time.frames(1_800, _RATE_30)),
        (_RATE_30, "01:00:00:00", Time.frames(108_000, _RATE_30)),
    ),
)
def test_parse_accepts_the_same_logical_position(
    rate: FrameRate,
    text: str,
    expected: Time | None,
) -> None:
    result = _parse_timecode(text, rate)
    assert result.problem is None
    assert result.at == expected
    assert result.normalized_from_negative is False


@pytest.mark.parametrize(
    "rate",
    (FrameRate(24, 1), FrameRate(25, 1), FrameRate(30, 1), FrameRate(50, 1)),
)
def test_label_and_parse_round_trip_every_frame(rate: FrameRate) -> None:
    for frame in range(0, 3 * _timecode_label_rate(rate) + 1):
        time = Time.frames(frame, rate)
        result = _parse_timecode(_format_timecode(time, rate), rate)
        assert result.problem is None
        assert result.at == time


def test_fractional_rate_labels_round_trip_to_exact_media_time() -> None:
    rate = FrameRate(30_000, 1_001)
    one_second = _parse_timecode("00:00:01:00", rate)
    assert one_second.at == Time.frames(30, rate)
    assert one_second.at.to_fraction() == Fraction(1001, 1000)
    assert _format_timecode(one_second.at, rate) == "00:00:01:00"


@pytest.mark.parametrize(
    ("text", "problem"),
    (
        ("", TIMECODE_PROBLEM_INVALID_TEXT),
        ("   ", TIMECODE_PROBLEM_INVALID_TEXT),
        ("-", TIMECODE_PROBLEM_INVALID_TEXT),
        ("00:00:00:00:00", TIMECODE_PROBLEM_INVALID_TEXT),
        ("0:0:0:x", TIMECODE_PROBLEM_INVALID_TEXT),
        ("00.00.00.00", TIMECODE_PROBLEM_INVALID_TEXT),
        ("00:00:00:1.5", TIMECODE_PROBLEM_INVALID_TEXT),
        ("00:00:00:25", TIMECODE_PROBLEM_FRAME_OUT_OF_RANGE),
        ("00:00:00:30", TIMECODE_PROBLEM_FRAME_OUT_OF_RANGE),
        ("00:60:00:00", TIMECODE_PROBLEM_FIELD_OUT_OF_RANGE),
        ("00:00:60:00", TIMECODE_PROBLEM_FIELD_OUT_OF_RANGE),
        ("24:00:00:00", TIMECODE_PROBLEM_OUT_OF_RANGE),
        ("99:00:00:00", TIMECODE_PROBLEM_OUT_OF_RANGE),
        ("00;00;01;00", TIMECODE_PROBLEM_DROP_FRAME_UNSUPPORTED),
    ),
)
def test_rejected_labels_are_closed_tokens(text: str, problem: str) -> None:
    result = _parse_timecode(text, _RATE_25)
    assert result.at is None
    assert result.problem == problem
    assert result.normalized_from_negative is False


@pytest.mark.parametrize(
    "text",
    (
        "-00:00:01:00",
        "-00:00:00:01",
        "-1:02",
        " -00:00:01:00 ",
    ),
)
def test_negative_labels_normalize_to_the_program_start(text: str) -> None:
    result = _parse_timecode(text, _RATE_25)
    assert result.problem is None
    assert result.at == Time.zero()
    assert result.normalized_from_negative is True


def test_an_illegal_negative_label_is_still_rejected() -> None:
    # Normalizing a negative position is a rule about the sign, not about
    # accepting illegal text or an illegal frame field.
    assert (
        _parse_timecode("-00:00:00:99", _RATE_25).problem
        == TIMECODE_PROBLEM_FRAME_OUT_OF_RANGE
    )
    assert (
        _parse_timecode("-nope", _RATE_25).problem
        == TIMECODE_PROBLEM_INVALID_TEXT
    )
    assert (
        _parse_timecode("-24:00:00:00", _RATE_25).problem
        == TIMECODE_PROBLEM_OUT_OF_RANGE
    )


def test_the_same_label_means_a_different_frame_field_per_rate() -> None:
    # The highest legal frame field is rate - 1, so 29 is a frame at 30 fps and
    # an illegal field at 25 fps; 24 is a frame at both rates.
    assert _parse_timecode("00:00:00:29", _RATE_30).at == Time.frames(
        29, _RATE_30
    )
    assert (
        _parse_timecode("00:00:00:29", _RATE_25).problem
        == TIMECODE_PROBLEM_FRAME_OUT_OF_RANGE
    )
    assert _parse_timecode("00:00:00:24", _RATE_25).at == Time.frames(
        24, _RATE_25
    )
    # ... and one second stays one second in every rate.
    assert _parse_timecode("00:00:01:00", _RATE_25).at == Time.frames(
        25, _RATE_25
    )
    assert _parse_timecode("00:00:01:00", _RATE_30).at == Time.frames(
        30, _RATE_30
    )
