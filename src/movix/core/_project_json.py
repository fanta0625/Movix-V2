from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from copy import deepcopy
from os import PathLike
from pathlib import Path
from typing import Any

from ._types import JSONValue, Metadata
from .enums import (
    ConformPolicy,
    StreamKind,
    TrackKind,
    VideoFrameRateMode,
)
from .errors import CoreError, ErrorCode
from .models import (
    AVClipLink,
    Asset,
    AudioStream,
    ContainerStreamBinding,
    MediaClip,
    Project,
    TextClip,
    Timeline,
    TimelineItem,
    Track,
    VideoDisplayTransform,
    VideoStream,
)
from .time import FrameRate, Time, TimeRange

PROJECT_JSON_SCHEMA = "movix.project.v0.2"
PROJECT_JSON_LEGACY_SCHEMAS = ("movix.project.v0.1",)
PROJECT_JSON_SUPPORTED_SCHEMAS = (
    PROJECT_JSON_SCHEMA,
    *PROJECT_JSON_LEGACY_SCHEMAS,
)


def project_to_dict(project: Project) -> dict[str, JSONValue]:
    return {
        "schema": PROJECT_JSON_SCHEMA,
        "id": project.id,
        "name": project.name,
        "main_timeline_id": project.main_timeline_id,
        "metadata": _metadata_to_dict(project.metadata),
        "assets": [_asset_to_dict(asset) for asset in project.assets],
        "timelines": [
            _timeline_to_dict(timeline) for timeline in project.timelines
        ],
    }


def project_from_dict(data: object) -> Project:
    root = _mapping(data, "project", ErrorCode.INVALID_PROJECT)
    schema = _str(_required(root, "schema", "schema"), "schema")
    if schema not in PROJECT_JSON_SUPPORTED_SCHEMAS:
        raise CoreError(
            ErrorCode.UNSUPPORTED_OPERATION,
            "Unsupported Project JSON schema",
            path="schema",
            details={
                "schema": schema,
                "supported_schemas": list(PROJECT_JSON_SUPPORTED_SCHEMAS),
            },
        )

    project = Project(
        id=_str(_required(root, "id", "id"), "id"),
        name=_str(_required(root, "name", "name"), "name"),
        metadata=_metadata(root.get("metadata")),
    )

    for asset_index, asset_data in enumerate(
        _sequence(_required(root, "assets", "assets"), "assets")
    ):
        _add_asset(
            project,
            asset_data,
            f"assets[{asset_index}]",
            schema=schema,
        )

    for timeline_index, timeline_data in enumerate(
        _sequence(_required(root, "timelines", "timelines"), "timelines")
    ):
        _add_timeline(
            project,
            timeline_data,
            f"timelines[{timeline_index}]",
            schema=schema,
        )

    main_timeline_id = root.get("main_timeline_id")
    if main_timeline_id is not None:
        project.set_main_timeline(_str(main_timeline_id, "main_timeline_id"))

    project.validate()
    return project


def save_project_json(
    project: Project, path: str | PathLike[str]
) -> None:
    Path(path).write_text(
        json.dumps(project_to_dict(project), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_project_json(path: str | PathLike[str]) -> Project:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Project JSON is not valid JSON",
            details={"message": error.msg},
        ) from error
    return project_from_dict(data)


def _asset_to_dict(asset: Asset) -> dict[str, JSONValue]:
    return {
        "id": asset.id,
        "name": asset.name,
        "uri": asset.uri,
        "metadata": _metadata_to_dict(asset.metadata),
        "streams": [_stream_to_dict(stream) for stream in asset.streams],
    }


def _stream_to_dict(stream: VideoStream | AudioStream) -> dict[str, JSONValue]:
    data: dict[str, JSONValue] = {
        "kind": stream.kind.value,
        "id": stream.id,
        "duration": _optional_time_to_dict(stream.duration),
        "presentation_offset": _time_to_dict(stream.presentation_offset),
    }
    if isinstance(stream, VideoStream):
        data["frame_rate_mode"] = stream.frame_rate_mode.value
        data["frame_rate"] = _optional_rate_to_dict(stream.frame_rate)
        data["display_transform"] = _display_transform_to_dict(
            stream.display_transform
        )
    else:
        data["sample_rate"] = stream.sample_rate
    data["binding"] = _binding_to_dict(stream.binding)
    data["metadata"] = _metadata_to_dict(stream.metadata)
    return data


def _timeline_to_dict(timeline: Timeline) -> dict[str, JSONValue]:
    return {
        "id": timeline.id,
        "name": timeline.name,
        "edit_rate": _rate_to_dict(timeline.edit_rate),
        "metadata": _metadata_to_dict(timeline.metadata),
        "tracks": [_track_to_dict(track) for track in timeline.tracks],
        "av_clip_links": [
            _av_clip_link_to_dict(link) for link in timeline.av_clip_links
        ],
    }


def _av_clip_link_to_dict(link: AVClipLink) -> dict[str, JSONValue]:
    return {
        "id": link.id,
        "video_clip_id": link.video_clip_id,
        "audio_clip_id": link.audio_clip_id,
    }


def _binding_to_dict(
    binding: ContainerStreamBinding | None,
) -> dict[str, JSONValue] | None:
    if binding is None:
        return None
    return {
        "type": "container_stream",
        "container_stream_index": binding.container_stream_index,
        "kind": binding.kind.value,
        "format_stream_id": binding.format_stream_id,
    }


def _display_transform_to_dict(
    transform: VideoDisplayTransform,
) -> dict[str, JSONValue]:
    return {
        "rotation_degrees_cw": transform.rotation_degrees_cw,
        "mirrored_horizontally": transform.mirrored_horizontally,
    }


def _track_to_dict(track: Track) -> dict[str, JSONValue]:
    return {
        "id": track.id,
        "name": track.name,
        "kind": track.kind.value,
        "metadata": _metadata_to_dict(track.metadata),
        "items": [_item_to_dict(item) for item in track.items],
    }


def _item_to_dict(item: TimelineItem) -> dict[str, JSONValue]:
    if isinstance(item, MediaClip):
        return {
            "type": "media",
            "id": item.id,
            "name": item.name,
            "asset_id": item.asset_id,
            "stream_id": item.stream_id,
            "source_range": _range_to_dict(item.source_range),
            "timeline_range": _range_to_dict(item.timeline_range),
            "conform": item.conform.value,
            "metadata": _metadata_to_dict(item.metadata),
        }
    return {
        "type": "text",
        "id": item.id,
        "name": item.name,
        "text": item.text,
        "timeline_range": _range_to_dict(item.timeline_range),
        "metadata": _metadata_to_dict(item.metadata),
    }


def _time_to_dict(value: Time) -> dict[str, JSONValue]:
    return {"value": value.value, "timescale": value.timescale}


def _optional_time_to_dict(value: Time | None) -> dict[str, JSONValue] | None:
    if value is None:
        return None
    return _time_to_dict(value)


def _rate_to_dict(value: FrameRate) -> dict[str, JSONValue]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _optional_rate_to_dict(
    value: FrameRate | None,
) -> dict[str, JSONValue] | None:
    if value is None:
        return None
    return _rate_to_dict(value)


def _range_to_dict(value: TimeRange) -> dict[str, JSONValue]:
    return {
        "start": _time_to_dict(value.start),
        "duration": _time_to_dict(value.duration),
    }


def _metadata_to_dict(value: Metadata) -> dict[str, JSONValue]:
    return deepcopy(dict(value))


def _add_asset(
    project: Project,
    data: object,
    path: str,
    *,
    schema: str,
) -> None:
    asset = _mapping(data, path, ErrorCode.INVALID_ASSET)
    streams = [
        _parse_stream(
            stream_data,
            f"{path}.streams[{stream_index}]",
            schema=schema,
        )
        for stream_index, stream_data in enumerate(
            _sequence(
                _required(asset, "streams", f"{path}.streams"),
                f"{path}.streams",
            )
        )
    ]
    project.add_asset(
        asset_id=_str(_required(asset, "id", f"{path}.id"), f"{path}.id"),
        name=_str(_required(asset, "name", f"{path}.name"), f"{path}.name"),
        uri=_str(_required(asset, "uri", f"{path}.uri"), f"{path}.uri"),
        streams=streams,
        metadata=_metadata(asset.get("metadata")),
    )


def _parse_stream(
    data: object, path: str, *, schema: str
) -> VideoStream | AudioStream:
    stream = _mapping(data, path, ErrorCode.INVALID_ASSET)
    kind = _enum(
        StreamKind,
        _required(stream, "kind", f"{path}.kind"),
        f"{path}.kind",
        ErrorCode.INVALID_ASSET,
    )
    stream_id = _str(_required(stream, "id", f"{path}.id"), f"{path}.id")
    duration = _optional_time(stream.get("duration"), f"{path}.duration")
    metadata = _metadata(stream.get("metadata"))
    if schema == PROJECT_JSON_SCHEMA:
        presentation_offset = _time(
            _required(
                stream,
                "presentation_offset",
                f"{path}.presentation_offset",
            ),
            f"{path}.presentation_offset",
        )
        binding = _binding(
            _required(stream, "binding", f"{path}.binding"),
            f"{path}.binding",
        )
    else:
        presentation_offset = Time.zero()
        binding = None
    if kind == StreamKind.VIDEO:
        if schema == PROJECT_JSON_SCHEMA:
            frame_rate = _optional_rate(
                _required(stream, "frame_rate", f"{path}.frame_rate"),
                f"{path}.frame_rate",
            )
            frame_rate_mode = _enum(
                VideoFrameRateMode,
                _required(
                    stream,
                    "frame_rate_mode",
                    f"{path}.frame_rate_mode",
                ),
                f"{path}.frame_rate_mode",
                ErrorCode.INVALID_ASSET,
            )
            display_transform = _display_transform(
                _required(
                    stream,
                    "display_transform",
                    f"{path}.display_transform",
                ),
                f"{path}.display_transform",
            )
        else:
            frame_rate = _optional_rate(
                stream.get("frame_rate"), f"{path}.frame_rate"
            )
            frame_rate_mode = None
            display_transform = VideoDisplayTransform()
        return VideoStream(
            id=stream_id,
            duration=duration,
            frame_rate=frame_rate,
            metadata=metadata,
            presentation_offset=presentation_offset,
            frame_rate_mode=frame_rate_mode,
            display_transform=display_transform,
            binding=binding,
        )
    sample_rate_value = (
        _required(stream, "sample_rate", f"{path}.sample_rate")
        if schema == PROJECT_JSON_SCHEMA
        else stream.get("sample_rate")
    )
    return AudioStream(
        id=stream_id,
        duration=duration,
        sample_rate=_optional_int(sample_rate_value, f"{path}.sample_rate"),
        metadata=metadata,
        presentation_offset=presentation_offset,
        binding=binding,
    )


def _add_timeline(
    project: Project,
    data: object,
    path: str,
    *,
    schema: str,
) -> None:
    timeline = _mapping(data, path, ErrorCode.INVALID_TIMELINE)
    value = project.create_timeline(
        timeline_id=_str(
            _required(timeline, "id", f"{path}.id"), f"{path}.id"
        ),
        name=_str(_required(timeline, "name", f"{path}.name"), f"{path}.name"),
        edit_rate=_rate(
            _required(timeline, "edit_rate", f"{path}.edit_rate"),
            f"{path}.edit_rate",
        ),
        metadata=_metadata(timeline.get("metadata")),
    )
    editor = project.edit_timeline(value.id)

    tracks = _sequence(
        _required(timeline, "tracks", f"{path}.tracks"), f"{path}.tracks"
    )
    for track_index, track_data in enumerate(tracks):
        _add_track(
            project,
            editor,
            track_data,
            f"{path}.tracks[{track_index}]",
            schema=schema,
        )

    if schema == PROJECT_JSON_SCHEMA:
        links = _sequence(
            _required(
                timeline,
                "av_clip_links",
                f"{path}.av_clip_links",
            ),
            f"{path}.av_clip_links",
        )
        for link_index, link_data in enumerate(links):
            link_path = f"{path}.av_clip_links[{link_index}]"
            link = _parse_av_clip_link(link_data, link_path)
            editor.link_av_clips(
                link_id=link.id,
                video_clip_id=link.video_clip_id,
                audio_clip_id=link.audio_clip_id,
            )


def _add_track(
    project: Project,
    editor: Any,
    data: object,
    path: str,
    *,
    schema: str,
) -> None:
    track = _mapping(data, path, ErrorCode.INVALID_TRACK)
    value = editor.add_track(
        track_id=_str(_required(track, "id", f"{path}.id"), f"{path}.id"),
        name=_str(_required(track, "name", f"{path}.name"), f"{path}.name"),
        kind=_enum(
            TrackKind,
            _required(track, "kind", f"{path}.kind"),
            f"{path}.kind",
            ErrorCode.INVALID_TRACK,
        ),
        metadata=_metadata(track.get("metadata")),
    )
    items = _sequence(_required(track, "items", f"{path}.items"), f"{path}.items")
    for item_index, item_data in enumerate(items):
        _insert_item(
            project,
            editor,
            value.id,
            item_data,
            f"{path}.items[{item_index}]",
            schema=schema,
        )


def _insert_item(
    project: Project,
    editor: Any,
    track_id: str,
    data: object,
    path: str,
    *,
    schema: str,
) -> None:
    item = _mapping(data, path, ErrorCode.INVALID_CLIP)
    item_type = _str(_required(item, "type", f"{path}.type"), f"{path}.type")
    if item_type == "media":
        clip = MediaClip(
            id=_str(_required(item, "id", f"{path}.id"), f"{path}.id"),
            name=_str(_required(item, "name", f"{path}.name"), f"{path}.name"),
            asset_id=_str(
                _required(item, "asset_id", f"{path}.asset_id"),
                f"{path}.asset_id",
            ),
            stream_id=_str(
                _required(item, "stream_id", f"{path}.stream_id"),
                f"{path}.stream_id",
            ),
            source_range=_range(
                _required(item, "source_range", f"{path}.source_range"),
                f"{path}.source_range",
            ),
            timeline_range=_range(
                _required(item, "timeline_range", f"{path}.timeline_range"),
                f"{path}.timeline_range",
            ),
            conform=_enum(
                ConformPolicy,
                _required(item, "conform", f"{path}.conform"),
                f"{path}.conform",
                ErrorCode.UNSUPPORTED_CONFORM,
            ),
            metadata=_metadata(item.get("metadata")),
        )
        if schema in PROJECT_JSON_LEGACY_SCHEMAS:
            _validate_legacy_audio_source_grid(project, clip, path)
        editor.insert_media_clip(
            track_id=track_id,
            asset_id=clip.asset_id,
            stream_id=clip.stream_id,
            at=clip.timeline_range.start,
            source_range=clip.source_range,
            name=clip.name,
            conform=clip.conform,
            clip_id=clip.id,
            metadata=clip.metadata,
        )
        return

    if item_type == "text":
        clip = TextClip(
            id=_str(_required(item, "id", f"{path}.id"), f"{path}.id"),
            name=_str(_required(item, "name", f"{path}.name"), f"{path}.name"),
            text=_str(_required(item, "text", f"{path}.text"), f"{path}.text"),
            timeline_range=_range(
                _required(item, "timeline_range", f"{path}.timeline_range"),
                f"{path}.timeline_range",
            ),
            metadata=_metadata(item.get("metadata")),
        )
        editor.insert_text_clip(
            track_id=track_id,
            text=clip.text,
            timeline_range=clip.timeline_range,
            name=clip.name,
            clip_id=clip.id,
            metadata=clip.metadata,
        )
        return

    raise CoreError(
        ErrorCode.INVALID_CLIP,
        "Timeline item type must be media or text",
        path=f"{path}.type",
        details={"type": item_type},
    )


def _parse_av_clip_link(data: object, path: str) -> AVClipLink:
    link = _mapping(data, path, ErrorCode.INVALID_AV_LINK)
    return AVClipLink(
        id=_str(_required(link, "id", f"{path}.id"), f"{path}.id"),
        video_clip_id=_str(
            _required(link, "video_clip_id", f"{path}.video_clip_id"),
            f"{path}.video_clip_id",
        ),
        audio_clip_id=_str(
            _required(link, "audio_clip_id", f"{path}.audio_clip_id"),
            f"{path}.audio_clip_id",
        ),
    )


def _validate_legacy_audio_source_grid(
    project: Project, clip: MediaClip, path: str
) -> None:
    stream = project.get_asset(clip.asset_id).get_stream(clip.stream_id)
    if not isinstance(stream, AudioStream) or stream.sample_rate is None:
        return
    start = clip.source_range.start.to_fraction() * stream.sample_rate
    end = clip.source_range.end.to_fraction() * stream.sample_rate
    if start.denominator != 1 or end.denominator != 1:
        raise CoreError(
            ErrorCode.FRAME_MISALIGNED,
            "Project JSON v0.1 audio source boundaries must align to sample points",
            entity_id=clip.id,
            path=f"{path}.source_range",
        )


def _binding(value: object, path: str) -> ContainerStreamBinding | None:
    if value is None:
        return None
    data = _mapping(value, path, ErrorCode.INVALID_STREAM_BINDING)
    binding_type = _str(
        _required(data, "type", f"{path}.type"),
        f"{path}.type",
        error_code=ErrorCode.INVALID_STREAM_BINDING,
    )
    if binding_type != "container_stream":
        raise CoreError(
            ErrorCode.UNSUPPORTED_OPERATION,
            "Project JSON contains an unsupported Stream binding type",
            path=f"{path}.type",
            details={"type": binding_type},
        )
    format_stream_id_value = _required(
        data,
        "format_stream_id",
        f"{path}.format_stream_id",
    )
    return ContainerStreamBinding(
        container_stream_index=_integer(
            _required(
                data,
                "container_stream_index",
                f"{path}.container_stream_index",
            ),
            f"{path}.container_stream_index",
            error_code=ErrorCode.INVALID_STREAM_BINDING,
            message="Project JSON binding field must be an integer",
        ),
        kind=_enum(
            StreamKind,
            _required(data, "kind", f"{path}.kind"),
            f"{path}.kind",
            ErrorCode.INVALID_STREAM_BINDING,
        ),
        format_stream_id=(
            None
            if format_stream_id_value is None
            else _integer(
                format_stream_id_value,
                f"{path}.format_stream_id",
                error_code=ErrorCode.INVALID_STREAM_BINDING,
                message="Project JSON binding field must be an integer",
            )
        ),
    )


def _display_transform(value: object, path: str) -> VideoDisplayTransform:
    data = _mapping(value, path, ErrorCode.UNSUPPORTED_OPERATION)
    return VideoDisplayTransform(
        rotation_degrees_cw=_integer(
            _required(
                data,
                "rotation_degrees_cw",
                f"{path}.rotation_degrees_cw",
            ),
            f"{path}.rotation_degrees_cw",
            error_code=ErrorCode.UNSUPPORTED_OPERATION,
            message="Project JSON display rotation must be an integer",
        ),
        mirrored_horizontally=_bool(
            _required(
                data,
                "mirrored_horizontally",
                f"{path}.mirrored_horizontally",
            ),
            f"{path}.mirrored_horizontally",
            error_code=ErrorCode.UNSUPPORTED_OPERATION,
        ),
    )


def _metadata(value: object) -> Metadata | None:
    if value is None:
        return None
    return _mapping(value, "metadata", ErrorCode.INVALID_METADATA)


def _optional_time(value: object, path: str) -> Time | None:
    if value is None:
        return None
    return _time(value, path)


def _time(value: object, path: str) -> Time:
    data = _mapping(value, path, ErrorCode.INVALID_TIME)
    return Time(
        _int(_required(data, "value", f"{path}.value"), f"{path}.value"),
        _int(
            _required(data, "timescale", f"{path}.timescale"),
            f"{path}.timescale",
        ),
    )


def _optional_rate(value: object, path: str) -> FrameRate | None:
    if value is None:
        return None
    return _rate(value, path)


def _rate(value: object, path: str) -> FrameRate:
    data = _mapping(value, path, ErrorCode.INVALID_TIME)
    return FrameRate(
        _int(
            _required(data, "numerator", f"{path}.numerator"),
            f"{path}.numerator",
        ),
        _int(
            _required(data, "denominator", f"{path}.denominator"),
            f"{path}.denominator",
        ),
    )


def _range(value: object, path: str) -> TimeRange:
    data = _mapping(value, path, ErrorCode.INVALID_TIME_RANGE)
    return TimeRange(
        start=_time(_required(data, "start", f"{path}.start"), f"{path}.start"),
        duration=_time(
            _required(data, "duration", f"{path}.duration"),
            f"{path}.duration",
        ),
    )


def _required(data: Mapping[str, object], key: str, path: str) -> object:
    if key not in data:
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Project JSON is missing a required field",
            path=path,
            details={"field": key},
        )
    return data[key]


def _mapping(
    value: object, path: str, error_code: ErrorCode
) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise CoreError(
            error_code,
            "Project JSON field must be an object",
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _sequence(value: object, path: str) -> Sequence[object]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Project JSON field must be an array",
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _str(
    value: object,
    path: str,
    *,
    error_code: ErrorCode = ErrorCode.INVALID_PROJECT,
) -> str:
    if not isinstance(value, str):
        raise CoreError(
            error_code,
            "Project JSON field must be a string",
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _int(value: object, path: str) -> int:
    return _integer(
        value,
        path,
        error_code=ErrorCode.INVALID_TIME,
        message="Project JSON time field must be an integer",
    )


def _integer(
    value: object,
    path: str,
    *,
    error_code: ErrorCode,
    message: str,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CoreError(
            error_code,
            message,
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _bool(
    value: object,
    path: str,
    *,
    error_code: ErrorCode,
) -> bool:
    if not isinstance(value, bool):
        raise CoreError(
            error_code,
            "Project JSON field must be a boolean",
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _optional_int(value: object, path: str) -> int | None:
    if value is None:
        return None
    return _int(value, path)


def _enum(
    enum_type: type[Any],
    value: object,
    path: str,
    error_code: ErrorCode,
) -> Any:
    raw = _str(value, path, error_code=error_code)
    try:
        return enum_type(raw)
    except ValueError as error:
        raise CoreError(
            error_code,
            "Project JSON field contains an unsupported enum value",
            path=path,
            details={"value": raw},
        ) from error
