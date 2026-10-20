"""App-owned projection builder for the Program Monitor Color inspector.

Owner: movix.app. Reads stable Project facts and produces the pure UI projection
the Qt Color panel consumes. It never mutates the Project, never observes media
itself and never becomes a second color truth.
"""

from __future__ import annotations

from dataclasses import dataclass

from movix.core import CoreError, VideoColorInterpretation, VideoElement
from movix.ui import ClipColorProjection

__all__ = ["ClipColorTarget", "build_clip_color_target"]

_PROGRAM_INTENT_TEXT = "BT.709 SDR (limited)"


@dataclass(frozen=True, slots=True)
class ClipColorTarget:
    """One resolved Color inspector target, including its media binding."""

    projection: ClipColorProjection
    clip_id: str
    asset_id: str
    stream_id: str
    media_path: str
    container_stream_index: int | None
    interpretation: VideoColorInterpretation | None


def build_clip_color_target(
    project: object,
    clip_id: str,
    project_revision: int,
) -> ClipColorTarget | None:
    """Resolve the selected video Clip, its Asset/Stream and color decision.

    Returns None when the Clip is missing, has no video element, has no
    resolvable Asset/Stream or the Track cannot be resolved. The Qt layer never
    resolves Timeline/Asset truth itself; it consumes this app-owned target.
    """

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
        asset = project.get_asset(video_element.asset_id)
        stream = asset.get_stream(video_element.stream_id)
        target = asset.semantic_media_target
        media_path = target.normalized_absolute_path
        binding = getattr(stream, "binding", None)
        interpretation = project.get_color_interpretation(
            asset.id, stream.id
        )
    except (AttributeError, CoreError):
        return None
    return ClipColorTarget(
        projection=ClipColorProjection(
            clip_id=clip.id,
            sequence_id=project.sequence.id,
            project_revision=project_revision,
            color=color,
            track_locked=bool(track.locked),
            clip_label=clip.name,
            program_intent_text=_PROGRAM_INTENT_TEXT,
            has_interpretation=interpretation is not None,
        ),
        clip_id=clip.id,
        asset_id=asset.id,
        stream_id=stream.id,
        media_path=media_path,
        container_stream_index=(
            None if binding is None else binding.container_stream_index
        ),
        interpretation=interpretation,
    )
