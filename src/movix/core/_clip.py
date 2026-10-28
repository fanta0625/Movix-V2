"""Composite ``Clip`` / ``Element`` production foundation (``OPEN-087``).

Owner: ``movix.core``. This module owns the domain value objects for the
``Timeline -> Track -> Clip -> Element`` model described by
[Sequence / Program Model §15] and the accepted long-term aggregate decision in
ADR-0008.

Status: **production owner.** ``movix.core`` exposes these names from its public
``__all__``; the v0.4 ``MediaClip``/``TextClip``/``AVClipLink`` model and
reader/writer are deleted. No compatibility reader, dual writer or fallback
exists.

Production consumers:

* the v0.9 codec, ``TimelineEditor`` primitives, ``movix.editing`` operations,
  ``movix.program`` evaluation, the semantic snapshot and the Qt projection;
* ``Clip`` is ``Track.items`` membership; the v0.4 linked-A/V types no
  longer exist.

Scope of this foundation: value objects, single ownership, ``primary``,
precise local (``clip_range``) and source mapping, the settled element level
alignment rules, and the P1 capacity rule (at most one video element per Clip).
The production consumers listed above build on exactly these invariants, so a
Clip built by the v0.9 reader, by an editing primitive or by a placement plan
is validated once, here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum
from fractions import Fraction
from typing import TYPE_CHECKING, TypeAlias

from ._animation import (
    AnimatableParameter,
    ClipAnimation,
    ParameterTrack,
    PositionKeyframe,
    PositionValue,
    ScalarKeyframe,
    evaluate_track_value,
)
from ._audio_mix import AudioElementMix, ClipAudioFade
from ._color import ClipColorAdjustments
from ._effects import ClipEffect
from ._lut import ClipCreativeLut
from ._time_map import (
    ClipConstantSpeed,
    ClipFreeze,
    ClipTimeMap,
    clip_program_duration,
)
from ._types import EntityId, JSONValue, Metadata
from ._validation import (
    metadata_snapshot,
    validate_entity_id,
    validate_entity_time_range,
    validate_metadata,
)
from .enums import (
    ClipBlendMode, ConformPolicy, ElementKind, StreamKind, TrackKind,
)
from .errors import CoreError, ErrorCode
from .time import FrameRate, Time, TimeRange

if TYPE_CHECKING:
    from .models import Asset, AudioStream, VideoStream

__all__ = (
    "CLIP_TRANSFORM_POSITION_LIMIT",
    "CLIP_TRANSFORM_SCALE_MAX",
    "CLIP_TRANSFORM_SCALE_MIN",
    "AudioElement",
    "Clip",
    "ClipAnimation",
    "ClipAudioFade",
    "ClipCompositing",
    "ClipConstantSpeed",
    "ClipEffect",
    "ClipElement",
    "ClipFreeze",
    "ClipTimeMap",
    "ClipTransform",
    "MediaElement",
    "VideoElement",
    "absolute_element_range",
    "element_played_source_range",
    "validate_clip_media_bindings",
)

CLIP_TRANSFORM_POSITION_LIMIT = Fraction(100_000)
CLIP_TRANSFORM_SCALE_MIN = Fraction(1, 100)
CLIP_TRANSFORM_SCALE_MAX = Fraction(100)


def _require_text(value: object, *, field_name: str, message: str) -> str:
    if not isinstance(value, str):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            message,
            path=field_name,
            details={"value": repr(value)},
        )
    return value


def _validate_conform(conform: object, *, element_id: EntityId) -> ConformPolicy:
    if not isinstance(conform, ConformPolicy):
        raise CoreError(
            ErrorCode.UNSUPPORTED_CONFORM,
            "Element conform must be a ConformPolicy",
            entity_id=element_id,
            details={"conform": repr(conform)},
        )
    return conform


def _validate_bool(value: object, *, field_name: str, element_id: EntityId) -> bool:
    if not isinstance(value, bool):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            f"{field_name} must be a boolean",
            entity_id=element_id,
            path=field_name,
            details={"value": repr(value)},
        )
    return value


def _clip_transform_error(
    field_name: str, message: str, value: object
) -> None:
    raise CoreError(
        ErrorCode.INVALID_CLIP,
        message,
        path=f"compositing.transform.{field_name}",
        details={
            "reason": "invalid_clip_transform",
            field_name: repr(value),
        },
    )


def _clip_compositing_error(
    field_name: str, message: str, value: object
) -> None:
    raise CoreError(
        ErrorCode.INVALID_CLIP,
        message,
        path=f"compositing.{field_name}",
        details={
            "reason": "invalid_clip_compositing",
            field_name: repr(value),
        },
    )


def _require_transform_fraction(value: object, *, field_name: str) -> Fraction:
    if not isinstance(value, Fraction):
        _clip_transform_error(
            field_name,
            f"ClipTransform {field_name} must be an exact Fraction",
            value,
        )
    return value


@dataclass(frozen=True, slots=True)
class ClipTransform:
    """Clip-owned static video transform (Contract §3.1).

    The anchor is the source display rectangle center. ``position`` is the
    center offset in square display pixels of the canvas display grid, ``+y``
    down; ``scale`` is a positive uniform factor; ``rotation_degrees_cw`` is a
    clockwise angle in degrees normalized to ``[0, 360)``.
    ``mirror_horizontal`` is a closed geometry switch, **not** a negative
    ``scale``: it flips the display-oriented picture about the source display
    rectangle center before the user scale and rotation are applied, so it is a
    distinct fact from the source metadata ``VideoDisplayTransform`` mirror and
    cannot be animated. The identity value is ``(0, 0, 1, 0, False)`` and means
    original display size, centered, no scale, rotation or mirror. All numeric
    values are exact ``Fraction``; floats, booleans, out-of-range positions and
    scales, non-finite rotation and a non-boolean mirror flag are rejected here.
    """

    position_x: Fraction = Fraction(0)
    position_y: Fraction = Fraction(0)
    scale: Fraction = Fraction(1)
    rotation_degrees_cw: Fraction = Fraction(0)
    mirror_horizontal: bool = False

    def __post_init__(self) -> None:
        for field_name in ("position_x", "position_y"):
            value = _require_transform_fraction(
                getattr(self, field_name),
                field_name=field_name,
            )
            if abs(value) > CLIP_TRANSFORM_POSITION_LIMIT:
                _clip_transform_error(
                    field_name,
                    f"ClipTransform {field_name} exceeds the position limit",
                    value,
                )
        scale = _require_transform_fraction(self.scale, field_name="scale")
        if (
            scale < CLIP_TRANSFORM_SCALE_MIN
            or scale > CLIP_TRANSFORM_SCALE_MAX
        ):
            _clip_transform_error(
                "scale",
                "ClipTransform scale is outside the supported range",
                scale,
            )
        rotation = _require_transform_fraction(
            self.rotation_degrees_cw,
            field_name="rotation_degrees_cw",
        )
        # Exact modulo keeps canonical values while folding any finite angle
        # into [0, 360); ``0`` stays ``0``.
        object.__setattr__(
            self,
            "rotation_degrees_cw",
            rotation % 360,
        )
        if not isinstance(self.mirror_horizontal, bool):
            _clip_transform_error(
                "mirror_horizontal",
                "ClipTransform mirror_horizontal must be a boolean",
                self.mirror_horizontal,
            )


@dataclass(frozen=True, slots=True)
class ClipCompositing:
    """Clip-owned static compositing intent (Contract §3.2).

    It is not an effect-stack entry: it exists exactly once on a Clip that has
    at least one video element. ``opacity`` is an exact ``Fraction`` in
    ``[0, 1]`` (default 1) and ``blend_mode`` is the closed
    :class:`ClipBlendMode` token (normal, multiply, screen or overlay).
    """

    transform: ClipTransform = field(default_factory=ClipTransform)
    opacity: Fraction = Fraction(1)
    blend_mode: ClipBlendMode = ClipBlendMode.NORMAL
    animation: ClipAnimation | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.transform, ClipTransform):
            _clip_compositing_error(
                "transform",
                "ClipCompositing transform must be a ClipTransform",
                self.transform,
            )
        self._validate_animation()
        if not isinstance(self.opacity, Fraction):
            _clip_compositing_error(
                "opacity",
                "ClipCompositing opacity must be an exact Fraction",
                self.opacity,
            )
        if self.opacity < 0 or self.opacity > 1:
            _clip_compositing_error(
                "opacity",
                "ClipCompositing opacity must be within [0, 1]",
                self.opacity,
            )
        if not isinstance(self.blend_mode, ClipBlendMode):
            _clip_compositing_error(
                "blend_mode",
                "ClipCompositing blend_mode must be a ClipBlendMode token",
                self.blend_mode,
            )

    def _validate_animation(self) -> None:
        """Validate the optional keyframe declaration and its value ranges.

        Structural invariants live in :mod:`movix.core._animation`; the
        parameter's numeric range (the same one the static value obeys) is
        enforced here so an out-of-range keyframe can never be persisted
        (``FXK-REQ-079``).
        """

        animation = self.animation
        if animation is None:
            return
        if not isinstance(animation, ClipAnimation):
            _clip_compositing_error(
                "animation",
                "ClipCompositing animation must be a ClipAnimation or None",
                animation,
            )
        for parameter in AnimatableParameter:
            track = animation.track(parameter)
            if track is None:
                continue
            for keyframe in track.keyframes:
                if isinstance(keyframe, PositionKeyframe):
                    for value in (keyframe.value.x, keyframe.value.y):
                        if abs(value) > CLIP_TRANSFORM_POSITION_LIMIT:
                            _clip_compositing_error(
                                f"animation.{parameter.value}.position",
                                "position keyframe exceeds the position limit",
                                value,
                            )
                    continue
                assert isinstance(keyframe, ScalarKeyframe)
                value = keyframe.value
                if parameter is AnimatableParameter.SCALE:
                    if (
                        value < CLIP_TRANSFORM_SCALE_MIN
                        or value > CLIP_TRANSFORM_SCALE_MAX
                    ):
                        _clip_compositing_error(
                            "animation.scale",
                            "scale keyframe is outside the supported range",
                            value,
                        )
                elif parameter is AnimatableParameter.ROTATION:
                    if not (Fraction(0) <= value < Fraction(360)):
                        _clip_compositing_error(
                            "animation.rotation",
                            "rotation keyframe must be in canonical [0, 360)",
                            value,
                        )
                elif parameter is AnimatableParameter.OPACITY:
                    if not (Fraction(0) <= value <= Fraction(1)):
                        _clip_compositing_error(
                            "animation.opacity",
                            "opacity keyframe must be within [0, 1]",
                            value,
                        )

    @property
    def is_animated(self) -> bool:
        return self.animation is not None and not self.animation.is_empty

    def track(self, parameter: AnimatableParameter) -> ParameterTrack | None:
        if self.animation is None:
            return None
        return self.animation.track(parameter)

    def with_animation(self, animation: ClipAnimation | None) -> "ClipCompositing":
        return replace(self, animation=animation)

    def evaluate_transform(self, local_time: Time) -> ClipTransform:
        """Return the Transform evaluated at an exact Clip-local time.

        A parameter without a track keeps its static value; an animated
        parameter is overridden component-wise by the single core evaluator.
        """

        animation = self.animation
        if animation is None:
            return self.transform
        transform = self.transform
        if animation.position is not None:
            value = evaluate_track_value(animation.position, local_time)
            assert isinstance(value, PositionValue)
            transform = replace(transform, position_x=value.x, position_y=value.y)
        if animation.scale is not None:
            value = evaluate_track_value(animation.scale, local_time)
            transform = replace(transform, scale=value)
        if animation.rotation is not None:
            value = evaluate_track_value(animation.rotation, local_time)
            transform = replace(transform, rotation_degrees_cw=value)
        return transform

    def evaluate_opacity(self, local_time: Time) -> Fraction:
        """Return Clip Opacity evaluated at an exact Clip-local time."""

        animation = self.animation
        if animation is None or animation.opacity is None:
            return self.opacity
        value = evaluate_track_value(animation.opacity, local_time)
        assert isinstance(value, Fraction)
        return value


@dataclass(frozen=True, slots=True, init=False)
class VideoElement:
    """A video element inside a composite ``Clip``.

    ``clip_range`` is the element's local valid range relative to the Clip
    start. ``source_range`` is the media window it maps onto: its duration is
    the program duration scaled by the owning Clip's ``time_map`` speed (equal
    durations for the identity mapping). Video elements never carry ``muted``:
    clip level audio muting lives on :class:`AudioElement` only.
    """

    id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    source_range: TimeRange
    clip_range: TimeRange
    conform: ConformPolicy

    def __init__(
        self,
        id: EntityId,
        asset_id: EntityId,
        stream_id: EntityId,
        source_range: TimeRange,
        clip_range: TimeRange,
        conform: ConformPolicy = ConformPolicy.NONE,
    ) -> None:
        element_id = validate_entity_id(id)
        resolved_asset_id = validate_entity_id(asset_id)
        resolved_stream_id = validate_entity_id(stream_id)
        source = validate_entity_time_range(
            source_range,
            field="source_range",
            entity_id=element_id,
        )
        local = validate_entity_time_range(
            clip_range,
            field="clip_range",
            entity_id=element_id,
        )
        object.__setattr__(self, "id", element_id)
        object.__setattr__(self, "asset_id", resolved_asset_id)
        object.__setattr__(self, "stream_id", resolved_stream_id)
        object.__setattr__(self, "source_range", source)
        object.__setattr__(self, "clip_range", local)
        object.__setattr__(self, "conform", _validate_conform(conform, element_id=element_id))

    @property
    def kind(self) -> ElementKind:
        return ElementKind.VIDEO


@dataclass(frozen=True, slots=True, init=False)
class AudioElement:
    """An audio element inside a composite ``Clip``.

    Audio elements carry the clip level ``muted`` state. Their ``clip_range``
    and ``source_range`` are **not** required to align to the project edit rate
    or to a sample grid: Core keeps exact continuous audio logical time.
    """

    id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    source_range: TimeRange
    clip_range: TimeRange
    conform: ConformPolicy
    muted: bool
    mix: AudioElementMix

    def __init__(
        self,
        id: EntityId,
        asset_id: EntityId,
        stream_id: EntityId,
        source_range: TimeRange,
        clip_range: TimeRange,
        conform: ConformPolicy = ConformPolicy.NONE,
        *,
        muted: bool = False,
        mix: AudioElementMix = AudioElementMix(),
    ) -> None:
        element_id = validate_entity_id(id)
        if not isinstance(mix, AudioElementMix):
            raise CoreError(
                ErrorCode.INVALID_CLIP, "mix must be an AudioElementMix"
            )
        object.__setattr__(self, "mix", mix)
        resolved_asset_id = validate_entity_id(asset_id)
        resolved_stream_id = validate_entity_id(stream_id)
        source = validate_entity_time_range(
            source_range,
            field="source_range",
            entity_id=element_id,
        )
        local = validate_entity_time_range(
            clip_range,
            field="clip_range",
            entity_id=element_id,
        )
        object.__setattr__(self, "id", element_id)
        object.__setattr__(self, "asset_id", resolved_asset_id)
        object.__setattr__(self, "stream_id", resolved_stream_id)
        object.__setattr__(self, "source_range", source)
        object.__setattr__(self, "clip_range", local)
        object.__setattr__(self, "conform", _validate_conform(conform, element_id=element_id))
        object.__setattr__(
            self,
            "muted",
            _validate_bool(muted, field_name="muted", element_id=element_id),
        )

    @property
    def kind(self) -> ElementKind:
        return ElementKind.AUDIO


MediaElement: TypeAlias = VideoElement | AudioElement
ClipElement: TypeAlias = VideoElement | AudioElement

_ELEMENT_TYPES = (VideoElement, AudioElement)


def absolute_element_range(clip: Clip, element: ClipElement) -> TimeRange:
    """Return the element's absolute program range inside ``clip``.

    ``TimeRange`` requires a positive duration, so element validity is
    expressed as the half-open interval
    ``[clip.start + clip_range.start, clip.start + clip_range.end)``.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "clip must be a Clip",
            details={"clip_type": type(clip).__name__},
        )
    if not isinstance(element, _ELEMENT_TYPES):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "element must be a Clip element",
            details={"element_type": type(element).__name__},
        )
    return TimeRange(
        start=clip.timeline_range.start + element.clip_range.start,
        duration=element.clip_range.duration,
    )


def element_played_source_range(clip: Clip, element: ClipElement) -> TimeRange:
    """Return the source window an Element actually plays inside ``clip``.

    ``Element.source_range`` is the *retained* material: a speed Clip keeps the
    whole window while the program range only consumes
    ``clip_range.duration * speed`` of it, so consumers that need the played end
    (transition handles, sampling windows) must use this function instead of
    reading ``source_range.end``.
    """

    if not isinstance(clip, Clip):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "clip must be a Clip",
            details={"clip_type": type(clip).__name__},
        )
    if not isinstance(element, _ELEMENT_TYPES):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "element must be a Clip element",
            details={"element_type": type(element).__name__},
        )
    if isinstance(clip.time_map, ClipFreeze):
        return element.source_range
    played = element.source_range.duration
    if isinstance(clip.time_map, ClipConstantSpeed):
        played = Time.seconds(
            element.clip_range.duration.to_fraction() * clip.time_map.speed
        )
    return TimeRange(start=element.source_range.start, duration=played)


@dataclass(frozen=True, slots=True, init=False)
class Clip:
    """The single Timeline editing entity: a container of ordered elements.

    A ``Clip`` belongs to exactly one ``Track`` and owns one public
    ``timeline_range`` plus an ordered, non-empty ``elements`` tuple and a
    ``primary_element_id`` that must resolve inside the container.
    """

    id: EntityId
    name: str
    timeline_range: TimeRange
    elements: tuple[ClipElement, ...]
    primary_element_id: EntityId
    _metadata: dict[str, JSONValue] = field(repr=False)
    compositing: ClipCompositing | None = None
    effects: tuple[ClipEffect, ...] = ()
    color: ClipColorAdjustments | None = None
    lut: ClipCreativeLut | None = None
    audio_fade: ClipAudioFade | None = None
    time_map: ClipTimeMap | None = None

    def __init__(
        self,
        id: EntityId,
        name: str,
        timeline_range: TimeRange,
        elements: Sequence[ClipElement],
        *,
        primary_element_id: EntityId,
        metadata: Metadata | None = None,
        compositing: ClipCompositing | None = None,
        effects: Sequence[ClipEffect] = (),
        color: ClipColorAdjustments | None = None,
        lut: ClipCreativeLut | None = None,
        audio_fade: ClipAudioFade | None = None,
        time_map: ClipTimeMap | None = None,
    ) -> None:
        clip_id = validate_entity_id(id)
        resolved_name = _require_text(
            name,
            field_name="name",
            message="Clip name must be a string",
        )
        timeline = validate_entity_time_range(
            timeline_range,
            field="timeline_range",
            entity_id=clip_id,
        )
        primary_id = validate_entity_id(primary_element_id)
        try:
            element_values = tuple(elements)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip elements must be a sequence",
                entity_id=clip_id,
            ) from error
        if not element_values:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip elements must not be empty",
                entity_id=clip_id,
                path="elements",
            )

        element_ids: set[EntityId] = set()
        first_video_element_id: EntityId | None = None
        for index, element in enumerate(element_values):
            if not isinstance(element, _ELEMENT_TYPES):
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Clip elements must be VideoElement or AudioElement values",
                    entity_id=clip_id,
                    path=f"elements[{index}]",
                    details={"value_type": type(element).__name__},
                )
            validate_entity_id(element.id)
            if element.id == clip_id:
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Element ID must not collide with its own Clip ID",
                    entity_id=clip_id,
                    path=f"elements[{index}]",
                    details={"element_id": element.id},
                )
            if element.id in element_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Element IDs must be unique within a Clip",
                    entity_id=element.id,
                    path=f"elements.{element.id}",
                )
            element_ids.add(element.id)
            if isinstance(element, VideoElement):
                if first_video_element_id is None:
                    first_video_element_id = element.id
                else:
                    raise CoreError(
                        ErrorCode.INVALID_CLIP,
                        "Clip may contain at most one video element",
                        entity_id=clip_id,
                        path=f"elements[{index}]",
                        details={
                            "element_id": element.id,
                            "first_video_element_id": first_video_element_id,
                        },
                    )
            if element.clip_range.end > timeline.duration:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "Element clip_range must stay inside the Clip duration",
                    entity_id=element.id,
                    path=f"elements.{element.id}.clip_range",
                    details={
                        "clip_end": repr(element.clip_range.end),
                        "clip_duration": repr(timeline.duration),
                    },
                )

        if primary_id not in element_ids:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "primary_element_id must resolve to one of the Clip elements",
                entity_id=clip_id,
                path="primary_element_id",
                details={"primary_element_id": primary_id},
            )

        # Bidirectional existence rule (Contract §3.2): a Clip with at least
        # one video element must own exactly one ClipCompositing; a Clip with
        # no video element must not carry one.
        if first_video_element_id is not None:
            if not isinstance(compositing, ClipCompositing):
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Clip with a video element requires a ClipCompositing",
                    entity_id=clip_id,
                    path=f"clips.{clip_id}.compositing",
                    details={
                        "reason": "invalid_clip_compositing",
                        "compositing": repr(compositing),
                    },
                )
        elif compositing is not None:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip without a video element must not carry compositing",
                entity_id=clip_id,
                path=f"clips.{clip_id}.compositing",
                details={
                    "reason": "invalid_clip_compositing",
                    "compositing": repr(compositing),
                },
            )

        try:
            effect_values = tuple(effects)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip effects must be a sequence",
                entity_id=clip_id,
            ) from error
        effect_ids: set[EntityId] = set()
        for index, effect in enumerate(effect_values):
            if not isinstance(effect, ClipEffect):
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Clip effects must be ClipEffect values",
                    entity_id=clip_id,
                    path=f"clips.{clip_id}.effects[{index}]",
                    details={
                        "reason": "invalid_clip_effect",
                        "value_type": type(effect).__name__,
                    },
                )
            if effect.id in effect_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Effect IDs must be unique within a Clip",
                    entity_id=effect.id,
                    path=f"clips.{clip_id}.effects.{effect.id}",
                )
            if effect.id == clip_id or effect.id in element_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Effect ID must not collide with its Clip or Element ID",
                    entity_id=effect.id,
                    path=f"clips.{clip_id}.effects.{effect.id}",
                )
            effect_ids.add(effect.id)
        resolved_time_map = _resolve_time_map(time_map, clip_id=clip_id)
        _validate_time_map(
            resolved_time_map,
            clip_id=clip_id,
            timeline=timeline,
            elements=element_values,
        )

        if first_video_element_id is None and effect_values:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip without a video element must not carry effects",
                entity_id=clip_id,
                path=f"clips.{clip_id}.effects",
                details={"reason": "invalid_clip_effect"},
            )

        object.__setattr__(self, "id", clip_id)
        object.__setattr__(self, "name", resolved_name)
        object.__setattr__(self, "timeline_range", timeline)
        object.__setattr__(self, "elements", element_values)
        object.__setattr__(self, "primary_element_id", primary_id)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))
        # Bidirectional Color existence rule (Color Contract section 3): a
        # Clip with a video element always owns one ClipColorAdjustments
        # (None normalizes to the documented neutral value); a Clip without a
        # video element must never carry grading. Split/detach/placement and
        # every other rebuild path must pass the value through explicitly.
        if first_video_element_id is not None:
            resolved_color = (
                ClipColorAdjustments() if color is None else color
            )
            if not isinstance(resolved_color, ClipColorAdjustments):
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Clip color must be a ClipColorAdjustments or None",
                    entity_id=clip_id,
                    path=f"clips.{clip_id}.color",
                    details={
                        "reason": "invalid_clip_color",
                        "color": repr(color),
                    },
                )
        elif color is not None:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip without a video element must not carry color grading",
                entity_id=clip_id,
                path=f"clips.{clip_id}.color",
                details={"reason": "invalid_clip_color"},
            )
        else:
            resolved_color = None
        # Creative LUT existence rule: a creative LUT is a Program colour
        # operation on decoded video, so only a Clip that still owns a video
        # element may carry one. Structural rebuilds pass it through while a
        # video element remains and drop it otherwise; there is no second LUT
        # field and no LUT entry inside the effect stack.
        if lut is not None and not isinstance(lut, ClipCreativeLut):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip lut must be a ClipCreativeLut or None",
                entity_id=clip_id,
                path=f"clips.{clip_id}.lut",
                details={"reason": "invalid_clip_lut", "lut": repr(lut)},
            )
        if lut is not None and first_video_element_id is None:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip without a video element must not carry a creative LUT",
                entity_id=clip_id,
                path=f"clips.{clip_id}.lut",
                details={"reason": "invalid_clip_lut"},
            )
        # Audio fade existence rule: a Clip fade envelops the Clip's audio
        # members, so it may exist only while the Clip still owns at least one
        # Audio Element. Structural rebuilds must pass it through explicitly
        # while an Audio Element remains and drop it otherwise.
        if audio_fade is not None and not isinstance(audio_fade, ClipAudioFade):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip audio_fade must be a ClipAudioFade or None",
                entity_id=clip_id,
                path=f"clips.{clip_id}.audio_fade",
                details={
                    "reason": "invalid_clip_audio_fade",
                    "audio_fade": repr(audio_fade),
                },
            )
        if audio_fade is not None and not any(
            isinstance(element, AudioElement) for element in element_values
        ):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Clip without an audio element must not carry an audio fade",
                entity_id=clip_id,
                path=f"clips.{clip_id}.audio_fade",
                details={"reason": "invalid_clip_audio_fade"},
            )
        object.__setattr__(self, "compositing", compositing)
        object.__setattr__(self, "effects", effect_values)
        object.__setattr__(self, "color", resolved_color)
        object.__setattr__(self, "lut", lut)
        object.__setattr__(self, "audio_fade", audio_fade)
        object.__setattr__(self, "time_map", resolved_time_map)

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)

    @property
    def primary_element(self) -> ClipElement:
        return self.element(self.primary_element_id)

    @property
    def video_elements(self) -> tuple[VideoElement, ...]:
        return tuple(
            element
            for element in self.elements
            if isinstance(element, VideoElement)
        )

    @property
    def audio_elements(self) -> tuple[AudioElement, ...]:
        return tuple(
            element
            for element in self.elements
            if isinstance(element, AudioElement)
        )

    @property
    def has_visual_elements(self) -> bool:
        return any(isinstance(element, VideoElement) for element in self.elements)

    @property
    def is_freeze(self) -> bool:
        """True when this Clip holds one source frame for its whole duration."""

        return isinstance(self.time_map, ClipFreeze)

    @property
    def speed(self) -> Fraction:
        """Effective source-to-program rate; ``1`` for identity and freeze."""

        if isinstance(self.time_map, ClipConstantSpeed):
            return self.time_map.speed
        return Fraction(1)

    def source_offset_at(self, program_offset: Time) -> Time:
        """Map a Clip-local program offset onto the stream-local source offset."""

        from ._time_map import clip_source_offset

        return clip_source_offset(self.time_map, program_offset)

    def program_duration_of_source(self, source_duration: Time) -> Time:
        """Map one source window duration onto this Clip's program duration."""

        return clip_program_duration(
            self.time_map,
            source_duration,
            entity_id=self.id,
        )

    def element(self, element_id: EntityId) -> ClipElement:
        requested_id = validate_entity_id(element_id)
        for element in self.elements:
            if element.id == requested_id:
                return element
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Clip element was not found",
            entity_id=requested_id,
            path=f"clips.{self.id}.elements.{requested_id}",
            details={"entity_type": "clip_element"},
        )

    def has_element(self, element_id: EntityId) -> bool:
        requested_id = validate_entity_id(element_id)
        return any(element.id == requested_id for element in self.elements)

    def effect(self, effect_id: EntityId) -> ClipEffect:
        requested_id = validate_entity_id(effect_id)
        for effect in self.effects:
            if effect.id == requested_id:
                return effect
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Clip effect was not found",
            entity_id=requested_id,
            path=f"clips.{self.id}.effects.{requested_id}",
            details={"entity_type": "clip_effect"},
        )

    def has_effect(self, effect_id: EntityId) -> bool:
        requested_id = validate_entity_id(effect_id)
        return any(effect.id == requested_id for effect in self.effects)

    def absolute_range_of(self, element: ClipElement) -> TimeRange:
        if not self.has_element(element.id):
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Clip does not own this element",
                entity_id=element.id,
                path=f"clips.{self.id}.elements.{element.id}",
            )
        return absolute_element_range(self, element)


def _resolve_time_map(
    value: object,
    *,
    clip_id: EntityId,
) -> ClipTimeMap | None:
    """Normalize the Clip time map: 1x identity is ``None``, never a value."""

    if value is None:
        return None
    if isinstance(value, ClipConstantSpeed):
        return None if value.speed == 1 else value
    if isinstance(value, ClipFreeze):
        return value
    raise CoreError(
        ErrorCode.INVALID_CLIP,
        "Clip time_map must be a ClipConstantSpeed, a ClipFreeze or None",
        entity_id=clip_id,
        path="clips.time_map",
        details={"reason": "invalid_clip_time_map", "value_type": type(value).__name__},
    )


def _validate_time_map(
    time_map: ClipTimeMap | None,
    *,
    clip_id: EntityId,
    timeline: TimeRange,
    elements: tuple[ClipElement, ...],
) -> None:
    """Enforce the single program/source duration rule owned by ``time_map``.

    Identity: every Element plays its whole source window at 1x, so program and
    source durations are equal. Constant speed: the Element keeps its whole
    source window (the *retained* material) and plays
    ``clip_range.duration * speed`` of it, so the retained window may be longer.
    Freeze: exactly one video Element holds a single source frame for the whole
    Clip duration, so its local range is the whole container.
    """

    if time_map is None:
        for element in elements:
            if element.source_range.duration != element.clip_range.duration:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "Element source_range and clip_range durations must be equal",
                    entity_id=element.id,
                    path=f"clips.{clip_id}.elements.{element.id}",
                    details={
                        "source_duration": repr(element.source_range.duration),
                        "clip_duration": repr(element.clip_range.duration),
                    },
                )
        return
    if isinstance(time_map, ClipConstantSpeed):
        for element in elements:
            played = Time.seconds(
                element.clip_range.duration.to_fraction() * time_map.speed
            )
            if element.source_range.duration < played:
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "Element source_range must cover the played program window",
                    entity_id=element.id,
                    path=f"clips.{clip_id}.elements.{element.id}",
                    details={
                        "reason": "clip_source_window_too_short",
                        "speed": str(time_map.speed),
                        "source_duration": repr(element.source_range.duration),
                        "played_duration": repr(played),
                    },
                )
        return
    if len(elements) != 1 or not isinstance(elements[0], VideoElement):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "A freeze Clip must contain exactly one video element",
            entity_id=clip_id,
            path=f"clips.{clip_id}.time_map",
            details={
                "reason": "invalid_clip_freeze",
                "element_count": len(elements),
            },
        )
    element = elements[0]
    if element.clip_range.start != Time.zero() or element.clip_range.duration != (
        timeline.duration
    ):
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "A freeze Clip holds its frame for the whole Clip duration",
            entity_id=clip_id,
            path=f"clips.{clip_id}.elements.{element.id}.clip_range",
            details={
                "reason": "invalid_clip_freeze",
                "clip_duration": repr(timeline.duration),
                "element_clip_range": repr(element.clip_range),
            },
        )


def validate_clip_media_bindings(
    clip: Clip,
    *,
    timeline_id: EntityId,
    edit_rate: FrameRate,
    assets: Mapping[EntityId, Asset],
) -> None:
    """Validate media element / stream compatibility and time alignment.

    Applies the element level rules of [Sequence / Program Model §15.5] that
    need the Project assets and the project edit rate:

    * all assets and streams resolve, and each stream kind matches the element
      kind (video element -> ``VideoStream``, audio element -> ``AudioStream``);
    * media ``source_range`` stays inside the known stream duration;
    * conform rules: audio must be ``ConformPolicy.NONE``; video with unknown
      source frame rate must be ``NONE``; video with a known frame rate forces
      ``NONE`` to require a compatible source rate and frame aligned source
      boundaries;
    * video absolute boundaries align to ``edit_rate``, and a Clip containing a
      video element has an aligned ``timeline_range``;
    * **audio elements are never required to align** to ``edit_rate`` or to a
      sample grid (continuous audio logical time).
    """

    resolved_timeline_id = validate_entity_id(timeline_id)
    if not isinstance(edit_rate, FrameRate):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "edit_rate must be a FrameRate",
            entity_id=resolved_timeline_id,
            details={"edit_rate": repr(edit_rate)},
        )
    path_prefix = f"timelines.{resolved_timeline_id}.clips.{clip.id}"

    if not clip.has_element(clip.primary_element_id):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Clip primary_element_id must hit one of its elements",
            entity_id=clip.id,
            path=f"{path_prefix}.primary_element_id",
            details={"primary_element_id": clip.primary_element_id},
        )

    if clip.has_visual_elements:
        if not edit_rate.is_aligned(
            clip.timeline_range.start
        ) or not edit_rate.is_aligned(clip.timeline_range.end):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Clip with video elements must align to edit_rate",
                entity_id=clip.id,
                path=f"{path_prefix}.timeline_range",
            )

    for element in clip.elements:
        asset = assets.get(element.asset_id)
        if asset is None:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Element asset was not found in the Project",
                entity_id=element.asset_id,
                path=f"{path_prefix}.elements.{element.id}.asset_id",
                details={"entity_type": "asset"},
            )
        stream = asset.get_stream(element.stream_id)
        if (isinstance(element, AudioElement)
                and element.mix.channels is not None
                and asset.expected_media_baseline is not None
                and stream.binding is not None):
            baseline = asset.expected_media_baseline
            index = stream.binding.container_stream_index
            physical = next((
                value for value in baseline.physical_streams
                if value.container_stream_index == index
                and value.kind is StreamKind.AUDIO
            ), None)
            if (physical is not None and physical.channel_count is not None
                    and max(element.mix.channels) >= physical.channel_count):
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Selected audio source channel is absent from the baseline",
                    entity_id=element.id,
                    path=f"{path_prefix}.elements.{element.id}.mix.channels",
                )
        if isinstance(element, VideoElement):
            _validate_video_element(
                element,
                clip=clip,
                stream=stream,
                edit_rate=edit_rate,
                path_prefix=path_prefix,
            )
        else:
            _validate_audio_element(
                element,
                stream=stream,
                path_prefix=path_prefix,
            )

    _validate_retained_tail(clip, edit_rate=edit_rate, path_prefix=path_prefix)
    for effect in clip.effects:
        span = effect.active_range
        if span is not None and not all(
            edit_rate.is_aligned(value) for value in (span.start, span.end)
        ):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Effect interval must align to a Sequence edit frame",
                entity_id=effect.id,
                path=f"{path_prefix}.effects.{effect.id}.active_range",
            )
    _validate_animation_alignment(clip, edit_rate=edit_rate, path_prefix=path_prefix)


def _validate_retained_tail(
    clip: Clip,
    *,
    edit_rate: FrameRate,
    path_prefix: str,
) -> None:
    """Bound the unplayed tail of a speed Clip to less than one edit frame.

    A speed change never rewrites the source window, so the last unplayed
    remainder is at most what one more program edit frame would have consumed.
    A larger residual would mean a document retained arbitrary extra material
    under a speed the user never asked for, so it is rejected instead of being
    silently played later by a 1x switch.
    """

    time_map = clip.time_map
    if not isinstance(time_map, ClipConstantSpeed):
        return
    budget = Time.seconds(
        time_map.speed * edit_rate.frame_duration.to_fraction()
    )
    for element in clip.elements:
        played = Time.seconds(
            element.clip_range.duration.to_fraction() * time_map.speed
        )
        tail = element.source_range.duration - played
        if tail < Time.zero() or tail >= budget:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Retained source tail must stay below one mapped edit frame",
                entity_id=element.id,
                path=f"{path_prefix}.elements.{element.id}.source_range",
                details={
                    "reason": "clip_source_tail_out_of_range",
                    "speed": str(time_map.speed),
                    "tail": repr(tail),
                    "budget": repr(budget),
                },
            )


def _validate_animation_alignment(
    clip: Clip,
    *,
    edit_rate: FrameRate,
    path_prefix: str,
) -> None:
    """Every keyframe local time must align to a Sequence edit frame.

    Keyframe time is Clip-local; the Clip start is already aligned for a video
    Clip, so the absolute instant is aligned exactly when the local time is.
    """

    compositing = clip.compositing
    if compositing is None or compositing.animation is None:
        return
    for parameter in compositing.animation.parameters():
        track = compositing.animation.track(parameter)
        assert track is not None
        for keyframe in track.keyframes:
            if not edit_rate.is_aligned(clip.timeline_range.start + keyframe.time):
                raise CoreError(
                    ErrorCode.FRAME_MISALIGNED,
                    "Keyframe time must align to a Sequence edit frame",
                    entity_id=keyframe.id,
                    path=(
                        f"{path_prefix}.compositing.animation."
                        f"{parameter.value}"
                    ),
                )


def _validate_video_element(
    element: VideoElement,
    *,
    clip: Clip,
    stream: VideoStream,
    edit_rate: FrameRate,
    path_prefix: str,
) -> None:
    from .models import VideoStream

    element_path = f"{path_prefix}.elements.{element.id}"
    if not isinstance(stream, VideoStream):
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Video element must reference a VideoStream",
            entity_id=element.id,
            path=f"{element_path}.stream_id",
            details={"stream_id": element.stream_id},
        )
    if isinstance(clip.time_map, ClipFreeze):
        if stream.frame_rate is None:
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "A freeze Clip requires a known source frame rate",
                entity_id=element.id,
                path=f"{element_path}.stream_id",
                details={"reason": "freeze_requires_known_source_rate"},
            )
        if element.source_range.duration != stream.frame_rate.frame_duration:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "A freeze Clip holds exactly one source frame",
                entity_id=element.id,
                path=f"{element_path}.source_range",
                details={
                    "reason": "invalid_clip_freeze",
                    "frame_duration": repr(stream.frame_rate.frame_duration),
                    "source_duration": repr(element.source_range.duration),
                },
            )
    absolute = absolute_element_range(clip, element)
    if not edit_rate.is_aligned(
        absolute.start
    ) or not edit_rate.is_aligned(absolute.end):
        raise CoreError(
            ErrorCode.FRAME_MISALIGNED,
            "Video element boundaries must align to edit_rate",
            entity_id=element.id,
            path=f"{element_path}.clip_range",
        )
    if stream.frame_rate is None:
        if element.conform is not ConformPolicy.NONE:
            raise CoreError(
                ErrorCode.UNSUPPORTED_CONFORM,
                "nearest_frame requires a known source frame_rate",
                entity_id=element.id,
                path=f"{element_path}.conform",
            )
    elif element.conform is ConformPolicy.NONE:
        if not stream.frame_rate.is_compatible_with(edit_rate):
            raise CoreError(
                ErrorCode.CONFORM_REQUIRED,
                "Incompatible source and Timeline frame rates require conform",
                entity_id=element.id,
                path=f"{element_path}.conform",
                details={
                    "source_rate": repr(stream.frame_rate),
                    "edit_rate": repr(edit_rate),
                },
            )
        if not stream.frame_rate.is_aligned(
            element.source_range.start
        ) or not stream.frame_rate.is_aligned(element.source_range.end):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Video element source boundaries must align to source frames",
                entity_id=element.id,
                path=f"{element_path}.source_range",
            )
    _validate_source_bounds(
        element,
        stream=stream,
        element_path=element_path,
    )


def _validate_audio_element(
    element: AudioElement,
    *,
    stream: AudioStream,
    path_prefix: str,
) -> None:
    from .models import AudioStream

    element_path = f"{path_prefix}.elements.{element.id}"
    if not isinstance(stream, AudioStream):
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Audio element must reference an AudioStream",
            entity_id=element.id,
            path=f"{element_path}.stream_id",
            details={"stream_id": element.stream_id},
        )
    if element.conform is not ConformPolicy.NONE:
        raise CoreError(
            ErrorCode.UNSUPPORTED_CONFORM,
            "Audio element does not support conform",
            entity_id=element.id,
            path=f"{element_path}.conform",
        )
    # Continuous audio logical time: no edit rate or sample grid alignment is
    # required for the element range, its absolute range or its source range.
    _validate_source_bounds(
        element,
        stream=stream,
        element_path=element_path,
    )


def _validate_source_bounds(
    element: MediaElement,
    *,
    stream: VideoStream | AudioStream,
    element_path: str,
) -> None:
    if (
        stream.duration is not None
        and element.source_range.end > stream.duration
    ):
        raise CoreError(
            ErrorCode.SOURCE_OUT_OF_BOUNDS,
            "Element source_range exceeds the source stream duration",
            entity_id=element.id,
            path=f"{element_path}.source_range",
            details={"stream_duration": repr(stream.duration)},
        )
