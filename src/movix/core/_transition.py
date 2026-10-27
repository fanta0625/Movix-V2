"""Timeline-owned video transitions (Cross Dissolve / one-sided Fade).

Owner: ``movix.core``. A transition is a persistent Timeline-owned object with a
stable identity and exact references to the Clips it binds. It never owns or
copies Clip geometry, source mapping, media facts or rendered pixels.

The first release has exactly three built-in kinds:

* ``CROSS_DISSOLVE`` binds the exact touching cut of two video Clips on one
  Media Track. Alignment chooses whether the transition is centered, ends at
  the cut, or starts at the cut.
* ``FADE_FROM_COLOR`` / ``FADE_TO_COLOR`` bind one Clip's start / end edge and
  a pure color (black by default). They are one-sided fades, never a fake
  two-Clip dissolve.

All durations are positive integer Sequence edit frames. The exact Program
range and the per-side required handle frames are derived from the current
graph and edit rate; they are not stored separately.

Timeline construction validates only the closed shape (identity, kind,
duration, color/alignment applicability). Binding validity (references,
adjacency, clip length and, when the caller supplies Assets, declared source
handles) is a separate check so a structural edit can be *rejected* by the
editing owner with an explicit conflict list instead of failing inside a
candidate rebuild.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping, TYPE_CHECKING

from ._types import EntityId, JSONValue
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode
from .time import FrameRate, Time, TimeRange

if TYPE_CHECKING:  # pragma: no cover - typing only
    from ._project import Project
    from ._timeline import Timeline

__all__ = (
    "Transition",
    "TransitionAlignment",
    "TransitionColor",
    "TransitionIssue",
    "TransitionKind",
    "timeline_transition_issues",
    "transition_program_range",
    "transition_required_handles",
    "validate_timeline_transitions",
)


class TransitionKind(str, Enum):
    """Closed persistent transition token."""

    CROSS_DISSOLVE = "cross_dissolve"
    FADE_FROM_COLOR = "fade_from_color"
    FADE_TO_COLOR = "fade_to_color"


class TransitionAlignment(str, Enum):
    """Where a two-Clip Cross Dissolve sits relative to the cut."""

    CENTER = "center"
    BEFORE_CUT = "before_cut"
    AFTER_CUT = "after_cut"


@dataclass(frozen=True, slots=True)
class TransitionColor:
    """One explicit opaque Fade color in 8-bit RGB."""

    red: int
    green: int
    blue: int

    def __post_init__(self) -> None:
        for field_name in ("red", "green", "blue"):
            value = getattr(self, field_name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 <= value <= 255
            ):
                raise CoreError(
                    ErrorCode.INVALID_TIMELINE,
                    "Transition Fade color channel must be an 8-bit integer",
                    path=f"transitions.color.{field_name}",
                    details={
                        "reason": "invalid_transition",
                        "field": field_name,
                        "value": repr(value),
                    },
                )

    @classmethod
    def black(cls) -> "TransitionColor":
        return cls(0, 0, 0)

    def to_document(self) -> dict[str, JSONValue]:
        return {"red": self.red, "green": self.green, "blue": self.blue}


def _transition_error(
    reason: str,
    message: str,
    *,
    path: str,
    details: Mapping[str, JSONValue] | None = None,
    transition_id: EntityId | None = None,
) -> None:
    payload: dict[str, JSONValue] = {"reason": reason}
    if details:
        payload.update(details)
    raise CoreError(
        ErrorCode.INVALID_TIMELINE,
        message,
        entity_id=transition_id,
        path=path,
        details=payload,
    )


@dataclass(frozen=True, slots=True)
class Transition:
    """One Timeline-owned persistent video transition.

    ``left_clip_id`` is the outgoing Clip of a Cross Dissolve and the target
    Clip of a one-sided Fade. ``right_clip_id`` is required only for a Cross
    Dissolve and must be ``None`` for a Fade. ``color`` is required only for a
    Fade; a Cross Dissolve must not carry one.
    """

    id: EntityId
    kind: TransitionKind
    track_id: EntityId
    left_clip_id: EntityId
    duration_frames: int
    alignment: TransitionAlignment = TransitionAlignment.CENTER
    right_clip_id: EntityId | None = None
    color: TransitionColor | None = None
    offset_frames: int = 0

    def __post_init__(self) -> None:
        transition_id = validate_entity_id(self.id)
        object.__setattr__(self, "id", transition_id)
        for field_name in ("track_id", "left_clip_id"):
            value = getattr(self, field_name)
            object.__setattr__(
                self,
                field_name,
                validate_entity_id(value),
            )
        if self.right_clip_id is not None:
            object.__setattr__(
                self,
                "right_clip_id",
                validate_entity_id(self.right_clip_id),
            )
        if not isinstance(self.kind, TransitionKind):
            _transition_error(
                "invalid_transition",
                "Transition kind must be a TransitionKind",
                path=f"transitions.{transition_id}.kind",
                details={"value": repr(self.kind)},
                transition_id=transition_id,
            )
        if not isinstance(self.alignment, TransitionAlignment):
            _transition_error(
                "invalid_transition",
                "Transition alignment must be a TransitionAlignment",
                path=f"transitions.{transition_id}.alignment",
                details={"value": repr(self.alignment)},
                transition_id=transition_id,
            )
        frame_count = self.duration_frames
        if (
            isinstance(frame_count, bool)
            or not isinstance(frame_count, int)
            or frame_count <= 0
        ):
            _transition_error(
                "invalid_transition_duration",
                "Transition duration must be a positive integer frame count",
                path=f"transitions.{transition_id}.duration_frames",
                details={"value": repr(frame_count)},
                transition_id=transition_id,
            )
        if isinstance(self.offset_frames, bool) or not isinstance(
            self.offset_frames, int
        ):
            _transition_error(
                "invalid_transition", "offset_frames must be an integer",
                path=f"transitions.{transition_id}.offset_frames",
                transition_id=transition_id,
            )
        base_pre = (
            frame_count if self.alignment is TransitionAlignment.BEFORE_CUT
            else 0 if self.alignment is TransitionAlignment.AFTER_CUT
            else frame_count // 2
        )
        if not 0 <= base_pre - self.offset_frames <= frame_count:
            _transition_error(
                "invalid_transition", "Transition must contain its bound cut",
                path=f"transitions.{transition_id}.offset_frames",
                transition_id=transition_id,
            )
        if not self.is_two_clip and self.offset_frames != 0:
            _transition_error(
                "invalid_transition", "A Fade remains anchored to its Clip edge",
                path=f"transitions.{transition_id}.offset_frames",
                transition_id=transition_id,
            )
        if self.kind is TransitionKind.CROSS_DISSOLVE:
            if self.right_clip_id is None or self.right_clip_id == self.left_clip_id:
                _transition_error(
                    "invalid_transition",
                    "Cross Dissolve requires two distinct adjacent Clips",
                    path=f"transitions.{transition_id}.right_clip_id",
                    transition_id=transition_id,
                )
            if self.color is not None:
                _transition_error(
                    "invalid_transition",
                    "Cross Dissolve must not carry a Fade color",
                    path=f"transitions.{transition_id}.color",
                    transition_id=transition_id,
                )
            return
        if self.right_clip_id is not None:
            _transition_error(
                "invalid_transition",
                "A one-sided Fade binds exactly one Clip edge",
                path=f"transitions.{transition_id}.right_clip_id",
                transition_id=transition_id,
            )
        if self.alignment is not TransitionAlignment.CENTER:
            _transition_error(
                "invalid_transition",
                "A one-sided Fade has no cut alignment",
                path=f"transitions.{transition_id}.alignment",
                transition_id=transition_id,
            )
        if not isinstance(self.color, TransitionColor):
            _transition_error(
                "invalid_transition",
                "A one-sided Fade requires an explicit pure color",
                path=f"transitions.{transition_id}.color",
                transition_id=transition_id,
            )

    @property
    def is_two_clip(self) -> bool:
        return self.kind is TransitionKind.CROSS_DISSOLVE

    @property
    def fade_edge_start(self) -> bool:
        return self.kind is TransitionKind.FADE_FROM_COLOR


@dataclass(frozen=True, slots=True)
class TransitionIssue:
    """One reason a persistent transition no longer binds its graph/media."""

    transition_id: EntityId
    reason: str
    details: dict[str, JSONValue]

    def to_details(self) -> dict[str, JSONValue]:
        return {
            "transition_id": self.transition_id,
            "reason": self.reason,
            "details": dict(self.details),
        }


def _whole_frames(time: Time, rate: FrameRate) -> int:
    return time.to_fraction() // rate.frame_duration.to_fraction()


def _clip_frames(value: Time, rate: FrameRate) -> int:
    return _whole_frames(value, rate)


def transition_required_handles(
    transition: Transition,
) -> tuple[int, int]:
    """Return ``(left_required, right_required)`` extra media frames.

    Left is the outgoing/target Clip; right is the incoming Clip of a Cross
    Dissolve. A one-sided Fade never requires a handle beyond the Clip edge.
    The split matches the product rule: centered durations put the extra frame
    after the cut, the outgoing Clip provides post-cut handles and the incoming
    Clip provides pre-cut handles.
    """

    if not isinstance(transition, Transition):
        raise TypeError("transition must be a Transition")
    if not transition.is_two_clip:
        return 0, 0
    frames = transition.duration_frames
    if transition.alignment is TransitionAlignment.BEFORE_CUT:
        pre, post = frames, 0
    elif transition.alignment is TransitionAlignment.AFTER_CUT:
        pre, post = 0, frames
    else:
        pre, post = frames // 2, frames - frames // 2
    return post + transition.offset_frames, pre - transition.offset_frames


def transition_program_range(
    project: "Project",
    transition: Transition,
) -> TimeRange:
    """Resolve the exact Sequence-frame Program range of one transition."""

    from ._project import Project

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(transition, Transition):
        raise TypeError("transition must be a Transition")
    rate = project.sequence.program_settings.edit_rate
    timeline = project.timeline
    if transition.kind is TransitionKind.CROSS_DISSOLVE:
        left = timeline.get_clip(transition.left_clip_id)
        cut = left.timeline_range.end
        # transition_required_handles returns (left_required, right_required)
        # = (post-cut frames, pre-cut frames).
        post, pre = transition_required_handles(transition)
        start = cut - Time.frames(pre, rate)
    else:
        clip = timeline.get_clip(transition.left_clip_id)
        if transition.fade_edge_start:
            start = clip.timeline_range.start
        else:
            start = clip.timeline_range.end - Time.frames(
                transition.duration_frames, rate
            )
    return TimeRange(
        start=start,
        duration=Time.frames(transition.duration_frames, rate),
    )


def _transition_issue(
    transition: Transition,
    reason: str,
    **details: JSONValue,
) -> TransitionIssue:
    return TransitionIssue(transition.id, reason, dict(details))


def timeline_transition_issues(
    timeline: "Timeline",
    *,
    edit_rate: FrameRate,
    assets: Mapping[EntityId, object] | None = None,
) -> tuple[TransitionIssue, ...]:
    """Return every transition that no longer binds the current graph.

    Structural checks always run: references, one-Track adjacency, video
    elements at the cut and the transition staying inside the participating
    visible Clips; duplicate cut/fade boundaries are rejected. When ``assets``
    is supplied, declared stream durations are also checked against the
    required handles (unknown declared duration is not guessed). Fresh physical
    media/frame proof remains an app admission responsibility.
    """

    from ._clip import absolute_element_range, element_played_source_range
    from ._timeline import Timeline

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline must be a Timeline")
    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    issues: list[TransitionIssue] = []
    cross_cuts: dict[tuple[EntityId, EntityId, EntityId], EntityId] = {}
    fade_edges: dict[tuple[EntityId, bool, EntityId], EntityId] = {}
    for transition in timeline.transitions:
        try:
            track = timeline.get_track(transition.track_id)
            left = track.get_clip(transition.left_clip_id)
        except CoreError:
            issues.append(
                _transition_issue(
                    transition,
                    "clip_missing",
                    track_id=transition.track_id,
                    clip_id=transition.left_clip_id,
                )
            )
            continue
        if transition.is_two_clip:
            assert transition.right_clip_id is not None
            try:
                right = track.get_clip(transition.right_clip_id)
            except CoreError:
                issues.append(
                    _transition_issue(
                        transition,
                        "clip_missing",
                        track_id=transition.track_id,
                        clip_id=transition.right_clip_id,
                    )
                )
                continue
            cut_key = (track.id, left.id, right.id)
            previous = cross_cuts.get(cut_key)
            if previous is not None and previous != transition.id:
                issues.append(
                    _transition_issue(
                        transition,
                        "duplicate_cut",
                        previous_transition_id=previous,
                    )
                )
            else:
                cross_cuts[cut_key] = transition.id
            if left.timeline_range.end != right.timeline_range.start:
                issues.append(
                    _transition_issue(
                        transition,
                        "cut_not_adjacent",
                        left_end=repr(left.timeline_range.end),
                        right_start=repr(right.timeline_range.start),
                    )
                )
                continue
            if not left.video_elements or not right.video_elements:
                issues.append(
                    _transition_issue(transition, "video_boundary_required")
                )
                continue
            left_video = left.video_elements[0]
            right_video = right.video_elements[0]
            if (
                absolute_element_range(left, left_video).end
                != left.timeline_range.end
                or absolute_element_range(right, right_video).start
                != right.timeline_range.start
            ):
                issues.append(
                    _transition_issue(transition, "video_boundary_required")
                )
                continue
            pre, post = transition_required_handles(transition)
            if (
                pre > _clip_frames(left.timeline_range.duration, edit_rate)
                or post > _clip_frames(right.timeline_range.duration, edit_rate)
            ):
                issues.append(
                    _transition_issue(
                        transition,
                        "transition_exceeds_clip",
                        pre_frames=pre,
                        post_frames=post,
                    )
                )
                continue
            if assets is not None:
                asset = assets.get(left_video.asset_id)
                stream = (
                    None if asset is None else asset.get_stream(left_video.stream_id)
                )
                if asset is None or stream is None or stream.id not in getattr(
                    asset, "confirmed_stream_ids", ()
                ):
                    issues.append(
                        _transition_issue(
                            transition, "stream_confirmation_required"
                        )
                    )
                    continue
                if stream.duration is not None and post > 0:
                    played_left_end = element_played_source_range(
                        left, left_video
                    ).end
                    available = _whole_frames(
                        Time.seconds(
                            (stream.duration - played_left_end).to_fraction()
                            / left.speed
                        ),
                        edit_rate,
                    )
                    if available < post:
                        issues.append(
                            _transition_issue(
                                transition,
                                "insufficient_handles",
                                side="left",
                                required_frames=post,
                                available_frames=max(available, 0),
                            )
                        )
                        continue
                asset = assets.get(right_video.asset_id)
                stream = (
                    None if asset is None else asset.get_stream(right_video.stream_id)
                )
                if asset is None or stream is None or stream.id not in getattr(
                    asset, "confirmed_stream_ids", ()
                ):
                    issues.append(
                        _transition_issue(
                            transition, "stream_confirmation_required"
                        )
                    )
                    continue
                if stream.duration is not None and pre > 0:
                    available = _whole_frames(
                        Time.seconds(
                            right_video.source_range.start.to_fraction()
                            / right.speed
                        ),
                        edit_rate,
                    )
                    if available < pre:
                        issues.append(
                            _transition_issue(
                                transition,
                                "insufficient_handles",
                                side="right",
                                required_frames=pre,
                                available_frames=max(available, 0),
                            )
                        )
                        continue
            continue
        # One-sided Fade: the target Clip must carry video on the bound edge.
        if not left.video_elements:
            issues.append(
                _transition_issue(transition, "video_boundary_required")
            )
            continue
        video = left.video_elements[0]
        absolute = absolute_element_range(left, video)
        if transition.fade_edge_start:
            boundary = absolute.start
            last = left.timeline_range.start
        else:
            boundary = absolute.end
            last = left.timeline_range.end
        if boundary != last:
            issues.append(
                _transition_issue(transition, "video_boundary_required")
            )
            continue
        edge_key = (left.id, transition.fade_edge_start, track.id)
        previous = fade_edges.get(edge_key)
        if previous is not None and previous != transition.id:
            issues.append(
                _transition_issue(
                    transition,
                    "duplicate_edge",
                    previous_transition_id=previous,
                )
            )
        else:
            fade_edges[edge_key] = transition.id
        if transition.duration_frames > _clip_frames(
            left.timeline_range.duration, edit_rate
        ):
            issues.append(
                _transition_issue(
                    transition,
                    "transition_exceeds_clip",
                    clip_frames=_clip_frames(
                        left.timeline_range.duration, edit_rate
                    ),
                )
            )
            continue
        if assets is not None:
            asset = assets.get(video.asset_id)
            stream = (
                None if asset is None else asset.get_stream(video.stream_id)
            )
            if asset is None or stream is None or stream.id not in getattr(
                asset, "confirmed_stream_ids", ()
            ):
                issues.append(
                    _transition_issue(
                        transition, "stream_confirmation_required"
                    )
                )
    return tuple(issues)


def validate_timeline_transitions(
    timeline: "Timeline",
    *,
    edit_rate: FrameRate,
    assets: Mapping[EntityId, object] | None = None,
) -> None:
    """Raise one typed ``transition_conflict`` with every broken transition."""

    issues = timeline_transition_issues(
        timeline, edit_rate=edit_rate, assets=assets
    )
    if not issues:
        return
    raise CoreError(
        ErrorCode.INVALID_TIMELINE,
        "Timeline transitions no longer bind the requested graph",
        path="transitions",
        details={
            "reason": "transition_conflict",
            "transition_ids": [issue.transition_id for issue in issues],
            "issues": [issue.to_details() for issue in issues],
        },
    )
