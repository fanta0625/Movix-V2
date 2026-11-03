"""App-owned projection builder for the Program Monitor compositing editor.

Owner: ``movix.app``. This module reads the current Project and produces the
pure UI projection the Qt monitor consumes. It performs no mutation and owns no
Project state: the numeric/pixel truth stays Clip-owned in ``movix.core`` and
the physical pixel stage stays the single shared ``movix.media`` compositor.
"""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    ClipTransform,
    CoreError,
    StreamKind,
    Time,
    TimeRange,
    VideoElement,
)
from movix.ui._compositing_editor import (
    ClipCompositingEditorProjection,
    source_display_extent,
)

__all__ = [
    "build_clip_compositing_projection",
    "clip_local_time",
]

_BUILD_FAILURES = (AttributeError, CoreError, TypeError, ValueError)


def clip_local_time(clip_range: TimeRange, program_time: Time) -> Time:
    """Return the Clip-local instant of one accepted Program position.

    This is the single rule every instant-scoped editor surface uses (the
    keyframe Inspector, the single-object alignments and the canvas overlay's
    Crop-aware geometry): an instant is resolved once, here, and never derived
    again downstream.
    """

    if not isinstance(clip_range, TimeRange):
        raise TypeError("clip_range must be a TimeRange")
    if not isinstance(program_time, Time):
        raise TypeError("program_time must be a Time")
    return program_time - clip_range.start


def build_clip_compositing_projection(
    project: object,
    clip_id: str,
    project_revision: int,
    *,
    program_time: Time,
) -> ClipCompositingEditorProjection | None:
    """Build the monitor editor projection for one selected video Clip.

    Reads only stable Project facts: the Clip's own compositing, its video
    element, the admitted physical source geometry and the accepted Program
    position, which resolves the Clip-local instant the projection describes.
    It never guesses a missing source extent; an unresolvable geometry returns
    ``None`` so the overlay stays hidden and the numeric fields remain unbound.
    """

    if not isinstance(program_time, Time):
        raise TypeError("program_time must be a Time")
    try:
        clip = project.timeline.get_clip(clip_id)
    except _BUILD_FAILURES:
        return None
    try:
        track = project.timeline.find_track_for_clip(clip.id)
    except _BUILD_FAILURES:
        return None
    return _build_clip_projection(
        project,
        clip,
        track,
        project_revision,
        local_time=clip_local_time(clip.timeline_range, program_time),
    )


def _build_clip_projection(
    project: object,
    clip: object,
    track: object,
    project_revision: int,
    *,
    local_time: Time,
    transform: ClipTransform | None = None,
) -> ClipCompositingEditorProjection | None:
    """Build one Clip's editor projection from an already resolved Track.

    ``transform`` overrides the persistent static Transform, so the canvas
    selection view can carry the **evaluated** Transform of an animated Clip
    through the same geometry builder. Passing ``None`` keeps the persisted
    static value, which is what the Inspector editor binds. ``local_time`` is
    the Clip-local instant the caller already resolved; the builder never
    derives time itself.
    """

    if not isinstance(local_time, Time):
        raise TypeError("local_time must be a Time")
    compositing = getattr(clip, "compositing", None)
    if compositing is None:
        return None
    video_element = next(
        (element for element in clip.elements if isinstance(element, VideoElement)),
        None,
    )
    if video_element is None:
        return None
    try:
        asset = project.get_asset(video_element.asset_id)
        stream = asset.get_stream(video_element.stream_id)
    except _BUILD_FAILURES:
        return None
    baseline = getattr(asset, "expected_media_baseline", None)
    binding = getattr(stream, "binding", None)
    physical = None
    if baseline is not None and binding is not None:
        physical = next(
            (
                candidate
                for candidate in baseline.physical_streams
                if candidate.container_stream_index
                == binding.container_stream_index
                and candidate.kind is StreamKind.VIDEO
            ),
            None,
        )
    if (
        physical is None
        or physical.coded_width_pixels is None
        or physical.coded_height_pixels is None
    ):
        return None
    display_transform = physical.display_transform or stream.display_transform
    try:
        source_width, source_height = source_display_extent(
            physical.coded_width_pixels,
            physical.coded_height_pixels,
            physical.pixel_aspect_ratio or Fraction(1, 1),
            display_transform,
        )
        return ClipCompositingEditorProjection(
            clip_id=clip.id,
            sequence_id=project.sequence.id,
            project_revision=project_revision,
            transform=(
                compositing.transform if transform is None else transform
            ),
            opacity=compositing.opacity,
            blend_mode=compositing.blend_mode,
            source_display_width=source_width,
            source_display_height=source_height,
            canvas=project.sequence.program_settings.canvas,
            local_time=local_time,
            effects=clip.effects,
            track_locked=track.locked,
            speed=clip.speed,
            is_freeze=clip.is_freeze,
            retained_source_span=video_element.source_range,
            edit_rate=project.sequence.program_settings.edit_rate,
        )
    except _BUILD_FAILURES:
        return None
