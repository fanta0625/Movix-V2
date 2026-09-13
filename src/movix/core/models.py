from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Sequence, TypeAlias
from uuid import uuid4

from ._types import EntityId, JSONValue, Metadata
from ._media_target import (
    LocalSemanticMediaTarget,
    SemanticMediaTarget,
)
from ._validation import (
    metadata_snapshot,
    validate_entity_id,
    validate_entity_time_range,
    validate_metadata,
    validate_optional_duration,
)
from .enums import ConformPolicy, StreamKind, TrackKind, VideoFrameRateMode
from .errors import CoreError, ErrorCode
from .time import FrameRate, Time, TimeRange

if TYPE_CHECKING:
    from .editor import TimelineEditor
    from ._expected_media_baseline import ExpectedMediaBaseline


@dataclass(frozen=True, slots=True)
class ContainerStreamBinding:
    container_stream_index: int
    kind: StreamKind
    format_stream_id: int | None = None

    def __post_init__(self) -> None:
        if (
            isinstance(self.container_stream_index, bool)
            or not isinstance(self.container_stream_index, int)
            or self.container_stream_index < 0
        ):
            raise CoreError(
                ErrorCode.INVALID_STREAM_BINDING,
                "Container stream index must be a non-negative integer",
                details={
                    "container_stream_index": repr(self.container_stream_index)
                },
            )
        if not isinstance(self.kind, StreamKind):
            raise CoreError(
                ErrorCode.INVALID_STREAM_BINDING,
                "Container stream binding kind must be a StreamKind",
                details={"kind": repr(self.kind)},
            )
        if self.format_stream_id is not None and (
            isinstance(self.format_stream_id, bool)
            or not isinstance(self.format_stream_id, int)
        ):
            raise CoreError(
                ErrorCode.INVALID_STREAM_BINDING,
                "Container format stream ID must be an integer or None",
                details={"format_stream_id": repr(self.format_stream_id)},
            )


@dataclass(frozen=True, slots=True)
class VideoDisplayTransform:
    rotation_degrees_cw: int = 0
    mirrored_horizontally: bool = False

    def __post_init__(self) -> None:
        if (
            isinstance(self.rotation_degrees_cw, bool)
            or not isinstance(self.rotation_degrees_cw, int)
            or self.rotation_degrees_cw not in (0, 90, 180, 270)
        ):
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Video rotation must be one of 0, 90, 180, or 270 degrees",
                details={"rotation_degrees_cw": repr(self.rotation_degrees_cw)},
            )
        if not isinstance(self.mirrored_horizontally, bool):
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Video horizontal mirror flag must be a boolean",
                details={
                    "mirrored_horizontally": repr(self.mirrored_horizontally)
                },
            )


_IDENTITY_VIDEO_DISPLAY_TRANSFORM = VideoDisplayTransform()


@dataclass(frozen=True, slots=True, init=False)
class VideoStream:
    id: EntityId
    duration: Time | None
    presentation_offset: Time
    frame_rate: FrameRate | None
    frame_rate_mode: VideoFrameRateMode
    display_transform: VideoDisplayTransform
    binding: ContainerStreamBinding | None
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        duration: Time | None = None,
        frame_rate: FrameRate | None = None,
        metadata: Metadata | None = None,
        *,
        presentation_offset: Time = Time.zero(),
        frame_rate_mode: VideoFrameRateMode | None = None,
        display_transform: VideoDisplayTransform = _IDENTITY_VIDEO_DISPLAY_TRANSFORM,
        binding: ContainerStreamBinding | None = None,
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
        if frame_rate_mode is None:
            resolved_frame_rate_mode = (
                VideoFrameRateMode.CONSTANT
                if frame_rate is not None
                else VideoFrameRateMode.UNKNOWN
            )
        elif not isinstance(frame_rate_mode, VideoFrameRateMode):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Video stream frame_rate_mode must be a VideoFrameRateMode",
                entity_id=stream_id,
                details={"frame_rate_mode": repr(frame_rate_mode)},
            )
        else:
            resolved_frame_rate_mode = frame_rate_mode
        if (
            resolved_frame_rate_mode == VideoFrameRateMode.CONSTANT
            and frame_rate is None
        ) or (
            resolved_frame_rate_mode != VideoFrameRateMode.CONSTANT
            and frame_rate is not None
        ):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Video frame_rate must exist only for constant frame-rate streams",
                entity_id=stream_id,
                details={
                    "frame_rate_mode": resolved_frame_rate_mode.value,
                    "has_frame_rate": frame_rate is not None,
                },
            )
        validated_offset = _validate_presentation_offset(
            presentation_offset, stream_id=stream_id
        )
        if not isinstance(display_transform, VideoDisplayTransform):
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "Video stream display_transform must be a VideoDisplayTransform",
                entity_id=stream_id,
                details={"display_transform": repr(display_transform)},
            )
        validated_binding = _validate_stream_binding(
            binding,
            expected_kind=StreamKind.VIDEO,
            stream_id=stream_id,
        )
        object.__setattr__(self, "id", stream_id)
        object.__setattr__(self, "duration", validated_duration)
        object.__setattr__(self, "presentation_offset", validated_offset)
        object.__setattr__(self, "frame_rate", frame_rate)
        object.__setattr__(self, "frame_rate_mode", resolved_frame_rate_mode)
        object.__setattr__(self, "display_transform", display_transform)
        object.__setattr__(self, "binding", validated_binding)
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
    presentation_offset: Time
    sample_rate: int | None
    binding: ContainerStreamBinding | None
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        duration: Time | None = None,
        sample_rate: int | None = None,
        metadata: Metadata | None = None,
        *,
        presentation_offset: Time = Time.zero(),
        binding: ContainerStreamBinding | None = None,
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
        validated_offset = _validate_presentation_offset(
            presentation_offset, stream_id=stream_id
        )
        validated_binding = _validate_stream_binding(
            binding,
            expected_kind=StreamKind.AUDIO,
            stream_id=stream_id,
        )
        object.__setattr__(self, "id", stream_id)
        object.__setattr__(self, "duration", validated_duration)
        object.__setattr__(self, "presentation_offset", validated_offset)
        object.__setattr__(self, "sample_rate", sample_rate)
        object.__setattr__(self, "binding", validated_binding)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def kind(self) -> StreamKind:
        return StreamKind.AUDIO

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)


AssetStream: TypeAlias = VideoStream | AudioStream


def _validate_presentation_offset(value: object, *, stream_id: EntityId) -> Time:
    if not isinstance(value, Time) or value < Time.zero():
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Stream presentation_offset must be a non-negative Time",
            entity_id=stream_id,
            path="presentation_offset",
            details={"presentation_offset": repr(value)},
        )
    return value


def _validate_stream_binding(
    value: object,
    *,
    expected_kind: StreamKind,
    stream_id: EntityId,
) -> ContainerStreamBinding | None:
    if value is None:
        return None
    if not isinstance(value, ContainerStreamBinding):
        raise CoreError(
            ErrorCode.INVALID_STREAM_BINDING,
            "Stream binding must be a ContainerStreamBinding or None",
            entity_id=stream_id,
            path="binding",
            details={"binding": repr(value)},
        )
    if value.kind != expected_kind:
        raise CoreError(
            ErrorCode.INVALID_STREAM_BINDING,
            "Container stream binding kind does not match its Core stream",
            entity_id=stream_id,
            path="binding.kind",
            details={
                "binding_kind": value.kind.value,
                "stream_kind": expected_kind.value,
            },
        )
    return value


@dataclass(frozen=True, slots=True, init=False)
class Asset:
    id: EntityId
    name: str
    semantic_media_target: SemanticMediaTarget
    expected_media_baseline: ExpectedMediaBaseline | None
    streams: tuple[AssetStream, ...]
    confirmed_stream_ids: tuple[EntityId, ...]
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        semantic_media_target: SemanticMediaTarget,
        streams: Sequence[AssetStream],
        expected_media_baseline: ExpectedMediaBaseline | None = None,
        confirmed_stream_ids: Sequence[EntityId] | None = None,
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
        if not isinstance(semantic_media_target, LocalSemanticMediaTarget):
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "Asset semantic media target must be a valid Core target",
                entity_id=asset_id,
                path="semantic_media_target",
                details={
                    "value_type": type(semantic_media_target).__name__,
                },
            )

        from ._expected_media_baseline import ExpectedMediaBaseline

        if expected_media_baseline is not None and not isinstance(
            expected_media_baseline,
            ExpectedMediaBaseline,
        ):
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "Asset expected media baseline must be an ExpectedMediaBaseline or None",
                entity_id=asset_id,
                path="expected_media_baseline",
                details={
                    "value_type": type(expected_media_baseline).__name__,
                },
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

        if confirmed_stream_ids is None:
            confirmed_values = tuple(stream.id for stream in stream_values)
        else:
            try:
                requested_confirmed = tuple(confirmed_stream_ids)
            except TypeError as error:
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Asset confirmed_stream_ids must be a sequence",
                    entity_id=asset_id,
                    path=f"assets.{asset_id}.confirmed_stream_ids",
                ) from error
            requested_ids: set[EntityId] = set()
            for index, stream_id in enumerate(requested_confirmed):
                try:
                    resolved_stream_id = validate_entity_id(stream_id)
                except (TypeError, ValueError) as error:
                    raise CoreError(
                        ErrorCode.INVALID_ASSET,
                        "Asset confirmed_stream_ids must contain valid stream IDs",
                        entity_id=asset_id,
                        path=(
                            f"assets.{asset_id}.confirmed_stream_ids[{index}]"
                        ),
                    ) from error
                if resolved_stream_id in requested_ids:
                    raise CoreError(
                        ErrorCode.DUPLICATE_ID,
                        "Asset confirmed_stream_ids must not contain duplicates",
                        entity_id=resolved_stream_id,
                        path=(
                            f"assets.{asset_id}.confirmed_stream_ids"
                        ),
                    )
                if resolved_stream_id not in stream_ids:
                    raise CoreError(
                        ErrorCode.INVALID_ASSET,
                        "Asset confirmed_stream_ids must reference Asset streams",
                        entity_id=resolved_stream_id,
                        path=(
                            f"assets.{asset_id}.confirmed_stream_ids[{index}]"
                        ),
                    )
                requested_ids.add(resolved_stream_id)
            if not requested_ids:
                raise CoreError(
                    ErrorCode.INVALID_ASSET,
                    "Asset must confirm at least one stream",
                    entity_id=asset_id,
                    path=f"assets.{asset_id}.confirmed_stream_ids",
                )
            confirmed_values = tuple(
                stream.id for stream in stream_values if stream.id in requested_ids
            )

        object.__setattr__(self, "id", asset_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "semantic_media_target", semantic_media_target)
        object.__setattr__(self, "expected_media_baseline", expected_media_baseline)
        object.__setattr__(self, "streams", stream_values)
        object.__setattr__(self, "confirmed_stream_ids", confirmed_values)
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
    muted: bool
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
        *,
        muted: bool = False,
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
        if not isinstance(muted, bool):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "MediaClip muted must be a boolean",
                entity_id=clip_id,
                details={"muted": repr(muted)},
            )

        object.__setattr__(self, "id", clip_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "asset_id", resolved_asset_id)
        object.__setattr__(self, "stream_id", resolved_stream_id)
        object.__setattr__(self, "source_range", source)
        object.__setattr__(self, "timeline_range", timeline)
        object.__setattr__(self, "conform", conform)
        object.__setattr__(self, "muted", muted)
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
    locked: bool
    sync_locked: bool
    muted: bool
    soloed: bool
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        kind: TrackKind,
        items: Sequence[TimelineItem] = (),
        metadata: Metadata | None = None,
        *,
        locked: bool = False,
        sync_locked: bool = True,
        muted: bool = False,
        soloed: bool = False,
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
        if not isinstance(locked, bool):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track locked must be a boolean",
                entity_id=track_id,
                details={"locked": repr(locked)},
            )
        if not isinstance(sync_locked, bool):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track sync_locked must be a boolean",
                entity_id=track_id,
                details={"sync_locked": repr(sync_locked)},
            )
        if not isinstance(muted, bool):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track muted must be a boolean",
                entity_id=track_id,
                details={"muted": repr(muted)},
            )
        if not isinstance(soloed, bool):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track soloed must be a boolean",
                entity_id=track_id,
                details={"soloed": repr(soloed)},
            )
        if kind is not TrackKind.AUDIO and (muted or soloed):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track mute and solo only apply to Audio Tracks",
                entity_id=track_id,
                details={
                    "kind": kind.value,
                    "muted": muted,
                    "soloed": soloed,
                },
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
            if kind is not TrackKind.AUDIO and isinstance(item, MediaClip) and item.muted:
                raise CoreError(
                    ErrorCode.INVALID_TRACK,
                    "Clip mute only applies to Audio Track Clips",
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
        object.__setattr__(self, "locked", locked)
        object.__setattr__(self, "sync_locked", sync_locked)
        object.__setattr__(self, "muted", muted)
        object.__setattr__(self, "soloed", soloed)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)


@dataclass(frozen=True, slots=True)
class AVClipLink:
    id: EntityId
    video_clip_id: EntityId
    audio_clip_id: EntityId

    def __post_init__(self) -> None:
        link_id = validate_entity_id(self.id)
        video_clip_id = validate_entity_id(self.video_clip_id)
        audio_clip_id = validate_entity_id(self.audio_clip_id)
        if video_clip_id == audio_clip_id:
            raise CoreError(
                ErrorCode.INVALID_AV_LINK,
                "AVClipLink members must be two distinct Clips",
                entity_id=link_id,
                details={
                    "video_clip_id": video_clip_id,
                    "audio_clip_id": audio_clip_id,
                },
            )


@dataclass(frozen=True, slots=True, init=False)
class Timeline:
    id: EntityId
    name: str
    edit_rate: FrameRate
    tracks: tuple[Track, ...]
    av_clip_links: tuple[AVClipLink, ...]
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        edit_rate: FrameRate,
        tracks: Sequence[Track] = (),
        metadata: Metadata | None = None,
        *,
        av_clip_links: Sequence[AVClipLink] = (),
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
        item_locations: dict[EntityId, tuple[Track, TimelineItem]] = {}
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
                item_locations[item.id] = (track, item)

        try:
            link_values = tuple(av_clip_links)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Timeline av_clip_links must be a sequence",
                entity_id=timeline_id,
            ) from error
        for index, link in enumerate(link_values):
            if not isinstance(link, AVClipLink):
                raise CoreError(
                    ErrorCode.INVALID_TIMELINE,
                    "Timeline av_clip_links must contain AVClipLink values",
                    entity_id=timeline_id,
                    path=f"timelines.{timeline_id}.av_clip_links[{index}]",
                    details={"value_type": type(link).__name__},
                )

        sorted_links = tuple(sorted(link_values, key=lambda link: link.id))
        link_ids: set[EntityId] = set()
        linked_clip_ids: dict[EntityId, EntityId] = {}
        for link in sorted_links:
            if link.id in link_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "AVClipLink IDs must be unique within a Timeline",
                    entity_id=link.id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                )
            link_ids.add(link.id)
            video_location = item_locations.get(link.video_clip_id)
            audio_location = item_locations.get(link.audio_clip_id)
            if video_location is None or audio_location is None:
                missing_clip_id = (
                    link.video_clip_id
                    if video_location is None
                    else link.audio_clip_id
                )
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "AVClipLink member Clip was not found in its Timeline",
                    entity_id=missing_clip_id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                    details={"link_id": link.id, "clip_id": missing_clip_id},
                )
            video_track, video_clip = video_location
            audio_track, audio_clip = audio_location
            if (
                not isinstance(video_clip, MediaClip)
                or video_track.kind != TrackKind.VIDEO
            ):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "AVClipLink video member must be a MediaClip on a video Track",
                    entity_id=link.id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                    details={
                        "video_clip_id": link.video_clip_id,
                        "track_id": video_track.id,
                    },
                )
            if (
                not isinstance(audio_clip, MediaClip)
                or audio_track.kind != TrackKind.AUDIO
            ):
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "AVClipLink audio member must be a MediaClip on an audio Track",
                    entity_id=link.id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                    details={
                        "audio_clip_id": link.audio_clip_id,
                        "track_id": audio_track.id,
                    },
                )
            if video_clip.timeline_range != audio_clip.timeline_range:
                raise CoreError(
                    ErrorCode.INVALID_AV_LINK,
                    "AVClipLink members must have identical Timeline ranges",
                    entity_id=link.id,
                    path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                    details={
                        "video_clip_id": link.video_clip_id,
                        "audio_clip_id": link.audio_clip_id,
                    },
                )
            for clip_id in (link.video_clip_id, link.audio_clip_id):
                previous_link_id = linked_clip_ids.get(clip_id)
                if previous_link_id is not None:
                    raise CoreError(
                        ErrorCode.INVALID_AV_LINK,
                        "A Clip can belong to at most one AVClipLink",
                        entity_id=link.id,
                        path=f"timelines.{timeline_id}.av_clip_links.{link.id}",
                        details={
                            "clip_id": clip_id,
                            "conflicting_link_id": previous_link_id,
                        },
                    )
                linked_clip_ids[clip_id] = link.id

        object.__setattr__(self, "id", timeline_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "edit_rate", edit_rate)
        object.__setattr__(self, "tracks", track_values)
        object.__setattr__(self, "av_clip_links", sorted_links)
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

    def get_av_clip_link(self, link_id: EntityId) -> AVClipLink:
        requested_id = validate_entity_id(link_id)
        for link in self.av_clip_links:
            if link.id == requested_id:
                return link
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline AVClipLink was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.av_clip_links.{requested_id}",
            details={"entity_type": "av_clip_link"},
        )

    def find_av_clip_link_for_clip(
        self, clip_id: EntityId
    ) -> AVClipLink | None:
        requested_id = validate_entity_id(clip_id)
        self.get_item(requested_id)
        for link in self.av_clip_links:
            if requested_id in (link.video_clip_id, link.audio_clip_id):
                return link
        return None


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
        semantic_media_target: SemanticMediaTarget,
        streams: Sequence[AssetStream],
        expected_media_baseline: ExpectedMediaBaseline | None = None,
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
            semantic_media_target=semantic_media_target,
            streams=streams,
            expected_media_baseline=expected_media_baseline,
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
            self._validate_timeline(timeline)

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

    def _validate_timeline(self, timeline: Timeline) -> None:
        for track in timeline.tracks:
            for item in track.items:
                if not isinstance(item, MediaClip):
                    continue
                asset = self.get_asset(item.asset_id)
                stream = asset.get_stream(item.stream_id)
                if isinstance(stream, VideoStream):
                    expected_track_kind = TrackKind.VIDEO
                else:
                    expected_track_kind = TrackKind.AUDIO
                if track.kind != expected_track_kind:
                    raise CoreError(
                        ErrorCode.TRACK_TYPE_MISMATCH,
                        "MediaClip Track kind does not match its AssetStream",
                        entity_id=item.id,
                        path=f"timelines.{timeline.id}.tracks.{track.id}.items.{item.id}",
                        details={
                            "track_id": track.id,
                            "track_kind": track.kind.value,
                            "stream_kind": stream.kind.value,
                        },
                    )
                if (
                    stream.duration is not None
                    and item.source_range.end > stream.duration
                ):
                    raise CoreError(
                        ErrorCode.SOURCE_OUT_OF_BOUNDS,
                        "MediaClip source_range exceeds the source stream duration",
                        entity_id=item.id,
                        path="source_range",
                        details={"stream_duration": repr(stream.duration)},
                    )

        for link in timeline.av_clip_links:
            self._validate_av_clip_link(timeline, link)

    def _validate_av_clip_link(
        self, timeline: Timeline, link: AVClipLink
    ) -> None:
        video_clip = timeline.get_item(link.video_clip_id)
        audio_clip = timeline.get_item(link.audio_clip_id)
        if not isinstance(video_clip, MediaClip) or not isinstance(
            audio_clip, MediaClip
        ):
            raise CoreError(
                ErrorCode.INVALID_AV_LINK,
                "AVClipLink members must both be MediaClips",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                details={
                    "video_clip_id": link.video_clip_id,
                    "audio_clip_id": link.audio_clip_id,
                },
            )
        if video_clip.asset_id != audio_clip.asset_id:
            raise CoreError(
                ErrorCode.INVALID_AV_LINK,
                "AVClipLink members must reference the same Asset",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                details={
                    "video_asset_id": video_clip.asset_id,
                    "audio_asset_id": audio_clip.asset_id,
                },
            )

        asset = self.get_asset(video_clip.asset_id)
        video_stream = asset.get_stream(video_clip.stream_id)
        audio_stream = asset.get_stream(audio_clip.stream_id)
        if not isinstance(video_stream, VideoStream) or not isinstance(
            audio_stream, AudioStream
        ):
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "AVClipLink members must reference video and audio streams",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                details={
                    "video_clip_id": link.video_clip_id,
                    "audio_clip_id": link.audio_clip_id,
                },
            )

        video_asset_range = TimeRange(
            start=(
                video_stream.presentation_offset + video_clip.source_range.start
            ),
            duration=video_clip.source_range.duration,
        )
        audio_asset_range = TimeRange(
            start=(
                audio_stream.presentation_offset + audio_clip.source_range.start
            ),
            duration=audio_clip.source_range.duration,
        )
        if video_asset_range != audio_asset_range:
            raise CoreError(
                ErrorCode.INVALID_AV_LINK,
                "AVClipLink members must map to the same Asset presentation range",
                entity_id=link.id,
                path=f"timelines.{timeline.id}.av_clip_links.{link.id}",
                details={
                    "video_clip_id": link.video_clip_id,
                    "audio_clip_id": link.audio_clip_id,
                    "video_asset_range": repr(video_asset_range),
                    "audio_asset_range": repr(audio_asset_range),
                },
            )

    def _replace_timeline(self, timeline: Timeline) -> None:
        if not isinstance(timeline, Timeline):
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Replacement value must be a Timeline",
            )
        self._validate_timeline(timeline)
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
