"""Product interpretation for the first main-Track magnetic editing slice.

This module owns the *plan* for the magnetic main-video-Track edits described
by ``TE-REQ-095``-``TE-REQ-112``: which clips move, by which exact increment,
and which Tracks participate. It is pure app-level product interpretation; it
does not own Project truth (``movix.core``) or the single transaction
(``movix.editing``), and it produces ordinary :class:`ProjectEditOperation`
values so the existing atomic batch owner commits them.

Drag magnetism follows each Media Track's session-only switch. Move and Media
Drop share boundary resolution and target-tail packing. Explicit Source Insert
and main-Track delete retain their own participation rules. Callers supply the
switches; this module never reads Qt or session state.
"""

from __future__ import annotations

from collections.abc import Sequence as SequenceCollection
from dataclasses import dataclass
from enum import Enum

from movix.core import EntityId, Time, Timeline, TrackKind
from movix.core._project import Project
from movix.core._timeline import Timeline
from movix.core._timeline_editor import crossing_insert_track_ids
from movix.editing import (
    DeleteClipEdit,
    MoveClipEdit,
    MoveClipsEdit,
    ProjectEditOperation,
)


class MagneticPlanCode(str, Enum):
    """Typed reasons a magnetic main-Track plan cannot be produced."""

    MAIN_TRACK_MISSING = "main_track_missing"
    MAIN_TRACK_NOT_MEDIA = "main_track_not_media"
    SELECTION_NOT_ON_MAIN_TRACK = "selection_not_on_main_track"
    SELECTION_NOT_CONTIGUOUS = "selection_not_contiguous"
    MOVE_NOT_MAGNETIC = "move_not_magnetic"
    MOVE_SELECTION_MIXED_TRACKS = "move_selection_mixed_tracks"
    MOVE_TARGET_INCOMPATIBLE = "move_target_incompatible"


_MESSAGES: dict[MagneticPlanCode, str] = {
    MagneticPlanCode.MAIN_TRACK_MISSING: "No main Media track is designated",
    MagneticPlanCode.MAIN_TRACK_NOT_MEDIA: (
        "The main track identity is not a Media track"
    ),
    MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK: (
        "Magnetic editing requires the whole selection on the main Media track"
    ),
    MagneticPlanCode.SELECTION_NOT_CONTIGUOUS: (
        "Magnetic editing requires one clip or a contiguous run"
    ),
    MagneticPlanCode.MOVE_NOT_MAGNETIC: (
        "A magnetic move needs the main Media track as source or target"
    ),
    MagneticPlanCode.MOVE_SELECTION_MIXED_TRACKS: (
        "A magnetic move requires the whole selection on one source track"
    ),
    MagneticPlanCode.MOVE_TARGET_INCOMPATIBLE: (
        "A magnetic move target must match the source track kind"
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
    two edges (the half rule). A later Clip start after a gap maps to the
    predecessor end, so drag insertion closes internal gaps. Leading space is
    retained. A drop after the content end lands on that end.
    """

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline must be a Timeline")
    if not isinstance(at, Time) or at < Time.zero():
        raise ValueError("at must be a non-negative Time")
    track = timeline.get_track(main_track_id)
    if track.kind is not TrackKind.MEDIA:
        raise ValueError("main_track_id must reference a media track")
    return _composite_boundary(track.items, at)


def main_track_content_end(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
) -> Time:
    """Return the main video Track's current content EOS.

    ``TE-REQ-113`` sequential append: in the auto-created main-Track story
    line the next Media Panel material is added immediately after the last
    main-Track item. An empty main Track has content end ``0``.
    """

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline must be a Timeline")
    track = timeline.get_track(main_track_id)
    if track.kind is not TrackKind.MEDIA:
        raise ValueError("main_track_id must reference a media track")
    end = Time.zero()
    for item in track.items:
        if item.timeline_range.end > end:
            end = item.timeline_range.end
    return end


def media_drop_time(
    *,
    timeline: Timeline,
    main_track_id: EntityId | None,
    at: Time,
    magnetic: bool,
    sequential_append: bool,
    target_track_id: EntityId | None = None,
    new_track: bool = False,
) -> Time:
    """Resolve one Media Panel direct-Add time (``TE-REQ-113``).

    This is the single app rule both the placement ghost and the committed
    drop consume, so a promise and its result can never diverge:

    * an empty Timeline always starts at exact ``Time.zero()``;
    * a drop that creates a new Track on a non-empty Timeline keeps the exact
      non-negative pointer time, because it has no content, no main-Track
      identity and no nearest magnetic boundary (``TE-REQ-117``);
    * the auto-created main-Track sequential-append context (magnetic on) only
      applies when the resolved lane really is that main Track; a drop on any
      other existing Media lane follows its own magnetic switch and is never
      pulled onto the main content EOS;
    * on the main Track in that context the material is appended at the main
      Track content end rather than at the pointer's horizontal position, so no
      trailing gap is created;
    * elsewhere the existing ``TE-REQ-102`` nearest-boundary rule applies,
      and with magnetic off the exact pointer time is kept.

    ``target_track_id`` is the app-resolved lane the drop would commit to.
    ``new_track`` marks the zero-Track first drop and the explicit new-Track
    canvas, which have no lane yet. Passing both keeps target selection and time
    selection in one owner instead of duplicating the main-Track check in Qt.
    """

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline must be a Timeline")
    if not isinstance(at, Time) or at < Time.zero():
        raise ValueError("at must be a non-negative Time")
    if not timeline.tracks:
        return Time.zero()
    if new_track:
        # ``TE-REQ-117``: a Track created on a non-empty Timeline keeps the
        # exact pointer time. The new lane has no identity yet, so neither the
        # main-Track sequential append nor the nearest magnetic boundary can
        # apply to it.
        return at
    target = main_track_id if target_track_id is None else target_track_id
    if not magnetic or target is None:
        return at
    if not timeline.get_track(target).items:
        return at
    if sequential_append and target == main_track_id:
        return main_track_content_end(
            timeline=timeline,
            main_track_id=main_track_id,
        )
    return magnetic_boundary(
        timeline=timeline,
        main_track_id=target,
        at=at,
    )


def magnetic_insert_conflict(
    *,
    project: Project,
    main_track_id: EntityId,
    at: Time,
) -> bool:
    """Whether a magnetic insert at ``at`` crosses a participating Clip.

    This is the single app projection the Media Panel ghost and the committed
    insert share. The participating set and the crossing rule live in Core
    (:func:`movix.core._timeline_editor.crossing_insert_track_ids`),
    so the preview, the availability decision and the final ``insert_clip``
    candidate never disagree. Only the magnetic main-Media-Track insert uses it;
    a non-magnetic exact placement has its own single-overlap rule.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(at, Time) or at < Time.zero():
        raise ValueError("at must be a non-negative Time")
    main_track = _composite_main_track(project.timeline, main_track_id)
    if isinstance(main_track, MagneticPlanRejection):
        return False
    return bool(
        crossing_insert_track_ids(
            project=project,
            target_track_id=main_track_id,
            at=at,
        )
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

    if isinstance(timeline, Timeline):
        return _plan_composite_magnetic_delete(
            timeline=timeline,
            main_track_id=main_track_id,
            selected_clip_ids=selected_clip_ids,
        )
    raise TypeError("timeline must be a Timeline")


def plan_magnetic_move(
    *,
    timeline: Timeline,
    main_track_id: EntityId | None,
    primary_clip_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    target_track_id: EntityId | None,
    at: Time,
    magnetic_track_ids: frozenset[EntityId] | None = None,
) -> MagneticPlan:
    """Plan one magnetic Media-Track move, including cross-Track moves.

    ``TE-REQ-104`` and the per-Track magnetic decision: every MEDIA Track whose
    magnetic switch is on participates as a magnetic target. A move into a
    magnetic target (or a reorder inside it) inserts at the nearest boundary
    and pushes later content; a same-Track move compacts the source first. A
    move out of an enabled magnetic source closes the removed interval. A move
    between two non-main Tracks where the target is not magnetic is not a
    magnetic move and is rejected here so the caller cannot silently guess it.
    ``magnetic_track_ids`` defaults to ``{main_track_id}`` for the original
    main-Track-only behaviour.
    """

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline must be a Timeline")
    if not isinstance(at, Time) or at < Time.zero():
        raise ValueError("at must be a non-negative Time")
    if main_track_id is not None and not isinstance(main_track_id, EntityId):
        raise TypeError("main_track_id must be an EntityId or None")
    if magnetic_track_ids is None:
        magnetic_track_ids = (
            frozenset() if main_track_id is None else frozenset({main_track_id})
        )
    if not isinstance(magnetic_track_ids, frozenset) or any(
        not isinstance(track_id, EntityId) for track_id in magnetic_track_ids
    ):
        raise TypeError("magnetic_track_ids must be a frozenset of EntityIds")
    return _plan_composite_magnetic_move(
        timeline=timeline,
        main_track_id=main_track_id,
        magnetic_track_ids=magnetic_track_ids,
        primary_clip_id=primary_clip_id,
        selected_clip_ids=selected_clip_ids,
        target_track_id=target_track_id,
        at=at,
    )


def _composite_main_track(
    timeline: Timeline,
    main_track_id: EntityId,
) -> object:
    """Resolve the composite main Media Track or a typed rejection."""

    try:
        track = timeline.get_track(main_track_id)
    except CoreError:
        return MagneticPlanRejection.build(MagneticPlanCode.MAIN_TRACK_MISSING)
    if track.kind is not TrackKind.MEDIA:
        return MagneticPlanRejection.build(
            MagneticPlanCode.MAIN_TRACK_NOT_MEDIA
        )
    return track


def _composite_locate(
    timeline: Timeline,
    clip_id: EntityId,
) -> tuple[object, object, int] | None:
    for track in timeline.tracks:
        for index, clip in enumerate(track.items):
            if clip.id == clip_id:
                return track, clip, index
    return None


def _composite_selected_run(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
) -> tuple[object, ...] | MagneticPlanRejection:
    """Resolve one contiguous main-Track run of composite Clips."""

    ordered: list[tuple[int, object]] = []
    for clip_id in selected_clip_ids:
        located = _composite_locate(timeline, clip_id)
        if located is None:
            return MagneticPlanRejection.build(
                MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
            )
        track, clip, index = located
        if track.id != main_track_id:
            return MagneticPlanRejection.build(
                MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
            )
        ordered.append((index, clip))
    ordered.sort(key=lambda entry: entry[0])
    for (previous_index, _), (current_index, _) in zip(
        ordered, ordered[1:]
    ):
        if current_index != previous_index + 1:
            return MagneticPlanRejection.build(
                MagneticPlanCode.SELECTION_NOT_CONTIGUOUS
            )
    return tuple(clip for _index, clip in ordered)


def _composite_boundary(
    items: SequenceCollection[object],
    at: Time,
) -> Time:
    candidates: list[tuple[Time, Time]] = [(Time.zero(), Time.zero())]
    previous_end: Time | None = None
    for item in items:
        # A start bordering a gap inserts immediately after its predecessor.
        candidates.append((
            item.timeline_range.start,
            item.timeline_range.start if previous_end is None else previous_end,
        ))
        candidates.append((item.timeline_range.end, item.timeline_range.end))
        previous_end = item.timeline_range.end
    return min(
        candidates,
        key=lambda value: (
            abs((value[0] - at).to_fraction()),
            value[0].to_fraction(),
        ),
    )[1]


def plan_magnetic_insert(
    *,
    timeline: Timeline,
    track_id: EntityId,
    at: Time,
    duration: Time,
) -> tuple[MoveClipEdit, ...]:
    """Pack target content after a drag insertion, without touching other lanes.

    Move and Media Drop consume this same exact plan for preview and commit.
    Locked content is validated by the final editing candidate, atomically.
    """
    if at < Time.zero() or duration <= Time.zero():
        raise ValueError("insertion time/duration must be non-negative/positive")
    track = timeline.get_track(track_id)
    if track.kind is not TrackKind.MEDIA:
        raise ValueError("track_id must reference a media track")
    return _pack_magnetic_tail(
        track_id=track_id,
        items=tuple((item, item.timeline_range.start) for item in track.items),
        pivot=at,
        cursor=at + duration,
    )


def _pack_magnetic_tail(
    *,
    track_id: EntityId,
    items: SequenceCollection[tuple[object, Time]],
    pivot: Time,
    cursor: Time,
) -> tuple[MoveClipEdit, ...]:
    moves: list[MoveClipEdit] = []
    for item, start in items:
        if start < pivot:
            continue
        if item.timeline_range.start != cursor:
            moves.append(MoveClipEdit(item.id, track_id, cursor))
        cursor = cursor + item.timeline_range.duration
    return tuple(moves)


def _plan_composite_magnetic_delete(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
) -> MagneticPlan:
    main_track = _composite_main_track(timeline, main_track_id)
    if isinstance(main_track, MagneticPlanRejection):
        return main_track
    run = _composite_selected_run(
        timeline=timeline,
        main_track_id=main_track_id,
        selected_clip_ids=selected_clip_ids,
    )
    if isinstance(run, MagneticPlanRejection):
        return run
    if not run:
        return MagneticPlanRejection.build(
            MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
        )
    run_start = min(clip.timeline_range.start for clip in run)
    run_end = max(clip.timeline_range.end for clip in run)
    delta = run_end - run_start
    removed = {clip.id for clip in run}
    operations: list[ProjectEditOperation] = [
        DeleteClipEdit(clip.id) for clip in run
    ]
    shifts = _composite_shift_after(
        timeline=timeline,
        main_track_id=main_track_id,
        pivot=run_end,
        delta=Time.zero() - delta,
        excluded=removed,
        include_sync_locked=True,
    )
    if shifts:
        operations.append(MoveClipsEdit(tuple(shifts)))
    return tuple(operations)


def _composite_shift_after(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    pivot: Time,
    delta: Time,
    excluded: set[EntityId],
    include_sync_locked: bool = False,
) -> list[MoveClipEdit]:
    """Shift main Track (optionally sync-locked) downstream Clips by one delta."""

    shifts: list[MoveClipEdit] = []
    for track in timeline.tracks:
        participates = track.id == main_track_id or (
            include_sync_locked and track.sync_locked
        )
        if not participates or track.locked:
            continue
        for item in track.items:
            if item.id in excluded:
                continue
            if item.timeline_range.start >= pivot:
                shifts.append(
                    MoveClipEdit(
                        item.id,
                        track.id,
                        item.timeline_range.start + delta,
                    )
                )
    return shifts


def _plan_composite_magnetic_move(
    *,
    timeline: Timeline,
    main_track_id: EntityId | None,
    magnetic_track_ids: frozenset[EntityId],
    primary_clip_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    target_track_id: EntityId | None,
    at: Time,
) -> MagneticPlan:
    if main_track_id is not None:
        main_track = _composite_main_track(timeline, main_track_id)
        if isinstance(main_track, MagneticPlanRejection):
            return main_track
    located = _composite_locate(timeline, primary_clip_id)
    if located is None:
        return MagneticPlanRejection.build(
            MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
        )
    primary_track, primary_clip, _ = located
    effective_target = (
        primary_track.id if target_track_id is None else target_track_id
    )
    try:
        target_track = timeline.get_track(effective_target)
    except CoreError:
        return MagneticPlanRejection.build(
            MagneticPlanCode.MOVE_TARGET_INCOMPATIBLE
        )
    # A Track only magnetizes when its switch is on and it actually has content
    # to insert between; an empty magnetic lane keeps the exact pointer time,
    # matching the media-drop rule for a lane with nothing to displace.
    target_magnetic = (
        effective_target in magnetic_track_ids and bool(target_track.items)
    )
    source_magnetic = primary_track.id in magnetic_track_ids
    if effective_target == primary_track.id:
        # Same-Track move: a magnetic Track compacts the source and reinserts at
        # the nearest boundary; anything else is a plain exact move.
        if target_magnetic:
            if primary_track.kind is not TrackKind.MEDIA:
                return MagneticPlanRejection.build(
                    MagneticPlanCode.MOVE_TARGET_INCOMPATIBLE
                )
            return _plan_composite_reorder(
                timeline=timeline,
                main_track_id=effective_target,
                selected_clip_ids=selected_clip_ids,
                at=at,
            )
        return MagneticPlanRejection.build(MagneticPlanCode.MOVE_NOT_MAGNETIC)
    if target_track.kind is not TrackKind.MEDIA:
        return MagneticPlanRejection.build(
            MagneticPlanCode.MOVE_TARGET_INCOMPATIBLE
        )
    if target_magnetic:
        if source_magnetic:
            return _plan_composite_move_out_magnetic(
                timeline=timeline,
                main_track_id=primary_track.id,
                target_track_id=effective_target,
                selected_clip_ids=selected_clip_ids,
                at=at,
            )
        return _plan_composite_move_in(
            timeline=timeline,
            main_track_id=effective_target,
            primary_clip_id=primary_clip_id,
            selected_clip_ids=selected_clip_ids,
            at=at,
        )
    if source_magnetic:
        return _plan_composite_move_out(
            timeline=timeline,
            main_track_id=primary_track.id,
            selected_clip_ids=selected_clip_ids,
            target_track_id=effective_target,
            at=at,
        )
    return MagneticPlanRejection.build(MagneticPlanCode.MOVE_NOT_MAGNETIC)


def _plan_composite_reorder(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    at: Time,
) -> MagneticPlan:
    run = _composite_selected_run(
        timeline=timeline,
        main_track_id=main_track_id,
        selected_clip_ids=selected_clip_ids,
    )
    if isinstance(run, MagneticPlanRejection):
        return run
    if not run:
        return MagneticPlanRejection.build(
            MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
        )
    main_track = timeline.get_track(main_track_id)
    run_start = min(clip.timeline_range.start for clip in run)
    run_end = max(clip.timeline_range.end for clip in run)
    run_duration = run_end - run_start
    removed = {clip.id for clip in run}
    compacted: list[tuple[object, Time]] = []
    for item in main_track.items:
        if item.id in removed:
            continue
        start = item.timeline_range.start
        if start >= run_end:
            start = start - run_duration
        compacted.append((item, start))
    # Resolve the original insertion boundary once, then remove the source.
    boundary = _composite_boundary(main_track.items, at)
    if boundary >= run_end:
        boundary = boundary - run_duration
    elif boundary > run_start:
        boundary = run_start
    if boundary == run_start:
        return (MoveClipsEdit(tuple(
            MoveClipEdit(clip.id, main_track_id, clip.timeline_range.start)
            for clip in run
        )),)
    # ``TE-REQ-102``: the Clip's own end boundary is remapped back to the run
    # start, so dropping a Clip on its own end is an identity move (mirrors the
    # v0.4 ``_remap_boundary`` half rule).
    operations = list(_pack_magnetic_tail(
        track_id=main_track_id,
        items=tuple(compacted),
        pivot=boundary,
        cursor=boundary + run_duration,
    ))
    for item, start in compacted:
        if start < boundary and start != item.timeline_range.start:
            operations.append(MoveClipEdit(item.id, main_track_id, start))
    for clip in run:
        operations.append(
            MoveClipEdit(
                clip.id,
                main_track_id,
                boundary + (clip.timeline_range.start - run_start),
            )
        )
    return (MoveClipsEdit(tuple(operations)),)


def _plan_composite_move_out(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    target_track_id: EntityId,
    at: Time,
) -> MagneticPlan:
    run = _composite_selected_run(
        timeline=timeline,
        main_track_id=main_track_id,
        selected_clip_ids=selected_clip_ids,
    )
    if isinstance(run, MagneticPlanRejection):
        return run
    if not run:
        return MagneticPlanRejection.build(
            MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
        )
    run_start = min(clip.timeline_range.start for clip in run)
    run_end = max(clip.timeline_range.end for clip in run)
    run_duration = run_end - run_start
    removed = {clip.id for clip in run}
    moves: list[MoveClipEdit] = _composite_shift_after(
        timeline=timeline,
        main_track_id=main_track_id,
        pivot=run_end,
        delta=Time.zero() - run_duration,
        excluded=removed,
    )
    for clip in run:
        moves.append(
            MoveClipEdit(
                clip.id,
                target_track_id,
                at + (clip.timeline_range.start - run_start),
            )
        )
    return (MoveClipsEdit(tuple(moves)),)


def _plan_composite_move_out_magnetic(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    target_track_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    at: Time,
) -> MagneticPlan:
    """Compact the main source and magnetically insert into a magnetic target.

    Dragging off the main Media Track keeps the existing compaction rule for
    the source lane, but a magnetic target inserts at its nearest boundary and
    pushes later target content instead of dropping at the exact pointer time.
    """

    run = _composite_selected_run(
        timeline=timeline,
        main_track_id=main_track_id,
        selected_clip_ids=selected_clip_ids,
    )
    if isinstance(run, MagneticPlanRejection):
        return run
    if not run:
        return MagneticPlanRejection.build(
            MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
        )
    run_start = min(clip.timeline_range.start for clip in run)
    run_end = max(clip.timeline_range.end for clip in run)
    run_duration = run_end - run_start
    removed = {clip.id for clip in run}
    moves: list[MoveClipEdit] = _composite_shift_after(
        timeline=timeline,
        main_track_id=main_track_id,
        pivot=run_end,
        delta=Time.zero() - run_duration,
        excluded=removed,
    )
    target_track = timeline.get_track(target_track_id)
    boundary = _composite_boundary(target_track.items, at)
    moves.extend(plan_magnetic_insert(
        timeline=timeline, track_id=target_track_id,
        at=boundary, duration=run_duration,
    ))
    for clip in run:
        moves.append(
            MoveClipEdit(
                clip.id,
                target_track_id,
                boundary + (clip.timeline_range.start - run_start),
            )
        )
    return (MoveClipsEdit(tuple(moves)),)


def _plan_composite_move_in(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    primary_clip_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    at: Time,
) -> MagneticPlan:
    operations: list[ProjectEditOperation] = []
    selected = []
    for clip_id in selected_clip_ids:
        located = _composite_locate(timeline, clip_id)
        if located is None:
            continue
        track, clip, _ = located
        selected.append((track, clip))
    if not selected:
        return MagneticPlanRejection.build(
            MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
        )
    primary = next(
        (clip for _track, clip in selected if clip.id == primary_clip_id),
        None,
    )
    if primary is None:
        return MagneticPlanRejection.build(
            MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK
        )
    run_start = min(
        clip.timeline_range.start for _track, clip in selected
    )
    run_end = max(clip.timeline_range.end for _track, clip in selected)
    duration = run_end - run_start
    main_track = timeline.get_track(main_track_id)
    boundary = _composite_boundary(main_track.items, at)
    operations.extend(plan_magnetic_insert(
        timeline=timeline, track_id=main_track_id,
        at=boundary, duration=duration,
    ))
    for _track, clip in selected:
        operations.append(
            MoveClipEdit(
                clip.id,
                main_track_id,
                boundary + (clip.timeline_range.start - run_start),
            )
        )
    return (MoveClipsEdit(tuple(operations)),)


__all__ = [
    "plan_magnetic_insert",
    "MagneticPlan",
    "MagneticPlanCode",
    "MagneticPlanRejection",
    "magnetic_boundary",
    "magnetic_insert_conflict",
    "plan_magnetic_delete",
    "plan_magnetic_move",
]
