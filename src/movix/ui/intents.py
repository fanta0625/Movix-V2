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
    "SplitClipIntent",
    "TrimClipEndIntent",
    "TrimClipStartIntent",
]
