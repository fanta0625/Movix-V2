from __future__ import annotations

from dataclasses import dataclass, field
from os import PathLike
from typing import TYPE_CHECKING, Sequence, TypeAlias
from uuid import uuid4

from ._types import EntityId, JSONValue, Metadata
from ._validation import (
    metadata_snapshot,
    validate_entity_id,
    validate_entity_time_range,
    validate_metadata,
    validate_optional_duration,
)
from .enums import ConformPolicy, StreamKind, TrackKind
from .errors import CoreError, ErrorCode
from .time import FrameRate, Time, TimeRange

if TYPE_CHECKING:
    from .editor import TimelineEditor


@dataclass(frozen=True, slots=True, init=False)
class VideoStream:
    id: EntityId
    duration: Time | None
    frame_rate: FrameRate | None
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        duration: Time | None = None,
        frame_rate: FrameRate | None = None,
        metadata: Metadata | None = None,
    ) -> None:
        stream_id = validate_entity_id(id)
        validated_duration = validate_optional_duration(duration)
        if frame_rate is not None and not isinstance(frame_rate, FrameRate):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Video stream frame_rate must be a FrameRate",
                entity_id=stream_id,
                details={"frame_rate": repr(frame_rate)},
            )
        object.__setattr__(self, "id", stream_id)
        object.__setattr__(self, "duration", validated_duration)
        object.__setattr__(self, "frame_rate", frame_rate)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def kind(self) -> StreamKind:
        return StreamKind.VIDEO

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)


@dataclass(frozen=True, slots=True, init=False)
class AudioStream:
    id: EntityId
    duration: Time | None
    sample_rate: int | None
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        duration: Time | None = None,
        sample_rate: int | None = None,
        metadata: Metadata | None = None,
    ) -> None:
        stream_id = validate_entity_id(id)
        validated_duration = validate_optional_duration(duration)
        if sample_rate is not None and (
            isinstance(sample_rate, bool)
            or not isinstance(sample_rate, int)
            or sample_rate <= 0
        ):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Audio stream sample_rate must be a positive integer",
                entity_id=stream_id,
                details={"sample_rate": repr(sample_rate)},
            )
        object.__setattr__(self, "id", stream_id)
        object.__setattr__(self, "duration", validated_duration)
        object.__setattr__(self, "sample_rate", sample_rate)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def kind(self) -> StreamKind:
        return StreamKind.AUDIO

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)


AssetStream: TypeAlias = VideoStream | AudioStream


@dataclass(frozen=True, slots=True, init=False)
class Asset:
    id: EntityId
    name: str
    uri: str
    streams: tuple[AssetStream, ...]
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        uri: str,
        streams: Sequence[AssetStream],
        metadata: Metadata | None = None,
    ) -> None:
        asset_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "Asset name must be a string",
                entity_id=asset_id,
                details={"name": repr(name)},
            )
        if not isinstance(uri, str) or not uri.strip():
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "Asset uri must be a non-empty string",
                entity_id=asset_id,
                details={"uri": repr(uri)},
            )

        try:
            stream_values = tuple(streams)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "Asset streams must be a sequence",
                entity_id=asset_id,
            ) from error
        if not stream_values:
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "Asset must contain at least one stream",
                entity_id=asset_id,
            )

        stream_ids: set[EntityId] = set()
        for index, stream in enumerate(stream_values):
            if not isinstance(stream, (VideoStream, AudioStream)):
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Asset streams must contain only VideoStream or AudioStream",
                    entity_id=asset_id,
                    path=f"assets.{asset_id}.streams[{index}]",
                    details={"value_type": type(stream).__name__},
                )
            if stream.id in stream_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Asset stream IDs must be unique",
                    entity_id=stream.id,
                    path=f"assets.{asset_id}.streams.{stream.id}",
                )
            stream_ids.add(stream.id)

        object.__setattr__(self, "id", asset_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "uri", uri)
        object.__setattr__(self, "streams", stream_values)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)

    def get_stream(self, stream_id: EntityId) -> AssetStream:
        requested_id = validate_entity_id(stream_id)
        for stream in self.streams:
            if stream.id == requested_id:
                return stream
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Asset stream was not found",
            entity_id=requested_id,
            path=f"assets.{self.id}.streams.{requested_id}",
            details={"entity_type": "asset_stream"},
        )


@dataclass(frozen=True, slots=True, init=False)
class MediaClip:
    id: EntityId
    name: str
    asset_id: EntityId
    stream_id: EntityId
    source_range: TimeRange
    timeline_range: TimeRange
    conform: ConformPolicy
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        asset_id: EntityId,
        stream_id: EntityId,
        source_range: TimeRange,
        timeline_range: TimeRange,
        conform: ConformPolicy,
        metadata: Metadata | None = None,
    ) -> None:
        clip_id = validate_entity_id(id)
        resolved_asset_id = validate_entity_id(asset_id)
        resolved_stream_id = validate_entity_id(stream_id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "MediaClip name must be a string",
                entity_id=clip_id,
                details={"name": repr(name)},
            )
        source = validate_entity_time_range(
            source_range,
            field="source_range",
            entity_id=clip_id,
        )
        timeline = validate_entity_time_range(
            timeline_range,
            field="timeline_range",
            entity_id=clip_id,
        )
        if source.duration != timeline.duration:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "MediaClip source and timeline durations must be equal",
                entity_id=clip_id,
                details={
                    "source_duration": repr(source.duration),
                    "timeline_duration": repr(timeline.duration),
                },
            )
        if not isinstance(conform, ConformPolicy):
            raise CoreError(
                ErrorCode.UNSUPPORTED_CONFORM,
                "MediaClip conform must be a ConformPolicy",
                entity_id=clip_id,
                details={"conform": repr(conform)},
            )

        object.__setattr__(self, "id", clip_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "asset_id", resolved_asset_id)
        object.__setattr__(self, "stream_id", resolved_stream_id)
        object.__setattr__(self, "source_range", source)
        object.__setattr__(self, "timeline_range", timeline)
        object.__setattr__(self, "conform", conform)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)


@dataclass(frozen=True, slots=True, init=False)
class TextClip:
    id: EntityId
    name: str
    text: str
    timeline_range: TimeRange
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        text: str,
        timeline_range: TimeRange,
        metadata: Metadata | None = None,
    ) -> None:
        clip_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "TextClip name must be a string",
                entity_id=clip_id,
                details={"name": repr(name)},
            )
        if not isinstance(text, str):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "TextClip text must be a string",
                entity_id=clip_id,
                details={"text": repr(text)},
            )
        timeline = validate_entity_time_range(
            timeline_range,
            field="timeline_range",
            entity_id=clip_id,
        )

        object.__setattr__(self, "id", clip_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "timeline_range", timeline)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)


TimelineItem: TypeAlias = MediaClip | TextClip


@dataclass(frozen=True, slots=True, init=False)
class Track:
    id: EntityId
    name: str
    kind: TrackKind
    items: tuple[TimelineItem, ...]
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        kind: TrackKind,
        items: Sequence[TimelineItem] = (),
        metadata: Metadata | None = None,
    ) -> None:
        track_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track name must be a string",
                entity_id=track_id,
                details={"name": repr(name)},
            )
        if not isinstance(kind, TrackKind):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track kind must be a TrackKind",
                entity_id=track_id,
                details={"kind": repr(kind)},
            )
        try:
            item_values = tuple(items)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track items must be a sequence",
                entity_id=track_id,
            ) from error

        item_ids: set[EntityId] = set()
        for index, item in enumerate(item_values):
            if not isinstance(item, (MediaClip, TextClip)):
                raise CoreError(
                    ErrorCode.INVALID_TRACK,
                    "Track items must be MediaClip or TextClip values",
                    entity_id=track_id,
                    path=f"tracks.{track_id}.items[{index}]",
                )
            validate_entity_id(item.id)
            if item.id in item_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "TimelineItem IDs must be unique within a Track",
                    entity_id=item.id,
                    path=f"tracks.{track_id}.items.{item.id}",
                )
            item_ids.add(item.id)
            if kind == TrackKind.SUBTITLE and not isinstance(item, TextClip):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Subtitle Track only accepts TextClip",
                    entity_id=item.id,
                    path=f"tracks.{track_id}.items.{item.id}",
                )
            if kind != TrackKind.SUBTITLE and not isinstance(item, MediaClip):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Video and audio Tracks only accept MediaClip",
                    entity_id=item.id,
                    path=f"tracks.{track_id}.items.{item.id}",
                )

        sorted_items = tuple(
            sorted(
                item_values,
                key=lambda item: (item.timeline_range.start.to_fraction(), item.id),
            )
        )
        for previous, current in zip(sorted_items, sorted_items[1:]):
            if previous.timeline_range.overlaps(current.timeline_range):
                raise CoreError(
                    ErrorCode.CLIP_OVERLAP,
                    "TimelineItems cannot overlap within a Track",
                    entity_id=current.id,
                    path=f"tracks.{track_id}.items.{current.id}",
                    details={"conflicting_item_id": previous.id},
                )

        object.__setattr__(self, "id", track_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "items", sorted_items)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)


@dataclass(frozen=True, slots=True, init=False)
class Timeline:
    id: EntityId
    name: str
    edit_rate: FrameRate
    tracks: tuple[Track, ...]
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        edit_rate: FrameRate,
        tracks: Sequence[Track] = (),
        metadata: Metadata | None = None,
    ) -> None:
        timeline_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Timeline name must be a string",
                entity_id=timeline_id,
                details={"name": repr(name)},
            )
        if not isinstance(edit_rate, FrameRate):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Timeline edit_rate must be a FrameRate",
                entity_id=timeline_id,
                details={"edit_rate": repr(edit_rate)},
            )
        try:
            track_values = tuple(tracks)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Timeline tracks must be a sequence",
                entity_id=timeline_id,
            ) from error

        track_ids: set[EntityId] = set()
        item_ids: set[EntityId] = set()
        for index, track in enumerate(track_values):
            if not isinstance(track, Track):
                raise CoreError(
                    ErrorCode.INVALID_TIMELINE,
                    "Timeline tracks must contain Track values",
                    entity_id=timeline_id,
                    path=f"timelines.{timeline_id}.tracks[{index}]",
                )
            validate_entity_id(track.id)
            if track.id in track_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Track IDs must be unique within a Timeline",
                    entity_id=track.id,
                    path=f"timelines.{timeline_id}.tracks.{track.id}",
                )
            track_ids.add(track.id)
            for item in track.items:
                validate_entity_id(item.id)
                if item.id in item_ids:
                    raise CoreError(
                        ErrorCode.DUPLICATE_ID,
                        "TimelineItem IDs must be unique within a Timeline",
                        entity_id=item.id,
                        path=f"timelines.{timeline_id}.items.{item.id}",
                    )
                item_ids.add(item.id)

        object.__setattr__(self, "id", timeline_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "edit_rate", edit_rate)
        object.__setattr__(self, "tracks", track_values)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)

    @property
    def duration(self) -> Time:
        duration = Time.zero()
        for track in self.tracks:
            for item in track.items:
                if item.timeline_range.end > duration:
                    duration = item.timeline_range.end
        return duration

    def get_track(self, track_id: EntityId) -> Track:
        requested_id = validate_entity_id(track_id)
        for track in self.tracks:
            if track.id == requested_id:
                return track
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline track was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.tracks.{requested_id}",
            details={"entity_type": "track"},
        )

    def get_item(self, item_id: EntityId) -> TimelineItem:
        requested_id = validate_entity_id(item_id)
        for track in self.tracks:
            for item in track.items:
                if item.id == requested_id:
                    return item
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline item was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.items.{requested_id}",
            details={"entity_type": "timeline_item"},
        )


class Project:
    def __init__(
        self,
        *,
        id: EntityId,
        name: str,
        metadata: Metadata | None = None,
    ) -> None:
        project_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "Project name must be a string",
                entity_id=project_id,
                details={"name": repr(name)},
            )
        self._id = project_id
        self._name = name
        self._assets: tuple[Asset, ...] = ()
        self._timelines: tuple[Timeline, ...] = ()
        self._main_timeline_id: EntityId | None = None
        self._metadata = validate_metadata(metadata)

    @property
    def id(self) -> EntityId:
        return self._id

    @property
    def name(self) -> str:
        return self._name

    @property
    def assets(self) -> tuple[Asset, ...]:
        return self._assets

    @property
    def timelines(self) -> tuple[Timeline, ...]:
        return self._timelines

    @property
    def main_timeline_id(self) -> EntityId | None:
        return self._main_timeline_id

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)

    @classmethod
    def create(
        cls,
        *,
        name: str,
        project_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> Project:
        resolved_id = str(uuid4()) if project_id is None else project_id
        return cls(id=resolved_id, name=name, metadata=metadata)

    def add_asset(
        self,
        *,
        name: str,
        uri: str,
        streams: Sequence[AssetStream],
        asset_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> Asset:
        resolved_id = str(uuid4()) if asset_id is None else validate_entity_id(asset_id)
        if any(asset.id == resolved_id for asset in self._assets):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Asset ID already exists in Project",
                entity_id=resolved_id,
                path=f"assets.{resolved_id}",
            )
        asset = Asset(
            id=resolved_id,
            name=name,
            uri=uri,
            streams=streams,
            metadata=metadata,
        )
        self._assets = (*self._assets, asset)
        return asset

    def remove_asset(self, asset_id: EntityId) -> Asset:
        asset = self.get_asset(asset_id)
        for timeline in self._timelines:
            for track in timeline.tracks:
                for item in track.items:
                    if isinstance(item, MediaClip) and item.asset_id == asset.id:
                        raise CoreError(
                            ErrorCode.ENTITY_IN_USE,
                            "Asset is referenced by a MediaClip",
                            entity_id=asset.id,
                            path=f"timelines.{timeline.id}.items.{item.id}",
                            details={"clip_id": item.id},
                        )
        self._assets = tuple(value for value in self._assets if value.id != asset.id)
        return asset

    def create_timeline(
        self,
        *,
        name: str,
        edit_rate: FrameRate,
        timeline_id: EntityId | None = None,
        metadata: Metadata | None = None,
    ) -> Timeline:
        resolved_id = (
            str(uuid4()) if timeline_id is None else validate_entity_id(timeline_id)
        )
        if any(timeline.id == resolved_id for timeline in self._timelines):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Timeline ID already exists in Project",
                entity_id=resolved_id,
                path=f"timelines.{resolved_id}",
            )
        timeline = Timeline(
            id=resolved_id,
            name=name,
            edit_rate=edit_rate,
            metadata=metadata,
        )
        self._timelines = (*self._timelines, timeline)
        return timeline

    def remove_timeline(self, timeline_id: EntityId) -> Timeline:
        timeline = self.get_timeline(timeline_id)
        if timeline.id == self._main_timeline_id:
            raise CoreError(
                ErrorCode.ENTITY_IN_USE,
                "Main Timeline cannot be removed directly",
                entity_id=timeline.id,
                path="main_timeline_id",
            )
        self._timelines = tuple(
            value for value in self._timelines if value.id != timeline.id
        )
        return timeline

    def set_main_timeline(self, timeline_id: EntityId | None) -> None:
        if timeline_id is None:
            self._main_timeline_id = None
            return
        timeline = self.get_timeline(timeline_id)
        self._main_timeline_id = timeline.id

    def get_asset(self, asset_id: EntityId) -> Asset:
        requested_id = validate_entity_id(asset_id)
        for asset in self._assets:
            if asset.id == requested_id:
                return asset
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Project asset was not found",
            entity_id=requested_id,
            path=f"assets.{requested_id}",
            details={"entity_type": "asset"},
        )

    def get_timeline(self, timeline_id: EntityId) -> Timeline:
        requested_id = validate_entity_id(timeline_id)
        for timeline in self._timelines:
            if timeline.id == requested_id:
                return timeline
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Project timeline was not found",
            entity_id=requested_id,
            path=f"timelines.{requested_id}",
            details={"entity_type": "timeline"},
        )

    def edit_timeline(self, timeline_id: EntityId) -> TimelineEditor:
        from .editor import TimelineEditor

        return TimelineEditor(self, timeline_id)

    def to_dict(self) -> dict[str, JSONValue]:
        from ._project_json import project_to_dict

        return project_to_dict(self)

    @classmethod
    def from_dict(cls, data: object) -> Project:
        from ._project_json import project_from_dict

        return project_from_dict(data)

    def save_json(self, path: str | PathLike[str]) -> None:
        from ._project_json import save_project_json

        save_project_json(self, path)

    @classmethod
    def load_json(cls, path: str | PathLike[str]) -> Project:
        from ._project_json import load_project_json

        return load_project_json(path)

    def validate(self) -> None:
        asset_ids: set[EntityId] = set()
        for asset in self._assets:
            if asset.id in asset_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Asset ID is duplicated in Project",
                    entity_id=asset.id,
                    path=f"assets.{asset.id}",
                )
            asset_ids.add(asset.id)

        timeline_ids: set[EntityId] = set()
        for timeline in self._timelines:
            if timeline.id in timeline_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Timeline ID is duplicated in Project",
                    entity_id=timeline.id,
                    path=f"timelines.{timeline.id}",
                )
            timeline_ids.add(timeline.id)
            for track in timeline.tracks:
                for item in track.items:
                    if isinstance(item, MediaClip):
                        asset = self.get_asset(item.asset_id)
                        asset.get_stream(item.stream_id)

        if (
            self._main_timeline_id is not None
            and self._main_timeline_id not in timeline_ids
        ):
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Main Timeline does not exist in Project",
                entity_id=self._main_timeline_id,
                path="main_timeline_id",
            )

    def _replace_timeline(self, timeline: Timeline) -> None:
        if not isinstance(timeline, Timeline):
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Replacement value must be a Timeline",
            )
        for index, current in enumerate(self._timelines):
            if current.id == timeline.id:
                values = list(self._timelines)
                values[index] = timeline
                self._timelines = tuple(values)
                return
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Project timeline was not found",
            entity_id=timeline.id,
            path=f"timelines.{timeline.id}",
        )
