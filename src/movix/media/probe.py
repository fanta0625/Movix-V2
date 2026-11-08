from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from enum import Enum
from os import PathLike
from pathlib import Path
from stat import S_ISREG
from threading import Event
from typing import TypeAlias

from movix.core import (
    FrameRate,
    StreamKind,
    Time,
    VideoDisplayTransform,
    VideoFrameRateMode,
)

from .color import VideoColorFacts
from .errors import MediaError, MediaErrorDetails, _media_error


class _MediaProbeCancelled(Exception):
    """Internal control flow for cooperative observation cancellation."""


# AVFormat reports an unspecified sample aspect ratio as 0/1, which PyAV
# surfaces as None, and av_guess_sample_aspect_ratio keeps returning undefined
# 0/1 when it cannot determine a value.  Square pixels are therefore an
# explicit Movix normalization policy: the media observation owner maps an
# absent fact to 1/1 instead of dropping the stream.  Explicit non-1:1 values
# are always preserved unchanged.
_UNSPECIFIED_PIXEL_ASPECT_RATIO = Fraction(1, 1)


class CadenceProbeMode(str, Enum):
    NONE = "none"
    FULL_SCAN = "full_scan"


@dataclass(frozen=True, slots=True)
class MediaDiagnostic:
    code: str
    message: str
    container_stream_index: int | None = None
    details: MediaErrorDetails = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code:
            raise _media_error(
                "media_probe_failed",
                "Media diagnostic code must be a non-empty string",
            )
        if not isinstance(self.message, str):
            raise _media_error(
                "media_probe_failed",
                "Media diagnostic message must be a string",
            )
        _validate_optional_index(
            self.container_stream_index,
            field_name="container_stream_index",
        )
        object.__setattr__(self, "details", _freeze_details(self.details))


@dataclass(frozen=True, slots=True)
class IgnoredStream:
    container_stream_index: int
    stream_type: str
    format_stream_id: int | None
    reason: str

    def __post_init__(self) -> None:
        _validate_index(self.container_stream_index)
        _validate_format_stream_id(self.format_stream_id)
        if not isinstance(self.stream_type, str) or not self.stream_type:
            raise _media_error(
                "media_probe_failed",
                "Ignored stream type must be a non-empty string",
                container_stream_index=self.container_stream_index,
            )
        if not isinstance(self.reason, str) or not self.reason:
            raise _media_error(
                "media_probe_failed",
                "Ignored stream reason must be a non-empty string",
                container_stream_index=self.container_stream_index,
            )


@dataclass(frozen=True, slots=True)
class ProbedVideoStream:
    container_stream_index: int
    format_stream_id: int | None
    duration: Time | None
    first_presentation_time: Time
    presentation_offset: Time
    frame_rate_mode: VideoFrameRateMode
    frame_rate: FrameRate | None
    display_transform: VideoDisplayTransform
    color: VideoColorFacts
    time_base: Fraction | None = None
    coded_width_pixels: int | None = None
    coded_height_pixels: int | None = None
    pixel_aspect_ratio: Fraction | None = None
    # Header-only decode complexity facts. They are runtime observation values
    # (never persisted Project evidence) and are optional because a container
    # may describe a codec or pixel format the backend cannot name. A missing
    # value stays missing; it is never replaced by "lightweight".
    codec: str | None = None
    bit_depth: int | None = None
    chroma_subsampling: str | None = None
    # Container-declared frame rate. It is a *hint* for risk prediction only: a
    # quick observation never proves cadence, so this never becomes
    # ``frame_rate`` and never claims a constant cadence.
    declared_frame_rate: Fraction | None = None

    def __post_init__(self) -> None:
        _validate_common_stream(
            container_stream_index=self.container_stream_index,
            format_stream_id=self.format_stream_id,
            duration=self.duration,
            first_presentation_time=self.first_presentation_time,
            presentation_offset=self.presentation_offset,
        )
        if not isinstance(self.frame_rate_mode, VideoFrameRateMode):
            raise _stream_model_error(
                self.container_stream_index,
                "Video frame-rate mode must be a VideoFrameRateMode",
            )
        if self.frame_rate is not None and not isinstance(self.frame_rate, FrameRate):
            raise _stream_model_error(
                self.container_stream_index,
                "Video frame rate must be a FrameRate or None",
            )
        if (
            self.frame_rate_mode is VideoFrameRateMode.CONSTANT
            and self.frame_rate is None
        ) or (
            self.frame_rate_mode is not VideoFrameRateMode.CONSTANT
            and self.frame_rate is not None
        ):
            raise _stream_model_error(
                self.container_stream_index,
                "Video frame rate must exist only for constant cadence",
            )
        if not isinstance(self.display_transform, VideoDisplayTransform):
            raise _stream_model_error(
                self.container_stream_index,
                "Video display transform must be a VideoDisplayTransform",
            )
        if not isinstance(self.color, VideoColorFacts):
            raise _stream_model_error(
                self.container_stream_index,
                "Video color facts must be VideoColorFacts",
            )
        _validate_optional_positive_fraction(
            self.time_base,
            "time_base",
            self.container_stream_index,
        )
        _validate_optional_positive_dimensions(
            self.coded_width_pixels,
            "coded_width_pixels",
            self.container_stream_index,
        )
        _validate_optional_positive_dimensions(
            self.coded_height_pixels,
            "coded_height_pixels",
            self.container_stream_index,
        )
        _validate_optional_positive_fraction(
            self.pixel_aspect_ratio,
            "pixel_aspect_ratio",
            self.container_stream_index,
        )
        if self.codec is not None and (
            not isinstance(self.codec, str) or not self.codec.strip()
        ):
            raise _stream_model_error(
                self.container_stream_index,
                "Video codec must be a non-empty string or None",
            )
        if self.bit_depth is not None:
            _validate_optional_positive_dimensions(
                self.bit_depth,
                "bit_depth",
                self.container_stream_index,
            )
        if self.chroma_subsampling is not None and (
            not isinstance(self.chroma_subsampling, str)
            or not self.chroma_subsampling.strip()
        ):
            raise _stream_model_error(
                self.container_stream_index,
                "Video chroma subsampling must be a non-empty string or None",
            )
        _validate_optional_positive_fraction(
            self.declared_frame_rate,
            "declared_frame_rate",
            self.container_stream_index,
        )

    @property
    def kind(self) -> StreamKind:
        return StreamKind.VIDEO


@dataclass(frozen=True, slots=True)
class ProbedAudioStream:
    container_stream_index: int
    format_stream_id: int | None
    duration: Time | None
    first_presentation_time: Time
    presentation_offset: Time
    sample_rate: int | None
    time_base: Fraction | None = None
    language: str | None = None
    channel_count: int | None = None
    channel_layout: str | None = None

    def __post_init__(self) -> None:
        _validate_common_stream(
            container_stream_index=self.container_stream_index,
            format_stream_id=self.format_stream_id,
            duration=self.duration,
            first_presentation_time=self.first_presentation_time,
            presentation_offset=self.presentation_offset,
        )
        if self.sample_rate is not None and (
            isinstance(self.sample_rate, bool)
            or not isinstance(self.sample_rate, int)
            or self.sample_rate <= 0
        ):
            raise _stream_model_error(
                self.container_stream_index,
                "Audio sample rate must be a positive integer or None",
            )
        _validate_optional_positive_fraction(
            self.time_base,
            "time_base",
            self.container_stream_index,
        )
        if self.language is not None and (
            not isinstance(self.language, str) or not self.language.strip()
        ):
            raise _stream_model_error(
                self.container_stream_index,
                "Audio language must be a non-empty string or None",
            )
        _validate_optional_positive_dimensions(
            self.channel_count,
            "channel_count",
            self.container_stream_index,
        )
        if self.channel_layout is not None and (
            not isinstance(self.channel_layout, str)
            or not self.channel_layout.strip()
        ):
            raise _stream_model_error(
                self.container_stream_index,
                "Audio channel layout must be a non-empty string or None",
            )

    @property
    def kind(self) -> StreamKind:
        return StreamKind.AUDIO


ProbedStream: TypeAlias = ProbedVideoStream | ProbedAudioStream


@dataclass(frozen=True, slots=True)
class MediaProbe:
    cadence_probe_mode: CadenceProbeMode
    streams: tuple[ProbedStream, ...]
    ignored_streams: tuple[IgnoredStream, ...] = ()
    diagnostics: tuple[MediaDiagnostic, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.cadence_probe_mode, CadenceProbeMode):
            raise _media_error(
                "media_probe_failed",
                "cadence_probe_mode must be a CadenceProbeMode",
            )
        try:
            streams = tuple(self.streams)
            ignored_streams = tuple(self.ignored_streams)
            diagnostics = tuple(self.diagnostics)
        except TypeError as error:
            raise _media_error(
                "media_probe_failed",
                "MediaProbe collections must be iterable",
            ) from error
        if not streams:
            raise _media_error(
                "media_has_no_supported_streams",
                "MediaProbe must contain at least one supported A/V stream",
            )
        if any(
            not isinstance(stream, (ProbedVideoStream, ProbedAudioStream))
            for stream in streams
        ):
            raise _media_error(
                "media_probe_failed",
                "MediaProbe streams contain an unsupported value",
            )
        if any(not isinstance(stream, IgnoredStream) for stream in ignored_streams):
            raise _media_error(
                "media_probe_failed",
                "MediaProbe ignored_streams contain an unsupported value",
            )
        if any(not isinstance(value, MediaDiagnostic) for value in diagnostics):
            raise _media_error(
                "media_probe_failed",
                "MediaProbe diagnostics contain an unsupported value",
            )

        indexes = [stream.container_stream_index for stream in streams]
        if indexes != sorted(indexes) or len(indexes) != len(set(indexes)):
            raise _media_error(
                "media_probe_failed",
                "MediaProbe streams must have unique ascending container indexes",
            )
        ignored_indexes = [stream.container_stream_index for stream in ignored_streams]
        if ignored_indexes != sorted(ignored_indexes) or len(ignored_indexes) != len(
            set(ignored_indexes)
        ):
            raise _media_error(
                "media_probe_failed",
                "Ignored streams must have unique ascending container indexes",
            )
        if set(indexes).intersection(ignored_indexes):
            raise _media_error(
                "media_probe_failed",
                "A container stream cannot be both supported and ignored",
            )
        if self.cadence_probe_mode is CadenceProbeMode.NONE and any(
            isinstance(stream, ProbedVideoStream)
            and stream.frame_rate_mode is not VideoFrameRateMode.UNKNOWN
            for stream in streams
        ):
            raise _media_error(
                "media_probe_failed",
                "CadenceProbeMode.NONE may only contain unknown video cadence",
            )

        asset_origin = min(
            stream.first_presentation_time.to_fraction() for stream in streams
        )
        for stream in streams:
            expected_offset = (
                stream.first_presentation_time.to_fraction() - asset_origin
            )
            if stream.presentation_offset.to_fraction() != expected_offset:
                raise _media_error(
                    "media_probe_failed",
                    "Stream presentation_offset is not normalized to the Asset origin",
                    container_stream_index=stream.container_stream_index,
                    details={
                        "expected_offset": str(expected_offset),
                        "presentation_offset": str(
                            stream.presentation_offset.to_fraction()
                        ),
                    },
                )

        object.__setattr__(self, "streams", streams)
        object.__setattr__(self, "ignored_streams", ignored_streams)
        object.__setattr__(self, "diagnostics", diagnostics)


def probe_local_media(
    path: str | PathLike[str],
    *,
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.NONE,
    cancel_event: Event | None = None,
) -> MediaProbe:
    """Read one local media file and return a backend-free immutable probe."""
    if not isinstance(cadence_probe_mode, CadenceProbeMode):
        raise _media_error(
            "media_probe_failed",
            "cadence_probe_mode must be a CadenceProbeMode",
        )
    if cancel_event is not None and not isinstance(cancel_event, Event):
        raise TypeError("cancel_event must be an Event or None")
    _check_cancelled(cancel_event)
    try:
        media_path = Path(path)
    except (TypeError, ValueError) as error:
        raise _media_error(
            "media_file_missing",
            "Media path must be a local filesystem path",
        ) from error

    try:
        path_stat = media_path.stat()
    except FileNotFoundError as error:
        raise _media_error(
            "media_file_missing",
            f"Media file does not exist: {media_path}",
        ) from error
    except PermissionError as error:
        raise _media_error(
            "media_access_denied",
            f"Permission denied while reading media: {media_path}",
        ) from error
    except OSError as error:
        raise _media_error(
            "media_open_failed",
            f"Unable to inspect media path {media_path}: {error}",
        ) from error
    if not S_ISREG(path_stat.st_mode):
        raise _media_error(
            "media_not_file",
            f"Media path is not a file: {media_path}",
        )

    from ._pyav import probe_with_pyav

    return probe_with_pyav(
        media_path,
        cadence_probe_mode,
        cancel_event=cancel_event,
    )


def _check_cancelled(cancel_event: Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise _MediaProbeCancelled()


def _validate_common_stream(
    *,
    container_stream_index: int,
    format_stream_id: int | None,
    duration: Time | None,
    first_presentation_time: Time,
    presentation_offset: Time,
) -> None:
    _validate_index(container_stream_index)
    _validate_format_stream_id(format_stream_id)
    if duration is not None and (
        not isinstance(duration, Time) or duration <= Time.zero()
    ):
        raise _stream_model_error(
            container_stream_index,
            "Stream duration must be a positive Time or None",
        )
    if not isinstance(first_presentation_time, Time):
        raise _stream_model_error(
            container_stream_index,
            "First presentation time must be a Time",
        )
    if not isinstance(presentation_offset, Time) or presentation_offset < Time.zero():
        raise _stream_model_error(
            container_stream_index,
            "Presentation offset must be a non-negative Time",
        )


def _validate_index(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _media_error(
            "media_probe_failed",
            "Container stream index must be a non-negative integer",
        )


def _validate_optional_index(value: object, *, field_name: str) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _media_error(
            "media_probe_failed",
            f"{field_name} must be a non-negative integer or None",
        )


def _validate_format_stream_id(value: object) -> None:
    if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
        raise _media_error(
            "media_probe_failed",
            "Format stream ID must be an integer or None",
        )


def _validate_optional_positive_fraction(
    value: object,
    field_name: str,
    stream_index: int,
) -> None:
    if value is not None and (
        not isinstance(value, Fraction) or value <= 0
    ):
        raise _stream_model_error(
            stream_index,
            f"{field_name} must be a positive Fraction or None",
        )


def _validate_optional_positive_dimensions(
    value: object,
    field_name: str,
    stream_index: int,
) -> None:
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int) or value <= 0
    ):
        raise _stream_model_error(
            stream_index,
            f"{field_name} must be a positive integer or None",
        )


def _stream_model_error(index: int, message: str) -> MediaError:
    return _media_error(
        "media_probe_failed",
        message,
        container_stream_index=index if isinstance(index, int) else None,
    )


def _freeze_details(value: object) -> MediaErrorDetails:
    try:
        pairs = tuple(value)  # type: ignore[arg-type]
    except TypeError as error:
        raise _media_error(
            "media_probe_failed",
            "Diagnostic details must be an iterable of string pairs",
        ) from error
    frozen: list[tuple[str, str]] = []
    for pair in pairs:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise _media_error(
                "media_probe_failed",
                "Diagnostic details must contain string pairs",
            )
        key, item = pair
        if not isinstance(key, str) or not isinstance(item, str):
            raise _media_error(
                "media_probe_failed",
                "Diagnostic detail keys and values must be strings",
            )
        frozen.append((key, item))
    return tuple(sorted(frozen))


__all__ = [
    "CadenceProbeMode",
    "IgnoredStream",
    "MediaDiagnostic",
    "MediaProbe",
    "ProbedAudioStream",
    "ProbedStream",
    "ProbedVideoStream",
    "probe_local_media",
]
