"""Private immutable values for an expected media baseline.

This module owns only the Core signature shape and its in-memory validation.
Observation, comparison, persistence, and media I/O belong to later boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .enums import StreamKind, VideoFrameRateMode
from .models import VideoDisplayTransform
from .time import FrameRate, Time


_EXPECTED_MEDIA_SIGNATURE_KIND = "lightweight_file_stream.v0.1"


class _ExpectedMediaBaselineValidationError(ValueError):
    """Private structured validation failure for baseline values."""

    def __init__(self, message: str, *, field: str, reason: str) -> None:
        super().__init__(message)
        self.field = field
        self.reason = reason


def _invalid(field: str, reason: str, message: str) -> None:
    raise _ExpectedMediaBaselineValidationError(
        message,
        field=field,
        reason=reason,
    )


def _require_int(value: object, *, field: str, non_negative: bool = False) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        _invalid(field, "invalid_integer", f"{field} must be an integer")
    if non_negative and value < 0:  # type: ignore[operator]
        _invalid(
            field,
            "negative_integer",
            f"{field} must be a non-negative integer",
        )


def _require_positive_int(value: object, *, field: str) -> None:
    _require_int(value, field=field)
    if value <= 0:  # type: ignore[operator]
        _invalid(field, "non_positive_integer", f"{field} must be positive")


def _require_fraction(value: object, *, field: str) -> None:
    if not isinstance(value, Fraction) or value <= 0:
        _invalid(
            field,
            "invalid_positive_fraction",
            f"{field} must be a positive Fraction",
        )


def _require_optional(value: object, expected_type: type, *, field: str) -> None:
    if value is not None and not isinstance(value, expected_type):
        _invalid(
            field,
            "invalid_type",
            f"{field} must be {expected_type.__name__} or None",
        )


@dataclass(frozen=True, slots=True)
class PhysicalStreamSignature:
    container_stream_index: int
    format_stream_id: int | None
    kind: StreamKind
    time_base: Fraction
    first_presentation_time: Time
    presentation_offset: Time
    duration: Time | None
    frame_rate_mode: VideoFrameRateMode | None
    frame_rate: FrameRate | None
    display_transform: VideoDisplayTransform | None
    coded_width_pixels: int | None
    coded_height_pixels: int | None
    pixel_aspect_ratio: Fraction | None
    sample_rate: int | None
    channel_count: int | None = None

    def __post_init__(self) -> None:
        field_prefix = "physical_stream"
        _require_int(
            self.container_stream_index,
            field=f"{field_prefix}.container_stream_index",
            non_negative=True,
        )
        if self.format_stream_id is not None:
            _require_int(
                self.format_stream_id,
                field=f"{field_prefix}.format_stream_id",
            )
        if not isinstance(self.kind, StreamKind):
            _invalid(
                f"{field_prefix}.kind",
                "invalid_stream_kind",
                "physical_stream.kind must be a StreamKind",
            )
        _require_fraction(self.time_base, field=f"{field_prefix}.time_base")
        if not isinstance(self.first_presentation_time, Time):
            _invalid(
                f"{field_prefix}.first_presentation_time",
                "invalid_time",
                "physical_stream.first_presentation_time must be a Time",
            )
        if not isinstance(self.presentation_offset, Time):
            _invalid(
                f"{field_prefix}.presentation_offset",
                "invalid_time",
                "physical_stream.presentation_offset must be a Time",
            )
        _require_optional(
            self.duration,
            Time,
            field=f"{field_prefix}.duration",
        )
        _require_optional(
            self.frame_rate_mode,
            VideoFrameRateMode,
            field=f"{field_prefix}.frame_rate_mode",
        )
        _require_optional(
            self.frame_rate,
            FrameRate,
            field=f"{field_prefix}.frame_rate",
        )
        _require_optional(
            self.display_transform,
            VideoDisplayTransform,
            field=f"{field_prefix}.display_transform",
        )
        for field_name, value in (
            ("coded_width_pixels", self.coded_width_pixels),
            ("coded_height_pixels", self.coded_height_pixels),
        ):
            if value is not None:
                _require_positive_int(value, field=f"{field_prefix}.{field_name}")
        if self.pixel_aspect_ratio is not None:
            _require_fraction(
                self.pixel_aspect_ratio,
                field=f"{field_prefix}.pixel_aspect_ratio",
            )
        if self.sample_rate is not None:
            _require_positive_int(
                self.sample_rate,
                field=f"{field_prefix}.sample_rate",
            )
        if self.channel_count is not None:
            _require_positive_int(
                self.channel_count,
                field=f"{field_prefix}.channel_count",
            )

        if self.kind is StreamKind.VIDEO:
            self._validate_video_fields(field_prefix)
        elif self.kind is StreamKind.AUDIO:
            self._validate_audio_fields(field_prefix)
        else:
            _invalid(
                f"{field_prefix}.kind",
                "unsupported_stream_kind",
                "physical_stream.kind must be video or audio",
            )

    def _validate_video_fields(self, field_prefix: str) -> None:
        if self.frame_rate_mode is None:
            _invalid(
                f"{field_prefix}.frame_rate_mode",
                "missing_video_field",
                "video frame_rate_mode must not be None",
            )
        if (
            self.frame_rate_mode is VideoFrameRateMode.CONSTANT
            and self.frame_rate is None
        ) or (
            self.frame_rate_mode is not VideoFrameRateMode.CONSTANT
            and self.frame_rate is not None
        ):
            _invalid(
                f"{field_prefix}.frame_rate",
                "invalid_video_frame_rate_combination",
                "video frame_rate exists only for constant frame-rate mode",
            )
        if self.display_transform is None:
            _invalid(
                f"{field_prefix}.display_transform",
                "missing_video_field",
                "video display_transform must not be None",
            )
        if self.coded_width_pixels is None:
            _invalid(
                f"{field_prefix}.coded_width_pixels",
                "missing_video_field",
                "video coded_width_pixels must not be None",
            )
        if self.coded_height_pixels is None:
            _invalid(
                f"{field_prefix}.coded_height_pixels",
                "missing_video_field",
                "video coded_height_pixels must not be None",
            )
        if self.pixel_aspect_ratio is None:
            _invalid(
                f"{field_prefix}.pixel_aspect_ratio",
                "missing_video_field",
                "video pixel_aspect_ratio must not be None",
            )
        if self.sample_rate is not None:
            _invalid(
                f"{field_prefix}.sample_rate",
                "invalid_video_field",
                "video sample_rate must be None",
            )
        if self.channel_count is not None:
            _invalid(
                f"{field_prefix}.channel_count",
                "invalid_video_field",
                "video channel_count must be None",
            )

    def _validate_audio_fields(self, field_prefix: str) -> None:
        if self.sample_rate is None:
            _invalid(
                f"{field_prefix}.sample_rate",
                "missing_audio_field",
                "audio sample_rate must be positive",
            )
        for field_name, value in (
            ("frame_rate_mode", self.frame_rate_mode),
            ("frame_rate", self.frame_rate),
            ("display_transform", self.display_transform),
            ("coded_width_pixels", self.coded_width_pixels),
            ("coded_height_pixels", self.coded_height_pixels),
            ("pixel_aspect_ratio", self.pixel_aspect_ratio),
        ):
            if value is not None:
                _invalid(
                    f"{field_prefix}.{field_name}",
                    "invalid_audio_field",
                    f"audio {field_name} must be None",
                )


@dataclass(frozen=True, slots=True)
class ExpectedMediaBaseline:
    signature_kind: str
    file_identity: str | None
    size_bytes: int
    modified_time_ns: int
    physical_streams: tuple[PhysicalStreamSignature, ...]

    def __post_init__(self) -> None:
        if (
            not isinstance(self.signature_kind, str)
            or self.signature_kind != _EXPECTED_MEDIA_SIGNATURE_KIND
        ):
            _invalid(
                "signature_kind",
                "unsupported_signature_kind",
                "signature_kind must be lightweight_file_stream.v0.1",
            )
        if self.file_identity is not None and (
            not isinstance(self.file_identity, str) or not self.file_identity
        ):
            _invalid(
                "file_identity",
                "invalid_file_identity",
                "file_identity must be None or a non-empty string",
            )
        _require_int(self.size_bytes, field="size_bytes", non_negative=True)
        _require_int(self.modified_time_ns, field="modified_time_ns")

        try:
            physical_streams = tuple(self.physical_streams)
        except TypeError as error:
            _invalid(
                "physical_streams",
                "invalid_collection",
                "physical_streams must be an ordered collection",
            )
            raise AssertionError from error
        if not physical_streams:
            _invalid(
                "physical_streams",
                "empty_collection",
                "physical_streams must contain at least one stream",
            )
        for index, stream in enumerate(physical_streams):
            field = f"physical_streams[{index}]"
            if not isinstance(stream, PhysicalStreamSignature):
                _invalid(
                    field,
                    "invalid_stream_signature",
                    f"{field} must be a PhysicalStreamSignature",
                )
            if index and (
                physical_streams[index - 1].container_stream_index
                >= stream.container_stream_index
            ):
                _invalid(
                    f"{field}.container_stream_index",
                    "non_increasing_stream_indices",
                    "physical_streams must be strictly ordered by "
                    "container_stream_index",
                )
        object.__setattr__(self, "physical_streams", physical_streams)
