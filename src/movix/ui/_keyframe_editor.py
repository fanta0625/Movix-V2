"""Pure keyframe editor projection for the Inspector and the Timeline lane.

Owner: ``movix.ui``. This module is session/presentation-only: it reads the
persistent ``ClipCompositing`` animation declaration plus the current Program
position and produces the immutable projection both UI surfaces consume. It
never writes Project state, never samples pixels and is **not** a second
keyframe store: the Clip-owned animation in ``movix.core`` stays the single
truth.

Every value stays exact: evaluated parameter values are ``Fraction`` (or a
``PositionValue`` pair), keyframe times are Clip-local ``Time``, and the lane
positions are derived from exact Program times so a dragged point lands on the
same frame the Project will store.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from movix.core import (
    AnimatableParameter,
    ClipCompositing,
    ClipTransform,
    EntityId,
    Keyframe,
    KeyframeInterpolation,
    PositionValue,
    Time,
    TimeRange,
)

__all__ = [
    "KeyframeLanePoint",
    "KeyframeParameterProjection",
    "ClipKeyframeProjection",
    "build_clip_keyframe_projection",
    "evaluated_parameter_value",
    "format_parameter_value",
]

#: The four legal animatable parameters in the fixed Inspector order.
ANIMATABLE_PARAMETERS: tuple[AnimatableParameter, ...] = (
    AnimatableParameter.POSITION,
    AnimatableParameter.SCALE,
    AnimatableParameter.ROTATION,
    AnimatableParameter.OPACITY,
)

_PARAMETER_DEFAULTS: dict[AnimatableParameter, Fraction] = {
    AnimatableParameter.SCALE: Fraction(1),
    AnimatableParameter.ROTATION: Fraction(0),
    AnimatableParameter.OPACITY: Fraction(1),
}


def _static_value(
    compositing: ClipCompositing,
    parameter: AnimatableParameter,
) -> Fraction | PositionValue:
    transform = compositing.transform
    if parameter is AnimatableParameter.POSITION:
        return PositionValue(transform.position_x, transform.position_y)
    if parameter is AnimatableParameter.SCALE:
        return transform.scale
    if parameter is AnimatableParameter.ROTATION:
        return transform.rotation_degrees_cw
    return compositing.opacity


def evaluated_parameter_value(
    compositing: ClipCompositing,
    parameter: AnimatableParameter,
    local_time: Time,
) -> Fraction | PositionValue:
    """Return the single evaluated value of one parameter at a local time."""

    if parameter is AnimatableParameter.POSITION:
        transform = compositing.evaluate_transform(local_time)
        return PositionValue(transform.position_x, transform.position_y)
    if parameter is AnimatableParameter.SCALE:
        return compositing.evaluate_transform(local_time).scale
    if parameter is AnimatableParameter.ROTATION:
        return compositing.evaluate_transform(local_time).rotation_degrees_cw
    return compositing.evaluate_opacity(local_time)


def format_parameter_value(value: Fraction | PositionValue) -> str:
    """Render one exact value as the user-facing text.

    Fractions render as a reduced decimal only when the denominator is a
    terminating one, otherwise as an exact ``n/d``. Position renders as the
    documented ``x, y`` pair. Numbers are technical and never translated.
    """

    if isinstance(value, PositionValue):
        return f"{format_parameter_value(value.x)}, {format_parameter_value(value.y)}"
    return _format_fraction(value)


def _format_fraction(value: Fraction) -> str:
    denominator = value.denominator
    reduced = value
    while denominator % 2 == 0:
        denominator //= 2
    while denominator % 5 == 0:
        denominator //= 5
    if denominator != 1:
        return f"{reduced.numerator}/{reduced.denominator}"
    if reduced.denominator == 1:
        return str(reduced.numerator)
    digits = 0
    scaled = reduced
    while scaled.denominator != 1 and digits < 6:
        scaled *= 10
        digits += 1
    if scaled.denominator != 1:  # pragma: no cover - defensive
        return f"{reduced.numerator}/{reduced.denominator}"
    text = f"{scaled.numerator:0{digits + 1}d}" if digits else str(
        scaled.numerator
    )
    whole = text[:-digits] if digits else text
    fraction = text[-digits:] if digits else ""
    fraction = fraction.rstrip("0")
    return whole if not fraction else f"{whole}.{fraction}"


@dataclass(frozen=True, slots=True)
class KeyframeLanePoint:
    """One visible keyframe as the Timeline lane renders it.

    ``program_time`` is the exact absolute Program instant; the lane maps it to
    pixels. ``is_selected`` is session-only and never persistent.
    """

    keyframe_id: EntityId
    program_time: Time
    local_time: Time
    value: Fraction | PositionValue
    interpolation: KeyframeInterpolation
    is_selected: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.keyframe_id, str) or not self.keyframe_id:
            raise ValueError("keyframe_id must be a non-empty EntityId")
        if not isinstance(self.program_time, Time):
            raise TypeError("program_time must be a Time")
        if not isinstance(self.local_time, Time):
            raise TypeError("local_time must be a Time")
        if not isinstance(self.interpolation, KeyframeInterpolation):
            raise TypeError("interpolation must be a KeyframeInterpolation")
        if not isinstance(self.is_selected, bool):
            raise TypeError("is_selected must be a bool")


@dataclass(frozen=True, slots=True)
class KeyframeParameterProjection:
    """One animatable parameter's Inspector/lane state at the current time."""

    parameter: AnimatableParameter
    is_animated: bool
    keyframe_count: int
    evaluated_value: Fraction | PositionValue
    is_on_keyframe: bool
    current_keyframe_id: EntityId | None
    interpolation: KeyframeInterpolation | None
    points: tuple[KeyframeLanePoint, ...]
    has_previous: bool
    has_next: bool

    def __post_init__(self) -> None:
        if not isinstance(self.parameter, AnimatableParameter):
            raise TypeError("parameter must be an AnimatableParameter")
        if self.is_on_keyframe != (self.current_keyframe_id is not None):
            raise ValueError(
                "is_on_keyframe must agree with current_keyframe_id presence"
            )
        if not isinstance(self.points, tuple):
            raise TypeError("points must be a tuple")

    @property
    def can_add(self) -> bool:
        """Whether the current time can take a new point.

        Adding is refused when the current frame already carries a point for
        this parameter; that point must be updated instead.
        """

        return not self.is_on_keyframe

    @property
    def can_delete(self) -> bool:
        return self.current_keyframe_id is not None


@dataclass(frozen=True, slots=True)
class ClipKeyframeProjection:
    """The whole keyframe editor state for one selected video Clip."""

    clip_id: EntityId
    sequence_id: EntityId
    project_revision: int
    program_time: Time
    local_time: Time
    visible_range: TimeRange
    clip_start: Time
    parameters: tuple[KeyframeParameterProjection, ...]
    selected_parameter: AnimatableParameter | None
    static_transform: ClipTransform
    static_opacity: Fraction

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
        if not isinstance(self.program_time, Time):
            raise TypeError("program_time must be a Time")
        if not isinstance(self.local_time, Time):
            raise TypeError("local_time must be a Time")
        if not isinstance(self.visible_range, TimeRange):
            raise TypeError("visible_range must be a TimeRange")
        if not isinstance(self.clip_start, Time):
            raise TypeError("clip_start must be a Time")
        if not isinstance(self.parameters, tuple) or any(
            not isinstance(item, KeyframeParameterProjection)
            for item in self.parameters
        ):
            raise TypeError(
                "parameters must be a tuple of KeyframeParameterProjection"
            )
        if self.selected_parameter is not None and not isinstance(
            self.selected_parameter, AnimatableParameter
        ):
            raise TypeError("selected_parameter must be an AnimatableParameter")

    def parameter(
        self, parameter: AnimatableParameter
    ) -> KeyframeParameterProjection:
        for item in self.parameters:
            if item.parameter is parameter:
                return item
        raise KeyError(parameter)

    @property
    def lane(self) -> KeyframeParameterProjection | None:
        """The current parameter's lane, or ``None`` when none is selected."""

        if self.selected_parameter is None:
            return None
        return self.parameter(self.selected_parameter)

    @property
    def any_animated(self) -> bool:
        return any(item.is_animated for item in self.parameters)


def build_clip_keyframe_projection(
    compositing: ClipCompositing,
    *,
    clip_id: EntityId,
    sequence_id: EntityId,
    project_revision: int,
    clip_range: TimeRange,
    program_time: Time,
    selected_parameter: AnimatableParameter | None = None,
    selected_keyframe_id: EntityId | None = None,
) -> ClipKeyframeProjection:
    """Build the whole keyframe editor projection for one video Clip.

    The Clip-local time is derived once here; every parameter, its evaluated
    value, hit test, neighbour availability and lane point set come from the
    same exact local time so the Inspector and the lane cannot disagree.
    """

    local_time = program_time - clip_range.start
    parameters: list[KeyframeParameterProjection] = []
    for parameter in ANIMATABLE_PARAMETERS:
        track = compositing.track(parameter)
        points: list[KeyframeLanePoint] = []
        current: Keyframe | None = None
        if track is not None:
            for keyframe in track.keyframes:
                program = clip_range.start + keyframe.time
                if not clip_range.contains(program):
                    # A retained point outside the visible range stays
                    # persisted but is hidden from the current lane.
                    continue
                if keyframe.time == local_time:
                    current = keyframe
                points.append(
                    KeyframeLanePoint(
                        keyframe_id=keyframe.id,
                        program_time=program,
                        local_time=keyframe.time,
                        value=keyframe.value,
                        interpolation=keyframe.interpolation,
                        is_selected=keyframe.id == selected_keyframe_id,
                    )
                )
        evaluated = evaluated_parameter_value(
            compositing, parameter, local_time
        )
        has_previous = any(
            point.local_time < local_time for point in points
        )
        has_next = any(point.local_time > local_time for point in points)
        parameters.append(
            KeyframeParameterProjection(
                parameter=parameter,
                is_animated=track is not None,
                keyframe_count=0 if track is None else len(track.keyframes),
                evaluated_value=evaluated,
                is_on_keyframe=current is not None,
                current_keyframe_id=None if current is None else current.id,
                interpolation=(
                    None if current is None else current.interpolation
                ),
                points=tuple(points),
                has_previous=has_previous,
                has_next=has_next,
            )
        )
    return ClipKeyframeProjection(
        clip_id=clip_id,
        sequence_id=sequence_id,
        project_revision=project_revision,
        program_time=program_time,
        local_time=local_time,
        visible_range=clip_range,
        clip_start=clip_range.start,
        parameters=tuple(parameters),
        selected_parameter=selected_parameter,
        static_transform=compositing.transform,
        static_opacity=compositing.opacity,
    )


def parameter_default(parameter: AnimatableParameter) -> Fraction | PositionValue:
    """Return the documented reset default of one animatable parameter."""

    if parameter is AnimatableParameter.POSITION:
        return PositionValue(Fraction(0), Fraction(0))
    return _PARAMETER_DEFAULTS[parameter]
