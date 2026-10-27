"""Read-only declared-source geometry for the transition inspector.

These estimates are not media admission or proof of decodable handles. The
Workspace inspector is the production consumer; no transition is persisted or
rendered by this module.
"""

from dataclasses import dataclass
from enum import Enum

from movix.core import (
    Clip,
    CoreError,
    FrameRate,
    Project,
    Time,
    TimeRange,
    TransitionAlignment,
    TransitionKind,
    absolute_element_range,
    element_played_source_range,
)


class _CutAlignment(str, Enum):
    CENTER = "center"
    BEFORE = "before"
    AFTER = "after"


@dataclass(frozen=True, slots=True)
class _TransitionInspection:
    """One estimate, expressed in Sequence frames rather than source frames."""

    reason: str | None
    left_clip_id: str | None = None
    right_clip_id: str | None = None
    left_name: str = ""
    right_name: str = ""
    kind: str | None = None
    cut: Time | None = None
    requested_range: TimeRange | None = None
    left_handle_frames: int | None = None
    right_handle_frames: int | None = None
    left_required_frames: int = 0
    right_required_frames: int = 0
    maximum_frames: int | None = None

    @property
    def fits_declared_bounds(self) -> bool:
        return self.reason is None


def _whole_frames(time: Time, rate: FrameRate) -> int:
    return time.to_fraction() // rate.frame_duration.to_fraction()


def _selected_cut(
    project: Project, selected: tuple[str, ...],
) -> tuple[Clip, Clip] | None:
    """A single selection means its outgoing cut; two must be adjacent."""
    if len(selected) not in (1, 2) or len(set(selected)) != len(selected):
        return None
    try:
        track = project.timeline.find_track_for_clip(selected[0])
        if len(selected) == 2 and (
            project.timeline.find_track_for_clip(selected[1]).id != track.id
        ):
            return None
        indices = sorted(
            index for index, clip in enumerate(track.items)
            if clip.id in selected
        )
        if len(indices) != len(selected):
            return None
        left_index = indices[0]
        if left_index + 1 >= len(track.items):
            return None
        if len(indices) == 2 and indices[1] != left_index + 1:
            return None
        left, right = track.items[left_index:left_index + 2]
        if left.timeline_range.end != right.timeline_range.start:
            return None
        return left, right
    except CoreError:
        return None


def _selected_fade_clip(
    project: Project, selected: tuple[str, ...],
) -> Clip | None:
    if len(selected) != 1:
        return None
    try:
        return project.timeline.get_clip(selected[0])
    except CoreError:
        return None


def _inspect_fade(
    project: Project,
    selected: tuple[str, ...],
    duration_frames: int,
    kind: TransitionKind,
) -> _TransitionInspection:
    """Estimate one one-sided Fade within its Clip's visible edge."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if (
        isinstance(duration_frames, bool)
        or not isinstance(duration_frames, int)
        or duration_frames <= 0
    ):
        raise ValueError("duration_frames must be a positive integer")
    if kind not in (
        TransitionKind.FADE_FROM_COLOR,
        TransitionKind.FADE_TO_COLOR,
    ):
        raise ValueError("kind must be a one-sided Fade kind")
    clip = _selected_fade_clip(project, selected)
    if clip is None:
        return _TransitionInspection("select_video_clip", kind=kind.value)
    rate = project.sequence.program_settings.edit_rate
    identity = dict(
        left_clip_id=clip.id,
        left_name=clip.name,
        kind=kind.value,
        cut=(
            clip.timeline_range.start
            if kind is TransitionKind.FADE_FROM_COLOR
            else clip.timeline_range.end
        ),
    )
    if not clip.video_elements:
        return _TransitionInspection("video_boundary_required", **identity)
    video = clip.video_elements[0]
    absolute = absolute_element_range(clip, video)
    if kind is TransitionKind.FADE_FROM_COLOR:
        boundary = absolute.start
        boundary_time = clip.timeline_range.start
    else:
        boundary = absolute.end
        boundary_time = clip.timeline_range.end
    if boundary != boundary_time or not rate.is_aligned(boundary_time):
        return _TransitionInspection("video_boundary_required", **identity)
    maximum = _whole_frames(clip.timeline_range.duration, rate)
    duration = Time.frames(duration_frames, rate)
    start = (
        clip.timeline_range.start
        if kind is TransitionKind.FADE_FROM_COLOR
        else clip.timeline_range.end - duration
    )
    return _TransitionInspection(
        reason=None if duration_frames <= maximum else "transition_exceeds_clip",
        requested_range=TimeRange(start, duration),
        left_handle_frames=0,
        right_handle_frames=0,
        left_required_frames=0,
        right_required_frames=0,
        maximum_frames=maximum,
        **identity,
    )


def _cut_alignment(value: object) -> _CutAlignment:
    if isinstance(value, _CutAlignment):
        return value
    if value is TransitionAlignment.BEFORE_CUT:
        return _CutAlignment.BEFORE
    if value is TransitionAlignment.AFTER_CUT:
        return _CutAlignment.AFTER
    return _CutAlignment.CENTER


def _inspect_transition(
    project: Project,
    selected: tuple[str, ...],
    duration_frames: int,
    alignment: TransitionAlignment,
    kind: TransitionKind = TransitionKind.CROSS_DISSOLVE,
    *,
    offset_frames: int = 0,
) -> _TransitionInspection:
    """Generic declared-position estimate for the three supported kinds."""

    if kind is TransitionKind.CROSS_DISSOLVE:
        result = _inspect_cross_dissolve(
            project,
            selected,
            duration_frames,
            _cut_alignment(alignment),
            offset_frames=offset_frames,
        )
        return _TransitionInspection(
            reason=result.reason,
            left_clip_id=result.left_clip_id,
            right_clip_id=result.right_clip_id,
            left_name=result.left_name,
            right_name=result.right_name,
            kind=kind.value,
            cut=result.cut,
            requested_range=result.requested_range,
            left_handle_frames=result.left_handle_frames,
            right_handle_frames=result.right_handle_frames,
            left_required_frames=result.left_required_frames,
            right_required_frames=result.right_required_frames,
            maximum_frames=result.maximum_frames,
        )
    return _inspect_fade(project, selected, duration_frames, kind)


def _inspect_cross_dissolve(
    project: Project,
    selected: tuple[str, ...],
    duration_frames: int,
    alignment: _CutAlignment,
    *,
    _source_durations: dict[str, Time] | None = None,
    offset_frames: int = 0,
) -> _TransitionInspection:
    """Estimate a dissolve without probing, mutation, rounding or fallback.

    Odd centered durations put the extra frame after the cut. The outgoing
    Clip needs post-cut handles; the incoming Clip needs pre-cut handles.
    The interval must also stay inside both participating visible video
    ranges. Declared mode keeps unknown duration unknown, including a
    zero-required side. The fresh media consumer can supply observed durations
    only after checking the exact source bindings and stream facts.
    """
    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if (
        isinstance(duration_frames, bool)
        or not isinstance(duration_frames, int)
        or duration_frames <= 0
    ):
        raise ValueError("duration_frames must be a positive integer")
    if not isinstance(alignment, _CutAlignment):
        raise TypeError("alignment must be a _CutAlignment")
    pair = _selected_cut(project, selected)
    if pair is None:
        return _TransitionInspection("select_adjacent_clips")
    left, right = pair
    cut = left.timeline_range.end
    pre = (
        duration_frames if alignment is _CutAlignment.BEFORE
        else 0 if alignment is _CutAlignment.AFTER
        else duration_frames // 2
    )
    pre -= offset_frames
    post = duration_frames - pre
    if not 0 <= pre <= duration_frames:
        return _TransitionInspection("insufficient_handles")
    rate = project.sequence.program_settings.edit_rate
    identity = dict(
        left_clip_id=left.id, right_clip_id=right.id,
        left_name=left.name, right_name=right.name, cut=cut,
        left_required_frames=post, right_required_frames=pre,
    )
    if not left.video_elements or not right.video_elements:
        return _TransitionInspection("video_boundary_required", **identity)
    left_video, right_video = left.video_elements[0], right.video_elements[0]
    left_range = absolute_element_range(left, left_video)
    right_range = absolute_element_range(right, right_video)
    if left_range.end != cut or right_range.start != cut:
        return _TransitionInspection("video_boundary_required", **identity)
    if not all(rate.is_aligned(value) for value in (
        cut, left_range.start, right_range.end,
    )):
        return _TransitionInspection("frame_alignment_required", **identity)
    # Element source ranges are stream-local. presentation_offset is not an
    # extra handle and must never be added to either available quantity.
    handles = []
    for video, outgoing in ((left_video, True), (right_video, False)):
        asset = project.get_asset(video.asset_id)
        stream = asset.get_stream(video.stream_id)
        if video.stream_id not in asset.confirmed_stream_ids:
            return _TransitionInspection(
                "stream_confirmation_required", **identity,
            )
        duration = (
            stream.duration if _source_durations is None
            else _source_durations[video.id]
        )
        if duration is None:
            return _TransitionInspection("source_duration_unknown", **identity)
        if video.source_range.end > duration:
            return _TransitionInspection("source_bounds_invalid", **identity)
        # A speed Clip keeps its whole retained source window but plays only a
        # prefix of it, so the outgoing handle starts at the *played* end.
        played_end = element_played_source_range(
            left if outgoing else right, video
        ).end
        speed = (left if outgoing else right).speed
        available = (
            duration - played_end if outgoing else video.source_range.start
        )
        handle_frames = _whole_frames(
            Time.seconds(available.to_fraction() / speed), rate
        )
        handles.append(handle_frames)
    left_handle, right_handle = handles
    pre_cap = min(_whole_frames(left_range.duration, rate), right_handle)
    post_cap = min(_whole_frames(right_range.duration, rate), left_handle)
    if alignment is _CutAlignment.CENTER:
        maximum = min(
            2 * (pre_cap + offset_frames) + 1,
            2 * (post_cap - offset_frames),
        )
    elif alignment is _CutAlignment.BEFORE:
        maximum = pre_cap + offset_frames
    else:
        maximum = post_cap - offset_frames
    start = cut - Time.frames(pre, rate)
    requested_range = (
        None if start < Time.zero()
        else TimeRange(start, Time.frames(duration_frames, rate))
    )
    return _TransitionInspection(
        reason=(None if pre <= pre_cap and post <= post_cap
                else "insufficient_handles"),
        requested_range=requested_range,
        left_handle_frames=left_handle, right_handle_frames=right_handle,
        maximum_frames=maximum, **identity,
    )
