from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Any

from ._types import SecondsValue
from .errors import CoreError, ErrorCode


def _invalid_time(message: str, **details: object) -> CoreError:
    return CoreError(
        ErrorCode.INVALID_TIME,
        message,
        details={key: repr(value) for key, value in details.items()},
    )


def _invalid_range(message: str, **details: object) -> CoreError:
    return CoreError(
        ErrorCode.INVALID_TIME_RANGE,
        message,
        details={key: repr(value) for key, value in details.items()},
    )


@dataclass(frozen=True, slots=True, eq=False)
class Time:
    value: int
    timescale: int

    def __post_init__(self) -> None:
        if (
            isinstance(self.value, bool)
            or isinstance(self.timescale, bool)
            or not isinstance(self.value, int)
            or not isinstance(self.timescale, int)
        ):
            raise _invalid_time(
                "Time value and timescale must be integers",
                value=self.value,
                timescale=self.timescale,
            )
        if self.timescale <= 0:
            raise _invalid_time(
                "Time timescale must be greater than zero",
                timescale=self.timescale,
            )

    @classmethod
    def zero(cls) -> Time:
        return cls(0, 1)

    @classmethod
    def seconds(cls, value: SecondsValue) -> Time:
        if isinstance(value, bool) or isinstance(value, float):
            raise _invalid_time(
                "Time.seconds() does not accept bool or float",
                value=value,
            )

        try:
            if isinstance(value, int):
                fraction = Fraction(value, 1)
            elif isinstance(value, str):
                fraction = Fraction(value)
            elif isinstance(value, (Decimal, Fraction)):
                fraction = Fraction(value)
            else:
                raise TypeError
        except (TypeError, ValueError, ZeroDivisionError, OverflowError) as error:
            raise _invalid_time(
                "Time.seconds() requires an exact finite value",
                value=value,
            ) from error

        return cls(fraction.numerator, fraction.denominator)

    @classmethod
    def frames(cls, frame_count: int, rate: FrameRate) -> Time:
        if isinstance(frame_count, bool) or not isinstance(frame_count, int):
            raise _invalid_time(
                "Frame count must be an integer",
                frame_count=frame_count,
            )
        if not isinstance(rate, FrameRate):
            raise _invalid_time("rate must be a FrameRate", rate=rate)
        return cls(frame_count * rate.denominator, rate.numerator)

    def to_fraction(self) -> Fraction:
        return Fraction(self.value, self.timescale)

    def __add__(self, other: Time) -> Time:
        if not isinstance(other, Time):
            return NotImplemented
        value = self.to_fraction() + other.to_fraction()
        return Time(value.numerator, value.denominator)

    def __sub__(self, other: Time) -> Time:
        if not isinstance(other, Time):
            return NotImplemented
        value = self.to_fraction() - other.to_fraction()
        return Time(value.numerator, value.denominator)

    def __neg__(self) -> Time:
        return Time(-self.value, self.timescale)

    def __eq__(self, other: Any) -> bool:
        if not isinstance(other, Time):
            return NotImplemented
        return self.to_fraction() == other.to_fraction()

    def __lt__(self, other: Time) -> bool:
        if not isinstance(other, Time):
            return NotImplemented
        return self.to_fraction() < other.to_fraction()

    def __le__(self, other: Time) -> bool:
        if not isinstance(other, Time):
            return NotImplemented
        return self.to_fraction() <= other.to_fraction()

    def __gt__(self, other: Time) -> bool:
        if not isinstance(other, Time):
            return NotImplemented
        return self.to_fraction() > other.to_fraction()

    def __ge__(self, other: Time) -> bool:
        if not isinstance(other, Time):
            return NotImplemented
        return self.to_fraction() >= other.to_fraction()

    def __hash__(self) -> int:
        return hash(self.to_fraction())


@dataclass(frozen=True, slots=True, eq=False)
class FrameRate:
    numerator: int
    denominator: int = 1

    def __post_init__(self) -> None:
        if (
            isinstance(self.numerator, bool)
            or isinstance(self.denominator, bool)
            or not isinstance(self.numerator, int)
            or not isinstance(self.denominator, int)
        ):
            raise _invalid_time(
                "FrameRate numerator and denominator must be integers",
                numerator=self.numerator,
                denominator=self.denominator,
            )
        if self.numerator <= 0 or self.denominator <= 0:
            raise _invalid_time(
                "FrameRate numerator and denominator must be greater than zero",
                numerator=self.numerator,
                denominator=self.denominator,
            )

    def _fraction(self) -> Fraction:
        return Fraction(self.numerator, self.denominator)

    @property
    def frame_duration(self) -> Time:
        return Time(self.denominator, self.numerator)

    def is_compatible_with(self, other: FrameRate) -> bool:
        if not isinstance(other, FrameRate):
            raise _invalid_time("other must be a FrameRate", other=other)
        ratio = self._fraction() / other._fraction()
        return ratio.denominator == 1 or ratio.numerator == 1

    def is_aligned(self, time: Time) -> bool:
        if not isinstance(time, Time):
            raise _invalid_time("time must be a Time", time=time)
        frame_position = time.to_fraction() * self._fraction()
        return frame_position.denominator == 1

    def __eq__(self, other: Any) -> bool:
        if not isinstance(other, FrameRate):
            return NotImplemented
        return self._fraction() == other._fraction()

    def __hash__(self) -> int:
        return hash(self._fraction())


@dataclass(frozen=True, slots=True)
class TimeRange:
    start: Time
    duration: Time

    def __post_init__(self) -> None:
        if not isinstance(self.start, Time) or not isinstance(self.duration, Time):
            raise _invalid_range(
                "TimeRange start and duration must be Time values",
                start=self.start,
                duration=self.duration,
            )
        if self.duration.to_fraction() <= 0:
            raise _invalid_range(
                "TimeRange duration must be greater than zero",
                duration=self.duration,
            )

    @classmethod
    def from_start_end(cls, start: Time, end: Time) -> TimeRange:
        if not isinstance(start, Time) or not isinstance(end, Time):
            raise _invalid_range(
                "TimeRange boundaries must be Time values",
                start=start,
                end=end,
            )
        return cls(start=start, duration=end - start)

    @property
    def end(self) -> Time:
        return self.start + self.duration

    def contains(self, time: Time) -> bool:
        if not isinstance(time, Time):
            raise _invalid_time("time must be a Time", time=time)
        return self.start <= time < self.end

    def contains_strict(self, time: Time) -> bool:
        if not isinstance(time, Time):
            raise _invalid_time("time must be a Time", time=time)
        return self.start < time < self.end

    def overlaps(self, other: TimeRange) -> bool:
        if not isinstance(other, TimeRange):
            raise _invalid_range("other must be a TimeRange", other=other)
        return self.start < other.end and other.start < self.end

    def is_adjacent_to(self, other: TimeRange) -> bool:
        if not isinstance(other, TimeRange):
            raise _invalid_range("other must be a TimeRange", other=other)
        return self.end == other.start or other.end == self.start
