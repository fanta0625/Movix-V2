from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import (
    ContainerStreamBinding,
    EntityId,
    LocalSemanticMediaTarget,
    Time,
    VideoDisplayTransform,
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
    source_revision: int
    window_sample: object

    def __post_init__(self) -> None:
        if (
            isinstance(self.source_revision, bool)
            or not isinstance(self.source_revision, int)
            or self.source_revision < 0
        ):
            raise ValueError(
                "source_revision must be a non-bool non-negative integer"
            )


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
