"""Private structured-document codec for expected media baselines.

This module consumes and produces already structured mapping/list values for
the Project v0.4 codec. It does not parse JSON bytes or access media.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum
from fractions import Fraction

from ._expected_media_baseline import (
    ExpectedMediaBaseline,
    PhysicalStreamSignature,
    _ExpectedMediaBaselineValidationError,
)
from ._types import JSONValue
from .enums import StreamKind, VideoFrameRateMode
from .models import VideoDisplayTransform
from .time import FrameRate, Time


_CODEC_REASONS = frozenset(
    {
        "document_invalid",
        "missing_field",
        "unknown_field",
        "invalid_type",
        "unsupported_enum",
        "invalid_rational",
        "non_canonical_rational",
        "unsupported_signature_kind",
        "invalid_file_identity",
        "invalid_integer",
        "negative_integer",
        "non_positive_integer",
        "invalid_positive_fraction",
        "invalid_stream_kind",
        "unsupported_stream_kind",
        "missing_video_field",
        "invalid_video_frame_rate_combination",
        "invalid_video_field",
        "missing_audio_field",
        "invalid_audio_field",
        "invalid_collection",
        "empty_collection",
        "invalid_stream_signature",
        "non_increasing_stream_indices",
    }
)

_BASELINE_FIELDS = (
    "signature_kind",
    "file_identity",
    "size_bytes",
    "modified_time_ns",
    "physical_streams",
)
_STREAM_FIELDS = (
    "container_stream_index",
    "format_stream_id",
    "kind",
    "time_base",
    "first_presentation_time",
    "presentation_offset",
    "duration",
    "frame_rate_mode",
    "frame_rate",
    "display_transform",
    "coded_width_pixels",
    "coded_height_pixels",
    "pixel_aspect_ratio",
    "sample_rate",
    "channel_count",
)


class _ExpectedMediaBaselineCodecError(ValueError):
    """Private typed rejection for a structured baseline document."""

    def __init__(self, message: str, *, reason: str, field: str) -> None:
        if reason not in _CODEC_REASONS:
            raise ValueError(f"Unknown private codec rejection reason: {reason}")
        if not isinstance(field, str) or not field:
            raise ValueError("Codec rejection field must be a non-empty string")
        super().__init__(message)
        self.reason = reason
        self.field = field


def encode_expected_media_baseline(value: object) -> dict[str, JSONValue]:
    """Encode one validated baseline into its canonical structured mapping."""

    if not isinstance(value, ExpectedMediaBaseline):
        _reject("expected_media_baseline", "document_invalid", "value is not a baseline")
    return {
        "signature_kind": value.signature_kind,
        "file_identity": value.file_identity,
        "size_bytes": value.size_bytes,
        "modified_time_ns": value.modified_time_ns,
        "physical_streams": [
            encode_physical_stream_signature(stream)
            for stream in value.physical_streams
        ],
    }


def decode_expected_media_baseline(value: object) -> ExpectedMediaBaseline:
    """Decode one closed baseline mapping into the Core value object."""

    data = _closed_mapping(value, "", _BASELINE_FIELDS)
    streams = _array(
        _required(data, "physical_streams"),
        "physical_streams",
    )
    decoded_streams = tuple(
        decode_physical_stream_signature(stream, path=f"physical_streams[{index}]")
        for index, stream in enumerate(streams)
    )
    try:
        return ExpectedMediaBaseline(
            signature_kind=_string(
                _required(data, "signature_kind"), "signature_kind"
            ),
            file_identity=_optional_string(
                _required(data, "file_identity"), "file_identity"
            ),
            size_bytes=_non_negative_int(
                _required(data, "size_bytes"), "size_bytes"
            ),
            modified_time_ns=_integer(
                _required(data, "modified_time_ns"), "modified_time_ns"
            ),
            physical_streams=decoded_streams,
        )
    except _ExpectedMediaBaselineValidationError as error:
        _raise_model_error(error)
    raise AssertionError("unreachable")


def encode_physical_stream_signature(
    value: object,
) -> dict[str, JSONValue]:
    """Encode one validated physical stream in Contract field order."""

    if not isinstance(value, PhysicalStreamSignature):
        _reject("physical_stream", "document_invalid", "value is not a stream")
    return {
        "container_stream_index": value.container_stream_index,
        "format_stream_id": value.format_stream_id,
        "kind": value.kind.value,
        "time_base": _fraction_document(value.time_base),
        "first_presentation_time": _time_document(value.first_presentation_time),
        "presentation_offset": _time_document(value.presentation_offset),
        "duration": _optional_time_document(value.duration),
        "frame_rate_mode": _optional_enum_document(value.frame_rate_mode),
        "frame_rate": _optional_rate_document(value.frame_rate),
        "display_transform": _optional_display_transform_document(
            value.display_transform
        ),
        "coded_width_pixels": value.coded_width_pixels,
        "coded_height_pixels": value.coded_height_pixels,
        "pixel_aspect_ratio": _optional_fraction_document(value.pixel_aspect_ratio),
        "sample_rate": value.sample_rate,
        "channel_count": value.channel_count,
    }


def decode_physical_stream_signature(
    value: object,
    *,
    path: str = "physical_stream",
) -> PhysicalStreamSignature:
    """Decode one closed physical stream mapping into the Core value object."""

    data = _closed_mapping(value, path, _STREAM_FIELDS)
    try:
        stream = PhysicalStreamSignature(
            container_stream_index=_non_negative_int(
                _required(data, "container_stream_index"),
                f"{path}.container_stream_index",
            ),
            format_stream_id=_optional_integer(
                _required(data, "format_stream_id"),
                f"{path}.format_stream_id",
            ),
            kind=_parse_enum(
                StreamKind,
                _required(data, "kind"),
                f"{path}.kind",
            ),
            time_base=_parse_fraction(
                _required(data, "time_base"),
                f"{path}.time_base",
            ),
            first_presentation_time=_parse_time(
                _required(data, "first_presentation_time"),
                f"{path}.first_presentation_time",
            ),
            presentation_offset=_parse_time(
                _required(data, "presentation_offset"),
                f"{path}.presentation_offset",
            ),
            duration=_parse_optional_time(
                _required(data, "duration"), f"{path}.duration"
            ),
            frame_rate_mode=_parse_optional_enum(
                VideoFrameRateMode,
                _required(data, "frame_rate_mode"),
                f"{path}.frame_rate_mode",
            ),
            frame_rate=_parse_optional_rate(
                _required(data, "frame_rate"), f"{path}.frame_rate"
            ),
            display_transform=_parse_optional_display_transform(
                _required(data, "display_transform"),
                f"{path}.display_transform",
            ),
            coded_width_pixels=_optional_positive_int(
                _required(data, "coded_width_pixels"),
                f"{path}.coded_width_pixels",
            ),
            coded_height_pixels=_optional_positive_int(
                _required(data, "coded_height_pixels"),
                f"{path}.coded_height_pixels",
            ),
            pixel_aspect_ratio=_parse_optional_fraction(
                _required(data, "pixel_aspect_ratio"),
                f"{path}.pixel_aspect_ratio",
            ),
            sample_rate=_optional_positive_int(
                _required(data, "sample_rate"), f"{path}.sample_rate"
            ),
            channel_count=_optional_positive_int(
                _required(data, "channel_count"), f"{path}.channel_count"
            ),
        )
    except _ExpectedMediaBaselineValidationError as error:
        _raise_model_error(error, path=path)
    return stream


def _closed_mapping(
    value: object,
    path: str,
    fields: tuple[str, ...],
) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        _reject(path, "document_invalid", "value is not an object")
    for key in value:
        if not isinstance(key, str):
            _reject(path, "document_invalid", "object keys must be strings")
    unknown = sorted(key for key in value if key not in fields)
    if unknown:
        _reject(_join(path, unknown[0]), "unknown_field", "unknown field")
    for field in fields:
        if field not in value:
            _reject(_join(path, field), "missing_field", "missing field")
    return value


def _required(data: Mapping[str, object], field: str) -> object:
    return data[field]


def _array(value: object, path: str) -> list[object]:
    if not isinstance(value, list):
        _reject(path, "invalid_type", "value is not an array")
    return value


def _string(value: object, path: str) -> str:
    if not isinstance(value, str):
        _reject(path, "invalid_type", "value is not a string")
    return value


def _optional_string(value: object, path: str) -> str | None:
    return None if value is None else _string(value, path)


def _integer(value: object, path: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _reject(path, "invalid_type", "value is not an integer")
    return value


def _non_negative_int(value: object, path: str) -> int:
    result = _integer(value, path)
    if result < 0:
        _reject(path, "negative_integer", "value is negative")
    return result


def _positive_int(value: object, path: str) -> int:
    result = _integer(value, path)
    if result <= 0:
        _reject(path, "non_positive_integer", "value is not positive")
    return result


def _optional_integer(value: object, path: str) -> int | None:
    return None if value is None else _integer(value, path)


def _optional_positive_int(value: object, path: str) -> int | None:
    return None if value is None else _positive_int(value, path)


def _parse_enum(enum_type: type[Enum], value: object, path: str) -> Enum:
    raw = _string(value, path)
    try:
        return enum_type(raw)
    except ValueError as error:
        _reject(path, "unsupported_enum", "value is not a supported enum")
        raise AssertionError from error


def _parse_optional_enum(
    enum_type: type[Enum], value: object, path: str
) -> Enum | None:
    return None if value is None else _parse_enum(enum_type, value, path)


def _parse_fraction(value: object, path: str) -> Fraction:
    data = _closed_mapping(value, path, ("numerator", "denominator"))
    numerator = _positive_int(data["numerator"], f"{path}.numerator")
    denominator = _positive_int(data["denominator"], f"{path}.denominator")
    fraction = Fraction(numerator, denominator)
    if (fraction.numerator, fraction.denominator) != (numerator, denominator):
        _reject(path, "non_canonical_rational", "rational is not reduced")
    return fraction


def _parse_optional_fraction(value: object, path: str) -> Fraction | None:
    return None if value is None else _parse_fraction(value, path)


def _parse_time(value: object, path: str) -> Time:
    data = _closed_mapping(value, path, ("value", "timescale"))
    return Time(
        _integer(data["value"], f"{path}.value"),
        _positive_int(data["timescale"], f"{path}.timescale"),
    )


def _parse_optional_time(value: object, path: str) -> Time | None:
    return None if value is None else _parse_time(value, path)


def _parse_rate(value: object, path: str) -> FrameRate:
    fraction = _parse_fraction(value, path)
    return FrameRate(fraction.numerator, fraction.denominator)


def _parse_optional_rate(value: object, path: str) -> FrameRate | None:
    return None if value is None else _parse_rate(value, path)


def _parse_display_transform(value: object, path: str) -> VideoDisplayTransform:
    data = _closed_mapping(
        value,
        path,
        ("rotation_degrees_cw", "mirrored_horizontally"),
    )
    rotation = _integer(data["rotation_degrees_cw"], f"{path}.rotation_degrees_cw")
    if rotation not in (0, 90, 180, 270):
        _reject(
            f"{path}.rotation_degrees_cw",
            "document_invalid",
            "rotation is unsupported",
        )
    mirrored = data["mirrored_horizontally"]
    if not isinstance(mirrored, bool):
        _reject(
            f"{path}.mirrored_horizontally",
            "invalid_type",
            "value is not a boolean",
        )
    return VideoDisplayTransform(rotation, mirrored)


def _parse_optional_display_transform(
    value: object, path: str
) -> VideoDisplayTransform | None:
    return None if value is None else _parse_display_transform(value, path)


def _fraction_document(value: Fraction) -> dict[str, JSONValue]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _optional_fraction_document(
    value: Fraction | None,
) -> dict[str, JSONValue] | None:
    return None if value is None else _fraction_document(value)


def _time_document(value: Time) -> dict[str, JSONValue]:
    return {"value": value.value, "timescale": value.timescale}


def _optional_time_document(value: Time | None) -> dict[str, JSONValue] | None:
    return None if value is None else _time_document(value)


def _optional_enum_document(value: Enum | None) -> str | None:
    return None if value is None else value.value


def _optional_rate_document(value: FrameRate | None) -> dict[str, JSONValue] | None:
    return (
        None
        if value is None
        else _fraction_document(Fraction(value.numerator, value.denominator))
    )


def _optional_display_transform_document(
    value: VideoDisplayTransform | None,
) -> dict[str, JSONValue] | None:
    if value is None:
        return None
    return {
        "rotation_degrees_cw": value.rotation_degrees_cw,
        "mirrored_horizontally": value.mirrored_horizontally,
    }


def _raise_model_error(
    error: _ExpectedMediaBaselineValidationError,
    *,
    path: str | None = None,
) -> None:
    field = error.field
    if path is not None and field.startswith("physical_stream."):
        field = f"{path}.{field.removeprefix('physical_stream.')}"
    _reject(field, error.reason, "Core baseline value is invalid")


def _reject(field: str, reason: str, message: str) -> None:
    raise _ExpectedMediaBaselineCodecError(message, reason=reason, field=field)


def _join(path: str, field: str) -> str:
    return field if not path else f"{path}.{field}"
