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
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction

from movix.core import (
    CLIP_TRANSFORM_POSITION_LIMIT,
    CLIP_TRANSFORM_SCALE_MAX,
    CLIP_TRANSFORM_SCALE_MIN,
    AnimatableParameter,
    ClipBlendMode,
    ClipEffect,
    ClipTransform,
    CoreError,
    CropEffectParams,
    EffectMask,
    EffectMaskShape,
    EntityId,
    FrameRate,
    ProgramCanvas,
    Time,
    TimeRange,
    VideoDisplayTransform,
)
from movix.core import (
    canvas_display_extent as _core_canvas_display_extent,
    source_display_extent as _core_source_display_extent,
)

__all__ = [
    "CANVAS_SNAP_ENTER_PIXELS",
    "CANVAS_SNAP_EXIT_PIXELS",
    "CLIP_ALIGNMENT_NOT_VISIBLE",
    "CLIP_ALIGNMENT_POSITION_OUT_OF_RANGE",
    "CROP_DRAG_INACTIVE",
    "CROP_DRAG_INVALID",
    "CROP_HANDLE_NAMES",
    "CROP_SOURCE_WINDOW",
    "CanvasClipTransformAnimation",
    "CanvasEdgeSnap",
    "CanvasObject",
    "CanvasSelectionProjection",
    "CanvasSnapEdge",
    "ClipAlignment",
    "ClipCompositingEditorProjection",
    "alignment_position_delta",
    "alignment_transform",
    "canvas_display_extent",
    "canvas_hit_test",
    "canvas_marquee_selection",
    "canvas_selection_bounds",
    "composition_corners",
    "crop_entry_window",
    "crop_handle_display_points",
    "crop_insets_from_display_point",
    "crop_window_display_points",
    "display_delta_to_fraction",
    "display_point_in_quad",
    "display_point_to_source_normalized",
    "effect_crop_window",
    "mask_boundary_points",
    "rectangle_scale_from_corner",
    "snap_scale_to_canvas_edges",
    "snap_transform_to_canvas_edges",
    "source_center_display",
    "source_display_extent",
    "visible_bounds_display",
    "visible_quad_display",
]

#: Canvas-edge snap enter/exit distance in Qt logical pixels of the Program
#: Monitor display space.
#:
#: Both are measured where the user sees the picture - the space the Program
#: canvas is *displayed* in - so the interaction feels identical at every
#: monitor zoom and DPI: the Qt overlay converts them with its own display
#: mapping (widget pixels per canvas display pixel) before calling the geometry
#: below. They are never canvas project pixels and never Project state.
CANVAS_SNAP_ENTER_PIXELS = 8.0
CANVAS_SNAP_EXIT_PIXELS = 12.0

#: Refusal reasons one alignment returns instead of a candidate Transform.
CLIP_ALIGNMENT_NOT_VISIBLE = "clip_alignment_not_visible"
CLIP_ALIGNMENT_POSITION_OUT_OF_RANGE = "clip_alignment_position_out_of_range"
#: One visual Crop drag that cannot express a legal entry (zero side effects).
CROP_DRAG_INVALID = "crop_drag_invalid"
#: One visual Crop drag on an entry that does not participate on this frame.
CROP_DRAG_INACTIVE = "crop_drag_inactive"

#: The eight draggable Crop handles: four edges and four corners.
CROP_HANDLE_NAMES = (
    "left",
    "top",
    "right",
    "bottom",
    "top_left",
    "top_right",
    "bottom_right",
    "bottom_left",
)

#: The whole admitted source display rectangle in normalized coordinates.
CROP_SOURCE_WINDOW = (Fraction(0), Fraction(0), Fraction(1), Fraction(1))


class ClipAlignment(str, Enum):
    """The six single-object canvas alignments the Inspector offers.

    This is a closed presentation-intent token: it is never persisted and never
    becomes a second composition model. Applying one resolves to the Clip's own
    persistent ``ClipTransform`` position through the existing Transform
    command.
    """

    LEFT = "left"
    CENTER_HORIZONTAL = "center_horizontal"
    RIGHT = "right"
    TOP = "top"
    CENTER_VERTICAL = "center_vertical"
    BOTTOM = "bottom"

    @property
    def is_horizontal(self) -> bool:
        return self in (
            ClipAlignment.LEFT,
            ClipAlignment.CENTER_HORIZONTAL,
            ClipAlignment.RIGHT,
        )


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
    #: The Clip-local instant this projection describes, resolved by the app
    #: owner from the accepted Program position. Every time-dependent question
    #: (which Crop entry participates, which keyframe sits on this frame) uses
    #: this one value, so the overlay never re-derives time on its own.
    local_time: Time
    effects: tuple[ClipEffect, ...] = ()
    bypassed_effect_id: EntityId | None = None
    track_locked: bool = False
    # Clip time map facts resolved by the app projection owner: the retained
    # source span of the primary video Element, the accepted speed and the
    # Sequence edit rate. The speed section only previews and submits intent; it
    # never resolves Timeline truth or writes these values.
    speed: Fraction = Fraction(1)
    is_freeze: bool = False
    retained_source_span: TimeRange | None = None
    edit_rate: FrameRate | None = None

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
        if not isinstance(self.local_time, Time):
            raise TypeError("local_time must be a Time")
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
        if not isinstance(self.speed, Fraction) or isinstance(self.speed, bool):
            raise TypeError("speed must be an exact Fraction")
        if self.speed <= 0:
            raise ValueError("speed must be greater than zero")
        if not isinstance(self.is_freeze, bool):
            raise TypeError("is_freeze must be a bool")
        if self.retained_source_span is not None and not isinstance(
            self.retained_source_span, TimeRange
        ):
            raise TypeError("retained_source_span must be a TimeRange or None")
        if self.edit_rate is not None and not isinstance(self.edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate or None")

    def effect(self, effect_id: EntityId) -> ClipEffect | None:
        """Return the selected stack entry by stable identity, or None."""

        for effect in self.effects:
            if effect.id == effect_id:
                return effect
        return None


#: The three Clip Transform parameters a canvas batch gesture can change.
_CANVAS_BATCH_PARAMETERS = (
    AnimatableParameter.POSITION,
    AnimatableParameter.SCALE,
    AnimatableParameter.ROTATION,
)


@dataclass(frozen=True, slots=True)
class CanvasClipTransformAnimation:
    """One animated Transform parameter of a canvas object at one instant.

    ``keyframe_id`` is the point that sits exactly on the object's current
    Clip-local time, or ``None`` when the parameter is animated but this frame
    has no point. A batch gesture refuses a member that has a parameter in the
    second state, because there is no point to update and automatic keyframe
    creation is not a permitted policy (Effects Contract §3.7).
    """

    parameter: AnimatableParameter
    keyframe_id: EntityId | None

    def __post_init__(self) -> None:
        if self.parameter not in _CANVAS_BATCH_PARAMETERS:
            raise ValueError(
                "a canvas batch gesture only covers position/scale/rotation"
            )
        if self.keyframe_id is not None and (
            not isinstance(self.keyframe_id, str) or not self.keyframe_id
        ):
            raise ValueError(
                "keyframe_id must be a non-empty EntityId or None"
            )


@dataclass(frozen=True, slots=True)
class CanvasObject:
    """One video Clip's canvas silhouette plus its persistence facts.

    ``projection.transform`` is the Transform **evaluated** at ``local_time``
    (the Core evaluator's own answer), so hit testing, the shared bounds and a
    batch gesture all describe the picture the user actually sees. The static
    value and the animated-parameter state stay next to it because a committed
    gesture must write each of them through its own existing path.
    """

    projection: ClipCompositingEditorProjection
    local_time: Time
    static_transform: ClipTransform
    animation: tuple[CanvasClipTransformAnimation, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(
            self.projection, ClipCompositingEditorProjection
        ):
            raise TypeError(
                "projection must be a ClipCompositingEditorProjection"
            )
        if not isinstance(self.local_time, Time):
            raise TypeError("local_time must be a Time")
        if not isinstance(self.static_transform, ClipTransform):
            raise TypeError("static_transform must be a ClipTransform")
        values = tuple(self.animation)
        if any(
            not isinstance(item, CanvasClipTransformAnimation)
            for item in values
        ):
            raise TypeError(
                "animation must contain CanvasClipTransformAnimation values"
            )
        if len({item.parameter for item in values}) != len(values):
            raise ValueError("animation must not repeat one parameter")
        object.__setattr__(self, "animation", values)

    @property
    def clip_id(self) -> EntityId:
        return self.projection.clip_id

    @property
    def transform(self) -> ClipTransform:
        return self.projection.transform

    def animated_parameter(
        self, parameter: AnimatableParameter
    ) -> CanvasClipTransformAnimation | None:
        for item in self.animation:
            if item.parameter is parameter:
                return item
        return None


@dataclass(frozen=True, slots=True)
class CanvasSelectionProjection:
    """Every hittable video object on the current Program frame.

    This is a *view* of the one selection owner: ``selected_clip_ids`` and
    ``primary_clip_id`` are copied from the accepted ``SelectionSummary`` and
    never written back from here. ``objects`` is bottom-to-top in Track order,
    the same order the Program compositor stacks layers, so the last match is
    the topmost visible object. ``inactive_selected_clip_ids`` names selected
    video Clips this instant does not draw, so a batch gesture refuses the
    whole group instead of silently transforming only the visible members.
    """

    sequence_id: EntityId
    project_revision: int
    canvas: ProgramCanvas
    objects: tuple[CanvasObject, ...]
    selected_clip_ids: tuple[EntityId, ...] = ()
    primary_clip_id: EntityId | None = None
    inactive_selected_clip_ids: tuple[EntityId, ...] = ()

    def __post_init__(self) -> None:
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
        if not isinstance(self.canvas, ProgramCanvas):
            raise TypeError("canvas must be a ProgramCanvas")
        objects = tuple(self.objects)
        if any(not isinstance(item, CanvasObject) for item in objects):
            raise TypeError("objects must contain CanvasObject values")
        if len({item.clip_id for item in objects}) != len(objects):
            raise ValueError("objects must not repeat one Clip identity")
        object.__setattr__(self, "objects", objects)
        selected = tuple(self.selected_clip_ids)
        if any(not isinstance(value, str) or not value for value in selected):
            raise ValueError(
                "selected_clip_ids must be non-empty EntityIds"
            )
        if len(set(selected)) != len(selected):
            raise ValueError("selected_clip_ids must not repeat an identity")
        object.__setattr__(self, "selected_clip_ids", selected)
        if self.primary_clip_id is not None:
            if (
                not isinstance(self.primary_clip_id, str)
                or not self.primary_clip_id
            ):
                raise ValueError(
                    "primary_clip_id must be a non-empty EntityId or None"
                )
            if self.primary_clip_id not in selected:
                raise ValueError(
                    "primary_clip_id must be one selected Clip"
                )
        inactive = tuple(self.inactive_selected_clip_ids)
        if any(not isinstance(value, str) or not value for value in inactive):
            raise ValueError(
                "inactive_selected_clip_ids must be non-empty EntityIds"
            )
        if len(set(inactive)) != len(inactive):
            raise ValueError(
                "inactive_selected_clip_ids must not repeat an identity"
            )
        if not set(inactive) <= set(selected):
            raise ValueError(
                "inactive_selected_clip_ids must be selected Clips"
            )
        if any(item.clip_id in inactive for item in objects):
            raise ValueError(
                "inactive_selected_clip_ids must not be drawn objects"
            )
        object.__setattr__(self, "inactive_selected_clip_ids", inactive)

    def object(self, clip_id: EntityId) -> CanvasObject | None:
        for item in self.objects:
            if item.clip_id == clip_id:
                return item
        return None

    def selected_objects(self) -> tuple[CanvasObject, ...]:
        """Return the selected objects in bottom-to-top stack order."""

        selected = set(self.selected_clip_ids)
        return tuple(
            item for item in self.objects if item.clip_id in selected
        )

    def selection_bounds(self) -> tuple[float, float, float, float] | None:
        """Return the union of the selected objects' visible bounds."""

        return canvas_selection_bounds(self.selected_objects())


def source_display_extent(
    coded_width_pixels: int,
    coded_height_pixels: int,
    pixel_aspect_ratio: Fraction,
    display_transform: VideoDisplayTransform,
) -> tuple[Fraction, Fraction]:
    """Return the source display ``(width, height)`` in square display pixels.

    The exact conversion is owned by ``movix.core`` so the placement default,
    the explicit frame-size operations and this editor geometry cannot drift:
    display transform first (90/270 swaps the raster axes), then the source PAR
    once on the pre-rotation horizontal axis.
    """

    return _core_source_display_extent(
        coded_width_pixels,
        coded_height_pixels,
        pixel_aspect_ratio,
        display_transform,
    )


def canvas_display_extent(canvas: ProgramCanvas) -> tuple[Fraction, Fraction]:
    """Return the canvas display ``(width, height)`` in square display pixels.

    Owned by ``movix.core``: the canvas display grid is
    ``(width_pixels × pixel_aspect_ratio) × height_pixels`` and is the unit of
    every Clip Transform position, so the editor and the persisted values use
    exactly one definition.
    """

    return _core_canvas_display_extent(canvas)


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

    half_w = float(projection.source_display_width) / 2.0
    half_h = float(projection.source_display_height) / 2.0
    local = (
        (-half_w, -half_h),
        (half_w, -half_h),
        (half_w, half_h),
        (-half_w, half_h),
    )
    return _transform_local_points(projection, local)


def _transform_local_points(
    projection: ClipCompositingEditorProjection,
    local_points: tuple[tuple[float, float], ...],
) -> tuple[tuple[float, float], ...]:
    """Map source-display-center-relative points to canvas display pixels.

    This is the single forward map every ``movix.ui`` overlay and every
    alignment uses; it is the Python face of the shared compositor geometry
    (``sample_prepared`` in the native compositor) and never a second pixel
    stage.
    """

    center_x, center_y = source_center_display(projection)
    transform = projection.transform
    scale = float(transform.scale)
    cos, sin = _clip_rotation(float(transform.rotation_degrees_cw))
    mirrored = transform.mirror_horizontal
    points = []
    for local_x, local_y in local_points:
        # The user mirror is the innermost Clip Transform stage: it flips the
        # display-oriented picture about the source display rectangle centre
        # before scale and rotation, exactly like the shared compositor's
        # inverse map. It is not a negative scale and not the source metadata
        # display transform, which is already inside the source display extent.
        if mirrored:
            local_x = -local_x
        scaled_x = local_x * scale
        scaled_y = local_y * scale
        points.append(
            (
                center_x + scaled_x * cos - scaled_y * sin,
                center_y + scaled_x * sin + scaled_y * cos,
            )
        )
    return tuple(points)


def effect_crop_window(
    effects: tuple[ClipEffect, ...],
    *,
    local_time: Time,
) -> tuple[Fraction, Fraction, Fraction, Fraction]:
    """Return the normalized source-display window left visible by Crop.

    Only an entry that ``ClipEffect.active_at(local_time)`` accepts takes part:
    that Core method is the single activation rule (persistent ``enabled`` plus
    the half-open Clip-local ``active_range``), so the editor geometry cannot
    invent a second one. The shared compositor clears the alpha outside every
    participating Crop entry in stack order, so the visible window is the
    intersection of those windows. Blur, Sharpen and masks do not change the
    visible rectangle; with no participating Crop the whole source display
    extent stays visible.
    """

    if not isinstance(local_time, Time):
        raise TypeError("local_time must be a Time")
    left = Fraction(0)
    top = Fraction(0)
    right = Fraction(1)
    bottom = Fraction(1)
    for effect in effects:
        if not isinstance(effect, ClipEffect):
            continue
        if not effect.active_at(local_time):
            continue
        params = effect.params
        if not isinstance(params, CropEffectParams):
            continue
        left = max(left, params.left)
        top = max(top, params.top)
        right = min(right, 1 - params.right)
        bottom = min(bottom, 1 - params.bottom)
    return left, top, right, bottom


def crop_entry_window(
    params: CropEffectParams,
) -> tuple[Fraction, Fraction, Fraction, Fraction]:
    """Return one Crop entry's own visible window in normalized coordinates.

    Unlike :func:`effect_crop_window`, this is the entry's own inset rectangle
    (``left, top, 1 - right, 1 - bottom``) rather than the intersection of every
    participating entry, because the visual Crop mode edits exactly this entry.
    """

    if not isinstance(params, CropEffectParams):
        raise TypeError("params must be a CropEffectParams")
    return (
        params.left,
        params.top,
        Fraction(1) - params.right,
        Fraction(1) - params.bottom,
    )


def _source_normalized_points_display(
    projection: ClipCompositingEditorProjection,
    normalized: tuple[tuple[Fraction, Fraction], ...],
) -> tuple[tuple[float, float], ...]:
    """Map normalized source-display points through the Clip Transform."""

    display_w = float(projection.source_display_width)
    display_h = float(projection.source_display_height)
    local = tuple(
        ((float(nx) - 0.5) * display_w, (float(ny) - 0.5) * display_h)
        for nx, ny in normalized
    )
    return _transform_local_points(projection, local)


def crop_window_display_points(
    projection: ClipCompositingEditorProjection,
    params: CropEffectParams,
) -> tuple[tuple[float, float], ...]:
    """Return the entry's own Crop rectangle corners in canvas display pixels.

    The rectangle lives in normalized source-display coordinates and is mapped
    through the same forward geometry the shared compositor uses, so rotation,
    scale, source display direction and non-square pixels all match the pixels.
    """

    if not isinstance(projection, ClipCompositingEditorProjection):
        raise TypeError("projection must be a ClipCompositingEditorProjection")
    left, top, right, bottom = crop_entry_window(params)
    return _source_normalized_points_display(
        projection,
        ((left, top), (right, top), (right, bottom), (left, bottom)),
    )


def crop_handle_display_points(
    projection: ClipCompositingEditorProjection,
    params: CropEffectParams,
) -> tuple[tuple[str, float, float], ...]:
    """Return the eight Crop handles as ``(name, x, y)`` display points.

    Edge handles sit at the middle of their own side so a single inset can be
    dragged without changing the two perpendicular ones; corner handles move
    exactly the two insets that meet there.
    """

    left, top, right, bottom = crop_entry_window(params)
    mid_x = (left + right) / 2
    mid_y = (top + bottom) / 2
    normalized = {
        "left": (left, mid_y),
        "top": (mid_x, top),
        "right": (right, mid_y),
        "bottom": (mid_x, bottom),
        "top_left": (left, top),
        "top_right": (right, top),
        "bottom_right": (right, bottom),
        "bottom_left": (left, bottom),
    }
    points = _source_normalized_points_display(
        projection,
        tuple(normalized[name] for name in CROP_HANDLE_NAMES),
    )
    return tuple(
        (name, point[0], point[1])
        for name, point in zip(CROP_HANDLE_NAMES, points, strict=True)
    )


def display_point_to_source_normalized(
    projection: ClipCompositingEditorProjection,
    display_x: float,
    display_y: float,
) -> tuple[float, float]:
    """Map one canvas display point back to normalized source display coords.

    This is the exact inverse of :func:`_transform_local_points`: remove the
    canvas center and Clip position, rotate back by the Clip rotation, divide by
    the Clip scale and normalize by the admitted display extent. The result may
    fall outside ``[0, 1]``; the Crop drag clamp is applied by its only caller so
    this helper stays a faithful inverse.
    """

    if not isinstance(projection, ClipCompositingEditorProjection):
        raise TypeError("projection must be a ClipCompositingEditorProjection")
    if not math.isfinite(display_x) or not math.isfinite(display_y):
        raise ValueError("display point must be finite")
    scale = float(projection.transform.scale)
    if scale <= 0.0:
        raise ValueError("Clip scale must be positive")
    center_x, center_y = source_center_display(projection)
    cos, sin = _clip_rotation(
        float(projection.transform.rotation_degrees_cw)
    )
    delta_x = display_x - center_x
    delta_y = display_y - center_y
    local_x = (delta_x * cos + delta_y * sin) / scale
    local_y = (-delta_x * sin + delta_y * cos) / scale
    # The mirror is its own inverse, so it is removed at the same stage it is
    # applied in :func:`_transform_local_points`: in source display space
    # before the normalized source rectangle is resolved.
    if projection.transform.mirror_horizontal:
        local_x = -local_x
    return (
        local_x / float(projection.source_display_width) + 0.5,
        local_y / float(projection.source_display_height) + 0.5,
    )


def _clamped_normalized_coordinate(value: float) -> Fraction:
    """Return a bounded exact normalized coordinate for one drag axis."""

    if not math.isfinite(value):
        raise ValueError("normalized coordinate must be finite")
    bounded = min(1.0, max(0.0, value))
    return Fraction(bounded).limit_denominator(1_000_000)


def crop_insets_from_display_point(
    projection: ClipCompositingEditorProjection,
    params: CropEffectParams,
    *,
    handle: str,
    display_x: float,
    display_y: float,
) -> CropEffectParams | str:
    """Return the Crop insets one handle drag to a display point expresses.

    The pointer is mapped through the exact inverse geometry and clamped to the
    admitted source rectangle, so a drag that leaves the picture stops at its
    boundary instead of failing. A candidate that would remove the whole visible
    region (``left + right >= 1`` or ``top + bottom >= 1``) is refused with
    :data:`CROP_DRAG_INVALID` rather than silently rewritten, so the gesture
    owner can drop the draft with zero side effects.
    """

    if handle not in CROP_HANDLE_NAMES:
        raise ValueError("handle must be one of the eight Crop handles")
    normalized_x, normalized_y = display_point_to_source_normalized(
        projection, display_x, display_y
    )
    x = _clamped_normalized_coordinate(normalized_x)
    y = _clamped_normalized_coordinate(normalized_y)
    left = params.left
    top = params.top
    right = params.right
    bottom = params.bottom
    if handle in ("left", "top_left", "bottom_left"):
        left = x
    elif handle in ("right", "top_right", "bottom_right"):
        right = Fraction(1) - x
    if handle in ("top", "top_left", "top_right"):
        top = y
    elif handle in ("bottom", "bottom_left", "bottom_right"):
        bottom = Fraction(1) - y
    try:
        return CropEffectParams(
            left=left, top=top, right=right, bottom=bottom
        )
    except (TypeError, ValueError, CoreError):
        return CROP_DRAG_INVALID


def visible_quad_display(
    projection: ClipCompositingEditorProjection,
    *,
    local_time: Time,
) -> tuple[tuple[float, float], ...]:
    """Return the visible source rectangle corners after Crop, transformed.

    The rectangle is expressed in normalized source-display coordinates
    (``[0, 1]`` over the admitted display extent), intersected with every Crop
    entry that participates at ``local_time`` and then mapped through the same
    Clip Transform as the composition frame. An empty (fully cropped) result
    yields ``()``.
    """

    left, top, right, bottom = effect_crop_window(
        projection.effects, local_time=local_time
    )
    if right <= left or bottom <= top:
        return ()
    display_w = float(projection.source_display_width)
    display_h = float(projection.source_display_height)
    local = tuple(
        (
            (normalized_x - 0.5) * display_w,
            (normalized_y - 0.5) * display_h,
        )
        for normalized_x, normalized_y in (
            (float(left), float(top)),
            (float(right), float(top)),
            (float(right), float(bottom)),
            (float(left), float(bottom)),
        )
    )
    return _transform_local_points(projection, local)


def visible_bounds_display(
    projection: ClipCompositingEditorProjection,
    *,
    local_time: Time,
) -> tuple[float, float, float, float] | None:
    """Return the axis-aligned visible bounds in canvas display pixels.

    The bounds are the axis-aligned box of the Transform aware quad, limited by
    the Crop entries that participate at ``local_time``, which is exactly what
    the user sees on the Program Monitor at that instant. ``None`` means nothing
    is visible (a fully cropped object), so no alignment can be expressed.
    """

    points = visible_quad_display(projection, local_time=local_time)
    if not points:
        return None
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return min(xs), min(ys), max(xs), max(ys)


def alignment_position_delta(
    projection: ClipCompositingEditorProjection,
    alignment: ClipAlignment,
    *,
    local_time: Time,
) -> tuple[Fraction, Fraction] | str:
    """Return the exact ``(dx, dy)`` position offset one alignment needs.

    The offset is applied to ``ClipTransform.position``, which the shared
    compositor adds to the canvas center before scale and rotation, so aligning
    the visible box never changes scale, rotation, opacity or Crop. The visible
    box is resolved at the requested Clip-local instant.
    ``CLIP_ALIGNMENT_NOT_VISIBLE`` is returned when nothing is visible, so the
    caller can report it without guessing.
    """

    if not isinstance(alignment, ClipAlignment):
        raise TypeError("alignment must be a ClipAlignment")
    bounds = visible_bounds_display(projection, local_time=local_time)
    if bounds is None:
        return CLIP_ALIGNMENT_NOT_VISIBLE
    min_x, min_y, max_x, max_y = bounds
    canvas_w, canvas_h = canvas_display_extent(projection.canvas)
    delta_x = 0.0
    delta_y = 0.0
    if alignment is ClipAlignment.LEFT:
        delta_x = 0.0 - min_x
    elif alignment is ClipAlignment.CENTER_HORIZONTAL:
        delta_x = float(canvas_w) / 2.0 - (min_x + max_x) / 2.0
    elif alignment is ClipAlignment.RIGHT:
        delta_x = float(canvas_w) - max_x
    elif alignment is ClipAlignment.TOP:
        delta_y = 0.0 - min_y
    elif alignment is ClipAlignment.CENTER_VERTICAL:
        delta_y = float(canvas_h) / 2.0 - (min_y + max_y) / 2.0
    else:
        delta_y = float(canvas_h) - max_y
    return display_delta_to_fraction(delta_x), display_delta_to_fraction(delta_y)


def alignment_transform(
    projection: ClipCompositingEditorProjection,
    alignment: ClipAlignment,
    *,
    local_time: Time,
) -> ClipTransform | str:
    """Return the persistent Transform one alignment would commit.

    Aligning an already aligned object returns the identical ``ClipTransform``,
    so the command boundary produces no history entry. The candidate position is
    checked against the *same* Core limit ``ClipTransform`` itself enforces
    **before** the value is constructed, so an impossible alignment is a
    structured refusal (``CLIP_ALIGNMENT_POSITION_OUT_OF_RANGE``) instead of an
    exception out of a UI slot. Nothing is clamped: an out-of-range candidate is
    never submitted.
    """

    delta = alignment_position_delta(
        projection, alignment, local_time=local_time
    )
    if isinstance(delta, str):
        return delta
    transform = projection.transform
    candidate_x = transform.position_x + delta[0]
    candidate_y = transform.position_y + delta[1]
    if (
        abs(candidate_x) > CLIP_TRANSFORM_POSITION_LIMIT
        or abs(candidate_y) > CLIP_TRANSFORM_POSITION_LIMIT
    ):
        return CLIP_ALIGNMENT_POSITION_OUT_OF_RANGE
    return ClipTransform(
        position_x=candidate_x,
        position_y=candidate_y,
        scale=transform.scale,
        rotation_degrees_cw=transform.rotation_degrees_cw,
        mirror_horizontal=transform.mirror_horizontal,
    )


class CanvasSnapEdge(str, Enum):
    """One Program canvas edge a canvas drag can align a picture boundary with.

    This is a closed presentation token: it names a canvas boundary, never a
    persisted value, a second composition model or a second snap owner.
    """

    LEFT = "left"
    RIGHT = "right"
    TOP = "top"
    BOTTOM = "bottom"

    @property
    def is_vertical(self) -> bool:
        """True for the left/right edges, whose guide line is vertical."""

        return self in (CanvasSnapEdge.LEFT, CanvasSnapEdge.RIGHT)


@dataclass(frozen=True, slots=True)
class CanvasEdgeSnap:
    """One canvas drag's snapped candidate plus the edges really aligned.

    ``transform`` is the complete value the gesture previews and, on release,
    commits through the existing Transform command - the snap is computed once
    and never re-derived at the commit boundary. ``edges`` lists only surviving
    canvas edges (at most one per axis), so an empty tuple means "no snap" and
    the caller keeps the raw pointer candidate.
    """

    transform: ClipTransform
    edges: tuple[CanvasSnapEdge, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("transform must be a ClipTransform")
        edges = tuple(self.edges)
        if any(not isinstance(edge, CanvasSnapEdge) for edge in edges):
            raise TypeError("edges must contain CanvasSnapEdge values")
        if len({edge.is_vertical for edge in edges}) != len(edges):
            raise ValueError("at most one snapped edge per axis")
        object.__setattr__(self, "edges", edges)


def _snap_limits(
    enter_display: float, exit_display: float
) -> tuple[float, float]:
    """Validate one snap threshold pair, expressed in canvas display pixels."""

    if not math.isfinite(enter_display) or not math.isfinite(exit_display):
        raise ValueError("snap thresholds must be finite")
    if enter_display <= 0.0 or exit_display < enter_display:
        raise ValueError("snap thresholds must satisfy 0 < enter <= exit")
    return float(enter_display), float(exit_display)


def _retained_snap_edges(
    values: tuple[CanvasSnapEdge, ...],
) -> tuple[CanvasSnapEdge, ...]:
    """Validate the edges the previous gesture step snapped to."""

    edges = tuple(values)
    if any(not isinstance(edge, CanvasSnapEdge) for edge in edges):
        raise TypeError("retained edges must be CanvasSnapEdge values")
    if len({edge.is_vertical for edge in edges}) != len(edges):
        raise ValueError("at most one retained edge per axis")
    return edges


def _nearest_candidate(
    distances: tuple[tuple[CanvasSnapEdge, float], ...],
    *,
    retained: tuple[CanvasSnapEdge, ...],
    enter_display: float,
    exit_display: float,
) -> int | None:
    """Return the index of the nearest eligible candidate on ``distances``.

    An edge the gesture is already snapped to keeps its own wider exit limit,
    which is the hysteresis that stops a boundary from flickering. Every other
    edge must enter through the narrower enter limit. Candidates are compared
    by absolute correction distance, and an exact tie keeps the declaration
    order (left before right, top before bottom), so the result never depends
    on the retained state, the pointer's transition path or float noise.
    """

    best_index: int | None = None
    best_distance = 0.0
    for index, (edge, distance) in enumerate(distances):
        if not math.isfinite(distance):
            continue
        limit = exit_display if edge in retained else enter_display
        if distance > limit:
            continue
        if best_index is None or distance < best_distance:
            best_index = index
            best_distance = distance
    return best_index


def snap_transform_to_canvas_edges(
    projection: ClipCompositingEditorProjection,
    *,
    candidate: ClipTransform,
    retained_edges: tuple[CanvasSnapEdge, ...] = (),
    enter_display: float = CANVAS_SNAP_ENTER_PIXELS,
    exit_display: float = CANVAS_SNAP_EXIT_PIXELS,
) -> CanvasEdgeSnap:
    """Return the canvas-edge snapped form of one translation candidate.

    ``candidate`` is the *raw* pointer-driven Transform (origin plus the whole
    pointer delta of this gesture), so the candidate is never derived from the
    previously snapped frame and cannot accumulate drift. The measured boundary
    is :func:`visible_bounds_display` - the axis-aligned box of the Crop aware,
    PAR and mirror aware, rotated visible quad - which is the same basis the
    single-object alignments use. A rotated picture therefore aligns its
    bounding box; a slanted edge is never claimed to be parallel to the canvas.

    Each axis is resolved independently, so one drag can snap horizontally and
    vertically at once. Wrong-axis metrics, the center line, other Clips, grids
    and rotation angles are deliberately absent: there is no second rule here.
    """

    if not isinstance(projection, ClipCompositingEditorProjection):
        raise TypeError("projection must be a ClipCompositingEditorProjection")
    if not isinstance(candidate, ClipTransform):
        raise TypeError("candidate must be a ClipTransform")
    retained = _retained_snap_edges(retained_edges)
    enter, exit_ = _snap_limits(enter_display, exit_display)
    bounds = visible_bounds_display(
        replace(projection, transform=candidate),
        local_time=projection.local_time,
    )
    if bounds is None:
        return CanvasEdgeSnap(candidate, ())
    min_x, min_y, max_x, max_y = bounds
    canvas_w, canvas_h = canvas_display_extent(projection.canvas)
    horizontal = (
        (CanvasSnapEdge.LEFT, 0.0 - min_x),
        (CanvasSnapEdge.RIGHT, float(canvas_w) - max_x),
    )
    vertical = (
        (CanvasSnapEdge.TOP, 0.0 - min_y),
        (CanvasSnapEdge.BOTTOM, float(canvas_h) - max_y),
    )
    correction_x = 0.0
    correction_y = 0.0
    edges: list[CanvasSnapEdge] = []
    selected_x = _nearest_candidate(
        tuple((edge, abs(value)) for edge, value in horizontal),
        retained=retained,
        enter_display=enter,
        exit_display=exit_,
    )
    if selected_x is not None:
        edges.append(horizontal[selected_x][0])
        correction_x = horizontal[selected_x][1]
    selected_y = _nearest_candidate(
        tuple((edge, abs(value)) for edge, value in vertical),
        retained=retained,
        enter_display=enter,
        exit_display=exit_,
    )
    if selected_y is not None:
        edges.append(vertical[selected_y][0])
        correction_y = vertical[selected_y][1]
    if not edges:
        return CanvasEdgeSnap(candidate, ())
    candidate_x = candidate.position_x + display_delta_to_fraction(correction_x)
    candidate_y = candidate.position_y + display_delta_to_fraction(correction_y)
    # Same refusal rule as the single-object alignments: an out-of-range
    # candidate is never clamped and never submitted, it simply does not snap.
    if (
        abs(candidate_x) > CLIP_TRANSFORM_POSITION_LIMIT
        or abs(candidate_y) > CLIP_TRANSFORM_POSITION_LIMIT
    ):
        return CanvasEdgeSnap(candidate, ())
    return CanvasEdgeSnap(
        ClipTransform(
            position_x=candidate_x,
            position_y=candidate_y,
            scale=candidate.scale,
            rotation_degrees_cw=candidate.rotation_degrees_cw,
            mirror_horizontal=candidate.mirror_horizontal,
        ),
        tuple(edges),
    )


def snap_scale_to_canvas_edges(
    projection: ClipCompositingEditorProjection,
    *,
    candidate: ClipTransform,
    retained_edge: CanvasSnapEdge | None = None,
    enter_display: float = CANVAS_SNAP_ENTER_PIXELS,
    exit_display: float = CANVAS_SNAP_EXIT_PIXELS,
) -> CanvasEdgeSnap:
    """Return the canvas-edge snapped form of one uniform-scale candidate.

    The gesture keeps the existing scale constraint: the source display centre
    stays the anchor, so only the single ``scale`` degree of freedom moves. No
    translation is added and nothing is stretched, which is why this returns at
    most one edge - fitting two edges at once would need a second degree of
    freedom the gesture does not have.

    Under that constraint a uniform scale moves every visible boundary edge
    proportionally about the centre, so an exact scale that puts one boundary on
    one canvas edge is solvable in closed form. The correction metric is the
    distance the aligned boundary travels, the same kind of distance the
    translation snap measures, and the candidate must stay inside the Core scale
    domain before it is constructed.
    """

    if not isinstance(projection, ClipCompositingEditorProjection):
        raise TypeError("projection must be a ClipCompositingEditorProjection")
    if not isinstance(candidate, ClipTransform):
        raise TypeError("candidate must be a ClipTransform")
    if retained_edge is not None and not isinstance(
        retained_edge, CanvasSnapEdge
    ):
        raise TypeError("retained_edge must be a CanvasSnapEdge or None")
    enter, exit_ = _snap_limits(enter_display, exit_display)
    retained = () if retained_edge is None else (retained_edge,)
    scaled = replace(projection, transform=candidate)
    bounds = visible_bounds_display(scaled, local_time=projection.local_time)
    if bounds is None:
        return CanvasEdgeSnap(candidate, ())
    min_x, min_y, max_x, max_y = bounds
    center_x, center_y = source_center_display(scaled)
    canvas_w, canvas_h = canvas_display_extent(projection.canvas)
    base = float(candidate.scale)
    if base <= 0.0:
        return CanvasEdgeSnap(candidate, ())
    nearest: int | None = None
    nearest_distance = 0.0
    selected_scale = base
    selected_edge: CanvasSnapEdge | None = None
    for index, (edge, target_position, center, low, high) in enumerate(
        (
            (CanvasSnapEdge.LEFT, 0.0, center_x, min_x, max_x),
            (CanvasSnapEdge.RIGHT, float(canvas_w), center_x, min_x, max_x),
            (CanvasSnapEdge.TOP, 0.0, center_y, min_y, max_y),
            (CanvasSnapEdge.BOTTOM, float(canvas_h), center_y, min_y, max_y),
        )
    ):
        current = (
            low
            if edge in (CanvasSnapEdge.LEFT, CanvasSnapEdge.TOP)
            else high
        )
        span = current - center
        if span == 0.0 or not math.isfinite(span):
            continue
        factor = (target_position - center) / span
        if not math.isfinite(factor) or factor <= 0.0:
            continue
        value = base * factor
        if not (CLIP_TRANSFORM_SCALE_MIN <= value <= CLIP_TRANSFORM_SCALE_MAX):
            continue
        # The distance the aligned boundary travels when the scale changes
        # from the raw pointer value to this candidate.
        distance = abs(value - base) * abs(span) / base
        if not math.isfinite(distance):
            continue
        limit = exit_ if edge in retained else enter
        if distance > limit:
            continue
        if nearest is None or distance < nearest_distance:
            nearest = index
            nearest_distance = distance
            selected_scale = value
            selected_edge = edge
    if nearest is None or selected_edge is None:
        return CanvasEdgeSnap(candidate, ())
    try:
        transform = ClipTransform(
            position_x=candidate.position_x,
            position_y=candidate.position_y,
            scale=display_delta_to_fraction(selected_scale),
            rotation_degrees_cw=candidate.rotation_degrees_cw,
            mirror_horizontal=candidate.mirror_horizontal,
        )
    except CoreError:
        return CanvasEdgeSnap(candidate, ())
    return CanvasEdgeSnap(transform, (selected_edge,))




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
        if transform.mirror_horizontal:
            local_x = -local_x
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


def display_point_in_quad(
    display_x: float,
    display_y: float,
    quad: tuple[tuple[float, float], ...],
) -> bool:
    """Return whether a canvas display point lies inside one convex quad.

    The composition frame and every visible object silhouette are rotation
    aware rectangles, so the test is the general even-odd polygon test rather
    than an axis-aligned box. It is presentation-only hit testing: it never
    decides a persistent value.
    """

    if not math.isfinite(display_x) or not math.isfinite(display_y):
        return False
    points = tuple(quad)
    if len(points) < 3:
        return False
    inside = False
    count = len(points)
    for index in range(count):
        x0, y0 = points[index]
        x1, y1 = points[(index + 1) % count]
        if (y0 > display_y) != (y1 > display_y):
            x_at = x0 + (display_y - y0) * (x1 - x0) / (y1 - y0)
            if display_x < x_at:
                inside = not inside
    return inside


def canvas_object_bounds(
    canvas_object: CanvasObject,
) -> tuple[float, float, float, float] | None:
    """Return one canvas object's visible box in display pixels."""

    if not isinstance(canvas_object, CanvasObject):
        raise TypeError("canvas_object must be a CanvasObject")
    return visible_bounds_display(
        canvas_object.projection, local_time=canvas_object.local_time
    )


def canvas_selection_bounds(
    objects: tuple[CanvasObject, ...],
) -> tuple[float, float, float, float] | None:
    """Return the union of several objects' visible boxes, or ``None``.

    The box is the common visible boundary a batch gesture works around: fully
    cropped or unresolvable members contribute nothing, and a selection whose
    members are all invisible has no boundary at all.
    """

    values = tuple(objects)
    bounds = [
        value
        for value in (canvas_object_bounds(item) for item in values)
        if value is not None
    ]
    if not bounds:
        return None
    return (
        min(value[0] for value in bounds),
        min(value[1] for value in bounds),
        max(value[2] for value in bounds),
        max(value[3] for value in bounds),
    )


def canvas_object_quad(
    canvas_object: CanvasObject,
) -> tuple[tuple[float, float], ...]:
    """Return one object's visible silhouette in display pixels."""

    if not isinstance(canvas_object, CanvasObject):
        raise TypeError("canvas_object must be a CanvasObject")
    return visible_quad_display(
        canvas_object.projection, local_time=canvas_object.local_time
    )


def canvas_hit_test(
    selection: CanvasSelectionProjection,
    display_x: float,
    display_y: float,
) -> CanvasObject | None:
    """Return the topmost visible canvas object under a display point.

    Overlapping objects resolve to the last match in ``objects`` (Track order,
    bottom-to-top), which is exactly the layer the Program compositor draws on
    top. A fully cropped object is not hittable at this instant.
    """

    if not isinstance(selection, CanvasSelectionProjection):
        raise TypeError("selection must be a CanvasSelectionProjection")
    for canvas_object in reversed(selection.objects):
        quad = canvas_object_quad(canvas_object)
        if quad and display_point_in_quad(display_x, display_y, quad):
            return canvas_object
    return None


def canvas_marquee_selection(
    selection: CanvasSelectionProjection,
    *,
    left: float,
    top: float,
    right: float,
    bottom: float,
) -> tuple[EntityId, ...]:
    """Return every object whose visible box intersects one marquee box.

    Intersection (not containment) is the edit-tool convention: a sweep that
    touches part of an object includes it. The result is bottom-to-top order so
    a caller can pick a stable primary member.
    """

    if not isinstance(selection, CanvasSelectionProjection):
        raise TypeError("selection must be a CanvasSelectionProjection")
    if right < left:
        left, right = right, left
    if bottom < top:
        top, bottom = bottom, top
    matches: list[EntityId] = []
    for canvas_object in selection.objects:
        bounds = canvas_object_bounds(canvas_object)
        if bounds is None:
            continue
        min_x, min_y, max_x, max_y = bounds
        if max_x < left or min_x > right:
            continue
        if max_y < top or min_y > bottom:
            continue
        matches.append(canvas_object.clip_id)
    return tuple(matches)
