from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from copy import deepcopy
from os import PathLike
from pathlib import Path
from typing import Any

from ._types import JSONValue, Metadata
from .enums import ConformPolicy, StreamKind, TrackKind
from .errors import CoreError, ErrorCode
from .models import (
    Asset,
    AudioStream,
    MediaClip,
    Project,
    TextClip,
    Timeline,
    TimelineItem,
    Track,
    VideoStream,
)
from .time import FrameRate, Time, TimeRange

PROJECT_JSON_SCHEMA = "movix.project.v0.1"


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
    if schema != PROJECT_JSON_SCHEMA:
        raise CoreError(
            ErrorCode.UNSUPPORTED_OPERATION,
            "Unsupported Project JSON schema",
            path="schema",
            details={"schema": schema, "supported_schema": PROJECT_JSON_SCHEMA},
        )

    project = Project(
        id=_str(_required(root, "id", "id"), "id"),
        name=_str(_required(root, "name", "name"), "name"),
        metadata=_metadata(root.get("metadata")),
    )

    for asset_index, asset_data in enumerate(
        _sequence(_required(root, "assets", "assets"), "assets")
    ):
        _add_asset(project, asset_data, f"assets[{asset_index}]")

    for timeline_index, timeline_data in enumerate(
        _sequence(_required(root, "timelines", "timelines"), "timelines")
    ):
        _add_timeline(project, timeline_data, f"timelines[{timeline_index}]")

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
        "metadata": _metadata_to_dict(stream.metadata),
    }
    if isinstance(stream, VideoStream):
        data["frame_rate"] = _optional_rate_to_dict(stream.frame_rate)
    else:
        data["sample_rate"] = stream.sample_rate
    return data


def _timeline_to_dict(timeline: Timeline) -> dict[str, JSONValue]:
    return {
        "id": timeline.id,
        "name": timeline.name,
        "edit_rate": _rate_to_dict(timeline.edit_rate),
        "metadata": _metadata_to_dict(timeline.metadata),
        "tracks": [_track_to_dict(track) for track in timeline.tracks],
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


def _add_asset(project: Project, data: object, path: str) -> None:
    asset = _mapping(data, path, ErrorCode.INVALID_ASSET)
    streams = [
        _parse_stream(stream_data, f"{path}.streams[{stream_index}]")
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


def _parse_stream(data: object, path: str) -> VideoStream | AudioStream:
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
    if kind == StreamKind.VIDEO:
        return VideoStream(
            id=stream_id,
            duration=duration,
            frame_rate=_optional_rate(stream.get("frame_rate"), f"{path}.frame_rate"),
            metadata=metadata,
        )
    return AudioStream(
        id=stream_id,
        duration=duration,
        sample_rate=_optional_int(stream.get("sample_rate"), f"{path}.sample_rate"),
        metadata=metadata,
    )


def _add_timeline(project: Project, data: object, path: str) -> None:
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
        _add_track(editor, track_data, f"{path}.tracks[{track_index}]")


def _add_track(editor: Any, data: object, path: str) -> None:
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
        _insert_item(editor, value.id, item_data, f"{path}.items[{item_index}]")


def _insert_item(editor: Any, track_id: str, data: object, path: str) -> None:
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


def _str(value: object, path: str) -> str:
    if not isinstance(value, str):
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Project JSON field must be a string",
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _int(value: object, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Project JSON time field must be an integer",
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
    raw = _str(value, path)
    try:
        return enum_type(raw)
    except ValueError as error:
        raise CoreError(
            error_code,
            "Project JSON field contains an unsupported enum value",
            path=path,
            details={"value": raw},
        ) from error
