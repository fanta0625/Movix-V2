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

from movix.core import EntityId, MediaClip, Time, Timeline, Track, TrackKind
from movix.editing import (
    DeleteClipEdit,
    MoveClipEdit,
    MoveClipsEdit,
    ProjectEditOperation,
)

from .target_patch import linked_audio_companion_track_ids


class MagneticPlanCode(str, Enum):
    """Typed reasons a magnetic main-Track plan cannot be produced."""

    MAIN_TRACK_MISSING = "main_track_missing"
    MAIN_TRACK_NOT_VIDEO = "main_track_not_video"
    SELECTION_NOT_ON_MAIN_TRACK = "selection_not_on_main_track"
    SELECTION_NOT_CONTIGUOUS = "selection_not_contiguous"
    MOVE_NOT_MAGNETIC = "move_not_magnetic"
    MOVE_SELECTION_MIXED_TRACKS = "move_selection_mixed_tracks"
    MOVE_TARGET_INCOMPATIBLE = "move_target_incompatible"
    MOVE_COMPANION_TARGET_MISSING = "move_companion_target_missing"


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
    MagneticPlanCode.MOVE_NOT_MAGNETIC: (
        "A magnetic move needs the main video track as source or target"
    ),
    MagneticPlanCode.MOVE_SELECTION_MIXED_TRACKS: (
        "A magnetic move requires the whole selection on one source track"
    ),
    MagneticPlanCode.MOVE_TARGET_INCOMPATIBLE: (
        "A magnetic move target must match the source track kind"
    ),
    MagneticPlanCode.MOVE_COMPANION_TARGET_MISSING: (
        "The target video track has no unique linked audio companion track"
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
    if track.kind is not TrackKind.VIDEO:
        raise ValueError("main_track_id must reference a video track")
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
      pointer time, because the new lane has no existing content, no main-Track
      identity and no nearest magnetic boundary (``TE-REQ-117``);
    * the auto-created main-Track sequential-append context (magnetic on) only
      applies when the resolved lane really is that main Track; a drop on any
      other existing Video/Audio lane keeps its exact pointer placement and is
      never silently pulled onto the main content EOS;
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
    if target_track_id is not None and target_track_id != main_track_id:
        return at
    if not magnetic or main_track_id is None:
        return at
    if sequential_append:
        return main_track_content_end(
            timeline=timeline,
            main_track_id=main_track_id,
        )
    return magnetic_boundary(
        timeline=timeline,
        main_track_id=main_track_id,
        at=at,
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

    main_track = _resolve_main_track(timeline, main_track_id)
    if isinstance(main_track, MagneticPlanRejection):
        return main_track
    located = _locate_run(
        timeline=timeline,
        track_id=main_track_id,
        selected_clip_ids=selected_clip_ids,
        on_track_code=MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK,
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
    companion_track_id: EntityId | None = None,
) -> MagneticPlan:
    """Plan one magnetic main-Track move, including cross-Track moves.

    ``TE-REQ-104``: when the main video Track is the source or the target, the
    move is planned as one final-state batch. A main-Track reorder compacts the
    source run and inserts it at the nearest boundary in post-removal time. A
    move out of the main Track compacts only the main Track, then places the
    run at the exact pointer time on a same-kind target Track; the moved linked
    pair keeps its identity because its Audio companion moves to the target
    Video Track's really paired Audio Track. A move into the main Track
    inserts the run at the nearest main-Track boundary and pushes only
    main-Track downstream items and their linked companions. Other secondary
    items retain their absolute times regardless of sync lock, and every moved
    member is excluded from the shifts so no participant is displaced twice. A
    move that keeps both source and target off the main Track is not a magnetic
    move and is rejected here so the caller cannot silently guess it.
    """

    if not isinstance(timeline, Timeline):
        raise TypeError("timeline must be a Timeline")
    if not isinstance(at, Time) or at < Time.zero():
        raise ValueError("at must be a non-negative Time")
    main_track = _resolve_main_track(timeline, main_track_id)
    if isinstance(main_track, MagneticPlanRejection):
        return main_track
    primary_track_id = _track_id_for(timeline, primary_clip_id)
    primary_track = timeline.get_track(primary_track_id)
    effective_target = (
        primary_track_id if target_track_id is None else target_track_id
    )
    target_track = timeline.get_track(effective_target)

    if primary_track_id == main_track_id:
        if effective_target == main_track_id:
            return _plan_main_reorder(
                timeline=timeline,
                main_track_id=main_track_id,
                primary_clip_id=primary_clip_id,
                selected_clip_ids=selected_clip_ids,
                at=at,
            )
        if target_track.kind is not primary_track.kind:
            return MagneticPlanRejection.build(
                MagneticPlanCode.MOVE_TARGET_INCOMPATIBLE
            )
        return _plan_move_out(
            timeline=timeline,
            main_track_id=main_track_id,
            primary_clip_id=primary_clip_id,
            selected_clip_ids=selected_clip_ids,
            target_track_id=effective_target,
            at=at,
            companion_track_id=companion_track_id,
        )
    if effective_target == main_track_id:
        if target_track.kind is not primary_track.kind:
            return MagneticPlanRejection.build(
                MagneticPlanCode.MOVE_TARGET_INCOMPATIBLE
            )
        return _plan_move_in(
            timeline=timeline,
            main_track_id=main_track_id,
            primary_clip_id=primary_clip_id,
            source_track_id=primary_track_id,
            selected_clip_ids=selected_clip_ids,
            at=at,
        )
    return MagneticPlanRejection.build(MagneticPlanCode.MOVE_NOT_MAGNETIC)


def _plan_main_reorder(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    primary_clip_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    at: Time,
) -> MagneticPlan:
    """Compress the main-Track run, then insert it at the nearest boundary."""

    located = _locate_run(
        timeline=timeline,
        track_id=main_track_id,
        selected_clip_ids=selected_clip_ids,
        on_track_code=MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK,
    )
    if isinstance(located, MagneticPlanRejection):
        return located
    run_start, run_end = located
    delta = run_end - run_start
    run_members = _run_member_ids(timeline, selected_clip_ids)
    starts = _member_starts(timeline, run_members)
    primary_offset = starts[primary_clip_id] - run_start
    run_boundary = _remap_boundary(
        timeline=timeline,
        main_track_id=main_track_id,
        at=at - primary_offset,
        run_start=run_start,
        run_end=run_end,
        delta=delta,
    )

    entries: list[MoveClipEdit] = [
        MoveClipEdit(
            clip_id=clip_id,
            new_start=run_boundary + (starts[clip_id] - run_start),
        )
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
            if new_start >= run_boundary:
                new_start = new_start + delta
            if new_start != item.timeline_range.start:
                entries.append(
                    MoveClipEdit(clip_id=item.id, new_start=new_start)
                )
    return _finish(entries)


def _plan_move_out(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    primary_clip_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    target_track_id: EntityId,
    at: Time,
    companion_track_id: EntityId | None = None,
) -> MagneticPlan:
    """Compact the main-Track source run, then place it exactly on the target.

    ``TE-REQ-104``: source compaction is local to the main Track. Its
    downstream linked companions follow their main Track partners, while every
    unrelated Track, including a sync-locked target, keeps its absolute time.
    A moved linked pair keeps its one-card identity by sending the Audio
    companion to the Audio Track that the target Video Track is really linked
    to (``companion_track_id`` for a freshly created Track, otherwise the real
    ``AVClipLink`` pairing). A target Video Track with no unique companion is a
    structured refusal instead of a split pair. The drag feedback and commit
    evaluate this same final-state plan, so the exact pointer time is never
    silently clamped to a press-time gap.
    """

    located = _locate_run(
        timeline=timeline,
        track_id=main_track_id,
        selected_clip_ids=selected_clip_ids,
        on_track_code=MagneticPlanCode.SELECTION_NOT_ON_MAIN_TRACK,
    )
    if isinstance(located, MagneticPlanRejection):
        return located
    run_start, run_end = located
    delta = run_end - run_start
    run_members = _run_member_ids(timeline, selected_clip_ids)
    starts = _member_starts(timeline, run_members)
    primary_start = starts[primary_clip_id]

    companion_target_track_id: EntityId | None = None
    companion_clip_id = _linked_companion_clip_id(
        timeline, primary_clip_id, run_members
    )
    if companion_clip_id is not None:
        companion_target_track_id = (
            companion_track_id
            if companion_track_id is not None
            else _resolve_companion_track(
                timeline=timeline,
                target_track_id=target_track_id,
            )
        )
        if companion_target_track_id is None:
            return MagneticPlanRejection.build(
                MagneticPlanCode.MOVE_COMPANION_TARGET_MISSING
            )

    entries: list[MoveClipEdit] = [
        MoveClipEdit(
            clip_id=clip_id,
            new_start=at + (starts[clip_id] - primary_start),
            target_track_id=(
                target_track_id
                if clip_id == primary_clip_id
                else companion_target_track_id
                if clip_id == companion_clip_id
                else None
            ),
        )
        for clip_id in _run_members_in_order(timeline, run_members)
    ]
    entries.extend(
        _shift_main_track_and_linked_entries(
            timeline=timeline,
            main_track_id=main_track_id,
            pivot=run_end,
            delta=Time.zero() - delta,
            excluded=run_members,
        )
    )
    return _finish(entries)


def _plan_move_in(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    primary_clip_id: EntityId,
    source_track_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    at: Time,
) -> MagneticPlan:
    """Insert a non-main run at the nearest main-Track boundary.

    A linked pair returns as a pair whenever the main Video Track has one
    provable Audio companion Track.  This mirrors ``_plan_move_out`` and keeps
    a V1/A1 -> V3/A3 -> V1/A1 round trip reversible.  A main Track that has no
    established pairing retains the companion on its current Audio Track,
    preserving the pre-existing linked cross-Track move behaviour rather than
    guessing a destination from Track order.
    """

    located = _locate_run(
        timeline=timeline,
        track_id=source_track_id,
        selected_clip_ids=selected_clip_ids,
        on_track_code=MagneticPlanCode.MOVE_SELECTION_MIXED_TRACKS,
    )
    if isinstance(located, MagneticPlanRejection):
        return located
    run_start, _ = located
    run_members = _run_member_ids(timeline, selected_clip_ids)
    starts = _member_starts(timeline, run_members)
    primary_start = starts[primary_clip_id]
    companion_clip_id = _linked_companion_clip_id(
        timeline, primary_clip_id, run_members
    )
    companion_target_track_id = (
        None
        if companion_clip_id is None
        else _resolve_companion_track(
            timeline=timeline,
            target_track_id=main_track_id,
        )
    )
    block_span = _block_span(timeline, run_members, run_start)
    primary_boundary = magnetic_boundary(
        timeline=timeline,
        main_track_id=main_track_id,
        at=at,
    )
    # The block's left edge is offset from the pointer primary by its internal
    # run offset, so the whole block stays coherent around the snapped primary.
    block_start = primary_boundary - (primary_start - run_start)

    entries: list[MoveClipEdit] = [
        MoveClipEdit(
            clip_id=clip_id,
            new_start=block_start + (starts[clip_id] - run_start),
            target_track_id=(
                main_track_id if clip_id == primary_clip_id else None
                if clip_id != companion_clip_id
                else companion_target_track_id
            ),
        )
        for clip_id in _run_members_in_order(timeline, run_members)
    ]
    entries.extend(
        _shift_main_track_and_linked_entries(
            timeline=timeline,
            main_track_id=main_track_id,
            pivot=block_start,
            delta=block_span,
            excluded=run_members,
        )
    )
    return _finish(entries)


def _resolve_main_track(
    timeline: Timeline,
    main_track_id: EntityId | None,
) -> Track | MagneticPlanRejection:
    if main_track_id is None:
        return MagneticPlanRejection.build(
            MagneticPlanCode.MAIN_TRACK_MISSING
        )
    try:
        track = timeline.get_track(main_track_id)
    except Exception:
        return MagneticPlanRejection.build(
            MagneticPlanCode.MAIN_TRACK_MISSING
        )
    if track.kind is not TrackKind.VIDEO:
        return MagneticPlanRejection.build(
            MagneticPlanCode.MAIN_TRACK_NOT_VIDEO
        )
    return track


def _member_starts(
    timeline: Timeline,
    members: frozenset[EntityId],
) -> dict[EntityId, Time]:
    return {
        clip_id: timeline.get_item(clip_id).timeline_range.start
        for clip_id in members
    }


def _block_span(
    timeline: Timeline,
    members: frozenset[EntityId],
    run_start: Time,
) -> Time:
    ends = [
        timeline.get_item(clip_id).timeline_range.end for clip_id in members
    ]
    return max(ends) - run_start


def _finish(
    entries: SequenceCollection[MoveClipEdit],
) -> MagneticPlan:
    """Wrap one final-state move batch, keeping identity participants.

    ``TE-REQ-104``/``TE-REQ-109``: a magnetic reorder whose final layout equals
    the current one is not silently dropped here. It is submitted as one
    ordinary ``MoveClipsEdit`` so the single editing transaction owner reports
    ``NO_OP`` with a real transaction id, exactly like every other no-op edit.
    Returning an empty plan would leave the drag commit without a valid result
    identity and force it to fabricate one outside the session.
    """

    if not entries:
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


def _locate_run(
    *,
    timeline: Timeline,
    track_id: EntityId,
    selected_clip_ids: SequenceCollection[EntityId],
    on_track_code: MagneticPlanCode,
) -> tuple[Time, Time] | MagneticPlanRejection:
    """Resolve one clip or a contiguous run on exactly ``track_id``.

    Every selection representative (a linked pair counts as its video
    representative) must live on ``track_id`` and the run must be contiguous;
    otherwise the typed ``on_track_code`` or ``SELECTION_NOT_CONTIGUOUS`` is
    returned so the caller never partially commits a mixed selection.
    """

    representatives = _representative_ids(timeline, selected_clip_ids)
    if not representatives:
        return MagneticPlanRejection.build(on_track_code)
    located = [timeline.get_item(clip_id) for clip_id in representatives]
    for item in located:
        if not isinstance(item, MediaClip):
            return MagneticPlanRejection.build(on_track_code)
        if _track_id_for(timeline, item.id) != track_id:
            return MagneticPlanRejection.build(on_track_code)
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


def _resolve_companion_track(
    *,
    timeline: Timeline,
    target_track_id: EntityId,
) -> EntityId | None:
    """Resolve the unique Audio companion Track of one target Video Track.

    ``TE-REQ-125``: the pairing comes from the target Video Track's real
    ``AVClipLink`` relation. No linked Clip, or companions scattered across
    several Audio Tracks, has no provable single target and returns ``None`` so
    the caller refuses instead of guessing from track order or position.
    """

    companion_tracks = linked_audio_companion_track_ids(
        timeline, target_track_id
    )
    if len(companion_tracks) != 1:
        return None
    return companion_tracks[0]


def _linked_companion_clip_id(
    timeline: Timeline,
    primary_clip_id: EntityId,
    run_members: frozenset[EntityId],
) -> EntityId | None:
    """Return the primary's linked companion when it travels with the run."""

    link = timeline.find_av_clip_link_for_clip(primary_clip_id)
    if link is None:
        return None
    companion_id = (
        link.audio_clip_id
        if primary_clip_id == link.video_clip_id
        else link.video_clip_id
    )
    return companion_id if companion_id in run_members else None


def _shift_main_track_and_linked_entries(
    *,
    timeline: Timeline,
    main_track_id: EntityId,
    pivot: Time,
    delta: Time,
    excluded: frozenset[EntityId],
) -> tuple[MoveClipEdit, ...]:
    """Shift only downstream main content and its linked companions."""

    main_track = timeline.get_track(main_track_id)
    displaced = _run_member_ids(
        timeline,
        tuple(
            item.id
            for item in main_track.items
            if item.id not in excluded and item.timeline_range.start >= pivot
        ),
    )
    return tuple(
        MoveClipEdit(
            clip_id=clip_id,
            new_start=timeline.get_item(clip_id).timeline_range.start + delta,
        )
        for clip_id in _run_members_in_order(timeline, displaced)
        if clip_id not in excluded
    )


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
