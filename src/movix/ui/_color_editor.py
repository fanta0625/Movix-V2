"""Pure Color inspector projection shared by app and Qt.

Owner: movix.ui. This module carries no Qt or native import. It is the pure
value the app layer builds and the Qt panel renders; the persistent truth stays
in movix.core and the physical pixels stay in movix.media.
"""

from __future__ import annotations

from dataclasses import dataclass

from movix.core import ClipColorAdjustments

__all__ = ["ClipColorProjection"]


@dataclass(frozen=True, slots=True)
class ClipColorProjection:
    """One selected video Clip projected for the Color inspector."""

    clip_id: str
    sequence_id: str
    project_revision: int
    color: ClipColorAdjustments
    track_locked: bool
    clip_label: str
    program_intent_text: str
    has_interpretation: bool

    def __post_init__(self) -> None:
        for field_name in ("clip_id", "sequence_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty string")
        if not isinstance(self.clip_label, str):
            raise TypeError("clip_label must be a string")
        if (
            isinstance(self.project_revision, bool)
            or not isinstance(self.project_revision, int)
            or self.project_revision < 0
        ):
            raise ValueError("project_revision must be a non-negative integer")
        if not isinstance(self.color, ClipColorAdjustments):
            raise TypeError("color must be a ClipColorAdjustments")
        if not isinstance(self.track_locked, bool):
            raise TypeError("track_locked must be a bool")
        if not isinstance(self.program_intent_text, str) or not self.program_intent_text:
            raise ValueError("program_intent_text must be non-empty")
        if not isinstance(self.has_interpretation, bool):
            raise TypeError("has_interpretation must be a bool")
