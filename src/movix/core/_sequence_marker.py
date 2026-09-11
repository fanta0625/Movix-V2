from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ._types import EntityId, JSONValue
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode
from .time import Time


class MarkerColor(str, Enum):
    """Closed, controlled sequence-marker color tokens.

    The tokens are platform-neutral semantic names. Rendering owners map them
    to concrete colors; Core never persists raw RGB or Qt values.
    """

    DEFAULT = "default"
    RED = "red"
    AMBER = "amber"
    GREEN = "green"
    BLUE = "blue"
    VIOLET = "violet"
    MAGENTA = "magenta"


def _marker_error(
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
class SequenceMarker:
    """One persistent single-point marker owned by a Sequence.

    ``time`` is the exact, non-negative Sequence time. Frame alignment to the
    owning Sequence edit rate is validated by ``Sequence`` because a marker
    does not own the edit rate. ``name`` is the visible label and ``color`` is
    a closed controlled token.
    """

    id: EntityId
    time: Time
    name: str
    color: MarkerColor = MarkerColor.DEFAULT

    def __post_init__(self) -> None:
        marker_id = validate_entity_id(self.id)
        if not isinstance(self.time, Time):
            raise _marker_error(
                ErrorCode.INVALID_TIME,
                "invalid_sequence_marker",
                "SequenceMarker time must be a Time",
                entity_id=marker_id,
                path=f"sequence.markers.{marker_id}.time",
                details={"time": repr(self.time)},
            )
        if self.time < Time.zero():
            raise _marker_error(
                ErrorCode.INVALID_TIME,
                "invalid_sequence_marker",
                "SequenceMarker time must not be negative",
                entity_id=marker_id,
                path=f"sequence.markers.{marker_id}.time",
                details={"time": repr(self.time)},
            )
        if not isinstance(self.name, str) or not self.name.strip():
            raise _marker_error(
                ErrorCode.INVALID_PROJECT,
                "invalid_sequence_marker",
                "SequenceMarker name must be a visible non-empty string",
                entity_id=marker_id,
                path=f"sequence.markers.{marker_id}.name",
                details={"name": repr(self.name)},
            )
        if not isinstance(self.color, MarkerColor):
            raise _marker_error(
                ErrorCode.INVALID_PROJECT,
                "invalid_sequence_marker",
                "SequenceMarker color must be a MarkerColor",
                entity_id=marker_id,
                path=f"sequence.markers.{marker_id}.color",
                details={"color": repr(self.color)},
            )

        object.__setattr__(self, "id", marker_id)


__all__ = ["MarkerColor", "SequenceMarker"]
