"""App-owned projection builder for the creative LUT inspector.

Owner: movix.app. Reads stable Project facts plus one fresh LUT library
resolution and produces the pure UI projection the Qt LUT panel consumes. It
never mutates the Project, never applies a LUT and never becomes a second LUT
truth.
"""

from __future__ import annotations

from dataclasses import dataclass

from movix.core import CoreError, VideoElement
from movix.media import LutLibrary, default_lut_library
from movix.ui import ClipLutProjection, LutLibraryItem

__all__ = [
    "ClipLutTarget",
    "build_clip_lut_target",
    "build_lut_library_items",
]


@dataclass(frozen=True, slots=True)
class ClipLutTarget:
    """One resolved creative-LUT inspector target."""

    projection: ClipLutProjection
    clip_id: str
    asset_id: str
    stream_id: str


def build_clip_lut_target(
    project: object,
    clip_id: str,
    project_revision: int,
    library: LutLibrary | None = None,
) -> ClipLutTarget | None:
    """Resolve the selected video Clip and its creative LUT availability.

    Returns None when the Clip is missing or has no video element; the Qt layer
    never resolves Timeline/Asset truth itself. ``available`` is the fresh
    library resolution of the exact applied content identity, so the panel can
    report missing content instead of showing a filtered-looking frame.
    """

    if library is None:
        active = default_lut_library()
    elif not isinstance(library, LutLibrary):
        raise TypeError("library must be a LutLibrary or None")
    else:
        active = library
    try:
        clip = project.timeline.get_clip(clip_id)
    except (AttributeError, CoreError):
        return None
    color = getattr(clip, "color", None)
    if color is None:
        return None
    video_element = next(
        (element for element in clip.elements if isinstance(element, VideoElement)),
        None,
    )
    if video_element is None:
        return None
    try:
        track = project.timeline.find_track_for_clip(clip.id)
    except (AttributeError, CoreError):
        return None
    lut = getattr(clip, "lut", None)
    available = (
        lut is None
        or lut.intensity == 0
        or active.resolve(lut).is_resolved
    )
    return ClipLutTarget(
        projection=ClipLutProjection(
            clip_id=clip.id,
            sequence_id=project.sequence.id,
            project_revision=project_revision,
            lut=lut,
            available=available,
            track_locked=bool(track.locked),
            clip_label=clip.name,
        ),
        clip_id=clip.id,
        asset_id=video_element.asset_id,
        stream_id=video_element.stream_id,
    )


def build_lut_library_items(
    library: LutLibrary | None = None,
) -> tuple[LutLibraryItem, ...]:
    """Project the usable library entries for the browsing list."""

    if library is None:
        active = default_lut_library()
    elif not isinstance(library, LutLibrary):
        raise TypeError("library must be a LutLibrary or None")
    else:
        active = library
    return tuple(
        LutLibraryItem(
            lut_id=entry.lut_id,
            name=entry.name,
            size=entry.size,
        )
        for entry in active.entries()
    )
