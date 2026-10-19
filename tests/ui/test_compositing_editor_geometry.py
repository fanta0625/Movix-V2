"""Pure geometry for the Program Monitor composition overlay.

Owner: ``movix.ui`` (test-only). These are deterministic unit tests for the
display-pixel geometry that maps the Clip-owned :class:`ClipTransform` to
on-screen frame corners; no Qt and no Project state are involved.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    ClipBlendMode,
    ClipTransform,
    ProgramCanvas,
    VideoDisplayTransform,
)
from movix.ui._compositing_editor import (
    ClipCompositingEditorProjection,
    canvas_display_extent,
    composition_corners,
    rectangle_scale_from_corner,
    source_center_display,
    source_display_extent,
)


def _projection(
    transform: ClipTransform,
    *,
    source_width: Fraction = Fraction(1920),
    source_height: Fraction = Fraction(1080),
    canvas: ProgramCanvas | None = None,
) -> ClipCompositingEditorProjection:
    return ClipCompositingEditorProjection(
        clip_id="clip-1",
        sequence_id="sequence-1",
        project_revision=3,
        transform=transform,
        opacity=Fraction(1),
        blend_mode=ClipBlendMode.NORMAL,
        source_display_width=source_width,
        source_display_height=source_height,
        canvas=canvas or ProgramCanvas(1920, 1080, Fraction(1, 1)),
    )


def test_source_display_extent_applies_par_once_on_the_display_axis() -> None:
    assert source_display_extent(
        1920, 1080, Fraction(1, 1), VideoDisplayTransform()
    ) == (Fraction(1920), Fraction(1080))
    # 90-degree display rotation swaps the raster axes; PAR then scales the
    # display height (the original horizontal axis).
    assert source_display_extent(
        1920, 1080, Fraction(2, 1), VideoDisplayTransform(rotation_degrees_cw=90)
    ) == (Fraction(1080), Fraction(3840))


def test_identity_transform_corners_are_centered_and_unscaled() -> None:
    corners = composition_corners(_projection(ClipTransform()))
    assert corners == (
        (0.0, 0.0),
        (1920.0, 0.0),
        (1920.0, 1080.0),
        (0.0, 1080.0),
    )


def test_integer_translation_shifts_the_frame_exactly() -> None:
    transform = ClipTransform(
        position_x=Fraction(100),
        position_y=Fraction(-50),
    )
    corners = composition_corners(_projection(transform))
    assert corners[0] == (100.0, -50.0)
    assert corners[2] == (2020.0, 1030.0)


def test_quarter_turn_rotation_matches_the_compositor_convention() -> None:
    transform = ClipTransform(rotation_degrees_cw=Fraction(90))
    corners = composition_corners(_projection(transform))
    # Forward: p = center + R(theta) * (s - source_center).
    center = source_center_display(_projection(transform))
    assert center == (960.0, 540.0)
    # TL local (-960, -540) rotates to (540, -960).
    assert corners[0] == pytest.approx((1500.0, -420.0))
    assert corners[2] == pytest.approx((420.0, 1500.0))


def test_scale_expands_around_the_source_center() -> None:
    transform = ClipTransform(scale=Fraction(2))
    corners = composition_corners(_projection(transform))
    assert corners[0] == (-960.0, -540.0)
    assert corners[2] == (2880.0, 1620.0)


def test_corner_scale_is_anchored_at_the_frame_center() -> None:
    projection = _projection(ClipTransform())
    # Dragging the TL handle to twice its vector length doubles the scale.
    scale = rectangle_scale_from_corner(
        projection,
        corner_index=0,
        display_x=960.0 + 2.0 * (0.0 - 960.0),
        display_y=540.0 + 2.0 * (0.0 - 540.0),
    )
    assert scale == Fraction(2)


def test_canvas_display_extent_applies_par() -> None:
    assert canvas_display_extent(
        ProgramCanvas(1920, 1080, Fraction(3, 2))
    ) == (Fraction(2880), Fraction(1080))
