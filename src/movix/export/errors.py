from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping


class ExportPlanErrorCode(str, Enum):
    INVALID_PROJECT = "export_invalid_project"
    NO_VIDEO_PROGRAM = "export_no_video_program"
    UNSUPPORTED_ITEM = "export_unsupported_item"
    FRAME_RATE_UNSUPPORTED = "export_frame_rate_unsupported"
    PRESET_UNSUPPORTED = "export_preset_unsupported"
    FRAME_INDEX_OUT_OF_RANGE = "export_frame_index_out_of_range"
    SEGMENT_INDEX_OUT_OF_RANGE = "export_segment_index_out_of_range"
    AUDIO_FRAME_OUT_OF_RANGE = "export_audio_frame_out_of_range"


ExportPlanErrorDetails = tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class ExportPlanError(Exception):
    """A stable failure raised while building or consuming a pure ExportPlan."""

    code: ExportPlanErrorCode
    message: str
    entity_id: str | None = None
    path: str | None = None
    details: ExportPlanErrorDetails = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, ExportPlanErrorCode):
            raise TypeError("ExportPlanError code must be an ExportPlanErrorCode")
        if not isinstance(self.message, str):
            raise TypeError("ExportPlanError message must be a string")
        pairs = tuple(tuple(pair) for pair in self.details)
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in pairs
        ):
            raise TypeError("ExportPlanError details must contain string pairs")
        object.__setattr__(self, "details", tuple(sorted(pairs)))
        Exception.__init__(self, self.message)

    def __str__(self) -> str:
        return self.message


def _export_plan_error(
    code: ExportPlanErrorCode,
    message: str,
    *,
    entity_id: str | None = None,
    path: str | None = None,
    details: Mapping[str, object] | None = None,
) -> ExportPlanError:
    return ExportPlanError(
        code=code,
        message=message,
        entity_id=entity_id,
        path=path,
        details=tuple(
            sorted(
                (key, value if isinstance(value, str) else repr(value))
                for key, value in (details or {}).items()
            )
        ),
    )


__all__ = [
    "ExportPlanError",
    "ExportPlanErrorCode",
    "ExportPlanErrorDetails",
]
