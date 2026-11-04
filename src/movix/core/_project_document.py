"""Shared Project document JSON helpers for the sole v0.7 codec.

Owner: ``movix.core``. This module owns the Asset fragment codec, the JSON
loading guards (duplicate keys, non-finite constants) and the small dispatch
helpers shared by the Project document codec. The Asset, locator, baseline and
Stream facts do not change with the Track/Clip cutover, so they are reused
verbatim by :mod:`._project_codec` instead of being duplicated.
"""

from __future__ import annotations

from collections.abc import Mapping

from ._expected_media_baseline_codec import (
    _ExpectedMediaBaselineCodecError,
    decode_expected_media_baseline,
    encode_expected_media_baseline,
)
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
    _closed_mapping,
    _format_from_core,
    _metadata_document,
    _parse_enum,
    _parse_metadata,
    _parse_rate,
    _parse_stream,
    _rate_document,
    _required,
    _require_closed_fields,
    _stream_document,
    _string,
)
from ._types import JSONValue
from .errors import CoreError
from ._media_organization import (
    AssetUserMetadata,
    MediaBin,
    normalize_asset_tags,
)
from ._media_validation import (
    MediaValidationFailure,
    MediaValidationRecord,
    MediaValidationState,
)
from .models import Asset

__all__ = (
    "_asset_document",
    "_media_bin_document",
    "_parse_asset",
    "_parse_media_bin",
    "_raise_invalid_constant",
    "_reject_duplicate_json_keys",
    "_require_context",
    "_require_fields",
)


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
        "media_bin_id": asset.media_bin_id,
        "user_metadata": _user_metadata_document(asset.user_metadata),
        "validation": _media_validation_document(asset.validation),
        "metadata": _metadata_document(asset.metadata),
        "streams": [_stream_document(stream) for stream in asset.streams],
    }


def _media_validation_document(
    value: MediaValidationRecord,
) -> dict[str, JSONValue]:
    """Encode the closed media validation evidence level."""

    return {
        "state": value.state.value,
        "declared_frame_rate": (
            None
            if value.declared_frame_rate is None
            else _rate_document(value.declared_frame_rate)
        ),
        "failure": None if value.failure is None else value.failure.value,
    }


def _user_metadata_document(
    value: AssetUserMetadata,
) -> dict[str, JSONValue] | None:
    """Encode the low-risk user overrides, or ``None`` when there are none."""

    if value.is_empty:
        return None
    return {
        "display_name": value.display_name,
        "notes": value.notes,
        "tags": list(value.tags),
    }


def _media_bin_document(value: MediaBin) -> dict[str, JSONValue]:
    return {
        "id": value.id,
        "name": value.name,
        "parent_id": value.parent_id,
    }


def _parse_media_bin(value: object, path: str) -> MediaBin:
    data = _closed_mapping(value, path, None)
    _require_fields(data, path, {"id", "name", "parent_id"})
    parent = _required(data, "parent_id", f"{path}.parent_id")
    if parent is not None:
        parent = _string(parent, f"{path}.parent_id")
    try:
        return MediaBin(
            _string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            _string(
                _required(data, "name", f"{path}.name"),
                f"{path}.name",
            ),
            parent,
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_asset(
    value: object,
    path: str,
    context: ProjectDocumentContext,
) -> Asset:
    """Decode one Asset fragment of the Project document."""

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
            "media_bin_id",
            "user_metadata",
            "validation",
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
        return Asset(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            name=_string(_required(data, "name", f"{path}.name"), f"{path}.name"),
            semantic_media_target=target,
            expected_media_baseline=baseline,
            confirmed_stream_ids=confirmed_stream_ids,
            streams=streams,
            metadata=_parse_metadata(
                _required(data, "metadata", f"{path}.metadata"),
                f"{path}.metadata",
            ),
            media_bin_id=_parse_optional_string(
                _required(data, "media_bin_id", f"{path}.media_bin_id"),
                f"{path}.media_bin_id",
            ),
            user_metadata=_parse_user_metadata(
                _required(
                    data, "user_metadata", f"{path}.user_metadata"
                ),
                f"{path}.user_metadata",
            ),
            validation=_parse_media_validation(
                _required(data, "validation", f"{path}.validation"),
                f"{path}.validation",
            ),
        )
    except ProjectFormatError:
        raise
    except CoreError as error:
        raise _format_from_core(error) from error


def _require_fields(
    data: Mapping[str, object], path: str, allowed: set[str]
) -> None:
    _require_closed_fields(data, path, allowed)


def _parse_optional_string(value: object, path: str) -> str | None:
    if value is None:
        return None
    return _string(value, path)


def _parse_media_validation(
    value: object,
    path: str,
) -> MediaValidationRecord:
    """Decode the closed media validation evidence level."""

    data = _closed_mapping(value, path, None)
    _require_fields(
        data,
        path,
        {"state", "declared_frame_rate", "failure"},
    )
    try:
        state = _parse_enum(
            MediaValidationState,
            _required(data, "state", f"{path}.state"),
            f"{path}.state",
        )
        declared = _required(
            data, "declared_frame_rate", f"{path}.declared_frame_rate"
        )
        failure_value = _required(data, "failure", f"{path}.failure")
        if failure_value is None:
            failure = None
        else:
            failure = _parse_enum(
                MediaValidationFailure,
                failure_value,
                f"{path}.failure",
            )
        return MediaValidationRecord(
            state,
            declared_frame_rate=(
                None
                if declared is None
                else _parse_rate(declared, f"{path}.declared_frame_rate")
            ),
            failure=failure,
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_user_metadata(
    value: object,
    path: str,
) -> AssetUserMetadata:
    """Decode the closed user-override fragment (``null`` = no override)."""

    if value is None:
        return AssetUserMetadata()
    data = _closed_mapping(value, path, None)
    _require_fields(data, path, {"display_name", "notes", "tags"})
    display_name = _parse_optional_string(
        _required(data, "display_name", f"{path}.display_name"),
        f"{path}.display_name",
    )
    notes = _parse_optional_string(
        _required(data, "notes", f"{path}.notes"), f"{path}.notes"
    )
    tags = tuple(
        _string(item, f"{path}.tags[{index}]")
        for index, item in enumerate(
            _array(_required(data, "tags", f"{path}.tags"), f"{path}.tags")
        )
    )
    try:
        return AssetUserMetadata(
            display_name=display_name,
            notes=notes,
            tags=normalize_asset_tags(tags),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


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
