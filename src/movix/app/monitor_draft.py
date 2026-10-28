"""Session-only monitor drafts for Program Preview.

This module is the single owner of the *value* a Program monitor may show
before the Project accepts it. Three closed variants exist, one per editable
surface family:

* :class:`MonitorGraphicsDraft` — one uncommitted Title / Lower Third / Graphic
  object,
* :class:`MonitorVideoParameterDraft` — uncommitted Clip Transform, Clip
  Opacity, creative LUT and/or effect-stack entries of exactly one video Clip,
* :class:`MonitorVideoTransformSetDraft` — uncommitted Clip Transform of
  several video Clips at once (one canvas batch gesture),
* :class:`MonitorAudioLevelDraft` — an uncommitted Audio Element and/or Media
  Track level adjustment,
* :class:`MonitorAudioFadeDraft` — an uncommitted Clip-owned head/tail audio
  fade.

Nothing here is Project content. A draft never enters the Project, history,
dirty state, revision, Save/Reopen, recovery candidates or the Export plan and
its frozen inputs; it only replaces the accepted value inside the Program
Preview projection. The live holder is ``AVPreviewCoordinator`` (one instance
per tab session), so there is no second writer and no second monitor state.

Identity binding is explicit and one-draft-at-a-time:

* a graphics draft addresses ``object_id``,
* a video draft addresses ``clip_id`` and only the effect entries it names
  (``MonitorEffectDraft`` cannot express identity, kind, enablement, active
  range or stack order, so those always come from the accepted entry),
* a transform-set draft addresses each member ``clip_id`` and carries only that
  member's Transform; it is the multi-target form of the same Clip Transform
  value a single video draft can carry,
* an audio draft addresses ``track_id`` (and optionally one
  ``clip_id``/``element_id``).

A draft that does not match the identity being resolved is ignored, never
re-targeted, so a late result cannot resurrect a value for another object.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from movix.core import (
    AUDIO_LEVEL_MAX_DB,
    AUDIO_LEVEL_MIN_DB,
    BlurEffectParams,
    ChromaKeyEffectParams,
    ClipAudioFade,
    ClipCreativeLut,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
    EffectMask,
    EffectParams,
    EntityId,
    GraphicsItem,
    SharpenEffectParams,
    TimeRange,
)

#: The one parameter value type each closed effect kind accepts, mirroring the
#: Core rule that a ``ClipEffect`` cannot carry another kind's parameters.
_EFFECT_PARAMS_BY_KIND: dict[ClipEffectKind, type] = {
    ClipEffectKind.CROP: CropEffectParams,
    ClipEffectKind.BLUR: BlurEffectParams,
    ClipEffectKind.SHARPEN: SharpenEffectParams,
    ClipEffectKind.CHROMA_KEY: ChromaKeyEffectParams,
}


def _require_entity_id(value: object, *, field_name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field_name} must be a non-empty EntityId")
    return value


def _require_adjustment(value: object, *, field_name: str) -> Fraction:
    if not isinstance(value, Fraction) or isinstance(value, bool):
        raise TypeError(f"{field_name} must be an exact Fraction")
    span = AUDIO_LEVEL_MAX_DB - AUDIO_LEVEL_MIN_DB
    if value < -span or value > span:
        raise ValueError(f"{field_name} must stay within one legal level span")
    return value


@dataclass(frozen=True, slots=True)
class MonitorGraphicsDraft:
    """One uncommitted Title / Lower Third / Graphic object value."""

    object_id: EntityId
    graphics: GraphicsItem

    def __post_init__(self) -> None:
        _require_entity_id(self.object_id, field_name="object_id")
        if not isinstance(self.graphics, GraphicsItem):
            raise TypeError("graphics must be a Core GraphicsItem value")


@dataclass(frozen=True, slots=True)
class MonitorEffectDraft:
    """Uncommitted parameters and static mask of one accepted effect entry.

    Only the two fields a user can edit on an existing entry are expressible.
    ``effect_id`` and ``kind`` identify the accepted entry the candidate belongs
    to; identity, kind, enablement, ``active_range`` and stack order of the
    accepted entry are never carried by the draft, so a draft cannot enable,
    disable, move, add, drop or re-kind an entry. ``params`` must be the one
    parameter value type of ``kind``, and a mask is only legal for a kind that
    supports one (Crop does not), mirroring the Core ``ClipEffect`` rules at this
    boundary instead of failing later while a Preview demand is built.
    """

    effect_id: EntityId
    kind: ClipEffectKind
    params: EffectParams
    mask: EffectMask | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.effect_id, field_name="effect_id")
        if not isinstance(self.kind, ClipEffectKind):
            raise TypeError("kind must be a closed ClipEffectKind")
        expected = _EFFECT_PARAMS_BY_KIND[self.kind]
        if not isinstance(self.params, expected):
            raise TypeError(
                f"{self.kind.value} effect draft params must be "
                f"{expected.__name__}"
            )
        if self.mask is not None:
            if not isinstance(self.mask, EffectMask):
                raise TypeError("mask must be an EffectMask or None")
            if self.kind is ClipEffectKind.CROP:
                raise ValueError("crop entries cannot own a mask")


@dataclass(frozen=True, slots=True)
class MonitorVideoParameterDraft:
    """Uncommitted Clip-owned video parameters of exactly one video Clip.

    ``transform``/``opacity``/``lut`` replace the accepted static value of
    that Clip; ``effects`` replaces the parameters (and/or static mask) of the
    accepted entries it names. Order, enablement, active range and any accepted
    entry the draft does not name keep their persisted value, so a draft can
    never re-order, add, drop or re-kind an effect entry.

    ``lut`` is the whole candidate creative LUT value - a library candidate the
    user is browsing, or the accepted reference at a different intensity. The
    draft therefore previews a LUT the Clip does not own yet without writing
    anything, and it can never change a Clip that has no video element.
    """

    clip_id: EntityId
    transform: ClipTransform | None = None
    opacity: Fraction | None = None
    effects: tuple[MonitorEffectDraft, ...] = ()
    lut: ClipCreativeLut | None = None

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        if self.transform is not None and not isinstance(
            self.transform, ClipTransform
        ):
            raise TypeError("transform must be a ClipTransform or None")
        if self.lut is not None and not isinstance(self.lut, ClipCreativeLut):
            raise TypeError("lut must be a ClipCreativeLut or None")
        if self.opacity is not None:
            if not isinstance(self.opacity, Fraction) or isinstance(
                self.opacity, bool
            ):
                raise TypeError("opacity must be an exact Fraction or None")
            if self.opacity < 0 or self.opacity > 1:
                raise ValueError("opacity must be within [0, 1]")
        effects = tuple(self.effects)
        if any(not isinstance(effect, MonitorEffectDraft) for effect in effects):
            raise TypeError("effects must contain MonitorEffectDraft values")
        if len({effect.effect_id for effect in effects}) != len(effects):
            raise ValueError("effects must not repeat one effect identity")
        object.__setattr__(self, "effects", effects)

    def effect(self, effect_id: EntityId) -> MonitorEffectDraft | None:
        """Return the drafted entry for one accepted effect identity."""

        return next(
            (effect for effect in self.effects if effect.effect_id == effect_id),
            None,
        )


@dataclass(frozen=True, slots=True)
class MonitorClipTransformDraft:
    """One member of a multi-Clip canvas Transform draft."""

    clip_id: EntityId
    transform: ClipTransform

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("transform must be a ClipTransform")


@dataclass(frozen=True, slots=True)
class MonitorVideoTransformSetDraft:
    """Uncommitted Transforms of several video Clips from one canvas gesture.

    A canvas batch gesture moves, scales or rotates every selected video Clip
    around their shared visible boundary, so its uncommitted value is one
    Transform per member. The draft is the multi-target form of the same
    Clip-owned Transform: it never carries selection, track order, keyframe
    identities or a group identity, and the Program projection applies each
    member value only to the contribution whose ``clip_id`` it names.
    """

    transforms: tuple[MonitorClipTransformDraft, ...]

    def __post_init__(self) -> None:
        values = tuple(self.transforms)
        if not values:
            raise ValueError("a transform-set draft needs at least one member")
        if any(
            not isinstance(value, MonitorClipTransformDraft)
            for value in values
        ):
            raise TypeError(
                "transforms must contain MonitorClipTransformDraft values"
            )
        if len({value.clip_id for value in values}) != len(values):
            raise ValueError(
                "transforms must not repeat one Clip identity"
            )
        object.__setattr__(self, "transforms", values)

    def transform_for(self, clip_id: EntityId) -> ClipTransform | None:
        """Return the drafted Transform of exactly this Clip, or ``None``."""

        for value in self.transforms:
            if value.clip_id == clip_id:
                return value.transform
        return None


@dataclass(frozen=True, slots=True)
class MonitorAudioLevelDraft:
    """Uncommitted level adjustment of one Media Track and/or Audio Element.

    A level is stored as the *exact difference* between the candidate and the
    accepted value of the field the user is editing. The Program audio
    contribution already carries ``element + track`` gain, so an adjustment
    keeps that composition owned by Program while the monitor shows the
    candidate level. A zero adjustment is a no-op.
    """

    track_id: EntityId
    level_adjustment_db: Fraction = Fraction(0)
    clip_id: EntityId | None = None
    element_id: EntityId | None = None
    element_level_adjustment_db: Fraction = Fraction(0)

    def __post_init__(self) -> None:
        _require_entity_id(self.track_id, field_name="track_id")
        _require_adjustment(
            self.level_adjustment_db, field_name="level_adjustment_db"
        )
        _require_adjustment(
            self.element_level_adjustment_db,
            field_name="element_level_adjustment_db",
        )
        for name, value in (
            ("clip_id", self.clip_id),
            ("element_id", self.element_id),
        ):
            if value is None:
                continue
            _require_entity_id(value, field_name=name)
        if (self.clip_id is None) != (self.element_id is None):
            raise ValueError(
                "an element level adjustment requires clip_id and element_id"
            )
        if (
            self.clip_id is None
            and self.element_level_adjustment_db != 0
        ):
            raise ValueError(
                "element_level_adjustment_db requires an element target"
            )


@dataclass(frozen=True, slots=True)
class MonitorAudioFadeDraft:
    """Uncommitted head/tail audio fade of exactly one Clip.

    The fade is Clip-owned, so the draft names one ``clip_id`` and carries the
    Clip's own visible range as the envelope anchor (the shared DSP needs it to
    express the ramp without looking up the Project again). ``fade=None`` means
    "no fade" and is only meaningful as a candidate for turning both sides off.
    """

    clip_id: EntityId
    fade: ClipAudioFade | None
    clip_range: TimeRange

    def __post_init__(self) -> None:
        _require_entity_id(self.clip_id, field_name="clip_id")
        if self.fade is not None and not isinstance(self.fade, ClipAudioFade):
            raise TypeError("fade must be a ClipAudioFade or None")
        if not isinstance(self.clip_range, TimeRange):
            raise TypeError("clip_range must be a TimeRange")


MonitorDraft = (
    MonitorGraphicsDraft
    | MonitorVideoParameterDraft
    | MonitorVideoTransformSetDraft
    | MonitorAudioLevelDraft
    | MonitorAudioFadeDraft
)

_DRAFT_TYPES = (
    MonitorGraphicsDraft,
    MonitorVideoParameterDraft,
    MonitorVideoTransformSetDraft,
    MonitorAudioLevelDraft,
    MonitorAudioFadeDraft,
)


def _require_monitor_draft(value: object | None) -> MonitorDraft | None:
    """Return one exact monitor draft or ``None``; reject anything else.

    ``None`` is the explicit "no draft" value. An instance of a subclass or an
    unrelated object is rejected instead of being silently ignored, so a
    consumer can never believe it published a draft that no projection applies.
    """

    if value is None:
        return None
    if type(value) not in _DRAFT_TYPES:
        raise TypeError(
            "monitor draft must be one exact MonitorDraft value or None"
        )
    return value


__all__ = [
    "MonitorAudioFadeDraft",
    "MonitorAudioLevelDraft",
    "MonitorClipTransformDraft",
    "MonitorDraft",
    "MonitorEffectDraft",
    "MonitorGraphicsDraft",
    "MonitorVideoParameterDraft",
    "MonitorVideoTransformSetDraft",
]
