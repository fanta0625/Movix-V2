from __future__ import annotations

import json
from os import PathLike
from pathlib import Path

from ._media_locator_codec import (
    ProjectDocumentContext,
    MediaLocatorCodecError,
    _require_source_context,
    decode_legacy_media_locator,
)
from ._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _array,
    _closed_mapping,
    _format_from_core,
    _link_document,
    _metadata_document,
    _parse_link,
    _parse_metadata,
    _parse_program_settings,
    _parse_stream,
    _parse_track_into,
    _rate_document,
    _require_closed_fields,
    _required,
    _stream_document,
    _string,
    _track_document,
)
from ._target_project import Project
from ._target_timeline import Timeline
from ._types import JSONValue
from .errors import CoreError
from .models import Asset


PROJECT_JSON_SCHEMA = "movix.project.v0.3"
PROJECT_JSON_LEGACY_SCHEMAS = (
    "movix.project.v0.2",
    "movix.project.v0.1",
)
PROJECT_JSON_SUPPORTED_SCHEMAS = (
    PROJECT_JSON_SCHEMA,
    *PROJECT_JSON_LEGACY_SCHEMAS,
)

# Private foundations consume these implementation constants while the public
# package exposes the unprefixed v0.3 constants below.
_TARGET_PROJECT_JSON_SCHEMA = PROJECT_JSON_SCHEMA
_TARGET_PROJECT_JSON_LEGACY_SCHEMAS = PROJECT_JSON_LEGACY_SCHEMAS
_TARGET_PROJECT_JSON_SUPPORTED_SCHEMAS = PROJECT_JSON_SUPPORTED_SCHEMAS


def target_project_to_dict(project: Project) -> dict[str, JSONValue]:
    """Existing target v0.3 route retained until the later product cutover."""

    return _target_project_semantic_document(project)


def target_project_from_dict(data: object) -> Project:
    root = _closed_mapping(data, "", None)
    schema = _string(_required(root, "schema", "schema"), "schema")
    if schema == PROJECT_JSON_SCHEMA:
        from ._project_migration import (
            ProjectMigrationError,
            ProjectMigrationErrorCode,
        )

        raise ProjectMigrationError(
            ProjectMigrationErrorCode.PARAMETERS_REQUIRED,
            "Legacy Project JSON requires migrate_legacy_project() with source context",
            path="schema",
            details={"source_schema": schema},
        )
    if schema in PROJECT_JSON_LEGACY_SCHEMAS:
        from ._project_migration import (
            ProjectMigrationError,
            ProjectMigrationErrorCode,
        )

        raise ProjectMigrationError(
            ProjectMigrationErrorCode.PARAMETERS_REQUIRED,
            "Legacy Project JSON requires migrate_legacy_project()",
            path="schema",
            details={"source_schema": schema},
        )
    raise ProjectFormatError(
        ProjectFormatErrorCode.UNSUPPORTED_SCHEMA,
        "Unsupported Project JSON schema",
        path="schema",
        details={
            "schema": schema,
            "supported_schemas": list(PROJECT_JSON_SUPPORTED_SCHEMAS),
        },
    )


def _legacy_target_project_from_dict(
    data: object,
    *,
    source_context: ProjectDocumentContext,
) -> Project:
    """Read the historical v0.3 target shape with explicit source context."""

    try:
        context = _require_source_context(source_context)
    except MediaLocatorCodecError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Legacy target parser requires a valid source context",
            path=error.field,
            details={"reason": error.reason},
            cause_code=error.reason,
            cause_path=error.field,
        ) from error
    root = _closed_mapping(data, "", None)
    schema = _string(_required(root, "schema", "schema"), "schema")
    if schema != PROJECT_JSON_SCHEMA:
        raise ProjectFormatError(
            ProjectFormatErrorCode.UNSUPPORTED_SCHEMA,
            "Legacy target parser accepts only movix.project.v0.3",
            path="schema",
            details={"schema": schema},
        )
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
        project = Project.create(
            name=_string(_required(root, "name", "name"), "name"),
            sequence_name=_string(
                _required(sequence_data, "name", "sequence.name"),
                "sequence.name",
            ),
            timeline_name=_string(
                _required(timeline_data, "name", "timeline.name"),
                "timeline.name",
            ),
            program_settings=_parse_program_settings(
                _required(
                    sequence_data,
                    "program_settings",
                    "sequence.program_settings",
                ),
                "sequence.program_settings",
            ),
            project_id=_string(_required(root, "id", "id"), "id"),
            sequence_id=_string(
                _required(sequence_data, "id", "sequence.id"),
                "sequence.id",
            ),
            timeline_id=timeline_id,
            metadata=_parse_metadata(
                _required(root, "metadata", "metadata"), "metadata"
            ),
        )
        for index, value in enumerate(
            _array(_required(root, "assets", "assets"), "assets")
        ):
            _parse_legacy_target_asset(
                project, value, f"assets[{index}]", context
            )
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
            Timeline(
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


def _parse_legacy_target_asset(
    project: Project,
    value: object,
    path: str,
    source_context: ProjectDocumentContext,
) -> None:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"id", "name", "uri", "metadata", "streams"})
    locator = _string(_required(data, "uri", f"{path}.uri"), f"{path}.uri")
    try:
        target = decode_legacy_media_locator(locator, source_context)
    except MediaLocatorCodecError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Legacy Asset URI could not be decoded",
            path=f"{path}.uri",
            details={"reason": error.reason},
            cause_code=error.reason,
            cause_path=f"{path}.uri",
        ) from error
    streams = tuple(
        _parse_stream(item, f"{path}.streams[{index}]")
        for index, item in enumerate(
            _array(_required(data, "streams", f"{path}.streams"), f"{path}.streams")
        )
    )
    project.add_asset(
        asset_id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
        name=_string(_required(data, "name", f"{path}.name"), f"{path}.name"),
        semantic_media_target=target,
        expected_media_baseline=None,
        streams=streams,
        metadata=_parse_metadata(
            _required(data, "metadata", f"{path}.metadata"),
            f"{path}.metadata",
        ),
    )


def save_target_project_json(project: Project, path: str | PathLike[str]) -> None:
    payload = _target_project_pretty_bytes(project)
    with Path(path).open("wb") as stream:
        stream.write(payload)


def load_target_project_json(path: str | PathLike[str]) -> Project:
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
    return target_project_from_dict(data)


def _raise_invalid_constant(value: str) -> None:
    raise ProjectFormatError(
        ProjectFormatErrorCode.INVALID_JSON,
        "Project JSON contains a non-finite numeric constant",
        details={"value": value},
    )


def _target_project_pretty_bytes(project: Project) -> bytes:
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
    project: Project,
) -> dict[str, JSONValue]:
    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    project.validate()
    settings = project.sequence.program_settings
    canvas = settings.canvas
    return {
        "schema": PROJECT_JSON_SCHEMA,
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
