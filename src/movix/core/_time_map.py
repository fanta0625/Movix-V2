"""Clip-owned program/source time mapping for constant speed and freeze.

Owner: ``movix.core``. This module owns the single value model behind
[Timeline Requirements](../../../docs/product/TIMELINE_EDITING_REQUIREMENTS_V0_1.md)
``TE-UC-001``/``TE-UC-002`` and the persistent representation documented by
[Project JSON v0.13](../../../docs/formats/PROJECT_JSON_V0_13.md):

* :class:`ClipConstantSpeed` - positive constant playback speed. The program
  duration of every Element is ``source_duration / speed`` and the source
  position advances ``speed`` seconds per program second.
* :class:`ClipFreeze` - the Clip holds one exact source frame for its whole
  program duration. The held frame is the Video Element's ``source_range.start``
  and ``source_range.duration`` is exactly one source frame, so the持久 source
  identity stays interpretable.

``None`` keeps the identity mapping (``program == source``), which is the only
representation of 1x. There is no negative speed, no speed curve and no second
mapping owner: every consumer (Core editing, Program evaluation, media
sampling, Preview and Export) calls the helpers here.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .errors import CoreError, ErrorCode
from .time import FrameRate, Time

__all__ = (
    "MAX_CLIP_SPEED",
    "MIN_CLIP_SPEED",
    "ClipConstantSpeed",
    "ClipFreeze",
    "ClipTimeMap",
    "clip_played_source_duration",
    "clip_program_duration",
    "clip_retained_tail",
    "clip_source_offset",
    "clip_speed",
    "floor_to_edit_frames",
)

MIN_CLIP_SPEED = Fraction(1, 10)
MAX_CLIP_SPEED = Fraction(16)

_ZERO = Time.zero()


def _invalid_speed(speed: object, *, entity_id: str | None = None) -> CoreError:
    return CoreError(
        ErrorCode.INVALID_CLIP_SPEED,
        "Clip speed must be an exact Fraction within the supported range",
        entity_id=entity_id,
        path="clips.time_map.speed",
        details={
            "speed": repr(speed),
            "min_speed": str(MIN_CLIP_SPEED),
            "max_speed": str(MAX_CLIP_SPEED),
        },
    )


def _require_speed(speed: object) -> Fraction:
    if not isinstance(speed, Fraction) or isinstance(speed, bool):
        raise _invalid_speed(speed)
    if speed < MIN_CLIP_SPEED or speed > MAX_CLIP_SPEED:
        raise _invalid_speed(speed)
    return speed


@dataclass(frozen=True, slots=True, init=False)
class ClipConstantSpeed:
    """Positive constant playback speed owned by one Clip.

    ``speed`` is an exact :class:`Fraction`; the supported range is
    ``[1/10, 16]``. ``1/1`` is accepted here so a decoded document cannot create
    a second meaning for identity: :func:`clip_speed` normalizes it, and the
    editing entry points store ``None`` for 1x.
    """

    speed: Fraction

    def __init__(self, speed: Fraction) -> None:
        object.__setattr__(self, "speed", _require_speed(speed))

    @property
    def is_identity(self) -> bool:
        return self.speed == 1


@dataclass(frozen=True, slots=True)
class ClipFreeze:
    """Hold one exact source frame for the Clip's whole program duration."""

    @property
    def is_identity(self) -> bool:
        return False


ClipTimeMap = ClipConstantSpeed | ClipFreeze


def clip_speed(time_map: ClipTimeMap | None) -> Fraction:
    """Return the effective source-to-program rate factor.

    The identity mapping and a freeze both report ``0`` semantics that cannot be
    used as a multiplier, so callers that need a multiplier use
    :func:`clip_program_duration` instead.
    """

    if time_map is None or isinstance(time_map, ClipFreeze):
        return Fraction(1)
    return time_map.speed


def clip_source_offset(time_map: ClipTimeMap | None, offset: Time) -> Time:
    """Map a Clip-local program offset to its stream-local source offset."""

    if not isinstance(offset, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Clip local offset must be a Time",
            details={"offset": repr(offset)},
        )
    if time_map is None:
        return offset
    if isinstance(time_map, ClipFreeze):
        return _ZERO
    return Time.seconds(offset.to_fraction() * time_map.speed)


def clip_program_duration(
    time_map: ClipTimeMap | None,
    source_duration: Time,
    *,
    entity_id: str | None = None,
) -> Time:
    """Map a source window duration to the program duration it occupies.

    A freeze holds a one-source-frame window for an arbitrary program duration,
    so its program duration is not derivable from the source window; callers
    that own a freeze keep the Clip program duration and never call this.
    """

    if not isinstance(source_duration, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Source duration must be a Time",
            details={"source_duration": repr(source_duration)},
        )
    if time_map is None:
        return source_duration
    if isinstance(time_map, ClipFreeze):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "A freeze Clip has no source-to-program duration mapping",
            entity_id=entity_id,
            details={"reason": "clip_freeze_has_no_source_duration"},
        )
    if source_duration <= _ZERO:
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "Source duration must be positive",
            entity_id=entity_id,
            details={"source_duration": repr(source_duration)},
        )
    return Time.seconds(source_duration.to_fraction() / time_map.speed)


def clip_played_source_duration(
    time_map: ClipTimeMap | None,
    program_duration: Time,
    *,
    entity_id: str | None = None,
) -> Time:
    """Return the source time an Element's program window actually plays.

    This is the *played* extent, not the retained source window: a constant
    speed keeps the whole source window (including any tail material) while the
    program window only consumes ``program_duration * speed`` of it. Identity
    plays exactly the program window; a freeze plays its single held frame and
    therefore has no played-extent mapping.
    """

    if not isinstance(program_duration, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Program duration must be a Time",
            details={"program_duration": repr(program_duration)},
        )
    if time_map is None:
        return program_duration
    if isinstance(time_map, ClipFreeze):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "A freeze Clip has no played source extent",
            entity_id=entity_id,
            details={"reason": "clip_freeze_has_no_played_extent"},
        )
    return Time.seconds(program_duration.to_fraction() * time_map.speed)


def clip_retained_tail(
    time_map: ClipTimeMap | None,
    *,
    program_duration: Time,
    source_duration: Time,
    entity_id: str | None = None,
) -> Time:
    """Return the retained (unplayed) tail of one Element's source window.

    The tail is the source material the Clip keeps but does not play at the
    current speed. It is what makes a non-divisible speed round trip exact: the
    window is never rewritten, so returning to 1x plays it again.
    """

    if isinstance(time_map, ClipFreeze):
        return Time.zero()
    played = clip_played_source_duration(
        time_map, program_duration, entity_id=entity_id
    )
    if source_duration < played:
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "Source window is shorter than the played program window",
            entity_id=entity_id,
            details={
                "source_duration": repr(source_duration),
                "played_duration": repr(played),
            },
        )
    return source_duration - played


def floor_to_edit_frames(duration: Time, rate: FrameRate) -> Time:
    """Round ``duration`` down to a whole edit frame.

    Speed changes never truncate the source window, so the program duration is
    the largest whole edit frame count that still fits inside the mapped window.
    The remainder of at most one mapped edit frame is therefore never played,
    and returning to 1x restores the untouched source window exactly.
    """

    if not isinstance(duration, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "duration must be a Time",
            details={"duration": repr(duration)},
        )
    if not isinstance(rate, FrameRate):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "rate must be a FrameRate",
            details={"rate": repr(rate)},
        )
    frames = duration.to_fraction() * Fraction(rate.numerator, rate.denominator)
    whole = frames.numerator // frames.denominator
    if whole <= 0:
        raise CoreError(
            ErrorCode.INVALID_TIME_RANGE,
            "Mapped program duration is shorter than one edit frame",
            details={"duration": repr(duration), "rate": repr(rate)},
        )
    return Time.frames(whole, rate)
