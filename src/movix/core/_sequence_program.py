from __future__ import annotations

from collections.abc import Sequence as SequenceCollection
from dataclasses import dataclass
from fractions import Fraction

from ._audio_mix import AudioLimiter
from ._color import ProgramColorIntent
from ._sequence_marker import SequenceMarker
from ._types import EntityId, JSONValue
from .errors import CoreError, ErrorCode
from .time import FrameRate


def _model_error(
    code: ErrorCode,
    reason: str,
    message: str,
    *,
    entity_id: EntityId | None = None,
    path: str | None = None,
    details: dict[str, JSONValue] | None = None,
) -> CoreError:
    error_details: dict[str, JSONValue] = {"reason": reason}
    if details is not None:
        error_details.update(details)
    return CoreError(
        code,
        message,
        entity_id=entity_id,
        path=path,
        details=error_details,
    )


@dataclass(frozen=True, slots=True)
class ProgramCanvas:
    width_pixels: int
    height_pixels: int
    pixel_aspect_ratio: Fraction

    def __post_init__(self) -> None:
        for field_name, value in (
            ("width_pixels", self.width_pixels),
            ("height_pixels", self.height_pixels),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise _model_error(
                    ErrorCode.INVALID_PROJECT,
                    "invalid_program_canvas",
                    f"ProgramCanvas {field_name} must be a non-bool positive integer",
                    path=f"program_settings.canvas.{field_name}",
                    details={field_name: repr(value)},
                )

        if (
            not isinstance(self.pixel_aspect_ratio, Fraction)
            or self.pixel_aspect_ratio <= 0
        ):
            raise _model_error(
                ErrorCode.INVALID_PROJECT,
                "invalid_program_canvas",
                "ProgramCanvas pixel_aspect_ratio must be a positive Fraction",
                path="program_settings.canvas.pixel_aspect_ratio",
                details={
                    "pixel_aspect_ratio": repr(self.pixel_aspect_ratio),
                },
            )


@dataclass(frozen=True, slots=True)
class ProgramSettings:
    edit_rate: FrameRate
    canvas: ProgramCanvas
    color_intent: ProgramColorIntent = ProgramColorIntent()
    audio_limiter: AudioLimiter = AudioLimiter()

    def __post_init__(self) -> None:
        if not isinstance(self.edit_rate, FrameRate):
            raise _model_error(
                ErrorCode.INVALID_TIME,
                "invalid_program_settings",
                "ProgramSettings edit_rate must be a FrameRate",
                path="program_settings.edit_rate",
                details={"edit_rate": repr(self.edit_rate)},
            )
        if not isinstance(self.canvas, ProgramCanvas):
            raise _model_error(
                ErrorCode.INVALID_PROJECT,
                "invalid_program_settings",
                "ProgramSettings canvas must be a ProgramCanvas",
                path="program_settings.canvas",
                details={"canvas": repr(self.canvas)},
            )
        if not isinstance(self.color_intent, ProgramColorIntent):
            raise _model_error(
                ErrorCode.INVALID_PROJECT,
                "invalid_program_color_intent",
                "ProgramSettings color_intent must be a ProgramColorIntent",
                path="program_settings.color_intent",
                details={"color_intent": repr(self.color_intent)},
            )
        if not isinstance(self.audio_limiter, AudioLimiter):
            raise _model_error(
                ErrorCode.INVALID_PROJECT,
                "invalid_program_audio_limiter",
                "ProgramSettings audio_limiter must be an AudioLimiter",
                path="program_settings.audio_limiter",
                details={"audio_limiter": repr(self.audio_limiter)},
            )


def _validate_sequence_markers(
    *,
    sequence_id: EntityId,
    markers: object,
    program_settings: ProgramSettings,
) -> tuple[SequenceMarker, ...]:
    if isinstance(markers, (str, bytes, bytearray)) or not isinstance(
        markers, SequenceCollection
    ):
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "invalid_sequence_marker",
            "Sequence markers must be an ordered non-string Sequence",
            entity_id=sequence_id,
            path=f"sequences.{sequence_id}.markers",
            details={"value_type": type(markers).__name__},
        )

    marker_values = tuple(markers)
    seen_ids: set[EntityId] = set()
    for index, marker in enumerate(marker_values):
        if not isinstance(marker, SequenceMarker):
            raise _model_error(
                ErrorCode.INVALID_PROJECT,
                "invalid_sequence_marker",
                "Sequence markers must contain SequenceMarker values",
                entity_id=sequence_id,
                path=f"sequences.{sequence_id}.markers[{index}]",
                details={"value_type": type(marker).__name__},
            )
        if marker.id in seen_ids:
            raise _model_error(
                ErrorCode.DUPLICATE_ID,
                "invalid_sequence_marker",
                "Sequence marker IDs must be unique",
                entity_id=marker.id,
                path=f"sequences.{sequence_id}.markers.{marker.id}",
            )
        seen_ids.add(marker.id)
        if not program_settings.edit_rate.is_aligned(marker.time):
            raise _model_error(
                ErrorCode.FRAME_MISALIGNED,
                "frame_misaligned",
                "Sequence marker time is not aligned to the Sequence edit rate",
                entity_id=marker.id,
                path=f"sequences.{sequence_id}.markers.{marker.id}.time",
                details={"time": repr(marker.time)},
            )

    return tuple(sorted(marker_values, key=lambda marker: (marker.time, marker.id)))
