from __future__ import annotations

from fractions import Fraction
from unittest import TestCase

from movix.core import FrameRate, Time
from movix.ui.viewmodel import pixel_x_to_time


class PixelTimeMappingContractTests(TestCase):
    def test_maps_pixel_x_to_edit_rate_aligned_time(self) -> None:
        edit_rate = FrameRate(25, 1)

        self.assertEqual(
            pixel_x_to_time(
                0,
                pixels_per_second=100,
                edit_rate=edit_rate,
            ),
            Time.zero(),
        )
        self.assertEqual(
            pixel_x_to_time(
                4,
                pixels_per_second=100,
                edit_rate=edit_rate,
            ),
            Time.frames(1, edit_rate),
        )
        self.assertEqual(
            pixel_x_to_time(
                Fraction(8, 1),
                pixels_per_second=100,
                edit_rate=edit_rate,
            ),
            Time.frames(2, edit_rate),
        )

    def test_uses_nearest_frame_and_ties_round_to_later_frame(self) -> None:
        edit_rate = FrameRate(25, 1)

        self.assertEqual(
            pixel_x_to_time(
                1,
                pixels_per_second=100,
                edit_rate=edit_rate,
            ),
            Time.frames(0, edit_rate),
        )
        self.assertEqual(
            pixel_x_to_time(
                2,
                pixels_per_second=100,
                edit_rate=edit_rate,
            ),
            Time.frames(1, edit_rate),
        )
        self.assertEqual(
            pixel_x_to_time(
                3,
                pixels_per_second=100,
                edit_rate=edit_rate,
            ),
            Time.frames(1, edit_rate),
        )

    def test_fractional_pixel_input_stays_exact(self) -> None:
        edit_rate = FrameRate(25, 1)

        self.assertEqual(
            pixel_x_to_time(
                Fraction(11, 2),
                pixels_per_second=100,
                edit_rate=edit_rate,
            ),
            Time.frames(1, edit_rate),
        )
        self.assertEqual(
            pixel_x_to_time(
                Fraction(13, 2),
                pixels_per_second=100,
                edit_rate=edit_rate,
            ),
            Time.frames(2, edit_rate),
        )

    def test_fractional_edit_rate_alignment_is_exact(self) -> None:
        edit_rate = FrameRate(30_000, 1_001)

        one_frame = pixel_x_to_time(
            1_001,
            pixels_per_second=30_000,
            edit_rate=edit_rate,
        )
        tie_to_later_frame = pixel_x_to_time(
            Fraction(3_003, 2),
            pixels_per_second=30_000,
            edit_rate=edit_rate,
        )

        self.assertEqual(one_frame, Time.frames(1, edit_rate))
        self.assertTrue(edit_rate.is_aligned(one_frame))
        self.assertEqual(tie_to_later_frame, Time.frames(2, edit_rate))
        self.assertTrue(edit_rate.is_aligned(tie_to_later_frame))

    def test_rejects_float_bool_and_non_exact_pixel_input(self) -> None:
        edit_rate = FrameRate(25, 1)

        for value in (1.0, True, "1"):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    pixel_x_to_time(
                        value,  # type: ignore[arg-type]
                        pixels_per_second=100,
                        edit_rate=edit_rate,
                    )

    def test_rejects_invalid_pixels_per_second(self) -> None:
        edit_rate = FrameRate(25, 1)

        for value in (0, -1):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    pixel_x_to_time(
                        1,
                        pixels_per_second=value,
                        edit_rate=edit_rate,
                    )

        for value in (100.0, True):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    pixel_x_to_time(
                        1,
                        pixels_per_second=value,  # type: ignore[arg-type]
                        edit_rate=edit_rate,
                    )

    def test_requires_frame_rate(self) -> None:
        with self.assertRaises(TypeError):
            pixel_x_to_time(
                1,
                pixels_per_second=100,
                edit_rate="25",  # type: ignore[arg-type]
            )