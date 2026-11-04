from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Sequence, TypeAlias
from uuid import uuid4

from ._types import EntityId, JSONValue, Metadata
from ._media_organization import AssetUserMetadata
from ._media_validation import MediaValidationRecord, MediaValidationState
from ._media_target import (
    LocalSemanticMediaTarget,
    SemanticMediaTarget,
)
from ._validation import (
    metadata_snapshot,
    validate_entity_id,
    validate_metadata,
    validate_optional_duration,
)
from .enums import StreamKind, VideoFrameRateMode
from .errors import CoreError, ErrorCode
from .time import FrameRate, Time

if TYPE_CHECKING:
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
    media_bin_id: EntityId | None
    user_metadata: AssetUserMetadata
    validation: MediaValidationRecord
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
        media_bin_id: EntityId | None = None,
        user_metadata: AssetUserMetadata | None = None,
        validation: MediaValidationRecord | None = None,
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

        resolved_bin_id: EntityId | None = None
        if media_bin_id is not None:
            resolved_bin_id = validate_entity_id(media_bin_id)
        if user_metadata is None:
            resolved_user_metadata = AssetUserMetadata()
        elif isinstance(user_metadata, AssetUserMetadata):
            resolved_user_metadata = user_metadata
        else:
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "Asset user_metadata must be an AssetUserMetadata or None",
                entity_id=asset_id,
                path="user_metadata",
                details={
                    "value_type": type(user_metadata).__name__,
                },
            )

        object.__setattr__(self, "id", asset_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "semantic_media_target", semantic_media_target)
        object.__setattr__(self, "expected_media_baseline", expected_media_baseline)
        object.__setattr__(self, "streams", stream_values)
        object.__setattr__(self, "confirmed_stream_ids", confirmed_values)
        resolved_validation = (
            MediaValidationRecord() if validation is None else validation
        )
        if not isinstance(resolved_validation, MediaValidationRecord):
            raise CoreError(
                ErrorCode.INVALID_ASSET,
                "Asset validation must be a MediaValidationRecord or None",
                entity_id=asset_id,
                path="validation",
                details={"value_type": type(validation).__name__},
            )
        if resolved_validation.state is not MediaValidationState.FULL_SCAN_READY:
            for stream in stream_values:
                if isinstance(stream, VideoStream) and (
                    stream.frame_rate_mode is not VideoFrameRateMode.UNKNOWN
                    or stream.frame_rate is not None
                ):
                    raise CoreError(
                        ErrorCode.INVALID_ASSET,
                        "Provisional Asset video streams must not claim cadence",
                        entity_id=stream.id,
                        path=f"assets.{asset_id}.streams.{stream.id}.frame_rate_mode",
                        details={"reason": "provisional_cadence_claim"},
                    )

        object.__setattr__(self, "media_bin_id", resolved_bin_id)
        object.__setattr__(self, "user_metadata", resolved_user_metadata)
        object.__setattr__(self, "validation", resolved_validation)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def display_name(self) -> str:
        """The name consumers must show: the user override or the original."""

        return self.user_metadata.display_name_for(self.name)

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
