"""App-owned batch Transform plan for several canvas-selected video Clips.

Owner: ``movix.app``. It turns one canvas gesture into the exact
persistent submissions a group gesture needs, and it owns the *policy* that
decides whether a group is transformable at all. It never mutates the
Project, never owns a second selection, and never becomes a second writer: the
plan is dispatched
through the existing ``SetClipTransformEdit`` / ``UpdateClipKeyframeEdit``
operations inside **one** ``ProjectEditRequest``, so one gesture is one history
entry and one Undo.

Geometry facts come from the single canvas projection
(:class:`~movix.ui._compositing_editor.CanvasSelectionProjection`), which
itself uses the shared composition forward map. The pivot is the center of
the visible common boundary, so translate/scale/rotate all act around what the
user sees rather than around the canvas origin.

Policy (Effects Contract §9.5):

* every selected video Clip must be visible on this frame - an invisible member
  is refused instead of silently skipped;
* any locked Track refuses the whole group;
* a member whose position/scale/rotation is animated **and** has no keyframe on
  this frame refuses the whole group, because the only alternatives would be
  auto-creating a keyframe or rewriting the hidden static value;
* a member that is animated with a point on this frame updates that point, and
  its static value is left untouched;
* an out-of-range candidate is refused before construction, never clamped.

A :class:`BatchFitGesture` (explicit "fit picture" / "fill frame") is an
absolute form of the same submission: it reuses this plan, the same policy and
the same one-transaction command so there is no second batch path. It writes
only scale and position and keeps rotation, Crop, effects, opacity, blend mode
and the existing keyframe policy.

Its basis is the object's current **visible picture** on this frame - the same
Crop-aware, rotation-aware, mirrored and source-display-oriented quad the
Program Monitor draws:

* ``FIT``: the axis-aligned bound of that quad must land inside the canvas, so
  the whole visible picture stays visible;
* ``FILL``: the actual quad must **contain the canvas**. The axis-aligned bound
  is not a valid basis here: a rotated rectangle whose bound covers the canvas
  still leaves the canvas corners outside the picture. The factor is therefore
  derived from the quad's own edge lengths and orientation so that every canvas
  corner lies inside the transformed picture.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from movix.core import (
    CLIP_TRANSFORM_POSITION_LIMIT,
    CLIP_TRANSFORM_SCALE_MAX,
    CLIP_TRANSFORM_SCALE_MIN,
    AnimatableParameter,
    ClipTransform,
    EntityId,
    PositionValue,
)
from movix.ui._compositing_editor import (
    CanvasObject,
    CanvasSelectionProjection,
    canvas_display_extent,
    canvas_object_bounds,
    display_delta_to_fraction,
    source_center_display,
    visible_quad_display,
)

__all__ = [
    "BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME",
    "BATCH_TRANSFORM_DEGENERATE_GESTURE",
    "BATCH_TRANSFORM_MEMBER_NOT_VISIBLE",
    "BATCH_TRANSFORM_NO_TARGET",
    "BATCH_TRANSFORM_POSITION_OUT_OF_RANGE",
    "BATCH_TRANSFORM_SCALE_OUT_OF_RANGE",
    "BATCH_TRANSFORM_TRACK_LOCKED",
    "BatchFitGesture",
    "BatchRotateGesture",
    "BatchScaleGesture",
    "BatchTransformGesture",
    "BatchTransformKeyframePlan",
    "BatchTransformMemberPlan",
    "BatchTransformPlan",
    "BatchTranslateGesture",
    "ClipFitMode",
    "plan_batch_transform",
]

#: One batch gesture needs at least one visible selected video Clip.
BATCH_TRANSFORM_NO_TARGET = "batch_transform_no_target"
#: A selected video Clip has no visible area on the current frame.
BATCH_TRANSFORM_MEMBER_NOT_VISIBLE = "batch_transform_member_not_visible"
#: At least one selected Clip lives on a locked Track.
BATCH_TRANSFORM_TRACK_LOCKED = "batch_transform_track_locked"
#: The pointer gesture collapsed (zero radius/scale), so it expresses nothing.
BATCH_TRANSFORM_DEGENERATE_GESTURE = "batch_transform_degenerate_gesture"
#: A member is animated for a Transform parameter with no point on this frame.
BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME = (
    "batch_transform_animated_without_keyframe"
)
#: The mapped position would exceed the Core Transform limit.
BATCH_TRANSFORM_POSITION_OUT_OF_RANGE = "batch_transform_position_out_of_range"
#: The mapped scale would leave the Core Transform range.
BATCH_TRANSFORM_SCALE_OUT_OF_RANGE = "batch_transform_scale_out_of_range"

_TRANSFORM_PARAMETERS = (
    AnimatableParameter.POSITION,
    AnimatableParameter.SCALE,
    AnimatableParameter.ROTATION,
)


def _require_fraction(value: object, *, field_name: str) -> Fraction:
    if not isinstance(value, Fraction) or isinstance(value, bool):
        raise TypeError(f"{field_name} must be an exact Fraction")
    return value


@dataclass(frozen=True, slots=True)
class BatchTranslateGesture:
    """Move every selected object by one exact canvas display offset."""

    delta_x: Fraction
    delta_y: Fraction

    def __post_init__(self) -> None:
        _require_fraction(self.delta_x, field_name="delta_x")
        _require_fraction(self.delta_y, field_name="delta_y")


@dataclass(frozen=True, slots=True)
class BatchScaleGesture:
    """Scale every selected object by one factor about the shared center."""

    factor: Fraction

    def __post_init__(self) -> None:
        _require_fraction(self.factor, field_name="factor")
        if self.factor <= 0:
            raise ValueError("factor must be positive")


@dataclass(frozen=True, slots=True)
class BatchRotateGesture:
    """Rotate every selected object by one clockwise angle about the center."""

    delta_degrees: Fraction

    def __post_init__(self) -> None:
        _require_fraction(self.delta_degrees, field_name="delta_degrees")


BatchTransformGesture = (
    BatchTranslateGesture | BatchScaleGesture | BatchRotateGesture
)


class ClipFitMode(str, Enum):
    """Closed frame-size intent of one explicit fit/fill operation.

    ``FIT`` shows the whole visible picture inside the canvas (letterbox or
    pillarbox); ``FILL`` covers the canvas and lets the overflow be cropped.
    Both are uniform, so neither stretches the picture or changes its rotation,
    Crop, effects or opacity.
    """

    FIT = "fit"
    FILL = "fill"


@dataclass(frozen=True, slots=True)
class BatchFitGesture:
    """Frame one object's visible picture to the Program canvas.

    Unlike the pointer gestures this is an absolute request: the submitted
    Transform is the one that makes the object's current **visible** box
    (Crop-aware and rotation-aware, the same box the canvas draws) exactly fit
    or cover the canvas, centered. Rotation, Crop, effects, opacity and the
    horizontal mirror are preserved; only scale and position are written.
    """

    mode: ClipFitMode

    def __post_init__(self) -> None:
        if not isinstance(self.mode, ClipFitMode):
            raise TypeError("mode must be a ClipFitMode")



@dataclass(frozen=True, slots=True)
class BatchTransformKeyframePlan:
    """One existing keyframe value a batch gesture rewrites."""

    parameter: AnimatableParameter
    keyframe_id: EntityId
    value: PositionValue | Fraction

    def __post_init__(self) -> None:
        if self.parameter not in _TRANSFORM_PARAMETERS:
            raise ValueError(
                "a batch gesture only rewrites position/scale/rotation"
            )
        if not isinstance(self.keyframe_id, str) or not self.keyframe_id:
            raise ValueError("keyframe_id must be a non-empty EntityId")
        if self.parameter is AnimatableParameter.POSITION:
            if not isinstance(self.value, PositionValue):
                raise TypeError("a position point needs a PositionValue")
            return
        if not isinstance(self.value, Fraction) or isinstance(
            self.value, bool
        ):
            raise TypeError("a scale/rotation point needs an exact Fraction")


@dataclass(frozen=True, slots=True)
class BatchTransformMemberPlan:
    """One selected Clip's candidate values.

    ``preview`` is the Transform the monitor shows during the gesture;
    ``static`` is the value to persist through ``SetClipTransformEdit``
    (``None`` when the member only needs keyframe updates); ``keyframes`` are
    the existing points to update with the same accepted transaction.
    """

    clip_id: EntityId
    preview: ClipTransform
    static: ClipTransform | None
    keyframes: tuple[BatchTransformKeyframePlan, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not self.clip_id:
            raise ValueError("clip_id must be a non-empty EntityId")
        if not isinstance(self.preview, ClipTransform):
            raise TypeError("preview must be a ClipTransform")
        if self.static is not None and not isinstance(
            self.static, ClipTransform
        ):
            raise TypeError("static must be a ClipTransform or None")
        values = tuple(self.keyframes)
        if any(
            not isinstance(item, BatchTransformKeyframePlan)
            for item in values
        ):
            raise TypeError(
                "keyframes must contain BatchTransformKeyframePlan values"
            )
        if len({item.parameter for item in values}) != len(values):
            raise ValueError("keyframes must not repeat one parameter")
        object.__setattr__(self, "keyframes", values)


@dataclass(frozen=True, slots=True)
class BatchTransformPlan:
    """The exact outcome of one canvas batch gesture."""

    members: tuple[BatchTransformMemberPlan, ...]

    def __post_init__(self) -> None:
        values = tuple(self.members)
        if any(
            not isinstance(item, BatchTransformMemberPlan) for item in values
        ):
            raise TypeError(
                "members must contain BatchTransformMemberPlan values"
            )
        if len({item.clip_id for item in values}) != len(values):
            raise ValueError("members must not repeat one Clip identity")
        object.__setattr__(self, "members", values)

    @property
    def clip_ids(self) -> tuple[EntityId, ...]:
        return tuple(member.clip_id for member in self.members)

    @property
    def is_empty(self) -> bool:
        """True when the gesture would submit no persistent change."""

        return all(
            member.static is None and not member.keyframes
            for member in self.members
        )


def plan_batch_transform(
    selection: CanvasSelectionProjection,
    gesture: BatchTransformGesture,
) -> BatchTransformPlan | str:
    """Resolve one canvas gesture into per-Clip persistent candidates.

    Returns a stable reason token instead of raising whenever the group cannot
    be transformed as a whole, so the caller can drop the gesture with zero
    side effects and tell the user which condition blocked it.
    """

    if not isinstance(selection, CanvasSelectionProjection):
        raise TypeError("selection must be a CanvasSelectionProjection")
    if not isinstance(
        gesture,
        (
            BatchTranslateGesture,
            BatchScaleGesture,
            BatchRotateGesture,
            BatchFitGesture,
        ),
    ):
        raise TypeError("gesture must be a closed batch gesture value")
    if selection.inactive_selected_clip_ids:
        # A selected video Clip this instant does not draw has no visible area
        # and no shared boundary, so the group is refused instead of silently
        # transforming only the visible members.
        return BATCH_TRANSFORM_MEMBER_NOT_VISIBLE
    members = selection.selected_objects()
    if not members:
        return BATCH_TRANSFORM_NO_TARGET
    if any(member.projection.track_locked for member in members):
        return BATCH_TRANSFORM_TRACK_LOCKED
    bounds: list[tuple[float, float, float, float]] = []
    for member in members:
        visible = canvas_object_bounds(member)
        if visible is None:
            return BATCH_TRANSFORM_MEMBER_NOT_VISIBLE
        bounds.append(visible)
    for member in members:
        for parameter in _TRANSFORM_PARAMETERS:
            animated = member.animated_parameter(parameter)
            if animated is not None and animated.keyframe_id is None:
                return BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME
    pivot = (
        (min(value[0] for value in bounds) + max(value[2] for value in bounds))
        / 2.0,
        (min(value[1] for value in bounds) + max(value[3] for value in bounds))
        / 2.0,
    )
    plans: list[BatchTransformMemberPlan] = []
    for member in members:
        candidate = _mapped_transform(member, gesture, pivot)
        if isinstance(candidate, str):
            return candidate
        plan = _member_plan(member, candidate)
        if plan is None:  # pragma: no cover - defensive
            return BATCH_TRANSFORM_NO_TARGET
        plans.append(plan)
    return BatchTransformPlan(tuple(plans))


def _mapped_transform(
    member: CanvasObject,
    gesture: BatchTransformGesture | BatchFitGesture,
    pivot: tuple[float, float],
) -> ClipTransform | str:
    """Return one member's mapped visual Transform, or a refusal token."""

    if isinstance(gesture, BatchFitGesture):
        return _frame_size_candidate(member, gesture.mode)
    transform = member.transform
    if isinstance(gesture, BatchTranslateGesture):
        position_x = transform.position_x + gesture.delta_x
        position_y = transform.position_y + gesture.delta_y
        scale = transform.scale
        rotation = transform.rotation_degrees_cw
    else:
        center_x, center_y = source_center_display(member.projection)
        offset_x = center_x - pivot[0]
        offset_y = center_y - pivot[1]
        if isinstance(gesture, BatchScaleGesture):
            factor = float(gesture.factor)
            new_center = (
                pivot[0] + offset_x * factor,
                pivot[1] + offset_y * factor,
            )
            scale = transform.scale * gesture.factor
            rotation = transform.rotation_degrees_cw
        else:
            radians = math.radians(float(gesture.delta_degrees))
            cos = math.cos(radians)
            sin = math.sin(radians)
            new_center = (
                pivot[0] + offset_x * cos - offset_y * sin,
                pivot[1] + offset_x * sin + offset_y * cos,
            )
            scale = transform.scale
            rotation = transform.rotation_degrees_cw + gesture.delta_degrees
        position_x = transform.position_x + display_delta_to_fraction(
            new_center[0] - center_x
        )
        position_y = transform.position_y + display_delta_to_fraction(
            new_center[1] - center_y
        )
    if (
        abs(position_x) > CLIP_TRANSFORM_POSITION_LIMIT
        or abs(position_y) > CLIP_TRANSFORM_POSITION_LIMIT
    ):
        return BATCH_TRANSFORM_POSITION_OUT_OF_RANGE
    minimum_scale = CLIP_TRANSFORM_SCALE_MIN
    maximum_scale = CLIP_TRANSFORM_SCALE_MAX
    if scale < minimum_scale or scale > maximum_scale:
        return BATCH_TRANSFORM_SCALE_OUT_OF_RANGE
    return ClipTransform(
        position_x=position_x,
        position_y=position_y,
        scale=scale,
        rotation_degrees_cw=rotation,
        # A batch gesture never changes the Clip's horizontal mirror; carrying
        # it through keeps the candidate the exact picture the user sees.
        mirror_horizontal=transform.mirror_horizontal,
    )


_RATIO_GRID = 1_000_000
"""The bounded exact-Fraction grid every display ratio is expressed on."""


def _covering_ratio(value: float) -> Fraction:
    """Round one display ratio up onto the bounded Fraction grid.

    ``FILL`` must cover the canvas, so a rounded-down ratio could leave a
    sub-pixel gap at a canvas corner. A ratio that is already representable on
    the 1e-6 grid (every axis-aligned case, e.g. ``16/9`` for a quarter-turned
    16:9 picture) is returned exactly; any other ratio is rounded up on that
    same grid, which is at most 1e-6 larger — far below one display pixel on any
    canvas.
    """

    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("a covering ratio must be finite and positive")
    exact = Fraction(value).limit_denominator(_RATIO_GRID)
    if abs(float(exact) - value) <= 1e-12:
        return exact
    return Fraction(math.ceil(value * _RATIO_GRID), _RATIO_GRID)


def _fit_ratio_and_center(
    member: CanvasObject,
) -> tuple[Fraction, float, float] | str:
    """Ratio and center that keep the whole visible picture inside the canvas.

    The axis-aligned bound of the transformed quad is the correct basis here:
    the quad lies inside the canvas rectangle exactly when its bound does.
    """

    bounds = canvas_object_bounds(member)
    if bounds is None:
        return BATCH_TRANSFORM_MEMBER_NOT_VISIBLE
    width = bounds[2] - bounds[0]
    height = bounds[3] - bounds[1]
    if width <= 0.0 or height <= 0.0:
        return BATCH_TRANSFORM_DEGENERATE_GESTURE
    canvas_width, canvas_height = canvas_display_extent(
        member.projection.canvas
    )
    factor = min(
        float(canvas_width) / width,
        float(canvas_height) / height,
    )
    if not math.isfinite(factor) or factor <= 0.0:
        return BATCH_TRANSFORM_DEGENERATE_GESTURE
    return (
        display_delta_to_fraction(factor),
        (bounds[0] + bounds[2]) / 2.0,
        (bounds[1] + bounds[3]) / 2.0,
    )


def _fill_ratio_and_center(
    member: CanvasObject,
) -> tuple[Fraction, float, float] | str:
    """Ratio and center that make the visible picture cover the whole canvas.

    A rotated picture's axis-aligned bound can cover the canvas while all four
    canvas corners stay outside the picture, so the factor is solved on the quad
    itself. In the quad's own frame the canvas is a rotated rectangle; the
    uniform factor that contains it is

    ``max((W|c| + H|s|) / quad_width, (W|s| + H|c|) / quad_height)``

    where ``(c, s)`` is the quad's unit edge direction and ``(W, H)`` the canvas
    display extent. Centering is optimal for two centrally symmetric convex
    shapes, so the picture center is moved onto the canvas center.
    """

    points = visible_quad_display(
        member.projection, local_time=member.local_time
    )
    if not points:
        return BATCH_TRANSFORM_MEMBER_NOT_VISIBLE
    center_x = sum(point[0] for point in points) / len(points)
    center_y = sum(point[1] for point in points) / len(points)
    edge_x = (
        points[1][0] - points[0][0],
        points[1][1] - points[0][1],
    )
    edge_y = (
        points[3][0] - points[0][0],
        points[3][1] - points[0][1],
    )
    length_x = math.hypot(*edge_x)
    length_y = math.hypot(*edge_y)
    if (
        not math.isfinite(length_x)
        or not math.isfinite(length_y)
        or length_x <= 0.0
        or length_y <= 0.0
    ):
        return BATCH_TRANSFORM_DEGENERATE_GESTURE
    # Absolute direction components: the same factor serves the mirrored quad,
    # because a reflection only flips the edge direction, never its angle to
    # the canvas axes.
    cosine = abs(edge_x[0]) / length_x
    sine = abs(edge_x[1]) / length_x
    canvas_width, canvas_height = canvas_display_extent(
        member.projection.canvas
    )
    width = float(canvas_width)
    height = float(canvas_height)
    factor = max(
        (width * cosine + height * sine) / length_x,
        (width * sine + height * cosine) / length_y,
    )
    if not math.isfinite(factor) or factor <= 0.0:
        return BATCH_TRANSFORM_DEGENERATE_GESTURE
    return _covering_ratio(factor), center_x, center_y


def _frame_size_candidate(
    member: CanvasObject,
    mode: ClipFitMode,
) -> ClipTransform | str:
    """Return the Transform that fits or fills one member's visible picture.

    ``FIT`` keeps the whole visible picture inside the canvas; ``FILL`` makes
    the visible picture contain the whole canvas (cropping the overflow). Both
    keep the source anchor, rotation and mirror and only resolve ``scale`` and
    ``position``: scaling around the visible picture center and then moving that
    center onto the canvas center is expressed by
    ``position' = ratio * (canvas_center + position - picture_center)``.
    ``position`` therefore stays in the existing canvas-center-offset unit and
    is never written as half the canvas size.
    """

    resolved = (
        _fill_ratio_and_center(member)
        if mode is ClipFitMode.FILL
        else _fit_ratio_and_center(member)
    )
    if isinstance(resolved, str):
        return resolved
    ratio, center_x, center_y = resolved
    transform = member.transform
    scale = transform.scale * ratio
    if scale < CLIP_TRANSFORM_SCALE_MIN or scale > CLIP_TRANSFORM_SCALE_MAX:
        return BATCH_TRANSFORM_SCALE_OUT_OF_RANGE
    canvas_width, canvas_height = canvas_display_extent(
        member.projection.canvas
    )
    factor = float(ratio)
    position_x = display_delta_to_fraction(
        factor
        * (
            float(canvas_width) / 2.0
            + float(transform.position_x)
            - center_x
        )
    )
    position_y = display_delta_to_fraction(
        factor
        * (
            float(canvas_height) / 2.0
            + float(transform.position_y)
            - center_y
        )
    )
    if (
        abs(position_x) > CLIP_TRANSFORM_POSITION_LIMIT
        or abs(position_y) > CLIP_TRANSFORM_POSITION_LIMIT
    ):
        return BATCH_TRANSFORM_POSITION_OUT_OF_RANGE
    return ClipTransform(
        position_x=position_x,
        position_y=position_y,
        scale=scale,
        rotation_degrees_cw=transform.rotation_degrees_cw,
        mirror_horizontal=transform.mirror_horizontal,
    )


def _member_plan(
    member: CanvasObject,
    candidate: ClipTransform,
) -> BatchTransformMemberPlan | None:
    """Split one mapped Transform into static and keyframe submissions."""

    static = member.static_transform
    position = candidate.position_x, candidate.position_y
    static_values: dict[AnimatableParameter, object] = {
        AnimatableParameter.POSITION: (
            static.position_x,
            static.position_y,
        ),
        AnimatableParameter.SCALE: static.scale,
        AnimatableParameter.ROTATION: static.rotation_degrees_cw,
    }
    candidate_values: dict[AnimatableParameter, object] = {
        AnimatableParameter.POSITION: position,
        AnimatableParameter.SCALE: candidate.scale,
        AnimatableParameter.ROTATION: candidate.rotation_degrees_cw,
    }
    keyframes: list[BatchTransformKeyframePlan] = []
    for parameter in _TRANSFORM_PARAMETERS:
        animated = member.animated_parameter(parameter)
        value = candidate_values[parameter]
        if animated is None:
            static_values[parameter] = value
            continue
        assert animated.keyframe_id is not None
        if parameter is AnimatableParameter.POSITION:
            assert isinstance(value, tuple)
            keyframes.append(
                BatchTransformKeyframePlan(
                    parameter,
                    animated.keyframe_id,
                    PositionValue(value[0], value[1]),
                )
            )
            continue
        assert isinstance(value, Fraction)
        keyframes.append(
            BatchTransformKeyframePlan(
                parameter, animated.keyframe_id, value
            )
        )
    position_value = static_values[AnimatableParameter.POSITION]
    assert isinstance(position_value, tuple)
    scale_value = static_values[AnimatableParameter.SCALE]
    rotation_value = static_values[AnimatableParameter.ROTATION]
    assert isinstance(scale_value, Fraction)
    assert isinstance(rotation_value, Fraction)
    updated_static = ClipTransform(
        position_x=position_value[0],
        position_y=position_value[1],
        scale=scale_value,
        rotation_degrees_cw=rotation_value,
        mirror_horizontal=static.mirror_horizontal,
    )
    return BatchTransformMemberPlan(
        clip_id=member.clip_id,
        preview=candidate,
        static=None if updated_static == static else updated_static,
        keyframes=tuple(keyframes),
    )
