"""Program/Timeline Record In/Out session state and three/four-point planning.

Final production consumer: movix.ui.qt _WorkspacePreviewRuntime (Program Monitor
Record In/Out/Clear controls and range projection), movix.ui.qt.product_shell
Insert/Overwrite dispatch, and the Insert/Overwrite commands that consume the
resolved record time.

Next wiring gate: none; this owner is consumed by the Program Monitor and the
Source-to-Timeline Insert/Overwrite dispatch in the same product path.

Deletion condition: Only deleted or replaced if the Program/Timeline record
In/Out model is superseded by an accepted ADR/Contract.

Record In/Out is per-tab session state. It never modifies the Project, history,
dirty, or Project revision, and does not enter Project JSON. Source In/Out and
Record In/Out stay independent: Source marks choose the source range, Record
marks choose the program position range (``TE-REQ-055``).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import FrameRate, Time, TimeRange


class RecordRangeBlockerCode(str, Enum):
    """Structured, recoverable record-range blockers."""

    RECORD_RANGE_NOT_ALIGNED = "record_range_not_aligned"
    RECORD_RANGE_OUT_OF_BOUNDS = "record_range_out_of_bounds"
    RECORD_RANGE_DURATION_MISMATCH = "record_range_duration_mismatch"


_BLOCKER_MESSAGES: dict[RecordRangeBlockerCode, tuple[str, str]] = {
    RecordRangeBlockerCode.RECORD_RANGE_NOT_ALIGNED: (
        "The record range does not align to the Sequence edit rate",
        "Move the record In/Out to a whole frame of the current edit rate",
    ),
    RecordRangeBlockerCode.RECORD_RANGE_OUT_OF_BOUNDS: (
        "The derived record In would be earlier than the Sequence start",
        "Set a later record Out or a shorter source range",
    ),
    RecordRangeBlockerCode.RECORD_RANGE_DURATION_MISMATCH: (
        "The source and record ranges have different durations",
        "Make both ranges the same length or clear one record In/Out",
    ),
}


@dataclass(frozen=True, slots=True)
class RecordRangeBlocker:
    """One structured, recoverable record-range blocker."""

    code: RecordRangeBlockerCode
    message: str = ""
    recovery: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.code, RecordRangeBlockerCode):
            raise TypeError("code must be a RecordRangeBlockerCode")

    @classmethod
    def build(cls, code: RecordRangeBlockerCode) -> RecordRangeBlocker:
        message, recovery = _BLOCKER_MESSAGES[code]
        return cls(code=code, message=message, recovery=recovery)


@dataclass(frozen=True, slots=True)
class RecordRange:
    """Immutable Program/Timeline record mark state.

    A record range may be unset (no marks), half-set (exactly one of In/Out),
    or complete (both marks, strictly non-empty with ``in < out``). Exact
    ``Time`` values only; float seconds and pixel counts are rejected.
    """

    in_time: Time | None = None
    out_time: Time | None = None

    def __post_init__(self) -> None:
        for name in ("in_time", "out_time"):
            value = getattr(self, name)
            if value is None:
                continue
            if not isinstance(value, Time):
                raise TypeError(f"{name} must be a Time or None")
            if value < Time.zero():
                raise ValueError(f"{name} must not be earlier than the Sequence start")
        if (
            self.in_time is not None
            and self.out_time is not None
            and self.in_time >= self.out_time
        ):
            raise ValueError(
                "A complete record range must satisfy record In < record Out"
            )

    @classmethod
    def unset(cls) -> RecordRange:
        return cls(in_time=None, out_time=None)

    @property
    def has_point(self) -> bool:
        """True when at least one record mark is set."""
        return self.in_time is not None or self.out_time is not None

    @property
    def is_complete(self) -> bool:
        """True when both record marks are set."""
        return self.in_time is not None and self.out_time is not None

    @property
    def duration(self) -> Time | None:
        if self.in_time is None or self.out_time is None:
            return None
        return self.out_time - self.in_time

    def with_in_time(self, value: Time, *, edit_rate: FrameRate) -> RecordRange:
        """Return a new range with record In set, rejecting invalid values."""
        _require_aligned(value, edit_rate, "record In")
        if self.out_time is not None and value >= self.out_time:
            raise ValueError("record In must be strictly earlier than record Out")
        return RecordRange(in_time=value, out_time=self.out_time)

    def with_out_time(self, value: Time, *, edit_rate: FrameRate) -> RecordRange:
        """Return a new range with record Out set, rejecting invalid values."""
        _require_aligned(value, edit_rate, "record Out")
        if self.in_time is not None and value <= self.in_time:
            raise ValueError("record Out must be strictly later than record In")
        return RecordRange(in_time=self.in_time, out_time=value)

    def clear(self) -> RecordRange:
        return RecordRange.unset()


def _require_aligned(value: Time, edit_rate: FrameRate, label: str) -> None:
    if not isinstance(value, Time):
        raise TypeError(f"{label} must be a Time")
    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    if value < Time.zero():
        raise ValueError(f"{label} must not be earlier than the Sequence start")
    if not edit_rate.is_aligned(value):
        raise ValueError(f"{label} must align to the current Sequence edit rate")


class RecordRangeSession:
    """Per-tab session cache for the Program/Timeline record In/Out range.

    Session-only: no Project mutation, history, dirty, or revision change.
    Switching tabs keeps each tab's own range; closing a tab discards it.
    """

    def __init__(self, edit_rate: FrameRate | None = None) -> None:
        if edit_rate is not None and not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate or None")
        self._edit_rate = edit_rate
        self._range = RecordRange.unset()

    @property
    def edit_rate(self) -> FrameRate | None:
        return self._edit_rate

    def set_edit_rate(self, edit_rate: FrameRate) -> None:
        if not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        self._edit_rate = edit_rate

    def range(self) -> RecordRange:
        return self._range

    def has_range(self) -> bool:
        return self._range.has_point

    def mark_in(self, time: Time) -> RecordRange:
        """Set record In, preserving the existing range when rejected."""
        edit_rate = self._require_edit_rate()
        updated = self._range.with_in_time(time, edit_rate=edit_rate)
        self._range = updated
        return updated

    def mark_out(self, time: Time) -> RecordRange:
        """Set record Out, preserving the existing range when rejected."""
        edit_rate = self._require_edit_rate()
        updated = self._range.with_out_time(time, edit_rate=edit_rate)
        self._range = updated
        return updated

    def clear(self) -> None:
        self._range = RecordRange.unset()

    def _require_edit_rate(self) -> FrameRate:
        if self._edit_rate is None:
            raise RuntimeError("record range session has no Sequence edit rate")
        return self._edit_rate


@dataclass(frozen=True, slots=True)
class RecordPointPlan:
    """Resolved record position for one Insert/Overwrite request.

    ``record_range`` is the effective program range: the explicit four-point
    range, the three-point range derived from the source duration, or ``None``
    when only the Program playhead is used. ``blocker`` is set instead of a
    usable record time when the marks cannot produce one.
    """

    record_time: Time | None
    record_range: TimeRange | None
    derived: bool
    blocker: RecordRangeBlocker | None = None

    def __post_init__(self) -> None:
        if self.blocker is None:
            if not isinstance(self.record_time, Time):
                raise TypeError("a ready plan requires a record_time Time")
            if (self.record_time < Time.zero()):
                raise ValueError("record_time must not be negative")
        else:
            if self.record_time is not None or self.record_range is not None:
                raise ValueError("a blocked plan must not carry a record position")

    @property
    def is_ready(self) -> bool:
        return self.blocker is None


def plan_record_points(
    *,
    source_range: TimeRange,
    record_range: RecordRange,
    playhead: Time,
    edit_rate: FrameRate,
) -> RecordPointPlan:
    """Resolve the record position for one Insert/Overwrite request.

    - No record mark set: use the Program playhead (``TE-REQ-055``).
    - One record mark set (three-point): derive the missing mark from the exact
      source duration at the current edit rate.
    - Both record marks set (four-point): require equal source and record
      durations; a mismatch is rejected instead of silently changing either
      user range.
    """
    if not isinstance(source_range, TimeRange):
        raise TypeError("source_range must be a TimeRange")
    if not isinstance(record_range, RecordRange):
        raise TypeError("record_range must be a RecordRange")
    if not isinstance(playhead, Time):
        raise TypeError("playhead must be a Time")
    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")

    duration = source_range.duration

    if not record_range.has_point:
        return RecordPointPlan(
            record_time=playhead,
            record_range=None,
            derived=False,
        )

    if record_range.is_complete:
        in_time = record_range.in_time
        out_time = record_range.out_time
        assert in_time is not None and out_time is not None
        if not (edit_rate.is_aligned(in_time) and edit_rate.is_aligned(out_time)):
            return _blocked(RecordRangeBlockerCode.RECORD_RANGE_NOT_ALIGNED)
        if out_time - in_time != duration:
            return _blocked(RecordRangeBlockerCode.RECORD_RANGE_DURATION_MISMATCH)
        return RecordPointPlan(
            record_time=in_time,
            record_range=TimeRange.from_start_end(in_time, out_time),
            derived=False,
        )

    if not edit_rate.is_aligned(duration):
        return _blocked(RecordRangeBlockerCode.RECORD_RANGE_NOT_ALIGNED)

    if record_range.in_time is not None:
        in_time = record_range.in_time
        if not edit_rate.is_aligned(in_time):
            return _blocked(RecordRangeBlockerCode.RECORD_RANGE_NOT_ALIGNED)
        out_time = in_time + duration
    else:
        out_time = record_range.out_time
        assert out_time is not None
        if not edit_rate.is_aligned(out_time):
            return _blocked(RecordRangeBlockerCode.RECORD_RANGE_NOT_ALIGNED)
        in_time = out_time - duration
        if in_time < Time.zero():
            return _blocked(RecordRangeBlockerCode.RECORD_RANGE_OUT_OF_BOUNDS)

    return RecordPointPlan(
        record_time=in_time,
        record_range=TimeRange.from_start_end(in_time, out_time),
        derived=True,
    )


def _blocked(code: RecordRangeBlockerCode) -> RecordPointPlan:
    return RecordPointPlan(
        record_time=None,
        record_range=None,
        derived=False,
        blocker=RecordRangeBlocker.build(code),
    )


__all__ = [
    "RecordPointPlan",
    "RecordRange",
    "RecordRangeBlocker",
    "RecordRangeBlockerCode",
    "RecordRangeSession",
    "plan_record_points",
]
