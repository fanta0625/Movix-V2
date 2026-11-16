"""Formal composite editing operations (``OPEN-087``).

Owner: ``movix.editing``. These are the target-model operations that the future
product one-history-entry transactions will dispatch to. An operation turns an
intent (already resolved by ``movix.app``: placement components, target Track,
record time, element selection, identity pool) into exactly one
``ProjectMutationTransaction`` whose single ``TimelineChange`` records
the exact before/after graph. ``prepare_composite_execute`` / ``undo`` / ``redo``
in :mod:`movix.editing._project_history_engine` then produce one history entry,
one revision advance and exact replay.

Identity policy: the app identity owner supplies ``clip_id`` and every
``Element.id`` (``PlacementComponent.element_id``). This module never derives an
identity from a ``stream_id`` and never invents one; ``assemble_clip`` only
validates uniqueness. That is what makes retry, Undo and Redo replay the same
values.

Nothing here mutates the input Project; a rejected candidate returns a
``ProjectEditResult`` from the history engine and leaves the caller untouched.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from uuid import uuid4

from movix.core import (
    AnimatableParameter,
    AnimationStickerObject,
    GraphicObject,
    GraphicsFade,
    GraphicsItem,
    GraphicsTextAnimation,
    GraphicsTrack,
    LowerThirdObject,
    TitleObject,
    Asset,
    CaptionCue,
    CaptionFont,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    AudioElement,
    AudioElementEffects,
    AudioElementMix,
    AudioLimiter,
    BlurEffectParams,
    ChromaKeyEffectParams,
    Clip,
    ClipAnimation,
    ClipAudioFade,
    ClipBlendMode,
    ClipColorAdjustments,
    ClipCreativeLut,
    ClipCompositing,
    ClipEffect,
    ClipTransform,
    CoreError,
    CropEffectParams,
    EffectMask,
    EffectParams,
    Keyframe,
    KeyframeInterpolation,
    ParameterTrack,
    PositionKeyframe,
    PositionValue,
    ScalarKeyframe,
    SharpenEffectParams,
    EntityId,
    ErrorCode,
    MarkerColor,
    ProgramSettings,
    SequenceCoverFrame,
    SequenceMarker,
    Time,
    TimeRange,
    Timeline,
    Track,
    TrackKind,
    Transition,
    VideoColorInterpretation,
    validate_timeline_transitions,
)
from movix.core._project import Project
from movix.core._placement import PlacementComponent

from ._operations import (
    SplitIdentity,
    append_clip,
    detach_clip,
    insert_clip,
    overwrite_clip,
    paste_clips,
    place_clip,
)
from ._project_history import (
    AnimationResourceCollectionChange,
    AssetCollectionChange,
    MediaOrganizationChange,
    SequenceChange,
    TimelineChange,
    ProjectChangeSet,
    ProjectMutationTransaction,
)
from .project_history import ProjectMutationOrigin


def _require_animatable_parameter(value: object) -> AnimatableParameter:
    if not isinstance(value, AnimatableParameter):
        raise TypeError("parameter must be a closed AnimatableParameter")
    return value


def _require_keyframe(value: object) -> Keyframe:
    if not isinstance(value, (ScalarKeyframe, PositionKeyframe)):
        raise TypeError("keyframe must be a ScalarKeyframe or PositionKeyframe")
    return value


def _require_keyframe_parameter(
    parameter: AnimatableParameter,
    keyframe: Keyframe,
) -> None:
    expected = (
        PositionKeyframe
        if parameter is AnimatableParameter.POSITION
        else ScalarKeyframe
    )
    if not isinstance(keyframe, expected):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "keyframe value type does not match the parameter",
            entity_id=getattr(keyframe, "id", None),
            path="compositing.animation",
            details={"reason": "invalid_clip_keyframe"},
        )


def _require_keyframe_value(
    parameter: AnimatableParameter,
    value: object,
) -> None:
    if parameter is AnimatableParameter.POSITION:
        if not isinstance(value, PositionValue):
            raise CoreError(
                ErrorCode.INVALID_CLIP,
                "position keyframe value must be a PositionValue",
                path="compositing.animation.position",
                details={"reason": "invalid_clip_keyframe"},
            )
        return
    if isinstance(value, bool) or not isinstance(value, Fraction):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "scalar keyframe value must be an exact Fraction",
            path="compositing.animation",
            details={"reason": "invalid_clip_keyframe"},
        )

__all__ = (
    "AddCaptionTrackEdit",
    "AddGraphicsTrackEdit",
    "DuplicateGraphicsObjectEdit",
    "InsertGraphicsObjectsEdit",
    "MoveGraphicsObjectEdit",
    "RemoveGraphicsObjectsEdit",
    "SetGraphicsFadeEdit",
    "SetGraphicsObjectEdit",
    "SetGraphicsTextAnimationEdit",
    "SplitGraphicsObjectEdit",
    "TrimGraphicsObjectEndEdit",
    "TrimGraphicsObjectStartEdit",
    "AddClipEffectEdit",
    "AddClipKeyframeEdit",
    "AddTimelineTransitionEdit",
    "MoveClipKeyframeEdit",
    "RemoveClipEffectEdit",
    "RemoveClipEffectMaskEdit",
    "RemoveClipKeyframeEdit",
    "RemoveTimelineTransitionEdit",
    "ResetClipCompositingEdit",
    "SetClipEffectEnabledEdit",
    "SetClipEffectMaskEdit",
    "SetClipEffectParamsEdit",
    "SetClipEffectRangeEdit",
    "SetClipKeyframeInterpolationEdit",
    "MoveClipEffectEdit",
    "UpdateClipKeyframeEdit",
    "UpdateTimelineTransitionEdit",
    "AddSequenceMarkerEdit",
    "AddTrackEdit",
    "AppendClipsEdit",
    "DeleteClipEdit",
    "DeleteSequenceMarkerEdit",
    "DetachClipEdit",
    "GraphEditOperation",
    "InsertCaptionCuesEdit",
    "InsertClipsEdit",
    "MergeCaptionCuesEdit",
    "MoveClipEdit",
    "MoveClipsEdit",
    "OverwriteClipsEdit",
    "PasteClipPlacement",
    "PasteClipsEdit",
    "build_paste_candidate",
    "PlaceClipsEdit",
    "MoveSequenceMarkerEdit",
    "RecolorSequenceMarkerEdit",
    "RenameSequenceMarkerEdit",
    "RenameTrackEdit",
    "RemoveCaptionCuesEdit",
    "RemoveCaptionTrackEdit",
    "RemoveTrackEdit",
    "ReorderTrackEdit",
    "ReplaceCaptionFontEdit",
    "SetCaptionCueEdit",
    "SetCaptionLanguageEdit",
    "SetCaptionStyleEdit",
    "SetMainCaptionTrackEdit",
    "SplitCaptionCueEdit",
    "ReplaceProgramSettingsEdit",
    "SetClipBlendModeEdit",
    "SetClipAudioFadeEdit",
    "SetClipSpeedEdit",
    "CreateFreezeFrameEdit",
    "SetClipMirrorEdit",
    "SetClipColorEdit",
    "SetClipLutEdit",
    "SetClipOpacityEdit",
    "SetVideoColorInterpretationEdit",
    "SetSequenceCoverFrameEdit",
    "RemoveVideoColorInterpretationEdit",
    "SetAudioElementEffectsEdit",
    "SetAudioElementMixEdit",
    "SetProgramAudioLimiterEdit",
    "SetTrackAudioLevelEdit",
    "SetClipTransformEdit",
    "SetElementMuteEdit",
    "SetMainMediaTrackEdit",
    "SetTrackLockEdit",
    "SetTrackMuteEdit",
    "SetTrackSoloEdit",
    "SetTrackSyncLockEdit",
    "SlideClipEdit",
    "RippleTrimClipStartEdit",
    "RippleTrimClipEndEdit",
    "RollTrimEdit",
    "SlipClipEdit",
    "SplitClipEdit",
    "TrimClipEndEdit",
    "TrimClipStartEdit",
    "build_transaction",
    "build_transaction_for_operations",
)


def _require_entity_id(value: object, *, field_name: str) -> EntityId:
    if not isinstance(value, str):
        raise TypeError(f"{field_name} must be a string EntityId")
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty")
    return value


def _require_track_ids(
    value: object,
    *,
    field_name: str = "track_ids",
) -> tuple[EntityId, ...]:
    if not isinstance(value, tuple):
        raise TypeError(f"{field_name} must be a tuple")
    resolved: list[EntityId] = []
    for item in value:
        resolved.append(_require_entity_id(item, field_name=field_name))
    if len(set(resolved)) != len(resolved):
        raise ValueError(f"{field_name} must not repeat an id")
    return tuple(resolved)


def _require_caption_payload(track: Track) -> CaptionTrack:
    if track.caption is None:
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Caption edit requires a Caption Track",
            entity_id=track.id,
            details={"track_kind": track.kind.value},
        )
    return track.caption


def _require_caption_cues(value: object) -> tuple[CaptionCue, ...]:
    if not isinstance(value, tuple):
        raise TypeError("cues must be a tuple")
    if any(not isinstance(cue, CaptionCue) for cue in value):
        raise TypeError("cues must contain CaptionCue values")
    ids = [cue.id for cue in value]
    if len(set(ids)) != len(ids):
        raise ValueError("cue ids must be unique")
    return value


def _require_time(value: object, *, field_name: str) -> Time:
    if not isinstance(value, Time):
        raise TypeError(f"{field_name} must be a Time")
    return value


def _components(
    components: Sequence[PlacementComponent],
) -> tuple[PlacementComponent, ...]:
    values = tuple(components)
    if not values:
        raise ValueError("components must be non-empty")
    if any(not isinstance(item, PlacementComponent) for item in values):
        raise TypeError("components must contain PlacementComponent values")
    return values


@dataclass(frozen=True, slots=True)
class AppendClipsEdit:
    """Append one composite Clip at the Timeline content end."""

    components: tuple[PlacementComponent, ...]
    clip_id: EntityId
    name: str
    track_id: EntityId
    primary_element_id: EntityId | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "components", _components(self.components))
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if self.primary_element_id is not None:
            object.__setattr__(
                self,
                "primary_element_id",
                _require_entity_id(
                    self.primary_element_id, field_name="primary_element_id"
                ),
            )


@dataclass(frozen=True, slots=True)
class PlaceClipsEdit:
    """Place one composite Clip at an explicit time (Add semantics)."""

    components: tuple[PlacementComponent, ...]
    clip_id: EntityId
    name: str
    track_id: EntityId
    at: Time
    primary_element_id: EntityId | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "components", _components(self.components))
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(self, "at", _require_time(self.at, field_name="at"))
        if self.primary_element_id is not None:
            object.__setattr__(
                self,
                "primary_element_id",
                _require_entity_id(
                    self.primary_element_id, field_name="primary_element_id"
                ),
            )


@dataclass(frozen=True, slots=True)
class InsertClipsEdit:
    """Insert one composite Clip and displace downstream participating content."""

    components: tuple[PlacementComponent, ...]
    clip_id: EntityId
    name: str
    track_id: EntityId
    at: Time
    shift_track_ids: tuple[EntityId, ...] | None = None
    primary_element_id: EntityId | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "components", _components(self.components))
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(self, "at", _require_time(self.at, field_name="at"))
        if self.shift_track_ids is not None:
            shift = tuple(
                _require_entity_id(value, field_name="shift_track_ids[]")
                for value in self.shift_track_ids
            )
            if len(set(shift)) != len(shift):
                raise ValueError("shift_track_ids must not repeat a Track ID")
            object.__setattr__(self, "shift_track_ids", shift)
        if self.primary_element_id is not None:
            object.__setattr__(
                self,
                "primary_element_id",
                _require_entity_id(
                    self.primary_element_id, field_name="primary_element_id"
                ),
            )


@dataclass(frozen=True, slots=True)
class OverwriteClipsEdit:
    """Overwrite intersecting target content with one composite Clip."""

    components: tuple[PlacementComponent, ...]
    clip_id: EntityId
    name: str
    track_id: EntityId
    at: Time
    split_identities: tuple[SplitIdentity, ...] = ()
    primary_element_id: EntityId | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "components", _components(self.components))
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(self, "at", _require_time(self.at, field_name="at"))
        identities = tuple(self.split_identities)
        if any(not isinstance(item, SplitIdentity) for item in identities):
            raise TypeError(
                "split_identities must contain SplitIdentity values"
            )
        object.__setattr__(self, "split_identities", identities)
        if self.primary_element_id is not None:
            object.__setattr__(
                self,
                "primary_element_id",
                _require_entity_id(
                    self.primary_element_id, field_name="primary_element_id"
                ),
            )


@dataclass(frozen=True, slots=True)
class DetachClipEdit:
    """Detach one or all Elements of a Clip into their own Clips and Tracks."""

    clip_id: EntityId
    element_ids: tuple[EntityId, ...] | None
    new_clip_ids: tuple[EntityId, ...]
    new_track_ids: tuple[EntityId, ...]
    new_track_names: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        if self.element_ids is not None:
            elements = tuple(
                _require_entity_id(value, field_name="element_ids[]")
                for value in self.element_ids
            )
            if not elements:
                raise ValueError("element_ids must be non-empty when provided")
            if len(set(elements)) != len(elements):
                raise ValueError("element_ids must not repeat an Element ID")
            object.__setattr__(self, "element_ids", elements)
        new_clips = tuple(
            _require_entity_id(value, field_name="new_clip_ids[]")
            for value in self.new_clip_ids
        )
        if not new_clips:
            raise ValueError("new_clip_ids must be non-empty")
        if len(set(new_clips)) != len(new_clips):
            raise ValueError("new_clip_ids must not repeat a Clip ID")
        new_tracks = tuple(
            _require_entity_id(value, field_name="new_track_ids[]")
            for value in self.new_track_ids
        )
        if not new_tracks:
            raise ValueError("new_track_ids must be non-empty")
        if len(set(new_tracks)) != len(new_tracks):
            raise ValueError("new_track_ids must not repeat a Track ID")
        object.__setattr__(self, "new_clip_ids", new_clips)
        object.__setattr__(self, "new_track_ids", new_tracks)
        if self.new_track_names is not None:
            names = tuple(self.new_track_names)
            if any(not isinstance(name, str) for name in names):
                raise TypeError("new_track_names must contain strings")
            object.__setattr__(self, "new_track_names", names)


@dataclass(frozen=True, slots=True)
class PasteClipPlacement:
    """One already-built Clip copy and the Track it is pasted onto.

    ``clip`` is a complete content copy (new Clip/Element/effect/keyframe
    identities, exact source mapping and Clip-owned content) produced by Core
    ``copy_clip``, carrying its final Timeline start. ``track_id`` is the
    Track the copy lands on (the explicit Paste target, or the source Track
    for Duplicate), revalidated at paste time.
    """

    track_id: EntityId
    clip: Clip

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.clip, Clip):
            raise TypeError("clip must be a Clip")


@dataclass(frozen=True, slots=True)
class PasteClipsEdit:
    """Place copied Clips and their copied transitions as one atomic candidate.

    Every placement carries the final Clip value the app identity owner built
    from the captured snapshot, so this operation never re-derives content and
    never invents identity. A single rejected Track or Clip rejects the whole
    group; nothing is displaced, trimmed or overwritten. Copied Timeline
    transitions travel inside the same operation so the clips and the
    transitions they bind are committed by one transaction and one history
    entry.
    """

    placements: tuple[PasteClipPlacement, ...]
    transitions: tuple[Transition, ...] = ()

    def __post_init__(self) -> None:
        values = tuple(self.placements)
        if not values:
            raise ValueError("placements must be non-empty")
        if any(not isinstance(item, PasteClipPlacement) for item in values):
            raise TypeError("placements must contain PasteClipPlacement values")
        clip_ids = [item.clip.id for item in values]
        if len(set(clip_ids)) != len(clip_ids):
            raise ValueError("paste placements must not repeat a Clip ID")
        object.__setattr__(self, "placements", values)
        copied = tuple(self.transitions)
        if any(not isinstance(item, Transition) for item in copied):
            raise TypeError("transitions must contain Transition values")
        transition_ids = [item.id for item in copied]
        if len(set(transition_ids)) != len(transition_ids):
            raise ValueError("paste transitions must not repeat a Transition ID")
        object.__setattr__(self, "transitions", copied)


@dataclass(frozen=True, slots=True)
class MoveClipEdit:
    """Move one composite Clip to an absolute time and a compatible Track."""

    clip_id: EntityId
    target_track_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self,
            "target_track_id",
            _require_entity_id(
                self.target_track_id, field_name="target_track_id"
            ),
        )
        object.__setattr__(self, "at", _require_time(self.at, field_name="at"))


@dataclass(frozen=True, slots=True)
class MoveClipsEdit:
    """Move a batch of composite Clips to one overlap-free final layout."""

    moves: tuple[MoveClipEdit, ...]

    def __post_init__(self) -> None:
        values = tuple(self.moves)
        if not values:
            raise ValueError("moves must be non-empty")
        if any(not isinstance(move, MoveClipEdit) for move in values):
            raise TypeError("moves must contain MoveClipEdit values")
        object.__setattr__(self, "moves", values)


@dataclass(frozen=True, slots=True)
class TrimClipStartEdit:
    clip_id: EntityId
    new_start: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self, "new_start", _require_time(self.new_start, field_name="new_start")
        )


@dataclass(frozen=True, slots=True)
class TrimClipEndEdit:
    clip_id: EntityId
    new_end: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self, "new_end", _require_time(self.new_end, field_name="new_end")
        )


@dataclass(frozen=True, slots=True)
class SlipClipEdit:
    """Shift every media Element's source window without moving the Clip."""

    clip_id: EntityId
    delta: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(self, "delta", _require_time(self.delta, field_name="delta"))


@dataclass(frozen=True, slots=True)
class SlideClipEdit:
    """Move a Clip and compensate with its same-Track neighbours."""

    clip_id: EntityId
    delta: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(self, "delta", _require_time(self.delta, field_name="delta"))


@dataclass(frozen=True, slots=True)
class RippleTrimClipStartEdit:
    """Trim one composite Clip head and shift downstream content."""

    clip_id: EntityId
    new_start: Time
    shift_track_ids: tuple[EntityId, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self,
            "new_start",
            _require_time(self.new_start, field_name="new_start"),
        )
        if self.shift_track_ids is not None:
            ids = tuple(
                _require_entity_id(value, field_name="shift_track_ids[]")
                for value in self.shift_track_ids
            )
            object.__setattr__(self, "shift_track_ids", ids)


@dataclass(frozen=True, slots=True)
class RippleTrimClipEndEdit:
    """Trim one composite Clip tail and shift downstream content."""

    clip_id: EntityId
    new_end: Time
    shift_track_ids: tuple[EntityId, ...] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self,
            "new_end",
            _require_time(self.new_end, field_name="new_end"),
        )
        if self.shift_track_ids is not None:
            ids = tuple(
                _require_entity_id(value, field_name="shift_track_ids[]")
                for value in self.shift_track_ids
            )
            object.__setattr__(self, "shift_track_ids", ids)


@dataclass(frozen=True, slots=True)
class RollTrimEdit:
    """Move the seam shared by two adjacent composite Clips (``delta`` on left end)."""

    clip_id: EntityId
    delta: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(self, "delta", _require_time(self.delta, field_name="delta"))


@dataclass(frozen=True, slots=True)
class SplitClipEdit:
    """Split one composite Clip at an internal instant into two Clips."""

    clip_id: EntityId
    at: Time
    new_clip_id: EntityId
    new_element_ids: tuple[EntityId, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(self, "at", _require_time(self.at, field_name="at"))
        object.__setattr__(
            self,
            "new_clip_id",
            _require_entity_id(self.new_clip_id, field_name="new_clip_id"),
        )
        ids = tuple(
            _require_entity_id(value, field_name="new_element_ids[]")
            for value in self.new_element_ids
        )
        if len(set(ids)) != len(ids):
            raise ValueError("new_element_ids must not repeat an Element ID")
        object.__setattr__(self, "new_element_ids", ids)


@dataclass(frozen=True, slots=True)
class SetClipSpeedEdit:
    """Set one Clip's positive constant speed (Timeline ``TE-UC-001``).

    ``speed`` is an exact ``Fraction``: the Core value object owns the supported
    range, so an out-of-range or inexact value is refused instead of clamped.
    ``1`` restores the identity mapping, and because a speed change never
    rewrites the source window, the 1x round trip is exact.
    """

    clip_id: EntityId
    speed: Fraction

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        if not isinstance(self.speed, Fraction) or isinstance(self.speed, bool):
            raise ValueError("speed must be an exact Fraction")


@dataclass(frozen=True, slots=True)
class CreateFreezeFrameEdit:
    """Insert one freeze-frame Clip at a program instant (``TE-UC-002``).

    The read-only ``duration`` is the requested freeze length; the editor
    refuses a duration that is not a whole number of edit frames. Identity is
    supplied by the app identity owner exactly like Split/Detach: ``new_clip_id``
    and ``new_element_id`` name the freeze result, ``right_clip_id`` and
    ``new_right_element_ids`` name the residue of the split source Clip.
    """

    clip_id: EntityId
    at: Time
    duration: Time
    new_clip_id: EntityId
    new_element_id: EntityId
    right_clip_id: EntityId
    new_right_element_ids: tuple[EntityId, ...] = ()

    def __post_init__(self) -> None:
        for value, field_name in (
            (self.clip_id, "clip_id"),
            (self.new_clip_id, "new_clip_id"),
            (self.new_element_id, "new_element_id"),
            (self.right_clip_id, "right_clip_id"),
        ):
            object.__setattr__(
                self, field_name, _require_entity_id(value, field_name=field_name)
            )
        object.__setattr__(self, "at", _require_time(self.at, field_name="at"))
        object.__setattr__(
            self,
            "duration",
            _require_time(self.duration, field_name="duration"),
        )
        ids = tuple(
            _require_entity_id(value, field_name="new_right_element_ids[]")
            for value in self.new_right_element_ids
        )
        if len(set(ids)) != len(ids):
            raise ValueError("new_right_element_ids must not repeat an Element ID")
        object.__setattr__(self, "new_right_element_ids", ids)


@dataclass(frozen=True, slots=True)
class DeleteClipEdit:
    clip_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )


@dataclass(frozen=True, slots=True)
class RenameTrackEdit:
    track_id: EntityId
    name: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")


@dataclass(frozen=True, slots=True)
class ReorderTrackEdit:
    track_id: EntityId
    to_index: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if isinstance(self.to_index, bool) or not isinstance(self.to_index, int):
            raise TypeError("to_index must be a non-bool integer")


@dataclass(frozen=True, slots=True)
class SetTrackLockEdit:
    track_id: EntityId
    locked: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.locked, bool):
            raise TypeError("locked must be a bool")


@dataclass(frozen=True, slots=True)
class SetTrackSyncLockEdit:
    track_id: EntityId
    sync_locked: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.sync_locked, bool):
            raise TypeError("sync_locked must be a bool")


@dataclass(frozen=True, slots=True)
class SetTrackMuteEdit:
    track_id: EntityId
    muted: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.muted, bool):
            raise TypeError("muted must be a bool")


@dataclass(frozen=True, slots=True)
class SetTrackSoloEdit:
    track_id: EntityId
    soloed: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.soloed, bool):
            raise TypeError("soloed must be a bool")


@dataclass(frozen=True, slots=True)
class SetElementMuteEdit:
    clip_id: EntityId
    element_id: EntityId
    muted: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        object.__setattr__(
            self,
            "element_id",
            _require_entity_id(self.element_id, field_name="element_id"),
        )
        if not isinstance(self.muted, bool):
            raise TypeError("muted must be a bool")


@dataclass(frozen=True, slots=True)
class SetAudioElementMixEdit:
    """Set one explicit Element; a request can batch several atomically."""

    clip_id: EntityId
    element_id: EntityId
    mix: AudioElementMix

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.element_id, field_name="element_id")
        if not isinstance(self.mix, AudioElementMix):
            raise TypeError("mix must be an AudioElementMix")


@dataclass(frozen=True, slots=True)
class SetAudioElementEffectsEdit:
    """Replace one Audio Element's fixed insert chain.

    Only the chain is written: the Element's level and explicit source channels
    are read from the accepted Project and carried through unchanged, so a chain
    submit can never overwrite a pending or concurrent level intent. ``None``
    removes both stages; a stage value keeps its own bypass flag.
    """

    clip_id: EntityId
    element_id: EntityId
    effects: AudioElementEffects | None

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.element_id, field_name="element_id")
        if self.effects is not None and not isinstance(
            self.effects, AudioElementEffects
        ):
            raise TypeError("effects must be AudioElementEffects or None")


@dataclass(frozen=True, slots=True)
class SetProgramAudioLimiterEdit:
    """Replace the Sequence-owned Program peak limiter.

    Edit rate, canvas and color intent are preserved: only the limiter value is
    written, so a limiter submit never rewrites another Program setting.
    ``AudioLimiter(enabled=False)`` is the documented unprocessed Program and is
    the value a "Reset" restores.
    """

    limiter: AudioLimiter

    def __post_init__(self) -> None:
        if not isinstance(self.limiter, AudioLimiter):
            raise TypeError("limiter must be an AudioLimiter")


@dataclass(frozen=True, slots=True)
class SetTrackAudioLevelEdit:
    """Set one Media Track level on the unified Project history."""

    track_id: EntityId
    level_db: Fraction

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        AudioElementMix(self.level_db)


@dataclass(frozen=True, slots=True)
class SetClipAudioFadeEdit:
    """Replace one Clip's head/tail audio fade (Audio Contract).

    The fade is Clip-owned: it envelops every Audio Element of the Clip over the
    Clip's visible program range. ``None`` disables both sides; a value with
    both sides zero is refused by :class:`ClipAudioFade` so there is exactly one
    representation of "no fade". The commit-time budget rule (``fade_in +
    fade_out`` no longer than the visible Clip duration) is enforced by the
    editor before any candidate is published, so an over-long or overlapping
    value is refused instead of being silently shortened.
    """

    clip_id: EntityId
    audio_fade: ClipAudioFade | None

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        if self.audio_fade is not None and not isinstance(
            self.audio_fade, ClipAudioFade
        ):
            raise TypeError("audio_fade must be a ClipAudioFade or None")


@dataclass(frozen=True, slots=True)
class SetClipTransformEdit:
    """Replace one video Clip's whole persistent :class:`ClipTransform`.

    The target Clip is explicit: the request's ``expected.sequence_id`` plus
    this ``clip_id``; a UI selection is never used in its place. Only a Clip
    carrying a video element is a legal target. The Core value object already
    rejects non-exact or out-of-range fields, so an illegal draft never reaches
    the engine (Contract §5).
    """

    clip_id: EntityId
    transform: ClipTransform

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("transform must be a ClipTransform")


@dataclass(frozen=True, slots=True)
class SetClipMirrorEdit:
    """Replace one video Clip's persistent horizontal mirror flag.

    The flag is part of the Clip-owned :class:`ClipTransform`, but it has its own
    operation so a mirror toggle can never silently rewrite position, scale,
    rotation, animation, opacity or blend mode. ``True`` mirrors the
    display-oriented picture about the source display rectangle center before
    the user scale and rotation; toggling it back restores the exact picture.
    An unchanged value is a no-op in the shared history engine, and a locked
    Track or a Clip without a video Element is rejected with no side effects.
    """

    clip_id: EntityId
    mirror_horizontal: bool

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        if not isinstance(self.mirror_horizontal, bool):
            raise TypeError("mirror_horizontal must be a bool")


@dataclass(frozen=True, slots=True)
class SetClipOpacityEdit:
    """Replace one video Clip's Clip Opacity (Contract §5).

    Opacity is the single Clip-owned transparency value; blend mode has its own
    explicit operation (:class:`SetClipBlendModeEdit`) so changing opacity can
    never silently reset a non-Normal blend mode. The exact opacity must stay in
    ``[0, 1]``; illegal drafts raise here, so the engine is never handed a
    value it must reject with side effects.
    """

    clip_id: EntityId
    opacity: Fraction

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        if isinstance(self.opacity, bool) or not isinstance(self.opacity, Fraction):
            raise TypeError("opacity must be an exact Fraction")
        if self.opacity < 0 or self.opacity > 1:
            raise ValueError("opacity must be within [0, 1]")


@dataclass(frozen=True, slots=True)
class SetClipBlendModeEdit:
    """Replace one video Clip's closed blend-mode token (Contract §5).

    Blend mode is part of the same Clip-owned compositing value and is written
    by its own operation so opacity, Transform and animation are preserved
    exactly. An illegal or unknown token is rejected here; a value equal to the
    current mode is a no-op in the shared history engine.
    """

    clip_id: EntityId
    blend_mode: ClipBlendMode

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        if not isinstance(self.blend_mode, ClipBlendMode):
            raise TypeError("blend_mode must be a ClipBlendMode")


@dataclass(frozen=True, slots=True)
class SetClipColorEdit:
    """Replace one video Clip's five static basic grading parameters.

    Grading is Clip-owned static content (Color Contract section 3): one
    explicit submission is one history transaction, a value equal to the current
    value is a no-op, and Reset is the same operation carrying the documented
    neutral value. Only a Clip that carries a video element is a legal target.
    """

    clip_id: EntityId
    color: ClipColorAdjustments

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        if not isinstance(self.color, ClipColorAdjustments):
            raise TypeError("color must be a ClipColorAdjustments")


@dataclass(frozen=True, slots=True)
class SetClipLutEdit:
    """Replace or remove one video Clip's creative LUT reference.

    The creative LUT is Clip-owned static content (Color Contract section 12):
    one explicit user submission - apply, replace, change intensity, reset the
    intensity or remove - is one history transaction. ``lut=None`` removes the
    reference. A value equal to the current value is a no-op in the shared
    history engine, and only a Clip that carries a video element is a legal
    target.
    """

    clip_id: EntityId
    lut: ClipCreativeLut | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "clip_id", _require_entity_id(self.clip_id, field_name="clip_id")
        )
        if self.lut is not None and not isinstance(self.lut, ClipCreativeLut):
            raise TypeError("lut must be a ClipCreativeLut or None")


@dataclass(frozen=True, slots=True)
class SetVideoColorInterpretationEdit:
    """Confirm or derive one persistent input color interpretation."""

    interpretation: VideoColorInterpretation

    def __post_init__(self) -> None:
        if not isinstance(self.interpretation, VideoColorInterpretation):
            raise TypeError(
                "interpretation must be a VideoColorInterpretation"
            )


@dataclass(frozen=True, slots=True)
class RemoveVideoColorInterpretationEdit:
    """Forget one persistent input color interpretation."""

    asset_id: EntityId
    stream_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "asset_id", _require_entity_id(self.asset_id, field_name="asset_id")
        )
        object.__setattr__(
            self,
            "stream_id",
            _require_entity_id(self.stream_id, field_name="stream_id"),
        )


@dataclass(frozen=True, slots=True)
class SetSequenceCoverFrameEdit:
    """Publish or clear the Sequence-owned cover-frame selection.

    The cover is the persistent *selection* of one accepted Program picture
    (EDL-UC-001): ``cover_frame`` carries the exact Program time, the content
    identity of the published image and the program-content digest the picture
    was captured from. ``None`` clears the selection. One submission is one
    history transaction and a value equal to the current one is a no-op, so no
    second writer and no second cover state exists.
    """

    cover_frame: SequenceCoverFrame | None

    def __post_init__(self) -> None:
        if self.cover_frame is not None and not isinstance(
            self.cover_frame, SequenceCoverFrame
        ):
            raise TypeError(
                "cover_frame must be a SequenceCoverFrame or None"
            )


@dataclass(frozen=True, slots=True)
class AddClipEffectEdit:
    """Append one complete Clip-owned effect entry as one history transaction."""

    clip_id: EntityId
    effect: ClipEffect

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        if not isinstance(self.effect, ClipEffect):
            raise TypeError("effect must be a ClipEffect")


@dataclass(frozen=True, slots=True)
class SetClipEffectParamsEdit:
    """Replace one effect entry parameters by stable effect identity."""

    clip_id: EntityId
    effect_id: EntityId
    params: EffectParams

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.effect_id, field_name="effect_id")
        if not isinstance(
            self.params,
            (
                CropEffectParams,
                BlurEffectParams,
                SharpenEffectParams,
                ChromaKeyEffectParams,
            ),
        ):
            raise TypeError("params must be an effect parameter value")


@dataclass(frozen=True, slots=True)
class SetClipEffectRangeEdit:
    """Set the half-open Clip-local interval of one effect overlay."""

    clip_id: EntityId
    effect_id: EntityId
    active_range: TimeRange

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.effect_id, field_name="effect_id")
        if not isinstance(self.active_range, TimeRange):
            raise TypeError("active_range must be a TimeRange")


@dataclass(frozen=True, slots=True)
class SetClipEffectEnabledEdit:
    """Persistently enable or disable one effect entry (mask is preserved)."""

    clip_id: EntityId
    effect_id: EntityId
    enabled: bool

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.effect_id, field_name="effect_id")
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled must be a bool")


@dataclass(frozen=True, slots=True)
class MoveClipEffectEdit:
    """Move one effect entry to a new zero-based stack index."""

    clip_id: EntityId
    effect_id: EntityId
    to_index: int

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.effect_id, field_name="effect_id")
        if isinstance(self.to_index, bool) or not isinstance(self.to_index, int):
            raise TypeError("to_index must be an integer")
        if self.to_index < 0:
            raise ValueError("to_index must not be negative")


@dataclass(frozen=True, slots=True)
class SetClipEffectMaskEdit:
    """Add or replace the single static mask of one blur/sharpen entry."""

    clip_id: EntityId
    effect_id: EntityId
    mask: EffectMask

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.effect_id, field_name="effect_id")
        if not isinstance(self.mask, EffectMask):
            raise TypeError("mask must be an EffectMask")


@dataclass(frozen=True, slots=True)
class RemoveClipEffectMaskEdit:
    """Remove only the static mask of one blur/sharpen entry."""

    clip_id: EntityId
    effect_id: EntityId

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.effect_id, field_name="effect_id")


@dataclass(frozen=True, slots=True)
class RemoveClipEffectEdit:
    """Delete one effect entry together with its associated mask."""

    clip_id: EntityId
    effect_id: EntityId

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_entity_id(self.effect_id, field_name="effect_id")


@dataclass(frozen=True, slots=True)
class AddClipKeyframeEdit:
    """Add one complete keyframe to a Clip's animation as one transaction.

    The target local time must not already carry a point for the parameter;
    updating an existing point is a separate explicit operation
    (``FXK-REQ-077``).
    """

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframe: Keyframe

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_animatable_parameter(self.parameter)
        _require_keyframe(self.keyframe)


@dataclass(frozen=True, slots=True)
class AddClipKeyframesEdit:
    """Add several keyframes of one parameter as one atomic transaction.

    This is the operation an animation preset expands into: the caller decides
    which Clip-local times and values a preset means, and this edit either
    records every point or nothing at all. Any occupied local time or any
    duplicate identity rejects the whole batch before a candidate is recorded,
    so a partial animation can never be committed (``FXK-REQ-077``).
    """

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframes: tuple[Keyframe, ...]

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_animatable_parameter(self.parameter)
        try:
            values = tuple(self.keyframes)
        except TypeError as error:
            raise TypeError("keyframes must be a sequence") from error
        if not values:
            raise ValueError("keyframes must not be empty")
        times: set[Time] = set()
        identities: set[EntityId] = set()
        for keyframe in values:
            _require_keyframe(keyframe)
            _require_keyframe_parameter(self.parameter, keyframe)
            if keyframe.time in times:
                raise ValueError("keyframes must not repeat a Clip-local time")
            if keyframe.id in identities:
                raise ValueError("keyframes must not repeat an identity")
            times.add(keyframe.time)
            identities.add(keyframe.id)
        object.__setattr__(
            self,
            "keyframes",
            tuple(sorted(values, key=lambda value: value.time)),
        )


@dataclass(frozen=True, slots=True)
class UpdateClipKeyframeEdit:
    """Replace the value of one existing keyframe by stable identity."""

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframe_id: EntityId
    value: PositionValue | Fraction

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_animatable_parameter(self.parameter)
        _require_entity_id(self.keyframe_id, field_name="keyframe_id")
        if not isinstance(self.value, (PositionValue, Fraction)) or isinstance(
            self.value, bool
        ):
            raise TypeError("value must be a PositionValue or an exact Fraction")


@dataclass(frozen=True, slots=True)
class MoveClipKeyframeEdit:
    """Move one keyframe to a new Clip-local time."""

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframe_id: EntityId
    to_time: Time

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_animatable_parameter(self.parameter)
        _require_entity_id(self.keyframe_id, field_name="keyframe_id")
        if not isinstance(self.to_time, Time):
            raise TypeError("to_time must be a Time")


@dataclass(frozen=True, slots=True)
class SetClipKeyframeInterpolationEdit:
    """Set the outgoing interpolation of one existing keyframe."""

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframe_id: EntityId
    interpolation: KeyframeInterpolation

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_animatable_parameter(self.parameter)
        _require_entity_id(self.keyframe_id, field_name="keyframe_id")
        if not isinstance(self.interpolation, KeyframeInterpolation):
            raise TypeError(
                "interpolation must be a closed KeyframeInterpolation"
            )


@dataclass(frozen=True, slots=True)
class RemoveClipKeyframeEdit:
    """Delete one keyframe; deleting the last one keeps its value static."""

    clip_id: EntityId
    parameter: AnimatableParameter
    keyframe_id: EntityId

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        _require_animatable_parameter(self.parameter)
        _require_entity_id(self.keyframe_id, field_name="keyframe_id")


@dataclass(frozen=True, slots=True)
class ResetClipCompositingEdit:
    """Reset one or more parameters to their defaults and drop their tracks.

    ``parameters`` is non-empty and duplicates are rejected. Reset Transform
    passes position/scale/rotation; Reset Clip Opacity passes opacity; a
    single-parameter reset passes one value. The static value and the removed
    keyframes are one atomic, undoable transaction (``FXK-REQ-043``).
    """

    clip_id: EntityId
    parameters: tuple[AnimatableParameter, ...]

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        try:
            values = tuple(self.parameters)
        except TypeError as error:
            raise TypeError("parameters must be a sequence") from error
        if not values:
            raise ValueError("parameters must not be empty")
        if len(set(values)) != len(values):
            raise ValueError("parameters must not repeat")
        for parameter in values:
            _require_animatable_parameter(parameter)
        object.__setattr__(self, "parameters", values)


@dataclass(frozen=True, slots=True)
class AddTimelineTransitionEdit:
    """Add one complete Timeline-owned transition as one history transaction."""

    transition: Transition

    def __post_init__(self) -> None:
        if not isinstance(self.transition, Transition):
            raise TypeError("transition must be a Transition")


@dataclass(frozen=True, slots=True)
class UpdateTimelineTransitionEdit:
    """Replace one existing transition by stable identity."""

    transition: Transition

    def __post_init__(self) -> None:
        if not isinstance(self.transition, Transition):
            raise TypeError("transition must be a Transition")


@dataclass(frozen=True, slots=True)
class RemoveTimelineTransitionEdit:
    """Delete one explicit transition by stable identity."""

    transition_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "transition_id",
            _require_entity_id(
                self.transition_id, field_name="transition_id"
            ),
        )


@dataclass(frozen=True, slots=True)
class ReplaceProgramSettingsEdit:
    program_settings: ProgramSettings

    def __post_init__(self) -> None:
        if not isinstance(self.program_settings, ProgramSettings):
            raise TypeError("program_settings must be ProgramSettings")


@dataclass(frozen=True, slots=True)
class AddSequenceMarkerEdit:
    marker: SequenceMarker

    def __post_init__(self) -> None:
        if not isinstance(self.marker, SequenceMarker):
            raise TypeError("marker must be a SequenceMarker")


@dataclass(frozen=True, slots=True)
class MoveSequenceMarkerEdit:
    marker_id: EntityId
    time: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "marker_id",
            _require_entity_id(self.marker_id, field_name="marker_id"),
        )
        object.__setattr__(self, "time", _require_time(self.time, field_name="time"))


@dataclass(frozen=True, slots=True)
class RenameSequenceMarkerEdit:
    marker_id: EntityId
    name: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "marker_id",
            _require_entity_id(self.marker_id, field_name="marker_id"),
        )
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")


@dataclass(frozen=True, slots=True)
class RecolorSequenceMarkerEdit:
    marker_id: EntityId
    color: MarkerColor

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "marker_id",
            _require_entity_id(self.marker_id, field_name="marker_id"),
        )
        if not isinstance(self.color, MarkerColor):
            raise TypeError("color must be a MarkerColor")


@dataclass(frozen=True, slots=True)
class DeleteSequenceMarkerEdit:
    marker_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "marker_id",
            _require_entity_id(self.marker_id, field_name="marker_id"),
        )


@dataclass(frozen=True, slots=True)
class AddTrackEdit:
    """Append one empty Track in the composite graph."""

    kind: TrackKind
    name: str
    track_id: EntityId

    def __post_init__(self) -> None:
        if not isinstance(self.kind, TrackKind):
            raise TypeError("kind must be a TrackKind")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )


@dataclass(frozen=True, slots=True)
class RemoveTrackEdit:
    """Remove one empty Track, clearing the main identity in the same change."""

    track_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )


@dataclass(frozen=True, slots=True)
class SetMainMediaTrackEdit:
    track_id: EntityId | None

    def __post_init__(self) -> None:
        if self.track_id is not None:
            object.__setattr__(
                self,
                "track_id",
                _require_entity_id(self.track_id, field_name="track_id"),
            )



@dataclass(frozen=True, slots=True)
class AddCaptionTrackEdit:
    """Append one Caption Track with its language, style and initial cues."""

    track_id: EntityId
    name: str
    language: CaptionLanguage
    style: CaptionStyle
    cues: tuple[CaptionCue, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not isinstance(self.language, CaptionLanguage):
            raise TypeError("language must be a CaptionLanguage")
        if not isinstance(self.style, CaptionStyle):
            raise TypeError("style must be a CaptionStyle")
        object.__setattr__(self, "cues", _require_caption_cues(self.cues))


@dataclass(frozen=True, slots=True)
class RemoveCaptionTrackEdit:
    """Remove one Caption Track and publish the main selection in one change."""

    track_id: EntityId
    main_caption_track_id: EntityId | None = None
    clears_main_caption_track: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if self.main_caption_track_id is not None:
            object.__setattr__(
                self,
                "main_caption_track_id",
                _require_entity_id(
                    self.main_caption_track_id,
                    field_name="main_caption_track_id",
                ),
            )
        if not isinstance(self.clears_main_caption_track, bool):
            raise TypeError("clears_main_caption_track must be a boolean")


@dataclass(frozen=True, slots=True)
class SetMainCaptionTrackEdit:
    """Select (or explicitly clear) the persistent main Caption Track."""

    track_id: EntityId | None

    def __post_init__(self) -> None:
        if self.track_id is not None:
            object.__setattr__(
                self,
                "track_id",
                _require_entity_id(self.track_id, field_name="track_id"),
            )


@dataclass(frozen=True, slots=True)
class SetCaptionLanguageEdit:
    track_id: EntityId
    language: CaptionLanguage

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.language, CaptionLanguage):
            raise TypeError("language must be a CaptionLanguage")


@dataclass(frozen=True, slots=True)
class SetCaptionStyleEdit:
    track_id: EntityId
    style: CaptionStyle

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.style, CaptionStyle):
            raise TypeError("style must be a CaptionStyle")


@dataclass(frozen=True, slots=True)
class ReplaceCaptionFontEdit:
    """Replace the font identity of every affected Caption Track atomically."""

    track_ids: tuple[EntityId, ...]
    font: CaptionFont

    def __post_init__(self) -> None:
        track_ids = _require_track_ids(self.track_ids)
        if not isinstance(self.font, CaptionFont):
            raise TypeError("font must be a CaptionFont")
        object.__setattr__(self, "track_ids", track_ids)


@dataclass(frozen=True, slots=True)
class InsertCaptionCuesEdit:
    """Append cues to one Caption Track; overlap/identity rules stay in Core."""

    track_id: EntityId
    cues: tuple[CaptionCue, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        cues = _require_caption_cues(self.cues)
        if not cues:
            raise ValueError("cues must contain at least one CaptionCue")
        object.__setattr__(self, "cues", cues)


@dataclass(frozen=True, slots=True)
class SetCaptionCueEdit:
    """Replace the full value of one cue (text and/or exact time range)."""

    track_id: EntityId
    cue: CaptionCue

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.cue, CaptionCue):
            raise TypeError("cue must be a CaptionCue")


@dataclass(frozen=True, slots=True)
class RemoveCaptionCuesEdit:
    track_id: EntityId
    cue_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        cue_ids = _require_track_ids(self.cue_ids, field_name="cue_ids")
        if not cue_ids:
            raise ValueError("cue_ids must contain at least one id")
        object.__setattr__(self, "cue_ids", cue_ids)


@dataclass(frozen=True, slots=True)
class SplitCaptionCueEdit:
    """Split one cue at an exact frame boundary with visible left/right text."""

    track_id: EntityId
    cue_id: EntityId
    at: Time
    left_text: str
    right_text: str
    right_cue_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "cue_id",
            _require_entity_id(self.cue_id, field_name="cue_id"),
        )
        object.__setattr__(
            self,
            "right_cue_id",
            _require_entity_id(self.right_cue_id, field_name="right_cue_id"),
        )
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")
        if not isinstance(self.left_text, str) or not isinstance(
            self.right_text, str
        ):
            raise TypeError("left_text and right_text must be strings")
        if not self.left_text.strip() or not self.right_text.strip():
            raise ValueError("both split texts must be non-empty")


@dataclass(frozen=True, slots=True)
class MergeCaptionCuesEdit:
    """Merge two ordered cues of one track; the earlier cue keeps its identity."""

    track_id: EntityId
    first_cue_id: EntityId
    second_cue_id: EntityId
    text: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "first_cue_id",
            _require_entity_id(self.first_cue_id, field_name="first_cue_id"),
        )
        object.__setattr__(
            self,
            "second_cue_id",
            _require_entity_id(self.second_cue_id, field_name="second_cue_id"),
        )
        if self.first_cue_id == self.second_cue_id:
            raise ValueError("merge requires two distinct cue ids")
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("merged caption text must be non-empty")


def _require_graphics_objects(
    value: object,
    *,
    field_name: str = "objects",
) -> tuple[object, ...]:
    if not isinstance(value, tuple):
        raise TypeError(f"{field_name} must be a tuple")
    if not value:
        raise ValueError(f"{field_name} must not be empty")
    ids = [getattr(item, "id", None) for item in value]
    if any(item_id is None for item_id in ids):
        raise TypeError(
            f"{field_name} must contain graphics object values"
        )
    if len(set(ids)) != len(ids):
        raise ValueError(f"{field_name} ids must be unique")
    return value


def _require_graphics_object(value: object, *, field_name: str) -> object:
    if not isinstance(
        value,
        (
            TitleObject,
            LowerThirdObject,
            GraphicObject,
            AnimationStickerObject,
        ),
    ):
        raise TypeError(f"{field_name} must be a graphics object")
    return value


@dataclass(frozen=True, slots=True)
class AddGraphicsTrackEdit:
    """Append one Title/Graphics Track with its initial object set."""

    track_id: EntityId
    name: str
    objects: tuple[GraphicsItem, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if not isinstance(self.objects, tuple):
            raise TypeError("objects must be a tuple")
        for item in self.objects:
            _require_graphics_object(item, field_name="objects")


@dataclass(frozen=True, slots=True)
class InsertGraphicsObjectsEdit:
    """Add graphics objects to one Title/Graphics Track."""

    track_id: EntityId
    objects: tuple[GraphicsItem, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "objects",
            _require_graphics_objects(self.objects),
        )


@dataclass(frozen=True, slots=True)
class SetGraphicsObjectEdit:
    """Replace the whole value of one graphics object (content, style, time)."""

    track_id: EntityId
    object: GraphicsItem

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        _require_graphics_object(self.object, field_name="object")


@dataclass(frozen=True, slots=True)
class SetGraphicsFadeEdit:
    """Set, clear or reset the own Fade In / Fade Out of one object."""

    track_id: EntityId
    object_id: EntityId
    fade: GraphicsFade

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "object_id",
            _require_entity_id(self.object_id, field_name="object_id"),
        )
        if not isinstance(self.fade, GraphicsFade):
            raise TypeError("fade must be a GraphicsFade")


@dataclass(frozen=True, slots=True)
class SetGraphicsTextAnimationEdit:
    """Set or clear the per-character reveal of one text graphics object."""

    track_id: EntityId
    object_id: EntityId
    animation: GraphicsTextAnimation | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "object_id",
            _require_entity_id(self.object_id, field_name="object_id"),
        )
        if self.animation is not None and not isinstance(
            self.animation, GraphicsTextAnimation
        ):
            raise TypeError(
                "animation must be a GraphicsTextAnimation or None"
            )


@dataclass(frozen=True, slots=True)
class MoveGraphicsObjectEdit:
    """Move one graphics object in program time, keeping content and Fade."""

    track_id: EntityId
    object_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "object_id",
            _require_entity_id(self.object_id, field_name="object_id"),
        )
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")


@dataclass(frozen=True, slots=True)
class TrimGraphicsObjectStartEdit:
    """Trim one graphics object's start; the Fade must still fit."""

    track_id: EntityId
    object_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "object_id",
            _require_entity_id(self.object_id, field_name="object_id"),
        )
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")


@dataclass(frozen=True, slots=True)
class TrimGraphicsObjectEndEdit:
    """Trim one graphics object's end; the Fade must still fit."""

    track_id: EntityId
    object_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "object_id",
            _require_entity_id(self.object_id, field_name="object_id"),
        )
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")


@dataclass(frozen=True, slots=True)
class SplitGraphicsObjectEdit:
    """Split one graphics object at an exact frame boundary.

    The left half keeps the original identity and its Fade In, and the right half
    gets the caller-provided new identity and the original Fade Out. Splitting
    inside an active Fade window is rejected, because no fixed-duration pair can
    reproduce the original per-frame alpha on both sides.
    """

    track_id: EntityId
    object_id: EntityId
    at: Time
    right_object_id: EntityId

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "object_id",
            _require_entity_id(self.object_id, field_name="object_id"),
        )
        object.__setattr__(
            self,
            "right_object_id",
            _require_entity_id(
                self.right_object_id, field_name="right_object_id"
            ),
        )
        if self.object_id == self.right_object_id:
            raise ValueError("split requires a new right object id")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")


@dataclass(frozen=True, slots=True)
class DuplicateGraphicsObjectEdit:
    """Copy one graphics object to a new identity at one program time."""

    track_id: EntityId
    object_id: EntityId
    new_object_id: EntityId
    at: Time

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "object_id",
            _require_entity_id(self.object_id, field_name="object_id"),
        )
        object.__setattr__(
            self,
            "new_object_id",
            _require_entity_id(
                self.new_object_id, field_name="new_object_id"
            ),
        )
        if self.object_id == self.new_object_id:
            raise ValueError("duplicate requires a new object id")
        if not isinstance(self.at, Time):
            raise TypeError("at must be a Time")


@dataclass(frozen=True, slots=True)
class RemoveGraphicsObjectsEdit:
    """Remove one or more graphics objects from one Title/Graphics Track."""

    track_id: EntityId
    object_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "track_id",
            _require_entity_id(self.track_id, field_name="track_id"),
        )
        object.__setattr__(
            self,
            "object_ids",
            _require_track_ids(self.object_ids, field_name="object_ids"),
        )


GraphEditOperation = (
    AppendClipsEdit
    | PasteClipsEdit
    | PlaceClipsEdit
    | InsertClipsEdit
    | OverwriteClipsEdit
    | DetachClipEdit
    | MoveClipEdit
    | MoveClipsEdit
    | TrimClipStartEdit
    | TrimClipEndEdit
    | SlipClipEdit
    | SlideClipEdit
    | RippleTrimClipStartEdit
    | RippleTrimClipEndEdit
    | RollTrimEdit
    | SplitClipEdit
    | SetClipSpeedEdit
    | CreateFreezeFrameEdit
    | DeleteClipEdit
    | RenameTrackEdit
    | ReorderTrackEdit
    | SetTrackLockEdit
    | SetTrackSyncLockEdit
    | SetTrackMuteEdit
    | SetTrackSoloEdit
    | SetElementMuteEdit
    | SetClipTransformEdit
    | SetClipMirrorEdit
    | SetClipOpacityEdit
    | SetClipBlendModeEdit
    | SetClipColorEdit
    | SetClipLutEdit
    | SetClipAudioFadeEdit
    | SetVideoColorInterpretationEdit
    | SetSequenceCoverFrameEdit
    | RemoveVideoColorInterpretationEdit
    | AddClipKeyframeEdit
    | AddClipKeyframesEdit
    | UpdateClipKeyframeEdit
    | MoveClipKeyframeEdit
    | SetClipKeyframeInterpolationEdit
    | RemoveClipKeyframeEdit
    | ResetClipCompositingEdit
    | AddClipEffectEdit
    | SetClipEffectParamsEdit
    | SetClipEffectRangeEdit
    | SetClipEffectEnabledEdit
    | MoveClipEffectEdit
    | SetClipEffectMaskEdit
    | RemoveClipEffectMaskEdit
    | RemoveClipEffectEdit
    | SetAudioElementMixEdit
    | SetAudioElementEffectsEdit
    | SetProgramAudioLimiterEdit
    | SetTrackAudioLevelEdit
    | SetMainMediaTrackEdit
    | AddTimelineTransitionEdit
    | UpdateTimelineTransitionEdit
    | RemoveTimelineTransitionEdit
    | AddTrackEdit
    | RemoveTrackEdit
    | AddCaptionTrackEdit
    | RemoveCaptionTrackEdit
    | SetMainCaptionTrackEdit
    | SetCaptionLanguageEdit
    | SetCaptionStyleEdit
    | ReplaceCaptionFontEdit
    | InsertCaptionCuesEdit
    | SetCaptionCueEdit
    | RemoveCaptionCuesEdit
    | SplitCaptionCueEdit
    | MergeCaptionCuesEdit
    | AddGraphicsTrackEdit
    | InsertGraphicsObjectsEdit
    | SetGraphicsObjectEdit
    | SetGraphicsFadeEdit
    | SetGraphicsTextAnimationEdit
    | MoveGraphicsObjectEdit
    | TrimGraphicsObjectStartEdit
    | TrimGraphicsObjectEndEdit
    | SplitGraphicsObjectEdit
    | DuplicateGraphicsObjectEdit
    | RemoveGraphicsObjectsEdit
    | ReplaceProgramSettingsEdit
    | AddSequenceMarkerEdit
    | MoveSequenceMarkerEdit
    | RenameSequenceMarkerEdit
    | RecolorSequenceMarkerEdit
    | DeleteSequenceMarkerEdit
)

_DEFAULT_NAMES = {
    AppendClipsEdit: "Append Clip",
    PlaceClipsEdit: "Place Clip",
    InsertClipsEdit: "Insert Clip",
    OverwriteClipsEdit: "Overwrite Clip",
    PasteClipsEdit: "Paste Clips",
    DetachClipEdit: "Detach Clip Elements",
    MoveClipEdit: "Move Clip",
    MoveClipsEdit: "Move Clips",
    TrimClipStartEdit: "Trim Clip Start",
    TrimClipEndEdit: "Trim Clip End",
    SlipClipEdit: "Slip Clip",
    SlideClipEdit: "Slide Clip",
    RippleTrimClipStartEdit: "Ripple Trim Clip Start",
    RippleTrimClipEndEdit: "Ripple Trim Clip End",
    RollTrimEdit: "Roll Trim Clip",
    SplitClipEdit: "Split Clip",
    SetClipSpeedEdit: "Set Clip Speed",
    CreateFreezeFrameEdit: "Insert Freeze Frame",
    DeleteClipEdit: "Delete Clip",
    RenameTrackEdit: "Rename Track",
    ReorderTrackEdit: "Reorder Track",
    SetTrackLockEdit: "Set Track Lock",
    SetTrackSyncLockEdit: "Set Track Sync Lock",
    SetTrackMuteEdit: "Set Track Mute",
    SetTrackSoloEdit: "Set Track Solo",
    SetElementMuteEdit: "Set Element Mute",
    SetClipTransformEdit: "Set Clip Transform",
    SetClipMirrorEdit: "Set Clip Mirror",
    SetClipOpacityEdit: "Set Clip Opacity",
    SetClipBlendModeEdit: "Set Clip Blend Mode",
    SetClipColorEdit: "Set Clip Color",
    SetClipLutEdit: "Set Clip LUT",
    SetClipAudioFadeEdit: "Set Clip Audio Fade",
    SetVideoColorInterpretationEdit: "Set Video Color Interpretation",
    SetSequenceCoverFrameEdit: "Set Sequence Cover Frame",
    RemoveVideoColorInterpretationEdit: "Remove Video Color Interpretation",
    AddClipKeyframeEdit: "Add Keyframe",
    AddClipKeyframesEdit: "Apply Clip Animation Preset",
    UpdateClipKeyframeEdit: "Update Keyframe",
    MoveClipKeyframeEdit: "Move Keyframe",
    SetClipKeyframeInterpolationEdit: "Set Keyframe Interpolation",
    RemoveClipKeyframeEdit: "Delete Keyframe",
    ResetClipCompositingEdit: "Reset Clip Animation",
    AddClipEffectEdit: "Add Clip Effect",
    SetClipEffectParamsEdit: "Set Clip Effect Params",
    SetClipEffectRangeEdit: "Set Clip Effect Range",
    SetClipEffectEnabledEdit: "Set Clip Effect Enabled",
    MoveClipEffectEdit: "Move Clip Effect",
    SetClipEffectMaskEdit: "Set Clip Effect Mask",
    RemoveClipEffectMaskEdit: "Remove Clip Effect Mask",
    RemoveClipEffectEdit: "Remove Clip Effect",
    SetAudioElementMixEdit: "Set Audio Element Mix",
    SetTrackAudioLevelEdit: "Set Track Audio Level",
    SetMainMediaTrackEdit: "Set Main Media Track",
    AddTimelineTransitionEdit: "Add Transition",
    UpdateTimelineTransitionEdit: "Update Transition",
    RemoveTimelineTransitionEdit: "Remove Transition",
    AddTrackEdit: "Add Track",
    RemoveTrackEdit: "Remove Track",
    AddCaptionTrackEdit: "Add Caption Track",
    RemoveCaptionTrackEdit: "Remove Caption Track",
    SetMainCaptionTrackEdit: "Set Main Caption Track",
    SetCaptionLanguageEdit: "Set Caption Language",
    SetCaptionStyleEdit: "Set Caption Style",
    ReplaceCaptionFontEdit: "Replace Caption Font",
    InsertCaptionCuesEdit: "Insert Caption Cues",
    SetCaptionCueEdit: "Set Caption Cue",
    RemoveCaptionCuesEdit: "Remove Caption Cues",
    SplitCaptionCueEdit: "Split Caption Cue",
    MergeCaptionCuesEdit: "Merge Caption Cues",
    AddGraphicsTrackEdit: "Add Title/Graphics Track",
    InsertGraphicsObjectsEdit: "Add Graphics Object",
    SetGraphicsObjectEdit: "Update Graphics Object",
    SetGraphicsFadeEdit: "Set Graphics Fade",
    SetGraphicsTextAnimationEdit: "Set Graphics Text Animation",
    MoveGraphicsObjectEdit: "Move Graphics Object",
    TrimGraphicsObjectStartEdit: "Trim Graphics Object Start",
    TrimGraphicsObjectEndEdit: "Trim Graphics Object End",
    SplitGraphicsObjectEdit: "Split Graphics Object",
    DuplicateGraphicsObjectEdit: "Duplicate Graphics Object",
    RemoveGraphicsObjectsEdit: "Delete Graphics Object",
    ReplaceProgramSettingsEdit: "Replace Program Settings",
    SetAudioElementEffectsEdit: "Set Audio Element Effects",
    SetProgramAudioLimiterEdit: "Set Program Audio Limiter",
    AddSequenceMarkerEdit: "Add Sequence Marker",
    MoveSequenceMarkerEdit: "Move Sequence Marker",
    RenameSequenceMarkerEdit: "Rename Sequence Marker",
    RecolorSequenceMarkerEdit: "Recolor Sequence Marker",
    DeleteSequenceMarkerEdit: "Delete Sequence Marker",
    # Model-independent Asset/resource edits (project_edits) are added below
    # the graph entries so the single fallback-name table stays complete.

}


def _updated_marker(
    marker: SequenceMarker, operation: GraphEditOperation
) -> SequenceMarker:
    if marker.id != getattr(operation, "marker_id", None):
        return marker
    if isinstance(operation, MoveSequenceMarkerEdit):
        return SequenceMarker(marker.id, operation.time, marker.name, marker.color)
    if isinstance(operation, RenameSequenceMarkerEdit):
        return SequenceMarker(marker.id, marker.time, operation.name, marker.color)
    if isinstance(operation, RecolorSequenceMarkerEdit):
        return SequenceMarker(marker.id, marker.time, marker.name, operation.color)
    return marker


def _require_marker_found(before, after, marker_id: EntityId) -> None:
    if len(before) == len(after) and all(
        marker.id != marker_id for marker in after
    ):
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Sequence marker was not found",
            entity_id=marker_id,
            path=f"sequence.markers.{marker_id}",
            details={"entity_type": "sequence_marker"},
        )


def _shift_track_ids(
    timeline,
    clip_id: EntityId,
    provided: tuple[EntityId, ...] | None,
) -> tuple[EntityId, ...]:
    """Participating sync-locked Tracks for one composite ripple trim."""

    if provided is not None:
        return provided
    track = timeline.find_track_for_clip(clip_id)
    return tuple(
        candidate.id
        for candidate in timeline.tracks
        if candidate.id != track.id and candidate.sync_locked
    )


def _remove_emptied_move_sources(
    editor,
    *,
    before_order: tuple[EntityId, ...],
    before_location: dict[EntityId, EntityId],
    moved_ids: set[EntityId],
) -> None:
    """Remove source Tracks a cross-Track Move emptied (``TE-REQ-124``).

    Only a request that moved at least one Clip to a different Track
    participates, so a same-Track Move never clears its own Track. Tracks are
    removed in the pre-move order, and ``TimelineEditor.remove_track``
    clears ``main_media_track_id`` in the same candidate when the main Track is
    the emptied source.
    """

    cross_track = False
    for clip_id in moved_ids:
        source = before_location.get(clip_id)
        if source is None:
            continue
        if editor.timeline.find_track_for_clip(clip_id).id != source:
            cross_track = True
            break
    if not cross_track:
        return
    emptied_sources = {
        before_location[clip_id]
        for clip_id in moved_ids
        if clip_id in before_location
    }
    for track_id in before_order:
        if track_id not in emptied_sources:
            continue
        try:
            track = editor.timeline.get_track(track_id)
        except CoreError:
            continue
        if not track.items:
            editor.remove_track(track_id)


def _apply_clip_compositing(
    editor: object,
    operation: (
        SetClipTransformEdit
        | SetClipMirrorEdit
        | SetClipOpacityEdit
        | SetClipBlendModeEdit
    ),
) -> None:
    """Rewrite one video Clip's persistent compositing in place.

    The existing ``_locked_owner`` guard resolves the owning Track and rejects
    a locked Track with no candidate, so a locked target has zero side effects.
    A Clip without a video element has no ``ClipCompositing`` and is not a
    legal target (Contract §5).
    """

    track, clip = editor._locked_owner(  # type: ignore[attr-defined]
        operation.clip_id
    )
    if clip.compositing is None:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Clip Transform/Opacity requires a Clip with a video Element",
            entity_id=clip.id,
            path=f"clips.{clip.id}.compositing",
            details={"reason": "clip_has_no_video_element"},
        )
    if isinstance(operation, SetClipTransformEdit):
        updated_compositing = ClipCompositing(
            transform=operation.transform,
            opacity=clip.compositing.opacity,
            blend_mode=clip.compositing.blend_mode,
            animation=clip.compositing.animation,
        )
    elif isinstance(operation, SetClipMirrorEdit):
        updated_compositing = ClipCompositing(
            transform=replace(
                clip.compositing.transform,
                mirror_horizontal=operation.mirror_horizontal,
            ),
            opacity=clip.compositing.opacity,
            blend_mode=clip.compositing.blend_mode,
            animation=clip.compositing.animation,
        )
    elif isinstance(operation, SetClipBlendModeEdit):
        updated_compositing = ClipCompositing(
            transform=clip.compositing.transform,
            opacity=clip.compositing.opacity,
            blend_mode=operation.blend_mode,
            animation=clip.compositing.animation,
        )
    else:
        updated_compositing = ClipCompositing(
            transform=clip.compositing.transform,
            opacity=operation.opacity,
            blend_mode=clip.compositing.blend_mode,
            animation=clip.compositing.animation,
        )
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=updated_compositing,
        effects=clip.effects,
        color=clip.color,
        lut=clip.lut,
        audio_fade=clip.audio_fade,
        time_map=clip.time_map,
    )
    editor._replace_item(track, updated)  # type: ignore[attr-defined]


def _apply_clip_color(
    editor: object,
    operation: SetClipColorEdit,
) -> None:
    """Rewrite one video Clip's static grading in place.

    The target Clip must own a video element; a locked Track is rejected by the
    shared _locked_owner guard before any candidate is published.
    """

    track, clip = editor._locked_owner(  # type: ignore[attr-defined]
        operation.clip_id
    )
    if clip.compositing is None:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Clip color grading requires a Clip with a video Element",
            entity_id=clip.id,
            path=f"clips.{clip.id}.color",
            details={"reason": "clip_has_no_video_element"},
        )
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=clip.effects,
        color=operation.color,
        audio_fade=clip.audio_fade,
        time_map=clip.time_map,
    )
    editor._replace_item(track, updated)  # type: ignore[attr-defined]


def _apply_clip_lut(
    editor: object,
    operation: SetClipLutEdit,
) -> None:
    """Rewrite one video Clip's creative LUT reference in place.

    The target Clip must own a video element; a locked Track is rejected by the
    shared _locked_owner guard before any candidate is published. Resolving the
    referenced LUT content is not this layer's job: the persistent reference is
    the exact content identity the user applied, and Preview/Export re-verify
    it before consuming pixels.
    """

    track, clip = editor._locked_owner(  # type: ignore[attr-defined]
        operation.clip_id
    )
    if clip.compositing is None:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Clip creative LUT requires a Clip with a video Element",
            entity_id=clip.id,
            path=f"clips.{clip.id}.lut",
            details={"reason": "clip_has_no_video_element"},
        )
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=clip.effects,
        color=clip.color,
        lut=operation.lut,
        audio_fade=clip.audio_fade,
        time_map=clip.time_map,
    )
    editor._replace_item(track, updated)  # type: ignore[attr-defined]


def _apply_clip_audio_fade(
    editor: object,
    operation: SetClipAudioFadeEdit,
) -> None:
    """Rewrite one Clip's head/tail audio fade in place.

    The existing _locked_owner guard rejects a locked Track with zero side
    effects. Only a Clip that still owns an Audio Element is a legal target;
    the Core Clip value enforces that existence rule. An over-long or
    overlapping fade is refused with the stable ``clip_audio_fade_exceeds_clip``
    reason instead of being clamped, and a value equal to the current one is a
    no-op in the shared history engine.
    """

    track, clip = editor._locked_owner(  # type: ignore[attr-defined]
        operation.clip_id
    )
    if not any(isinstance(element, AudioElement) for element in clip.elements):
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Clip audio fade requires a Clip with an Audio Element",
            entity_id=clip.id,
            path=f"clips.{clip.id}.audio_fade",
            details={"reason": "clip_has_no_audio_element"},
        )
    fade = operation.audio_fade
    if fade is not None:
        budget = clip.timeline_range.duration
        if fade.fade_in + fade.fade_out > budget:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "Audio fade durations must fit inside the visible Clip",
                entity_id=clip.id,
                path=f"clips.{clip.id}.audio_fade",
                details={
                    "reason": "clip_audio_fade_exceeds_clip",
                    "clip_duration": repr(budget),
                    "fade_in": repr(fade.fade_in),
                    "fade_out": repr(fade.fade_out),
                },
            )
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=clip.effects,
        color=clip.color,
        lut=clip.lut,
        audio_fade=fade,
        time_map=clip.time_map,
    )
    editor._replace_item(track, updated)  # type: ignore[attr-defined]


def _apply_clip_speed(
    editor: object,
    operation: SetClipSpeedEdit,
) -> None:
    """Re-time one Clip through the single Core speed primitive."""

    editor.set_clip_speed(operation.clip_id, operation.speed)  # type: ignore[attr-defined]


def _apply_create_freeze_frame(
    editor: object,
    operation: CreateFreezeFrameEdit,
) -> None:
    """Insert one freeze-frame Clip through the single Core primitive."""

    editor.create_freeze_frame(  # type: ignore[attr-defined]
        operation.clip_id,
        operation.at,
        operation.duration,
        new_clip_id=operation.new_clip_id,
        new_element_id=operation.new_element_id,
        right_clip_id=operation.right_clip_id,
        new_right_element_ids=operation.new_right_element_ids,
    )


def _apply_clip_effects(
    editor: object,
    operation: AddClipEffectEdit
    | SetClipEffectParamsEdit
    | SetClipEffectRangeEdit
    | SetClipEffectEnabledEdit
    | MoveClipEffectEdit
    | SetClipEffectMaskEdit
    | RemoveClipEffectMaskEdit
    | RemoveClipEffectEdit,
) -> None:
    """Rewrite one video Clip's ordered effect stack in place.

    The stack and its masks are Clip-owned (Contract section 3.6): every effect
    is addressed by its stable identity, never by list position. The existing
    _locked_owner guard rejects a locked Track with no candidate, so a locked
    target keeps zero side effects. Deleting a blur/sharpen entry drops its
    embedded mask in the same rebuilt Clip value, so one history entry restores
    or removes both together.
    """

    track, clip = editor._locked_owner(  # type: ignore[attr-defined]
        operation.clip_id
    )
    if clip.compositing is None:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Clip effect stack requires a Clip with a video Element",
            entity_id=clip.id,
            path=f"clips.{clip.id}.effects",
            details={"reason": "clip_has_no_video_element"},
        )
    effects = list(clip.effects)
    if isinstance(operation, AddClipEffectEdit):
        if any(effect.id == operation.effect.id for effect in effects):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "Effect ID already exists in this Clip",
                entity_id=operation.effect.id,
                path=f"clips.{clip.id}.effects.{operation.effect.id}",
            )
        effects.append(operation.effect)
    else:
        index = next(
            (
                position
                for position, effect in enumerate(effects)
                if effect.id == operation.effect_id
            ),
            None,
        )
        if index is None:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "Clip effect was not found",
                entity_id=operation.effect_id,
                path=f"clips.{clip.id}.effects.{operation.effect_id}",
                details={"entity_type": "clip_effect"},
            )
        current = effects[index]
        if isinstance(operation, RemoveClipEffectEdit):
            del effects[index]
        elif isinstance(operation, SetClipEffectRangeEdit):
            span = operation.active_range
            if (span.start < Time.zero() or span.duration <= Time.zero()
                    or span.end > clip.timeline_range.duration):
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "Effect interval must stay inside its Clip",
                    entity_id=operation.effect_id,
                )
            effects[index] = replace(current, active_range=span)
        elif isinstance(operation, SetClipEffectParamsEdit):
            effects[index] = current.with_params(operation.params)
        elif isinstance(operation, SetClipEffectEnabledEdit):
            effects[index] = current.with_enabled(operation.enabled)
        elif isinstance(operation, MoveClipEffectEdit):
            if operation.to_index >= len(effects):
                raise CoreError(
                    ErrorCode.INVALID_OPERATION,
                    "Effect move target is outside the effect stack",
                    entity_id=operation.effect_id,
                    path=f"clips.{clip.id}.effects",
                    details={
                        "to_index": operation.to_index,
                        "length": len(effects),
                    },
                )
            effects.pop(index)
            effects.insert(operation.to_index, current)
        elif isinstance(operation, SetClipEffectMaskEdit):
            if not current.supports_mask:
                raise CoreError(
                    ErrorCode.UNSUPPORTED_OPERATION,
                    "This effect kind does not support a mask",
                    entity_id=current.id,
                    path=f"clips.{clip.id}.effects.{current.id}.mask",
                )
            effects[index] = current.with_mask(operation.mask)
        else:
            effects[index] = current.with_mask(None)
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=clip.compositing,
        effects=tuple(effects),
        color=clip.color,
        lut=clip.lut,
        audio_fade=clip.audio_fade,
        time_map=clip.time_map,
    )
    editor._replace_item(track, updated)  # type: ignore[attr-defined]


def _apply_clip_keyframes(
    editor: object,
    operation: AddClipKeyframeEdit
    | AddClipKeyframesEdit
    | UpdateClipKeyframeEdit
    | MoveClipKeyframeEdit
    | SetClipKeyframeInterpolationEdit
    | RemoveClipKeyframeEdit
    | ResetClipCompositingEdit,
) -> None:
    """Rewrite one video Clip's keyframe animation in place.

    The four parameter tracks are Clip-owned (Contract section 3.7); every
    keyframe is addressed by stable identity, never by list position. The
    existing _locked_owner guard rejects a locked Track with zero side effects.
    Deleting the last keyframe of a parameter keeps that point's value as the
    new static value so the delete itself causes no jump (``FXK-REQ-092``).
    """

    track, clip = editor._locked_owner(  # type: ignore[attr-defined]
        operation.clip_id
    )
    compositing = clip.compositing
    if compositing is None:
        raise CoreError(
            ErrorCode.INVALID_CLIP,
            "Clip animation requires a Clip with a video Element",
            entity_id=clip.id,
            path=f"clips.{clip.id}.compositing",
            details={"reason": "clip_has_no_video_element"},
        )
    animation = compositing.animation or ClipAnimation()
    transform = compositing.transform
    opacity = compositing.opacity

    if isinstance(operation, ResetClipCompositingEdit):
        for parameter in operation.parameters:
            animation = animation.with_track(parameter, None)
            if parameter is AnimatableParameter.POSITION:
                transform = replace(
                    transform,
                    position_x=Fraction(0),
                    position_y=Fraction(0),
                )
            elif parameter is AnimatableParameter.SCALE:
                transform = replace(transform, scale=Fraction(1))
            elif parameter is AnimatableParameter.ROTATION:
                transform = replace(
                    transform, rotation_degrees_cw=Fraction(0)
                )
            else:
                opacity = Fraction(1)
        updated_compositing = replace(
            compositing,
            transform=transform,
            opacity=opacity,
            animation=None if animation.is_empty else animation,
        )
        _replace_clip_with_compositing(editor, track, clip, updated_compositing)
        return

    parameter = operation.parameter
    parameter_track = animation.track(parameter)
    keyframes = () if parameter_track is None else parameter_track.keyframes

    removed_value: Fraction | PositionValue | None = None
    if isinstance(operation, AddClipKeyframesEdit):
        for keyframe in operation.keyframes:
            _require_keyframe_parameter(parameter, keyframe)
            if (
                parameter_track is not None
                and parameter_track.keyframe_at(keyframe.time) is not None
            ):
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "A keyframe already exists at this Clip-local time",
                    entity_id=keyframe.id,
                    path=(
                        f"clips.{clip.id}.compositing.animation."
                        f"{parameter.value}"
                    ),
                    details={"reason": "keyframe_time_occupied"},
                )
        keyframes = keyframes + operation.keyframes
    elif isinstance(operation, AddClipKeyframeEdit):
        _require_keyframe_parameter(parameter, operation.keyframe)
        if (
            parameter_track is not None
            and parameter_track.keyframe_at(operation.keyframe.time) is not None
        ):
            raise CoreError(
                ErrorCode.DUPLICATE_ID,
                "A keyframe already exists at this Clip-local time",
                entity_id=operation.keyframe.id,
                path=f"clips.{clip.id}.compositing.animation.{parameter.value}",
                details={"reason": "keyframe_time_occupied"},
            )
        keyframes = keyframes + (operation.keyframe,)
    else:
        if parameter_track is None:
            raise CoreError(
                ErrorCode.ENTITY_NOT_FOUND,
                "This parameter has no keyframe track",
                entity_id=operation.keyframe_id,
                path=f"clips.{clip.id}.compositing.animation.{parameter.value}",
                details={"entity_type": "clip_keyframe"},
            )
        target = parameter_track.keyframe(operation.keyframe_id)
        if isinstance(operation, RemoveClipKeyframeEdit):
            keyframes = tuple(
                value for value in keyframes if value.id != target.id
            )
            removed_value = target.value
        else:
            replacement = target
            if isinstance(operation, UpdateClipKeyframeEdit):
                _require_keyframe_value(parameter, operation.value)
                replacement = replace(target, value=operation.value)
            elif isinstance(operation, MoveClipKeyframeEdit):
                if any(
                    value.time == operation.to_time and value.id != target.id
                    for value in keyframes
                ):
                    raise CoreError(
                        ErrorCode.DUPLICATE_ID,
                        "Target Clip-local time already carries a keyframe",
                        entity_id=target.id,
                        path=(
                            f"clips.{clip.id}.compositing.animation."
                            f"{parameter.value}"
                        ),
                        details={"reason": "keyframe_time_occupied"},
                    )
                replacement = replace(target, time=operation.to_time)
            else:
                assert isinstance(
                    operation, SetClipKeyframeInterpolationEdit
                )
                replacement = replace(
                    target, interpolation=operation.interpolation
                )
            keyframes = tuple(
                replacement if value.id == target.id else value
                for value in keyframes
            )

    if keyframes:
        updated_animation = animation.with_track(
            parameter,
            ParameterTrack(
                parameter=parameter,
                keyframes=tuple(
                    sorted(keyframes, key=lambda value: value.time)
                ),
            ),
        )
        updated_compositing = replace(compositing, animation=updated_animation)
    else:
        assert removed_value is not None
        if parameter is AnimatableParameter.POSITION:
            assert isinstance(removed_value, PositionValue)
            transform = replace(
                transform,
                position_x=removed_value.x,
                position_y=removed_value.y,
            )
        elif parameter is AnimatableParameter.SCALE:
            assert isinstance(removed_value, Fraction)
            transform = replace(transform, scale=removed_value)
        elif parameter is AnimatableParameter.ROTATION:
            assert isinstance(removed_value, Fraction)
            transform = replace(
                transform, rotation_degrees_cw=removed_value
            )
        else:
            assert isinstance(removed_value, Fraction)
            opacity = removed_value
        updated_animation = animation.with_track(parameter, None)
        updated_compositing = replace(
            compositing,
            transform=transform,
            opacity=opacity,
            animation=None if updated_animation.is_empty else updated_animation,
        )
    _replace_clip_with_compositing(editor, track, clip, updated_compositing)


def _replace_clip_with_compositing(
    editor: object,
    track: object,
    clip: Clip,
    compositing: ClipCompositing,
) -> None:
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=compositing,
        effects=clip.effects,
        color=clip.color,
        lut=clip.lut,
        audio_fade=clip.audio_fade,
        time_map=clip.time_map,
    )
    editor._replace_item(track, updated)  # type: ignore[attr-defined]


def build_paste_candidate(project: Project, edit: PasteClipsEdit) -> Project:
    """Build the exact candidate graph one PasteClipsEdit will commit.

    This is the single paste-candidate owner: the commit path applies it and
    the transition admission resolves its source mappings from the same
    candidate, so the decoded handle proof and the committed graph cannot
    describe different cuts. It never publishes, mutates the input Project or
    records history.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(edit, PasteClipsEdit):
        raise TypeError("edit must be a PasteClipsEdit")
    return paste_clips(
        project=project,
        placements=edit.placements,
        transitions=edit.transitions,
    ).project


def build_media_validation_candidate(
    project: Project,
    edit: "SetAssetMediaValidationEdit",
) -> Project:
    """Build and validate the exact candidate one validation update commits.

    The background verification decides "compatible with the current edits" on
    this candidate, so a full-scan cadence that no existing Clip can admit is a
    typed failure before anything is published. It never mutates the input
    Project, records history or relaxes Core validation.
    """

    from .project_edits import SetAssetMediaValidationEdit

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(edit, SetAssetMediaValidationEdit):
        raise TypeError("edit must be a SetAssetMediaValidationEdit")
    return _apply_operation(project, edit)


def _apply_operation(
    project: Project,
    operation: GraphEditOperation,
) -> Project:
    from .project_edits import (
        CreateMediaBinEdit,
        DeleteMediaBinEdit,
        ImportAnimationResourceEdit,
        ImportMediaAssetsEdit,
        MoveMediaAssetsToBinEdit,
        MoveMediaBinEdit,
        RelinkMediaAssetEdit,
        RemoveAnimationResourceEdit,
        RemoveMediaAssetEdit,
        RenameMediaBinEdit,
        ReplaceMediaAssetEdit,
        ReselectMediaStreamsEdit,
        SetAssetMediaValidationEdit,
        SetAssetUserMetadataEdit,
    )

    if isinstance(operation, ImportAnimationResourceEdit):
        candidate = project._clone_for_edit()
        candidate.add_animation_resource(operation.resource)
        candidate.validate()
        return candidate
    if isinstance(operation, RemoveAnimationResourceEdit):
        candidate = project._clone_for_edit()
        candidate.remove_animation_resource(operation.resource_id)
        candidate.validate()
        return candidate
    if isinstance(operation, ImportMediaAssetsEdit):
        candidate = project._clone_for_edit()
        candidate._replace_assets((*candidate.assets, *operation.assets))
        candidate.validate()
        return candidate
    if isinstance(operation, RemoveMediaAssetEdit):
        candidate = project._clone_for_edit()
        candidate.remove_asset(operation.asset_id)
        candidate.validate()
        return candidate
    if isinstance(operation, CreateMediaBinEdit):
        candidate = project._clone_for_edit()
        candidate.add_media_bin(operation.media_bin)
        candidate.validate()
        return candidate
    if isinstance(operation, RenameMediaBinEdit):
        candidate = project._clone_for_edit()
        candidate.rename_media_bin(operation.bin_id, operation.name)
        candidate.validate()
        return candidate
    if isinstance(operation, MoveMediaBinEdit):
        candidate = project._clone_for_edit()
        candidate.move_media_bin(operation.bin_id, operation.parent_id)
        candidate.validate()
        return candidate
    if isinstance(operation, DeleteMediaBinEdit):
        candidate = project._clone_for_edit()
        candidate.remove_media_bin(operation.bin_id)
        candidate.validate()
        return candidate
    if isinstance(operation, MoveMediaAssetsToBinEdit):
        candidate = project._clone_for_edit()
        candidate.move_assets_to_bin(operation.asset_ids, operation.bin_id)
        candidate.validate()
        return candidate
    if isinstance(operation, SetAssetUserMetadataEdit):
        candidate = project._clone_for_edit()
        candidate.set_asset_user_metadata(
            operation.asset_id, operation.user_metadata
        )
        candidate.validate()
        return candidate
    if isinstance(operation, RelinkMediaAssetEdit):
        candidate = project._clone_for_edit()
        current = candidate.get_asset(operation.asset_id)
        candidate._replace_asset(
            asset_id=operation.asset_id,
            replacement=Asset(
                id=current.id,
                name=current.name,
                semantic_media_target=operation.semantic_media_target,
                streams=current.streams,
                expected_media_baseline=current.expected_media_baseline,
                confirmed_stream_ids=current.confirmed_stream_ids,
                metadata=current.metadata,
                media_bin_id=current.media_bin_id,
                user_metadata=current.user_metadata,
            ),
        )
        candidate.validate()
        return candidate
    if isinstance(operation, ReplaceMediaAssetEdit):
        candidate = project._clone_for_edit()
        current = candidate.get_asset(operation.asset_id)
        if tuple(stream.id for stream in operation.streams) != tuple(
            stream.id for stream in current.streams
        ) or tuple(stream.binding for stream in operation.streams) != tuple(
            stream.binding for stream in current.streams
        ):
            raise ValueError(
                "ReplaceMediaAssetEdit must preserve stream IDs and bindings"
            )
        candidate._replace_asset(
            asset_id=operation.asset_id,
            replacement=Asset(
                id=current.id,
                name=current.name,
                semantic_media_target=operation.semantic_media_target,
                streams=operation.streams,
                expected_media_baseline=operation.expected_media_baseline,
                confirmed_stream_ids=current.confirmed_stream_ids,
                metadata=current.metadata,
                media_bin_id=current.media_bin_id,
                user_metadata=current.user_metadata,
            ),
        )
        candidate.validate()
        return candidate
    if isinstance(operation, ReselectMediaStreamsEdit):
        candidate = project._clone_for_edit()
        current = candidate.get_asset(operation.asset_id)
        if tuple(stream.id for stream in operation.streams) != tuple(
            stream.id for stream in current.streams
        ):
            raise ValueError(
                "ReselectMediaStreamsEdit must preserve Core stream IDs"
            )
        candidate._replace_asset(
            asset_id=operation.asset_id,
            replacement=Asset(
                id=current.id,
                name=current.name,
                semantic_media_target=current.semantic_media_target,
                streams=operation.streams,
                expected_media_baseline=operation.expected_media_baseline,
                confirmed_stream_ids=operation.confirmed_stream_ids,
                metadata=current.metadata,
                media_bin_id=current.media_bin_id,
                user_metadata=current.user_metadata,
            ),
        )
        candidate.validate()
        return candidate
    if isinstance(operation, SetAssetMediaValidationEdit):
        candidate = project._clone_for_edit()
        current = candidate.get_asset(operation.asset_id)
        candidate._replace_asset(
            asset_id=operation.asset_id,
            replacement=Asset(
                id=current.id,
                name=current.name,
                semantic_media_target=current.semantic_media_target,
                streams=(
                    current.streams
                    if operation.streams is None
                    else operation.streams
                ),
                expected_media_baseline=(
                    current.expected_media_baseline
                    if operation.streams is None
                    else operation.expected_media_baseline
                ),
                confirmed_stream_ids=current.confirmed_stream_ids,
                metadata=current.metadata,
                media_bin_id=current.media_bin_id,
                user_metadata=current.user_metadata,
                validation=operation.validation,
            ),
        )
        candidate.validate()
        return candidate
    if isinstance(operation, AppendClipsEdit):
        return append_clip(
            project=project,
            components=operation.components,
            clip_id=operation.clip_id,
            name=operation.name,
            track_id=operation.track_id,
            primary_element_id=operation.primary_element_id,
        ).project
    if isinstance(operation, PasteClipsEdit):
        return build_paste_candidate(project, operation)
    if isinstance(operation, PlaceClipsEdit):
        return place_clip(
            project=project,
            components=operation.components,
            clip_id=operation.clip_id,
            name=operation.name,
            at=operation.at,
            track_id=operation.track_id,
            primary_element_id=operation.primary_element_id,
        ).project
    if isinstance(operation, InsertClipsEdit):
        return insert_clip(
            project=project,
            components=operation.components,
            clip_id=operation.clip_id,
            name=operation.name,
            at=operation.at,
            track_id=operation.track_id,
            shift_track_ids=operation.shift_track_ids,
            primary_element_id=operation.primary_element_id,
        ).project
    if isinstance(operation, OverwriteClipsEdit):
        return overwrite_clip(
            project=project,
            components=operation.components,
            clip_id=operation.clip_id,
            name=operation.name,
            at=operation.at,
            track_id=operation.track_id,
            split_identities=operation.split_identities,
            primary_element_id=operation.primary_element_id,
        ).project
    if isinstance(operation, DetachClipEdit):
        return detach_clip(
            project=project,
            clip_id=operation.clip_id,
            element_ids=operation.element_ids,
            new_clip_ids=operation.new_clip_ids,
            new_track_ids=operation.new_track_ids,
            new_track_names=operation.new_track_names,
        ).project
    if isinstance(
        operation,
        (
            MoveClipEdit,
            MoveClipsEdit,
            TrimClipStartEdit,
            TrimClipEndEdit,
            RippleTrimClipStartEdit,
            RippleTrimClipEndEdit,
            RollTrimEdit,
            SlipClipEdit,
            SlideClipEdit,
            SplitClipEdit,
            DeleteClipEdit,
        ),
    ):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        if isinstance(operation, MoveClipsEdit):
            moved_ids = {move.clip_id for move in operation.moves}
            before_order = tuple(track.id for track in editor.timeline.tracks)
            before_location = {
                item.id: track.id
                for track in editor.timeline.tracks
                for item in track.items
                if item.id in moved_ids
            }
            editor.move_clips(
                tuple(
                    (move.clip_id, move.target_track_id, move.at)
                    for move in operation.moves
                )
            )
            _remove_emptied_move_sources(
                editor,
                before_order=before_order,
                before_location=before_location,
                moved_ids=moved_ids,
            )
        elif isinstance(operation, MoveClipEdit):
            editor.move_clip(
                operation.clip_id,
                target_track_id=operation.target_track_id,
                at=operation.at,
            )
        elif isinstance(operation, TrimClipStartEdit):
            editor.trim_clip_start(operation.clip_id, operation.new_start)
        elif isinstance(operation, TrimClipEndEdit):
            editor.trim_clip_end(operation.clip_id, operation.new_end)
        elif isinstance(operation, RippleTrimClipStartEdit):
            editor.ripple_trim_clip_start(
                operation.clip_id,
                operation.new_start,
                sync_locked_track_ids=_shift_track_ids(
                    editor.timeline,
                    operation.clip_id,
                    operation.shift_track_ids,
                ),
            )
        elif isinstance(operation, RippleTrimClipEndEdit):
            editor.ripple_trim_clip_end(
                operation.clip_id,
                operation.new_end,
                sync_locked_track_ids=_shift_track_ids(
                    editor.timeline,
                    operation.clip_id,
                    operation.shift_track_ids,
                ),
            )
        elif isinstance(operation, RollTrimEdit):
            left = editor.timeline.get_clip(operation.clip_id)
            editor.roll_trim(
                operation.clip_id,
                left.timeline_range.end + operation.delta,
            )
        elif isinstance(operation, SlipClipEdit):
            editor.slip_clip(operation.clip_id, operation.delta)
        elif isinstance(operation, SlideClipEdit):
            editor.slide_clip(operation.clip_id, operation.delta)
        elif isinstance(operation, SplitClipEdit):
            editor.split_clip(
                operation.clip_id,
                operation.at,
                new_clip_id=operation.new_clip_id,
                new_element_ids=operation.new_element_ids,
            )
        else:
            editor.remove_clip(operation.clip_id)
        candidate.validate()
        return candidate
    if isinstance(
        operation,
        (
            AddGraphicsTrackEdit,
            InsertGraphicsObjectsEdit,
            SetGraphicsObjectEdit,
            SetGraphicsFadeEdit,
            SetGraphicsTextAnimationEdit,
            MoveGraphicsObjectEdit,
            TrimGraphicsObjectStartEdit,
            TrimGraphicsObjectEndEdit,
            SplitGraphicsObjectEdit,
            DuplicateGraphicsObjectEdit,
            RemoveGraphicsObjectsEdit,
        ),
    ):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        if isinstance(operation, AddGraphicsTrackEdit):
            editor.add_track(
                track_id=operation.track_id,
                name=operation.name,
                kind=TrackKind.GRAPHICS,
                graphics=GraphicsTrack(operation.objects),
            )
        else:
            track = candidate.timeline.get_track(operation.track_id)
            graphics = _require_graphics_payload(track)
            updated = _apply_graphics_operation(graphics, operation)
            editor.replace_graphics(operation.track_id, updated)
        candidate.validate()
        return candidate
    if isinstance(
        operation,
        (
            RenameTrackEdit,
            ReorderTrackEdit,
            SetTrackLockEdit,
            SetTrackSyncLockEdit,
            SetTrackMuteEdit,
            SetTrackSoloEdit,
            SetElementMuteEdit,
            SetMainMediaTrackEdit,
            AddTrackEdit,
            RemoveTrackEdit,
            AddCaptionTrackEdit,
            RemoveCaptionTrackEdit,
            SetMainCaptionTrackEdit,
            SetCaptionLanguageEdit,
            SetCaptionStyleEdit,
            ReplaceCaptionFontEdit,
            InsertCaptionCuesEdit,
            SetCaptionCueEdit,
            RemoveCaptionCuesEdit,
            SplitCaptionCueEdit,
            MergeCaptionCuesEdit,
        ),
    ):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        if isinstance(operation, RenameTrackEdit):
            editor.rename_track(operation.track_id, operation.name)
        elif isinstance(operation, ReorderTrackEdit):
            editor.reorder_track(operation.track_id, operation.to_index)
        elif isinstance(operation, SetTrackLockEdit):
            editor.set_track_locked(operation.track_id, operation.locked)
        elif isinstance(operation, SetTrackSyncLockEdit):
            editor.set_track_sync_locked(
                operation.track_id, operation.sync_locked
            )
        elif isinstance(operation, SetTrackMuteEdit):
            editor.set_track_muted(operation.track_id, operation.muted)
        elif isinstance(operation, SetTrackSoloEdit):
            editor.set_track_soloed(operation.track_id, operation.soloed)
        elif isinstance(operation, SetElementMuteEdit):
            editor.set_element_muted(
                operation.clip_id, operation.element_id, operation.muted
            )
        elif isinstance(operation, AddTrackEdit):
            editor.add_track(
                track_id=operation.track_id,
                name=operation.name,
                kind=operation.kind,
            )
        elif isinstance(operation, RemoveTrackEdit):
            track = candidate.timeline.get_track(operation.track_id)
            if track.locked:
                raise CoreError(
                    ErrorCode.TRACK_LOCKED,
                    "Locked Track cannot be removed",
                    entity_id=track.id,
                    path=(
                        f"timelines.{candidate.timeline.id}"
                        f".tracks.{track.id}"
                    ),
                    details={
                        "reason": "track_locked",
                        "operation": "remove_track",
                        "track_id": track.id,
                    },
                )
            editor.remove_track(operation.track_id)
        elif isinstance(operation, AddCaptionTrackEdit):
            editor.add_track(
                track_id=operation.track_id,
                name=operation.name,
                kind=TrackKind.CAPTION,
                caption=CaptionTrack(
                    operation.language,
                    operation.style,
                    operation.cues,
                ),
            )
        elif isinstance(operation, RemoveCaptionTrackEdit):
            editor.remove_caption_track(
                operation.track_id,
                main_caption_track_id=operation.main_caption_track_id,
                clears_main_caption_track=operation.clears_main_caption_track,
            )
        elif isinstance(operation, SetMainCaptionTrackEdit):
            editor.set_main_caption_track(operation.track_id)
        elif isinstance(operation, SetCaptionLanguageEdit):
            track = candidate.timeline.get_track(operation.track_id)
            _require_caption_payload(track)
            editor.replace_caption(
                operation.track_id,
                track.caption.with_language(operation.language),
            )
        elif isinstance(operation, SetCaptionStyleEdit):
            track = candidate.timeline.get_track(operation.track_id)
            _require_caption_payload(track)
            editor.replace_caption(
                operation.track_id,
                track.caption.with_style(operation.style),
            )
        elif isinstance(operation, ReplaceCaptionFontEdit):
            for track_id in operation.track_ids:
                track = candidate.timeline.get_track(track_id)
                caption = _require_caption_payload(track)
                editor.replace_caption(
                    track_id,
                    caption.with_style(
                        replace(caption.style, font=operation.font)
                    ),
                )
        elif isinstance(operation, InsertCaptionCuesEdit):
            track = candidate.timeline.get_track(operation.track_id)
            caption = _require_caption_payload(track)
            editor.replace_caption(
                operation.track_id,
                caption.with_cues((*caption.cues, *operation.cues)),
            )
        elif isinstance(operation, SetCaptionCueEdit):
            track = candidate.timeline.get_track(operation.track_id)
            caption = _require_caption_payload(track)
            editor.replace_caption(
                operation.track_id,
                caption.replace_cue(operation.cue),
            )
        elif isinstance(operation, RemoveCaptionCuesEdit):
            track = candidate.timeline.get_track(operation.track_id)
            caption = _require_caption_payload(track)
            remaining = caption
            for cue_id in operation.cue_ids:
                remaining = remaining.remove_cue(cue_id)
            editor.replace_caption(operation.track_id, remaining)
        elif isinstance(operation, SplitCaptionCueEdit):
            track = candidate.timeline.get_track(operation.track_id)
            caption = _require_caption_payload(track)
            cue = caption.cue(operation.cue_id)
            if not (cue.start < operation.at < cue.end):
                raise CoreError(
                    ErrorCode.INVALID_TIME_RANGE,
                    "Caption split point must fall inside the cue",
                    entity_id=cue.id,
                    path=f"caption.cues.{cue.id}",
                    details={"reason": "caption_split_outside_cue"},
                )
            left = CaptionCue(
                cue.id,
                operation.left_text,
                TimeRange.from_start_end(cue.start, operation.at),
            )
            right = CaptionCue(
                operation.right_cue_id,
                operation.right_text,
                TimeRange.from_start_end(operation.at, cue.end),
            )
            editor.replace_caption(
                operation.track_id,
                caption.with_cues(
                    (
                        *(value for value in caption.cues if value.id != cue.id),
                        left,
                        right,
                    )
                ),
            )
        elif isinstance(operation, MergeCaptionCuesEdit):
            track = candidate.timeline.get_track(operation.track_id)
            caption = _require_caption_payload(track)
            first = caption.cue(operation.first_cue_id)
            second = caption.cue(operation.second_cue_id)
            if second.start < first.start:
                first, second = second, first
            merged = CaptionCue(
                first.id,
                operation.text,
                TimeRange.from_start_end(first.start, max(first.end, second.end)),
            )
            editor.replace_caption(
                operation.track_id,
                caption.with_cues(
                    (
                        *(
                            value
                            for value in caption.cues
                            if value.id not in {first.id, second.id}
                        ),
                        merged,
                    )
                ),
            )
        else:
            editor.set_main_media_track(operation.track_id)
            if (
                operation.track_id is not None
                and operation.track_id != project.sequence.main_media_track_id
            ):
                track = candidate.timeline.get_track(operation.track_id)
                at = Time.zero()
                moves: list[tuple[EntityId, EntityId, Time]] = []
                for clip in sorted(
                    track.items, key=lambda item: item.timeline_range.start
                ):
                    if clip.timeline_range.start != at:
                        moves.append((clip.id, track.id, at))
                    at += clip.timeline_range.duration
                editor.move_clips(moves)
        candidate.validate()
        return candidate
    if isinstance(operation, SetAudioElementEffectsEdit):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        editor.set_audio_element_effects(
            operation.clip_id, operation.element_id, operation.effects
        )
        candidate.validate()
        return candidate
    if isinstance(operation, SetProgramAudioLimiterEdit):
        candidate = project._clone_for_edit()
        candidate._replace_program_settings(
            replace(
                candidate.sequence.program_settings,
                audio_limiter=operation.limiter,
            )
        )
        candidate.validate()
        return candidate
    if isinstance(operation, (SetAudioElementMixEdit, SetTrackAudioLevelEdit)):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        if isinstance(operation, SetAudioElementMixEdit):
            editor.set_audio_element_mix(
                operation.clip_id, operation.element_id, operation.mix
            )
        else:
            editor.set_track_audio_level(operation.track_id, operation.level_db)
        candidate.validate()
        return candidate
    if isinstance(
        operation,
        (
            SetClipTransformEdit,
            SetClipMirrorEdit,
            SetClipOpacityEdit,
            SetClipBlendModeEdit,
        ),
    ):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        _apply_clip_compositing(editor, operation)
        candidate.validate()
        return candidate
    if isinstance(operation, SetClipAudioFadeEdit):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        _apply_clip_audio_fade(editor, operation)
        candidate.validate()
        return candidate
    if isinstance(operation, SetClipSpeedEdit):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        _apply_clip_speed(editor, operation)
        candidate.validate()
        return candidate
    if isinstance(operation, CreateFreezeFrameEdit):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        _apply_create_freeze_frame(editor, operation)
        candidate.validate()
        return candidate
    if isinstance(operation, SetClipColorEdit):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        _apply_clip_color(editor, operation)
        candidate.validate()
        return candidate
    if isinstance(operation, SetClipLutEdit):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        _apply_clip_lut(editor, operation)
        candidate.validate()
        return candidate
    if isinstance(operation, SetSequenceCoverFrameEdit):
        candidate = project._clone_for_edit()
        candidate.set_cover_frame(operation.cover_frame)
        candidate.validate()
        return candidate
    if isinstance(
        operation,
        (
            SetVideoColorInterpretationEdit,
            RemoveVideoColorInterpretationEdit,
        ),
    ):
        candidate = project._clone_for_edit()
        if isinstance(operation, SetVideoColorInterpretationEdit):
            candidate.set_color_interpretation(operation.interpretation)
        else:
            candidate.remove_color_interpretation(
                operation.asset_id, operation.stream_id
            )
        candidate.validate()
        return candidate
    if isinstance(
        operation,
        (
            AddClipEffectEdit,
            SetClipEffectParamsEdit,
            SetClipEffectRangeEdit,
            SetClipEffectEnabledEdit,
            MoveClipEffectEdit,
            SetClipEffectMaskEdit,
            RemoveClipEffectMaskEdit,
            RemoveClipEffectEdit,
        ),
    ):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        _apply_clip_effects(editor, operation)
        candidate.validate()
        return candidate
    if isinstance(
        operation,
        (
            AddClipKeyframeEdit,
            AddClipKeyframesEdit,
            UpdateClipKeyframeEdit,
            MoveClipKeyframeEdit,
            SetClipKeyframeInterpolationEdit,
            RemoveClipKeyframeEdit,
            ResetClipCompositingEdit,
        ),
    ):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        _apply_clip_keyframes(editor, operation)
        candidate.validate()
        return candidate
    if isinstance(
        operation,
        (
            AddTimelineTransitionEdit,
            UpdateTimelineTransitionEdit,
            RemoveTimelineTransitionEdit,
        ),
    ):
        candidate = project._clone_for_edit()
        editor = candidate.edit_timeline(candidate.sequence.timeline_id)
        current = editor.timeline
        transitions = list(current.transitions)
        target_transition = (
            operation.transition
            if isinstance(operation, (AddTimelineTransitionEdit, UpdateTimelineTransitionEdit))
            else current.get_transition(operation.transition_id)
        )
        target_track = current.get_track(target_transition.track_id)
        if target_track.locked:
            raise CoreError(
                ErrorCode.TRACK_LOCKED,
                "Locked Track cannot add, update or remove a transition",
                entity_id=target_track.id,
                path=f"timelines.{current.id}.tracks.{target_track.id}",
                details={
                    "reason": "track_locked",
                    "operation": type(operation).__name__,
                },
            )
        if isinstance(operation, AddTimelineTransitionEdit):
            if any(
                item.id == operation.transition.id for item in transitions
            ):
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Transition ID already exists in this Timeline",
                    entity_id=operation.transition.id,
                    path=f"transitions.{operation.transition.id}",
                )
            transitions.append(operation.transition)
        elif isinstance(operation, UpdateTimelineTransitionEdit):
            found = False
            for index, item in enumerate(transitions):
                if item.id == operation.transition.id:
                    transitions[index] = operation.transition
                    found = True
                    break
            if not found:
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "Timeline transition was not found",
                    entity_id=operation.transition.id,
                    path=f"transitions.{operation.transition.id}",
                    details={"entity_type": "transition"},
                )
        else:
            before = len(transitions)
            transitions = [
                item
                for item in transitions
                if item.id != operation.transition_id
            ]
            if len(transitions) == before:
                raise CoreError(
                    ErrorCode.ENTITY_NOT_FOUND,
                    "Timeline transition was not found",
                    entity_id=operation.transition_id,
                    path=f"transitions.{operation.transition_id}",
                    details={"entity_type": "transition"},
                )
        updated = Timeline(
            current.id,
            current.name,
            current.tracks,
            current.metadata,
            transitions=tuple(transitions),
        )
        candidate._replace_timeline(updated)
        candidate.validate()
        return candidate
    if isinstance(operation, ReplaceProgramSettingsEdit):
        candidate = project._clone_for_edit()
        candidate._replace_program_settings(operation.program_settings)
        candidate.validate()
        return candidate
    if isinstance(
        operation,
        (
            AddSequenceMarkerEdit,
            MoveSequenceMarkerEdit,
            RenameSequenceMarkerEdit,
            RecolorSequenceMarkerEdit,
            DeleteSequenceMarkerEdit,
        ),
    ):
        candidate = project._clone_for_edit()
        markers = candidate.sequence.markers
        if isinstance(operation, AddSequenceMarkerEdit):
            updated = (*markers, operation.marker)
        elif isinstance(operation, DeleteSequenceMarkerEdit):
            updated = tuple(
                marker for marker in markers if marker.id != operation.marker_id
            )
            _require_marker_found(markers, updated, operation.marker_id)
        else:
            updated = tuple(
                _updated_marker(marker, operation) for marker in markers
            )
            _require_marker_found(markers, updated, operation.marker_id)
        candidate._replace_sequence_markers(updated)
        candidate.validate()
        return candidate
    raise CoreError(
        ErrorCode.INVALID_OPERATION,
        "Unsupported composite edit operation",
        details={"value_type": type(operation).__name__},
    )




def _require_graphics_payload(track: Track) -> GraphicsTrack:
    if track.graphics is None:
        raise CoreError(
            ErrorCode.TRACK_TYPE_MISMATCH,
            "Graphics edit requires a Title/Graphics Track",
            entity_id=track.id,
            details={"track_kind": track.kind.value},
        )
    return track.graphics


def _apply_graphics_operation(
    graphics: GraphicsTrack,
    operation: GraphEditOperation,
) -> GraphicsTrack:
    """Return the object set one graphics operation publishes.

    Every branch resolves the target object by identity first, so an unknown id
    is a typed rejection and nothing is partially applied. The payload value
    objects revalidate non-overlap, Fade capacity and kind-specific structure, so
    an illegal result never reaches the Timeline.
    """

    if isinstance(operation, InsertGraphicsObjectsEdit):
        return graphics.with_objects((*graphics.objects, *operation.objects))
    if isinstance(operation, SetGraphicsObjectEdit):
        return graphics.replace_object(operation.object)
    if isinstance(operation, RemoveGraphicsObjectsEdit):
        remaining = graphics
        for object_id in operation.object_ids:
            remaining = remaining.remove_object(object_id)
        return remaining
    if isinstance(operation, SetGraphicsFadeEdit):
        item = graphics.object(operation.object_id)
        return graphics.replace_object(item.with_fade(operation.fade))
    if isinstance(operation, SetGraphicsTextAnimationEdit):
        item = graphics.object(operation.object_id)
        if not hasattr(item, "with_text_animation"):
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "A Graphic object has no text to animate",
                entity_id=item.id,
                path=f"graphics.objects.{item.id}.text_animation",
                details={"reason": "graphics_text_animation_requires_text"},
            )
        return graphics.replace_object(
            item.with_text_animation(operation.animation)
        )
    if isinstance(operation, MoveGraphicsObjectEdit):
        item = graphics.object(operation.object_id)
        return graphics.replace_object(
            item.with_timeline_range(
                TimeRange(operation.at, item.timeline_range.duration)
            )
        )
    if isinstance(operation, DuplicateGraphicsObjectEdit):
        item = graphics.object(operation.object_id)
        copy = item.with_identity(operation.new_object_id).with_timeline_range(
            TimeRange(operation.at, item.timeline_range.duration)
        )
        return graphics.with_objects((*graphics.objects, copy))
    if isinstance(operation, TrimGraphicsObjectStartEdit):
        item = graphics.object(operation.object_id)
        # A graphics object has no source window, so its start may be trimmed
        # inwards or extended outwards; only a non-empty range is required.
        if not (Time.zero() <= operation.at < item.timeline_range.end):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Graphics trim start must stay before the object end",
                entity_id=item.id,
                path=f"graphics.objects.{item.id}.timeline_range.start",
                details={"reason": "graphics_trim_outside_object"},
            )
        return graphics.replace_object(
            item.with_timeline_range(
                TimeRange.from_start_end(
                    operation.at, item.timeline_range.end
                )
            )
        )
    if isinstance(operation, TrimGraphicsObjectEndEdit):
        item = graphics.object(operation.object_id)
        if not (operation.at > item.timeline_range.start):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Graphics trim end must stay after the object start",
                entity_id=item.id,
                path=f"graphics.objects.{item.id}.timeline_range.end",
                details={"reason": "graphics_trim_outside_object"},
            )
        return graphics.replace_object(
            item.with_timeline_range(
                TimeRange.from_start_end(
                    item.timeline_range.start, operation.at
                )
            )
        )
    if isinstance(operation, SplitGraphicsObjectEdit):
        item = graphics.object(operation.object_id)
        if not (
            item.timeline_range.start
            < operation.at
            < item.timeline_range.end
        ):
            raise CoreError(
                ErrorCode.INVALID_TIME_RANGE,
                "Graphics split point must fall inside the object",
                entity_id=item.id,
                path=f"graphics.objects.{item.id}",
                details={"reason": "graphics_split_outside_object"},
            )
        fade = item.fade
        inside_fade_in = (
            fade.fade_in > Time.zero()
            and operation.at < item.timeline_range.start + fade.fade_in
        )
        inside_fade_out = (
            fade.fade_out > Time.zero()
            and operation.at > item.timeline_range.end - fade.fade_out
        )
        if inside_fade_in or inside_fade_out:
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "Splitting inside a Fade window cannot preserve the per-frame "
                "Fade result",
                entity_id=item.id,
                path=f"graphics.objects.{item.id}.fade",
                details={
                    "reason": "graphics_split_inside_fade",
                    "at": repr(operation.at),
                },
            )
        animation = getattr(item, "text_animation", None)
        if animation is not None and operation.at < (
            item.timeline_range.start + animation.duration
        ):
            raise CoreError(
                ErrorCode.INVALID_OPERATION,
                "Splitting inside a text animation window cannot preserve the "
                "per-frame reveal result",
                entity_id=item.id,
                path=f"graphics.objects.{item.id}.text_animation",
                details={
                    "reason": "graphics_split_inside_text_animation",
                    "at": repr(operation.at),
                },
            )
        left = item.with_timeline_range(
            TimeRange.from_start_end(item.timeline_range.start, operation.at)
        ).with_fade(GraphicsFade(fade.fade_in, Time.zero()))
        right = item.with_identity(operation.right_object_id)
        if animation is not None:
            # Cleared before the trimmed value is built: the right half may be
            # shorter than the animation, and a copied reveal would restart.
            right = right.with_text_animation(None)
        right = right.with_timeline_range(
            TimeRange.from_start_end(operation.at, item.timeline_range.end)
        ).with_fade(GraphicsFade(Time.zero(), fade.fade_out))
        if animation is not None:
            # The left half keeps the reveal (which already finished before the
            # split); the right half starts its own visible range and therefore
            # must not restart a copied reveal.
            left = left.with_text_animation(animation)
        return graphics.with_objects(
            (
                *(value for value in graphics.objects if value.id != item.id),
                left,
                right,
            )
        )
    raise CoreError(
        ErrorCode.INVALID_OPERATION,
        "Unsupported graphics edit operation",
        details={"value_type": type(operation).__name__},
    )


def _default_operation_name(operation: object) -> str:
    """Return the fallback history name for one supported operation."""

    name = _DEFAULT_NAMES.get(type(operation))
    if name is not None:
        return name
    from .project_edits import (
        CreateMediaBinEdit,
        DeleteMediaBinEdit,
        ImportAnimationResourceEdit,
        ImportMediaAssetsEdit,
        MoveMediaAssetsToBinEdit,
        MoveMediaBinEdit,
        RelinkMediaAssetEdit,
        RemoveAnimationResourceEdit,
        RemoveMediaAssetEdit,
        RenameMediaBinEdit,
        ReplaceMediaAssetEdit,
        ReselectMediaStreamsEdit,
        SetAssetMediaValidationEdit,
        SetAssetUserMetadataEdit,
    )

    return {
        ImportAnimationResourceEdit: "Import Animation Resource",
        RemoveAnimationResourceEdit: "Remove Animation Resource",
        ImportMediaAssetsEdit: "Import Media Assets",
        RemoveMediaAssetEdit: "Remove Media Asset",
        RelinkMediaAssetEdit: "Relink Media Asset",
        ReplaceMediaAssetEdit: "Replace Media Asset",
        ReselectMediaStreamsEdit: "Reselect Media Streams",
        CreateMediaBinEdit: "Create Media Bin",
        RenameMediaBinEdit: "Rename Media Bin",
        MoveMediaBinEdit: "Move Media Bin",
        DeleteMediaBinEdit: "Delete Media Bin",
        MoveMediaAssetsToBinEdit: "Organize Media Assets",
        SetAssetUserMetadataEdit: "Edit Asset Metadata",
        SetAssetMediaValidationEdit: "Update Media Validation",
    }.get(type(operation), "Edit Project")


def _is_supported_graph_operation(operation: object) -> bool:
    """Accept composite graph edits plus the model-independent Asset edits."""

    from .project_edits import (
        CreateMediaBinEdit,
        DeleteMediaBinEdit,
        ImportAnimationResourceEdit,
        ImportMediaAssetsEdit,
        MoveMediaAssetsToBinEdit,
        MoveMediaBinEdit,
        RelinkMediaAssetEdit,
        RemoveAnimationResourceEdit,
        RemoveMediaAssetEdit,
        RenameMediaBinEdit,
        ReplaceMediaAssetEdit,
        ReselectMediaStreamsEdit,
        SetAssetMediaValidationEdit,
        SetAssetUserMetadataEdit,
    )

    return isinstance(
        operation,
        (
            *GraphEditOperation.__args__,
            ImportAnimationResourceEdit,
            RemoveAnimationResourceEdit,
            ImportMediaAssetsEdit,
            RemoveMediaAssetEdit,
            RelinkMediaAssetEdit,
            ReplaceMediaAssetEdit,
            ReselectMediaStreamsEdit,
            CreateMediaBinEdit,
            RenameMediaBinEdit,
            SetAssetMediaValidationEdit,
            MoveMediaBinEdit,
            DeleteMediaBinEdit,
            MoveMediaAssetsToBinEdit,
            SetAssetUserMetadataEdit,
        ),
    )


def _validate_batch_new_track_usage(operations: Sequence[GraphEditOperation]) -> None:
    """Reject a batch that creates a Track no operation in the same batch uses.

    One product request (``AddTrack`` + ``Move``/``Place``) must create only the
    Tracks its own commit targets. An unused created Track would be a silent
    second writer and is rejected before any candidate is built.
    """

    created = {
        operation.track_id
        for operation in operations
        if isinstance(operation, (AddTrackEdit, AddCaptionTrackEdit))
    }
    if not created:
        return
    places_or_moves = any(
        isinstance(
            operation,
            (
                AppendClipsEdit,
                PlaceClipsEdit,
                InsertClipsEdit,
                OverwriteClipsEdit,
                MoveClipEdit,
                MoveClipsEdit,
            ),
        )
        for operation in operations
    )
    if not places_or_moves:
        return
    used: set[EntityId] = {
        operation.track_id
        for operation in operations
        if isinstance(operation, AddCaptionTrackEdit)
    }
    for operation in operations:
        if isinstance(
            operation,
            (
                InsertCaptionCuesEdit,
                SetCaptionLanguageEdit,
                SetCaptionStyleEdit,
                SetCaptionCueEdit,
                RemoveCaptionCuesEdit,
                SplitCaptionCueEdit,
                MergeCaptionCuesEdit,
            ),
        ):
            used.add(operation.track_id)
        if isinstance(operation, ReplaceCaptionFontEdit):
            used.update(operation.track_ids)
        if isinstance(
            operation,
            (AppendClipsEdit, PlaceClipsEdit, InsertClipsEdit, OverwriteClipsEdit),
        ):
            if operation.track_id is not None:
                used.add(operation.track_id)
        if isinstance(operation, MoveClipEdit):
            used.add(operation.target_track_id)
        if isinstance(operation, MoveClipsEdit):
            for move in operation.moves:
                used.add(move.target_track_id)
    unused = created - used
    if unused:
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "A Track created in this request must be used by the same request",
            details={"unused_track_ids": sorted(unused)},
        )


def build_transaction_for_operations(
    *,
    project: Project,
    session_id: EntityId,
    expected_project_revision: int,
    operations: Sequence[GraphEditOperation],
    name: str,
    impact_summary: Sequence[str] = (),
    origin: ProjectMutationOrigin = ProjectMutationOrigin.MANUAL,
    transaction_id: EntityId | None = None,
) -> ProjectMutationTransaction:
    """Build the one-transaction change set for one ordered operation batch.

    A single product request (for example ``AddTrack`` + ``Place``) applies all
    operations to one candidate clone and emits the exact before/after changes
    as **one** history entry. A rejected operation raises before any change is
    recorded, so the caller's Project is untouched.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    next_project = build_edit_candidate(project, operations)
    return _transaction_for_candidate(
        project=project,
        next_project=next_project,
        session_id=session_id,
        expected_project_revision=expected_project_revision,
        name=name,
        impact_summary=impact_summary,
        origin=origin,
        transaction_id=transaction_id,
        fallback_name=None,
    )


def build_edit_candidate(
    project: Project,
    operations: Sequence[GraphEditOperation],
) -> Project:
    """Build the exact isolated Project one ordered operation batch produces.

    This is the candidate owner of a multi-operation product request: the
    transaction that commits the batch and every reader that must show the
    result *before* committing (for example an isolated candidate preview) use
    this same value, so what a user reviews and what is committed cannot
    describe different graphs. It never mutates the input Project and never
    records history.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    ops = tuple(operations)
    if not ops:
        raise ValueError("operations must be non-empty")
    if any(not _is_supported_graph_operation(op) for op in ops):
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "operations must contain only composite edit operations",
            details={
                "value_types": sorted({type(op).__name__ for op in ops})
            },
        )
    _validate_batch_new_track_usage(ops)
    next_project = project
    deleted_track_ids: set[EntityId] = set()
    for operation in ops:
        if isinstance(operation, DeleteClipEdit):
            deleted_track_ids.update(
                track.id
                for track in next_project.timeline.tracks
                if any(item.id == operation.clip_id for item in track.items)
            )
        next_project = _apply_operation(next_project, operation)
    if deleted_track_ids:
        next_project = _clear_empty_tracks_after_delete(
            next_project, deleted_track_ids
        )
    try:
        validate_timeline_transitions(
            next_project.timeline,
            edit_rate=next_project.sequence.program_settings.edit_rate,
            assets={asset.id: asset for asset in next_project.assets},
        )
    except CoreError as error:
        if error.details.get("reason") != "transition_conflict":
            raise
        raise CoreError(
            ErrorCode.INVALID_OPERATION,
            "The edit would break an existing transition",
            path="transitions",
            details={
                "reason": "transition_conflict",
                "transition_ids": error.details.get(
                    "transition_ids", []
                ),
                "issues": error.details.get("issues", []),
            },
        ) from error
    return next_project


def _clear_empty_tracks_after_delete(
    project: Project,
    deleted_track_ids: set[EntityId],
) -> Project:
    """Remove tracks emptied by deletion in the same history entry.

    If no Clips remain, also clear unrelated empty tracks (TE-REQ-017).
    Caption cues and graphics objects always protect their owning tracks.
    The timeline editor clears removed main-track identities atomically.
    """

    has_clips = any(track.items for track in project.timeline.tracks)
    empty = tuple(
        track
        for track in project.timeline.tracks
        if not track.items
        and not track.caption_cues
        and not track.graphics_objects
        and (not has_clips or track.id in deleted_track_ids)
    )
    if not empty:
        return project
    candidate = project._clone_for_edit()
    editor = candidate.edit_timeline(candidate.sequence.timeline_id)
    for track in empty:
        if track.kind is TrackKind.CAPTION:
            editor.remove_caption_track(
                track.id,
                clears_main_caption_track=(
                    candidate.sequence.main_caption_track_id == track.id
                ),
            )
        else:
            editor.remove_track(track.id)
    candidate.validate()
    return candidate


def _transaction_for_candidate(
    *,
    project: Project,
    next_project: Project,
    session_id: EntityId,
    expected_project_revision: int,
    name: str | None,
    impact_summary: Sequence[str],
    origin: ProjectMutationOrigin,
    transaction_id: EntityId | None,
    fallback_name: str | None,
) -> ProjectMutationTransaction:
    session_id = _require_entity_id(session_id, field_name="session_id")
    if (
        isinstance(expected_project_revision, bool)
        or not isinstance(expected_project_revision, int)
        or expected_project_revision < 0
    ):
        raise ValueError(
            "expected_project_revision must be a non-bool non-negative integer"
        )
    resolved = name if name is not None else fallback_name
    if not isinstance(resolved, str) or not resolved.strip():
        raise ValueError("name must be a non-empty string")
    summary = tuple(impact_summary)
    if any(not isinstance(item, str) for item in summary):
        raise TypeError("impact_summary must contain strings")
    if not isinstance(origin, ProjectMutationOrigin):
        raise TypeError("origin must be a ProjectMutationOrigin")
    resolved_transaction_id = (
        transaction_id
        if transaction_id is not None
        else f"transaction-{uuid4().hex}"
    )
    changes: list[
        AnimationResourceCollectionChange
        | AssetCollectionChange
        | MediaOrganizationChange
        | TimelineChange
        | SequenceChange
    ] = []
    if next_project.animation_resources != project.animation_resources:
        changes.append(
            AnimationResourceCollectionChange(
                project_id=project.id,
                before=project.animation_resources,
                after=next_project.animation_resources,
            )
        )
    if next_project.media_bins != project.media_bins:
        # A bin change may also re-parent child bins and move Assets in the same
        # commit, so both collections are carried by one atomic change.
        changes.append(
            MediaOrganizationChange(
                project_id=project.id,
                before_bins=project.media_bins,
                after_bins=next_project.media_bins,
                before_assets=project.assets,
                after_assets=next_project.assets,
            )
        )
    elif next_project.assets != project.assets:
        changes.append(
            AssetCollectionChange(
                project_id=project.id,
                before=project.assets,
                after=next_project.assets,
            )
        )
    if (
        next_project.timeline != project.timeline
        or next_project.sequence.main_media_track_id
        != project.sequence.main_media_track_id
        or next_project.sequence.main_caption_track_id
        != project.sequence.main_caption_track_id
    ):
        changes.append(
            TimelineChange(
                sequence_id=project.sequence.id,
                before_timeline=project.timeline,
                after_timeline=next_project.timeline,
                before_main_media_track_id=project.sequence.main_media_track_id,
                after_main_media_track_id=(
                    next_project.sequence.main_media_track_id
                ),
                before_main_caption_track_id=(
                    project.sequence.main_caption_track_id
                ),
                after_main_caption_track_id=(
                    next_project.sequence.main_caption_track_id
                ),
            )
        )
    elif (
        next_project.sequence.program_settings
        != project.sequence.program_settings
        or next_project.sequence.markers != project.sequence.markers
        or next_project.sequence.color_interpretations
        != project.sequence.color_interpretations
        # The cover-frame selection is Sequence-owned content: without it a
        # cover-only edit would look like a no-op and never commit.
        or next_project.sequence.cover_frame != project.sequence.cover_frame
    ):
        changes.append(
            SequenceChange(
                sequence_id=project.sequence.id,
                before=project.sequence,
                after=next_project.sequence,
            )
        )
    return ProjectMutationTransaction(
        session_id=session_id,
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=(
            project.timeline.id
            if any(
                isinstance(change, TimelineChange)
                for change in changes
            )
            else None
        ),
        expected_project_revision=expected_project_revision,
        transaction_id=resolved_transaction_id,
        name=resolved,
        impact_summary=summary,
        origin=origin,
        changes=ProjectChangeSet(tuple(changes)),
    )


def build_transaction(
    *,
    project: Project,
    session_id: EntityId,
    expected_project_revision: int,
    operation: GraphEditOperation,
    name: str | None = None,
    impact_summary: Sequence[str] = (),
    origin: ProjectMutationOrigin = ProjectMutationOrigin.MANUAL,
    transaction_id: EntityId | None = None,
) -> ProjectMutationTransaction:
    """Build the one-transaction change set for a composite operation.

    The candidate is computed eagerly; when it equals the current Project the
    change set is empty and the transaction is a formal no-op (no history entry,
    no revision advance). A rejected candidate raises the Core/editing error and
    nothing is recorded.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    return _transaction_for_candidate(
        project=project,
        next_project=_apply_operation(project, operation),
        session_id=session_id,
        expected_project_revision=expected_project_revision,
        name=name,
        impact_summary=impact_summary,
        origin=origin,
        transaction_id=transaction_id,
        fallback_name=_default_operation_name(operation),
    )
