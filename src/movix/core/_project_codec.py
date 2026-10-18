"""Project JSON v0.8 document codec for the composite aggregate.

Owner: ``movix.core``. This module encodes and decodes the whole
``movix.project.v0.9`` document for
:class:`~movix.core._project.Project`, reusing every
fragment codec that already has an owner instead of duplicating them:

* ``assets`` - ``_asset_document`` / ``_parse_asset`` (locator, baseline and
  stream facts do not change with the Clip/Element cutover);
* ``sequence`` - ``_program_settings_document`` / ``_parse_program_settings``
  and the Sequence marker codec, with ``main_media_track_id`` (the old
  ``main_video_track_id`` is deleted);
* ``timeline`` - ``timeline_document`` / ``parse_timeline`` from
  :mod:`._timeline_codec`, so the Clip and Timeline-owned transition document
  shape keeps exactly one owner.

Status: **production reader/writer.** ``movix.core`` writes and reads only
``movix.project.v0.9``; v0.7 and every other schema are rejected structurally.

Wiring chain: production consumer of ``_timeline_codec``,
``_project`` and the v0.4 asset fragment codec; its next consumer is
the target semantic snapshot (``_project_snapshot``) and then the
atomic reader/writer switch.
"""

from __future__ import annotations

import json

from ._project import Project, Sequence
from ._timeline_codec import parse_timeline, timeline_document
from ._timeline import Timeline
from ._transition import validate_timeline_transitions
from ._media_locator_codec import ProjectDocumentContext
from ._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _array,
    _closed_mapping,
    _format_from_core,
    _marker_document,
    _metadata_document,
    _parse_marker,
    _parse_metadata,
    _parse_program_settings,
    _program_settings_document,
    _required,
    _require_closed_fields,
    _string,
)
from ._project_document import (
    _asset_document,
    _parse_asset,
    _raise_invalid_constant,
    _reject_duplicate_json_keys,
    _require_context,
)
from ._types import JSONValue
from .errors import CoreError

__all__ = (
    "PROJECT_JSON_V09_SCHEMA",
    "project_from_bytes",
    "project_from_dict",
    "project_to_bytes",
    "project_to_dict",
)

# Current single writer/reader schema (Contract §4).
PROJECT_JSON_V09_SCHEMA = "movix.project.v0.9"

_ROOT_FIELDS = {"schema", "id", "name", "metadata", "assets", "sequence", "timeline"}
_SEQUENCE_FIELDS = {
    "id",
    "name",
    "timeline_id",
    "program_settings",
    "markers",
    "main_media_track_id",
}


def project_to_dict(
    project: Project,
    *,
    target_context: ProjectDocumentContext,
) -> dict[str, JSONValue]:
    """Encode one ``Project`` as a closed v0.8 document."""

    if not isinstance(project, Project):
        raise TypeError("project_to_dict requires a Project")
    context = _require_context(target_context, field="target_context")
    return {
        "schema": PROJECT_JSON_V09_SCHEMA,
        "id": project.id,
        "name": project.name,
        "metadata": _metadata_document(project.metadata),
        "assets": [
            _asset_document(asset, index, context)
            for index, asset in enumerate(project.assets)
        ],
        "sequence": {
            "id": project.sequence.id,
            "name": project.sequence.name,
            "timeline_id": project.sequence.timeline_id,
            "program_settings": _program_settings_document(
                project.sequence.program_settings
            ),
            "markers": [
                _marker_document(marker) for marker in project.sequence.markers
            ],
            "main_media_track_id": project.sequence.main_media_track_id,
        },
        "timeline": timeline_document(project.timeline),
    }


def project_from_dict(
    data: object,
    *,
    source_context: ProjectDocumentContext,
) -> Project:
    """Decode a closed v0.8 document; reject every other schema."""

    context = _require_context(source_context, field="source_context")
    root = _closed_mapping(data, "", None)
    _require_closed_fields(root, "", _ROOT_FIELDS)
    schema = _string(_required(root, "schema", "schema"), "schema")
    if schema != PROJECT_JSON_V09_SCHEMA:
        raise ProjectFormatError(
            ProjectFormatErrorCode.UNSUPPORTED_SCHEMA,
            "Unsupported Project JSON schema",
            path="schema",
            details={
                "schema": schema,
                "supported_schemas": [PROJECT_JSON_V09_SCHEMA],
            },
        )

    sequence_data = _closed_mapping(
        _required(root, "sequence", "sequence"), "sequence", None
    )
    _require_closed_fields(sequence_data, "sequence", _SEQUENCE_FIELDS)
    timeline = parse_timeline(
        _required(root, "timeline", "timeline"),
        "timeline",
    )
    sequence_timeline_id = _string(
        _required(sequence_data, "timeline_id", "sequence.timeline_id"),
        "sequence.timeline_id",
    )
    if sequence_timeline_id != timeline.id:
        raise ProjectFormatError(
            ProjectFormatErrorCode.REFERENCE_ERROR,
            "Sequence timeline_id does not match the target Timeline",
            path="sequence.timeline_id",
            entity_id=sequence_timeline_id,
            details={"timeline_id": timeline.id},
        )

    main_media_track_id_value = _required(
        sequence_data,
        "main_media_track_id",
        "sequence.main_media_track_id",
    )
    main_media_track_id = (
        None
        if main_media_track_id_value is None
        else _string(
            main_media_track_id_value,
            "sequence.main_media_track_id",
        )
    )
    try:
        # Every domain object is constructed inside this single boundary: a
        # ``CoreError`` becomes a typed ``ProjectFormatError``, an existing
        # ``ProjectFormatError`` is preserved as-is, and anything else
        # (a programming error) propagates instead of being swallowed.
        #
        # ``main_media_track_id`` can only be validated once the graph exists,
        # so the Sequence is assembled without it and it is applied after the
        # timeline has been published.
        sequence_id = _string(
            _required(sequence_data, "id", "sequence.id"),
            "sequence.id",
        )
        if not sequence_id.strip():
            raise ProjectFormatError(
                ProjectFormatErrorCode.INVALID_FIELD,
                "Sequence ID must be a non-empty string",
                path="sequence.id",
                entity_id=sequence_id,
            )
        sequence = Sequence(
            sequence_id,
            _string(
                _required(sequence_data, "name", "sequence.name"),
                "sequence.name",
            ),
            sequence_timeline_id,
            _parse_program_settings(
                _required(
                    sequence_data,
                    "program_settings",
                    "sequence.program_settings",
                ),
                "sequence.program_settings",
            ),
            tuple(
                _parse_marker(value, f"sequence.markers[{index}]")
                for index, value in enumerate(
                    _array(
                        _required(sequence_data, "markers", "sequence.markers"),
                        "sequence.markers",
                    )
                )
            ),
        )

        project = Project(
            id=_string(_required(root, "id", "id"), "id"),
            name=_string(_required(root, "name", "name"), "name"),
            sequence=sequence,
            timeline=Timeline(
                timeline.id,
                timeline.name,
                (),
                timeline.metadata,
            ),
            metadata=_parse_metadata(
                _required(root, "metadata", "metadata"), "metadata"
            ),
        )
        for index, value in enumerate(
            _array(_required(root, "assets", "assets"), "assets")
        ):
            asset = _parse_asset(value, f"assets[{index}]", context)
            project.add_asset(
                asset_id=asset.id,
                name=asset.name,
                semantic_media_target=asset.semantic_media_target,
                streams=asset.streams,
                expected_media_baseline=asset.expected_media_baseline,
                confirmed_stream_ids=asset.confirmed_stream_ids,
                metadata=asset.metadata,
            )
        project._replace_timeline(timeline)
        project._replace_main_media_track(main_media_track_id)
        validate_timeline_transitions(
            project.timeline,
            edit_rate=project.sequence.program_settings.edit_rate,
            assets={asset.id: asset for asset in project.assets},
        )
    except ProjectFormatError:
        raise
    except CoreError as error:
        raise _format_from_core(error) from error
    return project


def project_to_bytes(
    project: Project,
    *,
    target_context: ProjectDocumentContext,
) -> bytes:
    """Canonical UTF-8 encoding: two-space indent and a trailing newline."""

    document = project_to_dict(project, target_context=target_context)
    return (
        json.dumps(
            document,
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
            sort_keys=False,
        )
        + "\n"
    ).encode("utf-8")


def project_from_bytes(
    data: bytes,
    *,
    source_context: ProjectDocumentContext,
) -> Project:
    """Decode Project JSON bytes, rejecting duplicate keys and non-finite numbers."""

    if not isinstance(data, (bytes, bytearray)):
        raise TypeError("data must be bytes")
    try:
        document = json.loads(
            bytes(data).decode("utf-8"),
            object_pairs_hook=_reject_duplicate_json_keys,
            parse_constant=_raise_invalid_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_JSON,
            "Project JSON bytes are not valid UTF-8 JSON",
            details={"message": str(error)},
        ) from error
    return project_from_dict(document, source_context=source_context)
