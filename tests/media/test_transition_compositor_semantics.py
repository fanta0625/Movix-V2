"""Shared compositor weighted transition semantics (single physical kernel)."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ClipBlendMode,
    ClipTransform,
    ProgramCanvas,
    VideoDisplayTransform,
)
from movix.media import CanvasCompositorLayer, compose_program_canvas_layers


def _layer(
    rgb: tuple[int, int, int],
    *,
    group: int | None = None,
    weight: Fraction = Fraction(1),
    fade: tuple[int, int, int] | None = None,
    position_x: Fraction = Fraction(0),
) -> CanvasCompositorLayer:
    return CanvasCompositorLayer(
        bytes(rgb),
        1,
        1,
        VideoDisplayTransform(),
        Fraction(1),
        ClipTransform(position_x=position_x),
        Fraction(1),
        ClipBlendMode.NORMAL,
        transition_group=group,
        mix_weight=weight,
        fade_color=fade,
    )


def test_cross_dissolve_group_uses_premultiplied_weighted_sum() -> None:
    canvas = ProgramCanvas(1, 1, Fraction(1))
    output = compose_program_canvas_layers(
        canvas,
        (
            _layer((0, 0, 255)),
            _layer((255, 0, 0), group=0, weight=Fraction(1, 2)),
            _layer((0, 255, 0), group=0, weight=Fraction(1, 2)),
        ),
    )
    assert tuple(output) == (128, 128, 0)


def test_edge_alpha_is_not_approximated_by_two_layer_opacity() -> None:
    canvas = ProgramCanvas(1, 1, Fraction(1))
    output = compose_program_canvas_layers(
        canvas,
        (
            _layer((0, 0, 255)),
            _layer(
                (255, 0, 0), group=0, weight=Fraction(1, 2),
                position_x=Fraction(-1, 4),
            ),
            _layer(
                (0, 255, 0), group=0, weight=Fraction(1, 2),
                position_x=Fraction(-1, 4),
            ),
        ),
    )
    # Group: rgb=(95.625,95.625,0), alpha=.75. Over blue:
    # (95.625,95.625,63.75) -> single round_half_up.
    assert tuple(output) == (96, 96, 64)


def test_fade_from_color_is_a_weighted_solid_not_black_fill() -> None:
    canvas = ProgramCanvas(1, 1, Fraction(1))
    output = compose_program_canvas_layers(
        canvas,
        (
            _layer(
                (255, 255, 255), group=0, weight=Fraction(1, 2),
                fade=(0, 0, 0),
            ),
        ),
    )
    assert tuple(output) == (128, 128, 128)
