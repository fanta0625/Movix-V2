"""Controlled Lottie features verified with independent pixel/geometry oracles."""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.core import AnimationResource
from movix.media import (
    animation_resource_resolution,
    local_media_target,
    probe_animation_target,
    render_animation_frame,
)

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "media" / "animation"


def _resource(name: str) -> AnimationResource:
    path = _FIXTURES / name
    probe = probe_animation_target(local_media_target(path.resolve()))
    return AnimationResource(
        f"animation-{path.stem}",
        path.stem,
        local_media_target(path.resolve()),
        probe.content_sha256,
        probe.width,
        probe.height,
        probe.frame_count,
        probe.frame_rate,
    )


def _frame(name: str) -> tuple[bytes, int, int]:
    resolution = animation_resource_resolution(_resource(name))
    assert resolution.is_resolved
    raster = render_animation_frame(
        resolution, frame=0, width=64, height=64
    )
    return raster.rgba, raster.width, raster.height


def _pixel(rgba: bytes, width: int, x: int, y: int) -> tuple[int, int, int, int]:
    offset = (y * width + x) * 4
    return tuple(rgba[offset : offset + 4])  # type: ignore[return-value]


@pytest.mark.parametrize(
    "name",
    [
        "gradient_fill.json",
        "gradient_stroke.json",
        "trim_path.json",
        "repeater.json",
        "polystar.json",
    ],
)
def test_allowed_feature_fixture_is_valid_and_renders(name: str) -> None:
    rgba, width, height = _frame(name)
    assert (width, height) == (64, 64)
    assert any(rgba[index * 4 + 3] for index in range(width * height))


def test_gradient_fill_matches_the_analytic_ramp() -> None:
    rgba, width, _height = _frame("gradient_fill.json")
    left = _pixel(rgba, width, 0, 32)
    right = _pixel(rgba, width, 63, 32)
    middle = _pixel(rgba, width, 32, 32)
    assert left[0] >= 248 and left[2] <= 8
    assert right[2] >= 248 and right[0] <= 8
    assert abs(middle[0] - 127) <= 4
    assert abs(middle[2] - 127) <= 4


def test_gradient_stroke_keeps_width_and_transparent_outside() -> None:
    rgba, width, _height = _frame("gradient_stroke.json")
    assert _pixel(rgba, width, 0, 32)[0] >= 248
    assert _pixel(rgba, width, 63, 32)[2] >= 248
    assert _pixel(rgba, width, 32, 20)[3] == 0
    assert _pixel(rgba, width, 32, 44)[3] == 0


def test_trim_path_keeps_the_left_half_only() -> None:
    rgba, width, _height = _frame("trim_path.json")
    assert _pixel(rgba, width, 10, 32) == (255, 255, 255, 255)
    assert _pixel(rgba, width, 50, 32)[3] == 0
    painted = [
        x
        for x in range(width)
        if _pixel(rgba, width, x, 32)[:3] == (255, 255, 255)
    ]
    assert max(painted) <= 34


def test_repeater_places_copies_at_the_documented_offsets() -> None:
    rgba, width, _height = _frame("repeater.json")
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for x in range(width):
        painted = (
            _pixel(rgba, width, x, 32)[0] > 200
            and _pixel(rgba, width, x, 32)[1] > 200
            and _pixel(rgba, width, x, 32)[2] < 60
        )
        if painted and start is None:
            start = x
        elif not painted and start is not None:
            spans.append((start, x - 1))
            start = None
    if start is not None:
        spans.append((start, width - 1))
    assert spans == [(28, 35), (44, 51), (60, 63)]


def test_polystar_matches_an_analytic_polygon_mask() -> None:
    import math

    rgba, width, height = _frame("polystar.json")
    points: list[tuple[float, float]] = []
    for k in range(5):
        for radius, offset in ((28.0, 0.0), (12.0, 36.0)):
            angle = math.radians(-90 + offset + k * 72)
            points.append((32 + radius * math.cos(angle), 32 + radius * math.sin(angle)))

    def inside(x: float, y: float) -> bool:
        result = False
        previous = len(points) - 1
        for current in range(len(points)):
            x1, y1 = points[current]
            x2, y2 = points[previous]
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                result = not result
            previous = current
        return result

    mismatch = 0
    covered = 0
    for y in range(height):
        for x in range(width):
            color = _pixel(rgba, width, x, y)
            actual = (
                color[3] > 128
                and color[0] > 150
                and color[2] > 150
                and color[1] < 100
            )
            expected = inside(x + 0.5, y + 0.5)
            if actual or expected:
                covered += 1
                if actual != expected:
                    mismatch += 1
    assert covered > 500
    assert mismatch <= 40
    assert _pixel(rgba, width, 32, 32)[0] > 150
    assert _pixel(rgba, width, 2, 2)[3] == 0
