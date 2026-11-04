"""Project JSON v0.8 document codec for the composite aggregate.

Owner: ``movix.core``. This module encodes and decodes the whole
``movix.project.v0.11`` document for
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
``movix.project.v0.11``; v0.10 and every other schema are rejected structurally.

Wiring chain: production consumer of ``_timeline_codec``,
``_project`` and the v0.4 asset fragment codec; its next consumer is
the target semantic snapshot (``_project_snapshot``) and then the
atomic reader/writer switch.
"""

from __future__ import annotations

import json
from dataclasses import replace

from ._animation_sticker import (
    AnimationResource,
    ANIMATION_FORMAT_LOTTIE_JSON,
)
from ._color import (
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    VideoColorInterpretation,
)
from ._project import Project, Sequence
from ._timeline_codec import parse_timeline, timeline_document
from ._timeline import Timeline
from ._transition import validate_timeline_transitions
from ._media_locator_codec import (
    MediaLocatorCodecError,
    ProjectDocumentContext,
    decode_v04_locator,
    encode_v04_locator,
)
from ._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _array,
    _parse_enum,
    _closed_mapping,
    _format_from_core,
    _marker_document,
    _metadata_document,
    _non_negative_int,
    _parse_marker,
    _parse_metadata,
    _parse_time,
    _positive_int,
    _parse_program_settings,
    _program_settings_document,
    _rate_document,
    _parse_rate,
    _required,
    _require_closed_fields,
    _string,
    _time_document,
)
from ._project_document import (
    _asset_document,
    _media_bin_document,
    _parse_asset,
    _parse_media_bin,
    _raise_invalid_constant,
    _reject_duplicate_json_keys,
    _require_context,
)
from ._types import JSONValue
from .errors import CoreError
from ._cover_frame import SequenceCoverFrame

__all__ = (
    "PROJECT_JSON_SCHEMA",
    "PROJECT_JSON_V11_SCHEMA",
    "PROJECT_JSON_V12_SCHEMA",
    "PROJECT_JSON_V13_SCHEMA",
    "PROJECT_JSON_V14_SCHEMA",
    "PROJECT_JSON_V15_SCHEMA",
    "PROJECT_JSON_V16_SCHEMA",
    "PROJECT_JSON_V17_SCHEMA",
    "PROJECT_JSON_V18_SCHEMA",
    "PROJECT_JSON_V19_SCHEMA",
    "project_from_bytes",
    "project_from_dict",
    "project_to_bytes",
    "project_to_dict",
)

# Historical schema token: v0.11 documents are rejected by the current reader
# and are kept only as the documented history of the Title/Graphics cutover.
PROJECT_JSON_V11_SCHEMA = "movix.project.v0.11"

# Historical schema token: v0.12 documents (Title/Graphics) are rejected by the
# current reader and are kept only as the documented history of the Clip
# time-map cutover.
PROJECT_JSON_V12_SCHEMA = "movix.project.v0.12"

# Historical schema token: v0.13 documents (Clip time map) are rejected by the
# current reader and are kept only as the documented history of the Clip
# creative LUT cutover.
PROJECT_JSON_V13_SCHEMA = "movix.project.v0.13"

# Historical schema token: v0.14 documents (Clip creative LUT) are rejected by
# the current reader and are kept only as the documented history of the
# Sequence cover-frame cutover.
PROJECT_JSON_V14_SCHEMA = "movix.project.v0.14"

# Current single writer/reader schema (Contract §4).
PROJECT_JSON_V15_SCHEMA = "movix.project.v0.15"

# Historical schema token: v0.16 documents (Trigram sticker / Lottie resources)
# are rejected by the current reader and are kept only as the documented history
# of the audio effects / loudness cutover.
PROJECT_JSON_V16_SCHEMA = "movix.project.v0.16"

# Historical schema token: v0.17 documents (audio element effect chains and the
# Program limiter) are rejected by the current reader and are kept only as the
# documented history of the media organization cutover.
PROJECT_JSON_V17_SCHEMA = "movix.project.v0.17"

# Current single writer/reader schema (Media Bins and Asset Metadata Contract).
PROJECT_JSON_V18_SCHEMA = "movix.project.v0.18"
PROJECT_JSON_V19_SCHEMA = "movix.project.v0.19"
PROJECT_JSON_SCHEMA = PROJECT_JSON_V19_SCHEMA

_ROOT_FIELDS = {
    "schema",
    "id",
    "name",
    "metadata",
    "assets",
    "media_bins",
    "sequence",
    "timeline",
    "animation_resources",
}
_SEQUENCE_FIELDS = {
    "id",
    "name",
    "timeline_id",
    "program_settings",
    "markers",
    "main_media_track_id",
    "main_caption_track_id",
    "color_interpretations",
    "cover_frame",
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
        "schema": PROJECT_JSON_V19_SCHEMA,
        "id": project.id,
        "name": project.name,
        "metadata": _metadata_document(project.metadata),
        "assets": [
            _asset_document(asset, index, context)
            for index, asset in enumerate(project.assets)
        ],
        "media_bins": [
            _media_bin_document(value) for value in project.media_bins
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
            "main_caption_track_id": project.sequence.main_caption_track_id,
            "color_interpretations": [
                _color_interpretation_document(value)
                for value in project.sequence.color_interpretations
            ],
            "cover_frame": _cover_frame_document(
                project.sequence.cover_frame
            ),
        },
        "timeline": timeline_document(project.timeline),
        "animation_resources": [
            _animation_resource_document(resource, index, context)
            for index, resource in enumerate(project.animation_resources)
        ],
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
    if schema != PROJECT_JSON_V19_SCHEMA:
        raise ProjectFormatError(
            ProjectFormatErrorCode.UNSUPPORTED_SCHEMA,
            "Unsupported Project JSON schema",
            path="schema",
            details={
                "schema": schema,
                "supported_schemas": [PROJECT_JSON_V19_SCHEMA],
            },
        )

    media_bins = tuple(
        _parse_media_bin(value, f"media_bins[{index}]")
        for index, value in enumerate(
            _array(
                _required(root, "media_bins", "media_bins"),
                "media_bins",
            )
        )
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
    main_caption_track_id_value = _required(
        sequence_data,
        "main_caption_track_id",
        "sequence.main_caption_track_id",
    )
    main_caption_track_id = (
        None
        if main_caption_track_id_value is None
        else _string(
            main_caption_track_id_value,
            "sequence.main_caption_track_id",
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
            cover_frame=_parse_cover_frame(
                sequence_data.get("cover_frame"),
                "sequence.cover_frame",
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
            media_bins=media_bins,
        )
        parsed_interpretations = tuple(
            _parse_color_interpretation(
                value, f"sequence.color_interpretations[{index}]"
            )
            for index, value in enumerate(
                _array(
                    sequence_data.get("color_interpretations", []),
                    "sequence.color_interpretations",
                )
            )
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
                media_bin_id=asset.media_bin_id,
                user_metadata=asset.user_metadata,
                validation=asset.validation,
            )
        for index, value in enumerate(
            _array(
                _required(
                    root, "animation_resources", "animation_resources"
                ),
                "animation_resources",
            )
        ):
            project.add_animation_resource(
                _parse_animation_resource(
                    value, f"animation_resources[{index}]", context
                )
            )
        project._replace_timeline(timeline)
        project._replace_main_media_track(main_media_track_id)
        project._replace_main_caption_track(main_caption_track_id)
        project._replace_sequence(
            replace(project.sequence, color_interpretations=parsed_interpretations)
        )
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


_COLOR_INTERPRETATION_FIELDS = {
    "asset_id",
    "stream_id",
    "primaries",
    "transfer",
    "matrix",
    "range",
    "origin",
    "confirmed_fields",
    "source_size_bytes",
    "source_modified_time_ns",
}


def _color_interpretation_document(
    value: VideoColorInterpretation,
) -> dict[str, JSONValue]:
    return {
        "asset_id": value.asset_id,
        "stream_id": value.stream_id,
        "primaries": value.primaries.value,
        "transfer": value.transfer.value,
        "matrix": value.matrix.value,
        "range": value.range.value,
        "origin": value.origin.value,
        "confirmed_fields": [
            field.value for field in value.confirmed_fields
        ],
        "source_size_bytes": value.source_size_bytes,
        "source_modified_time_ns": value.source_modified_time_ns,
    }


def _parse_color_interpretation(
    value: object, path: str
) -> VideoColorInterpretation:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, _COLOR_INTERPRETATION_FIELDS)
    confirmed = _array(
        _required(data, "confirmed_fields", f"{path}.confirmed_fields"),
        f"{path}.confirmed_fields",
    )
    try:
        return VideoColorInterpretation(
            asset_id=_string(
                _required(data, "asset_id", f"{path}.asset_id"),
                f"{path}.asset_id",
            ),
            stream_id=_string(
                _required(data, "stream_id", f"{path}.stream_id"),
                f"{path}.stream_id",
            ),
            primaries=_parse_enum(
                ColorPrimaries,
                _required(data, "primaries", f"{path}.primaries"),
                f"{path}.primaries",
            ),
            transfer=_parse_enum(
                ColorTransfer,
                _required(data, "transfer", f"{path}.transfer"),
                f"{path}.transfer",
            ),
            matrix=_parse_enum(
                ColorMatrix,
                _required(data, "matrix", f"{path}.matrix"),
                f"{path}.matrix",
            ),
            range=_parse_enum(
                ColorRange,
                _required(data, "range", f"{path}.range"),
                f"{path}.range",
            ),
            origin=_parse_enum(
                ColorInterpretationOrigin,
                _required(data, "origin", f"{path}.origin"),
                f"{path}.origin",
            ),
            confirmed_fields=tuple(
                _parse_enum(
                    ColorMetadataField,
                    item,
                    f"{path}.confirmed_fields[{index}]",
                )
                for index, item in enumerate(confirmed)
            ),
            source_size_bytes=_non_negative_int(
                _required(
                    data, "source_size_bytes", f"{path}.source_size_bytes"
                ),
                f"{path}.source_size_bytes",
            ),
            source_modified_time_ns=_non_negative_int(
                _required(
                    data,
                    "source_modified_time_ns",
                    f"{path}.source_modified_time_ns",
                ),
                f"{path}.source_modified_time_ns",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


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


_ANIMATION_RESOURCE_FIELDS = {
    "id",
    "name",
    "uri_kind",
    "uri",
    "content_sha256",
    "width",
    "height",
    "frame_count",
    "frame_rate",
    "format",
}


def _animation_resource_document(
    resource: AnimationResource,
    index: int,
    context: ProjectDocumentContext,
) -> dict[str, JSONValue]:
    """Encode one persistent animation resource (v0.16)."""

    resource_path = f"animation_resources[{index}]"
    try:
        encoded = encode_v04_locator(
            resource.semantic_media_target, context
        )
    except MediaLocatorCodecError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Animation resource target could not be encoded",
            path=f"{resource_path}.{error.field}",
            details={"message": str(error)},
        ) from error
    return {
        "id": resource.id,
        "name": resource.name,
        "uri_kind": encoded.uri_kind.value,
        "uri": encoded.uri,
        "content_sha256": resource.content_sha256,
        "width": resource.width,
        "height": resource.height,
        "frame_count": resource.frame_count,
        "frame_rate": _rate_document(resource.frame_rate),
        "format": resource.format,
    }


def _parse_animation_resource(
    value: object,
    path: str,
    context: ProjectDocumentContext,
) -> AnimationResource:
    """Decode one closed animation resource fragment."""

    data = _closed_mapping(value, path, _ANIMATION_RESOURCE_FIELDS)
    _require_closed_fields(data, path, _ANIMATION_RESOURCE_FIELDS)
    try:
        target = decode_v04_locator(
            _required(data, "uri_kind", f"{path}.uri_kind"),
            _required(data, "uri", f"{path}.uri"),
            context,
        )
    except MediaLocatorCodecError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Animation resource target could not be decoded",
            path=f"{path}.{error.field}",
            details={"message": str(error)},
        ) from error
    try:
        return AnimationResource(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            name=_string(
                _required(data, "name", f"{path}.name"), f"{path}.name"
            ),
            semantic_media_target=target,
            content_sha256=_string(
                _required(
                    data, "content_sha256", f"{path}.content_sha256"
                ),
                f"{path}.content_sha256",
            ),
            width=_positive_int(
                _required(data, "width", f"{path}.width"),
                f"{path}.width",
            ),
            height=_positive_int(
                _required(data, "height", f"{path}.height"),
                f"{path}.height",
            ),
            frame_count=_positive_int(
                _required(data, "frame_count", f"{path}.frame_count"),
                f"{path}.frame_count",
            ),
            frame_rate=_parse_rate(
                _required(data, "frame_rate", f"{path}.frame_rate"),
                f"{path}.frame_rate",
            ),
            format=_string(
                _required(data, "format", f"{path}.format"),
                f"{path}.format",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


_COVER_FRAME_FIELDS = {
    "frame",
    "image_sha256",
    "image_width",
    "image_height",
    "content_digest",
}


def _cover_frame_document(
    value: SequenceCoverFrame | None,
) -> dict[str, JSONValue] | None:
    """Encode the optional Sequence cover-frame selection (v0.15)."""

    if value is None:
        return None
    return {
        "frame": _time_document(value.frame),
        "image_sha256": value.image_sha256,
        "image_width": value.image_width,
        "image_height": value.image_height,
        "content_digest": value.content_digest,
    }


def _parse_cover_frame(
    value: object,
    path: str,
) -> SequenceCoverFrame | None:
    """Decode the optional cover-frame selection as a closed object.

    A missing field is the canonical "no cover" value; any present object must
    carry exactly the five documented facts so an unknown candidate can never
    be guessed into a resolvable reference.
    """

    if value is None:
        return None
    data = _closed_mapping(value, path, _COVER_FRAME_FIELDS)
    _require_closed_fields(data, path, _COVER_FRAME_FIELDS)
    try:
        return SequenceCoverFrame(
            frame=_parse_time(
                _required(data, "frame", f"{path}.frame"),
                f"{path}.frame",
            ),
            image_sha256=_string(
                _required(data, "image_sha256", f"{path}.image_sha256"),
                f"{path}.image_sha256",
            ),
            image_width=_positive_int(
                _required(data, "image_width", f"{path}.image_width"),
                f"{path}.image_width",
            ),
            image_height=_positive_int(
                _required(data, "image_height", f"{path}.image_height"),
                f"{path}.image_height",
            ),
            content_digest=_string(
                _required(data, "content_digest", f"{path}.content_digest"),
                f"{path}.content_digest",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error
