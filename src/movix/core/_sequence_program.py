from __future__ import annotations

from collections.abc import Sequence as SequenceCollection
from dataclasses import dataclass
from fractions import Fraction

from ._sequence_marker import SequenceMarker
from ._types import EntityId, JSONValue
from ._validation import validate_entity_id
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


def _require_ordered_sequence(
    value: SequenceCollection[object],
    *,
    field_name: str,
) -> tuple[object, ...]:
    if isinstance(value, (str, bytes, bytearray)) or not isinstance(
        value, SequenceCollection
    ):
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "invalid_sequence",
            f"{field_name} must be an ordered non-string Sequence",
            path=field_name,
            details={"value_type": type(value).__name__},
        )
    return tuple(value)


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


@dataclass(frozen=True, slots=True)
class Sequence:
    id: EntityId
    name: str
    timeline_id: EntityId
    program_settings: ProgramSettings
    markers: tuple[SequenceMarker, ...] = ()
    main_video_track_id: EntityId | None = None

    def __post_init__(self) -> None:
        sequence_id = validate_entity_id(self.id)
        timeline_id = validate_entity_id(self.timeline_id)
        if not isinstance(self.name, str):
            raise _model_error(
                ErrorCode.INVALID_PROJECT,
                "invalid_sequence",
                "Sequence name must be a string",
                entity_id=sequence_id,
                path=f"sequences.{sequence_id}.name",
                details={"name": repr(self.name)},
            )
        if not isinstance(self.program_settings, ProgramSettings):
            raise _model_error(
                ErrorCode.INVALID_PROJECT,
                "invalid_sequence",
                "Sequence program_settings must be ProgramSettings",
                entity_id=sequence_id,
                path=f"sequences.{sequence_id}.program_settings",
                details={"program_settings": repr(self.program_settings)},
            )

        object.__setattr__(self, "id", sequence_id)
        object.__setattr__(self, "timeline_id", timeline_id)
        if self.main_video_track_id is not None:
            object.__setattr__(
                self,
                "main_video_track_id",
                validate_entity_id(self.main_video_track_id),
            )
        object.__setattr__(
            self,
            "markers",
            _validate_sequence_markers(
                sequence_id=sequence_id,
                markers=self.markers,
                program_settings=self.program_settings,
            ),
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


@dataclass(frozen=True, slots=True, init=False)
class SequenceProgramModel:
    sequences: tuple[Sequence, ...]
    timeline_graph_ids: tuple[EntityId, ...]

    def __init__(
        self,
        *,
        sequences: SequenceCollection[Sequence],
        timeline_graph_ids: SequenceCollection[EntityId],
    ) -> None:
        sequence_values = _require_ordered_sequence(
            sequences,
            field_name="sequences",
        )
        graph_ids = _require_ordered_sequence(
            timeline_graph_ids,
            field_name="timeline_graph_ids",
        )

        for index, sequence in enumerate(sequence_values):
            if not isinstance(sequence, Sequence):
                raise _model_error(
                    ErrorCode.INVALID_PROJECT,
                    "invalid_sequence",
                    "SequenceProgramModel sequences must contain Sequence values",
                    path=f"sequences[{index}]",
                    details={"value_type": type(sequence).__name__},
                )

        validated_graph_ids: list[EntityId] = []
        for index, graph_id in enumerate(graph_ids):
            try:
                validated_graph_ids.append(validate_entity_id(graph_id))
            except CoreError as error:
                raise CoreError(
                    error.code,
                    error.message,
                    entity_id=error.entity_id,
                    path=f"timeline_graph_ids[{index}]",
                    details=error.details,
                ) from error

        object.__setattr__(self, "sequences", sequence_values)
        object.__setattr__(self, "timeline_graph_ids", tuple(validated_graph_ids))
        validate_sequence_program_model(self)


def validate_sequence_program_model(model: SequenceProgramModel) -> None:
    if not isinstance(model, SequenceProgramModel):
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "invalid_sequence",
            "model must be a SequenceProgramModel",
            details={"value_type": type(model).__name__},
        )

    graph_ids = set(model.timeline_graph_ids)
    if len(graph_ids) != len(model.timeline_graph_ids):
        raise _model_error(
            ErrorCode.DUPLICATE_ID,
            "invalid_sequence",
            "Timeline graph IDs must be unique in the target model",
            path="timeline_graph_ids",
        )

    if len(model.timeline_graph_ids) != 1:
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "sequence_graph_count_mismatch",
            "The first target model must contain exactly one Timeline graph",
            path="timeline_graph_ids",
            details={"timeline_graph_count": len(model.timeline_graph_ids)},
        )

    sequence_ids: set[EntityId] = set()
    graph_owners: dict[EntityId, EntityId] = {}
    for sequence in model.sequences:
        if sequence.id in sequence_ids:
            raise _model_error(
                ErrorCode.DUPLICATE_ID,
                "invalid_sequence",
                "Sequence IDs must be unique in the target model",
                entity_id=sequence.id,
                path=f"sequences.{sequence.id}",
            )
        sequence_ids.add(sequence.id)

        if sequence.timeline_id not in graph_ids:
            raise _model_error(
                ErrorCode.ENTITY_NOT_FOUND,
                "sequence_graph_missing",
                "Sequence references a Timeline graph that is not in the target model",
                entity_id=sequence.timeline_id,
                path=f"sequences.{sequence.id}.timeline_id",
                details={"sequence_id": sequence.id},
            )

        previous_owner = graph_owners.get(sequence.timeline_id)
        if previous_owner is not None:
            raise _model_error(
                ErrorCode.INVALID_PROJECT,
                "graph_owner_conflict",
                "A mutable Timeline graph can have at most one Sequence owner",
                entity_id=sequence.timeline_id,
                path=f"timeline_graph_ids.{sequence.timeline_id}",
                details={
                    "first_sequence_id": previous_owner,
                    "conflicting_sequence_id": sequence.id,
                },
            )
        graph_owners[sequence.timeline_id] = sequence.id

    if len(model.sequences) != 1:
        raise _model_error(
            ErrorCode.INVALID_PROJECT,
            "sequence_count_mismatch",
            "The first target model must contain exactly one Sequence",
            path="sequences",
            details={"sequence_count": len(model.sequences)},
        )
