from __future__ import annotations

from fractions import Fraction
from threading import Event

import pytest

from movix.core import VideoDisplayTransform
from movix.media._frame_sampling import (
    _transform_rgb,
    resize_rgb_to_cover,
    resize_rgb_to_fit,
)


RED = (255, 0, 0)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)


def _image(rows: list[list[tuple[int, int, int]]]) -> tuple[bytes, int, int]:
    width = len(rows[0])
    height = len(rows)
    payload = bytearray()
    for row in rows:
        assert len(row) == width
        for pixel in row:
            payload.extend(pixel)
    return bytes(payload), width, height


def _pixel(
    payload: bytes,
    width: int,
    x: int,
    y: int,
) -> tuple[int, int, int]:
    offset = (y * width + x) * 3
    return payload[offset], payload[offset + 1], payload[offset + 2]


def _rows(
    payload: bytes,
    width: int,
    height: int,
) -> list[list[tuple[int, int, int]]]:
    return [
        [_pixel(payload, width, x, y) for x in range(width)]
        for y in range(height)
    ]


def test_cover_crops_wider_source_to_center_columns() -> None:
    payload, width, height = _image(
        [
            [RED, GREEN, BLUE, WHITE],
            [RED, GREEN, BLUE, WHITE],
        ]
    )
    resized, out_width, out_height = resize_rgb_to_cover(
        payload,
        width,
        height,
        Fraction(1, 1),
        VideoDisplayTransform(),
        2,
        2,
        Event(),
    )
    assert (out_width, out_height) == (2, 2)
    # A 4x2 source covering a square cell must keep the two center columns,
    # never columns 0 and 2 and never a horizontal stretch.
    assert _rows(resized, out_width, out_height) == [
        [GREEN, BLUE],
        [GREEN, BLUE],
    ]


def test_cover_crops_taller_source_to_center_rows() -> None:
    payload, width, height = _image(
        [
            [RED],
            [GREEN],
            [BLUE],
            [WHITE],
        ]
    )
    resized, out_width, out_height = resize_rgb_to_cover(
        payload,
        width,
        height,
        Fraction(1, 1),
        VideoDisplayTransform(),
        2,
        2,
        Event(),
    )
    assert (out_width, out_height) == (2, 2)
    assert _rows(resized, out_width, out_height) == [
        [GREEN, GREEN],
        [GREEN, GREEN],
    ]


def test_cover_uses_target_aspect_with_non_square_pixels() -> None:
    payload, width, height = _image(
        [
            [RED, GREEN, BLUE, WHITE],
            [RED, GREEN, BLUE, WHITE],
        ]
    )
    resized, out_width, out_height = resize_rgb_to_cover(
        payload,
        width,
        height,
        Fraction(2, 1),
        VideoDisplayTransform(),
        2,
        2,
        Event(),
    )
    assert (out_width, out_height) == (2, 2)
    # With pixel aspect 2:1 the 4x2 source displays as 8:2; a square cell keeps
    # exactly one pixel column, centered.
    assert _rows(resized, out_width, out_height) == [
        [GREEN, GREEN],
        [GREEN, GREEN],
    ]


def test_cover_keeps_wide_source_inside_a_wide_cell() -> None:
    payload, width, height = _image(
        [
            [RED, GREEN, BLUE, WHITE],
            [RED, GREEN, BLUE, WHITE],
        ]
    )
    resized, out_width, out_height = resize_rgb_to_cover(
        payload,
        width,
        height,
        Fraction(1, 1),
        VideoDisplayTransform(),
        4,
        2,
        Event(),
    )
    assert (out_width, out_height) == (4, 2)
    assert resized == payload


def test_rotation_90_moves_top_left_to_top_right() -> None:
    payload, width, height = _image(
        [
            [RED, GREEN],
            [BLUE, WHITE],
            [BLACK, GREEN],
        ]
    )
    rotated, out_width, out_height = _transform_rgb(
        payload,
        width,
        height,
        VideoDisplayTransform(rotation_degrees_cw=90),
        Event(),
    )
    assert (out_width, out_height) == (3, 2)
    assert _rows(rotated, out_width, out_height) == [
        [BLACK, BLUE, RED],
        [GREEN, WHITE, GREEN],
    ]


def test_cover_after_rotation_crops_on_cell_aspect() -> None:
    payload, width, height = _image(
        [
            [RED, GREEN],
            [BLUE, WHITE],
            [BLACK, GREEN],
        ]
    )
    rotated, rotated_width, rotated_height = _transform_rgb(
        payload,
        width,
        height,
        VideoDisplayTransform(rotation_degrees_cw=90),
        Event(),
    )
    resized, out_width, out_height = resize_rgb_to_cover(
        rotated,
        rotated_width,
        rotated_height,
        Fraction(1, 1),
        VideoDisplayTransform(rotation_degrees_cw=90),
        1,
        1,
        Event(),
    )
    assert (out_width, out_height) == (1, 1)
    # 3x2 rotated display is wider than square: keep the center column.
    assert _rows(resized, out_width, out_height) == [[WHITE]]


def test_fit_preserves_full_frame_aspect() -> None:
    payload, width, height = _image(
        [
            [RED, GREEN, BLUE, WHITE],
            [RED, GREEN, BLUE, WHITE],
        ]
    )
    resized, out_width, out_height = resize_rgb_to_fit(
        payload,
        width,
        height,
        Fraction(1, 1),
        VideoDisplayTransform(),
        2,
        2,
        Event(),
    )
    assert (out_width, out_height) == (2, 1)
    # Fit keeps the full width, only downscaling both axes.
    assert _rows(resized, out_width, out_height) == [[GREEN, WHITE]]
