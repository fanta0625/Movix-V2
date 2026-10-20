from __future__ import annotations

from collections.abc import Mapping, Sequence
from enum import Enum
from typing import NoReturn, TypeVar

from movix.core import (
    AudioStream,
    ClipColorAdjustments,
    ClipCompositing,
    ConformPolicy,
    CoreError,
    ErrorCode,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaLocatorCodecError,
    Metadata,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
    decode_local_media_locator,
)
from movix.core._clip import (
    AudioElement,
    Clip,
    SubtitleElement,
    VideoElement,
)
from movix.core._project import Project, Sequence as ProjectSequence
from movix.core._timeline import Timeline

SIMPLE_PLAN_SCHEMA = "movix.plan.v0.1"

_EnumValue = TypeVar("_EnumValue", bound=Enum)


def compile_simple_plan(
    plan: object,
    *,
    sequence_id: str,
    sequence_name: str,
    program_settings: ProgramSettings,
    project_document_context: ProjectDocumentContext,
) -> Project:
    if not isinstance(project_document_context, ProjectDocumentContext):
        raise TypeError(
            "project_document_context must be a ProjectDocumentContext"
        )
    root = _mapping(plan, "plan", ErrorCode.INVALID_PROJECT)
    schema = _str(
        _required(root, "schema", "schema", ErrorCode.INVALID_PROJECT),
        "schema",
        ErrorCode.INVALID_PROJECT,
    )
    if schema != SIMPLE_PLAN_SCHEMA:
        raise CoreError(
            ErrorCode.UNSUPPORTED_OPERATION,
            "Unsupported Simple Plan schema",
            path="schema",
            details={"schema": schema, "supported_schema": SIMPLE_PLAN_SCHEMA},
        )

    timeline_data = _required(
        root, "timeline", "timeline", ErrorCode.INVALID_PROJECT
    )
    asset_values = tuple(
        _sequence(
            _required(root, "assets", "assets", ErrorCode.INVALID_PROJECT),
            "assets",
            ErrorCode.INVALID_PROJECT,
        )
    )
    asset_targets = tuple(
        _decode_asset_target(
            asset_data,
            f"assets[{asset_index}]",
            project_document_context=project_document_context,
        )
        for asset_index, asset_data in enumerate(asset_values)
    )

    project = _create_project(
        _required(root, "project", "project", ErrorCode.INVALID_PROJECT),
        timeline_data=timeline_data,
        sequence_id=sequence_id,
        sequence_name=sequence_name,
        program_settings=program_settings,
    )

    for asset_index, (asset_data, target) in enumerate(
        zip(asset_values, asset_targets, strict=True)
    ):
        _add_asset(
            project,
            asset_data,
            f"assets[{asset_index}]",
            semantic_media_target=target,
        )

    _compile_timeline(
        project,
        timeline_data,
    )
    project.validate()
    return project


def _create_project(
    data: object,
    *,
    timeline_data: object,
    sequence_id: str,
    sequence_name: str,
    program_settings: ProgramSettings,
) -> Project:
    project = _mapping(data, "project", ErrorCode.INVALID_PROJECT)
    timeline = _mapping(timeline_data, "timeline", ErrorCode.INVALID_TIMELINE)
    timeline_id = _str(
        _required(timeline, "id", "timeline.id", ErrorCode.INVALID_TIMELINE),
        "timeline.id",
        ErrorCode.INVALID_TIMELINE,
    )
    plan_edit_rate = _rate(
        _required(
            timeline,
            "edit_rate",
            "timeline.edit_rate",
            ErrorCode.INVALID_TIMELINE,
        ),
        "timeline.edit_rate",
    )
    if not isinstance(program_settings, ProgramSettings):
        raise TypeError("program_settings must be a ProgramSettings")
    if plan_edit_rate != program_settings.edit_rate:
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Simple Plan edit rate must match ProgramSettings edit rate",
            path="timeline.edit_rate",
        )
    project_id = _str(
        _required(project, "id", "project.id", ErrorCode.INVALID_PROJECT),
        "project.id",
        ErrorCode.INVALID_PROJECT,
    )
    project_name = _str(
            _required(project, "name", "project.name", ErrorCode.INVALID_PROJECT),
            "project.name",
            ErrorCode.INVALID_PROJECT,
        )
    return Project(
        id=project_id,
        name=project_name,
        sequence=ProjectSequence(
            id=sequence_id,
            name=sequence_name,
            timeline_id=timeline_id,
            program_settings=program_settings,
        ),
        timeline=Timeline(
            id=timeline_id,
            name=_str(
                _required(
                    timeline, "name", "timeline.name", ErrorCode.INVALID_TIMELINE
                ),
                "timeline.name",
                ErrorCode.INVALID_TIMELINE,
            ),
            metadata=_metadata(timeline.get("metadata"), "timeline.metadata"),
        ),
        metadata=_metadata(project.get("metadata"), "project.metadata"),
    )


def _add_asset(
    project: Project,
    data: object,
    path: str,
    *,
    semantic_media_target: LocalSemanticMediaTarget,
) -> None:
    asset = _mapping(data, path, ErrorCode.INVALID_ASSET)
    streams = [
        _parse_stream(stream_data, f"{path}.streams[{stream_index}]")
        for stream_index, stream_data in enumerate(
            _sequence(
                _required(
                    asset,
                    "streams",
                    f"{path}.streams",
                    ErrorCode.INVALID_ASSET,
                ),
                f"{path}.streams",
                ErrorCode.INVALID_ASSET,
            )
        )
    ]
    project.add_asset(
        asset_id=_str(
            _required(asset, "id", f"{path}.id", ErrorCode.INVALID_ASSET),
            f"{path}.id",
            ErrorCode.INVALID_ASSET,
        ),
        name=_str(
            _required(asset, "name", f"{path}.name", ErrorCode.INVALID_ASSET),
            f"{path}.name",
            ErrorCode.INVALID_ASSET,
        ),
        semantic_media_target=semantic_media_target,
        expected_media_baseline=None,
        streams=streams,
        metadata=_metadata(asset.get("metadata"), f"{path}.metadata"),
    )


def _decode_asset_target(
    data: object,
    path: str,
    *,
    project_document_context: ProjectDocumentContext,
) -> LocalSemanticMediaTarget:
    asset = _mapping(data, path, ErrorCode.INVALID_ASSET)
    locator_path = f"{path}.uri"
    locator = _asset_locator(asset, locator_path)
    try:
        ProjectDocumentContext(
            project_document_context.path_flavor,
            project_document_context.document_path,
        )
    except MediaLocatorCodecError as error:
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "Simple Plan project document context is invalid",
            path=locator_path,
            details={"locator_reason": "context_invalid"},
        ) from error
    try:
        target = decode_local_media_locator(locator, project_document_context)
    except MediaLocatorCodecError as error:
        raise CoreError(
            ErrorCode.INVALID_ASSET,
            "Simple Plan media locator could not be decoded",
            path=locator_path,
            details={"locator_reason": _locator_error_reason(error)},
        ) from error
    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("Core decoder returned an invalid semantic media target")
    return target


def _asset_locator(asset: Mapping[str, object], path: str) -> str:
    if "uri" not in asset:
        _raise_invalid_locator(path, "Simple Plan Asset URI is required")
    locator = asset["uri"]
    if not isinstance(locator, str) or not locator.strip():
        _raise_invalid_locator(path, "Simple Plan Asset URI must be non-empty")
    return locator


def _raise_invalid_locator(path: str, message: str) -> NoReturn:
    raise CoreError(
        ErrorCode.INVALID_ASSET,
        message,
        path=path,
        details={"locator_reason": "locator_invalid"},
    )


def _locator_error_reason(error: MediaLocatorCodecError) -> str:
    if error.reason == "unsupported_locator":
        return "unsupported_locator"
    if error.field in {
        "document_path",
        "path_flavor",
        "source_context",
        "target_context",
    } or error.reason in {
        "document_context_missing",
        "unsupported_path_flavor",
        "context_path_flavor_mismatch",
        "invalid_document_uri",
    }:
        return "context_invalid"
    return "locator_invalid"


def _parse_stream(data: object, path: str) -> VideoStream | AudioStream:
    stream = _mapping(data, path, ErrorCode.INVALID_ASSET)
    stream_id = _str(
        _required(stream, "id", f"{path}.id", ErrorCode.INVALID_ASSET),
        f"{path}.id",
        ErrorCode.INVALID_ASSET,
    )
    kind = _enum(
        StreamKind,
        _required(stream, "kind", f"{path}.kind", ErrorCode.INVALID_ASSET),
        f"{path}.kind",
        ErrorCode.INVALID_ASSET,
    )
    duration = _optional_time(stream.get("duration"), f"{path}.duration")
    metadata = _metadata(stream.get("metadata"), f"{path}.metadata")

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


def _compile_timeline(project: Project, data: object) -> None:
    timeline_data = _mapping(data, "timeline", ErrorCode.INVALID_TIMELINE)
    timeline = project.timeline

    editor = project.edit_timeline(timeline.id)
    for track_index, track_data in enumerate(
        _sequence(
            _required(
                timeline_data,
                "tracks",
                "timeline.tracks",
                ErrorCode.INVALID_TIMELINE,
            ),
            "timeline.tracks",
            ErrorCode.INVALID_TIMELINE,
        )
    ):
        _add_track(editor, track_data, f"timeline.tracks[{track_index}]")

    for item_index, item_data in enumerate(
        _sequence(
            _required(
                timeline_data,
                "items",
                "timeline.items",
                ErrorCode.INVALID_TIMELINE,
            ),
            "timeline.items",
            ErrorCode.INVALID_TIMELINE,
        )
    ):
        _insert_item(editor, item_data, f"timeline.items[{item_index}]")

def _add_track(editor: object, data: object, path: str) -> None:
    track = _mapping(data, path, ErrorCode.INVALID_TRACK)
    plan_kind = _str(
        _required(track, "kind", f"{path}.kind", ErrorCode.INVALID_TRACK),
        f"{path}.kind",
        ErrorCode.INVALID_TRACK,
    )
    if plan_kind in ("video", "audio", "media"):
        kind = TrackKind.MEDIA
    elif plan_kind == "subtitle":
        kind = TrackKind.SUBTITLE
    else:
        raise CoreError(
            ErrorCode.INVALID_TRACK,
            "Simple Plan track kind must be video, audio, media or subtitle",
            path=f"{path}.kind",
            details={"value": plan_kind},
        )
    editor.add_track(  # type: ignore[attr-defined]
        track_id=_str(
            _required(track, "id", f"{path}.id", ErrorCode.INVALID_TRACK),
            f"{path}.id",
            ErrorCode.INVALID_TRACK,
        ),
        name=_str(
            _required(track, "name", f"{path}.name", ErrorCode.INVALID_TRACK),
            f"{path}.name",
            ErrorCode.INVALID_TRACK,
        ),
        kind=kind,
        metadata=_metadata(track.get("metadata"), f"{path}.metadata"),
    )


def _insert_item(editor: object, data: object, path: str) -> None:
    item = _mapping(data, path, ErrorCode.INVALID_CLIP)
    item_type = _str(
        _required(item, "type", f"{path}.type", ErrorCode.INVALID_CLIP),
        f"{path}.type",
        ErrorCode.INVALID_CLIP,
    )
    if item_type == "media":
        _insert_media_item(editor, item, path)
        return
    if item_type == "text":
        _insert_text_item(editor, item, path)
        return
    raise CoreError(
        ErrorCode.INVALID_CLIP,
        "Simple Plan item type must be media or text",
        path=f"{path}.type",
        details={"type": item_type},
    )


def _insert_media_item(
    editor: object, item: Mapping[str, object], path: str
) -> None:
    duration = _time(
        _required(item, "duration", f"{path}.duration", ErrorCode.INVALID_CLIP),
        f"{path}.duration",
    )
    source_start = _time(
        _required(
            item,
            "source_start",
            f"{path}.source_start",
            ErrorCode.INVALID_CLIP,
        ),
        f"{path}.source_start",
    )
    track_id = _str(
        _required(item, "track_id", f"{path}.track_id", ErrorCode.INVALID_CLIP),
        f"{path}.track_id",
        ErrorCode.INVALID_CLIP,
    )
    asset_id = _str(
        _required(item, "asset_id", f"{path}.asset_id", ErrorCode.INVALID_CLIP),
        f"{path}.asset_id",
        ErrorCode.INVALID_CLIP,
    )
    stream_id = _str(
        _required(item, "stream_id", f"{path}.stream_id", ErrorCode.INVALID_CLIP),
        f"{path}.stream_id",
        ErrorCode.INVALID_CLIP,
    )
    at = _time(
        _required(
            item,
            "timeline_start",
            f"{path}.timeline_start",
            ErrorCode.INVALID_CLIP,
        ),
        f"{path}.timeline_start",
    )
    clip_id = _str(
        _required(item, "id", f"{path}.id", ErrorCode.INVALID_CLIP),
        f"{path}.id",
        ErrorCode.INVALID_CLIP,
    )
    name = _optional_str(item.get("name"), f"{path}.name", default="")
    local_range = TimeRange(start=Time.zero(), duration=duration)
    source_range = TimeRange(start=source_start, duration=duration)
    element_id = f"{clip_id}-element"
    stream = editor.project.get_asset(asset_id).get_stream(  # type: ignore[attr-defined]
        stream_id
    )
    if isinstance(stream, VideoStream):
        element = VideoElement(
            element_id,
            asset_id,
            stream_id,
            source_range,
            local_range,
            _enum(
                ConformPolicy,
                item.get("conform", ConformPolicy.NONE.value),
                f"{path}.conform",
                ErrorCode.UNSUPPORTED_CONFORM,
            ),
        )
    else:
        element = AudioElement(
            element_id,
            asset_id,
            stream_id,
            source_range,
            local_range,
        )
    clip = Clip(
        clip_id,
        name,
        TimeRange(start=at, duration=duration),
        (element,),
        primary_element_id=element_id,
        metadata=_metadata(item.get("metadata"), f"{path}.metadata"),
        compositing=(
            ClipCompositing()
            if isinstance(element, VideoElement)
            else None
        ),
        effects=(),
        color=(
            ClipColorAdjustments()
            if isinstance(element, VideoElement)
            else None
        ),
    )
    editor.insert_clip(track_id, clip)  # type: ignore[attr-defined]


def _insert_text_item(
    editor: object, item: Mapping[str, object], path: str
) -> None:
    clip_id = _str(
        _required(item, "id", f"{path}.id", ErrorCode.INVALID_CLIP),
        f"{path}.id",
        ErrorCode.INVALID_CLIP,
    )
    timeline_range = TimeRange(
        start=_time(
            _required(
                item,
                "timeline_start",
                f"{path}.timeline_start",
                ErrorCode.INVALID_CLIP,
            ),
            f"{path}.timeline_start",
        ),
        duration=_time(
            _required(
                item,
                "duration",
                f"{path}.duration",
                ErrorCode.INVALID_CLIP,
            ),
            f"{path}.duration",
        ),
    )
    element = SubtitleElement(
        f"{clip_id}-element",
        _str(
            _required(item, "text", f"{path}.text", ErrorCode.INVALID_CLIP),
            f"{path}.text",
            ErrorCode.INVALID_CLIP,
        ),
        TimeRange(start=Time.zero(), duration=timeline_range.duration),
    )
    clip = Clip(
        clip_id,
        _optional_str(item.get("name"), f"{path}.name", default=""),
        timeline_range,
        (element,),
        primary_element_id=element.id,
        metadata=_metadata(item.get("metadata"), f"{path}.metadata"),
    )
    editor.insert_clip(  # type: ignore[attr-defined]
        _str(
            _required(item, "track_id", f"{path}.track_id", ErrorCode.INVALID_CLIP),
            f"{path}.track_id",
            ErrorCode.INVALID_CLIP,
        ),
        clip,
    )


def _required(
    data: Mapping[str, object], key: str, path: str, error_code: ErrorCode
) -> object:
    if key not in data:
        raise CoreError(
            error_code,
            "Simple Plan is missing a required field",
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
            "Simple Plan field must be an object",
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _sequence(value: object, path: str, error_code: ErrorCode) -> Sequence[object]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise CoreError(
            error_code,
            "Simple Plan field must be an array",
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _str(value: object, path: str, error_code: ErrorCode) -> str:
    if not isinstance(value, str):
        raise CoreError(
            error_code,
            "Simple Plan field must be a string",
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _optional_str(
    value: object, path: str, *, default: str
) -> str:
    if value is None:
        return default
    return _str(value, path, ErrorCode.INVALID_CLIP)


def _int(value: object, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Simple Plan integer field must be an integer",
            path=path,
            details={"value_type": type(value).__name__},
        )
    return value


def _optional_int(value: object, path: str) -> int | None:
    if value is None:
        return None
    return _int(value, path)


def _optional_time(value: object, path: str) -> Time | None:
    if value is None:
        return None
    return _time(value, path)


def _time(value: object, path: str) -> Time:
    if isinstance(value, bool) or isinstance(value, float):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "Simple Plan time value must be exact and cannot be bool or float",
            path=path,
            details={"value": repr(value)},
        )
    if isinstance(value, (int, str)):
        return Time.seconds(value)
    if isinstance(value, Mapping):
        return Time(
            value=_int(
                _required(value, "value", f"{path}.value", ErrorCode.INVALID_TIME),
                f"{path}.value",
            ),
            timescale=_int(
                _required(
                    value,
                    "timescale",
                    f"{path}.timescale",
                    ErrorCode.INVALID_TIME,
                ),
                f"{path}.timescale",
            ),
        )
    raise CoreError(
        ErrorCode.INVALID_TIME,
        "Simple Plan time value must be an integer, string, or object",
        path=path,
        details={"value_type": type(value).__name__},
    )


def _optional_rate(value: object, path: str) -> FrameRate | None:
    if value is None:
        return None
    return _rate(value, path)


def _rate(value: object, path: str) -> FrameRate:
    rate = _mapping(value, path, ErrorCode.INVALID_TIME)
    return FrameRate(
        numerator=_int(
            _required(rate, "numerator", f"{path}.numerator", ErrorCode.INVALID_TIME),
            f"{path}.numerator",
        ),
        denominator=_int(rate.get("denominator", 1), f"{path}.denominator"),
    )


def _metadata(value: object, path: str) -> Metadata | None:
    if value is None:
        return None
    return _mapping(value, path, ErrorCode.INVALID_METADATA)


def _enum(
    enum_type: type[_EnumValue],
    value: object,
    path: str,
    error_code: ErrorCode,
) -> _EnumValue:
    raw = _str(value, path, error_code)
    try:
        return enum_type(raw)
    except ValueError as error:
        raise CoreError(
            error_code,
            "Simple Plan field contains an unsupported enum value",
            path=path,
            details={"value": raw},
        ) from error
