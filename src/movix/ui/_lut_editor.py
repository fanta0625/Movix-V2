"""Pure creative-LUT inspector projection shared by app and Qt.

Owner: movix.ui. This module carries no Qt, media or native import. It is the
pure value the app layer builds and the Qt panel renders; the persistent truth
stays in movix.core and the physical LUT content stays in movix.media.
"""

from __future__ import annotations

from dataclasses import dataclass

from movix.core import ClipCreativeLut

__all__ = ["ClipLutProjection", "LutLibraryItem"]


@dataclass(frozen=True, slots=True)
class LutLibraryItem:
    """One browsable creative LUT of the library, addressed by content identity."""

    lut_id: str
    name: str
    size: int

    def __post_init__(self) -> None:
        if not isinstance(self.lut_id, str) or not self.lut_id:
            raise ValueError("lut_id must be a non-empty content identity")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty display label")
        if isinstance(self.size, bool) or not isinstance(self.size, int):
            raise ValueError("size must be an integer")
        if self.size < 2:
            raise ValueError("size must be at least the smallest 3D grid")

    def reference(self, intensity) -> ClipCreativeLut:
        """Return the persistent reference applying this entry."""

        return ClipCreativeLut(
            lut_id=self.lut_id,
            name=self.name,
            size=self.size,
            intensity=intensity,
        )


@dataclass(frozen=True, slots=True)
class ClipLutProjection:
    """One selected video Clip projected for the creative LUT inspector.

    ``available`` is the consumer's fresh resolution of the applied reference:
    False means the recorded content is not usable right now, so the panel must
    report it and offer replacing or removing the LUT instead of pretending the
    frame is filtered.
    """

    clip_id: str
    sequence_id: str
    project_revision: int
    lut: ClipCreativeLut | None
    available: bool
    track_locked: bool
    clip_label: str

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
        if self.lut is not None and not isinstance(self.lut, ClipCreativeLut):
            raise TypeError("lut must be a ClipCreativeLut or None")
        if not isinstance(self.available, bool):
            raise TypeError("available must be a bool")
        if not isinstance(self.track_locked, bool):
            raise TypeError("track_locked must be a bool")
