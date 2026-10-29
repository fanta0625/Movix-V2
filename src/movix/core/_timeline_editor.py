"""Target composite Timeline edit primitives (``OPEN-087``).

Owner: ``movix.core``. This module owns the deterministic, transactional Core
edits the composite model needs: Track add/remove, Clip insert/move, and Detach
with its **Track plan**. Every edit builds one complete candidate
:class:`~movix.core._timeline.Timeline` (and, when the main
Media Track identity changes, the matching candidate Sequence) and publishes it
through :class:`Project` in a single validated step, restoring the
previous state on any failure. There is no partial publication, no intermediate
published state and no second writer.

Wiring chain: production consumer of ``_clip``, ``_timeline``,
``_detach`` and ``_project``; its next consumers are the
``movix.editing`` placement/Detach operations and ProjectSession/history. It is
**not** wired to the product reader or to ``movix.editing`` yet.

Identity: this module never invents identity. Callers pass Track, Clip and
Element IDs (the plan owner freezes them at press time so transactions, retries
and Undo/Redo replay identical values) and Core only validates them.

Detach Track plan (product rules owned by Timeline Requirements
``TE-REQ-150``/``TE-REQ-151``/``TE-REQ-152`` and Workspace §29.5):

* the source Track is never removed, even if it becomes empty, and
  ``main_media_track_id`` never changes;
* the **identity inheritor** is the result whose Clip ID equals the original
  Clip ID. It is found by ID, never by position; for a partial detach it is the
  remaining container, and for Detach All it is the original primary's result.
  It stays on the source Track when its content is compatible, otherwise it is
  moved to a new compatible Track inserted directly below the source Track;
* every other result gets its own new compatible Track, inserted after the
  above, in original element order;
* control state by target kind: a Media Track inherits the source Track's
  ``muted``/``soloed``/``sync_locked``; a Subtitle Track takes
  ``muted=False``/``soloed=False`` (its only legal value) and inherits
  ``sync_locked``; both take ``locked=False``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import TYPE_CHECKING

from ._audio_mix import AudioElementMix
from ._caption import CaptionCue, CaptionTrack
from ._clip import (
    AudioElement,
    Clip,
    VideoElement,
    absolute_element_range,
)
from ._time_map import (
    ClipConstantSpeed,
    ClipFreeze,
    ClipTimeMap,
    floor_to_edit_frames,
)
from .enums import TrackKind
from ._clip_edit import (
    ripple_head_trim,
    slip_clip as slip_clip_elements,
    split_clip as split_clip_elements,
    split_clip_residues as split_clip_residue_elements,
    trim_clip_end as trim_clip_end_elements,
    trim_clip_start as trim_clip_start_elements,
)
from ._detach import detach_clip_elements
from ._graphics import GraphicsTrack
from ._timeline import Timeline, Track
from ._types import EntityId, Metadata
from ._validation import validate_entity_id
from .errors import CoreError, ErrorCode
from .time import FrameRate, Time, TimeRange

if TYPE_CHECKING:
    from ._project import Project

__all__ = (
    "DetachPlacement",
    "DetachTrackResult",
    "TimelineEditor",
    "crossing_insert_track_ids",
    "participating_track_ids",
)


def participating_track_ids(
    project: Project,
    target_track_id: EntityId,
    shift_track_ids: Sequence[EntityId] | None = None,
) -> set[EntityId]:
    """Resolve the Tracks an Insert/Ripple participates on (``TE-REQ-102``).

    The participating set is the target Track plus every explicit
    ``shift_track_ids`` entry, or every ``sync_locked`` Track when no explicit
    set is given. An explicit ``sync_locked=False`` Track that is not the target
    is illegal and rejects the caller's whole candidate.
    """

    ids: set[EntityId] = {target_track_id}
    if shift_track_ids is not None:
        for track_id in shift_track_ids:
            track = project.timeline.get_track(track_id)
            if not track.sync_locked and track.id != target_track_id:
                raise CoreError(
                    ErrorCode.INVALID_OPERATION,
                    "Track has sync_locked=False and is not a target track; "
                    "it cannot be shifted",
                    entity_id=track.id,
                    path=f"timelines.{project.timeline.id}.tracks.{track.id}",
                )
            ids.add(track.id)
    else:
        for track in project.timeline.tracks:
            if track.sync_locked:
                ids.add(track.id)
    return ids


def crossing_insert_track_ids(
    *,
    project: Project,
    target_track_id: EntityId,
    at: Time,
    shift_track_ids: Sequence[EntityId] | None = None,
) -> tuple[EntityId, ...]:
    """Participating Tracks whose Clip crosses the exact insert point.

    ``TE-REQ-102``: an insert only displaces participating Clips that start at
    or after ``at``. A Clip that begins before ``at`` and ends after it cannot
    be displaced without splitting, so its Track makes the whole insert illegal.
    This is the single rule the ghost, the availability projection and the Core
    candidate all consume.
    """

    participating = participating_track_ids(
        project, target_track_id, shift_track_ids
    )
    crossing: list[EntityId] = []
    for track_id in sorted(participating):
        track = project.timeline.get_track(track_id)
        if any(
            clip.timeline_range.start < at < clip.timeline_range.end
            for clip in track.items
        ):
            crossing.append(track_id)
    return tuple(crossing)


@dataclass(frozen=True, slots=True)
class DetachPlacement:
    """Where one Detach result Clip actually ended up.

    ``track_id`` is the resolved owner Track after the plan was applied, so the
    caller never has to infer it from position or from the new-Track list.
    ``is_original_id_owner`` marks the single result that carries the original
    Clip ID; ``moved_to_new_track`` says whether a new Track was created for it.
    """

    clip_id: EntityId
    track_id: EntityId
    is_original_id_owner: bool
    moved_to_new_track: bool


@dataclass(frozen=True, slots=True)
class DetachTrackResult:
    """Complete mapping from Detach results to their owning Tracks.

    ``remaining`` is the kept container of a partial detach and ``None`` for a
    full detach. ``detached`` covers every detached result in original element
    order, including the identity inheritor of a full detach. Exactly one of the
    returned placements has ``is_original_id_owner`` set, and ``new_track_ids``
    lists the created Tracks in creation order.
    """

    remaining: DetachPlacement | None
    detached: tuple[DetachPlacement, ...]
    new_track_ids: tuple[EntityId, ...]

    @property
    def original_id_owner_clip_id(self) -> EntityId:
        placements = (
            (() if self.remaining is None else (self.remaining,)) + self.detached
        )
        owners = [
            item.clip_id for item in placements if item.is_original_id_owner
        ]
        if len(owners) != 1:  # pragma: no cover - defensive invariant
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Detach must have exactly one original-id owner",
                details={"owners": owners},
            )
        return owners[0]


class TimelineEditor:
    """Deterministic composite graph edits on one ``Project``."""

    def __init__(self, project: object, timeline_id: EntityId) -> None:
        from ._project import Project

        if not isinstance(project, Project):
            raise CoreError(
                ErrorCode.INVALID_PROJECT,
                "TimelineEditor requires a Project",
            )
        resolved_id = validate_entity_id(timeline_id)
        timeline = project.timeline
        if project.sequence.timeline_id != resolved_id or timeline.id != resolved_id:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "TimelineEditor target does not match the Project Sequence graph",
                entity_id=resolved_id,
                path="sequence.timeline_id",
            )
        self._project = project
        self._timeline_id = resolved_id

    @property
    def timeline(self) -> Timeline:
        return self._project.timeline

    @property
    def project(self) -> object:
        return self._project

    # -- tracks ---------------------------------------------------------

    def add_track(
        self,
        *,
        track_id: EntityId,
        name: str,
        kind: TrackKind,
        locked: bool = False,
        sync_locked: bool = True,
        muted: bool = False,
        soloed: bool = False,
        metadata: Metadata | None = None,
        caption: CaptionTrack | None = None,
        graphics: GraphicsTrack | None = None,
    ) -> Track:
        """Append one empty Track (``TE-REQ-016`` / Track Add default order)."""

        timeline = self.timeline
        track = Track(
            track_id,
            name,
            kind,
            (),
            metadata,
            caption=caption,
            graphics=graphics,
            locked=locked,
            sync_locked=sync_locked,
            muted=muted,
            soloed=soloed,
        )
        if any(existing.id == track.id for existing in timeline.tracks):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Track ID already exists in this Timeline",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
            )
        self._commit_tracks((*timeline.tracks, track))
        return track

    def remove_track(self, track_id: EntityId) -> None:
        """Remove one empty Track, clearing the main identity in the same commit.

        Removing the main Media Track and clearing
        ``Sequence.main_media_track_id`` form **one** candidate: the reduced
        Track tuple and the cleared identity are validated together and
        published atomically, so a rejected candidate leaves both the graph and
        the Sequence exactly as they were.
        """

        timeline = self.timeline
        track = timeline.get_track(track_id)
        if track.items or track.caption_cues:
            raise CoreError(
                ErrorCode.ENTITY_IN_USE,
                "Track with Clips or caption cues cannot be removed",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
            )
        if self._project.sequence.main_caption_track_id == track.id:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "Removing the main Caption Track requires an explicit decision",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={"reason": "caption_main_track_requires_decision"},
            )
        is_main = self._project.sequence.main_media_track_id == track.id
        tracks = tuple(item for item in timeline.tracks if item.id != track.id)
        if is_main:
            self._commit_tracks(
                tracks,
                main_media_track_id=None,
                clears_main_media_track=True,
            )
        else:
            self._commit_tracks(tracks)

    def set_main_media_track(self, track_id: EntityId | None) -> None:
        self._project._replace_main_media_track(track_id)

    # -- captions -------------------------------------------------------

    def remove_caption_track(
        self,
        track_id: EntityId,
        *,
        main_caption_track_id: EntityId | None = None,
        clears_main_caption_track: bool = False,
    ) -> None:
        """Remove one Caption Track, applying the main selection in one commit.

        A Caption Track owns cues (not Clips), so the generic empty-Track guard
        cannot express its removal. The caller must decide the main Caption
        Track first: either name the replacement, explicitly clear the
        selection, or keep it (``clears_main_caption_track=False`` and no
        replacement) when the removed Track was not the main one. Removing the
        main Track without that decision is rejected and changes nothing.
        """

        timeline = self.timeline
        track = timeline.get_track(track_id)
        if track.caption is None:
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Only a Caption Track can be removed as a caption track",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={"track_kind": track.kind.value},
            )
        is_main = self._project.sequence.main_caption_track_id == track.id
        if is_main and not (
            clears_main_caption_track or main_caption_track_id is not None
        ):
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "Removing the main Caption Track requires an explicit decision",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={"reason": "caption_main_track_requires_decision"},
            )
        tracks = tuple(
            item for item in timeline.tracks if item.id != track.id
        )
        if is_main:
            self._commit_tracks(
                tracks,
                main_caption_track_id=main_caption_track_id,
                clears_main_caption_track=(
                    clears_main_caption_track
                    or main_caption_track_id is not None
                ),
            )
            return
        self._commit_tracks(tracks)

    def replace_caption(
        self,
        track_id: EntityId,
        caption: CaptionTrack,
    ) -> Track:
        """Publish the full caption payload of one Caption Track.

        Language, unified style and cue set belong to the same value object, so
        one primitive publishes them together and the Track is rebuilt once.
        A locked Track rejects the change before anything is modified.
        """

        if not isinstance(caption, CaptionTrack):
            raise CoreError(
                ErrorCode.INVALID_CAPTION,
                "caption must be a CaptionTrack",
                details={"value_type": type(caption).__name__},
            )
        timeline = self.timeline
        track = timeline.get_track(track_id)
        if track.caption is None:
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Only a Caption Track can own caption content",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={"track_kind": track.kind.value},
            )
        if track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Track is locked",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
            )
        updated = Track(
            track.id,
            track.name,
            track.kind,
            (),
            track.metadata,
            caption=caption,
            locked=track.locked,
            sync_locked=track.sync_locked,
            audio_level_db=track.audio_level_db,
        )
        self._commit_tracks(
            tuple(
                updated if item.id == track.id else item
                for item in timeline.tracks
            )
        )
        return updated

    def set_main_caption_track(self, track_id: EntityId | None) -> None:
        self._project._replace_main_caption_track(track_id)

    def replace_graphics(
        self,
        track_id: EntityId,
        graphics: GraphicsTrack,
    ) -> Track:
        """Publish the full object set of one Title/Graphics Track.

        The object set is one value object, so one primitive publishes it and
        the Track is rebuilt once. A locked Track rejects the change before
        anything is modified, and the payload invariants (non-overlap, Fade
        capacity) are revalidated by the value objects themselves.
        """

        if not isinstance(graphics, GraphicsTrack):
            raise CoreError(
                ErrorCode.INVALID_GRAPHICS,
                "graphics must be a GraphicsTrack",
                details={"value_type": type(graphics).__name__},
            )
        timeline = self.timeline
        track = timeline.get_track(track_id)
        if track.graphics is None:
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Only a Title/Graphics Track can own graphics content",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={"track_kind": track.kind.value},
            )
        if track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Track is locked",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
            )
        updated = Track(
            track.id,
            track.name,
            track.kind,
            (),
            track.metadata,
            graphics=graphics,
            locked=track.locked,
            sync_locked=track.sync_locked,
            audio_level_db=track.audio_level_db,
        )
        self._commit_tracks(
            tuple(
                updated if item.id == track.id else item
                for item in timeline.tracks
            )
        )
        return updated

    def rename_track(self, track_id: EntityId, name: str) -> Track:
        """Rename one Track; identity, items and control state are unchanged."""

        track = self.timeline.get_track(track_id)
        updated = self._copy_track_fields(track, name=name)
        self._commit_tracks(
            tuple(
                updated if item.id == track.id else item
                for item in self.timeline.tracks
            )
        )
        return updated

    def reorder_track(self, track_id: EntityId, to_index: int) -> None:
        """Move one Track to a new contiguous index; contents are untouched."""

        timeline = self.timeline
        track = timeline.get_track(track_id)
        if isinstance(to_index, bool) or not isinstance(to_index, int):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track reorder index must be an integer",
                entity_id=track.id,
                details={"to_index": repr(to_index)},
            )
        remaining = [item for item in timeline.tracks if item.id != track.id]
        if to_index < 0 or to_index > len(remaining):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track reorder index is out of range",
                entity_id=track.id,
                details={"to_index": to_index, "max": len(remaining)},
            )
        remaining.insert(to_index, track)
        self._commit_tracks(tuple(remaining))

    def set_track_locked(self, track_id: EntityId, locked: bool) -> Track:
        track = self.timeline.get_track(track_id)
        updated = self._copy_track_fields(track, locked=locked)
        self._commit_tracks(
            tuple(
                updated if item.id == track.id else item
                for item in self.timeline.tracks
            )
        )
        return updated

    def set_track_sync_locked(
        self, track_id: EntityId, sync_locked: bool
    ) -> Track:
        track = self.timeline.get_track(track_id)
        updated = self._copy_track_fields(track, sync_locked=sync_locked)
        self._commit_tracks(
            tuple(
                updated if item.id == track.id else item
                for item in self.timeline.tracks
            )
        )
        return updated

    def set_track_muted(self, track_id: EntityId, muted: bool) -> Track:
        track = self.timeline.get_track(track_id)
        self._require_track_unlocked_for_mix(track, operation="track_mute")
        updated = self._copy_track_fields(track, muted=muted)
        self._commit_tracks(
            tuple(
                updated if item.id == track.id else item
                for item in self.timeline.tracks
            )
        )
        return updated

    def set_track_soloed(self, track_id: EntityId, soloed: bool) -> Track:
        track = self.timeline.get_track(track_id)
        self._require_track_unlocked_for_mix(track, operation="track_solo")
        updated = self._copy_track_fields(track, soloed=soloed)
        self._commit_tracks(
            tuple(
                updated if item.id == track.id else item
                for item in self.timeline.tracks
            )
        )
        return updated

    def _require_track_unlocked_for_mix(
        self,
        track: Track,
        *,
        operation: str,
    ) -> None:
        """Reject persistent mix controls on a locked Track (v0.4 parity)."""

        if track.locked:
            timeline = self.timeline
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Locked Track cannot be edited",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
                details={"reason": "track_locked", "operation": operation},
            )

    def set_audio_element_mix(
        self, clip_id: EntityId, element_id: EntityId, mix: AudioElementMix
    ) -> Clip:
        """Replace an explicit Audio Element mix on an unlocked Track."""
        track, clip = self._locked_owner(clip_id)
        element = clip.element(element_id)
        if not isinstance(element, AudioElement):
            raise CoreError(
                ErrorCode.INVALID_CLIP, "Audio mix requires an Audio Element",
                entity_id=element_id,
            )
        updated = Clip(
            clip.id, clip.name, clip.timeline_range,
            tuple(
                replace(item, mix=mix) if item.id == element_id else item
                for item in clip.elements
            ),
            primary_element_id=clip.primary_element_id,
            metadata=clip.metadata, compositing=clip.compositing,
            effects=clip.effects, color=clip.color, lut=clip.lut,
            audio_fade=clip.audio_fade,
            time_map=clip.time_map,
        )
        self._replace_item(track, updated)
        return updated

    def set_audio_element_effects(
        self,
        clip_id: EntityId,
        element_id: EntityId,
        effects: "AudioElementEffects | None",
    ) -> Clip:
        """Replace one Audio Element's insert chain, keeping its level/mapping."""

        track, clip = self._locked_owner(clip_id)
        element = clip.element(element_id)
        if not isinstance(element, AudioElement):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Audio effects require an Audio Element",
                entity_id=element_id,
            )
        mix = AudioElementMix(
            level_db=element.mix.level_db,
            channels=element.mix.channels,
            effects=effects,
        )
        return self.set_audio_element_mix(clip_id, element_id, mix)

    def set_track_audio_level(
        self, track_id: EntityId, level_db: Fraction
    ) -> Track:
        """Set the Track-owned level independently of Element mix values."""
        track = self.timeline.get_track(track_id)
        self._require_track_unlocked_for_mix(
            track, operation="set_track_audio_level"
        )
        if track.kind is not TrackKind.MEDIA:
            raise CoreError(
                ErrorCode.INVALID_TRACK, "Audio level requires a Media Track",
                entity_id=track_id,
            )
        updated = Track(
            track.id, track.name, track.kind, track.items, track.metadata,
            locked=track.locked, sync_locked=track.sync_locked,
            muted=track.muted, soloed=track.soloed, audio_level_db=level_db,
        )
        self._commit_tracks(tuple(
            updated if item.id == track_id else item
            for item in self.timeline.tracks
        ))
        return updated

    def set_element_muted(
        self, clip_id: EntityId, element_id: EntityId, muted: bool
    ) -> Clip:
        """Set one audio Element's ``muted``; video/subtitle Elements reject."""

        track, clip = self._locked_owner(clip_id)
        element = clip.element(element_id)
        if not isinstance(element, AudioElement):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "Element mute only applies to audio Elements",
                entity_id=element_id,
                path=f"clips.{clip.id}.elements.{element_id}",
                details={"kind": type(element).__name__},
            )
        updated_element = AudioElement(
            element.id,
            element.asset_id,
            element.stream_id,
            element.source_range,
            element.clip_range,
            element.conform,
            muted=bool(muted),
            mix=element.mix,
        )
        updated = Clip(
            clip.id,
            clip.name,
            clip.timeline_range,
            tuple(
                updated_element if item.id == element_id else item
                for item in clip.elements
            ),
            primary_element_id=clip.primary_element_id,
            metadata=clip.metadata,
            compositing=clip.compositing,
            effects=clip.effects,
            color=clip.color,
            lut=clip.lut,
            audio_fade=clip.audio_fade,
            time_map=clip.time_map,
        )
        self._replace_item(track, updated)
        return updated

    def _copy_track_fields(
        self,
        track: Track,
        *,
        name: str | None = None,
        locked: bool | None = None,
        sync_locked: bool | None = None,
        muted: bool | None = None,
        soloed: bool | None = None,
    ) -> Track:
        return Track(
            track.id,
            track.name if name is None else name,
            track.kind,
            track.items,
            track.metadata,
            caption=track.caption,
            graphics=track.graphics,
            locked=track.locked if locked is None else locked,
            sync_locked=(
                track.sync_locked if sync_locked is None else sync_locked
            ),
            muted=track.muted if muted is None else muted,
            soloed=track.soloed if soloed is None else soloed,
            audio_level_db=track.audio_level_db,
        )

    # -- clips ----------------------------------------------------------

    def insert_clip(self, track_id: EntityId, clip: Clip) -> Clip:
        """Insert one assembled composite Clip; reject overlap/kind mismatch."""

        if not isinstance(clip, Clip):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "insert_clip requires a Clip",
                details={"value_type": type(clip).__name__},
            )
        timeline = self.timeline
        track = timeline.get_track(track_id)
        if track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Track is locked",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
            )
        if clip.id in {item.id for item in timeline.clips}:
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Clip ID already exists in this Timeline",
                entity_id=clip.id,
                path=f"timelines.{timeline.id}.clips.{clip.id}",
            )
        self._replace_track(track, (*track.items, clip))
        return clip

    def remove_clip(self, clip_id: EntityId) -> None:
        """Remove one Clip from its Track (rejecting a locked Track)."""

        track, _ = self._locked_owner(clip_id)
        self._replace_track(
            track,
            tuple(item for item in track.items if item.id != clip_id),
        )

    def shift_clip(self, clip_id: EntityId, delta: Time) -> Clip:
        """Shift one Clip's Timeline position, keeping its Elements and identity."""

        resolved_delta = _require_delta(delta, clip_id=clip_id)
        track, clip = self._locked_owner(clip_id)
        if clip.timeline_range.start + resolved_delta < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Shifted Clip start must not be negative",
                entity_id=clip.id,
                details={"delta": repr(resolved_delta)},
            )
        shifted = _shift_clip(clip, resolved_delta)
        self._replace_item(track, shifted)
        return shifted

    def move_clip(
        self,
        clip_id: EntityId,
        *,
        target_track_id: EntityId,
        at: Time,
    ) -> Clip:
        """Move one Clip to another Track and/or time, keeping its elements."""

        if not isinstance(at, Time) or at < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "move_clip at must be a non-negative Time",
                details={"at": repr(at)},
            )
        timeline = self.timeline
        source_track = timeline.find_track_for_clip(clip_id)
        target_track = timeline.get_track(target_track_id)
        clip = source_track.get_clip(clip_id)
        for track in (source_track, target_track):
            if track.locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Track is locked",
                    entity_id=track.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                )
        moved = Clip(
            id=clip.id,
            name=clip.name,
            timeline_range=TimeRange(
                start=at,
                duration=clip.timeline_range.duration,
            ),
            elements=clip.elements,
            primary_element_id=clip.primary_element_id,
            metadata=clip.metadata,
            compositing=clip.compositing,
            effects=clip.effects,
            color=clip.color,
            lut=clip.lut,
            audio_fade=clip.audio_fade,
            time_map=clip.time_map,
        )
        if source_track.id == target_track.id:
            remaining = tuple(
                item for item in source_track.items if item.id != clip.id
            )
            self._replace_track(source_track, (*remaining, moved))
            return moved
        updated_source = _copy_track(
            source_track,
            tuple(item for item in source_track.items if item.id != clip.id),
        )
        updated_target = _copy_track(
            target_track,
            (*target_track.items, moved),
        )
        self._commit_tracks(
            tuple(
                updated_source
                if item.id == source_track.id
                else updated_target
                if item.id == target_track.id
                else item
                for item in timeline.tracks
            )
        )
        return moved

    def move_clips(
        self,
        moves: Sequence[tuple[EntityId, EntityId, Time]],
    ) -> tuple[Clip, ...]:
        """Move a batch of Clips to one overlap-free final layout in one commit.

        ``moves`` is ``(clip_id, target_track_id, at)`` in the caller's order.
        All source and target Tracks are lock-checked up front, the final Track
        layout is built once and published through one commit, so an
        intermediate state can never overlap even when the batch permutes or
        compacts a run (``TE-REQ-056``).
        """

        timeline = self.timeline
        requests = tuple(moves)
        if not requests:
            return ()
        resolved: list[tuple[EntityId, EntityId, Time]] = []
        seen: set[EntityId] = set()
        for clip_id, target_track_id, at in requests:
            if clip_id in seen:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "move_clips must not move one Clip twice",
                    entity_id=clip_id,
                )
            seen.add(clip_id)
            if not isinstance(at, Time) or at < Time.zero():
                raise CoreError(
                    ErrorCode.INVALID_TIME,
                    "move_clips at must be a non-negative Time",
                    details={"at": repr(at)},
                )
            source_track = timeline.find_track_for_clip(clip_id)
            target_track = timeline.get_track(target_track_id)
            if source_track.locked or target_track.locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Track is locked",
                    entity_id=(
                        source_track.id
                        if source_track.locked
                        else target_track.id
                    ),
                    path=f"timelines.{timeline.id}.tracks.{source_track.id}",
                )
            resolved.append((clip_id, target_track_id, at))

        moved_by_target: dict[EntityId, list[Clip]] = {}
        relocated: dict[EntityId, Clip] = {}
        for clip_id, target_track_id, at in resolved:
            clip = timeline.get_clip(clip_id)
            moved = Clip(
                id=clip.id,
                name=clip.name,
                timeline_range=TimeRange(at, clip.timeline_range.duration),
                elements=clip.elements,
                primary_element_id=clip.primary_element_id,
                metadata=clip.metadata,
                compositing=clip.compositing,
                effects=clip.effects,
                color=clip.color,
                lut=clip.lut,
                audio_fade=clip.audio_fade,
                time_map=clip.time_map,
            )
            relocated[clip_id] = moved
            moved_by_target.setdefault(target_track_id, []).append(moved)

        updated: list[Track] = []
        for track in timeline.tracks:
            kept = tuple(
                item for item in track.items if item.id not in relocated
            )
            additions = tuple(moved_by_target.get(track.id, ()))
            updated.append(_copy_track(track, (*kept, *additions)))
        self._commit_tracks(tuple(updated))
        return tuple(relocated[clip_id] for clip_id, _, _ in resolved)

    # -- trim / slip / split -------------------------------------------

    def trim_clip_start(self, clip_id: EntityId, new_start: Time) -> Clip:
        """Trim one Clip start; whole-aggregate validation applies the result.

        The element algebra lives in ``_clip_edit``; this method only
        binds Track locking, ownership and atomic publication, so source bounds
        and edit-rate alignment are enforced by the same validation every other
        edit uses.
        """

        track, clip = self._locked_owner(clip_id)
        trimmed = trim_clip_start_elements(clip, new_start)
        self._replace_item(track, trimmed)
        return trimmed

    def trim_clip_end(self, clip_id: EntityId, new_end: Time) -> Clip:
        track, clip = self._locked_owner(clip_id)
        trimmed = trim_clip_end_elements(clip, new_end)
        self._replace_item(track, trimmed)
        return trimmed

    def slip_clip(self, clip_id: EntityId, delta: Time) -> Clip:
        track, clip = self._locked_owner(clip_id)
        slipped = slip_clip_elements(clip, delta)
        self._replace_item(track, slipped)
        return slipped

    def set_clip_speed(self, clip_id: EntityId, speed: Fraction) -> Clip:
        """Set one Clip's positive constant speed (``TE-UC-001``).

        The persisted source window is the *retained* material and is never
        rewritten by a speed change: each Element keeps its whole
        ``source_range`` and its program window only plays
        ``program_duration * speed`` of it. Entering and leaving a speed is
        therefore derived from the source window, never from the previous
        program duration, so any speed (including a non-divisible one) round
        trips exactly: at 1x the whole retained window plays again.

        A video Clip's program duration is floored to whole edit frames and the
        unplayed remainder stays in the retained window (bounded by less than one
        mapped edit frame). ``speed == 1`` stores the identity mapping (``None``).
        Locked Tracks, freeze Clips, an unsupported speed and an unknown source
        frame rate are refused before any candidate is published; a resulting
        overlap is rejected by the Track invariant, so the edit stays atomic.
        """

        track, clip = self._locked_owner(clip_id)
        if clip.is_freeze:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "A freeze Clip has no playback speed",
                entity_id=clip.id,
                path=f"clips.{clip.id}.time_map",
                details={"reason": "clip_is_freeze"},
            )
        resolved = ClipConstantSpeed(speed)
        time_map: ClipTimeMap | None = (
            None if resolved.is_identity else resolved
        )
        if time_map == clip.time_map:
            return clip
        for element in clip.video_elements:
            stream = self._project.get_asset(
                element.asset_id
            ).get_stream(element.stream_id)
            if getattr(stream, "frame_rate", None) is None:
                raise CoreError(
                    ErrorCode.UNSUPPORTED_OPERATION,
                    "A speed change requires a known source frame rate",
                    entity_id=element.id,
                    path=f"clips.{clip.id}.elements.{element.id}.stream_id",
                    details={"reason": "clip_speed_requires_known_source_rate"},
                )
        rate = self._project.sequence.program_settings.edit_rate
        old_speed = clip.speed
        new_speed = Fraction(1) if time_map is None else resolved.speed
        scale = old_speed / new_speed
        # The program duration comes from the retained source window, not from
        # the previous program duration: that is what makes a non-divisible
        # speed reversible.
        source_extent = max(
            element.source_range.duration for element in clip.elements
        )
        duration = Time.seconds(source_extent.to_fraction() / new_speed)
        if clip.has_visual_elements:
            duration = floor_to_edit_frames(duration, rate)
        elif duration <= Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "The requested speed would empty the Clip",
                entity_id=clip.id,
                path=f"clips.{clip.id}.time_map",
                details={
                    "reason": "clip_speed_result_too_short",
                    "speed": str(new_speed),
                },
            )
        elements: list[object] = []
        primary_survives = False
        for element in clip.elements:
            start = Time.seconds(
                element.clip_range.start.to_fraction() * scale
            )
            if start >= duration:
                continue
            played = Time.seconds(
                element.source_range.duration.to_fraction() / new_speed
            )
            end = start + played
            if isinstance(element, VideoElement):
                # A video element's program boundaries stay on the edit grid;
                # the difference stays in its retained source window.
                end = min(floor_to_edit_frames(end, rate), duration)
            else:
                end = min(end, duration)
            if end <= start:
                continue
            elements.append(
                replace(
                    element,
                    clip_range=TimeRange(start, end - start),
                )
            )
            if element.id == clip.primary_element_id:
                primary_survives = True
        if not elements or not primary_survives:
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "The requested speed would empty the Clip",
                entity_id=clip.id,
                path=f"clips.{clip.id}.time_map",
                details={
                    "reason": "clip_speed_result_too_short",
                    "speed": str(new_speed),
                },
            )
        updated = _copy_clip_with(
            clip,
            timeline_range=TimeRange(clip.timeline_range.start, duration),
            elements=tuple(elements),
            time_map=time_map,
        )
        self._replace_item(track, updated)
        return updated

    def create_freeze_frame(
        self,
        clip_id: EntityId,
        at: Time,
        duration: Time,
        *,
        new_clip_id: EntityId,
        new_element_id: EntityId,
        right_clip_id: EntityId,
        new_right_element_ids: Sequence[EntityId] = (),
    ) -> Clip:
        """Insert a freeze-frame Clip of ``duration`` at ``at`` (``TE-UC-002``).

        The held frame is the exact source frame the current Clip shows at
        ``at``: the Clip-local program offset is mapped through the Clip's time
        map and conformed to the source frame grid, so the persistent
        ``source_range`` of the result names that frame. The source Clip is
        split at ``at`` when the playhead is strictly inside it (the tail keeps
        its own identity), later Clips on the same Track are pushed right by
        ``duration`` and the freeze result occupies ``[at, at+duration)``.

        The result is a video-only Clip: a freeze interval carries no audio, so
        the linked sound of the source Clip cannot be looped or reused
        (``AUD-REQ-113``). Only the target Track ripples; every other Track keeps
        its timing. Locked Tracks, a playhead outside the Clip's visible video
        window, a non-frame-aligned duration, an unknown source frame rate and a
        source frame outside the Stream are refused before publication.
        """

        track, clip = self._locked_owner(clip_id)
        rate = self._project.sequence.program_settings.edit_rate
        if clip.is_freeze:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "Clip is already a freeze frame",
                entity_id=clip.id,
                path=f"clips.{clip.id}.time_map",
                details={"reason": "clip_is_freeze"},
            )
        video = clip.video_elements[0] if clip.video_elements else None
        if video is None:
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "A freeze frame requires a Clip with a video element",
                entity_id=clip.id,
                path=f"clips.{clip.id}.elements",
                details={"reason": "clip_has_no_video_element"},
            )
        if not isinstance(at, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "Freeze position must be a Time",
                entity_id=clip.id,
                details={"at": repr(at)},
            )
        if not isinstance(duration, Time) or duration <= Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Freeze duration must be a positive Time",
                entity_id=clip.id,
                details={"reason": "freeze_duration_invalid"},
            )
        if not rate.is_aligned(duration):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Freeze duration must be a whole number of edit frames",
                entity_id=clip.id,
                path=f"clips.{clip.id}.time_map",
                details={
                    "reason": "freeze_duration_not_frame_aligned",
                    "duration": repr(duration),
                },
            )
        resolved_element_id = validate_entity_id(new_element_id)
        resolved_clip_id = validate_entity_id(new_clip_id)
        resolved_right_id = validate_entity_id(right_clip_id)
        if len({resolved_clip_id, resolved_right_id, clip.id}) != 3:
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Freeze and residue results need their own Clip identity",
                entity_id=clip.id,
            )
        video_range = absolute_element_range(clip, video)
        if not video_range.contains(at):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Freeze position must be inside the Clip's visible video",
                entity_id=clip.id,
                path=f"clips.{clip.id}.time_map",
                details={
                    "reason": "freeze_frame_outside_source",
                    "at": repr(at),
                    "video_range_start": repr(video_range.start),
                    "video_range_end": repr(video_range.end),
                },
            )
        asset = self._project.get_asset(video.asset_id)
        stream = asset.get_stream(video.stream_id)
        source_rate = getattr(stream, "frame_rate", None)
        if not isinstance(source_rate, FrameRate):
            raise CoreError(
                ErrorCode.UNSUPPORTED_OPERATION,
                "A freeze frame requires a known source frame rate",
                entity_id=video.id,
                path=f"clips.{clip.id}.elements.{video.id}.stream_id",
                details={"reason": "freeze_requires_known_source_rate"},
            )
        source_time = video.source_range.start + clip.source_offset_at(
            at - video_range.start
        )
        held = _conform_held_frame(source_time, frame_rate=source_rate)
        frame_duration = source_rate.frame_duration
        if held < video.source_range.start or held >= video.source_range.end:
            raise CoreError(
                ErrorCode.SOURCE_OUT_OF_BOUNDS,
                "The held source frame is outside the Clip's source window",
                entity_id=video.id,
                path=f"clips.{clip.id}.elements.{video.id}.source_range",
                details={
                    "reason": "freeze_frame_outside_source",
                    "held": repr(held),
                },
            )
        if (
            stream.duration is not None
            and held + frame_duration > stream.duration
        ):
            raise CoreError(
                ErrorCode.SOURCE_OUT_OF_BOUNDS,
                "The held source frame exceeds the source Stream duration",
                entity_id=video.id,
                path=f"clips.{clip.id}.elements.{video.id}.source_range",
                details={"reason": "freeze_frame_outside_source"},
            )
        freeze_element = VideoElement(
            resolved_element_id,
            video.asset_id,
            video.stream_id,
            TimeRange(start=held, duration=frame_duration),
            TimeRange(start=Time.zero(), duration=duration),
            video.conform,
        )
        freeze_clip = Clip(
            resolved_clip_id,
            clip.name,
            TimeRange(start=at, duration=duration),
            (freeze_element,),
            primary_element_id=resolved_element_id,
            compositing=clip.compositing,
            effects=clip.effects,
            color=clip.color,
            lut=clip.lut,
            time_map=ClipFreeze(),
        )
        if at > clip.timeline_range.start:
            self.split_clip(
                clip.id,
                at,
                new_clip_id=resolved_right_id,
                new_element_ids=new_right_element_ids,
            )
        current_track = self.timeline.get_track(track.id)
        shifted = tuple(
            _shift_clip(item, duration)
            if item.timeline_range.start >= at
            else item
            for item in current_track.items
        )
        self._replace_track(current_track, shifted)
        self.insert_clip(track.id, freeze_clip)
        return freeze_clip

    def split_clip(
        self,
        clip_id: EntityId,
        at: Time,
        *,
        new_clip_id: EntityId,
        new_element_ids: Sequence[EntityId],
    ) -> tuple[Clip, Clip]:
        """Split one Clip into two Clips in the same Track and one commit."""

        track, clip = self._locked_owner(clip_id)
        left, right = split_clip_elements(
            clip,
            at,
            new_clip_id=new_clip_id,
            new_element_ids=new_element_ids,
        )
        if any(item.id == right.id for item in self.timeline.clips):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Split result Clip ID already exists in this Timeline",
                entity_id=right.id,
                path=f"timelines.{self.timeline.id}.clips.{right.id}",
            )
        self._replace_track(
            track,
            tuple(
                replaced
                for item in track.items
                for replaced in (
                    (left, right) if item.id == clip.id else (item,)
                )
            ),
        )
        return left, right

    def cut_clip_residues(
        self,
        clip_id: EntityId,
        *,
        left_end: Time,
        right_start: Time,
        new_clip_id: EntityId,
        new_element_ids: Sequence[EntityId] = (),
    ) -> tuple[Clip | None, Clip | None]:
        """Replace one Clip with its kept Overwrite left/right residues.

        Builds the retained sides directly (no empty middle Clip) and publishes
        them in one commit. A side with no surviving Element is simply absent.
        """

        track, clip = self._locked_owner(clip_id)
        left, right = split_clip_residue_elements(
            clip,
            left_end=left_end,
            right_start=right_start,
            new_clip_id=new_clip_id,
            new_element_ids=new_element_ids,
        )
        replacement = tuple(
            item for item in (left, right) if item is not None
        )
        self._replace_track(
            track,
            tuple(
                replaced
                for item in track.items
                for replaced in (
                    replacement if item.id == clip.id else (item,)
                )
            ),
        )
        return left, right

    # -- slide / ripple / roll -----------------------------------------

    def slide_clip(self, clip_id: EntityId, delta: Time) -> Clip:
        """Move one Clip and let its two same-Track neighbours compensate.

        The left neighbour's end follows the Clip's new start and the right
        neighbour's start follows its new end, so the Track's program duration is
        unchanged. Both neighbours are recomputed with the shared element
        algebra, so their source windows and any Element removal follow the same
        rules as a normal Trim.
        """

        delta = _require_delta(delta, clip_id=clip_id)
        if delta == Time.zero():
            return self.timeline.get_clip(clip_id)
        track, clip = self._locked_owner(clip_id)
        left, right = self._adjacent_neighbours(track, clip)
        new_start = clip.timeline_range.start + delta
        if new_start < Time.zero():
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "slide_clip must not move the Clip before Timeline zero",
                entity_id=clip.id,
                details={"new_start": repr(new_start)},
            )
        moved = _shift_clip(clip, delta)
        updated_left = trim_clip_end_elements(left, new_start)
        updated_right = trim_clip_start_elements(
            right,
            clip.timeline_range.end + delta,
        )
        self._replace_track(
            track,
            tuple(
                moved
                if item.id == clip.id
                else updated_left
                if item.id == left.id
                else updated_right
                if item.id == right.id
                else item
                for item in track.items
            ),
        )
        return moved

    def ripple_trim_clip_start(
        self,
        clip_id: EntityId,
        new_start: Time,
        *,
        sync_locked_track_ids: Sequence[EntityId] = (),
    ) -> Clip:
        """Ripple head trim: the tail and every downstream Clip shift.

        The Clip stays flush with its predecessor (its Timeline start does not
        move); its content in-point advances by ``delta`` and its tail plus all
        downstream content on the participating Tracks shifts by ``-delta`` so no
        gap appears at the head. Participants are the Clip's own Track plus
        ``sync_locked_track_ids``; a locked participant rejects the whole edit.
        """

        new_start = _require_time(new_start, clip_id=clip_id, field="new_start")
        track, clip = self._locked_owner(clip_id)
        old_start = clip.timeline_range.start
        old_end = clip.timeline_range.end
        delta = new_start - old_start
        if delta == Time.zero():
            return clip
        participants = self._participating_tracks(
            track,
            sync_locked_track_ids,
            threshold=old_end,
        )
        # ``new_start`` is the in-point edit expressed against the current start,
        # so Timeline zero can still be restored leftward: the container start
        # never moves and only the content head changes.
        rebased = ripple_head_trim(clip, delta)
        self._commit_ripple(
            participants, track, rebased, old_end, Time.zero() - delta
        )
        return rebased

    def ripple_trim_clip_end(
        self,
        clip_id: EntityId,
        new_end: Time,
        *,
        sync_locked_track_ids: Sequence[EntityId] = (),
    ) -> Clip:
        """Ripple tail trim: downstream content shifts by the same delta."""

        new_end = _require_time(new_end, clip_id=clip_id, field="new_end")
        track, clip = self._locked_owner(clip_id)
        old_end = clip.timeline_range.end
        delta = new_end - old_end
        if delta == Time.zero():
            return clip
        participants = self._participating_tracks(
            track,
            sync_locked_track_ids,
            threshold=old_end,
        )
        trimmed = trim_clip_end_elements(clip, new_end)
        self._commit_ripple(participants, track, trimmed, old_end, delta)
        return trimmed

    def roll_trim(
        self,
        left_clip_id: EntityId,
        new_seam: Time,
    ) -> tuple[Clip, Clip]:
        """Move the seam shared by two adjacent Clips on the same Track.

        The left Clip is trimmed at the new seam and the right Clip is trimmed up
        to it, so the two keep touching and no other content moves.
        """

        new_seam = _require_time(new_seam, clip_id=left_clip_id, field="new_seam")
        track, left = self._locked_owner(left_clip_id)
        right = next(
            (
                item
                for item in track.items
                if item.timeline_range.start == left.timeline_range.end
            ),
            None,
        )
        if right is None:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "roll_trim requires an adjacent right neighbour in the same Track",
                entity_id=left.id,
                path=f"timelines.{self.timeline.id}.clips.{left.id}",
                details={"has_right_neighbour": False},
            )
        if not (left.timeline_range.start < new_seam < right.timeline_range.end):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "roll_trim must keep the new seam strictly between both Clips",
                entity_id=left.id,
                details={"new_seam": repr(new_seam)},
            )
        if new_seam == left.timeline_range.end:
            return left, right
        updated_left = trim_clip_end_elements(left, new_seam)
        updated_right = trim_clip_start_elements(right, new_seam)
        self._replace_track(
            track,
            tuple(
                updated_left
                if item.id == left.id
                else updated_right
                if item.id == right.id
                else item
                for item in track.items
            ),
        )
        return updated_left, updated_right

    def _adjacent_neighbours(
        self, track: Track, clip: Clip
    ) -> tuple[Clip, Clip]:
        """Return the Clips that touch ``clip`` on both sides of its Track."""

        left = next(
            (
                item
                for item in track.items
                if item.timeline_range.end == clip.timeline_range.start
            ),
            None,
        )
        right = next(
            (
                item
                for item in track.items
                if item.timeline_range.start == clip.timeline_range.end
            ),
            None,
        )
        if left is None or right is None:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "This edit requires an adjacent Clip on both sides in the same Track",
                entity_id=clip.id,
                path=f"timelines.{self.timeline.id}.clips.{clip.id}",
                details={
                    "has_left_neighbour": left is not None,
                    "has_right_neighbour": right is not None,
                },
            )
        return left, right

    def _participating_tracks(
        self,
        primary: Track,
        sync_locked_track_ids: Sequence[EntityId],
        *,
        threshold: Time,
    ) -> tuple[Track, ...]:
        """Resolve Ripple participants with the existing lock participation rule.

        The edited (primary) Track rejects whenever it is locked because its own
        Clip is being edited. A secondary sync-locked Track rejects only when it
        actually holds Clips at or after ``threshold`` that would have to move,
        mirroring ``TimelineEditor._resolve_ripple_participants`` and
        ``TE-REQ-105``. An empty secondary Track, or one whose content is
        entirely before the threshold, is allowed.
        """

        timeline = self.timeline
        ordered: list[Track] = [primary]
        seen = {primary.id}
        try:
            requested = tuple(sync_locked_track_ids)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "sync_locked_track_ids must be a sequence of Track IDs",
            ) from error
        for track_id in requested:
            track = timeline.get_track(track_id)
            if track.id in seen:
                continue
            seen.add(track.id)
            ordered.append(track)
        for track in ordered:
            if not track.locked:
                continue
            if track.id == primary.id:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Locked Track cannot participate in ripple trim",
                    entity_id=track.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                    details={"reason": "track_locked"},
                )
            if any(
                item.timeline_range.start >= threshold for item in track.items
            ):
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Locked Track cannot shift its clips during ripple trim",
                    entity_id=track.id,
                    path=f"timelines.{timeline.id}.tracks.{track.id}",
                    details={"reason": "track_locked"},
                )
        return tuple(ordered)

    def _commit_ripple(
        self,
        participants: Sequence[Track],
        primary: Track,
        trimmed: Clip,
        boundary: Time,
        shift: Time,
    ) -> None:
        participant_ids = {track.id for track in participants}
        updated: list[Track] = []
        for track in self.timeline.tracks:
            if track.id not in participant_ids:
                updated.append(track)
                continue
            items: list[Clip] = []
            for item in track.items:
                if track.id == primary.id and item.id == trimmed.id:
                    items.append(trimmed)
                    continue
                if item.timeline_range.start >= boundary:
                    moved = _shift_clip(item, shift)
                    if moved.timeline_range.start < Time.zero():
                        raise CoreError(
                            ErrorCode.INVALID_TIME,
                            "Ripple would move downstream content before zero",
                            entity_id=item.id,
                            details={"start": repr(moved.timeline_range.start)},
                        )
                    items.append(moved)
                    continue
                items.append(item)
            updated.append(_copy_track(track, tuple(items)))
        self._commit_tracks(tuple(updated))

    # -- detach ---------------------------------------------------------

    def detach_clip(
        self,
        clip_id: EntityId,
        element_ids: Sequence[EntityId] | None = None,
        *,
        new_clip_ids: Sequence[EntityId],
        new_track_ids: Sequence[EntityId],
        new_track_names: Sequence[str] | None = None,
    ) -> DetachTrackResult:
        """Detach elements and apply the product Track plan in one commit.

        ``new_track_ids`` supplies Track IDs in creation order: first the Track
        for the identity inheritor when it does not stay on the source Track,
        then one Track per remaining result in element order. ``new_track_names``
        is optional and defaults to the source Track name.
        """

        timeline = self.timeline
        source_track = timeline.find_track_for_clip(clip_id)
        clip = source_track.get_clip(clip_id)
        if source_track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Track is locked",
                entity_id=source_track.id,
                path=f"timelines.{timeline.id}.tracks.{source_track.id}",
            )

        detached_result = detach_clip_elements(
            clip,
            element_ids,
            new_clip_ids=new_clip_ids,
        )

        # The identity inheritor is found by ID, never by position: for a
        # partial detach it is the remaining container, and for Detach All it is
        # the original primary's result wherever it sits in element order.
        remaining_clip = detached_result.remaining
        if remaining_clip is not None:
            inheritor = remaining_clip
            other_results = tuple(detached_result.detached)
        else:
            inheritors = [
                item
                for item in detached_result.detached
                if item.id == clip.id
            ]
            if len(inheritors) != 1:  # pragma: no cover - defensive invariant
                raise CoreError(
                    ErrorCode.INVALID_CLIP,
                    "Detach All must have exactly one result carrying the original Clip ID",
                    entity_id=clip.id,
                    details={"inheritors": [item.id for item in inheritors]},
                )
            inheritor = inheritors[0]
            other_results = tuple(
                item
                for item in detached_result.detached
                if item.id != clip.id
            )

        # A Clip only ever lives on a Media Track -- a Caption Track owns cues
        # instead of Clips -- so every detach result is Media content and the
        # identity inheritor always stays on its own source Track.
        plan_length = len(other_results)
        track_id_values = _unique_ids(new_track_ids, field="new_track_ids")
        if len(track_id_values) != plan_length:
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "new_track_ids must match the detach Track plan",
                entity_id=clip.id,
                details={
                    "expected": plan_length,
                    "provided": len(track_id_values),
                },
            )
        names = (
            tuple(new_track_names)
            if new_track_names is not None
            else tuple(source_track.name for _ in track_id_values)
        )
        if len(names) != len(track_id_values):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "new_track_names must match new_track_ids",
                details={
                    "new_track_ids": len(track_id_values),
                    "new_track_names": len(names),
                },
            )

        cursor = 0
        new_tracks: list[Track] = []
        new_track_ids_used: list[EntityId] = []
        inheritor_track_id = source_track.id

        other_placements: list[DetachPlacement] = []
        for result in other_results:
            track_id = track_id_values[cursor]
            new_tracks.append(
                _inherit_track(
                    track_id,
                    names[cursor],
                    TrackKind.MEDIA,
                    source_track,
                    (result,),
                )
            )
            new_track_ids_used.append(track_id)
            other_placements.append(
                DetachPlacement(
                    clip_id=result.id,
                    track_id=track_id,
                    is_original_id_owner=False,
                    moved_to_new_track=True,
                )
            )
            cursor += 1

        source_items = tuple(
            item for item in source_track.items if item.id != clip.id
        )
        updated_source = _copy_track(
            source_track,
            (*source_items, inheritor),
        )

        ordered: list[Track] = []
        for item in timeline.tracks:
            if item.id == source_track.id:
                ordered.append(updated_source)
                ordered.extend(new_tracks)
            else:
                ordered.append(item)
        self._commit_tracks(tuple(ordered))

        inheritor_placement = DetachPlacement(
            clip_id=inheritor.id,
            track_id=inheritor_track_id,
            is_original_id_owner=True,
            moved_to_new_track=False,
        )
        if remaining_clip is not None:
            detached_placements = tuple(other_placements)
        else:
            # Rebuild in original element order, keeping each result's owner.
            by_clip_id = {
                placement.clip_id: placement
                for placement in (inheritor_placement, *other_placements)
            }
            detached_placements = tuple(
                by_clip_id[item.id] for item in detached_result.detached
            )

        return DetachTrackResult(
            remaining=(
                None if remaining_clip is None else inheritor_placement
            ),
            detached=detached_placements,
            new_track_ids=tuple(new_track_ids_used),
        )

    # -- internals ------------------------------------------------------

    def _locked_owner(self, clip_id: EntityId) -> tuple[Track, Clip]:
        """Resolve the owning Track and Clip, rejecting a locked Track."""

        timeline = self.timeline
        track = timeline.find_track_for_clip(clip_id)
        if track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Track is locked",
                entity_id=track.id,
                path=f"timelines.{timeline.id}.tracks.{track.id}",
            )
        return track, track.get_clip(clip_id)

    def _replace_item(self, track: Track, clip: Clip) -> None:
        self._replace_track(
            track,
            tuple(
                clip if item.id == clip.id else item for item in track.items
            ),
        )

    def _replace_track(
        self, track: Track, items: tuple[Clip, ...]
    ) -> None:
        updated = _copy_track(track, items)
        self._commit_tracks(
            tuple(
                updated if item.id == track.id else item
                for item in self.timeline.tracks
            )
        )

    def _commit_tracks(
        self,
        tracks: tuple[Track, ...],
        *,
        main_media_track_id: EntityId | None = None,
        clears_main_media_track: bool = False,
        main_caption_track_id: EntityId | None = None,
        clears_main_caption_track: bool = False,
    ) -> None:
        current = self.timeline
        candidate = Timeline(
            current.id,
            current.name,
            tracks,
            current.metadata,
            transitions=current.transitions,
        )
        if clears_main_media_track:
            self._project._replace_timeline_and_main_media_track(
                candidate,
                main_media_track_id,
            )
            return
        if clears_main_caption_track:
            self._project._replace_timeline_and_main_caption_track(
                candidate,
                main_caption_track_id,
            )
            return
        self._project._replace_timeline(candidate)


def _copy_clip_with(
    clip: Clip,
    *,
    timeline_range: TimeRange,
    elements: tuple[object, ...],
    time_map: ClipTimeMap | None,
) -> Clip:
    """Rebuild one Clip with a new range/elements and the same owned content."""

    return Clip(
        id=clip.id,
        name=clip.name,
        timeline_range=timeline_range,
        elements=elements,  # type: ignore[arg-type]
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=clip.effects,
        color=clip.color,
        lut=clip.lut,
        audio_fade=clip.audio_fade,
        time_map=time_map,
    )


def _conform_held_frame(source_time: Time, *, frame_rate: FrameRate) -> Time:
    """Resolve the exact source frame a freeze holds.

    The mapped instant is rounded half-up to the nearest source frame, so a
    freeze always names one real frame even when the Clip's speed makes the
    mapping land between two source frames. The caller re-checks the window.
    """

    position = source_time.to_fraction() * Fraction(
        frame_rate.numerator, frame_rate.denominator
    )
    earlier = position.numerator // position.denominator
    remainder = position.numerator % position.denominator
    frame_index = (
        earlier if remainder * 2 <= position.denominator else earlier + 1
    )
    return Time.frames(frame_index, frame_rate)


def _shift_clip(clip: Clip, delta: Time) -> Clip:
    return Clip(
        id=clip.id,
        name=clip.name,
        timeline_range=TimeRange(
            clip.timeline_range.start + delta,
            clip.timeline_range.duration,
        ),
        elements=clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=clip.effects,
        color=clip.color,
        lut=clip.lut,
        audio_fade=clip.audio_fade,
        time_map=clip.time_map,
    )


def _require_time(value: object, *, clip_id: EntityId, field: str) -> Time:
    if not isinstance(value, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            f"{field} must be a Time",
            entity_id=clip_id,
            details={field: repr(value)},
        )
    return value


def _require_delta(value: object, *, clip_id: EntityId) -> Time:
    return _require_time(value, clip_id=clip_id, field="delta")


def _copy_track(
    track: Track, items: tuple[Clip, ...]
) -> Track:
    return Track(
        track.id,
        track.name,
        track.kind,
        items,
        track.metadata,
        caption=track.caption,
        graphics=track.graphics,
        locked=track.locked,
        sync_locked=track.sync_locked,
        muted=track.muted,
        soloed=track.soloed,
        audio_level_db=track.audio_level_db,
    )


def _inherit_track(
    track_id: EntityId,
    name: str,
    kind: TrackKind,
    source_track: Track,
    items: tuple[Clip, ...],
) -> Track:
    """Build a new Media Track with output-equivalent control state (§29.5)."""

    return Track(
        track_id,
        name,
        kind,
        items,
        locked=False,
        sync_locked=source_track.sync_locked,
        muted=source_track.muted,
        soloed=source_track.soloed,
        audio_level_db=source_track.audio_level_db,
    )


def _unique_ids(
    values: Sequence[EntityId], *, field: str
) -> tuple[EntityId, ...]:
    try:
        resolved = tuple(validate_entity_id(value) for value in values)
    except TypeError as error:
        raise CoreError(
            ErrorCode.INVALID_TRACK,
            f"{field} must be a sequence of Entity IDs",
        ) from error
    if len(set(resolved)) != len(resolved):
        raise CoreError(
            ErrorCode.DUPLICATE_ID,
            f"{field} must be unique",
            details={field: sorted(resolved)},
        )
    return resolved
