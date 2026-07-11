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
class DeleteClipIntent:
    clip_id: EntityId


@dataclass(frozen=True, slots=True)
class SplitClipIntent:
    clip_id: EntityId
    at: Time


__all__ = [
    "DeleteClipIntent",
    "MoveClipIntent",
    "SplitClipIntent",
    "TrimClipEndIntent",
    "TrimClipStartIntent",
]
