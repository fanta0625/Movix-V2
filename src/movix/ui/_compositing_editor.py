"""Pure editor geometry for the Program Monitor composition frame.

Owner: ``movix.ui``. This module is session/presentation-only: it maps the
Clip-owned persistent :class:`ClipTransform` to on-screen frame corners and
back, so the Program Monitor overlay can drag the frame and the settings panel
can show the same values. It never writes Project state, never samples pixels
and is **not** a second compositor: the physical pixel stage is the single
shared :mod:`movix.media` compositor.

All persistent values stay exact :class:`~fractions.Fraction`; only arbitrary
angle rotation uses the same deterministic ``sin``/``cos`` double convention as
the shared compositor (Contract §6.4/§6.5).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from movix.core import (
    ClipBlendMode,
    ClipEffect,
    ClipTransform,
    EffectMask,
    EffectMaskShape,
    EntityId,
    ProgramCanvas,
    VideoDisplayTransform,
)

__all__ = [
    "ClipCompositingEditorProjection",
    "canvas_display_extent",
    "composition_corners",
    "display_delta_to_fraction",
    "mask_boundary_points",
    "rectangle_scale_from_corner",
    "source_center_display",
    "source_display_extent",
]


@dataclass(frozen=True, slots=True)
class ClipCompositingEditorProjection:
    """One selected video Clip's editor projection bound to a revision.

    ``source_display_width``/``source_display_height`` are the source display
    extent in canvas display (square) pixels: the untransformed, un-scaled
    source rectangle at the admitted pixel aspect. The overlay and the settings
    panel both consume this single projection; neither duplicates the persistent
    values.
    """

    clip_id: EntityId
    sequence_id: EntityId
    project_revision: int
    transform: ClipTransform
    opacity: Fraction
    blend_mode: ClipBlendMode
    source_display_width: Fraction
    source_display_height: Fraction
    canvas: ProgramCanvas
    effects: tuple[ClipEffect, ...] = ()
    bypassed_effect_id: EntityId | None = None
    track_locked: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not self.clip_id:
            raise ValueError("clip_id must be a non-empty EntityId")
        if not isinstance(self.sequence_id, str) or not self.sequence_id:
            raise ValueError("sequence_id must be a non-empty EntityId")
        if (
            isinstance(self.project_revision, bool)
            or not isinstance(self.project_revision, int)
            or self.project_revision < 0
        ):
            raise ValueError(
                "project_revision must be a non-bool non-negative integer"
            )
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("transform must be a ClipTransform")
        if not isinstance(self.opacity, Fraction) or not 0 <= self.opacity <= 1:
            raise ValueError("opacity must be an exact Fraction in [0, 1]")
        if not isinstance(self.blend_mode, ClipBlendMode):
            raise TypeError("blend_mode must be a ClipBlendMode")
        if (
            not isinstance(self.source_display_width, Fraction)
            or self.source_display_width <= 0
            or not isinstance(self.source_display_height, Fraction)
            or self.source_display_height <= 0
        ):
            raise ValueError("source display extent must be positive Fractions")
        if not isinstance(self.canvas, ProgramCanvas):
            raise TypeError("canvas must be a ProgramCanvas")
        if not isinstance(self.effects, tuple) or any(
            not isinstance(effect, ClipEffect) for effect in self.effects
        ):
            raise TypeError("effects must be a tuple of ClipEffect values")
        if self.bypassed_effect_id is not None and (
            not isinstance(self.bypassed_effect_id, str)
            or not any(
                effect.id == self.bypassed_effect_id
                for effect in self.effects
            )
        ):
            raise ValueError(
                "bypassed_effect_id must identify one current stack entry"
            )
        if not isinstance(self.track_locked, bool):
            raise TypeError("track_locked must be a bool")

    def effect(self, effect_id: EntityId) -> ClipEffect | None:
        """Return the selected stack entry by stable identity, or None."""

        for effect in self.effects:
            if effect.id == effect_id:
                return effect
        return None


def source_display_extent(
    coded_width_pixels: int,
    coded_height_pixels: int,
    pixel_aspect_ratio: Fraction,
    display_transform: VideoDisplayTransform,
) -> tuple[Fraction, Fraction]:
    """Return the source display ``(width, height)`` in square display pixels.

    Mirrors the shared compositor geometry (Contract §6.4): the Core display
    transform is applied first (its 90/270 quarter turn swaps the raster axes),
    then the source PAR applies exactly once to the pre-rotation horizontal
    axis, which is the display height after a quarter turn.
    """

    for value, name in (
        (coded_width_pixels, "coded_width_pixels"),
        (coded_height_pixels, "coded_height_pixels"),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
    if (
        not isinstance(pixel_aspect_ratio, Fraction)
        or pixel_aspect_ratio <= 0
    ):
        raise ValueError("pixel_aspect_ratio must be a positive Fraction")
    if not isinstance(display_transform, VideoDisplayTransform):
        raise TypeError("display_transform must be a VideoDisplayTransform")
    quarter_turn = display_transform.rotation_degrees_cw in (90, 270)
    width = Fraction(coded_width_pixels)
    height = Fraction(coded_height_pixels)
    if quarter_turn:
        # After the quarter turn the raster is H x W; PAR scales the original
        # horizontal axis, now the display height.
        return height, width * pixel_aspect_ratio
    return width * pixel_aspect_ratio, height


def canvas_display_extent(canvas: ProgramCanvas) -> tuple[Fraction, Fraction]:
    """Return the canvas display ``(width, height)`` in square pixels."""

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    return (
        Fraction(canvas.width_pixels) * canvas.pixel_aspect_ratio,
        Fraction(canvas.height_pixels),
    )


def _clip_rotation(degrees: float) -> tuple[float, float]:
    normalized = degrees % 360.0
    quarter = normalized / 90.0
    if float(quarter).is_integer():
        mapping = {
            0: (1.0, 0.0),
            1: (0.0, 1.0),
            2: (-1.0, 0.0),
            3: (0.0, -1.0),
        }
        return mapping[int(quarter) % 4]
    radians = math.radians(normalized)
    return math.cos(radians), math.sin(radians)


def source_center_display(
    projection: ClipCompositingEditorProjection,
) -> tuple[float, float]:
    """Return the transformed source rectangle center in canvas display coords."""

    display_w, display_h = canvas_display_extent(projection.canvas)
    transform = projection.transform
    return (
        float(display_w) / 2.0 + float(transform.position_x),
        float(display_h) / 2.0 + float(transform.position_y),
    )


def composition_corners(
    projection: ClipCompositingEditorProjection,
) -> tuple[tuple[float, float], ...]:
    """Return the transformed source rectangle corners ``(TL, TR, BR, BL)``.

    Coordinates are canvas display (square) pixels. The forward map matches the
    shared compositor: ``p = center + position + scale * R(theta) * (s - sc)``.
    """

    center_x, center_y = source_center_display(projection)
    transform = projection.transform
    scale = float(transform.scale)
    cos, sin = _clip_rotation(float(transform.rotation_degrees_cw))
    half_w = float(projection.source_display_width) / 2.0
    half_h = float(projection.source_display_height) / 2.0
    local = (
        (-half_w, -half_h),
        (half_w, -half_h),
        (half_w, half_h),
        (-half_w, half_h),
    )
    corners = []
    for local_x, local_y in local:
        scaled_x = local_x * scale
        scaled_y = local_y * scale
        corners.append(
            (
                center_x + scaled_x * cos - scaled_y * sin,
                center_y + scaled_x * sin + scaled_y * cos,
            )
        )
    return tuple(corners)




def mask_boundary_points(
    projection: ClipCompositingEditorProjection,
    mask: EffectMask,
    *,
    samples: int = 48,
) -> tuple[tuple[float, float], ...]:
    """Return the selected mask boundary in canvas display coordinates.

    The mask is defined in normalized source-display coordinates; this maps it
    through the same Clip Transform used by the shared compositor so the
    Program Monitor outline cannot disagree with the pixel stage. It is
    presentation-only and never becomes Project truth.
    """

    if not isinstance(projection, ClipCompositingEditorProjection):
        raise TypeError("projection must be a ClipCompositingEditorProjection")
    if not isinstance(mask, EffectMask):
        raise TypeError("mask must be an EffectMask")
    if samples < 8:
        raise ValueError("samples must be at least 8")
    center_x, center_y = source_center_display(projection)
    transform = projection.transform
    scale = float(transform.scale)
    cos, sin = _clip_rotation(float(transform.rotation_degrees_cw))
    half_w = float(projection.source_display_width) / 2.0
    half_h = float(projection.source_display_height) / 2.0
    center = (float(mask.center_x), float(mask.center_y))
    half = (float(mask.width) / 2.0, float(mask.height) / 2.0)

    def local(nx: float, ny: float) -> tuple[float, float]:
        return (
            (nx - center[0]) * 2.0 * half_w,
            (ny - center[1]) * 2.0 * half_h,
        )

    normalized: list[tuple[float, float]] = []
    if mask.shape is EffectMaskShape.RECTANGLE:
        left = center[0] - half[0]
        right = center[0] + half[0]
        top = center[1] - half[1]
        bottom = center[1] + half[1]
        normalized = [
            (left, top),
            (right, top),
            (right, bottom),
            (left, bottom),
        ]
    else:
        import math

        for index in range(samples):
            angle = 2.0 * math.pi * index / samples
            normalized.append(
                (
                    center[0] + half[0] * math.cos(angle),
                    center[1] + half[1] * math.sin(angle),
                )
            )
    points = []
    for nx, ny in normalized:
        local_x, local_y = local(nx, ny)
        scaled_x = local_x * scale
        scaled_y = local_y * scale
        points.append(
            (
                center_x + scaled_x * cos - scaled_y * sin,
                center_y + scaled_x * sin + scaled_y * cos,
            )
        )
    return tuple(points)

def display_delta_to_fraction(value: float) -> Fraction:
    """Convert a display-pixel delta to an exact, bounded Fraction."""

    if not math.isfinite(value):
        raise ValueError("display delta must be finite")
    return Fraction(value).limit_denominator(1_000_000)


def rectangle_scale_from_corner(
    projection: ClipCompositingEditorProjection,
    *,
    corner_index: int,
    display_x: float,
    display_y: float,
) -> Fraction:
    """Return the uniform scale for a corner dragged to a display position.

    The anchor is the source rectangle center (Contract §9); rotation and the
    current scale are removed so the ratio reflects the new frame size.
    """

    if corner_index not in (0, 1, 2, 3):
        raise ValueError("corner_index must be in 0..3")
    center_x, center_y = source_center_display(projection)
    half_w = float(projection.source_display_width) / 2.0
    half_h = float(projection.source_display_height) / 2.0
    local = (
        (-half_w, -half_h),
        (half_w, -half_h),
        (half_w, half_h),
        (-half_w, half_h),
    )[corner_index]
    reference_length = math.hypot(local[0], local[1])
    if reference_length <= 0.0:
        raise ValueError("source display extent must be non-degenerate")
    scale = math.hypot(display_x - center_x, display_y - center_y)
    return display_delta_to_fraction(scale / reference_length)
