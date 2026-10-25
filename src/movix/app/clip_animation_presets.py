"""Incoming/outgoing animation presets expanded into real Clip keyframes.

Owner: ``movix.app``. A preset is a *product* shortcut that expands into the
existing Clip-owned keyframe animation: it introduces no parallel animation
model, no second evaluator and no new persistent field. The planner here
decides which parameter a preset animates, at which exact Clip-local times, and
with which exact values; the ``movix.editing`` ``AddClipKeyframesEdit``
operation then records every point as one atomic history transaction.

The policy is deliberately explicit and non-destructive:

* a preset only animates a parameter that carries **no** keyframe track yet, so
  an existing hand-made animation is never silently overwritten; the user
  resets that parameter first (the existing Reset animation command) and then
  applies the preset again;
* the duration must be a positive whole number of Sequence edit frames and must
  fit inside the Clip, so every generated point is frame aligned and inside the
  Clip's own local domain;
* the value a preset ends on is the parameter's current static value, so
  applying a preset never changes the accepted look at the end of the Clip.

Changing the duration of an already applied preset therefore means
Reset animation then apply again; that boundary is stated in the Effects
Contract rather than approximated by rewriting unknown keyframes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from uuid import uuid4

from movix.core import (
    CLIP_TRANSFORM_SCALE_MAX,
    CLIP_TRANSFORM_SCALE_MIN,
    AnimatableParameter,
    Clip,
    EntityId,
    FrameRate,
    Keyframe,
    PositionKeyframe,
    PositionValue,
    ProgramCanvas,
    ScalarKeyframe,
    Time,
)

__all__ = [
    "CLIP_ANIMATION_PRESET_DEFAULT_FRAMES",
    "ClipAnimationPreset",
    "ClipAnimationPresetPlan",
    "plan_clip_animation_preset",
]

#: Default preset length: one second of a 25 fps sequence, aligned to frames.
CLIP_ANIMATION_PRESET_DEFAULT_FRAMES = 25

#: A zoom preset starts at this fraction of the Clip's current scale.
CLIP_ANIMATION_PRESET_ZOOM_START = Fraction(1, 2)

#: Reasons the planner refuses; they are stable technical tokens.
REASON_PARAMETER_ANIMATED = "clip_animation_preset_parameter_animated"
REASON_DURATION_INVALID = "clip_animation_preset_duration_invalid"
REASON_NO_VIDEO = "clip_animation_preset_no_video"


class ClipAnimationPreset(str, Enum):
    """The six documented single-parameter animation presets.

    The token is a closed operation input: it is never persisted, never a
    second animation model and never an automatic keyframe policy.
    """

    FADE_IN = "fade_in"
    FADE_OUT = "fade_out"
    SLIDE_IN = "slide_in"
    SLIDE_OUT = "slide_out"
    ZOOM_IN = "zoom_in"
    ZOOM_OUT = "zoom_out"

    @property
    def parameter(self) -> AnimatableParameter:
        if self in (ClipAnimationPreset.FADE_IN, ClipAnimationPreset.FADE_OUT):
            return AnimatableParameter.OPACITY
        if self in (
            ClipAnimationPreset.SLIDE_IN,
            ClipAnimationPreset.SLIDE_OUT,
        ):
            return AnimatableParameter.POSITION
        return AnimatableParameter.SCALE

    @property
    def is_incoming(self) -> bool:
        """True for an entrance preset (anchored at the Clip start)."""

        return self in (
            ClipAnimationPreset.FADE_IN,
            ClipAnimationPreset.SLIDE_IN,
            ClipAnimationPreset.ZOOM_IN,
        )


@dataclass(frozen=True, slots=True)
class ClipAnimationPresetPlan:
    """The exact keyframes one preset would commit."""

    clip_id: EntityId
    preset: ClipAnimationPreset
    parameter: AnimatableParameter
    duration: Time
    keyframes: tuple[Keyframe, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.clip_id, str) or not self.clip_id:
            raise ValueError("clip_id must be a non-empty EntityId")
        if not isinstance(self.preset, ClipAnimationPreset):
            raise TypeError("preset must be a ClipAnimationPreset")
        if not isinstance(self.parameter, AnimatableParameter):
            raise TypeError("parameter must be an AnimatableParameter")
        if not isinstance(self.duration, Time):
            raise TypeError("duration must be a Time")
        if not self.keyframes:
            raise ValueError("keyframes must not be empty")


def plan_clip_animation_preset(
    clip: Clip,
    preset: ClipAnimationPreset,
    duration: Time,
    *,
    canvas: ProgramCanvas,
    edit_rate: FrameRate,
) -> ClipAnimationPresetPlan | str:
    """Expand one preset into exact Clip-local keyframes, or a reason token.

    Refusals are returned (never raised) so the command boundary can project a
    stable reason without touching the Project. Every value is exact:
    ``Time`` for times, ``Fraction``/``PositionValue`` for values.
    """

    if not isinstance(clip, Clip):
        raise TypeError("clip must be a Clip")
    if not isinstance(preset, ClipAnimationPreset):
        raise TypeError("preset must be a ClipAnimationPreset")
    if not isinstance(duration, Time):
        raise TypeError("duration must be a Time")
    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    compositing = clip.compositing
    if compositing is None:
        return REASON_NO_VIDEO
    parameter = preset.parameter
    if compositing.track(parameter) is not None:
        # An existing animation is never silently replaced: the explicit
        # Reset animation command owns that decision.
        return REASON_PARAMETER_ANIMATED
    clip_duration = clip.timeline_range.duration
    if (
        duration <= Time.zero()
        or duration > clip_duration
        or not edit_rate.is_aligned(duration)
        or not edit_rate.is_aligned(clip_duration - duration)
    ):
        return REASON_DURATION_INVALID
    start = Time.zero()
    end = clip_duration
    values = _preset_values(clip=clip, preset=preset, canvas=canvas)
    if values is None:
        return REASON_DURATION_INVALID
    if preset.is_incoming:
        times = (start, start + duration)
        point_values = values
    else:
        times = (end - duration, end)
        point_values = (values[0], values[1])
    keyframes = tuple(
        _keyframe(parameter, time, value)
        for time, value in zip(times, point_values)
    )
    return ClipAnimationPresetPlan(
        clip_id=clip.id,
        preset=preset,
        parameter=parameter,
        duration=duration,
        keyframes=keyframes,
    )


def _preset_values(
    *,
    clip: Clip,
    preset: ClipAnimationPreset,
    canvas: ProgramCanvas,
) -> tuple[Fraction | PositionValue, Fraction | PositionValue] | None:
    """Return ``(first, last)`` values in Clip-local time order.

    The last value of an entrance preset and the first value of an exit preset
    are the parameter's current static value, so the accepted look at the end
    of the Clip is unchanged.
    """

    assert clip.compositing is not None
    compositing = clip.compositing
    transform = compositing.transform
    if preset is ClipAnimationPreset.FADE_IN:
        return Fraction(0), compositing.opacity
    if preset is ClipAnimationPreset.FADE_OUT:
        return compositing.opacity, Fraction(0)
    if preset is ClipAnimationPreset.SLIDE_IN:
        offset = _canvas_display_width(canvas)
        return (
            PositionValue(transform.position_x - offset, transform.position_y),
            PositionValue(transform.position_x, transform.position_y),
        )
    if preset is ClipAnimationPreset.SLIDE_OUT:
        offset = _canvas_display_width(canvas)
        return (
            PositionValue(transform.position_x, transform.position_y),
            PositionValue(transform.position_x + offset, transform.position_y),
        )
    zoom_start = _zoom_start_scale(transform.scale)
    if zoom_start == transform.scale:
        # Nothing would animate: the current scale is already at the documented
        # minimum, so the preset refuses instead of writing two equal points.
        return None
    if preset is ClipAnimationPreset.ZOOM_IN:
        return zoom_start, transform.scale
    return transform.scale, zoom_start


def _zoom_start_scale(scale: Fraction) -> Fraction:
    """Return the documented zoom start scale, clamped to the Core range."""

    candidate = scale * CLIP_ANIMATION_PRESET_ZOOM_START
    if candidate < CLIP_TRANSFORM_SCALE_MIN:
        return CLIP_TRANSFORM_SCALE_MIN
    if candidate > CLIP_TRANSFORM_SCALE_MAX:
        return CLIP_TRANSFORM_SCALE_MAX
    return candidate


def _canvas_display_width(canvas: ProgramCanvas) -> Fraction:
    """Return the Program canvas display width in square display pixels."""

    return Fraction(canvas.width_pixels) * canvas.pixel_aspect_ratio


def _keyframe(
    parameter: AnimatableParameter,
    time: Time,
    value: Fraction | PositionValue,
) -> Keyframe:
    keyframe_id = f"keyframe-{uuid4().hex}"
    if parameter is AnimatableParameter.POSITION:
        assert isinstance(value, PositionValue)
        return PositionKeyframe(keyframe_id, time, value)
    assert isinstance(value, Fraction)
    return ScalarKeyframe(keyframe_id, time, value)
