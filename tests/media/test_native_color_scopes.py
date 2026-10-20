"""Native shared-compositor grading and Program scope measurement oracles.

The expected values below are computed by an independent Python implementation
of the documented formula rather than by calling the production kernel twice.
"""

from __future__ import annotations

import math
from fractions import Fraction

import pytest

from movix.core import (
    ClipColorAdjustments,
    ClipTransform,
    ProgramCanvas,
    VideoDisplayTransform,
)
from movix.media import (
    CanvasCompositorLayer,
    ProgramScopeMeasurement,
    compose_program_canvas_layers,
    measure_program_scopes,
)
from movix.media._native import native_module_available

pytestmark = pytest.mark.skipif(
    not native_module_available(),
    reason="the native compositor extension is not built",
)


def _eotf(value: float) -> float:
    if value <= 0.0:
        return 0.0
    if value < 0.081:
        return value / 4.5
    return ((value + 0.099) / 1.099) ** (1.0 / 0.45)


def _oetf(value: float) -> float:
    if value <= 0.0:
        return 0.0
    if value < 0.018:
        return 4.5 * value
    return 1.099 * value ** 0.45 - 0.099


def _encode(value: float) -> int:
    return int(math.floor(_oetf(max(0.0, min(1.0, value))) * 255.0 + 0.5))


def _compose(raster: bytes, width: int, height: int, color):
    layer = CanvasCompositorLayer(
        raster,
        width,
        height,
        VideoDisplayTransform(),
        Fraction(1),
        ClipTransform(),
        Fraction(1),
        color=color,
    )
    return compose_program_canvas_layers(
        ProgramCanvas(width, height, Fraction(1)), (layer,)
    )


def test_neutral_grading_is_byte_identical() -> None:
    raster = bytes(
        (
            0,
            0,
            0,
            17,
            64,
            200,
            255,
            128,
            3,
            10,
            20,
            30,
        )
    )
    assert _compose(raster, 2, 2, ClipColorAdjustments()) == raster


def test_exposure_uses_linear_light_gain() -> None:
    source = 128
    expected = _encode(_eotf(source / 255.0) * 2.0)
    output = _compose(
        bytes((source, source, source)), 1, 1,
        ClipColorAdjustments(exposure_stops=Fraction(1)),
    )
    assert tuple(output) == (expected, expected, expected)


def test_contrast_pivots_around_linear_mid_grey() -> None:
    source = 128
    linear = _eotf(source / 255.0)
    expected = _encode(0.18 * (linear / 0.18) ** 2.0)
    output = _compose(
        bytes((source, source, source)), 1, 1,
        ClipColorAdjustments(contrast=Fraction(2)),
    )
    assert tuple(output) == (expected, expected, expected)


def test_zero_saturation_collapses_to_bt709_luminance() -> None:
    expected = _encode(0.2126)
    output = _compose(
        bytes((255, 0, 0)), 1, 1,
        ClipColorAdjustments(saturation=Fraction(0)),
    )
    assert tuple(output) == (expected, expected, expected)


def test_white_balance_moves_grey_warm_and_cool() -> None:
    warm = _compose(
        bytes((128, 128, 128)), 1, 1,
        ClipColorAdjustments(temperature_kelvin=Fraction(9300)),
    )
    cool = _compose(
        bytes((128, 128, 128)), 1, 1,
        ClipColorAdjustments(temperature_kelvin=Fraction(3200)),
    )
    assert warm[0] > warm[2]
    assert cool[2] > cool[0]


def test_scopes_measure_known_luma_black_white_and_primaries() -> None:
    black = measure_program_scopes(bytes((0, 0, 0)), 1, 1)
    white = measure_program_scopes(bytes((255, 255, 255)), 1, 1)
    grey = measure_program_scopes(bytes((128, 128, 128)), 1, 1)
    red = measure_program_scopes(bytes((255, 0, 0)), 1, 1)
    green = measure_program_scopes(bytes((0, 255, 0)), 1, 1)
    blue = measure_program_scopes(bytes((0, 0, 255)), 1, 1)

    assert isinstance(black, ProgramScopeMeasurement)
    assert black.luma_histogram[0] == 1
    assert white.luma_histogram[255] == 1
    assert grey.luma_histogram[128] == 1
    assert black.waveform[255 * 256] != 0
    assert white.waveform[0] != 0

    parade_width = 768
    for measurement, panel, code in (
        (red, 0, 255),
        (green, 1, 255),
        (blue, 2, 255),
    ):
        assert measurement.parade[(255 - code) * parade_width + panel * 256] != 0


def test_scopes_vectorscope_places_neutral_and_chroma_directions() -> None:
    neutral = measure_program_scopes(bytes((128, 128, 128)), 1, 1)
    center_hits = [
        (row, column)
        for row in (127, 128)
        for column in (127, 128)
        if neutral.vectorscope[row * 256 + column] != 0
    ]
    assert center_hits

    red = measure_program_scopes(bytes((255, 0, 0)), 1, 1)
    blue = measure_program_scopes(bytes((0, 0, 255)), 1, 1)

    def brightest(grid: bytes) -> tuple[int, int]:
        index = max(range(len(grid)), key=lambda item: grid[item])
        return index // 256, index % 256

    red_row, red_column = brightest(red.vectorscope)
    blue_row, blue_column = brightest(blue.vectorscope)
    assert red_column > 200
    assert blue_row < 128
    assert blue_column < 128


def test_scopes_reject_mismatched_buffers() -> None:
    with pytest.raises(Exception):
        measure_program_scopes(b"\x00\x00", 2, 2)
    with pytest.raises(Exception):
        measure_program_scopes(b"", 0, 1)
