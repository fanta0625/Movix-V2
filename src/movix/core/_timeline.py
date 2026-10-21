"""Target composite ``Track`` / ``Timeline`` graph (``OPEN-087``).

Owner: ``movix.core``. This module owns the Track/Timeline value objects that
consume :class:`~movix.core._clip.Clip`: a Track is classified by content
compatibility (Media / Subtitle) instead of by fixed Video/Audio routing, and
there is no ``av_clip_links`` member because linked A/V is one Clip with two
elements.

Status: **production graph.** ``movix.core`` exposes these names as the sole
product graph; ``TrackKind.VIDEO``/``AUDIO`` and ``av_clip_links`` are deleted
and the v0.8 reader/writer is the sole product format path.

Wiring chain (each step is a production consumer of the previous one):

1. ``_clip`` value objects;
2. ``_clip_codec`` clip documents;
3. **this module**: the graph that owns Clips and validates Track
   compatibility, clip overlap, and graph-wide Clip/Element identity;
4. ``_timeline_codec`` Track/Timeline documents;
5. ``Project`` assembly + semantic snapshot + product reader/writer.

Ordering, overlap and identity rules mirror the current ``models.Track`` /
``models.Timeline`` so the cutover is a substitution, not a semantic change:
Track items are stored sorted by ``(timeline_range.start, id)`` and overlapping
Clip containers are rejected; Element IDs are unique across the whole Timeline
and disjoint from Clip IDs, so ``get_element`` is unambiguous for filmstrip
identity, detach payloads and menu targets.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction

from ._audio_mix import validate_audio_level
from ._caption import CaptionCue, CaptionTrack
from ._graphics import GraphicsItem, GraphicsTrack
from ._clip import (
    Clip,
    ClipElement,
)
from ._transition import Transition
from .enums import TrackKind
from ._types import EntityId, JSONValue, Metadata
from ._validation import (
    metadata_snapshot,
    validate_entity_id,
    validate_metadata,
)
from .errors import CoreError, ErrorCode
from .time import Time

__all__ = (
    "Timeline",
    "Track",
)


def _require_bool(value: object, *, field_name: str, entity_id: EntityId) -> bool:
    if not isinstance(value, bool):
        raise CoreError(
            ErrorCode.INVALID_TRACK,
            f"{field_name} must be a boolean",
            entity_id=entity_id,
            path=field_name,
            details={"value": repr(value)},
        )
    return value


@dataclass(frozen=True, slots=True, init=False)
class Track:
    """A Media Track, a Caption Track or a Title/Graphics Track.

    Exactly one payload family belongs to a Track: a Media Track owns Clips, a
    Caption Track owns one ``CaptionTrack`` and a Title/Graphics Track owns one
    ``GraphicsTrack``. The three are distinct product objects and none of them
    is expressed as another (there is no Clip-as-title adapter).
    """

    id: EntityId
    name: str
    kind: TrackKind
    items: tuple[Clip, ...]
    caption: CaptionTrack | None
    graphics: GraphicsTrack | None
    locked: bool
    sync_locked: bool
    muted: bool
    soloed: bool
    audio_level_db: Fraction
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        kind: TrackKind,
        items: Sequence[Clip] = (),
        metadata: Metadata | None = None,
        *,
        caption: CaptionTrack | None = None,
        graphics: GraphicsTrack | None = None,
        locked: bool = False,
        sync_locked: bool = True,
        muted: bool = False,
        soloed: bool = False,
        audio_level_db: Fraction = Fraction(0),
    ) -> None:
        track_id = validate_entity_id(id)
        validate_audio_level(audio_level_db)
        if kind in (TrackKind.CAPTION, TrackKind.GRAPHICS) and (
            audio_level_db != 0
        ):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Caption and Title/Graphics Tracks cannot have an audio level",
                entity_id=track_id,
            )
        object.__setattr__(self, "audio_level_db", audio_level_db)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track name must be a string",
                entity_id=track_id,
                details={"name": repr(name)},
            )
        if not isinstance(kind, TrackKind):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track kind must be a TrackKind",
                entity_id=track_id,
                details={"kind": repr(kind)},
            )
        resolved_locked = _require_bool(locked, field_name="locked", entity_id=track_id)
        resolved_sync_locked = _require_bool(
            sync_locked,
            field_name="sync_locked",
            entity_id=track_id,
        )
        resolved_muted = _require_bool(muted, field_name="muted", entity_id=track_id)
        resolved_soloed = _require_bool(soloed, field_name="soloed", entity_id=track_id)
        if kind in (TrackKind.CAPTION, TrackKind.GRAPHICS) and (
            resolved_muted or resolved_soloed
        ):
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track mute and solo only apply to Media Tracks",
                entity_id=track_id,
                details={
                    "kind": kind.value,
                    "muted": resolved_muted,
                    "soloed": resolved_soloed,
                },
            )

        try:
            item_values = tuple(items)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Track items must be a sequence",
                entity_id=track_id,
            ) from error
        if kind is TrackKind.CAPTION:
            if not isinstance(caption, CaptionTrack):
                raise CoreError(
                    ErrorCode.INVALID_TRACK,
                    "A Caption Track must own a CaptionTrack payload",
                    entity_id=track_id,
                    details={"reason": "caption_payload_missing"},
                )
            if item_values:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Caption Tracks cannot contain Clips",
                    entity_id=track_id,
                    path=f"tracks.{track_id}.items",
                )
            if graphics is not None:
                raise CoreError(
                    ErrorCode.INVALID_TRACK,
                    "Only a Title/Graphics Track may own a GraphicsTrack "
                    "payload",
                    entity_id=track_id,
                    details={"kind": kind.value},
                )
        elif kind is TrackKind.GRAPHICS:
            if not isinstance(graphics, GraphicsTrack):
                raise CoreError(
                    ErrorCode.INVALID_TRACK,
                    "A Title/Graphics Track must own a GraphicsTrack payload",
                    entity_id=track_id,
                    details={"reason": "graphics_payload_missing"},
                )
            if item_values:
                raise CoreError(
                    ErrorCode.TRACK_TYPE_MISMATCH,
                    "Title/Graphics Tracks cannot contain Clips",
                    entity_id=track_id,
                    path=f"tracks.{track_id}.items",
                )
            if caption is not None:
                raise CoreError(
                    ErrorCode.INVALID_TRACK,
                    "Only a Caption Track may own a CaptionTrack payload",
                    entity_id=track_id,
                    details={"kind": kind.value},
                )
        elif caption is not None or graphics is not None:
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Only a Caption Track or a Title/Graphics Track may own a "
                "track payload",
                entity_id=track_id,
                details={"kind": kind.value},
            )

        clip_ids: set[EntityId] = set()
        element_ids: set[EntityId] = set()
        for index, item in enumerate(item_values):
            if not isinstance(item, Clip):
                raise CoreError(
                    ErrorCode.INVALID_TRACK,
                    "Track items must be Clip values",
                    entity_id=track_id,
                    path=f"tracks.{track_id}.items[{index}]",
                    details={"value_type": type(item).__name__},
                )
            if item.id in clip_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Clip IDs must be unique within a Track",
                    entity_id=item.id,
                    path=f"tracks.{track_id}.items.{item.id}",
                )
            clip_ids.add(item.id)
            for element in item.elements:
                if element.id in element_ids:
                    raise CoreError(
                        ErrorCode.DUPLICATE_ID,
                        "Element IDs must be unique within a Track",
                        entity_id=element.id,
                        path=f"tracks.{track_id}.items.{item.id}.elements.{element.id}",
                    )
                element_ids.add(element.id)

        sorted_items = tuple(
            sorted(
                item_values,
                key=lambda item: (item.timeline_range.start.to_fraction(), item.id),
            )
        )
        for previous, current in zip(sorted_items, sorted_items[1:]):
            if previous.timeline_range.overlaps(current.timeline_range):
                raise CoreError(
                    ErrorCode.CLIP_OVERLAP,
                    "Clips cannot overlap within a Track",
                    entity_id=current.id,
                    path=f"tracks.{track_id}.items.{current.id}",
                    details={"conflicting_clip_id": previous.id},
                )

        object.__setattr__(self, "id", track_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "items", sorted_items)
        object.__setattr__(self, "locked", resolved_locked)
        object.__setattr__(self, "sync_locked", resolved_sync_locked)
        object.__setattr__(self, "muted", resolved_muted)
        object.__setattr__(self, "soloed", resolved_soloed)
        object.__setattr__(self, "caption", caption)
        object.__setattr__(self, "graphics", graphics)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)

    @property
    def duration(self) -> Time:
        duration = Time.zero()
        for item in self.items:
            if item.timeline_range.end > duration:
                duration = item.timeline_range.end
        if self.caption is not None:
            for cue in self.caption.cues:
                if cue.end > duration:
                    duration = cue.end
        if self.graphics is not None:
            for item in self.graphics.objects:
                if item.timeline_range.end > duration:
                    duration = item.timeline_range.end
        return duration

    @property
    def caption_cues(self) -> tuple[CaptionCue, ...]:
        """Return the cue set of a Caption Track (empty for other Tracks)."""

        return () if self.caption is None else self.caption.cues

    @property
    def graphics_objects(self) -> tuple[GraphicsItem, ...]:
        """Return the object set of a Title/Graphics Track (else empty)."""

        return () if self.graphics is None else self.graphics.objects

    def get_graphics_object(self, object_id: EntityId) -> GraphicsItem:
        requested_id = validate_entity_id(object_id)
        if self.graphics is not None:
            for item in self.graphics.objects:
                if item.id == requested_id:
                    return item
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Graphics object was not found in this Track",
            entity_id=requested_id,
            path=f"tracks.{self.id}.graphics.objects.{requested_id}",
            details={"entity_type": "graphics_object"},
        )

    def get_caption_cue(self, cue_id: EntityId) -> CaptionCue:
        requested_id = validate_entity_id(cue_id)
        if self.caption is not None:
            for cue in self.caption.cues:
                if cue.id == requested_id:
                    return cue
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Caption cue was not found in this Track",
            entity_id=requested_id,
            path=f"tracks.{self.id}.caption.cues.{requested_id}",
            details={"entity_type": "caption_cue"},
        )

    def get_clip(self, clip_id: EntityId) -> Clip:
        requested_id = validate_entity_id(clip_id)
        for item in self.items:
            if item.id == requested_id:
                return item
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Clip was not found in this Track",
            entity_id=requested_id,
            path=f"tracks.{self.id}.items.{requested_id}",
            details={"entity_type": "clip"},
        )


@dataclass(frozen=True, slots=True, init=False)
class Timeline:
    """The single Timeline graph owning Tracks and, transitively, Clips."""

    id: EntityId
    name: str
    tracks: tuple[Track, ...]
    transitions: tuple[Transition, ...]
    _metadata: dict[str, JSONValue] = field(repr=False)

    def __init__(
        self,
        id: EntityId,
        name: str,
        tracks: Sequence[Track] = (),
        metadata: Metadata | None = None,
        *,
        transitions: Sequence[Transition] = (),
    ) -> None:
        timeline_id = validate_entity_id(id)
        if not isinstance(name, str):
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Timeline name must be a string",
                entity_id=timeline_id,
                details={"name": repr(name)},
            )
        try:
            track_values = tuple(tracks)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Timeline tracks must be a sequence",
                entity_id=timeline_id,
            ) from error

        track_ids: set[EntityId] = set()
        clip_ids: set[EntityId] = set()
        for index, track in enumerate(track_values):
            if not isinstance(track, Track):
                raise CoreError(
                    ErrorCode.INVALID_TIMELINE,
                    "Timeline tracks must contain Track values",
                    entity_id=timeline_id,
                    path=f"timelines.{timeline_id}.tracks[{index}]",
                    details={"value_type": type(track).__name__},
                )
            if track.id in track_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Track IDs must be unique within a Timeline",
                    entity_id=track.id,
                    path=f"timelines.{timeline_id}.tracks.{track.id}",
                )
            track_ids.add(track.id)
            for clip in track.items:
                if clip.id in clip_ids:
                    raise CoreError(
                        ErrorCode.DUPLICATE_ID,
                        "Clip IDs must be unique within a Timeline",
                        entity_id=clip.id,
                        path=f"timelines.{timeline_id}.clips.{clip.id}",
                    )
                clip_ids.add(clip.id)

        element_ids: set[EntityId] = set()
        for track in track_values:
            for clip in track.items:
                for element in clip.elements:
                    if element.id == clip.id or element.id in clip_ids:
                        raise CoreError(
                            ErrorCode.DUPLICATE_ID,
                            "Element ID must not collide with a Clip ID",
                            entity_id=element.id,
                            path=f"timelines.{timeline_id}.clips.{clip.id}",
                        )
                    if element.id in element_ids:
                        raise CoreError(
                            ErrorCode.DUPLICATE_ID,
                            "Element IDs must be unique within a Timeline",
                            entity_id=element.id,
                            path=f"timelines.{timeline_id}.clips.{clip.id}",
                        )
                    element_ids.add(element.id)

        caption_cue_ids: set[EntityId] = set()
        for track in track_values:
            if track.caption is None:
                continue
            for cue in track.caption.cues:
                if (
                    cue.id in clip_ids
                    or cue.id in element_ids
                    or cue.id in caption_cue_ids
                ):
                    raise CoreError(
                        ErrorCode.DUPLICATE_ID,
                        "Caption cue ID must be unique within a Timeline",
                        entity_id=cue.id,
                        path=f"timelines.{timeline_id}.caption_cues.{cue.id}",
                    )
                caption_cue_ids.add(cue.id)

        graphics_object_ids: set[EntityId] = set()
        for track in track_values:
            if track.graphics is None:
                continue
            for item in track.graphics.objects:
                if (
                    item.id in clip_ids
                    or item.id in element_ids
                    or item.id in caption_cue_ids
                    or item.id in graphics_object_ids
                ):
                    raise CoreError(
                        ErrorCode.DUPLICATE_ID,
                        "Graphics object ID must be unique within a Timeline",
                        entity_id=item.id,
                        path=(
                            f"timelines.{timeline_id}.graphics_objects.{item.id}"
                        ),
                    )
                graphics_object_ids.add(item.id)

        try:
            transition_values = tuple(transitions)
        except TypeError as error:
            raise CoreError(
                ErrorCode.INVALID_TIMELINE,
                "Timeline transitions must be a sequence",
                entity_id=timeline_id,
            ) from error
        transition_ids: set[EntityId] = set()
        for transition in transition_values:
            if not isinstance(transition, Transition):
                raise CoreError(
                    ErrorCode.INVALID_TIMELINE,
                    "Timeline transitions must contain Transition values",
                    entity_id=timeline_id,
                    path=f"timelines.{timeline_id}.transitions",
                    details={"value_type": type(transition).__name__},
                )
            if transition.id in transition_ids:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Transition IDs must be unique within a Timeline",
                    entity_id=transition.id,
                    path=f"timelines.{timeline_id}.transitions.{transition.id}",
                )
            transition_ids.add(transition.id)

        object.__setattr__(self, "id", timeline_id)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "tracks", track_values)
        object.__setattr__(self, "transitions", transition_values)
        object.__setattr__(self, "_metadata", validate_metadata(metadata))

    @property
    def metadata(self) -> Metadata:
        return metadata_snapshot(self._metadata)

    @property
    def duration(self) -> Time:
        duration = Time.zero()
        for track in self.tracks:
            track_duration = track.duration
            if track_duration > duration:
                duration = track_duration
        return duration

    @property
    def clips(self) -> tuple[Clip, ...]:
        return tuple(
            clip for track in self.tracks for clip in track.items
        )

    @property
    def caption_tracks(self) -> tuple[Track, ...]:
        """Return every Caption Track in Timeline order."""

        return tuple(track for track in self.tracks if track.caption is not None)

    @property
    def graphics_tracks(self) -> tuple[Track, ...]:
        """Return every Title/Graphics Track in Timeline order.

        Timeline order is the visible stacking order, so this tuple is also the
        Program graphics stacking order (first entry painted first).
        """

        return tuple(
            track for track in self.tracks if track.graphics is not None
        )

    def get_track(self, track_id: EntityId) -> Track:
        requested_id = validate_entity_id(track_id)
        for track in self.tracks:
            if track.id == requested_id:
                return track
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline Track was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.tracks.{requested_id}",
            details={"entity_type": "track"},
        )

    def get_clip(self, clip_id: EntityId) -> Clip:
        requested_id = validate_entity_id(clip_id)
        for clip in self.clips:
            if clip.id == requested_id:
                return clip
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline Clip was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.clips.{requested_id}",
            details={"entity_type": "clip"},
        )

    def get_element(self, element_id: EntityId) -> ClipElement:
        requested_id = validate_entity_id(element_id)
        for clip in self.clips:
            if clip.has_element(requested_id):
                return clip.element(requested_id)
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline Clip element was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.elements.{requested_id}",
            details={"entity_type": "clip_element"},
        )

    def get_caption_cue(self, cue_id: EntityId) -> CaptionCue:
        requested_id = validate_entity_id(cue_id)
        for track in self.caption_tracks:
            for cue in track.caption_cues:
                if cue.id == requested_id:
                    return cue
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline caption cue was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.caption_cues.{requested_id}",
            details={"entity_type": "caption_cue"},
        )

    def find_track_for_caption_cue(self, cue_id: EntityId) -> Track:
        requested_id = validate_entity_id(cue_id)
        for track in self.caption_tracks:
            for cue in track.caption_cues:
                if cue.id == requested_id:
                    return track
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Caption cue owner Track was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.caption_cues.{requested_id}",
            details={"entity_type": "caption_cue"},
        )

    def get_graphics_object(self, object_id: EntityId) -> GraphicsItem:
        requested_id = validate_entity_id(object_id)
        for track in self.graphics_tracks:
            for item in track.graphics_objects:
                if item.id == requested_id:
                    return item
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline graphics object was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.graphics_objects.{requested_id}",
            details={"entity_type": "graphics_object"},
        )

    def find_track_for_graphics_object(self, object_id: EntityId) -> Track:
        requested_id = validate_entity_id(object_id)
        for track in self.graphics_tracks:
            for item in track.graphics_objects:
                if item.id == requested_id:
                    return track
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Graphics object owner Track was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.graphics_objects.{requested_id}",
            details={"entity_type": "graphics_object"},
        )

    def find_track_for_clip(self, clip_id: EntityId) -> Track:
        requested_id = validate_entity_id(clip_id)
        for track in self.tracks:
            for clip in track.items:
                if clip.id == requested_id:
                    return track
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Clip owner Track was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.clips.{requested_id}",
            details={"entity_type": "clip"},
        )

    def get_transition(self, transition_id: EntityId) -> Transition:
        requested_id = validate_entity_id(transition_id)
        for transition in self.transitions:
            if transition.id == requested_id:
                return transition
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Timeline transition was not found",
            entity_id=requested_id,
            path=f"timelines.{self.id}.transitions.{requested_id}",
            details={"entity_type": "transition"},
        )

    def find_transition_for_cut(
        self,
        *,
        track_id: EntityId,
        left_clip_id: EntityId,
        right_clip_id: EntityId,
    ) -> Transition | None:
        for transition in self.transitions:
            if (
                transition.track_id == track_id
                and transition.left_clip_id == left_clip_id
                and transition.right_clip_id == right_clip_id
            ):
                return transition
        return None

    def find_transition_for_fade(
        self,
        *,
        clip_id: EntityId,
        fade_from_start: bool,
    ) -> Transition | None:
        for transition in self.transitions:
            if (
                transition.left_clip_id == clip_id
                and transition.is_two_clip is False
                and transition.fade_edge_start is fade_from_start
            ):
                return transition
        return None

    def validate_main_caption_track_id(self, track_id: EntityId | None) -> None:
        """Validate Sequence.main_caption_track_id against this graph.

        ``None`` is always legal (no caption track, or the user explicitly
        chose not to show/deliver captions). A non-None value must name an
        existing Caption Track; an unknown id or a Media Track is rejected and
        is never silently cleared or replaced by the first caption track.
        """

        if track_id is None:
            return
        requested_id = validate_entity_id(track_id)
        track = self.get_track(requested_id)
        if track.caption is None:
            raise CoreError(
                ErrorCode.TRACK_TYPE_MISMATCH,
                "Sequence main caption Track must be a Caption Track",
                entity_id=requested_id,
                path="sequence.main_caption_track_id",
                details={"track_kind": track.kind.value},
            )

    def validate_main_media_track_id(self, track_id: EntityId | None) -> None:
        """Validate ``Sequence.main_media_track_id`` against this graph.

        ``None`` is always legal (new/empty/subtitle-only projects). A non-None
        value must name an existing ``MEDIA`` Track; an unknown id or a
        Subtitle Track is rejected and is never silently cleared or replaced by
        the first Track.
        """

        if track_id is None:
            return
        requested_id = validate_entity_id(track_id)
        track = self.get_track(requested_id)
        if track.kind is not TrackKind.MEDIA:
            raise CoreError(
                ErrorCode.INVALID_TRACK,
                "Sequence main media Track must be a Media Track",
                entity_id=requested_id,
                path="sequence.main_media_track_id",
                details={"track_kind": track.kind.value},
            )
