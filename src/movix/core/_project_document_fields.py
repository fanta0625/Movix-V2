"""Shared pure field codecs for the sole Project JSON format."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from enum import Enum
from fractions import Fraction
from math import gcd, isfinite
from types import MappingProxyType
from typing import Any

from ._audio_mix import AudioLimiter
from ._color import (
    ColorMatrix,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    ProgramColorIntent,
)
from ._sequence_marker import MarkerColor, SequenceMarker
from ._sequence_program import ProgramCanvas, ProgramSettings
from ._types import EntityId, JSONValue, Metadata
from ._validation import validate_metadata
from .enums import (
    StreamKind,
    VideoFrameRateMode,
)
from .errors import CoreError, ErrorCode
from .models import (
    AudioStream,
    ContainerStreamBinding,
    VideoDisplayTransform,
    VideoStream,
)
from .time import FrameRate, Time, TimeRange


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
            "mirrored_horizontally": stream.display_transform.mirrored_horizontally,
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


def _time_document(value: Time) -> dict[str, JSONValue]:
    return {"value": value.value, "timescale": value.timescale}


def _marker_document(marker: SequenceMarker) -> dict[str, JSONValue]:
    return {
        "id": marker.id,
        "time": _time_document(marker.time),
        "name": marker.name,
        "color": marker.color.value,
    }


def _parse_marker(value: object, path: str) -> SequenceMarker:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"id", "time", "name", "color"})
    color_text = _string(_required(data, "color", f"{path}.color"), f"{path}.color")
    try:
        color = MarkerColor(color_text)
    except ValueError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Sequence marker color is not a controlled token",
            path=f"{path}.color",
            details={"color": color_text},
        ) from error
    return SequenceMarker(
        id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
        time=_parse_time(_required(data, "time", f"{path}.time"), f"{path}.time"),
        name=_string(_required(data, "name", f"{path}.name"), f"{path}.name"),
        color=color,
    )


def _rate_document(value: FrameRate) -> dict[str, JSONValue]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _signed_rational_document(value: Fraction) -> dict[str, JSONValue]:
    """Encode an exact ``Fraction`` as the v0.7 signed-rational mapping."""

    return {"numerator": value.numerator, "denominator": value.denominator}


def _parse_signed_rational(value: object, path: str) -> Fraction:
    """Decode a canonical signed ``{numerator, denominator}`` rational.

    The denominator must be positive and the pair must already be the reduced
    form (``gcd(|numerator|, denominator) == 1``), matching the canonical PAR
    rule already used by :func:`_parse_program_settings`.
    """

    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"numerator", "denominator"})
    numerator = _integer(
        _required(data, "numerator", f"{path}.numerator"),
        f"{path}.numerator",
    )
    denominator = _positive_int(
        _required(data, "denominator", f"{path}.denominator"),
        f"{path}.denominator",
    )
    if gcd(abs(numerator), denominator) != 1:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Rational must be in canonical reduced form",
            path=path,
        )
    return Fraction(numerator, denominator)


def _canvas_document(canvas: ProgramCanvas) -> dict[str, JSONValue]:
    return {
        "width_pixels": canvas.width_pixels,
        "height_pixels": canvas.height_pixels,
        "pixel_aspect_ratio": {
            "numerator": canvas.pixel_aspect_ratio.numerator,
            "denominator": canvas.pixel_aspect_ratio.denominator,
        },
    }


def _program_settings_document(
    settings: ProgramSettings,
) -> dict[str, JSONValue]:
    """Encode ProgramSettings; shared by every Project schema version."""

    return {
        "edit_rate": _rate_document(settings.edit_rate),
        "canvas": _canvas_document(settings.canvas),
        "color_intent": _color_intent_document(settings.color_intent),
        "audio_limiter": _audio_limiter_document(settings.audio_limiter),
    }


def _audio_limiter_document(limiter: AudioLimiter) -> dict[str, JSONValue]:
    """Encode the Sequence-owned Program audio limiter (v0.17)."""

    return {
        "enabled": limiter.enabled,
        "ceiling_db": _signed_rational_document(limiter.ceiling_db),
        "release_ms": _signed_rational_document(limiter.release_ms),
    }


def _parse_audio_limiter(value: object, path: str) -> AudioLimiter:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"enabled", "ceiling_db", "release_ms"})
    try:
        return AudioLimiter(
            ceiling_db=_parse_signed_rational(
                _required(data, "ceiling_db", f"{path}.ceiling_db"),
                f"{path}.ceiling_db",
            ),
            release_ms=_parse_signed_rational(
                _required(data, "release_ms", f"{path}.release_ms"),
                f"{path}.release_ms",
            ),
            enabled=_boolean(
                _required(data, "enabled", f"{path}.enabled"),
                f"{path}.enabled",
            ),
        )
    except CoreError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD, error.message, path=path,
        ) from error


_COLOR_INTENT_FIELDS = {"primaries", "transfer", "matrix", "output_range"}


def _color_intent_document(intent: ProgramColorIntent) -> dict[str, JSONValue]:
    return {
        "primaries": intent.primaries.value,
        "transfer": intent.transfer.value,
        "matrix": intent.matrix.value,
        "output_range": intent.output_range.value,
    }


def _parse_color_intent(value: object, path: str) -> ProgramColorIntent:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, _COLOR_INTENT_FIELDS)
    return ProgramColorIntent(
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
        output_range=_parse_enum(
            ColorRange,
            _required(data, "output_range", f"{path}.output_range"),
            f"{path}.output_range",
        ),
    )


def _range_document(value: TimeRange) -> dict[str, JSONValue]:
    return {
        "start": _time_document(value.start),
        "duration": _time_document(value.duration),
    }


def _metadata_document(value: Metadata) -> dict[str, JSONValue]:
    return {key: _sorted_json(value[key]) for key in sorted(value)}


def _sorted_json(value: JSONValue) -> JSONValue:
    if isinstance(value, Mapping):
        return {key: _sorted_json(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_sorted_json(item) for item in value]
    return deepcopy(value)


def _parse_program_settings(value: object, path: str) -> ProgramSettings:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(
        data,
        path,
        {"edit_rate", "canvas", "color_intent", "audio_limiter"},
    )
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
                _required(canvas, "height_pixels", f"{canvas_path}.height_pixels"),
                f"{canvas_path}.height_pixels",
            ),
            Fraction(numerator, denominator),
        ),
        color_intent=(
            ProgramColorIntent()
            if "color_intent" not in data
            else _parse_color_intent(
                data["color_intent"], f"{path}.color_intent"
            )
        ),
        audio_limiter=(
            AudioLimiter()
            if "audio_limiter" not in data
            else _parse_audio_limiter(
                data["audio_limiter"], f"{path}.audio_limiter"
            )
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
                _required(data, "presentation_offset", f"{path}.presentation_offset"),
                f"{path}.presentation_offset",
            ),
            frame_rate_mode=_parse_enum(
                VideoFrameRateMode,
                _required(data, "frame_rate_mode", f"{path}.frame_rate_mode"),
                f"{path}.frame_rate_mode",
            ),
            display_transform=_parse_display_transform(
                _required(data, "display_transform", f"{path}.display_transform"),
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
            _required(data, "duration", f"{path}.duration"),
            f"{path}.duration",
        ),
        sample_rate=(
            None
            if sample_rate is None
            else _positive_int(sample_rate, f"{path}.sample_rate")
        ),
        presentation_offset=_parse_time(
            _required(data, "presentation_offset", f"{path}.presentation_offset"),
            f"{path}.presentation_offset",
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
            _required(data, "container_stream_index", f"{path}.container_stream_index"),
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


def _boolean(value: object, path: str) -> bool:
    if not isinstance(value, bool):
        _invalid_field(path, value, "boolean")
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
