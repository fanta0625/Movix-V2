"""Clip-local keyframe animation values for Transform / Opacity (FXK-REQ-073+).

Owner: ``movix.core``. This module owns the persistent, exact value objects of
the first keyframe animation scope described by the Effects / Compositing
Contract section 3.7: one optional keyframe track for each of the four legal
animatable parameters

* ``Transform.position`` (a two component value interpolated per component),
* ``Transform.scale``,
* ``Transform.rotation``,
* ``Clip Opacity``.

Keyframe time is an exact :class:`~movix.core.time.Time` **relative to the
owning Clip's local origin**, so it is exact rational domain time and never a
float (``FXK-REQ-006``). The Clip-local origin is the Clip container start; the
Edit target must align each new point to the current Sequence edit frame. A
retained-but-hidden keyframe may sit outside the currently visible local range
and may even carry a negative local time after a split rebases a Clip; it stays
persisted and is revealed again by a legal re-extension (``FXK-REQ-105`` /
``FXK-REQ-106``).

Interpolation is the closed five value set ``hold`` / ``linear`` / ``ease_in`` /
``ease_out`` / ``ease_in_out`` with the fixed, repeatable polynomial presets
documented on :func:`interpolation_progress`. ``ease_in`` decelerates into the
next keyframe and ``ease_out`` accelerates away from the current one, exactly
as the product names require; they are deliberately not swapped.

This module owns the structure and the interpolation math only. Numeric range
per parameter is validated by :class:`movix.core._clip.ClipCompositing` when
the track is attached to its Clip, so a keyframe outside the parameter's legal
range can never be persisted.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from enum import Enum
from fractions import Fraction
from typing import TypeAlias

from ._types import EntityId
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode
from .time import Time

__all__ = (
    "AnimatableParameter",
    "ClipAnimation",
    "Keyframe",
    "KeyframeInterpolation",
    "ParameterTrack",
    "PositionKeyframe",
    "PositionValue",
    "ScalarKeyframe",
    "copy_animation_for_new_clip",
    "evaluate_track_value",
    "interpolation_progress",
)


class KeyframeInterpolation(str, Enum):
    """Closed interpolation token of one keyframe segment.

    The interpolation stored on a keyframe describes the segment from that
    keyframe to the next one (``FXK-REQ-086``). There is no custom Bezier or
    ease editor; an unknown token is a typed rejection, never a fallback to
    ``linear`` (``FXK-REQ-088``).
    """

    HOLD = "hold"
    LINEAR = "linear"
    EASE_IN = "ease_in"
    EASE_OUT = "ease_out"
    EASE_IN_OUT = "ease_in_out"


class AnimatableParameter(str, Enum):
    """The four legal animatable parameters (``FXK-REQ-073``).

    Crop, blur, sharpen, mask, blend mode, enable/disable, Color, text, enum
    and resource selection are deliberately absent: they have no keyframe
    entry point (``FXK-REQ-074``).
    """

    POSITION = "position"
    SCALE = "scale"
    ROTATION = "rotation"
    OPACITY = "opacity"


def _invalid_animation(
    field_name: str,
    message: str,
    *,
    value: object = None,
    reason: str = "invalid_clip_keyframe",
    entity_id: EntityId | None = None,
) -> None:
    raise CoreError(
        ErrorCode.INVALID_CLIP,
        message,
        entity_id=entity_id,
        path=f"compositing.animation.{field_name}",
        details={"reason": reason, field_name: repr(value)},
    )


def _require_interpolation(value: object) -> KeyframeInterpolation:
    if not isinstance(value, KeyframeInterpolation):
        _invalid_animation(
            "interpolation",
            "keyframe interpolation must be a closed KeyframeInterpolation",
            value=value,
        )
    return value


def _require_fraction(value: object, *, field_name: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, Fraction):
        _invalid_animation(
            field_name, f"{field_name} must be an exact Fraction", value=value
        )
    return value


def _require_time(value: object) -> Time:
    if not isinstance(value, Time):
        _invalid_animation(
            "time",
            "keyframe time must be an exact Time",
            value=value,
        )
    return value


@dataclass(frozen=True, slots=True)
class PositionValue:
    """The two component exact value of one ``Transform.position`` keyframe."""

    x: Fraction = Fraction(0)
    y: Fraction = Fraction(0)

    def __post_init__(self) -> None:
        _require_fraction(self.x, field_name="position.x")
        _require_fraction(self.y, field_name="position.y")


@dataclass(frozen=True, slots=True)
class ScalarKeyframe:
    """One exact scalar keyframe (scale / rotation / opacity)."""

    id: EntityId
    time: Time
    value: Fraction
    interpolation: KeyframeInterpolation = KeyframeInterpolation.LINEAR

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", validate_entity_id(self.id))
        object.__setattr__(self, "time", _require_time(self.time))
        object.__setattr__(
            self, "value", _require_fraction(self.value, field_name="value")
        )
        object.__setattr__(
            self, "interpolation", _require_interpolation(self.interpolation)
        )


@dataclass(frozen=True, slots=True)
class PositionKeyframe:
    """One exact two component ``Transform.position`` keyframe."""

    id: EntityId
    time: Time
    value: PositionValue
    interpolation: KeyframeInterpolation = KeyframeInterpolation.LINEAR

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", validate_entity_id(self.id))
        object.__setattr__(self, "time", _require_time(self.time))
        if not isinstance(self.value, PositionValue):
            _invalid_animation(
                "value",
                "position keyframe value must be a PositionValue",
                value=self.value,
            )
        object.__setattr__(
            self, "interpolation", _require_interpolation(self.interpolation)
        )


Keyframe: TypeAlias = ScalarKeyframe | PositionKeyframe


def _expected_keyframe_type(
    parameter: AnimatableParameter,
) -> type[ScalarKeyframe | PositionKeyframe]:
    return (
        PositionKeyframe
        if parameter is AnimatableParameter.POSITION
        else ScalarKeyframe
    )


@dataclass(frozen=True, slots=True)
class ParameterTrack:
    """The ordered, non-empty keyframe list of one animatable parameter.

    ``keyframes`` is sorted by strictly increasing ``time`` and every id is
    unique inside the track; the same local time therefore carries at most one
    keyframe (``FXK-REQ-077``).
    """

    parameter: AnimatableParameter
    keyframes: tuple[Keyframe, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.parameter, AnimatableParameter):
            _invalid_animation(
                "parameter",
                "track parameter must be a closed AnimatableParameter",
                value=self.parameter,
            )
        try:
            values = tuple(self.keyframes)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "track keyframes must be a sequence",
                path="compositing.animation",
            ) from error
        if not values:
            _invalid_animation(
                "keyframes", "an animated parameter needs at least one keyframe"
            )
        expected = _expected_keyframe_type(self.parameter)
        seen_times: set[Time] = set()
        seen_ids: set[EntityId] = set()
        previous_time: Time | None = None
        for keyframe in values:
            if not isinstance(keyframe, expected):
                _invalid_animation(
                    "keyframes",
                    "keyframe value type does not match the track parameter",
                    value=type(keyframe).__name__,
                )
            if keyframe.time in seen_times:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "two keyframes must not share one local time",
                    entity_id=keyframe.id,
                    path="compositing.animation.keyframes",
                    details={"time": repr(keyframe.time)},
                )
            if keyframe.id in seen_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "keyframe IDs must be unique inside a track",
                    entity_id=keyframe.id,
                    path="compositing.animation.keyframes",
                )
            if previous_time is not None and keyframe.time <= previous_time:
                _invalid_animation(
                    "keyframes",
                    "keyframes must be sorted by strictly increasing time",
                    value=repr(keyframe.time),
                )
            seen_times.add(keyframe.time)
            seen_ids.add(keyframe.id)
            previous_time = keyframe.time
        object.__setattr__(self, "keyframes", values)

    def keyframe(self, keyframe_id: EntityId) -> Keyframe:
        requested = validate_entity_id(keyframe_id)
        for keyframe in self.keyframes:
            if keyframe.id == requested:
                return keyframe
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Keyframe was not found in the track",
            entity_id=requested,
            path=f"compositing.animation.{self.parameter.value}.keyframes",
            details={"entity_type": "clip_keyframe"},
        )

    def keyframe_at(self, time: Time) -> Keyframe | None:
        resolved = _require_time(time)
        for keyframe in self.keyframes:
            if keyframe.time == resolved:
                return keyframe
        return None

    def with_keyframes(self, keyframes: Sequence[Keyframe]) -> "ParameterTrack":
        return ParameterTrack(
            parameter=self.parameter,
            keyframes=tuple(
                sorted(keyframes, key=lambda value: value.time)
            ),
        )


@dataclass(frozen=True, slots=True)
class ClipAnimation:
    """The optional animation declaration of one ``ClipCompositing``.

    A ``None`` field means that parameter is still purely static. The four
    tracks are independent; every field, when present, carries its own ordered
    keyframe list.
    """

    position: ParameterTrack | None = None
    scale: ParameterTrack | None = None
    rotation: ParameterTrack | None = None
    opacity: ParameterTrack | None = None

    def __post_init__(self) -> None:
        for field_name in ("position", "scale", "rotation", "opacity"):
            track = getattr(self, field_name)
            if track is None:
                continue
            if not isinstance(track, ParameterTrack):
                _invalid_animation(
                    field_name,
                    f"{field_name} track must be a ParameterTrack or None",
                    value=track,
                )
            if track.parameter.value != field_name:
                _invalid_animation(
                    field_name,
                    "track parameter does not match its animation field",
                    value=track.parameter.value,
                )

    @property
    def is_empty(self) -> bool:
        return all(
            getattr(self, field_name) is None
            for field_name in ("position", "scale", "rotation", "opacity")
        )

    def track(self, parameter: AnimatableParameter) -> ParameterTrack | None:
        if not isinstance(parameter, AnimatableParameter):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "parameter must be a closed AnimatableParameter",
                path="compositing.animation",
            )
        return getattr(self, parameter.value)

    def with_track(
        self,
        parameter: AnimatableParameter,
        track: ParameterTrack | None,
    ) -> "ClipAnimation":
        if track is not None and track.parameter is not parameter:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "track parameter must match the replaced field",
                path="compositing.animation",
            )
        values: dict[str, ParameterTrack | None] = {
            "position": self.position,
            "scale": self.scale,
            "rotation": self.rotation,
            "opacity": self.opacity,
        }
        values[parameter.value] = track
        return ClipAnimation(**values)

    def parameters(self) -> tuple[AnimatableParameter, ...]:
        return tuple(
            parameter
            for parameter in AnimatableParameter
            if getattr(self, parameter.value) is not None
        )


def interpolation_progress(
    interpolation: KeyframeInterpolation,
    fraction: Fraction,
) -> Fraction:
    """Return the exact value fraction of one segment at normalized progress.

    ``fraction`` is the exact normalized time ``Fraction`` in ``[0, 1]``. The
    five fixed, repeatable presets are:

    * ``HOLD``      -> ``0`` (the previous value is kept until the next point),
    * ``LINEAR``    -> ``x``,
    * ``EASE_IN``   -> ``1 - (1 - x) ** 2`` (decelerates into the next point),
    * ``EASE_OUT``  -> ``x ** 2`` (accelerates away from the current point),
    * ``EASE_IN_OUT`` -> ``3x^2 - 2x^3`` (the fixed smoothstep preset).

    Every preset is a polynomial in the exact rational ``x``, so the whole
    evaluation stays in exact ``Fraction`` arithmetic; no float engineering
    truth is involved.
    """

    if not isinstance(interpolation, KeyframeInterpolation):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "interpolation must be a closed KeyframeInterpolation",
            path="compositing.animation.interpolation",
        )
    if not isinstance(fraction, Fraction):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "interpolation fraction must be an exact Fraction",
            path="compositing.animation.interpolation",
        )
    if interpolation is KeyframeInterpolation.HOLD:
        return Fraction(0)
    if interpolation is KeyframeInterpolation.LINEAR:
        return fraction
    if interpolation is KeyframeInterpolation.EASE_IN:
        return 1 - (1 - fraction) ** 2
    if interpolation is KeyframeInterpolation.EASE_OUT:
        return fraction * fraction
    return fraction * fraction * (3 - 2 * fraction)


def _interpolate(
    left: Fraction | PositionValue,
    right: Fraction | PositionValue,
    progress: Fraction,
) -> Fraction | PositionValue:
    if isinstance(left, PositionValue):
        assert isinstance(right, PositionValue)
        return PositionValue(
            x=left.x + (right.x - left.x) * progress,
            y=left.y + (right.y - left.y) * progress,
        )
    assert isinstance(right, Fraction)
    return left + (right - left) * progress


def evaluate_track_value(
    track: ParameterTrack,
    local_time: Time,
) -> Fraction | PositionValue:
    """Evaluate one track at an exact Clip-local time.

    Before the first point the first value is kept and after the last point the
    last value is kept (``FXK-REQ-086``). The evaluation is exact rational
    arithmetic; the result is the keyframe value itself on a point, the held
    value for ``hold``, or the polynomial interpolation between the two
    neighbouring points otherwise.
    """

    if not isinstance(track, ParameterTrack):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "evaluate_track_value requires a ParameterTrack",
            path="compositing.animation",
        )
    at = _require_time(local_time)
    keyframes = track.keyframes
    if at <= keyframes[0].time:
        return keyframes[0].value
    if at >= keyframes[-1].time:
        return keyframes[-1].value
    left: Keyframe | None = None
    right: Keyframe | None = None
    for keyframe in keyframes:
        if keyframe.time <= at:
            left = keyframe
        elif right is None:
            right = keyframe
            break
    assert left is not None and right is not None
    if left.interpolation is KeyframeInterpolation.HOLD:
        return left.value
    span = right.time - left.time
    fraction = (at - left.time).to_fraction() / span.to_fraction()
    progress = interpolation_progress(left.interpolation, fraction)
    return _interpolate(left.value, right.value, progress)


def _reidentify_keyframes(
    track: ParameterTrack,
    *,
    scope: EntityId,
    time_shift: Time,
) -> ParameterTrack:
    """Return a copy with fresh deterministic identities and rebased times.

    Split and other rebuilds that create a new Clip must not alias the source
    Clip's keyframe identities (``FXK-REQ-110``). Identities are derived from
    the new Clip ID so they are stable and deterministic.
    """

    resolved = validate_entity_id(scope)
    zero = Time.zero()
    copied: list[Keyframe] = []
    for index, keyframe in enumerate(track.keyframes):
        copied.append(
            replace(
                keyframe,
                id=f"{resolved}:keyframe:{track.parameter.value}:{index}",
                time=keyframe.time - time_shift if time_shift != zero else keyframe.time,
            )
        )
    return ParameterTrack(parameter=track.parameter, keyframes=tuple(copied))


def copy_animation_for_new_clip(
    animation: ClipAnimation | None,
    *,
    clip_id: EntityId,
    time_shift: Time | None = None,
) -> ClipAnimation | None:
    """Copy an animation declaration onto a new Clip with fresh identities.

    ``time_shift`` rebases the local time origin (used by split / residue where
    the new Clip starts later in the original local domain); retained
    keyframes that fall before the new origin keep a negative local time and
    stay hidden until a legal re-extension (``FXK-REQ-105``/``FXK-REQ-106``).
    """

    if animation is None:
        return None
    shift = Time.zero() if time_shift is None else _require_time(time_shift)
    return ClipAnimation(
        position=(
            None
            if animation.position is None
            else _reidentify_keyframes(
                animation.position, scope=clip_id, time_shift=shift
            )
        ),
        scale=(
            None
            if animation.scale is None
            else _reidentify_keyframes(
                animation.scale, scope=clip_id, time_shift=shift
            )
        ),
        rotation=(
            None
            if animation.rotation is None
            else _reidentify_keyframes(
                animation.rotation, scope=clip_id, time_shift=shift
            )
        ),
        opacity=(
            None
            if animation.opacity is None
            else _reidentify_keyframes(
                animation.opacity, scope=clip_id, time_shift=shift
            )
        ),
    )
