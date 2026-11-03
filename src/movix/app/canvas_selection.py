"""App-owned builder for the Program canvas selection view.

Owner: ``movix.app``. It reads the accepted Project once and publishes which
video Clips are hittable on the current Program frame, together with the exact
persistence facts a batch transform needs. It performs no mutation and owns no
selection state: the only selection owner stays the tab's accepted
``SelectionSummary`` (``WorkspaceCommandRouter`` interaction context), and the
canvas copies it for painting only.

Only Clips that the Program compositor really draws at ``program_time`` become
canvas objects, so hit testing, marquee selection and the shared boundary
always describe the picture the user sees. A Clip whose geometry cannot be
resolved (no admitted source extent) is not hittable instead of being guessed
from a placeholder size.
"""

from __future__ import annotations

from movix.core import (
    AnimatableParameter,
    EntityId,
    Time,
    VideoElement,
)
from movix.ui._compositing_editor import (
    CanvasClipTransformAnimation,
    CanvasObject,
    CanvasSelectionProjection,
)

from .clip_compositing import _build_clip_projection

__all__ = ["build_canvas_selection_projection"]

#: The Transform parameters a canvas batch gesture may rewrite.
_BATCH_PARAMETERS = (
    AnimatableParameter.POSITION,
    AnimatableParameter.SCALE,
    AnimatableParameter.ROTATION,
)


def build_canvas_selection_projection(
    project: object,
    *,
    selected_clip_ids: tuple[EntityId, ...],
    primary_clip_id: EntityId | None,
    program_time: Time,
    project_revision: int,
) -> CanvasSelectionProjection:
    """Build the canvas view of every video Clip visible at one instant.

    ``objects`` follows ``timeline.tracks`` order (bottom-to-top) and each
    Track's own item order, which is the single layer order the Program
    compositor uses. Each object carries its **evaluated** Transform for that
    instant plus the static value and the animated-parameter state, so a batch
    gesture never has to re-derive them from another surface.
    """

    if not isinstance(program_time, Time):
        raise TypeError("program_time must be a Time")
    try:
        timeline = project.timeline
        canvas = project.sequence.program_settings.canvas
        sequence_id = project.sequence.id
    except AttributeError:
        raise TypeError("project must be a live Core Project") from None
    objects: list[CanvasObject] = []
    drawn: set[EntityId] = set()
    video_selected: list[EntityId] = []
    for track in timeline.tracks:
        for clip in track.items:
            compositing = clip.compositing
            if compositing is None:
                continue
            if not any(
                isinstance(element, VideoElement) for element in clip.elements
            ):
                continue
            if clip.id in selected_clip_ids:
                video_selected.append(clip.id)
            if not clip.timeline_range.contains(program_time):
                continue
            local_time = program_time - clip.timeline_range.start
            evaluated = compositing.evaluate_transform(local_time)
            projection = _build_clip_projection(
                project,
                clip,
                track,
                project_revision,
                local_time=local_time,
                transform=evaluated,
            )
            if projection is None:
                continue
            drawn.add(clip.id)
            objects.append(
                CanvasObject(
                    projection=projection,
                    local_time=local_time,
                    static_transform=compositing.transform,
                    animation=_animated_parameters(compositing, local_time),
                )
            )
    return CanvasSelectionProjection(
        sequence_id=sequence_id,
        project_revision=project_revision,
        canvas=canvas,
        objects=tuple(objects),
        selected_clip_ids=tuple(selected_clip_ids),
        primary_clip_id=primary_clip_id,
        inactive_selected_clip_ids=tuple(
            clip_id for clip_id in video_selected if clip_id not in drawn
        ),
    )


def _animated_parameters(
    compositing: object,
    local_time: Time,
) -> tuple[CanvasClipTransformAnimation, ...]:
    """Return the animated Transform parameters and their on-frame point.

    The point identity comes from the Clip's own parameter track, so a batch
    gesture updates exactly the point the user can see at this instant. A
    parameter with no point here stays listed with ``keyframe_id=None``; the
    planner refuses the whole group in that case rather than creating a
    keyframe or silently rewriting the hidden static value.
    """

    animation = getattr(compositing, "animation", None)
    if animation is None:
        return ()
    values: list[CanvasClipTransformAnimation] = []
    for parameter in _BATCH_PARAMETERS:
        track = animation.track(parameter)
        if track is None:
            continue
        keyframe = track.keyframe_at(local_time)
        values.append(
            CanvasClipTransformAnimation(
                parameter,
                None if keyframe is None else keyframe.id,
            )
        )
    return tuple(values)
