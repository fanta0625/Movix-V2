"""Tests for the Program/Timeline record range and three/four-point planning."""

from __future__ import annotations

import pytest

from movix.app import (
    RecordPointPlan,
    RecordRange,
    RecordRangeBlocker,
    RecordRangeBlockerCode,
    RecordRangeSession,
    plan_record_points,
)
from movix.core import FrameRate, Time, TimeRange

_RATE = FrameRate(30)


def _range(*, start_frames: int, duration_frames: int) -> TimeRange:
    return TimeRange.from_start_end(
        Time.frames(start_frames, _RATE),
        Time.frames(start_frames + duration_frames, _RATE),
    )


def test_record_range_unset_and_complete() -> None:
    unset = RecordRange.unset()
    assert not unset.has_point
    assert not unset.is_complete
    assert unset.duration is None

    partial = RecordRange(in_time=Time.frames(10, _RATE))
    assert partial.has_point
    assert not partial.is_complete
    assert partial.duration is None

    complete = RecordRange(
        in_time=Time.frames(10, _RATE),
        out_time=Time.frames(40, _RATE),
    )
    assert complete.is_complete
    assert complete.duration == Time.frames(30, _RATE)


def test_record_range_rejects_invalid_values() -> None:
    with pytest.raises(TypeError, match="must be a Time"):
        RecordRange(in_time=1.5)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="must not be earlier"):
        RecordRange(in_time=Time.frames(-1, _RATE))
    with pytest.raises(ValueError, match="record In < record Out"):
        RecordRange(
            in_time=Time.frames(40, _RATE),
            out_time=Time.frames(40, _RATE),
        )


def test_session_marks_require_alignment_and_preserve_on_rejection() -> None:
    session = RecordRangeSession(_RATE)
    session.mark_in(Time.frames(30, _RATE))
    assert session.range().in_time == Time.frames(30, _RATE)

    # Out before In is rejected and preserves the existing In.
    with pytest.raises(ValueError, match="strictly later"):
        session.mark_out(Time.frames(10, _RATE))
    assert session.range().out_time is None
    assert session.range().in_time == Time.frames(30, _RATE)

    # Non-frame-aligned marks are rejected.
    with pytest.raises(ValueError, match="align"):
        session.mark_in(Time(1, 7))
    assert session.range().in_time == Time.frames(30, _RATE)

    session.mark_out(Time.frames(90, _RATE))
    assert session.range().is_complete
    session.clear()
    assert not session.range().has_point


def test_session_without_edit_rate_rejects_marking() -> None:
    session = RecordRangeSession()
    with pytest.raises(RuntimeError, match="edit rate"):
        session.mark_in(Time.frames(1, _RATE))
    session.set_edit_rate(_RATE)
    session.mark_in(Time.frames(1, _RATE))
    assert session.range().in_time == Time.frames(1, _RATE)


def test_plan_without_record_points_uses_program_playhead() -> None:
    plan = plan_record_points(
        source_range=_range(start_frames=0, duration_frames=90),
        record_range=RecordRange.unset(),
        playhead=Time.frames(45, _RATE),
        edit_rate=_RATE,
    )
    assert plan.is_ready
    assert plan.record_time == Time.frames(45, _RATE)
    assert plan.record_range is None
    assert not plan.derived


def test_plan_three_point_derives_missing_record_out() -> None:
    plan = plan_record_points(
        source_range=_range(start_frames=0, duration_frames=90),
        record_range=RecordRange(in_time=Time.frames(30, _RATE)),
        playhead=Time.frames(999, _RATE),
        edit_rate=_RATE,
    )
    assert plan.is_ready
    assert plan.derived
    assert plan.record_time == Time.frames(30, _RATE)
    assert plan.record_range == _range(start_frames=30, duration_frames=90)


def test_plan_three_point_derives_missing_record_in() -> None:
    plan = plan_record_points(
        source_range=_range(start_frames=0, duration_frames=60),
        record_range=RecordRange(out_time=Time.frames(120, _RATE)),
        playhead=Time.zero(),
        edit_rate=_RATE,
    )
    assert plan.is_ready
    assert plan.derived
    assert plan.record_time == Time.frames(60, _RATE)
    assert plan.record_range == _range(start_frames=60, duration_frames=60)


def test_plan_three_point_derived_in_before_start_is_rejected() -> None:
    plan = plan_record_points(
        source_range=_range(start_frames=0, duration_frames=90),
        record_range=RecordRange(out_time=Time.frames(30, _RATE)),
        playhead=Time.zero(),
        edit_rate=_RATE,
    )
    assert not plan.is_ready
    assert plan.record_time is None
    assert plan.blocker is not None
    assert (
        plan.blocker.code is RecordRangeBlockerCode.RECORD_RANGE_OUT_OF_BOUNDS
    )


def test_plan_three_point_rejects_unaligned_source_duration() -> None:
    # A 1/7s source duration is not a whole number of 30 fps frames.
    source_range = TimeRange.from_start_end(Time(0, 1), Time(1, 7))
    plan = plan_record_points(
        source_range=source_range,
        record_range=RecordRange(in_time=Time.frames(0, _RATE)),
        playhead=Time.zero(),
        edit_rate=_RATE,
    )
    assert not plan.is_ready
    assert plan.blocker is not None
    assert plan.blocker.code is RecordRangeBlockerCode.RECORD_RANGE_NOT_ALIGNED


def test_plan_four_point_equal_duration_is_ready() -> None:
    plan = plan_record_points(
        source_range=_range(start_frames=10, duration_frames=60),
        record_range=RecordRange(
            in_time=Time.frames(40, _RATE),
            out_time=Time.frames(100, _RATE),
        ),
        playhead=Time.frames(7, _RATE),
        edit_rate=_RATE,
    )
    assert plan.is_ready
    assert not plan.derived
    assert plan.record_time == Time.frames(40, _RATE)
    assert plan.record_range == _range(start_frames=40, duration_frames=60)


def test_plan_four_point_duration_mismatch_is_rejected() -> None:
    plan = plan_record_points(
        source_range=_range(start_frames=10, duration_frames=60),
        record_range=RecordRange(
            in_time=Time.frames(40, _RATE),
            out_time=Time.frames(130, _RATE),
        ),
        playhead=Time.zero(),
        edit_rate=_RATE,
    )
    assert not plan.is_ready
    assert plan.record_time is None
    assert plan.record_range is None
    assert plan.blocker is not None
    assert (
        plan.blocker.code
        is RecordRangeBlockerCode.RECORD_RANGE_DURATION_MISMATCH
    )


def test_plan_rejects_wrong_argument_types() -> None:
    with pytest.raises(TypeError, match="source_range"):
        plan_record_points(
            source_range=(0, 1),  # type: ignore[arg-type]
            record_range=RecordRange.unset(),
            playhead=Time.zero(),
            edit_rate=_RATE,
        )


def test_blocker_build_carries_message_and_recovery() -> None:
    blocker = RecordRangeBlocker.build(
        RecordRangeBlockerCode.RECORD_RANGE_DURATION_MISMATCH
    )
    assert blocker.message
    assert blocker.recovery


def test_blocked_plan_cannot_carry_positions() -> None:
    with pytest.raises(ValueError, match="blocked plan"):
        RecordPointPlan(
            record_time=Time.zero(),
            record_range=None,
            derived=False,
            blocker=RecordRangeBlocker.build(
                RecordRangeBlockerCode.RECORD_RANGE_NOT_ALIGNED
            ),
        )
