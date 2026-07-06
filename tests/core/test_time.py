from decimal import Decimal
from fractions import Fraction
from unittest import TestCase

from movix.core import CoreError, ErrorCode, FrameRate, Time, TimeRange

from tests.core.support import expect_core_error


class TimeContractTests(TestCase):
    def test_seconds_accepts_exact_inputs(self) -> None:
        self.assertEqual(Time.seconds(5), Time(5, 1))
        self.assertEqual(Time.seconds("2.5"), Time(5, 2))
        self.assertEqual(Time.seconds(Decimal("1.25")), Time(5, 4))
        self.assertEqual(Time.seconds(Fraction(3, 2)), Time(3, 2))

    def test_seconds_rejects_float_and_bool(self) -> None:
        for value in (2.5, True):
            with self.subTest(value=value):
                with expect_core_error(self, ErrorCode.INVALID_TIME):
                    Time.seconds(value)  # type: ignore[arg-type]

    def test_constructor_rejects_invalid_timescale(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_TIME):
            Time(1, 0)

    def test_rational_equality_hash_arithmetic_and_ordering(self) -> None:
        half = Time(1, 2)
        equivalent = Time(2, 4)
        self.assertEqual(half, equivalent)
        self.assertEqual(hash(half), hash(equivalent))
        self.assertEqual(half + Time(1, 4), Time(3, 4))
        self.assertEqual(half - Time(3, 4), Time(-1, 4))
        self.assertEqual(-half, Time(-1, 2))
        self.assertLess(half, Time(3, 4))

    def test_frames_uses_exact_frame_rate(self) -> None:
        rate = FrameRate(30_000, 1_001)
        self.assertEqual(Time.frames(1, rate), Time(1_001, 30_000))
        self.assertEqual(Time.frames(30_000, rate), Time(1_001, 1))


class FrameRateContractTests(TestCase):
    def test_rate_equality_and_compatibility_are_rational(self) -> None:
        self.assertEqual(FrameRate(50, 2), FrameRate(25, 1))
        self.assertTrue(FrameRate(25, 1).is_compatible_with(FrameRate(50, 1)))
        self.assertTrue(
            FrameRate(24_000, 1_001).is_compatible_with(
                FrameRate(48_000, 1_001)
            )
        )
        self.assertFalse(FrameRate(24, 1).is_compatible_with(FrameRate(25, 1)))

    def test_rate_alignment_is_exact(self) -> None:
        rate = FrameRate(25, 1)
        self.assertTrue(rate.is_aligned(Time(2, 25)))
        self.assertFalse(rate.is_aligned(Time(1, 100)))

    def test_rate_rejects_non_positive_values(self) -> None:
        for numerator, denominator in ((0, 1), (25, 0), (-25, 1)):
            with self.subTest(rate=(numerator, denominator)):
                with expect_core_error(self, ErrorCode.INVALID_TIME):
                    FrameRate(numerator, denominator)


class TimeRangeContractTests(TestCase):
    def test_range_is_left_closed_right_open(self) -> None:
        value = TimeRange(Time.seconds(1), Time.seconds(2))
        self.assertTrue(value.contains(Time.seconds(1)))
        self.assertTrue(value.contains_strict(Time.seconds(2)))
        self.assertFalse(value.contains_strict(Time.seconds(1)))
        self.assertFalse(value.contains(Time.seconds(3)))
        self.assertEqual(value.end, Time.seconds(3))

    def test_adjacent_ranges_do_not_overlap(self) -> None:
        left = TimeRange(Time.seconds(0), Time.seconds(2))
        right = TimeRange(Time.seconds(2), Time.seconds(3))
        self.assertFalse(left.overlaps(right))
        self.assertTrue(left.is_adjacent_to(right))

    def test_range_rejects_non_positive_duration(self) -> None:
        with expect_core_error(self, ErrorCode.INVALID_TIME_RANGE):
            TimeRange(Time.zero(), Time.zero())


class ErrorShapeContractTests(TestCase):
    def test_core_error_exposes_structured_fields(self) -> None:
        error = CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "missing",
            entity_id="clip-1",
            path="timelines.t1.items.clip-1",
            details={"kind": "clip"},
        )
        self.assertEqual(error.code, ErrorCode.ENTITY_NOT_FOUND)
        self.assertEqual(error.entity_id, "clip-1")
        self.assertEqual(error.path, "timelines.t1.items.clip-1")
        self.assertEqual(error.details, {"kind": "clip"})

