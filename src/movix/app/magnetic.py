"""Product interpretation for the first main-Track magnetic editing slice.

This module owns the *plan* for the magnetic main-video-Track edits described
by ``TE-REQ-095``-``TE-REQ-112``: which clips move, by which exact increment,
and which Tracks participate. It is pure app-level product interpretation; it
does not own Project truth (``movix.core``) or the single transaction
(``movix.editing``), and it produces ordinary :class:`ProjectEditOperation`
values so the existing atomic batch owner commits them.

Magnetic behaviour is only active when a main video Track identity exists and
the per-tab magnetic toggle is on. The toggle itself is session-only and is
supplied by the caller; this module never reads Qt or session state.
"""

from __future__ import annotations

from collections.abc import Sequence as SequenceCollection
from dataclasses import dataclass
from enum import Enum

from movix.core import EntityId, MediaClip, Time, Timeline, TrackKind
from movix.editing import (
    DeleteClipEdit,
    MoveClipEdit,
    MoveClipsEdit,
    ProjectEditOperation,
)


class MagneticPlanCode(str, Enum):
    """Typed reasons a magnetic main-Track plan cannot be produced."""

    MAIN_TRACK_MISSING = "main_track_missing"
    MAIN_TRACK_NOT_VIDEO = "main_track_not_video"
    SELECTION_NOT_ON_MAIN_TRACK = "selection_not_on_main_track"
    SELECTION_NOT_CONTIGUOUS = "selection_not_contiguous"
    MOVE_TARGET_UNSUPPORTED = "move_target_unsupported"


_MESSAGES: dict[MagneticPlanCode, str] = {
    MagneticPlanCode.MAIN_TRACK_MISSING: "No main video track is designated",
    MagneticPlanCode.MAIN_TRACK_NOT_VIDEO: (
        "The main track identity is not a video track"
    ),
    MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK: (
        "Magnetic editing requires the whole selection on the main video track"
    ),
    MagneticPlanCode.SELECTION_NOT_CONTIGUOUS: (
        "Magnetic editing requires one clip or a contiguous run"
    ),
    MagneticPlanCode.MOVE_TARGET_UNSUPPORTED: (
        "Magnetic move currently stays on the main video track"
    ),
}


@dataclass(frozen=True, slots=True)
class MagneticPlanRejection:
    """Structured refusal to build one magnetic plan."""

    code: MagneticPlanCode
    message: str

    def __post_init__(self) -> None:
        if not isinstance(self.code, MagneticPlanCode):
            raise TypeError("code must be a MagneticPlanCode")
        if not isinstance(self.message, str) or not self.message:
            raise ValueError("message must be a non-empty string")

    @classmethod
    def build(cls, code: MagneticPlanCode) -> MagneticPlanRejection:
        if not isinstance(code, MagneticPlanCode):
            raise TypeError("code must be a MagneticPlanCode")
        return cls(code=code, message=_MESSAGES[code])


MagneticPlan = tuple[ProjectEditOperation, ...] | MagneticPlanRejection


def magnetic_boundary(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    at: Time,
) -> Time:
    """Return the nearest main-Track edit boundary to ``at``.

    The candidate boundaries are the Sequence start, every main-Track item
    start and end. A drop inside a clip therefore lands on the nearer of its
    two edges (the half rule); a drop in a gap lands on the nearer neighbour;
    a drop at or after the main content end lands on that end. ``TE-REQ-102``.
    """

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline must be a Timeline")
    if not isinstance(at, Time) or at < Time.zero():
        raise ValueError("at must be a non-negative Time")
    track = timeline.get_track(main_track_id)
    if track.kind is not TrackKind.VIDEO:
        raise ValueError("main_track_id must reference a video track")
    candidates: list[Time] = [Time.zero()]
    for item in track.items:
        candidates.append(item.timeline_range.start)
        candidates.append(item.timeline_range.end)
    return min(
        candidates,
        key=lambda value: (
            abs((value - at).to_fraction()),
            value.to_fraction(),
        ),
    )


def plan_magnetic_delete(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
) -> MagneticPlan:
    """Plan one magnetic Delete on the main video Track.

    ``TE-REQ-101``/``TE-REQ-103``: the selection must resolve entirely to the
    main video Track and form a single clip or one contiguous run. The plan
    removes that run and shifts every participating Track's items that start at
    or after the removed range end left by the exact removed duration. The main
    Track always participates; another Track participates only when its
    ``sync_locked`` flag is set, so an unrelated content item on an Audio Track
    is never moved merely because a linked companion lives there.
    """

    located = _locate_main_run(
        timeline=timeline,
        main_track_id=main_track_id,
        selected_clip_ids=selected_clip_ids,
    )
    if isinstance(located, MagneticPlanRejection):
        return located
    run_start, run_end = located
    delta = run_end - run_start

    removed = _run_member_ids(timeline, selected_clip_ids)
    operations: list[ProjectEditOperation] = [
        DeleteClipEdit(clip_id) for clip_id in _representative_ids(
            timeline, selected_clip_ids
        )
    ]
    shifts = _shift_entries(
        timeline=timeline,
        main_track_id=main_track_id,
        pivot=run_end,
        delta=Time.zero() - delta,
        excluded=removed,
    )
    if shifts:
        operations.append(MoveClipsEdit(tuple(shifts)))
    return tuple(operations)


def plan_magnetic_move(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    primary_clip_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    target_track_id: EntityId | None,
    at: Time,
) -> MagneticPlan:
    """Plan one magnetic reorder on the main video Track.

    ``TE-REQ-104``: moving a main-Track clip (or contiguous run) compacts the
    source range and inserts it at the boundary nearest to ``at`` in
    post-removal time, in one batch. The completed main-Track content length
    and content end time are unchanged. A cross-Track magnetic move is not part
    of the first slice and is rejected instead of guessed.
    """

    if target_track_id is not None and target_track_id != main_track_id:
        return MagneticPlanRejection.build(
            MagneticPlanCode.MOVE_TARGET_UNSUPPORTED
        )
    located = _locate_main_run(
        timeline=timeline,
        main_track_id=main_track_id,
        selected_clip_ids=selected_clip_ids,
    )
    if isinstance(located, MagneticPlanRejection):
        return located
    run_start, run_end = located
    delta = run_end - run_start
    run_members = _run_member_ids(timeline, selected_clip_ids)
    boundary = _remap_boundary(
        timeline=timeline,
        main_track_id=main_track_id,
        at=at,
        run_start=run_start,
        run_end=run_end,
        delta=delta,
    )

    entries: list[MoveClipEdit] = [
        MoveClipEdit(clip_id=clip_id, new_start=boundary)
        for clip_id in _run_members_in_order(timeline, run_members)
    ]
    for track in timeline.tracks:
        if track.id != main_track_id and not track.sync_locked:
            continue
        for item in track.items:
            if item.id in run_members:
                continue
            new_start = item.timeline_range.start
            if new_start >= run_end:
                new_start = new_start - delta
            if new_start >= boundary:
                new_start = new_start + delta
            if new_start != item.timeline_range.start:
                entries.append(
                    MoveClipEdit(clip_id=item.id, new_start=new_start)
                )

    if not entries:
        return ()
    if all(
        entry.new_start == timeline.get_item(entry.clip_id).timeline_range.start
        and entry.target_track_id is None
        for entry in entries
    ):
        return ()
    return (MoveClipsEdit(tuple(entries)),)


def _run_members_in_order(
    timeline: Timeline,
    run_members: frozenset[EntityId],
) -> tuple[EntityId, ...]:
    ordered: list[EntityId] = []
    for track in timeline.tracks:
        for item in track.items:
            if item.id in run_members:
                ordered.append(item.id)
    return tuple(ordered)


def _locate_main_run(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
) -> tuple[Time, Time] | MagneticPlanRejection:
    if main_track_id is None:
        return MagneticPlanRejection.build(MagneticPlanCode.MAIN_TRACK_MISSING)
    try:
        mainstream = timeline.get_track(main_track_id)
    except Exception:
        return MagneticPlanRejection.build(MagneticPlanCode.MAIN_TRACK_MISSING)
    if mainstream.kind is not TrackKind.VIDEO:
        return MagneticPlanRejection.build(
            MagneticPlanCode.MAIN_TRACK_NOT_VIDEO
        )
    representatives = _representative_ids(timeline, selected_clip_ids)
    if not representatives:
        return MagneticPlanRejection.build(
            MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
        )
    located = [timeline.get_item(clip_id) for clip_id in representatives]
    for item in located:
        if not isinstance(item, MediaClip):
            return MagneticPlanRejection.build(
                MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
            )
        track_id = _track_id_for(timeline, item.id)
        if track_id != main_track_id:
            return MagneticPlanRejection.build(
                MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
            )
    ordered = sorted(located, key=lambda item: item.timeline_range.start)
    for previous, current in zip(ordered, ordered[1:]):
        if previous.timeline_range.end != current.timeline_range.start:
            return MagneticPlanRejection.build(
                MagneticPlanCode.SELECTION_NOT_CONTIGUOUS
            )
    return (
        ordered[0].timeline_range.start,
        ordered[-1].timeline_range.end,
    )


def _representative_ids(
    timeline: Timeline,
    selected_clip_ids: SequenceCollection[EntityId],
) -> tuple[EntityId, ...]:
    seen: list[EntityId] = []
    for clip_id in selected_clip_ids:
        timeline.get_item(clip_id)
        link = timeline.find_av_clip_link_for_clip(clip_id)
        representative = clip_id if link is None else link.video_clip_id
        if representative not in seen:
            seen.append(representative)
    return tuple(seen)


def _run_member_ids(
    timeline: Timeline,
    selected_clip_ids: SequenceCollection[EntityId],
) -> frozenset[EntityId]:
    members: set[EntityId] = set()
    for representative in _representative_ids(timeline, selected_clip_ids):
        members.add(representative)
        link = timeline.find_av_clip_link_for_clip(representative)
        if link is not None:
            members.add(link.audio_clip_id)
    return frozenset(members)


def _shift_entries(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    pivot: Time,
    delta: Time,
    excluded: frozenset[EntityId],
) -> tuple[MoveClipEdit, ...]:
    entries: list[MoveClipEdit] = []
    for track in timeline.tracks:
        if track.id != main_track_id and not track.sync_locked:
            continue
        for item in track.items:
            if item.id in excluded:
                continue
            if item.timeline_range.start < pivot:
                continue
            entries.append(
                MoveClipEdit(
                    clip_id=item.id,
                    new_start=item.timeline_range.start + delta,
                )
            )
    return tuple(entries)


def _remap_boundary(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    at: Time,
    run_start: Time,
    run_end: Time,
    delta: Time,
) -> Time:
    boundary = magnetic_boundary(
        timeline=timeline,
        main_track_id=main_track_id,
        at=at,
    )
    if boundary >= run_end:
        boundary = boundary - delta
    elif boundary > run_start:
        boundary = run_start
    return boundary


def _track_id_for(timeline: Timeline, item_id: EntityId) -> EntityId:
    for track in timeline.tracks:
        for item in track.items:
            if item.id == item_id:
                return track.id
    raise ValueError("item is not in the timeline")


__all__ = [
    "MagneticPlan",
    "MagneticPlanCode",
    "MagneticPlanRejection",
    "magnetic_boundary",
    "plan_magnetic_delete",
    "plan_magnetic_move",
]
