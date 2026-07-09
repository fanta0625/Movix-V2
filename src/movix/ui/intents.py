from __future__ import annotations

from dataclasses import dataclass

from movix.core import EntityId, Time


@dataclass(frozen=True, slots=True)
class MoveClipIntent:
    clip_id: EntityId
    new_start: Time
    target_track_id: EntityId | None = None


__all__ = [
    "MoveClipIntent",
]
