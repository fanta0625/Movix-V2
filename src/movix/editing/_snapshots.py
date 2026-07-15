from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, TypeAlias

from movix.core import (
    AVClipLink,
    ConformPolicy,
    EntityId,
    MediaClip,
    TextClip,
    TimeRange,
    TimelineItem,
)


@dataclass(frozen=True, slots=True)
class FrozenJSONList:
    items: tuple[FrozenJSONValue, ...]


@dataclass(frozen=True, slots=True)
class FrozenJSONDict:
    items: tuple[tuple[str, FrozenJSONValue], ...]


FrozenJSONValue: TypeAlias = (
    None | bool | int | float | str | FrozenJSONList | FrozenJSONDict
)


def freeze_json(value: object) -> FrozenJSONValue:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, list):
        return FrozenJSONList(tuple(freeze_json(item) for item in value))
    if isinstance(value, Mapping):
        source_items: list[tuple[str, object]] = []
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("JSON object keys must be strings")
            source_items.append((key, item))
        frozen_items = tuple(
            (key, freeze_json(item)) for key, item in sorted(source_items)
        )
        return FrozenJSONDict(frozen_items)
    raise TypeError("value must be JSON-compatible")


def thaw_json(value: FrozenJSONValue) -> object:
    if isinstance(value, FrozenJSONList):
        return [thaw_json(item) for item in value.items]
    if isinstance(value, FrozenJSONDict):
        return {key: thaw_json(item) for key, item in value.items}
    return value


@dataclass(frozen=True, slots=True)
class ClipSnapshot:
    clip_id: EntityId
    clip_type: Literal["media", "text"]
    name: str
    metadata: FrozenJSONDict
    timeline_range: TimeRange
    asset_id: EntityId | None = None
    stream_id: EntityId | None = None
    source_range: TimeRange | None = None
    conform: ConformPolicy | None = None
    text: str | None = None

    @classmethod
    def from_item(cls, item: TimelineItem) -> ClipSnapshot:
        metadata = freeze_json(dict(item.metadata))
        if not isinstance(metadata, FrozenJSONDict):
            raise AssertionError("TimelineItem metadata must be a JSON object")
        if isinstance(item, MediaClip):
            return cls(
                clip_id=item.id,
                clip_type="media",
                name=item.name,
                metadata=metadata,
                timeline_range=item.timeline_range,
                asset_id=item.asset_id,
                stream_id=item.stream_id,
                source_range=item.source_range,
                conform=item.conform,
            )
        if isinstance(item, TextClip):
            return cls(
                clip_id=item.id,
                clip_type="text",
                name=item.name,
                metadata=metadata,
                timeline_range=item.timeline_range,
                text=item.text,
            )
        raise AssertionError("TimelineItem must be a MediaClip or TextClip")

    def thaw_metadata(self) -> dict[str, object]:
        metadata = thaw_json(self.metadata)
        if not isinstance(metadata, dict):
            raise AssertionError("ClipSnapshot metadata must thaw to a JSON object")
        return metadata


@dataclass(frozen=True, slots=True)
class PlacedClipSnapshot:
    track_id: EntityId
    clip: ClipSnapshot


@dataclass(frozen=True, slots=True)
class AVClipLinkSnapshot:
    link_id: EntityId
    video_clip_id: EntityId
    audio_clip_id: EntityId

    @classmethod
    def from_link(cls, link: AVClipLink) -> AVClipLinkSnapshot:
        if not isinstance(link, AVClipLink):
            raise TypeError("link must be an AVClipLink")
        return cls(
            link_id=link.id,
            video_clip_id=link.video_clip_id,
            audio_clip_id=link.audio_clip_id,
        )


@dataclass(frozen=True, slots=True)
class LinkedAVSnapshot:
    link: AVClipLinkSnapshot
    video: PlacedClipSnapshot
    audio: PlacedClipSnapshot

    def __post_init__(self) -> None:
        if self.link.video_clip_id != self.video.clip.clip_id:
            raise ValueError("LinkedAVSnapshot video Clip does not match its link")
        if self.link.audio_clip_id != self.audio.clip.clip_id:
            raise ValueError("LinkedAVSnapshot audio Clip does not match its link")


__all__ = [
    "AVClipLinkSnapshot",
    "ClipSnapshot",
    "FrozenJSONDict",
    "FrozenJSONList",
    "FrozenJSONValue",
    "LinkedAVSnapshot",
    "PlacedClipSnapshot",
    "freeze_json",
    "thaw_json",
]
