from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from copy import deepcopy
from enum import Enum
from fractions import Fraction
from math import gcd, isfinite
from os import PathLike
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from ._sequence_program import ProgramCanvas, ProgramSettings
from ._target_project import _TargetProject
from ._types import EntityId, JSONValue, Metadata
from ._validation import validate_metadata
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
    TextClip,
    Track,
    VideoDisplayTransform,
    VideoStream,
)
from .time import FrameRate, Time, TimeRange

if TYPE_CHECKING:
    from ._project_migration import ProjectMigrationIntent


_TARGET_PROJECT_JSON_SCHEMA = "movix.project.v0.3"
_TARGET_PROJECT_JSON_LEGACY_SCHEMAS = (
    "movix.project.v0.2",
    "movix.project.v0.1",
)
_TARGET_PROJECT_JSON_SUPPORTED_SCHEMAS = (
    _TARGET_PROJECT_JSON_SCHEMA,
    *_TARGET_PROJECT_JSON_LEGACY_SCHEMAS,
)


class ProjectFormatErrorCode(str, Enum):
    INVALID_JSON = "project_format_invalid_json"
    UNSUPPORTED_SCHEMA = "project_format_unsupported_schema"
    MISSING_FIELD = "project_format_missing_field"
    UNKNOWN_FIELD = "project_format_unknown_field"
    INVALID_FIELD = "project_format_invalid_field"
    REFERENCE_ERROR = "project_format_reference_error"
    MODEL_INVALID = "project_format_model_invalid"


class ProjectFormatError(Exception):
    def __init__(
        self,
        code: ProjectFormatErrorCode,
        message: str,
        *,
        path: str | None = None,
        entity_id: EntityId | None = None,
        details: Mapping[str, JSONValue] | None = None,
        cause_code: str | None = None,
        cause_path: str | None = None,
    ) -> None:
        super().__init__(message)
        if not isinstance(code, ProjectFormatErrorCode):
            raise TypeError("code must be a ProjectFormatErrorCode")
        if not isinstance(message, str):
            raise TypeError("message must be a string")
        self.code = code
        self.message = message
        self.path = path
        self.entity_id = entity_id
        self._details = dict(_freeze_json_details(details))
        self.cause_code = cause_code
        self.cause_path = cause_path

    @property
    def details(self) -> Mapping[str, JSONValue]:
        return MappingProxyType(deepcopy(self._details))


def target_project_to_dict(project: _TargetProject) -> dict[str, JSONValue]:
    return _target_project_semantic_document(project)


def target_project_from_dict(
    data: object,
    *,
    legacy_migration: ProjectMigrationIntent | None = None,
) -> _TargetProject:
    root = _closed_mapping(data, "", None)
    schema = _string(_required(root, "schema", "schema"), "schema")
    if schema == _TARGET_PROJECT_JSON_SCHEMA:
        if legacy_migration is not None:
            from ._project_migration import (
                ProjectMigrationError,
                ProjectMigrationErrorCode,
            )

            raise ProjectMigrationError(
                ProjectMigrationErrorCode.PARAMETER_INVALID,
                "legacy_migration is not accepted for a v0.3 Project",
                path="legacy_migration",
            )
        return _parse_target_project(root)
    if schema in _TARGET_PROJECT_JSON_LEGACY_SCHEMAS:
        from ._project_migration import (
            ProjectMigrationError,
            ProjectMigrationErrorCode,
            migrate_legacy_project,
        )

        if legacy_migration is None:
            raise ProjectMigrationError(
                ProjectMigrationErrorCode.PARAMETERS_REQUIRED,
                "Legacy Project JSON requires an explicit migration intent",
                path="legacy_migration",
                details={"source_schema": schema},
            )
        return migrate_legacy_project(data, intent=legacy_migration).project
    raise ProjectFormatError(
        ProjectFormatErrorCode.UNSUPPORTED_SCHEMA,
        "Unsupported Project JSON schema",
        path="schema",
        details={
            "schema": schema,
            "supported_schemas": list(_TARGET_PROJECT_JSON_SUPPORTED_SCHEMAS),
        },
    )


def save_target_project_json(
    project: _TargetProject, path: str | PathLike[str]
) -> None:
    payload = _target_project_pretty_bytes(project)
    with Path(path).open("wb") as stream:
        stream.write(payload)


def load_target_project_json(
    path: str | PathLike[str],
    *,
    legacy_migration: ProjectMigrationIntent | None = None,
) -> _TargetProject:
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8")
        data = json.loads(
            text,
            parse_constant=lambda value: (_raise_invalid_constant(value)),
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_JSON,
            "Project JSON bytes are not valid UTF-8 JSON",
            details={"message": str(error)},
        ) from error
    return target_project_from_dict(data, legacy_migration=legacy_migration)


def _raise_invalid_constant(value: str) -> None:
    raise ProjectFormatError(
        ProjectFormatErrorCode.INVALID_JSON,
        "Project JSON contains a non-finite numeric constant",
        details={"value": value},
    )


def _target_project_pretty_bytes(project: _TargetProject) -> bytes:
    document = _target_project_semantic_document(project)
    return (
        json.dumps(
            document,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")


def _target_project_semantic_document(
    project: _TargetProject,
) -> dict[str, JSONValue]:
    if not isinstance(project, _TargetProject):
        raise TypeError("project must be a _TargetProject")
    project.validate()
    settings = project.sequence.program_settings
    canvas = settings.canvas
    return {
        "schema": _TARGET_PROJECT_JSON_SCHEMA,
        "id": project.id,
        "name": project.name,
        "metadata": _metadata_document(project.metadata),
        "assets": [_asset_document(asset) for asset in project.assets],
        "sequence": {
            "id": project.sequence.id,
            "name": project.sequence.name,
            "timeline_id": project.sequence.timeline_id,
            "program_settings": {
                "edit_rate": _rate_document(settings.edit_rate),
                "canvas": {
                    "width_pixels": canvas.width_pixels,
                    "height_pixels": canvas.height_pixels,
                    "pixel_aspect_ratio": {
                        "numerator": canvas.pixel_aspect_ratio.numerator,
                        "denominator": canvas.pixel_aspect_ratio.denominator,
                    },
                },
            },
        },
        "timeline": {
            "id": project.timeline.id,
            "name": project.timeline.name,
            "metadata": _metadata_document(project.timeline.metadata),
            "tracks": [_track_document(track) for track in project.timeline.tracks],
            "av_clip_links": [
                _link_document(link) for link in project.timeline.av_clip_links
            ],
        },
    }


def _asset_document(asset: Asset) -> dict[str, JSONValue]:
    return {
        "id": asset.id,
        "name": asset.name,
        "uri": asset.uri,
        "metadata": _metadata_document(asset.metadata),
        "streams": [_stream_document(stream) for stream in asset.streams],
    }


def _stream_document(stream: VideoStream | AudioStream) -> dict[str, JSONValue]:
    result: dict[str, JSONValue] = {
        "kind": stream.kind.value,
        "id": stream.id,
        "duration": (
            None if stream.duration is None else _time_document(stream.duration)
        ),
        "presentation_offset": _time_document(stream.presentation_offset),
    }
    if isinstance(stream, VideoStream):
        result["frame_rate_mode"] = stream.frame_rate_mode.value
        result["frame_rate"] = (
            None if stream.frame_rate is None else _rate_document(stream.frame_rate)
        )
        result["display_transform"] = {
            "rotation_degrees_cw": stream.display_transform.rotation_degrees_cw,
            "mirrored_horizontally": (
                stream.display_transform.mirrored_horizontally
            ),
        }
    else:
        result["sample_rate"] = stream.sample_rate
    result["binding"] = _binding_document(stream.binding)
    result["metadata"] = _metadata_document(stream.metadata)
    return result


def _binding_document(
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


def _track_document(track: Track) -> dict[str, JSONValue]:
    return {
        "id": track.id,
        "name": track.name,
        "kind": track.kind.value,
        "metadata": _metadata_document(track.metadata),
        "items": [_item_document(item) for item in track.items],
    }


def _item_document(item: MediaClip | TextClip) -> dict[str, JSONValue]:
    if isinstance(item, MediaClip):
        return {
            "type": "media",
            "id": item.id,
            "name": item.name,
            "asset_id": item.asset_id,
            "stream_id": item.stream_id,
            "source_range": _range_document(item.source_range),
            "timeline_range": _range_document(item.timeline_range),
            "conform": item.conform.value,
            "metadata": _metadata_document(item.metadata),
        }
    return {
        "type": "text",
        "id": item.id,
        "name": item.name,
        "text": item.text,
        "timeline_range": _range_document(item.timeline_range),
        "metadata": _metadata_document(item.metadata),
    }


def _link_document(link: AVClipLink) -> dict[str, JSONValue]:
    return {
        "id": link.id,
        "video_clip_id": link.video_clip_id,
        "audio_clip_id": link.audio_clip_id,
    }


def _time_document(value: Time) -> dict[str, JSONValue]:
    return {"value": value.value, "timescale": value.timescale}


def _rate_document(value: FrameRate) -> dict[str, JSONValue]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _range_document(value: TimeRange) -> dict[str, JSONValue]:
    return {
        "start": _time_document(value.start),
        "duration": _time_document(value.duration),
    }


def _metadata_document(value: Metadata) -> dict[str, JSONValue]:
    return {
        key: _sorted_json(value[key])
        for key in sorted(value)
    }


def _sorted_json(value: JSONValue) -> JSONValue:
    if isinstance(value, dict) or isinstance(value, Mapping):
        return {key: _sorted_json(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_sorted_json(item) for item in value]
    return deepcopy(value)


def _parse_target_project(root: Mapping[str, object]) -> _TargetProject:
    _require_closed_fields(
        root,
        "",
        {"schema", "id", "name", "metadata", "assets", "sequence", "timeline"},
    )
    try:
        sequence_data = _closed_mapping(
            _required(root, "sequence", "sequence"), "sequence", None
        )
        _require_closed_fields(
            sequence_data,
            "sequence",
            {"id", "name", "timeline_id", "program_settings"},
        )
        settings = _parse_program_settings(
            _required(
                sequence_data,
                "program_settings",
                "sequence.program_settings",
            ),
            "sequence.program_settings",
        )
        timeline_data = _closed_mapping(
            _required(root, "timeline", "timeline"), "timeline", None
        )
        _require_closed_fields(
            timeline_data,
            "timeline",
            {"id", "name", "metadata", "tracks", "av_clip_links"},
        )
        sequence_timeline_id = _string(
            _required(sequence_data, "timeline_id", "sequence.timeline_id"),
            "sequence.timeline_id",
        )
        timeline_id = _string(
            _required(timeline_data, "id", "timeline.id"), "timeline.id"
        )
        if sequence_timeline_id != timeline_id:
            raise ProjectFormatError(
                ProjectFormatErrorCode.REFERENCE_ERROR,
                "Sequence timeline_id does not match the target Timeline",
                path="sequence.timeline_id",
                entity_id=sequence_timeline_id,
                details={"timeline_id": timeline_id},
            )
        project = _TargetProject.create(
            name=_string(_required(root, "name", "name"), "name"),
            sequence_name=_string(
                _required(sequence_data, "name", "sequence.name"),
                "sequence.name",
            ),
            timeline_name=_string(
                _required(timeline_data, "name", "timeline.name"),
                "timeline.name",
            ),
            program_settings=settings,
            project_id=_string(_required(root, "id", "id"), "id"),
            sequence_id=_string(
                _required(sequence_data, "id", "sequence.id"), "sequence.id"
            ),
            timeline_id=timeline_id,
            metadata=_parse_metadata(
                _required(root, "metadata", "metadata"), "metadata"
            ),
        )
        for index, value in enumerate(
            _array(_required(root, "assets", "assets"), "assets")
        ):
            _parse_asset_into(project, value, f"assets[{index}]")

        editor = project.edit_timeline(timeline_id)
        for index, value in enumerate(
            _array(
                _required(timeline_data, "tracks", "timeline.tracks"),
                "timeline.tracks",
            )
        ):
            _parse_track_into(project, editor, value, f"timeline.tracks[{index}]")
        for index, value in enumerate(
            _array(
                _required(
                    timeline_data,
                    "av_clip_links",
                    "timeline.av_clip_links",
                ),
                "timeline.av_clip_links",
            )
        ):
            link = _parse_link(value, f"timeline.av_clip_links[{index}]")
            editor.link_av_clips(
                link_id=link.id,
                video_clip_id=link.video_clip_id,
                audio_clip_id=link.audio_clip_id,
            )
        project._replace_timeline(
            project.timeline.__class__(
                id=project.timeline.id,
                name=project.timeline.name,
                tracks=project.timeline.tracks,
                metadata=_parse_metadata(
                    _required(timeline_data, "metadata", "timeline.metadata"),
                    "timeline.metadata",
                ),
                av_clip_links=project.timeline.av_clip_links,
            )
        )
        project.validate()
        return project
    except ProjectFormatError:
        raise
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_program_settings(value: object, path: str) -> ProgramSettings:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"edit_rate", "canvas"})
    canvas_path = f"{path}.canvas"
    canvas = _closed_mapping(
        _required(data, "canvas", canvas_path), canvas_path, None
    )
    _require_closed_fields(
        canvas,
        canvas_path,
        {"width_pixels", "height_pixels", "pixel_aspect_ratio"},
    )
    ratio_path = f"{canvas_path}.pixel_aspect_ratio"
    ratio = _closed_mapping(
        _required(canvas, "pixel_aspect_ratio", ratio_path), ratio_path, None
    )
    _require_closed_fields(ratio, ratio_path, {"numerator", "denominator"})
    numerator = _positive_int(
        _required(ratio, "numerator", f"{ratio_path}.numerator"),
        f"{ratio_path}.numerator",
    )
    denominator = _positive_int(
        _required(ratio, "denominator", f"{ratio_path}.denominator"),
        f"{ratio_path}.denominator",
    )
    if gcd(numerator, denominator) != 1:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Pixel aspect ratio must be in canonical reduced form",
            path=ratio_path,
        )
    return ProgramSettings(
        edit_rate=_parse_rate(
            _required(data, "edit_rate", f"{path}.edit_rate"),
            f"{path}.edit_rate",
        ),
        canvas=ProgramCanvas(
            _positive_int(
                _required(canvas, "width_pixels", f"{canvas_path}.width_pixels"),
                f"{canvas_path}.width_pixels",
            ),
            _positive_int(
                _required(
                    canvas, "height_pixels", f"{canvas_path}.height_pixels"
                ),
                f"{canvas_path}.height_pixels",
            ),
            Fraction(numerator, denominator),
        ),
    )


def _parse_asset_into(
    project: _TargetProject, value: object, path: str
) -> None:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"id", "name", "uri", "metadata", "streams"})
    streams = tuple(
        _parse_stream(item, f"{path}.streams[{index}]")
        for index, item in enumerate(
            _array(_required(data, "streams", f"{path}.streams"), f"{path}.streams")
        )
    )
    project.add_asset(
        asset_id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
        name=_string(_required(data, "name", f"{path}.name"), f"{path}.name"),
        uri=_string(_required(data, "uri", f"{path}.uri"), f"{path}.uri"),
        streams=streams,
        metadata=_parse_metadata(
            _required(data, "metadata", f"{path}.metadata"),
            f"{path}.metadata",
        ),
    )


def _parse_stream(value: object, path: str) -> VideoStream | AudioStream:
    data = _closed_mapping(value, path, None)
    kind = _parse_enum(
        StreamKind,
        _required(data, "kind", f"{path}.kind"),
        f"{path}.kind",
    )
    common = {"kind", "id", "duration", "presentation_offset", "binding", "metadata"}
    if kind == StreamKind.VIDEO:
        _require_closed_fields(
            data,
            path,
            common | {"frame_rate_mode", "frame_rate", "display_transform"},
        )
        frame_rate_value = _required(data, "frame_rate", f"{path}.frame_rate")
        return VideoStream(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            duration=_parse_optional_time(
                _required(data, "duration", f"{path}.duration"),
                f"{path}.duration",
            ),
            frame_rate=(
                None
                if frame_rate_value is None
                else _parse_rate(frame_rate_value, f"{path}.frame_rate")
            ),
            presentation_offset=_parse_time(
                _required(
                    data,
                    "presentation_offset",
                    f"{path}.presentation_offset",
                ),
                f"{path}.presentation_offset",
            ),
            frame_rate_mode=_parse_enum(
                VideoFrameRateMode,
                _required(data, "frame_rate_mode", f"{path}.frame_rate_mode"),
                f"{path}.frame_rate_mode",
            ),
            display_transform=_parse_display_transform(
                _required(
                    data,
                    "display_transform",
                    f"{path}.display_transform",
                ),
                f"{path}.display_transform",
            ),
            binding=_parse_binding(
                _required(data, "binding", f"{path}.binding"),
                f"{path}.binding",
            ),
            metadata=_parse_metadata(
                _required(data, "metadata", f"{path}.metadata"),
                f"{path}.metadata",
            ),
        )
    _require_closed_fields(data, path, common | {"sample_rate"})
    sample_rate = _required(data, "sample_rate", f"{path}.sample_rate")
    return AudioStream(
        id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
        duration=_parse_optional_time(
            _required(data, "duration", f"{path}.duration"), f"{path}.duration"
        ),
        sample_rate=(
            None if sample_rate is None else _positive_int(sample_rate, f"{path}.sample_rate")
        ),
        presentation_offset=_parse_time(
            _required(data, "presentation_offset", f"{path}.presentation_offset"),
            f"{path}.presentation_offset",
        ),
        binding=_parse_binding(
            _required(data, "binding", f"{path}.binding"), f"{path}.binding"
        ),
        metadata=_parse_metadata(
            _required(data, "metadata", f"{path}.metadata"), f"{path}.metadata"
        ),
    )


def _parse_track_into(
    project: _TargetProject, editor: object, value: object, path: str
) -> None:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"id", "name", "kind", "metadata", "items"})
    track = editor.add_track(
        track_id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
        name=_string(_required(data, "name", f"{path}.name"), f"{path}.name"),
        kind=_parse_enum(
            TrackKind,
            _required(data, "kind", f"{path}.kind"),
            f"{path}.kind",
        ),
        metadata=_parse_metadata(
            _required(data, "metadata", f"{path}.metadata"), f"{path}.metadata"
        ),
    )
    for index, item in enumerate(
        _array(_required(data, "items", f"{path}.items"), f"{path}.items")
    ):
        _parse_item_into(project, editor, track.id, item, f"{path}.items[{index}]")


def _parse_item_into(
    project: _TargetProject,
    editor: object,
    track_id: EntityId,
    value: object,
    path: str,
) -> None:
    data = _closed_mapping(value, path, None)
    item_type = _string(_required(data, "type", f"{path}.type"), f"{path}.type")
    if item_type == "media":
        _require_closed_fields(
            data,
            path,
            {
                "type", "id", "name", "asset_id", "stream_id", "source_range",
                "timeline_range", "conform", "metadata",
            },
        )
        editor.insert_media_clip(
            track_id=track_id,
            asset_id=_string(
                _required(data, "asset_id", f"{path}.asset_id"), f"{path}.asset_id"
            ),
            stream_id=_string(
                _required(data, "stream_id", f"{path}.stream_id"), f"{path}.stream_id"
            ),
            at=_parse_range(
                _required(data, "timeline_range", f"{path}.timeline_range"),
                f"{path}.timeline_range",
            ).start,
            source_range=_parse_range(
                _required(data, "source_range", f"{path}.source_range"),
                f"{path}.source_range",
            ),
            name=_string(_required(data, "name", f"{path}.name"), f"{path}.name"),
            conform=_parse_enum(
                ConformPolicy,
                _required(data, "conform", f"{path}.conform"),
                f"{path}.conform",
            ),
            clip_id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            metadata=_parse_metadata(
                _required(data, "metadata", f"{path}.metadata"), f"{path}.metadata"
            ),
        )
        expected_range = _parse_range(
            _required(data, "timeline_range", f"{path}.timeline_range"),
            f"{path}.timeline_range",
        )
        if editor.timeline.get_item(_string(data["id"], f"{path}.id")).timeline_range != expected_range:
            raise ProjectFormatError(
                ProjectFormatErrorCode.MODEL_INVALID,
                "Timeline placement was not preserved while loading",
                path=f"{path}.timeline_range",
            )
        return
    if item_type == "text":
        _require_closed_fields(
            data,
            path,
            {"type", "id", "name", "text", "timeline_range", "metadata"},
        )
        editor.insert_text_clip(
            track_id=track_id,
            text=_string(_required(data, "text", f"{path}.text"), f"{path}.text"),
            timeline_range=_parse_range(
                _required(data, "timeline_range", f"{path}.timeline_range"),
                f"{path}.timeline_range",
            ),
            name=_string(_required(data, "name", f"{path}.name"), f"{path}.name"),
            clip_id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            metadata=_parse_metadata(
                _required(data, "metadata", f"{path}.metadata"), f"{path}.metadata"
            ),
        )
        return
    raise ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        "Timeline item type must be media or text",
        path=f"{path}.type",
        details={"value": item_type},
    )


def _parse_link(value: object, path: str) -> AVClipLink:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"id", "video_clip_id", "audio_clip_id"})
    return AVClipLink(
        id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
        video_clip_id=_string(
            _required(data, "video_clip_id", f"{path}.video_clip_id"),
            f"{path}.video_clip_id",
        ),
        audio_clip_id=_string(
            _required(data, "audio_clip_id", f"{path}.audio_clip_id"),
            f"{path}.audio_clip_id",
        ),
    )


def _parse_display_transform(value: object, path: str) -> VideoDisplayTransform:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"rotation_degrees_cw", "mirrored_horizontally"})
    mirrored = _required(data, "mirrored_horizontally", f"{path}.mirrored_horizontally")
    if not isinstance(mirrored, bool):
        _invalid_field(f"{path}.mirrored_horizontally", mirrored, "boolean")
    return VideoDisplayTransform(
        rotation_degrees_cw=_integer(
            _required(data, "rotation_degrees_cw", f"{path}.rotation_degrees_cw"),
            f"{path}.rotation_degrees_cw",
        ),
        mirrored_horizontally=mirrored,
    )


def _parse_binding(value: object, path: str) -> ContainerStreamBinding | None:
    if value is None:
        return None
    data = _closed_mapping(value, path, None)
    _require_closed_fields(
        data,
        path,
        {"type", "container_stream_index", "kind", "format_stream_id"},
    )
    binding_type = _string(_required(data, "type", f"{path}.type"), f"{path}.type")
    if binding_type != "container_stream":
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Unsupported Stream binding type",
            path=f"{path}.type",
            details={"value": binding_type},
        )
    format_id = _required(data, "format_stream_id", f"{path}.format_stream_id")
    return ContainerStreamBinding(
        container_stream_index=_non_negative_int(
            _required(
                data,
                "container_stream_index",
                f"{path}.container_stream_index",
            ),
            f"{path}.container_stream_index",
        ),
        kind=_parse_enum(
            StreamKind, _required(data, "kind", f"{path}.kind"), f"{path}.kind"
        ),
        format_stream_id=(
            None if format_id is None else _integer(format_id, f"{path}.format_stream_id")
        ),
    )


def _parse_metadata(value: object, path: str) -> Metadata:
    data = _closed_mapping(value, path, None)
    try:
        return validate_metadata(data)
    except CoreError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Project metadata is invalid",
            path=path,
            details={"cause_details": dict(error.details)},
            cause_code=error.code.value,
            cause_path=error.path,
        ) from error


def _parse_optional_time(value: object, path: str) -> Time | None:
    return None if value is None else _parse_time(value, path)


def _parse_time(value: object, path: str) -> Time:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"value", "timescale"})
    return Time(
        _integer(_required(data, "value", f"{path}.value"), f"{path}.value"),
        _positive_int(
            _required(data, "timescale", f"{path}.timescale"),
            f"{path}.timescale",
        ),
    )


def _parse_rate(value: object, path: str) -> FrameRate:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"numerator", "denominator"})
    return FrameRate(
        _positive_int(
            _required(data, "numerator", f"{path}.numerator"),
            f"{path}.numerator",
        ),
        _positive_int(
            _required(data, "denominator", f"{path}.denominator"),
            f"{path}.denominator",
        ),
    )


def _parse_range(value: object, path: str) -> TimeRange:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"start", "duration"})
    return TimeRange(
        start=_parse_time(_required(data, "start", f"{path}.start"), f"{path}.start"),
        duration=_parse_time(
            _required(data, "duration", f"{path}.duration"), f"{path}.duration"
        ),
    )


def _closed_mapping(
    value: object, path: str, fields: set[str] | None
) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        _invalid_field(path or "project", value, "object")
    for key in value:
        if not isinstance(key, str):
            _invalid_field(path or "project", key, "object with string keys")
    if fields is not None:
        _require_closed_fields(value, path, fields)
    return value


def _require_closed_fields(
    data: Mapping[str, object], path: str, allowed: set[str]
) -> None:
    unknown = sorted(key for key in data if key not in allowed)
    if unknown:
        field = unknown[0]
        raise ProjectFormatError(
            ProjectFormatErrorCode.UNKNOWN_FIELD,
            "Project JSON object contains an unknown field",
            path=_join_path(path, field),
            details={"field": field},
        )


def _required(data: Mapping[str, object], key: str, path: str) -> object:
    if key not in data:
        raise ProjectFormatError(
            ProjectFormatErrorCode.MISSING_FIELD,
            "Project JSON is missing a required field",
            path=path,
            details={"field": key},
        )
    return data[key]


def _array(value: object, path: str) -> Sequence[object]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(value, Sequence):
        _invalid_field(path, value, "array")
    return value


def _string(value: object, path: str) -> str:
    if not isinstance(value, str):
        _invalid_field(path, value, "string")
    return value


def _integer(value: object, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _invalid_field(path, value, "integer")
    return value


def _positive_int(value: object, path: str) -> int:
    result = _integer(value, path)
    if result <= 0:
        _invalid_field(path, value, "positive integer")
    return result


def _non_negative_int(value: object, path: str) -> int:
    result = _integer(value, path)
    if result < 0:
        _invalid_field(path, value, "non-negative integer")
    return result


def _parse_enum(enum_type: type[Enum], value: object, path: str) -> object:
    raw = _string(value, path)
    try:
        return enum_type(raw)
    except ValueError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Project JSON field contains an unsupported enum value",
            path=path,
            details={"value": raw},
        ) from error


def _invalid_field(path: str, value: object, expected: str) -> None:
    raise ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        f"Project JSON field must be {expected}",
        path=path,
        details={"value_type": type(value).__name__},
    )


def _join_path(path: str, field: str) -> str:
    return field if not path else f"{path}.{field}"


def _format_from_core(error: CoreError) -> ProjectFormatError:
    if error.message == "Project JSON is missing a required field":
        code = ProjectFormatErrorCode.MISSING_FIELD
    elif error.message.startswith("Project JSON field must be"):
        code = ProjectFormatErrorCode.INVALID_FIELD
    elif error.code == ErrorCode.ENTITY_NOT_FOUND:
        code = ProjectFormatErrorCode.REFERENCE_ERROR
    elif error.code in {
        ErrorCode.INVALID_ID,
        ErrorCode.INVALID_TIME,
        ErrorCode.INVALID_TIME_RANGE,
        ErrorCode.INVALID_METADATA,
    }:
        code = ProjectFormatErrorCode.INVALID_FIELD
    else:
        code = ProjectFormatErrorCode.MODEL_INVALID
    return ProjectFormatError(
        code,
        "Project JSON could not be assembled into a valid target Project",
        path=error.path,
        entity_id=error.entity_id,
        details={"cause_details": dict(error.details)},
        cause_code=error.code.value,
        cause_path=error.path,
    )


def _freeze_json_details(
    details: Mapping[str, JSONValue] | None,
) -> Mapping[str, JSONValue]:
    if details is None:
        return MappingProxyType({})
    if not isinstance(details, Mapping):
        raise TypeError("details must be a mapping")
    active: set[int] = {id(details)}
    cloned: dict[str, JSONValue] = {}
    for key, value in details.items():
        if not isinstance(key, str):
            raise TypeError("details keys must be strings")
        cloned[key] = _clone_finite_json(value, active=active)
    return MappingProxyType(cloned)


def _clone_finite_json(value: object, *, active: set[int]) -> JSONValue:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        if not isfinite(value):
            raise ValueError("details numbers must be finite")
        return value
    if isinstance(value, list):
        marker = id(value)
        if marker in active:
            raise ValueError("details cannot contain cycles")
        active.add(marker)
        try:
            return [_clone_finite_json(item, active=active) for item in value]
        finally:
            active.remove(marker)
    if isinstance(value, Mapping):
        marker = id(value)
        if marker in active:
            raise ValueError("details cannot contain cycles")
        active.add(marker)
        try:
            result: dict[str, JSONValue] = {}
            for key, item in value.items():
                if not isinstance(key, str):
                    raise TypeError("details object keys must be strings")
                result[key] = _clone_finite_json(item, active=active)
            return result
        finally:
            active.remove(marker)
    raise TypeError("details must contain only finite JSON values")
