"""Per-tab Timeline Clip copy snapshot and paste/duplicate planning (OPEN-055).

Owner: movix.app. This module owns the app side of the accepted OPEN-055
decision: copy exactly the current Sequence's explicit Clip selection, paste
onto legal targets at the playhead with fresh identity, and duplicate in one
atomic transaction (see [Timeline / Editing §14.4]).

State separation (why this module exists):

* The copy cache is content, captured once. A capture stores the real
  Clone values as they were at copy time, so a later edit, move, trim or
  delete of the source object can never change what a paste produces. It is
  the opposite of a live reference to the source Clip.
* The cache is session state of one Project tab: it never enters the Project,
  history, dirty flag, media observation or Project revision, and it is
  dropped with the tab.
* Source identity is recorded and re-checked at paste time. A capture from
  another tab, another Project file (even the same path opened in two tabs),
  another Sequence or another Timeline graph is a typed rejection, never a
  silent cross-tab paste (OPEN-025).

Mapping policy (converged for this increment, see the Paste / Duplicate
section of [Workspace Lifecycle] and [Unified History]):

* Time: the capture's anchor Clip (the primary selection at copy time) maps
  its start onto the paste time. The paste time is the current Program
  playhead floored to the Sequence edit frame. Every other copied Clip keeps
  its exact distance from the anchor, so the group's relative timing is
  bit-exact and never re-derived from seconds, pixels or ordinals.
* Track: Paste lands the anchor on the explicit target Media Track of this
  tab (the existing TargetPatchSession target, never a source-Track guess and
  never a source-Track fallback). Every other copied Clip keeps its distance
  in Media-Track order from the anchor, so a legal multi-Track group stays
  explainable; a member with no legal target Track rejects the whole group.
  Each landing Track must still exist, be unlocked and accept the copy, and
  Paste never creates a Track.
* Duplicate keeps its own landing policy: every copy returns to its own
  source Track and the group is shifted by the anchor Clip's duration, so the
  copies begin exactly where the anchor ends.
* Nothing is displaced, trimmed or overwritten: a collision is a structured
  refusal from the single Core Track layout owner.

Transition policy:

* A Timeline transition whose every bound Clip is inside the captured
  selection is copied with fresh identity and rebound to the new Clip
  identities and to the Track those copies land on. Its cut, kind, alignment,
  duration and color are preserved exactly.
* A transition cut depends on real source handles, so a plan that carries one
  never commits on the direct path: the app admission proves the frozen
  candidate graph through the existing media observation and handle owners
  (fresh observation, cancellable background decode), and the Router commits
  only against that admission identity.
* A transition that also binds a Clip outside the selection is a boundary
  transition: it is not copied, and no orphan reference is created.

Preview/Export consume the result through the normal Program path: a copy is
an ordinary Clip with ordinary Element bindings, so this module adds no second
render or playback route.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from uuid import uuid4

from movix.core import (
    Clip,
    CoreError,
    EntityId,
    FrameRate,
    Time,
    TrackKind,
    Transition,
    copy_clip,
)
from movix.core._project import Project

from ._frame_time import floor_time_to_frame

__all__ = (
    "ClipCopyCapture",
    "ClipCopyEntry",
    "ClipPasteKind",
    "ClipPastePlan",
    "capture_clip_copy",
    "paste_edit_for_plan",
    "plan_clip_duplicate",
    "plan_clip_paste",
)

_ZERO = Time.zero()


@dataclass(frozen=True, slots=True)
class ClipCopyEntry:
    """One captured Clip plus the source Track it must return to."""

    clip: Clip
    track_id: EntityId

    def __post_init__(self) -> None:
        if not isinstance(self.clip, Clip):
            raise TypeError("clip must be a Clip")
        if not isinstance(self.track_id, str) or not self.track_id:
            raise ValueError("track_id must be a non-empty string")


@dataclass(frozen=True, slots=True)
class ClipCopyCapture:
    """Frozen copy cache of one Project tab.

    session_id / project_id / sequence_id / timeline_id record where the
    capture came from; a paste re-checks all four so a capture can never
    cross a tab, Project, Sequence or Timeline graph boundary.
    """

    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    timeline_id: EntityId
    anchor_clip_id: EntityId
    entries: tuple[ClipCopyEntry, ...]
    transitions: tuple[Transition, ...]

    def __post_init__(self) -> None:
        for name in ("session_id", "project_id", "sequence_id", "timeline_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty string")
        if not isinstance(self.anchor_clip_id, str) or not self.anchor_clip_id:
            raise ValueError("anchor_clip_id must be a non-empty string")
        entries = tuple(self.entries)
        if not entries:
            raise ValueError("a copy capture requires at least one Clip")
        if any(not isinstance(item, ClipCopyEntry) for item in entries):
            raise TypeError("entries must contain ClipCopyEntry values")
        transitions = tuple(self.transitions)
        if any(not isinstance(item, Transition) for item in transitions):
            raise TypeError("transitions must contain Transition values")
        if self.anchor_clip_id not in {item.clip.id for item in entries}:
            raise ValueError("anchor_clip_id must name one captured Clip")
        object.__setattr__(self, "entries", entries)
        object.__setattr__(self, "transitions", transitions)

    @property
    def clip_count(self) -> int:
        return len(self.entries)

    def entry(self, clip_id: EntityId) -> ClipCopyEntry | None:
        for item in self.entries:
            if item.clip.id == clip_id:
                return item
        return None


class ClipPasteKind(str, Enum):
    """Closed token telling Paste and Duplicate apart in one plan family."""

    PASTE = "paste"
    DUPLICATE = "duplicate"


@dataclass(frozen=True, slots=True)
class ClipPastePlan:
    """Frozen placement plan for one Paste or Duplicate.

    The plan carries the frozen source identity (session/project/sequence/
    timeline), the exact new Clip copies with their target Tracks, the copied
    Timeline transitions and, for Paste, the explicit target Media Track the
    anchor was mapped onto. Identity and target are allocated once here and
    reused by the admission request, the commit and Undo/Redo replay.
    """

    kind: ClipPasteKind
    session_id: EntityId
    project_id: EntityId
    sequence_id: EntityId
    timeline_id: EntityId
    target_track_id: EntityId | None
    placements: tuple[tuple[EntityId, Clip], ...]
    transitions: tuple[Transition, ...]
    primary_clip_id: EntityId
    start: Time

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ClipPasteKind):
            raise TypeError("kind must be a ClipPasteKind")
        for name in ("session_id", "project_id", "sequence_id", "timeline_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty string")
        if self.target_track_id is not None and self.target_track_id == "":
            raise ValueError("target_track_id must be non-empty or None")
        if self.kind is ClipPasteKind.PASTE and self.target_track_id is None:
            raise ValueError("a paste plan requires its explicit target Track")
        if self.kind is ClipPasteKind.DUPLICATE and self.target_track_id is not None:
            raise ValueError("a duplicate plan carries no target Track")
        placements = tuple(self.placements)
        if not placements:
            raise ValueError("a paste plan requires at least one placement")
        if any(
            not isinstance(track_id, str) or not track_id
            for track_id, _ in placements
        ):
            raise ValueError("placements require non-empty target Track ids")
        object.__setattr__(self, "placements", placements)
        object.__setattr__(self, "transitions", tuple(self.transitions))
        if self.primary_clip_id not in {clip.id for _, clip in placements}:
            raise ValueError("primary_clip_id must name one planned copy")

    @property
    def clip_ids(self) -> tuple[EntityId, ...]:
        return tuple(clip.id for _, clip in self.placements)

    @property
    def digest(self) -> str:
        """Stable identity of this frozen plan (used by admission evidence)."""

        from hashlib import sha256

        payload = repr(
            (
                self.kind,
                self.session_id,
                self.project_id,
                self.sequence_id,
                self.timeline_id,
                self.target_track_id,
                tuple(
                    (track_id, clip.id, clip.timeline_range)
                    for track_id, clip in self.placements
                ),
                tuple(
                    (item.id, item.kind, item.track_id, item.left_clip_id,
                     item.right_clip_id, item.duration_frames, item.alignment)
                    for item in self.transitions
                ),
                self.primary_clip_id,
            )
        ).encode("utf-8")
        return sha256(payload).hexdigest()


def capture_clip_copy(
    *,
    project: Project,
    session_id: EntityId,
    selected_clip_ids: tuple[EntityId, ...],
    primary_clip_id: EntityId | None,
) -> ClipCopyCapture | str:
    """Capture the explicit selection as one frozen copy cache.

    Returns the capture, or a typed reason string when the selection cannot
    be copied (empty or stale selection). Copying never mutates the Project:
    no history entry, no dirty, no revision and no media observation is
    produced here.
    """

    if not isinstance(project, Project):
        return "target_project_closed"
    if not isinstance(selected_clip_ids, tuple) or not selected_clip_ids:
        return "selection_stale"
    timeline = project.timeline
    entries: list[ClipCopyEntry] = []
    seen: set[EntityId] = set()
    for clip_id in selected_clip_ids:
        if clip_id in seen:
            return "selection_stale"
        seen.add(clip_id)
        try:
            clip = timeline.get_clip(clip_id)
            track = timeline.find_track_for_clip(clip_id)
        except CoreError:
            return "selection_stale"
        entries.append(ClipCopyEntry(clip=clip, track_id=track.id))
    anchor = primary_clip_id
    if anchor is None or anchor not in seen:
        anchor = entries[0].clip.id
    copied_ids = set(seen)
    transitions = tuple(
        transition
        for transition in timeline.transitions
        if _transition_clip_ids(transition) <= copied_ids
    )
    return ClipCopyCapture(
        session_id=session_id,
        project_id=project.id,
        sequence_id=project.sequence.id,
        timeline_id=timeline.id,
        anchor_clip_id=anchor,
        entries=tuple(entries),
        transitions=transitions,
    )


def _transition_clip_ids(transition: Transition) -> frozenset[EntityId]:
    ids = {transition.left_clip_id}
    if transition.right_clip_id is not None:
        ids.add(transition.right_clip_id)
    return frozenset(ids)


def _check_source(
    project: Project,
    capture: ClipCopyCapture,
    session_id: EntityId,
) -> str | None:
    """Reject a capture that came from another tab/Project/Sequence/Timeline."""

    if capture.session_id != session_id:
        return "clipboard_source_mismatch"
    if capture.project_id != project.id:
        return "clipboard_source_mismatch"
    if capture.sequence_id != project.sequence.id:
        return "clipboard_source_mismatch"
    if capture.timeline_id != project.timeline.id:
        return "clipboard_source_mismatch"
    return None


def _media_tracks(project: Project) -> tuple[str, ...]:
    """Stable Media Track order used for the paste relative-track mapping."""

    return tuple(
        track.id
        for track in project.timeline.tracks
        if track.kind is TrackKind.MEDIA
    )


def _target_tracks(
    project: Project,
    capture: ClipCopyCapture,
    kind: ClipPasteKind,
    target_track_id: EntityId | None,
) -> dict[EntityId, EntityId] | str:
    """Map every copied Clip source Track onto its paste target Track.

    Paste maps the anchor onto the explicit target Media Track and keeps the
    group's relative Media-Track relationship: a member whose source Track
    sits a number of Media Tracks away from the anchor lands the same number
    away from the target. Duplicate keeps its independent policy of returning
    every copy to its own source Track. A missing mapping rejects the whole
    group instead of falling back to a source Track, guessing, or creating a
    new Track.
    """

    media_tracks = _media_tracks(project)
    if kind is ClipPasteKind.DUPLICATE:
        mapping: dict[EntityId, EntityId] = {}
        for entry in capture.entries:
            try:
                project.timeline.get_track(entry.track_id)
            except CoreError:
                return "paste_track_missing"
            mapping[entry.track_id] = entry.track_id
        return mapping
    if target_track_id is None:
        return "paste_target_missing"
    if target_track_id not in media_tracks:
        return "paste_target_track_missing"
    anchor = capture.entry(capture.anchor_clip_id)
    if anchor is None:  # pragma: no cover - validated by the capture
        return "selection_stale"
    if anchor.track_id not in media_tracks:
        return "paste_track_missing"
    offset = media_tracks.index(target_track_id) - media_tracks.index(
        anchor.track_id
    )
    mapping = {}
    for entry in capture.entries:
        if entry.track_id not in media_tracks:
            return "paste_track_missing"
        index = media_tracks.index(entry.track_id) + offset
        if index < 0 or index >= len(media_tracks):
            return "paste_target_track_missing"
        mapping[entry.track_id] = media_tracks[index]
    return mapping


def _build_plan(
    *,
    project: Project,
    capture: ClipCopyCapture,
    session_id: EntityId,
    kind: ClipPasteKind,
    start: Time,
    target_track_id: EntityId | None = None,
) -> ClipPastePlan | str:
    """Map a capture onto legal target Tracks at start (shared owner).

    Paste and Duplicate share the relative-time and transition rules; they
    differ in how Tracks are mapped and in which start the caller picks, so
    both go through this single mapping and cannot drift apart.
    """

    mismatch = _check_source(project, capture, session_id)
    if mismatch is not None:
        return mismatch
    timeline = project.timeline
    edit_rate = project.sequence.program_settings.edit_rate
    if not isinstance(edit_rate, FrameRate):  # pragma: no cover - defensive
        return "invalid_time"
    anchor = capture.entry(capture.anchor_clip_id)
    if anchor is None:  # pragma: no cover - validated by the capture
        return "selection_stale"
    track_mapping = _target_tracks(project, capture, kind, target_track_id)
    if isinstance(track_mapping, str):
        return track_mapping
    delta = start - anchor.clip.timeline_range.start
    placements: list[tuple[EntityId, Clip]] = []
    rebound: dict[EntityId, EntityId] = {}
    landed: dict[EntityId, EntityId] = {}
    primary_clip_id: EntityId | None = None
    for entry in capture.entries:
        track_id = track_mapping[entry.track_id]
        try:
            track = timeline.get_track(track_id)
        except CoreError:
            return "paste_track_missing"
        if track.locked:
            return "track_locked"
        new_start = entry.clip.timeline_range.start + delta
        if new_start < _ZERO:
            return "paste_before_zero"
        if entry.clip.has_visual_elements and not (
            edit_rate.is_aligned(new_start)
            and edit_rate.is_aligned(entry.clip.timeline_range.end + delta)
        ):
            return "paste_time_misaligned"
        new_clip_id = str(uuid4())
        new_element_ids = tuple(str(uuid4()) for _ in entry.clip.elements)
        try:
            copied = copy_clip(
                entry.clip,
                new_clip_id=new_clip_id,
                new_element_ids=new_element_ids,
                start=new_start,
            )
        except CoreError as error:
            return error.code.value
        placements.append((track.id, copied))
        rebound[entry.clip.id] = copied.id
        landed[entry.clip.id] = track.id
        if entry.clip.id == capture.anchor_clip_id:
            primary_clip_id = copied.id
    if primary_clip_id is None:  # pragma: no cover - anchor is captured
        return "selection_stale"
    transitions: list[Transition] = []
    for transition in capture.transitions:
        left = rebound.get(transition.left_clip_id)
        right = (
            None
            if transition.right_clip_id is None
            else rebound.get(transition.right_clip_id)
        )
        if left is None or (
            transition.right_clip_id is not None and right is None
        ):
            continue
        # A copied transition binds the Track its Clips actually land on, so a
        # paste onto another Media Track cannot leave the transition pointing
        # at the source Track.
        transitions.append(
            replace(
                transition,
                id=str(uuid4()),
                track_id=landed[transition.left_clip_id],
                left_clip_id=left,
                right_clip_id=right,
            )
        )
    plan_start = min(clip.timeline_range.start for _, clip in placements)
    return ClipPastePlan(
        kind=kind,
        session_id=session_id,
        project_id=project.id,
        sequence_id=project.sequence.id,
        timeline_id=timeline.id,
        target_track_id=(None if kind is ClipPasteKind.DUPLICATE else target_track_id),
        placements=tuple(placements),
        transitions=tuple(transitions),
        primary_clip_id=primary_clip_id,
        start=plan_start,
    )


def plan_clip_paste(
    *,
    project: Project,
    capture: ClipCopyCapture,
    session_id: EntityId,
    at: Time,
    target_track_id: EntityId,
) -> ClipPastePlan | str:
    """Plan one paste at the Program playhead onto the explicit target Track.

    The target is the current tab's legal Media Track target (see the
    Workspace Lifecycle Contract); the planner never resolves one itself and
    never falls back to a source Track.
    """

    if not isinstance(at, Time):
        return "invalid_time"
    if not isinstance(target_track_id, str) or not target_track_id:
        return "paste_target_missing"
    edit_rate = project.sequence.program_settings.edit_rate
    start = _ZERO if at <= _ZERO else floor_time_to_frame(at, edit_rate)
    return _build_plan(
        project=project,
        capture=capture,
        session_id=session_id,
        kind=ClipPasteKind.PASTE,
        start=start,
        target_track_id=target_track_id,
    )


def paste_edit_for_plan(plan: ClipPastePlan):
    """The single editing operation one frozen plan commits.

    Both the commit path and the transition admission build the candidate from
    this one operation, so the decoded handle proof and the committed graph
    always describe the same Clips and transitions.
    """

    from movix.editing import PasteClipPlacement, PasteClipsEdit

    if not isinstance(plan, ClipPastePlan):
        raise TypeError("plan must be a ClipPastePlan")
    return PasteClipsEdit(
        tuple(
            PasteClipPlacement(track_id, clip)
            for track_id, clip in plan.placements
        ),
        plan.transitions,
    )


def plan_clip_duplicate(
    *,
    project: Project,
    capture: ClipCopyCapture,
    session_id: EntityId,
) -> ClipPastePlan | str:
    """Plan one Duplicate: the copies begin exactly where the anchor ends."""

    anchor = capture.entry(capture.anchor_clip_id)
    if anchor is None:  # pragma: no cover - validated by the capture
        return "selection_stale"
    start = (
        anchor.clip.timeline_range.start + anchor.clip.timeline_range.duration
    )
    return _build_plan(
        project=project,
        capture=capture,
        session_id=session_id,
        kind=ClipPasteKind.DUPLICATE,
        start=start,
    )
