"""Single-candidate composite placement/detach operations (``OPEN-087``).

Owner: ``movix.editing``. This is the editing **candidate** layer for the target
composite model: it consumes already-resolved Core placement components (or a
Clip id + Track plan) and applies them to a ``Project`` through the
existing Core ``TimelineEditor`` and element algorithms. Core owns
assembly, coordinate conversion, element algebra (trim/split), Track locking and
media binding validation; this module owns only the four placement semantics
(landing point, conflict, downstream displacement, overwrite trimming) and the
"one candidate, reject whole on failure, return a new Project" contract.

It is **not** the formal operation/session/history wiring: no ProjectSession,
history entry, dirty or revision is touched here. The composite
``AppendClipsEdit`` / ``PlaceClipsEdit`` / ``InsertClipsEdit`` /
``OverwriteClipsEdit`` / ``DetachClipElementsEdit`` payloads call these
candidates, and the single history entry is produced by the same
``movix.editing`` history owner. The input
Project is never mutated, so a rejected candidate leaves the caller's Project
untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass, replace

from movix.core import (
    ConformPolicy,
    CoreError,
    ElementKind,
    EntityId,
    ErrorCode,
    Time,
    Timeline,
    Transition,
    VideoStream,
    validate_timeline_transitions,
)
from movix.core._clip import Clip
from movix.core._placement import PlacementComponent, assemble_clip
from movix.core._project import Project
from movix.core._timeline_editor import (
    DetachTrackResult,
    TimelineEditor,
    crossing_insert_track_ids,
    participating_track_ids,
)

__all__ = (
    "DetachResult",
    "PasteResult",
    "PlacementResult",
    "SplitIdentity",
    "append_clip",
    "detach_clip",
    "insert_clip",
    "overwrite_clip",
    "paste_clips",
    "place_clip",
)

_ZERO = Time.zero()


@dataclass(frozen=True, slots=True)
class SplitIdentity:
    """Identity for the right residue of one overwrite crossing Clip.

    The left residue keeps the original Clip ID, so only the right residue needs
    a new ``clip_id``. ``element_ids`` must contain exactly one new Element ID
    per Element that crosses **both** cuts (an Element that survives on only one
    side keeps its ID); Core ``split_clip_residues`` validates the count. No
    identity is consumed for the removed middle region.
    """

    clip_id: EntityId
    element_ids: tuple[EntityId, ...] = ()


@dataclass(frozen=True, slots=True)
class PlacementResult:
    """The new Project plus the assembled Clip that was placed."""

    project: Project
    clip: Clip


@dataclass(frozen=True, slots=True)
class DetachResult:
    """The new Project plus Core's exact Clip -> Track mapping for the results.

    ``mapping`` is the Core-returned ``DetachTrackResult``; selection and
    history consume it directly instead of re-deriving the owning Track from
    Track order or by re-scanning IDs.
    """

    project: Project
    mapping: DetachTrackResult


def _candidate(project: object) -> Project:
    if not isinstance(project, Project):
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Composite operation requires a Project",
        )
    return deepcopy(project)


def _resolve_component_conform(
    project: Project,
    components: Sequence[PlacementComponent],
) -> tuple[PlacementComponent, ...]:
    """Apply the product auto-conform rule for incompatible video rates.

    ``movix.app`` freezes placement components with ``ConformPolicy.NONE``
    because a drop plan is built without a Project edit rate. This candidate
    layer is the first owner that has both the Project and its exact edit rate,
    so it restores the long-standing rule (``TE-REQ-052A`` / Source -> Timeline
    placement): a video component whose stream frame rate is known and
    incompatible with the edit rate is placed with
    ``ConformPolicy.NEAREST_FRAME`` instead of being rejected by Core. A
    caller-supplied non-``NONE`` policy always wins, and an unresolvable stream
    is left untouched so Core still owns the structural rejection.
    """

    edit_rate = project.sequence.program_settings.edit_rate
    resolved: list[PlacementComponent] = []
    for component in components:
        if (
            component.kind is not ElementKind.VIDEO
            or component.conform is not ConformPolicy.NONE
        ):
            resolved.append(component)
            continue
        try:
            asset = project.get_asset(component.asset_id)
            stream = asset.get_stream(component.stream_id)
        except (KeyError, ValueError, CoreError):
            resolved.append(component)
            continue
        if (
            isinstance(stream, VideoStream)
            and stream.frame_rate is not None
            and not stream.frame_rate.is_compatible_with(edit_rate)
        ):
            resolved.append(
                replace(component, conform=ConformPolicy.NEAREST_FRAME)
            )
        else:
            resolved.append(component)
    return tuple(resolved)


def _assemble(
    project: Project,
    components: Sequence[PlacementComponent],
    *,
    clip_id: EntityId,
    name: str,
    at: Time,
    primary_element_id: EntityId | None,
) -> Clip:
    return assemble_clip(
        clip_id=clip_id,
        name=name,
        at=at,
        components=_resolve_component_conform(project, components),
        primary_element_id=primary_element_id,
    )


def _timeline_content_end(project: Project) -> Time:
    end = _ZERO
    for clip in project.timeline.clips:
        if clip.timeline_range.end > end:
            end = clip.timeline_range.end
    return end


def _residue_has_elements(
    clip: Clip, local_start: Time, local_end: Time
) -> bool:
    return any(
        element.clip_range.start < local_end
        and element.clip_range.end > local_start
        for element in clip.elements
    )


# ---------------------------------------------------------------------------
# Append / Place: landing point, no displacement, overlap is a conflict
# ---------------------------------------------------------------------------


def append_clip(
    *,
    project: Project,
    components: Sequence[PlacementComponent],
    clip_id: EntityId,
    name: str,
    track_id: EntityId,
    primary_element_id: EntityId | None = None,
) -> PlacementResult:
    """Append at the Timeline content end (``0`` for an empty Timeline).

    No existing content is displaced; the landing point is after every Clip so
    no overlap is possible.
    """

    candidate = _candidate(project)
    clip = _assemble(
        candidate,
        components,
        clip_id=clip_id,
        name=name,
        at=_timeline_content_end(candidate),
        primary_element_id=primary_element_id,
    )
    editor = candidate.edit_timeline(candidate.sequence.timeline_id)
    editor.insert_clip(track_id, clip)
    candidate.validate()
    return PlacementResult(project=candidate, clip=clip)


def place_clip(
    *,
    project: Project,
    components: Sequence[PlacementComponent],
    clip_id: EntityId,
    name: str,
    at: Time,
    track_id: EntityId,
    primary_element_id: EntityId | None = None,
) -> PlacementResult:
    """Place at an explicit time; overlapping target content is a conflict.

    Nothing is displaced and nothing is trimmed: Core ``insert_clip`` rejects an
    overlap so the whole candidate is refused.
    """

    candidate = _candidate(project)
    clip = _assemble(
        candidate,
        components,
        clip_id=clip_id,
        name=name,
        at=at,
        primary_element_id=primary_element_id,
    )
    editor = candidate.edit_timeline(candidate.sequence.timeline_id)
    editor.insert_clip(track_id, clip)
    candidate.validate()
    return PlacementResult(project=candidate, clip=clip)


# ---------------------------------------------------------------------------
# Insert: downstream displacement on participating Tracks
# ---------------------------------------------------------------------------


def _shift_participants(
    editor: TimelineEditor,
    project: Project,
    participating: set[EntityId],
    at: Time,
    delta: Time,
) -> None:
    # Reject locked participating Tracks that actually have content to shift
    # before any mutation, so the candidate has zero side effect.
    shift_pairs: list[tuple[Time, EntityId]] = []
    for track_id in participating:
        track = project.timeline.get_track(track_id)
        track_items = [
            clip for clip in track.items if clip.timeline_range.start >= at
        ]
        if track_items and track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Participating Track is locked and cannot shift its Clips",
                entity_id=track.id,
                path=f"timelines.{project.timeline.id}.tracks.{track.id}",
            )
        shift_pairs.extend(
            (clip.timeline_range.start, clip.id) for clip in track_items
        )
    # Shift right-most first so no intermediate state overlaps.
    for _, clip_id in sorted(shift_pairs, key=lambda pair: pair[0], reverse=True):
        editor.shift_clip(clip_id, delta)


def crossing_insert_track_ids(
    *,
    project: Project,
    target_track_id: EntityId,
    at: Time,
    shift_track_ids: Sequence[EntityId] | None = None,
) -> tuple[EntityId, ...]:
    """Participating Tracks whose content crossing ``at`` blocks an insert."""

    from movix.core._timeline_editor import (
        crossing_insert_track_ids as _core_crossing_insert_track_ids,
    )

    return _core_crossing_insert_track_ids(
        project=project,
        target_track_id=target_track_id,
        at=at,
        shift_track_ids=shift_track_ids,
    )


def insert_clip(
    *,
    project: Project,
    components: Sequence[PlacementComponent],
    clip_id: EntityId,
    name: str,
    at: Time,
    track_id: EntityId,
    shift_track_ids: Sequence[EntityId] | None = None,
    primary_element_id: EntityId | None = None,
) -> PlacementResult:
    """Insert at a record time and displace downstream content on participants.

    Participating Tracks are the target Track plus every Track in
    ``shift_track_ids`` (or every ``sync_locked`` Track when omitted). Clips at
    or after ``at`` shift right by the inserted duration. A participating locked
    Track with content to shift rejects the whole candidate, and a participating
    Clip crossing ``at`` rejects it before any mutation because it cannot be
    displaced without splitting (``TE-REQ-102``).
    """

    candidate = _candidate(project)
    clip = _assemble(
        candidate,
        components,
        clip_id=clip_id,
        name=name,
        at=at,
        primary_element_id=primary_element_id,
    )
    crossing = crossing_insert_track_ids(
        project=candidate,
        target_track_id=track_id,
        at=at,
        shift_track_ids=shift_track_ids,
    )
    if crossing:
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "A participating Track has a Clip crossing the insert point",
            entity_id=crossing[0],
            path=(
                f"timelines.{candidate.timeline.id}.tracks.{crossing[0]}"
            ),
            details={"reason": "insert_crosses_clip"},
        )
    editor = candidate.edit_timeline(candidate.sequence.timeline_id)
    participating = participating_track_ids(candidate, track_id, shift_track_ids)
    _shift_participants(
        editor,
        candidate,
        participating,
        at,
        clip.timeline_range.duration,
    )
    editor.insert_clip(track_id, clip)
    candidate.validate()
    return PlacementResult(project=candidate, clip=clip)


# ---------------------------------------------------------------------------
# Overwrite: trim/split intersecting target content in place
# ---------------------------------------------------------------------------


def overwrite_clip(
    *,
    project: Project,
    components: Sequence[PlacementComponent],
    clip_id: EntityId,
    name: str,
    at: Time,
    track_id: EntityId,
    split_identities: Sequence[SplitIdentity] = (),
    primary_element_id: EntityId | None = None,
) -> PlacementResult:
    """Replace target-Track content intersecting the new Clip's range.

    Intersecting Clips are reduced to their retained left/right residue directly
    (``cut_clip_residues``, reusing Core element intersection/trim), so an
    overwritten region that contains no Element never builds an empty middle
    Clip and never mis-rejects a legal result. The new Clip is placed at ``at``;
    content after the range is never moved. Each Clip that keeps residue on both
    sides consumes one ``SplitIdentity`` (for its right residue) in
    Clip-start order; an insufficient pool rejects the whole candidate.
    """

    candidate = _candidate(project)
    clip = _assemble(
        candidate,
        components,
        clip_id=clip_id,
        name=name,
        at=at,
        primary_element_id=primary_element_id,
    )
    record_end = clip.timeline_range.end
    editor = candidate.edit_timeline(candidate.sequence.timeline_id)
    target = candidate.timeline.get_track(track_id)
    if target.locked:
        raise CoreError(
            ErrorCode.TRACK_LOCKED,
            "Target Track is locked",
            entity_id=target.id,
            path=f"timelines.{candidate.timeline.id}.tracks.{target.id}",
        )
    intersecting = sorted(
        (
            item
            for item in target.items
            if item.timeline_range.start < record_end
            and item.timeline_range.end > at
        ),
        key=lambda item: item.timeline_range.start,
    )
    pool = list(split_identities)
    for existing in intersecting:
        start = existing.timeline_range.start
        end = existing.timeline_range.end
        has_left = start < at and _residue_has_elements(
            existing, _ZERO, at - start
        )
        has_right = end > record_end and _residue_has_elements(
            existing, record_end - start, existing.timeline_range.duration
        )
        if not has_left and not has_right:
            editor.remove_clip(existing.id)
        elif has_left and not has_right:
            editor.trim_clip_end(existing.id, at)
        elif not has_left and has_right:
            editor.trim_clip_start(existing.id, record_end)
        else:
            if not pool:
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Overwrite crossing Clip requires one split identity",
                    entity_id=existing.id,
                    details={"provided": 0},
                )
            identity = pool.pop(0)
            editor.cut_clip_residues(
                existing.id,
                left_end=at,
                right_start=record_end,
                new_clip_id=identity.clip_id,
                new_element_ids=identity.element_ids,
            )
    editor.insert_clip(track_id, clip)
    candidate.validate()
    return PlacementResult(project=candidate, clip=clip)


# ---------------------------------------------------------------------------
# Paste: place already-built Clip copies on their target Tracks
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PasteResult:
    """The new Project plus the Clip copies that were pasted."""

    project: Project
    clips: tuple[Clip, ...]


def paste_clips(
    *,
    project: Project,
    placements: Sequence["PasteClipPlacement"],
    transitions: Sequence[Transition] = (),
) -> PasteResult:
    """Insert copied Clips and copied transitions as one candidate.

    A copied Clip already carries its full content (Elements, Clip-owned
    compositing / effects / color) and its final Timeline start, because Core
    ``copy_clip`` built it from the captured source snapshot. This candidate
    therefore does **not** assemble anything from an Asset window; it only
    lands the copies:

    * each copy is inserted on its target Track through the same Core
      ``TimelineEditor.insert_clip`` used by Place, so Track locking, Track
      kind and the Clip overlap rule keep their single existing owner;
    * copied Timeline transitions are added to the same candidate and rebound
      to the new Clip identities, then checked by the shared Core transition
      owner, so a broken cut/handle structure rejects the whole candidate;
    * one rejected Track or transition rejects the whole group before anything
      is published, so a paste is all-or-nothing and never leaves a partial
      copy or an orphan transition;
    * nothing is displaced, trimmed or overwritten: an overlap is a structured
      refusal (see ``TE-REQ-060``), never a silent move of downstream content.
    """

    from ._edits import PasteClipPlacement

    if not isinstance(project, Project):
        raise CoreError(
            ErrorCode.INVALID_PROJECT,
            "Paste requires a Project",
        )
    values = tuple(placements)
    if not values:
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "Paste requires at least one Clip placement",
        )
    if any(not isinstance(item, PasteClipPlacement) for item in values):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "Paste placements must be PasteClipPlacement values",
        )
    copied_transitions = tuple(transitions)
    if any(not isinstance(item, Transition) for item in copied_transitions):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "Paste transitions must be Transition values",
        )
    candidate = _candidate(project)
    editor = candidate.edit_timeline(candidate.sequence.timeline_id)
    for placement in values:
        editor.insert_clip(placement.track_id, placement.clip)
    if copied_transitions:
        timeline = candidate.timeline
        existing = {item.id for item in timeline.transitions}
        for item in copied_transitions:
            if item.id in existing:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Transition ID already exists in this Timeline",
                    entity_id=item.id,
                    path=f"transitions.{item.id}",
                )
            existing.add(item.id)
            if timeline.get_track(item.track_id).locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Locked Track cannot receive a pasted transition",
                    entity_id=item.track_id,
                    path=(
                        f"timelines.{timeline.id}.tracks.{item.track_id}"
                    ),
                )
        candidate._replace_timeline(
            Timeline(
                timeline.id,
                timeline.name,
                timeline.tracks,
                timeline.metadata,
                transitions=(*timeline.transitions, *copied_transitions),
            )
        )
        validate_timeline_transitions(
            candidate.timeline,
            edit_rate=candidate.sequence.program_settings.edit_rate,
            assets={asset.id: asset for asset in candidate.assets},
        )
    candidate.validate()
    return PasteResult(
        project=candidate,
        clips=tuple(placement.clip for placement in values),
    )


# ---------------------------------------------------------------------------
# Detach
# ---------------------------------------------------------------------------


def detach_clip(
    *,
    project: Project,
    clip_id: EntityId,
    element_ids: Sequence[EntityId] | None,
    new_clip_ids: Sequence[EntityId],
    new_track_ids: Sequence[EntityId],
    new_track_names: Sequence[str] | None = None,
) -> DetachResult:
    """Detach elements and apply the product Track plan as one candidate.

    ``new_clip_ids`` / ``new_track_ids`` are supplied by the app identity owner
    (never invented here). Core ``TimelineEditor.detach_clip`` owns the
    element algebra, identity inheritance and Track placement; the returned
    Project is a validated copy and ``mapping`` is Core's exact Clip -> Track
    result, kept for selection/history rather than re-derived.
    """

    candidate = _candidate(project)
    editor = candidate.edit_timeline(candidate.sequence.timeline_id)
    mapping = editor.detach_clip(
        clip_id,
        element_ids,
        new_clip_ids=new_clip_ids,
        new_track_ids=new_track_ids,
        new_track_names=new_track_names,
    )
    candidate.validate()
    return DetachResult(project=candidate, mapping=mapping)
