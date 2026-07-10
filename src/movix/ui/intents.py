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


__all__ = [
    "MoveClipIntent",
    "TrimClipEndIntent",
    "TrimClipStartIntent",
]
