"""App-owned projection builder for the keyframe Inspector and Timeline lane.

Owner: ``movix.app``. This module reads the current Project plus the current
Program position and produces the pure projection the Qt surfaces consume. It
performs no mutation and owns no Project state: the persistent keyframes stay
Clip-owned in ``movix.core`` and the evaluated values come from the single
Core evaluator.

The selection state (which parameter the Inspector shows, which point the lane
marks) is per-tab session-only and never enters the Project, history, dirty or
revision.
"""

from __future__ import annotations

from movix.core import (
    AnimatableParameter,
    ClipCompositing,
    CoreError,
    EntityId,
    Time,
)
from movix.ui._keyframe_editor import (
    ClipKeyframeProjection,
    build_clip_keyframe_projection,
)

__all__ = ["build_clip_keyframe_projection_for_clip"]


def build_clip_keyframe_projection_for_clip(
    project: object,
    clip_id: EntityId,
    *,
    project_revision: int,
    program_time: Time,
    selected_parameter: AnimatableParameter | None = None,
    selected_keyframe_id: EntityId | None = None,
) -> ClipKeyframeProjection | None:
    """Build the keyframe projection for one explicit video Clip.

    Returns ``None`` when the Clip cannot carry animation (missing Clip, no
    video Element, closed audio-only/subtitle-only target) so the Inspector and
    the lane stay hidden instead of showing a fake entry.
    """

    try:
        clip = project.timeline.get_clip(clip_id)
    except (AttributeError, CoreError):
        return None
    compositing = getattr(clip, "compositing", None)
    if not isinstance(compositing, ClipCompositing):
        return None
    try:
        sequence_id = project.sequence.id
    except AttributeError:
        return None
    return build_clip_keyframe_projection(
        compositing,
        clip_id=clip.id,
        sequence_id=sequence_id,
        project_revision=project_revision,
        clip_range=clip.timeline_range,
        program_time=program_time,
        selected_parameter=selected_parameter,
        selected_keyframe_id=selected_keyframe_id,
    )
