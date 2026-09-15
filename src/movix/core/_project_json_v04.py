from __future__ import annotations

import json
from collections.abc import Mapping

from ._expected_media_baseline_codec import (
    _ExpectedMediaBaselineCodecError,
    decode_expected_media_baseline,
    encode_expected_media_baseline,
)
from ._media_locator_codec import (
    MediaUriKind,
    ProjectDocumentContext,
    MediaLocatorCodecError,
    decode_v04_locator,
    encode_v04_locator,
)
from ._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _array,
    _closed_mapping,
    _format_from_core,
    _link_document,
    _marker_document,
    _metadata_document,
    _parse_link,
    _parse_marker,
    _parse_metadata,
    _parse_program_settings,
    _parse_stream,
    _parse_track_into,
    _rate_document,
    _required,
    _string,
    _stream_document,
    _track_document,
)
from ._target_project import Project
from ._target_timeline import Timeline
from ._types import JSONValue
from .errors import CoreError
from .models import Asset


PROJECT_JSON_V04_SCHEMA = "movix.project.v0.4"


def target_project_to_v04_dict(
    project: Project,
    *,
    target_context: ProjectDocumentContext,
) -> dict[str, JSONValue]:
    """Build the target-context-dependent v0.4 document value."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    project.validate()
    context = _require_context(target_context, field="target_context")
    assets = [
        _asset_document(asset, index, context)
        for index, asset in enumerate(project.assets)
    ]

    settings = project.sequence.program_settings
    canvas = settings.canvas
    return {
        "schema": PROJECT_JSON_V04_SCHEMA,
        "id": project.id,
        "name": project.name,
        "metadata": _metadata_document(project.metadata),
        "assets": assets,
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
            "markers": [
                _marker_document(marker)
                for marker in project.sequence.markers
            ],
            "main_video_track_id": project.sequence.main_video_track_id,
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


def target_project_to_v04_bytes(
    project: Project,
    *,
    target_context: ProjectDocumentContext,
) -> bytes:
    document = target_project_to_v04_dict(project, target_context=target_context)
    return (
        json.dumps(
            document,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")


def target_project_from_v04_dict(
    data: object,
    *,
    source_context: ProjectDocumentContext,
) -> Project:
    context = _require_context(source_context, field="source_context")
    root = _closed_mapping(data, "", None)
    schema = _string(_required(root, "schema", "schema"), "schema")
    if schema != PROJECT_JSON_V04_SCHEMA:
        raise ProjectFormatError(
            ProjectFormatErrorCode.UNSUPPORTED_SCHEMA,
            "Unsupported Project JSON schema",
            path="schema",
            details={
                "schema": schema,
                "supported_schemas": [PROJECT_JSON_V04_SCHEMA],
            },
        )
    _require_v04_root_fields(root)
    try:
        sequence_data = _closed_mapping(
            _required(root, "sequence", "sequence"), "sequence", None
        )
        _require_fields(
            sequence_data,
            "sequence",
            {
                "id",
                "name",
                "timeline_id",
                "program_settings",
                "markers",
                "main_video_track_id",
            },
        )
        timeline_data = _closed_mapping(
            _required(root, "timeline", "timeline"), "timeline", None
        )
        _require_fields(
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
            markers=tuple(
                _parse_marker(value, f"sequence.markers[{index}]")
                for index, value in enumerate(
                    _array(
                        _required(sequence_data, "markers", "sequence.markers"),
                        "sequence.markers",
                    )
                )
            ),
        )

        for index, value in enumerate(
            _array(_required(root, "assets", "assets"), "assets")
        ):
            _parse_asset_into(project, value, f"assets[{index}]", context)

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
        _parse_main_video_track_into(project, sequence_data)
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


def target_project_from_v04_bytes(
    raw: bytes,
    *,
    source_context: ProjectDocumentContext,
) -> Project:
    if not isinstance(raw, bytes):
        raise TypeError("raw must be bytes")
    try:
        text = raw.decode("utf-8")
        data = json.loads(
            text,
            parse_constant=_raise_invalid_constant,
            object_pairs_hook=_reject_duplicate_json_keys,
        )
    except ProjectFormatError:
        raise
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_JSON,
            "Project JSON bytes are not valid UTF-8 JSON",
            details={"message": str(error)},
        ) from error
    return target_project_from_v04_dict(data, source_context=source_context)


def _asset_document(
    asset: Asset,
    index: int,
    context: ProjectDocumentContext,
) -> dict[str, JSONValue]:
    asset_path = f"assets[{index}]"
    try:
        encoded = encode_v04_locator(asset.semantic_media_target, context)
    except MediaLocatorCodecError as error:
        raise _project_codec_error(error, f"{asset_path}.{error.field}") from error
    try:
        baseline = (
            None
            if asset.expected_media_baseline is None
            else encode_expected_media_baseline(asset.expected_media_baseline)
        )
    except _ExpectedMediaBaselineCodecError as error:
        raise _project_codec_error(
            error, f"{asset_path}.expected_media_baseline"
        ) from error
    return {
        "id": asset.id,
        "name": asset.name,
        "uri_kind": encoded.uri_kind.value,
        "uri": encoded.uri,
        "expected_media_baseline": baseline,
        "confirmed_stream_ids": list(asset.confirmed_stream_ids),
        "metadata": _metadata_document(asset.metadata),
        "streams": [
            _stream_document(stream)
            for stream in asset.streams
        ],
    }


def _parse_asset_into(
    project: Project,
    value: object,
    path: str,
    context: ProjectDocumentContext,
) -> None:
    data = _closed_mapping(value, path, None)
    _require_fields(
        data,
        path,
        {
            "id",
            "name",
            "uri_kind",
            "uri",
            "expected_media_baseline",
            "confirmed_stream_ids",
            "metadata",
            "streams",
        },
    )
    try:
        target = decode_v04_locator(
            _required(data, "uri_kind", f"{path}.uri_kind"),
            _required(data, "uri", f"{path}.uri"),
            context,
        )
    except MediaLocatorCodecError as error:
        raise _project_codec_error(error, f"{path}.{error.field}") from error

    baseline_value = _required(
        data,
        "expected_media_baseline",
        f"{path}.expected_media_baseline",
    )
    if baseline_value is None:
        baseline = None
    else:
        try:
            baseline = decode_expected_media_baseline(baseline_value)
        except _ExpectedMediaBaselineCodecError as error:
            raise _project_codec_error(
                error, f"{path}.expected_media_baseline.{error.field}"
            ) from error
    streams = tuple(
        _parse_stream(item, f"{path}.streams[{index}]")
        for index, item in enumerate(
            _array(_required(data, "streams", f"{path}.streams"), f"{path}.streams")
        )
    )
    confirmed_stream_ids = tuple(
        _string(value, f"{path}.confirmed_stream_ids[{index}]")
        for index, value in enumerate(
            _array(
                _required(
                    data,
                    "confirmed_stream_ids",
                    f"{path}.confirmed_stream_ids",
                ),
                f"{path}.confirmed_stream_ids",
            )
        )
    )
    try:
        project.add_asset(
            asset_id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            name=_string(_required(data, "name", f"{path}.name"), f"{path}.name"),
            semantic_media_target=target,
            expected_media_baseline=baseline,
            confirmed_stream_ids=confirmed_stream_ids,
            streams=streams,
            metadata=_parse_metadata(
                _required(data, "metadata", f"{path}.metadata"),
                f"{path}.metadata",
            ),
        )
    except ProjectFormatError:
        raise
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_main_video_track_into(
    project: Project, sequence_data: Mapping[str, object]
) -> None:
    value = _required(
        sequence_data,
        "main_video_track_id",
        "sequence.main_video_track_id",
    )
    if value is None:
        return
    project._replace_main_video_track(
        _string(value, "sequence.main_video_track_id")
    )


def _require_v04_root_fields(data: Mapping[str, object]) -> None:
    _require_fields(
        data,
        "",
        {"schema", "id", "name", "metadata", "assets", "sequence", "timeline"},
    )


def _require_fields(
    data: Mapping[str, object], path: str, allowed: set[str]
) -> None:
    unknown = sorted(key for key in data if key not in allowed)
    if unknown:
        field = unknown[0]
        raise ProjectFormatError(
            ProjectFormatErrorCode.UNKNOWN_FIELD,
            "Project JSON object contains an unknown field",
            path=f"{path}.{field}" if path else field,
            details={"field": field},
        )


def _require_context(
    context: object, *, field: str
) -> ProjectDocumentContext:
    if context is None:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Project document context is required",
            path=field,
            details={"reason": "document_context_missing"},
        )
    if not isinstance(context, ProjectDocumentContext):
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Project document context is invalid",
            path=field,
            details={"reason": "document_context_invalid"},
        )
    return context


def _project_codec_error(error: Exception, path: str) -> ProjectFormatError:
    reason = getattr(error, "reason", "document_invalid")
    return ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        "Project document codec rejected a field",
        path=path,
        details={"reason": reason},
        cause_code=reason,
        cause_path=path,
    )


def _raise_invalid_constant(value: str) -> None:
    raise ProjectFormatError(
        ProjectFormatErrorCode.INVALID_JSON,
        "Project JSON contains a non-finite numeric constant",
        details={"value": value},
    )


def _reject_duplicate_json_keys(
    pairs: list[tuple[str, object]],
) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ProjectFormatError(
                ProjectFormatErrorCode.INVALID_JSON,
                "Project JSON contains a duplicate object key",
                details={"field": key},
            )
        result[key] = value
    return result
