"""Controlled animation resources and animation sticker objects.

Owner: ``movix.core``. This module owns the two persistent facts of the dynamic
sticker increment (Titles / Graphics Contract §12):

* :class:`AnimationResource` - the controlled description of one imported
  Lottie document: stable identity, display name, the local semantic media
  target it was imported from, the SHA-256 content identity of the exact bytes
  that were validated, and the engine-independent metadata (source size, frame
  count, exact frame rate, closed format token). The physical file, its parse
  and its resolution state belong to ``movix.media``;
* :class:`AnimationStickerObject` - one animation sticker on a
  ``TrackKind.GRAPHICS`` Track: exact program range, its own Fade, the resource
  reference, playback policy, normalized rectangle and opacity.

Nothing here reads a file, rasterises a frame or touches Qt/PyAV. The single
Program time mapping (:func:`animation_source_frame`) lives here so Preview and
Export resolve the same program frame to the same animation-local frame; the
loop policy is ours, never the renderer's autoplay clock.

The controlled subset is deliberately small: first batch only accepts the
``lottie_json`` format, a positive exact frame rate up to 120, at most 100000
frames and a declared composition of at most 4096 pixels per edge. Unsupported
content is rejected by the native validator before any engine call; this module
only validates the persistent values.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ._media_target import LocalSemanticMediaTarget
from ._types import EntityId
from ._validation import validate_entity_id, validate_entity_time_range
from .errors import CoreError, ErrorCode
from .time import FrameRate, Time, TimeRange

__all__ = (
    "ANIMATION_FORMAT_LOTTIE_JSON",
    "ANIMATION_FORMATS",
    "ANIMATION_NAME_MAX_LENGTH",
    "ANIMATION_PLAYBACK_SPEED_MAX",
    "ANIMATION_PLAYBACK_SPEED_MIN",
    "ANIMATION_RESOURCE_MAX_BYTES",
    "ANIMATION_RESOURCE_MAX_DIMENSION",
    "ANIMATION_RESOURCE_MAX_FRAME_COUNT",
    "ANIMATION_RESOURCE_MAX_FRAME_RATE",
    "ANIMATION_STICKER_MAX_WIDTH_FRACTION",
    "ANIMATION_STICKER_MIN_WIDTH_FRACTION",
    "AnimationPlayback",
    "AnimationResource",
    "AnimationStickerObject",
    "animation_source_frame",
    "is_content_sha256",
)

ANIMATION_FORMAT_LOTTIE_JSON = "lottie_json"
"""The only accepted animation format token in the first batch."""

ANIMATION_FORMATS = (ANIMATION_FORMAT_LOTTIE_JSON,)

ANIMATION_RESOURCE_MAX_BYTES = 8 * 1024 * 1024
ANIMATION_RESOURCE_MAX_DIMENSION = 4096
ANIMATION_RESOURCE_MAX_FRAME_COUNT = 100_000
ANIMATION_RESOURCE_MAX_FRAME_RATE = 120
ANIMATION_NAME_MAX_LENGTH = 120

ANIMATION_PLAYBACK_SPEED_MIN = Fraction(1, 8)
ANIMATION_PLAYBACK_SPEED_MAX = Fraction(8)

ANIMATION_STICKER_MIN_WIDTH_FRACTION = Fraction(1, 1000)
ANIMATION_STICKER_MAX_WIDTH_FRACTION = Fraction(1)

_HEX_DIGITS = frozenset("0123456789abcdef")
_SHA256_LENGTH = 64


def _animation_error(
    reason: str,
    message: str,
    *,
    entity_id: EntityId | None = None,
    path: str | None = None,
    details: dict[str, object] | None = None,
    code: ErrorCode = ErrorCode.INVALID_ANIMATION,
) -> CoreError:
    error_details: dict[str, object] = {"reason": reason}
    if details is not None:
        error_details.update(details)
    return CoreError(
        code,
        message,
        entity_id=entity_id,
        path=path,
        details=error_details,
    )


def _require_fraction(
    value: object,
    *,
    field: str,
    reason: str,
    minimum: Fraction | None = None,
    maximum: Fraction | None = None,
) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, Fraction):
        raise _animation_error(
            reason,
            f"{field} must be an exact Fraction",
            path=field,
            details={"value": repr(value)},
        )
    if minimum is not None and value < minimum:
        raise _animation_error(
            reason,
            f"{field} is below the supported range",
            path=field,
            details={"value": str(value), "minimum": str(minimum)},
        )
    if maximum is not None and value > maximum:
        raise _animation_error(
            reason,
            f"{field} is above the supported range",
            path=field,
            details={"value": str(value), "maximum": str(maximum)},
        )
    return value


def _require_positive_int(value: object, *, field: str, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _animation_error(
            "invalid_animation_resource",
            f"{field} must be a positive integer",
            path=field,
            details={"value": repr(value)},
        )
    if value > maximum:
        raise _animation_error(
            "invalid_animation_resource",
            f"{field} exceeds the supported maximum",
            path=field,
            details={"value": value, "maximum": maximum},
        )
    return value


def is_content_sha256(value: object) -> bool:
    """Whether ``value`` is one canonical bare SHA-256 hex digest."""

    return (
        isinstance(value, str)
        and len(value) == _SHA256_LENGTH
        and set(value) <= _HEX_DIGITS
    )


@dataclass(frozen=True, slots=True, init=False)
class AnimationResource:
    """One controlled animation document referenced by animation stickers."""

    id: EntityId
    name: str
    semantic_media_target: LocalSemanticMediaTarget
    content_sha256: str
    width: int
    height: int
    frame_count: int
    frame_rate: FrameRate
    format: str

    def __init__(
        self,
        id: EntityId,
        name: str,
        semantic_media_target: LocalSemanticMediaTarget,
        content_sha256: str,
        width: int,
        height: int,
        frame_count: int,
        frame_rate: FrameRate,
        format: str = ANIMATION_FORMAT_LOTTIE_JSON,
    ) -> None:
        resource_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise _animation_error(
                "invalid_animation_resource",
                "Animation resource name must be a string",
                entity_id=resource_id,
                path="animation_resources.name",
                details={"value": repr(name)},
            )
        label = name.strip()
        if not label or len(label) > ANIMATION_NAME_MAX_LENGTH:
            raise _animation_error(
                "invalid_animation_resource",
                "Animation resource name must be a non-empty bounded label",
                entity_id=resource_id,
                path="animation_resources.name",
                details={"value": repr(name)},
            )
        if any(character < " " for character in label):
            raise _animation_error(
                "invalid_animation_resource",
                "Animation resource name must not contain control characters",
                entity_id=resource_id,
                path="animation_resources.name",
                details={"value": repr(name)},
            )
        if not isinstance(semantic_media_target, LocalSemanticMediaTarget):
            raise _animation_error(
                "invalid_animation_resource",
                "Animation resource target must be a LocalSemanticMediaTarget",
                entity_id=resource_id,
                path="animation_resources.semantic_media_target",
                details={
                    "value_type": type(semantic_media_target).__name__
                },
            )
        if not is_content_sha256(content_sha256):
            raise _animation_error(
                "invalid_animation_resource",
                "Animation resource content_sha256 must be a SHA-256 digest",
                entity_id=resource_id,
                path="animation_resources.content_sha256",
                details={"value": repr(content_sha256)},
            )
        resolved_width = _require_positive_int(
            width,
            field="animation_resources.width",
            maximum=ANIMATION_RESOURCE_MAX_DIMENSION,
        )
        resolved_height = _require_positive_int(
            height,
            field="animation_resources.height",
            maximum=ANIMATION_RESOURCE_MAX_DIMENSION,
        )
        resolved_frame_count = _require_positive_int(
            frame_count,
            field="animation_resources.frame_count",
            maximum=ANIMATION_RESOURCE_MAX_FRAME_COUNT,
        )
        if not isinstance(frame_rate, FrameRate):
            raise _animation_error(
                "invalid_animation_resource",
                "Animation resource frame_rate must be a FrameRate",
                entity_id=resource_id,
                path="animation_resources.frame_rate",
                details={"value_type": type(frame_rate).__name__},
            )
        rate = Fraction(frame_rate.numerator, frame_rate.denominator)
        if rate > ANIMATION_RESOURCE_MAX_FRAME_RATE:
            raise _animation_error(
                "invalid_animation_resource",
                "Animation resource frame rate is above the supported maximum",
                entity_id=resource_id,
                path="animation_resources.frame_rate",
                details={
                    "value": str(rate),
                    "maximum": ANIMATION_RESOURCE_MAX_FRAME_RATE,
                },
            )
        if format not in ANIMATION_FORMATS:
            raise _animation_error(
                "invalid_animation_resource",
                "Animation resource format is not supported",
                entity_id=resource_id,
                path="animation_resources.format",
                details={"value": repr(format)},
            )
        object.__setattr__(self, "id", resource_id)
        object.__setattr__(self, "name", label)
        object.__setattr__(
            self, "semantic_media_target", semantic_media_target
        )
        object.__setattr__(self, "content_sha256", content_sha256)
        object.__setattr__(self, "width", resolved_width)
        object.__setattr__(self, "height", resolved_height)
        object.__setattr__(self, "frame_count", resolved_frame_count)
        object.__setattr__(self, "frame_rate", frame_rate)
        object.__setattr__(self, "format", format)

    def with_name(self, name: str) -> "AnimationResource":
        return AnimationResource(
            self.id,
            name,
            self.semantic_media_target,
            self.content_sha256,
            self.width,
            self.height,
            self.frame_count,
            self.frame_rate,
            self.format,
        )


@dataclass(frozen=True, slots=True)
class AnimationPlayback:
    """Exact playback policy of one animation sticker.

    ``speed`` is an exact multiplier applied to the resource's own frame rate,
    ``loop`` is an object-level policy (never the renderer's autoplay), and
    ``source_start_frame`` is the first animation-local frame shown at the
    object start. All three are persistent, editable and bounded.
    """

    speed: Fraction = Fraction(1)
    loop: bool = True
    source_start_frame: int = 0

    def __post_init__(self) -> None:
        _require_fraction(
            self.speed,
            field="playback.speed",
            reason="invalid_graphics_animation",
            minimum=ANIMATION_PLAYBACK_SPEED_MIN,
            maximum=ANIMATION_PLAYBACK_SPEED_MAX,
        )
        if not isinstance(self.loop, bool):
            raise _animation_error(
                "invalid_graphics_animation",
                "playback.loop must be a boolean",
                path="playback.loop",
                details={"value": repr(self.loop)},
            )
        if (
            isinstance(self.source_start_frame, bool)
            or not isinstance(self.source_start_frame, int)
            or self.source_start_frame < 0
        ):
            raise _animation_error(
                "invalid_graphics_animation",
                "playback.source_start_frame must be a non-negative integer",
                path="playback.source_start_frame",
                details={"value": repr(self.source_start_frame)},
            )


@dataclass(frozen=True, slots=True, init=False)
class AnimationStickerObject:
    """One controlled animation sticker object of a Graphics Track."""

    id: EntityId
    timeline_range: TimeRange
    fade: object
    resource_id: EntityId
    playback: AnimationPlayback
    x_fraction: Fraction
    y_fraction: Fraction
    width_fraction: Fraction
    opacity: Fraction

    def __init__(
        self,
        id: EntityId,
        timeline_range: TimeRange,
        fade: object,
        resource_id: EntityId,
        playback: AnimationPlayback,
        x_fraction: Fraction,
        y_fraction: Fraction,
        width_fraction: Fraction,
        opacity: Fraction = Fraction(1),
    ) -> None:
        from ._graphics import GraphicsFade, _validate_object_common

        (
            resolved_id,
            resolved_range,
            resolved_fade,
            _unused,
        ) = _validate_object_common(
            object_id=id,
            timeline_range=timeline_range,
            fade=fade,
        )
        if not isinstance(fade, GraphicsFade):  # pragma: no cover - guarded
            raise _animation_error(
                "invalid_graphics_animation",
                "An animation sticker requires a GraphicsFade",
                entity_id=resolved_id,
            )
        resolved_resource_id = validate_entity_id(resource_id)
        if not isinstance(playback, AnimationPlayback):
            raise _animation_error(
                "invalid_graphics_animation",
                "An animation sticker requires an AnimationPlayback",
                entity_id=resolved_id,
                path="graphics.animation.playback",
                details={"value_type": type(playback).__name__},
            )
        for field, value in (
            ("x_fraction", x_fraction),
            ("y_fraction", y_fraction),
        ):
            _require_fraction(
                value,
                field=field,
                reason="invalid_graphics_animation",
                minimum=Fraction(0),
                maximum=Fraction(1),
            )
        _require_fraction(
            width_fraction,
            field="width_fraction",
            reason="invalid_graphics_animation",
            minimum=ANIMATION_STICKER_MIN_WIDTH_FRACTION,
            maximum=ANIMATION_STICKER_MAX_WIDTH_FRACTION,
        )
        _require_fraction(
            opacity,
            field="opacity",
            reason="invalid_graphics_animation",
            minimum=Fraction(0),
            maximum=Fraction(1),
        )
        object.__setattr__(self, "id", resolved_id)
        object.__setattr__(self, "timeline_range", resolved_range)
        object.__setattr__(self, "fade", resolved_fade)
        object.__setattr__(self, "resource_id", resolved_resource_id)
        object.__setattr__(self, "playback", playback)
        object.__setattr__(self, "x_fraction", x_fraction)
        object.__setattr__(self, "y_fraction", y_fraction)
        object.__setattr__(self, "width_fraction", width_fraction)
        object.__setattr__(self, "opacity", opacity)

    @property
    def kind(self):
        from ._graphics import GraphicsKind

        return GraphicsKind.ANIMATION_STICKER

    @property
    def duration(self) -> Time:
        return self.timeline_range.duration

    @property
    def text_blocks(self) -> tuple[tuple[str, object], ...]:
        return ()

    def with_timeline_range(
        self, timeline_range: TimeRange
    ) -> "AnimationStickerObject":
        return AnimationStickerObject(
            self.id,
            timeline_range,
            self.fade,
            self.resource_id,
            self.playback,
            self.x_fraction,
            self.y_fraction,
            self.width_fraction,
            self.opacity,
        )

    def with_identity(self, object_id: EntityId) -> "AnimationStickerObject":
        return AnimationStickerObject(
            object_id,
            self.timeline_range,
            self.fade,
            self.resource_id,
            self.playback,
            self.x_fraction,
            self.y_fraction,
            self.width_fraction,
            self.opacity,
        )

    def with_fade(self, fade: object) -> "AnimationStickerObject":
        return AnimationStickerObject(
            self.id,
            self.timeline_range,
            fade,
            self.resource_id,
            self.playback,
            self.x_fraction,
            self.y_fraction,
            self.width_fraction,
            self.opacity,
        )


def animation_source_frame(
    *,
    frame_count: int,
    frame_rate: FrameRate,
    playback: AnimationPlayback,
    timeline_range: TimeRange,
    at: Time,
) -> int | None:
    """Return the animation-local frame index shown at one program time.

    This is the single time-mapping policy (Contract §12.5): Preview and Export
    must both resolve the same program frame here instead of approximating
    speed, looping or clamping. ``None`` means the object is not active.

    The mapping is exact: ``source_start_frame + elapsed * frame_rate * speed``
    as a ``Fraction``, looped modulo ``frame_count`` (or clamped when
    ``loop`` is false) and finally floored, so fractional frame rates such as
    ``29.97`` never accumulate float error and neither consumer sees a
    fractional frame.
    """

    if (
        isinstance(frame_count, bool)
        or not isinstance(frame_count, int)
        or not (1 <= frame_count <= ANIMATION_RESOURCE_MAX_FRAME_COUNT)
    ):
        raise _animation_error(
            "invalid_graphics_animation",
            "frame_count is outside the controlled range",
            path="animation.frame_count",
            details={"value": repr(frame_count)},
        )
    if not isinstance(frame_rate, FrameRate):
        raise _animation_error(
            "invalid_graphics_animation",
            "frame_rate must be a FrameRate",
            path="animation.frame_rate",
        )
    if not isinstance(playback, AnimationPlayback):
        raise _animation_error(
            "invalid_graphics_animation",
            "playback must be an AnimationPlayback",
            path="animation.playback",
        )
    if not isinstance(timeline_range, TimeRange):
        raise _animation_error(
            "invalid_graphics_animation",
            "timeline_range must be a TimeRange",
            path="animation.timeline_range",
        )
    if not isinstance(at, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "at must be a Time",
            details={"value": repr(at)},
        )
    if not timeline_range.contains(at):
        return None
    elapsed = (at - timeline_range.start).to_fraction()
    position = (
        Fraction(playback.source_start_frame)
        + elapsed
        * Fraction(frame_rate.numerator, frame_rate.denominator)
        * playback.speed
    )
    frame = position.numerator // position.denominator
    if playback.loop:
        return frame % frame_count
    if frame < 0:
        return 0
    if frame > frame_count - 1:
        return frame_count - 1
    return frame


def validate_animation_resource_references(
    *,
    resources: tuple[AnimationResource, ...],
    sticker: AnimationStickerObject,
) -> AnimationResource:
    """Resolve the resource a sticker references or raise a typed Core error."""

    for resource in resources:
        if resource.id != sticker.resource_id:
            continue
        if sticker.playback.source_start_frame >= resource.frame_count:
            raise _animation_error(
                "invalid_graphics_animation",
                "Animation sticker source_start_frame is outside the resource",
                entity_id=sticker.id,
                path="graphics.animation.playback.source_start_frame",
                details={
                    "source_start_frame": sticker.playback.source_start_frame,
                    "frame_count": resource.frame_count,
                },
            )
        return resource
    raise _animation_error(
        "animation_resource_missing",
        "Animation sticker references an unknown animation resource",
        entity_id=sticker.id,
        path="graphics.animation.resource_id",
        details={"resource_id": sticker.resource_id},
        code=ErrorCode.ENTITY_NOT_FOUND,
    )
