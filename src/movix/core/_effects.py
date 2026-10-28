"""Clip-owned video effect stack and static mask values (FXK-REQ-034+).

Owner: movix.core. This module owns the persistent, exact value objects for the
ordered Clip effect stack described by the Effects / Compositing Contract
section 3.6: any number of crop / blur / sharpen entries, each with a stable
identity, closed parameters, a persistent enabled flag and, for blur / sharpen
only, at most one static rectangle/ellipse mask.

The values are exact Fraction facts. Pixel semantics belong to the single
shared compositor in movix.media; this module never samples pixels, never
guesses an unsupported kind and never falls back to another effect. Every
illegal value is rejected here with a typed CoreError before a Project mutation
can persist it.

Units (Contract section 3.6):

* crop insets are normalized fractions of the *source display rectangle*
  (post Core VideoDisplayTransform, pre Clip Transform), [0, 1] on each side
  with left + right < 1 and top + bottom < 1;
* blur.radius is a length in source display pixels;
* sharpen.amount is a unit-less strength in [0, 1];
* chroma-key key_red/green/blue are the exact background color in the
  normalized compositor RGB domain [0, 1]; similarity and feather are
  unit-less fractions in [0, 1] describing the tolerance band;
* mask center_x / center_y / width / height are normalized to the source
  display rectangle; feather is a fraction of the mask half-extent (0 is a
  hard edge).

None of these units depend on the Program window zoom, DPI or overlay pixels.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import TypeAlias

from ._types import EntityId
from ._validation import validate_entity_id
from .enums import ClipEffectKind, EffectMaskShape
from .errors import CoreError, ErrorCode
from .time import Time, TimeRange

__all__ = (
    "CLIP_EFFECT_BLUR_RADIUS_MAX",
    "BlurEffectParams",
    "ChromaKeyEffectParams",
    "ClipEffect",
    "CropEffectParams",
    "EffectMask",
    "EffectParams",
    "SharpenEffectParams",
    "default_effect_params",
)

CLIP_EFFECT_BLUR_RADIUS_MAX = Fraction(200)


def _effect_error(
    effect_id: EntityId | None,
    field_name: str,
    message: str,
    *,
    reason: str,
    value: object = None,
) -> None:
    path = (
        f"effects.{effect_id}.{field_name}"
        if effect_id is not None
        else f"effects.{field_name}"
    )
    raise CoreError(
        ErrorCode.INVALID_CLIP,
        message,
        entity_id=effect_id,
        path=path,
        details={"reason": reason, field_name: repr(value)},
    )


def _effect_fraction(
    value: object,
    *,
    field_name: str,
    effect_id: EntityId | None = None,
) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, Fraction):
        _effect_error(
            effect_id,
            field_name,
            f"{field_name} must be an exact Fraction",
            reason="invalid_clip_effect",
            value=value,
        )
    return value


def _bounded(
    value: object,
    *,
    field_name: str,
    minimum: Fraction,
    maximum: Fraction,
    effect_id: EntityId | None = None,
    reason: str = "invalid_clip_effect",
) -> Fraction:
    resolved = _effect_fraction(
        value, field_name=field_name, effect_id=effect_id
    )
    if resolved < minimum or resolved > maximum:
        _effect_error(
            effect_id,
            field_name,
            f"{field_name} is outside the supported range",
            reason=reason,
            value=resolved,
        )
    return resolved


@dataclass(frozen=True, slots=True)
class CropEffectParams:
    """Normalized crop insets of one crop entry (Contract section 3.6)."""

    left: Fraction = Fraction(0)
    top: Fraction = Fraction(0)
    right: Fraction = Fraction(0)
    bottom: Fraction = Fraction(0)

    def __post_init__(self) -> None:
        zero = Fraction(0)
        one = Fraction(1)
        for name in ("left", "top", "right", "bottom"):
            _bounded(
                getattr(self, name),
                field_name=name,
                minimum=zero,
                maximum=one,
            )
        if self.left + self.right >= one:
            _effect_error(
                None,
                "left",
                "crop insets must keep a positive visible width",
                reason="invalid_clip_effect",
            )
        if self.top + self.bottom >= one:
            _effect_error(
                None,
                "top",
                "crop insets must keep a positive visible height",
                reason="invalid_clip_effect",
            )


@dataclass(frozen=True, slots=True)
class BlurEffectParams:
    """One blur radius in source display pixels (Contract section 3.6)."""

    radius: Fraction = Fraction(8)

    def __post_init__(self) -> None:
        _bounded(
            self.radius,
            field_name="radius",
            minimum=Fraction(0),
            maximum=CLIP_EFFECT_BLUR_RADIUS_MAX,
        )


@dataclass(frozen=True, slots=True)
class SharpenEffectParams:
    """One sharpen amount with a fixed unit radius (Contract section 3.6)."""

    amount: Fraction = Fraction(1, 2)

    def __post_init__(self) -> None:
        _bounded(
            self.amount,
            field_name="amount",
            minimum=Fraction(0),
            maximum=Fraction(1),
        )


@dataclass(frozen=True, slots=True)
class ChromaKeyEffectParams:
    """One explicit non-AI chroma key of the effect stack (Contract 3.6).

    ``key_red``/``key_green``/``key_blue`` are the exact background color the
    user picked, in the normalized compositor RGB domain. ``similarity`` is the
    radius of the fully transparent tolerance band and ``feather`` is the width
    of the partially transparent ramp above it; both are unit-less fractions of
    the maximum normalized RGB distance, so a value does not depend on the
    source raster size, the monitor zoom or the DPI. There is no fallback color,
    no automatic key and no AI segmentation: an unsupported value is a typed
    rejection here.
    """

    key_red: Fraction = Fraction(0)
    key_green: Fraction = Fraction(1)
    key_blue: Fraction = Fraction(0)
    similarity: Fraction = Fraction(2, 5)
    feather: Fraction = Fraction(1, 10)

    def __post_init__(self) -> None:
        zero = Fraction(0)
        one = Fraction(1)
        for name in (
            "key_red",
            "key_green",
            "key_blue",
            "similarity",
            "feather",
        ):
            _bounded(
                getattr(self, name),
                field_name=name,
                minimum=zero,
                maximum=one,
            )


EffectParams: TypeAlias = (
    CropEffectParams
    | BlurEffectParams
    | SharpenEffectParams
    | ChromaKeyEffectParams
)


@dataclass(frozen=True, slots=True)
class EffectMask:
    """One static rectangle/ellipse mask owned by a blur/sharpen entry.

    shape is a closed token; center_x/center_y/width/height are normalized to
    the source display rectangle, feather is a fraction of the mask
    half-extent (0 = hard edge) and invert flips the covered area. Masks are
    static: no keyframe, tracking or animation field exists.
    """

    shape: EffectMaskShape = EffectMaskShape.RECTANGLE
    center_x: Fraction = Fraction(1, 2)
    center_y: Fraction = Fraction(1, 2)
    width: Fraction = Fraction(1, 2)
    height: Fraction = Fraction(1, 2)
    feather: Fraction = Fraction(0)
    invert: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.shape, EffectMaskShape):
            _effect_error(
                None,
                "mask.shape",
                "mask shape must be a closed EffectMaskShape",
                reason="invalid_clip_effect_mask",
                value=self.shape,
            )
        zero = Fraction(0)
        one = Fraction(1)
        for name in ("center_x", "center_y"):
            _bounded(
                getattr(self, name),
                field_name=f"mask.{name}",
                minimum=zero,
                maximum=one,
                reason="invalid_clip_effect_mask",
            )
        for name in ("width", "height"):
            value = _effect_fraction(
                getattr(self, name), field_name=f"mask.{name}"
            )
            if value <= zero or value > one:
                _effect_error(
                    None,
                    f"mask.{name}",
                    "mask extent must be within (0, 1]",
                    reason="invalid_clip_effect_mask",
                    value=value,
                )
        _bounded(
            self.feather,
            field_name="mask.feather",
            minimum=zero,
            maximum=one,
            reason="invalid_clip_effect_mask",
        )
        if not isinstance(self.invert, bool):
            _effect_error(
                None,
                "mask.invert",
                "mask invert must be a boolean",
                reason="invalid_clip_effect_mask",
                value=self.invert,
            )


def _copy_effects_for_new_clip(
    effects: Sequence[ClipEffect],
    clip_id: EntityId,
) -> tuple[ClipEffect, ...]:
    """Copy effects with independent identities for a rebuilt result Clip.

    Split and partial detach create new persistent Clips; Contract section 3.4
    requires their Clip-owned objects to use independent identities so a later
    edit of one side can never alias the other. The derived identity is
    deterministic and scoped by the new Clip ID.
    """

    resolved = validate_entity_id(clip_id)
    return tuple(
        replace(effect, id=f"{resolved}:effect:{effect.id}")
        for effect in effects
    )


def default_effect_params(kind: ClipEffectKind) -> EffectParams:
    """Return the documented default parameters for one closed effect kind."""

    if not isinstance(kind, ClipEffectKind):
        _effect_error(
            None,
            "kind",
            "effect kind must be a closed ClipEffectKind",
            reason="invalid_clip_effect",
            value=kind,
        )
    if kind is ClipEffectKind.CROP:
        return CropEffectParams()
    if kind is ClipEffectKind.BLUR:
        return BlurEffectParams()
    if kind is ClipEffectKind.SHARPEN:
        return SharpenEffectParams()
    if kind is ClipEffectKind.CHROMA_KEY:
        return ChromaKeyEffectParams()
    _effect_error(
        None,
        "kind",
        "effect kind is not supported",
        reason="invalid_clip_effect",
        value=kind,
    )


@dataclass(frozen=True, slots=True)
class ClipEffect:
    """One persistent ordered entry of a Clip effect stack (Contract 3.6).

    id is the stable identity; display order never substitutes for it. kind is
    a closed token and decides the concrete parameter value type. enabled is
    the persistent (undoable) disable state; monitor-only bypass is session
    state and never appears here. mask is allowed only for blur / sharpen and
    holds at most one static mask.
    """

    id: EntityId
    kind: ClipEffectKind
    params: EffectParams = field(default_factory=CropEffectParams)
    enabled: bool = True
    mask: EffectMask | None = None
    active_range: TimeRange | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", validate_entity_id(self.id))
        if not isinstance(self.kind, ClipEffectKind):
            _effect_error(
                self.id,
                "kind",
                "effect kind must be a closed ClipEffectKind",
                reason="invalid_clip_effect",
                value=self.kind,
            )
        if not isinstance(self.enabled, bool):
            _effect_error(
                self.id,
                "enabled",
                "effect enabled must be a boolean",
                reason="invalid_clip_effect",
                value=self.enabled,
            )
        if self.active_range is not None:
            if not isinstance(self.active_range, TimeRange):
                _effect_error(
                    self.id, "active_range",
                    "active_range must be a TimeRange or None",
                    reason="invalid_clip_effect", value=self.active_range,
                )
            if self.active_range.duration <= Time.zero():
                _effect_error(
                    self.id, "active_range", "Effect range must be non-empty",
                    reason="invalid_clip_effect",
                )
        expected_type = {
            ClipEffectKind.CROP: CropEffectParams,
            ClipEffectKind.BLUR: BlurEffectParams,
            ClipEffectKind.SHARPEN: SharpenEffectParams,
            ClipEffectKind.CHROMA_KEY: ChromaKeyEffectParams,
        }[self.kind]
        if not isinstance(self.params, expected_type):
            _effect_error(
                self.id,
                "params",
                "effect parameters do not match the effect kind",
                reason="invalid_clip_effect",
                value=type(self.params).__name__,
            )
        if self.mask is not None:
            if not isinstance(self.mask, EffectMask):
                _effect_error(
                    self.id,
                    "mask",
                    "effect mask must be an EffectMask or None",
                    reason="invalid_clip_effect_mask",
                    value=self.mask,
                )
            if not self.supports_mask:
                _effect_error(
                    self.id,
                    "mask",
                    "only blur and sharpen entries can own a mask",
                    reason="invalid_clip_effect_mask",
                    value=self.kind.value,
                )

    def active_at(self, local_time: Time) -> bool:
        """Whether this entry affects the requested Clip-local instant."""
        return self.enabled and (
            self.active_range is None
            or self.active_range.start <= local_time < self.active_range.end
        )

    @classmethod
    def default(
        cls,
        effect_id: EntityId,
        kind: ClipEffectKind,
        *,
        enabled: bool = True,
    ) -> "ClipEffect":
        """Build a new entry with the documented default parameters."""

        return cls(
            id=effect_id,
            kind=kind,
            params=default_effect_params(kind),
            enabled=enabled,
        )

    def with_params(self, params: EffectParams) -> "ClipEffect":
        """Return a copy with replaced parameters (kind/mask preserved)."""

        return replace(self, params=params)

    def with_enabled(self, enabled: bool) -> "ClipEffect":
        """Return a copy with the persistent enabled state replaced."""

        return replace(self, enabled=enabled)

    def with_mask(self, mask: EffectMask | None) -> "ClipEffect":
        """Return a copy with the mask replaced or removed."""

        return replace(self, mask=mask)

    @property
    def supports_mask(self) -> bool:
        """Whether this entry kind can own the single static mask."""

        return self.kind in (ClipEffectKind.BLUR, ClipEffectKind.SHARPEN)
