from __future__ import annotations

from dataclasses import dataclass

from movix.core import EntityId, Time


@dataclass(frozen=True, slots=True)
class MoveClipIntent:
    clip_id: EntityId
    new_start: Time
    target_track_id: EntityId | None = None


@dataclass(frozen=True, slots=True)
class TrimClipStartIntent:
    clip_id: EntityId
    new_start: Time


@dataclass(frozen=True, slots=True)
class TrimClipEndIntent:
    clip_id: EntityId
    new_end: Time


@dataclass(frozen=True, slots=True)
class MoveMarkerIntent:
    """One Qt-produced proposal to move a Sequence point marker."""

    marker_id: EntityId
    new_time: Time

    def __post_init__(self) -> None:
        if not isinstance(self.marker_id, str) or not self.marker_id.strip():
            raise ValueError("marker_id must be a non-empty EntityId")
        if not isinstance(self.new_time, Time):
            raise TypeError("new_time must be a Time")
        if self.new_time < Time.zero():
            raise ValueError("new_time must be non-negative")


@dataclass(frozen=True, slots=True)
class RippleTrimClipStartIntent:
    """User proposal to ripple-trim a Clip's start edge."""

    clip_id: EntityId
    new_start: Time


@dataclass(frozen=True, slots=True)
class RippleTrimClipEndIntent:
    """User proposal to ripple-trim a Clip's end edge."""

    clip_id: EntityId
    new_end: Time


@dataclass(frozen=True, slots=True)
class RollTrimIntent:
    """User proposal to roll-trim the cut point between two adjacent Clips.

    *clip_id* is the primary (left) Clip.  *delta* is the change to apply to
    the left Clip's end (positive = extend left / trim right).
    """

    clip_id: EntityId
    delta: Time


@dataclass(frozen=True, slots=True)
class SlipClipIntent:
    """User proposal to shift a Clip's source window without moving it.

    *delta* is the source-time change applied to the Clip's source in/out
    points; the Timeline range and duration stay unchanged.
    """

    clip_id: EntityId
    delta: Time


@dataclass(frozen=True, slots=True)
class SlideClipIntent:
    """User proposal to move a Clip and adjust both adjacent Clips.

    *delta* is the change to the card's Timeline start; the adjacent left and
    right Clips absorb the movement at the shared seams.
    """

    clip_id: EntityId
    delta: Time


@dataclass(frozen=True, slots=True)
class DeleteClipIntent:
    clip_id: EntityId


@dataclass(frozen=True, slots=True)
class SplitClipIntent:
    clip_id: EntityId
    at: Time


__all__ = [
    "DeleteClipIntent",
    "MoveClipIntent",
    "MoveMarkerIntent",
    "RippleTrimClipEndIntent",
    "RippleTrimClipStartIntent",
    "RollTrimIntent",
    "SlideClipIntent",
    "SlipClipIntent",
    "SplitClipIntent",
    "TrimClipEndIntent",
    "TrimClipStartIntent",
]
