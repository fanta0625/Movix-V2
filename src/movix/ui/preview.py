from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import (
    ContainerStreamBinding,
    EntityId,
    LocalSemanticMediaTarget,
    Time,
    VideoDisplayTransform,
    VideoTimeResolution,
)


class PreviewStatus(str, Enum):
    LOADING = "loading"
    FRAME = "frame"
    GAP = "gap"
    OUTSIDE = "outside"
    ERROR = "error"
    CLOSED = "closed"


class PreviewErrorKind(str, Enum):
    CORE = "core"
    MEDIA = "media"


@dataclass(frozen=True, slots=True)
class PreviewRequest:
    generation: int
    timeline_id: EntityId
    timeline_time: Time
    track_id: EntityId
    clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    media_target: LocalSemanticMediaTarget
    source_time: Time
    sample_time: Time
    source_frame: int | None
    binding: ContainerStreamBinding | None
    display_transform: VideoDisplayTransform


@dataclass(frozen=True, slots=True)
class PreviewFrame:
    generation: int
    clip_id: EntityId
    label: str


@dataclass(frozen=True, slots=True)
class PreviewError:
    generation: int
    kind: PreviewErrorKind
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class PreviewState:
    generation: int
    playhead: Time
    is_playing: bool
    status: PreviewStatus
    resolution: VideoTimeResolution | None
    request: PreviewRequest | None
    frame: PreviewFrame | None
    error: PreviewError | None


__all__ = [
    "PreviewError",
    "PreviewErrorKind",
    "PreviewFrame",
    "PreviewRequest",
    "PreviewState",
    "PreviewStatus",
]
