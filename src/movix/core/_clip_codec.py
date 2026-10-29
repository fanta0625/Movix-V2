"""Project JSON v0.7 ``Clip`` / ``Element`` codec (``OPEN-087``).

Owner: ``movix.core``. This module is the single place that encodes and decodes
the ``clip`` / ``element`` document fragments described by Project JSON v0.7. It
reuses the existing exact ``Time`` / ``TimeRange`` / metadata field codecs from
:mod:`._project_document_fields` instead of introducing a second numeric
encoding, and adds the Clip-owned ``compositing`` closed mapping.

Status: **production reader/writer.** This module is the codec behind
``Project.to_dict`` / ``Project.from_dict`` for the ``clip`` / ``element``
document fragments. The single reader/writer is v0.7 only; there is no legacy
``compositing`` default and no v0.5 read path. The v0.4
``MediaClip``/``TextClip``/``AVClipLink`` shape and its codec are deleted.

Element capacity (P1 = A, 2026-09-19) is enforced by ``Clip`` itself, so a
document with two video elements is rejected here through the same invariant a
construction path would hit, not by a codec-only rule.
"""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction

from ._audio_mix import (
    AudioCompressor,
    AudioElementEffects,
    AudioElementMix,
    AudioEqualizer,
    AudioEqBand,
    AudioLimiter,
    ClipAudioFade,
)
from ._animation import (
    AnimatableParameter,
    ClipAnimation,
    KeyframeInterpolation,
    ParameterTrack,
    PositionKeyframe,
    PositionValue,
    ScalarKeyframe,
)
from ._color import ClipColorAdjustments
from ._clip import (
    CLIP_TRANSFORM_POSITION_LIMIT,
    CLIP_TRANSFORM_SCALE_MAX,
    CLIP_TRANSFORM_SCALE_MIN,
    AudioElement,
    Clip,
    ClipCompositing,
    ClipElement,
    ClipEffect,
    ClipTransform,
    VideoElement,
)
from ._lut import ClipCreativeLut
from ._time_map import ClipConstantSpeed, ClipFreeze, ClipTimeMap
from ._effects import (
    CLIP_EFFECT_BLUR_RADIUS_MAX,
    BlurEffectParams,
    ChromaKeyEffectParams,
    CropEffectParams,
    EffectMask,
    SharpenEffectParams,
)
from ._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _array,
    _boolean,
    _closed_mapping,
    _format_from_core,
    _invalid_field,
    _metadata_document,
    _positive_int,
    _parse_enum,
    _parse_metadata,
    _parse_range,
    _parse_signed_rational,
    _parse_time,
    _range_document,
    _required,
    _require_closed_fields,
    _signed_rational_document,
    _string,
    _time_document,
)
from ._types import JSONValue
from .enums import (
    ClipBlendMode,
    ClipEffectKind,
    ConformPolicy,
    EffectMaskShape,
    TrackKind,
)
from .errors import CoreError

__all__ = (
    "CLIP_DOCUMENT_TYPE",
    "TRACK_KIND_MEDIA_TOKEN",
    "clip_document",
    "parse_clip",
)

CLIP_DOCUMENT_TYPE = "clip"
TRACK_KIND_MEDIA_TOKEN = TrackKind.MEDIA.value

_CLIP_BASE_FIELDS = {
    "type",
    "id",
    "name",
    "primary_element_id",
    "timeline_range",
    "elements",
    "metadata",
}
_CLIP_EFFECTS_FIELDS = _CLIP_BASE_FIELDS | {
    "compositing",
    "effects",
    "color",
    "lut",
    "audio_fade",
    "time_map",
}
_TIME_MAP_FIELDS = {"kind", "speed"}
_TIME_MAP_CONSTANT_KIND = "constant_speed"
_TIME_MAP_FREEZE_KIND = "freeze"
_COLOR_FIELDS = {
    "exposure_stops",
    "contrast",
    "temperature_kelvin",
    "tint",
    "saturation",
}
_LUT_FIELDS = {"lut_id", "name", "size", "intensity"}
_COMPOSITING_FIELDS = {"transform", "opacity", "blend_mode", "animation"}
_ANIMATION_FIELDS = {"position", "scale", "rotation", "opacity"}
_TRACK_FIELDS = {"keyframes"}
_SCALAR_KEYFRAME_FIELDS = {"id", "time", "value", "interpolation"}
_POSITION_KEYFRAME_FIELDS = {
    "id",
    "time",
    "x",
    "y",
    "interpolation",
}
_EFFECT_FIELDS = {"id", "kind", "params", "enabled", "mask", "active_range"}
_MASK_FIELDS = {
    "shape",
    "center_x",
    "center_y",
    "width",
    "height",
    "feather",
    "invert",
}
_CROP_FIELDS = {"left", "top", "right", "bottom"}
_BLUR_FIELDS = {"radius"}
_SHARPEN_FIELDS = {"amount"}
_CHROMA_KEY_FIELDS = {
    "key_red",
    "key_green",
    "key_blue",
    "similarity",
    "feather",
}
_TRANSFORM_FIELDS = {
    "position_x",
    "position_y",
    "scale",
    "rotation_degrees_cw",
    "mirror_horizontal",
}

_MISSING = object()
_ELEMENT_IDENTITY_FIELDS = {"kind", "id", "clip_range"}
_MEDIA_ELEMENT_FIELDS = _ELEMENT_IDENTITY_FIELDS | {
    "asset_id",
    "stream_id",
    "source_range",
    "conform",
}
_AUDIO_ELEMENT_FIELDS = _MEDIA_ELEMENT_FIELDS | {"muted", "mix"}
_AUDIO_FADE_FIELDS = {"fade_in", "fade_out"}




def clip_document(clip: Clip) -> dict[str, JSONValue]:
    """Encode one ``Clip`` as a closed v0.7 ``type="clip"`` document.

    A Clip with a video element always writes its ``compositing`` mapping; a
    Clip with no video element never writes the field (Contract §4).
    """

    if not isinstance(clip, Clip):
        raise TypeError("clip_document requires a Clip")
    document: dict[str, JSONValue] = {
        "type": CLIP_DOCUMENT_TYPE,
        "id": clip.id,
        "name": clip.name,
        "primary_element_id": clip.primary_element_id,
        "timeline_range": _range_document(clip.timeline_range),
        "elements": [_element_document(element) for element in clip.elements],
        "metadata": _metadata_document(clip.metadata),
    }
    if clip.compositing is not None:
        document["compositing"] = _compositing_document(clip.compositing)
        document["effects"] = [
            _effect_document(effect) for effect in clip.effects
        ]
        document["color"] = _color_document(
            clip.color or ClipColorAdjustments()
        )
        if clip.lut is not None:
            document["lut"] = _lut_document(clip.lut)
    if clip.audio_fade is not None:
        document["audio_fade"] = _audio_fade_document(clip.audio_fade)
    if clip.time_map is not None:
        document["time_map"] = _time_map_document(clip.time_map)
    return document


def _time_map_document(time_map: ClipTimeMap) -> dict[str, JSONValue]:
    """Encode the Clip-owned time mapping (v0.13 ``time_map``)."""

    if isinstance(time_map, ClipFreeze):
        return {"kind": _TIME_MAP_FREEZE_KIND}
    if isinstance(time_map, ClipConstantSpeed):
        return {
            "kind": _TIME_MAP_CONSTANT_KIND,
            "speed": _signed_rational_document(time_map.speed),
        }
    raise TypeError("Unsupported Clip time map value")


def _parse_time_map(value: object, path: str) -> ClipTimeMap | None:
    """Decode the optional v0.13 ``time_map`` mapping."""

    data = _closed_mapping(value, path, None)
    kind = _string(_required(data, "kind", f"{path}.kind"), f"{path}.kind")
    if kind == _TIME_MAP_FREEZE_KIND:
        _require_closed_fields(data, path, {"kind"})
        return ClipFreeze()
    if kind == _TIME_MAP_CONSTANT_KIND:
        _require_closed_fields(data, path, _TIME_MAP_FIELDS)
        return ClipConstantSpeed(
            _parse_signed_rational(
                _required(data, "speed", f"{path}.speed"),
                f"{path}.speed",
            )
        )
    raise ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        "Clip time_map kind is not supported",
        path=f"{path}.kind",
        details={"value": kind},
    )


def _audio_fade_document(fade: ClipAudioFade | None) -> JSONValue:
    """Encode the Clip-owned audio fade as ``null`` or a closed mapping."""

    if fade is None:
        return None
    return {
        "fade_in": _time_document(fade.fade_in),
        "fade_out": _time_document(fade.fade_out),
    }


def _color_document(color: ClipColorAdjustments) -> dict[str, JSONValue]:
    return {
        "exposure_stops": _signed_rational_document(color.exposure_stops),
        "contrast": _signed_rational_document(color.contrast),
        "temperature_kelvin": _signed_rational_document(
            color.temperature_kelvin
        ),
        "tint": _signed_rational_document(color.tint),
        "saturation": _signed_rational_document(color.saturation),
    }


def _lut_document(lut: ClipCreativeLut) -> dict[str, JSONValue]:
    """Encode the optional Clip-owned creative LUT reference (v0.14)."""

    return {
        "lut_id": lut.lut_id,
        "name": lut.name,
        "size": lut.size,
        "intensity": _signed_rational_document(lut.intensity),
    }


def _resolve_clip_lut(
    data: Mapping[str, object],
    path: str,
    *,
    elements: list[ClipElement],
) -> ClipCreativeLut | None:
    """Decode the optional Clip-owned creative LUT reference.

    The field is absent for a Clip without a creative LUT. A Clip without a
    video element must never carry one, and every value is validated by the
    Core ``ClipCreativeLut`` constructor so a malformed identity, size or
    intensity is a typed format error instead of a silent default.
    """

    value = data.get("lut", _MISSING)
    if value is _MISSING:
        return None
    if not elements:
        # The Clip will reject the empty element list; do not mask that
        # invariant with a LUT-presence mismatch derived from it.
        return None
    if not any(isinstance(element, VideoElement) for element in elements):
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Clip without a video element must not carry a creative LUT",
            path=f"{path}.lut",
            details={"field": "lut"},
        )
    mapping_path = f"{path}.lut"
    mapping = _closed_mapping(value, mapping_path, None)
    _require_closed_fields(mapping, mapping_path, _LUT_FIELDS)
    try:
        return ClipCreativeLut(
            lut_id=_string(
                _required(mapping, "lut_id", f"{mapping_path}.lut_id"),
                f"{mapping_path}.lut_id",
            ),
            name=_string(
                _required(mapping, "name", f"{mapping_path}.name"),
                f"{mapping_path}.name",
            ),
            size=_positive_int(
                _required(mapping, "size", f"{mapping_path}.size"),
                f"{mapping_path}.size",
            ),
            intensity=_parse_signed_rational(
                _required(
                    mapping, "intensity", f"{mapping_path}.intensity"
                ),
                f"{mapping_path}.intensity",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _resolve_clip_color(
    data: Mapping[str, object],
    path: str,
    *,
    elements: list[ClipElement],
) -> ClipColorAdjustments | None:
    """Resolve the Clip-owned grading with the same existence rule as effects.

    The field is optional for video Clips and defaults to the documented
    neutral value, so a document that predates the Color fields inside the
    current schema still reads as neutral rather than as a different grading
    intent. A Clip without a video element must not carry it.
    """

    if not elements:
        # The Clip will reject the empty element list; do not mask that
        # invariant with a color-presence mismatch derived from it.
        value = data.get("color", _MISSING)
        if value is _MISSING:
            return None
        return ClipColorAdjustments()
    has_video = any(isinstance(element, VideoElement) for element in elements)
    value = data.get("color", _MISSING)
    if not has_video:
        if value is _MISSING:
            return None
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Clip without a video element must not carry color grading",
            path=f"{path}.color",
            details={"field": "color"},
        )
    if value is _MISSING:
        return ClipColorAdjustments()
    mapping_path = f"{path}.color"
    mapping = _closed_mapping(value, mapping_path, None)
    _require_closed_fields(mapping, mapping_path, _COLOR_FIELDS)
    try:
        return ClipColorAdjustments(
            exposure_stops=_parse_signed_rational(
                _required(
                    mapping,
                    "exposure_stops",
                    f"{mapping_path}.exposure_stops",
                ),
                f"{mapping_path}.exposure_stops",
            ),
            contrast=_parse_signed_rational(
                _required(mapping, "contrast", f"{mapping_path}.contrast"),
                f"{mapping_path}.contrast",
            ),
            temperature_kelvin=_parse_signed_rational(
                _required(
                    mapping,
                    "temperature_kelvin",
                    f"{mapping_path}.temperature_kelvin",
                ),
                f"{mapping_path}.temperature_kelvin",
            ),
            tint=_parse_signed_rational(
                _required(mapping, "tint", f"{mapping_path}.tint"),
                f"{mapping_path}.tint",
            ),
            saturation=_parse_signed_rational(
                _required(mapping, "saturation", f"{mapping_path}.saturation"),
                f"{mapping_path}.saturation",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def parse_clip(
    value: object,
    path: str,
) -> Clip:
    """Decode a closed v0.7 ``type="clip"`` document into a ``Clip``.

    Rejections are typed ``ProjectFormatError``: unknown or missing fields,
    wrong value types, an unsupported element ``kind``, an unknown blend token,
    a non-canonical/out-of-range compositing value, a ``compositing`` field that
    does not match the video-element presence, and any ``Clip`` invariant
    violation (empty ``elements``, unresolvable ``primary_element_id``, duplicate
    element IDs, ``clip_range`` outside the container, more than one video
    element, and so on).
    """

    data = _closed_mapping(value, path, None)
    _require_closed_fields(
        data,
        path,
        _CLIP_EFFECTS_FIELDS,
    )
    document_type = _string(
        _required(data, "type", f"{path}.type"),
        f"{path}.type",
    )
    if document_type != CLIP_DOCUMENT_TYPE:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Composite clip document type must be clip",
            path=f"{path}.type",
            details={"value": document_type},
        )

    elements: list[ClipElement] = []
    for index, item in enumerate(
        _array(
            _required(data, "elements", f"{path}.elements"),
            f"{path}.elements",
        )
    ):
        elements.append(_parse_element(item, f"{path}.elements[{index}]"))

    compositing = _resolve_clip_compositing(
        data,
        path,
        elements=elements,
    )
    effects = _resolve_clip_effects(data, path, elements=elements)
    color = _resolve_clip_color(data, path, elements=elements)
    lut = _resolve_clip_lut(data, path, elements=elements)
    audio_fade = _resolve_clip_audio_fade(
        data, path, elements=elements
    )
    time_map_value = data.get("time_map", _MISSING)
    time_map = (
        None
        if time_map_value is _MISSING
        else _parse_time_map(time_map_value, f"{path}.time_map")
    )

    try:
        return Clip(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            name=_string(
                _required(data, "name", f"{path}.name"),
                f"{path}.name",
            ),
            timeline_range=_parse_range(
                _required(data, "timeline_range", f"{path}.timeline_range"),
                f"{path}.timeline_range",
            ),
            elements=elements,
            primary_element_id=_string(
                _required(
                    data,
                    "primary_element_id",
                    f"{path}.primary_element_id",
                ),
                f"{path}.primary_element_id",
            ),
            metadata=_parse_metadata(
                _required(data, "metadata", f"{path}.metadata"),
                f"{path}.metadata",
            ),
            compositing=compositing,
            effects=effects,
            color=color,
            lut=lut,
            audio_fade=audio_fade,
            time_map=time_map,
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _resolve_clip_compositing(
    data: Mapping[str, object],
    path: str,
    *,
    elements: list[ClipElement],
) -> ClipCompositing | None:
    if not elements:
        # The Clip will reject the empty element list; do not mask that
        # invariant with a compositing-presence mismatch derived from it.
        value = data.get("compositing", _MISSING)
        if value is _MISSING:
            return None
        return _parse_compositing(value, f"{path}.compositing")
    has_video = any(isinstance(element, VideoElement) for element in elements)
    value = data.get("compositing", _MISSING)
    if has_video:
        if value is _MISSING:
            raise ProjectFormatError(
                ProjectFormatErrorCode.MISSING_FIELD,
                "Clip with a video element requires compositing",
                path=f"{path}.compositing",
                details={"field": "compositing"},
            )
        return _parse_compositing(value, f"{path}.compositing")
    if value is not _MISSING:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Clip without a video element must not carry compositing",
            path=f"{path}.compositing",
        )
    return None


def _resolve_clip_audio_fade(
    data: Mapping[str, object],
    path: str,
    *,
    elements: list[ClipElement],
) -> ClipAudioFade | None:
    """Decode the optional Clip-owned audio fade (Audio Contract).

    Absence and ``null`` both mean "no fade", mirroring the other optional
    additive Clip mappings (``compositing.animation``, effect ``mask`` /
    ``active_range``); a document written before this field existed therefore
    stays a valid document of the current schema. The Clip constructor owns the
    "audio member required" invariant instead of duplicating it here.
    """

    value = data.get("audio_fade", _MISSING)
    mapping_path = f"{path}.audio_fade"
    if value is _MISSING or value is None:
        return None
    mapping = _closed_mapping(value, mapping_path, _AUDIO_FADE_FIELDS)
    try:
        return ClipAudioFade(
            fade_in=_parse_time(
                _required(mapping, "fade_in", f"{mapping_path}.fade_in"),
                f"{mapping_path}.fade_in",
            ),
            fade_out=_parse_time(
                _required(mapping, "fade_out", f"{mapping_path}.fade_out"),
                f"{mapping_path}.fade_out",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _resolve_clip_effects(
    data: Mapping[str, object],
    path: str,
    *,
    elements: list[ClipElement],
) -> tuple[ClipEffect, ...]:
    """Decode the optional Clip-owned effect stack (Contract section 3.6).

    Absence means the canonical empty stack. A Clip without a video element
    must not carry the field; a Clip with a video element may carry any number
    of closed crop/blur/sharpen entries. Illegal entries are typed format
    rejections so an unknown kind can never be guessed into a built-in one.
    """

    value = data.get("effects", _MISSING)
    if value is _MISSING or not elements:
        # The Clip itself rejects the empty element list; do not mask that
        # invariant with an effects-presence mismatch derived from it.
        return ()
    if not any(isinstance(element, VideoElement) for element in elements):
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Clip without a video element must not carry effects",
            path=f"{path}.effects",
        )
    items = _array(value, f"{path}.effects")
    effects = tuple(
        _parse_effect(item, f"{path}.effects[{index}]")
        for index, item in enumerate(items)
    )
    seen: set[str] = set()
    for effect in effects:
        if effect.id in seen:
            raise ProjectFormatError(
                ProjectFormatErrorCode.INVALID_FIELD,
                "Effect IDs must be unique within a Clip",
                path=f"{path}.effects",
                entity_id=effect.id,
            )
        seen.add(effect.id)
    return effects


def _effect_document(effect: ClipEffect) -> dict[str, JSONValue]:
    document: dict[str, JSONValue] = {
        "id": effect.id,
        "kind": effect.kind.value,
        "params": _effect_params_document(effect),
        "enabled": effect.enabled,
    }
    if effect.active_range is not None:
        document["active_range"] = _range_document(effect.active_range)
    if effect.mask is not None:
        document["mask"] = _mask_document(effect.mask)
    return document


def _effect_params_document(effect: ClipEffect) -> dict[str, JSONValue]:
    params = effect.params
    if isinstance(params, CropEffectParams):
        return {
            "left": _signed_rational_document(params.left),
            "top": _signed_rational_document(params.top),
            "right": _signed_rational_document(params.right),
            "bottom": _signed_rational_document(params.bottom),
        }
    if isinstance(params, BlurEffectParams):
        return {"radius": _signed_rational_document(params.radius)}
    if isinstance(params, SharpenEffectParams):
        return {"amount": _signed_rational_document(params.amount)}
    if isinstance(params, ChromaKeyEffectParams):
        return {
            "key_red": _signed_rational_document(params.key_red),
            "key_green": _signed_rational_document(params.key_green),
            "key_blue": _signed_rational_document(params.key_blue),
            "similarity": _signed_rational_document(params.similarity),
            "feather": _signed_rational_document(params.feather),
        }
    raise TypeError("ClipEffect carries an unsupported parameter value")


def _mask_document(mask: EffectMask) -> dict[str, JSONValue]:
    return {
        "shape": mask.shape.value,
        "center_x": _signed_rational_document(mask.center_x),
        "center_y": _signed_rational_document(mask.center_y),
        "width": _signed_rational_document(mask.width),
        "height": _signed_rational_document(mask.height),
        "feather": _signed_rational_document(mask.feather),
        "invert": mask.invert,
    }


def _parse_effect(value: object, path: str) -> ClipEffect:
    data = _closed_mapping(value, path, _EFFECT_FIELDS)
    kind_text = _string(_required(data, "kind", f"{path}.kind"), f"{path}.kind")
    try:
        kind = ClipEffectKind(kind_text)
    except ValueError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Effect kind is not a supported token",
            path=f"{path}.kind",
            details={"value": kind_text},
        ) from error
    try:
        params = _parse_effect_params(
            kind,
            _required(data, "params", f"{path}.params"),
            f"{path}.params",
        )
    except CoreError as error:
        raise _format_from_core(error) from error
    enabled = _boolean(
        _required(data, "enabled", f"{path}.enabled"), f"{path}.enabled"
    )
    mask_value = data.get("mask", _MISSING)
    mask = (
        None
        if mask_value is _MISSING
        else _parse_mask(mask_value, f"{path}.mask")
    )
    try:
        return ClipEffect(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            kind=kind,
            params=params,
            enabled=enabled,
            mask=mask,
            active_range=(
                _parse_range(data["active_range"], f"{path}.active_range")
                if "active_range" in data else None
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_effect_params(
    kind: ClipEffectKind,
    value: object,
    path: str,
) -> (
    CropEffectParams
    | BlurEffectParams
    | SharpenEffectParams
    | ChromaKeyEffectParams
):
    data = _closed_mapping(value, path, None)
    if kind is ClipEffectKind.CROP:
        _require_closed_fields(data, path, _CROP_FIELDS)
        return CropEffectParams(
            left=_parse_signed_rational(
                _required(data, "left", f"{path}.left"), f"{path}.left"
            ),
            top=_parse_signed_rational(
                _required(data, "top", f"{path}.top"), f"{path}.top"
            ),
            right=_parse_signed_rational(
                _required(data, "right", f"{path}.right"), f"{path}.right"
            ),
            bottom=_parse_signed_rational(
                _required(data, "bottom", f"{path}.bottom"), f"{path}.bottom"
            ),
        )
    if kind is ClipEffectKind.BLUR:
        _require_closed_fields(data, path, _BLUR_FIELDS)
        radius = _parse_signed_rational(
            _required(data, "radius", f"{path}.radius"), f"{path}.radius"
        )
        if radius < 0 or radius > CLIP_EFFECT_BLUR_RADIUS_MAX:
            _invalid_compositing(
                f"{path}.radius", "blur radius is outside the supported range"
            )
        return BlurEffectParams(radius=radius)
    if kind is ClipEffectKind.CHROMA_KEY:
        _require_closed_fields(data, path, _CHROMA_KEY_FIELDS)
        values = {}
        for field_name in sorted(_CHROMA_KEY_FIELDS):
            parsed = _parse_signed_rational(
                _required(data, field_name, f"{path}.{field_name}"),
                f"{path}.{field_name}",
            )
            if parsed < 0 or parsed > 1:
                _invalid_compositing(
                    f"{path}.{field_name}",
                    "chroma key value must be within [0, 1]",
                )
            values[field_name] = parsed
        return ChromaKeyEffectParams(**values)
    _require_closed_fields(data, path, _SHARPEN_FIELDS)
    amount = _parse_signed_rational(
        _required(data, "amount", f"{path}.amount"), f"{path}.amount"
    )
    if amount < 0 or amount > 1:
        _invalid_compositing(
            f"{path}.amount", "sharpen amount must be within [0, 1]"
        )
    return SharpenEffectParams(amount=amount)


def _parse_mask(value: object, path: str) -> EffectMask:
    data = _closed_mapping(value, path, _MASK_FIELDS)
    shape_text = _string(
        _required(data, "shape", f"{path}.shape"), f"{path}.shape"
    )
    try:
        shape = EffectMaskShape(shape_text)
    except ValueError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Mask shape is not a supported token",
            path=f"{path}.shape",
            details={"value": shape_text},
        ) from error
    try:
        return EffectMask(
            shape=shape,
            center_x=_parse_signed_rational(
                _required(data, "center_x", f"{path}.center_x"),
                f"{path}.center_x",
            ),
            center_y=_parse_signed_rational(
                _required(data, "center_y", f"{path}.center_y"),
                f"{path}.center_y",
            ),
            width=_parse_signed_rational(
                _required(data, "width", f"{path}.width"), f"{path}.width"
            ),
            height=_parse_signed_rational(
                _required(data, "height", f"{path}.height"), f"{path}.height"
            ),
            feather=_parse_signed_rational(
                _required(data, "feather", f"{path}.feather"),
                f"{path}.feather",
            ),
            invert=_boolean(
                _required(data, "invert", f"{path}.invert"), f"{path}.invert"
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _compositing_document(compositing: ClipCompositing) -> dict[str, JSONValue]:
    transform = compositing.transform
    document: dict[str, JSONValue] = {
        "transform": {
            "position_x": _signed_rational_document(transform.position_x),
            "position_y": _signed_rational_document(transform.position_y),
            "scale": _signed_rational_document(transform.scale),
            "rotation_degrees_cw": _signed_rational_document(
                transform.rotation_degrees_cw
            ),
            "mirror_horizontal": transform.mirror_horizontal,
        },
        "opacity": _signed_rational_document(compositing.opacity),
        "blend_mode": compositing.blend_mode.value,
    }
    if compositing.animation is not None:
        document["animation"] = _animation_document(compositing.animation)
    return document


def _animation_document(animation: ClipAnimation) -> dict[str, JSONValue]:
    document: dict[str, JSONValue] = {}
    for parameter in AnimatableParameter:
        track = animation.track(parameter)
        if track is None:
            continue
        document[parameter.value] = {
            "keyframes": [
                _keyframe_document(keyframe) for keyframe in track.keyframes
            ]
        }
    return document


def _keyframe_document(keyframe: ScalarKeyframe | PositionKeyframe) -> dict[str, JSONValue]:
    document: dict[str, JSONValue] = {
        "id": keyframe.id,
        "time": _time_document(keyframe.time),
        "interpolation": keyframe.interpolation.value,
    }
    if isinstance(keyframe, PositionKeyframe):
        document["x"] = _signed_rational_document(keyframe.value.x)
        document["y"] = _signed_rational_document(keyframe.value.y)
    else:
        document["value"] = _signed_rational_document(keyframe.value)
    return document


def _parse_animation(value: object, path: str) -> ClipAnimation:
    data = _closed_mapping(value, path, _ANIMATION_FIELDS)
    tracks: dict[str, ParameterTrack | None] = {
        "position": None,
        "scale": None,
        "rotation": None,
        "opacity": None,
    }
    for field_name, parameter in (
        ("position", AnimatableParameter.POSITION),
        ("scale", AnimatableParameter.SCALE),
        ("rotation", AnimatableParameter.ROTATION),
        ("opacity", AnimatableParameter.OPACITY),
    ):
        if field_name not in data:
            continue
        tracks[field_name] = _parse_track(
            data[field_name], f"{path}.{field_name}", parameter
        )
    try:
        return ClipAnimation(**tracks)
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_track(
    value: object,
    path: str,
    parameter: AnimatableParameter,
) -> ParameterTrack:
    data = _closed_mapping(value, path, _TRACK_FIELDS)
    raw = _array(_required(data, "keyframes", f"{path}.keyframes"), f"{path}.keyframes")
    if not raw:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "an animated parameter needs at least one keyframe",
            path=f"{path}.keyframes",
        )
    keyframes = [
        _parse_keyframe(entry, f"{path}.keyframes[{index}]", parameter)
        for index, entry in enumerate(raw)
    ]
    try:
        return ParameterTrack(parameter=parameter, keyframes=tuple(keyframes))
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_keyframe(
    value: object,
    path: str,
    parameter: AnimatableParameter,
) -> ScalarKeyframe | PositionKeyframe:
    is_position = parameter is AnimatableParameter.POSITION
    fields = _POSITION_KEYFRAME_FIELDS if is_position else _SCALAR_KEYFRAME_FIELDS
    data = _closed_mapping(value, path, fields)
    keyframe_id = _string(_required(data, "id", f"{path}.id"), f"{path}.id")
    time = _parse_time(
        _required(data, "time", f"{path}.time"), f"{path}.time"
    )
    interpolation_text = _string(
        _required(data, "interpolation", f"{path}.interpolation"),
        f"{path}.interpolation",
    )
    try:
        interpolation = KeyframeInterpolation(interpolation_text)
    except ValueError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "keyframe interpolation is not a supported token",
            path=f"{path}.interpolation",
            details={"value": interpolation_text},
        ) from error
    try:
        if is_position:
            return PositionKeyframe(
                id=keyframe_id,
                time=time,
                value=PositionValue(
                    x=_parse_signed_rational(
                        _required(data, "x", f"{path}.x"), f"{path}.x"
                    ),
                    y=_parse_signed_rational(
                        _required(data, "y", f"{path}.y"), f"{path}.y"
                    ),
                ),
                interpolation=interpolation,
            )
        return ScalarKeyframe(
            id=keyframe_id,
            time=time,
            value=_parse_signed_rational(
                _required(data, "value", f"{path}.value"), f"{path}.value"
            ),
            interpolation=interpolation,
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_compositing(value: object, path: str) -> ClipCompositing:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, _COMPOSITING_FIELDS)
    transform_path = f"{path}.transform"
    transform = _closed_mapping(
        _required(data, "transform", transform_path), transform_path, None
    )
    _require_closed_fields(transform, transform_path, _TRANSFORM_FIELDS)
    position_x = _parse_signed_rational(
        _required(transform, "position_x", f"{transform_path}.position_x"),
        f"{transform_path}.position_x",
    )
    position_y = _parse_signed_rational(
        _required(transform, "position_y", f"{transform_path}.position_y"),
        f"{transform_path}.position_y",
    )
    scale = _parse_signed_rational(
        _required(transform, "scale", f"{transform_path}.scale"),
        f"{transform_path}.scale",
    )
    rotation = _parse_signed_rational(
        _required(
            transform,
            "rotation_degrees_cw",
            f"{transform_path}.rotation_degrees_cw",
        ),
        f"{transform_path}.rotation_degrees_cw",
    )
    # ``mirror_horizontal`` is a canonical additive flag in the same closed
    # transform mapping: omission means the identity (no user mirror), exactly
    # like the documented empty-effect-stack default, and the writer always
    # emits it. It is deliberately not a negative ``scale``.
    mirror_horizontal = (
        _boolean(
            transform["mirror_horizontal"],
            f"{transform_path}.mirror_horizontal",
        )
        if "mirror_horizontal" in transform
        else False
    )
    opacity = _parse_signed_rational(
        _required(data, "opacity", f"{path}.opacity"),
        f"{path}.opacity",
    )
    blend_text = _string(
        _required(data, "blend_mode", f"{path}.blend_mode"),
        f"{path}.blend_mode",
    )
    try:
        blend_mode = ClipBlendMode(blend_text)
    except ValueError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "compositing blend_mode is not a supported token",
            path=f"{path}.blend_mode",
            details={"value": blend_text},
        ) from error
    if abs(position_x) > CLIP_TRANSFORM_POSITION_LIMIT:
        _invalid_compositing(
            f"{transform_path}.position_x", "position_x exceeds the position limit"
        )
    if abs(position_y) > CLIP_TRANSFORM_POSITION_LIMIT:
        _invalid_compositing(
            f"{transform_path}.position_y", "position_y exceeds the position limit"
        )
    if scale < CLIP_TRANSFORM_SCALE_MIN or scale > CLIP_TRANSFORM_SCALE_MAX:
        _invalid_compositing(
            f"{transform_path}.scale", "scale is outside the supported range"
        )
    if not (Fraction(0) <= rotation < Fraction(360)):
        _invalid_compositing(
            f"{transform_path}.rotation_degrees_cw",
            "rotation_degrees_cw must be in canonical [0, 360)",
        )
    if not (Fraction(0) <= opacity <= Fraction(1)):
        _invalid_compositing(f"{path}.opacity", "opacity must be within [0, 1]")
    try:
        return ClipCompositing(
            transform=ClipTransform(
                position_x=position_x,
                position_y=position_y,
                scale=scale,
                rotation_degrees_cw=rotation,
                mirror_horizontal=mirror_horizontal,
            ),
            opacity=opacity,
            blend_mode=blend_mode,
            animation=(
                _parse_animation(data["animation"], f"{path}.animation")
                if "animation" in data
                else None
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _invalid_compositing(path: str, message: str) -> None:
    raise ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        message,
        path=path,
    )


def _element_document(element: ClipElement) -> dict[str, JSONValue]:
    document: dict[str, JSONValue] = {
        "kind": element.kind.value,
        "id": element.id,
        "asset_id": element.asset_id,
        "stream_id": element.stream_id,
        "source_range": _range_document(element.source_range),
        "clip_range": _range_document(element.clip_range),
        "conform": element.conform.value,
    }
    if isinstance(element, AudioElement):
        document["muted"] = element.muted
        document["mix"] = _audio_mix_document(element.mix)
    return document


def _audio_mix_document(mix: AudioElementMix) -> dict[str, JSONValue]:
    """Encode one Audio Element mix, including the optional insert chain.

    ``effects`` is written only when the Element owns one, so a mix without an
    insert chain stays the same three-key mapping it always was. The chain is a
    closed, fixed-order pair of stages: no arbitrary effect list, no ordering
    token and no plugin identity is persisted.
    """

    document: dict[str, JSONValue] = {
        "level_db": _signed_rational_document(mix.level_db),
        "channels": (
            None if mix.channels is None else list(mix.channels)
        ),
    }
    if mix.effects is not None:
        effects: dict[str, JSONValue] = {}
        if mix.effects.equalizer is not None:
            effects["equalizer"] = _equalizer_document(mix.effects.equalizer)
        if mix.effects.compressor is not None:
            effects["compressor"] = _compressor_document(
                mix.effects.compressor
            )
        document["effects"] = effects
    return document


def _eq_band_document(band: AudioEqBand) -> dict[str, JSONValue]:
    return {
        "frequency_hz": _signed_rational_document(band.frequency_hz),
        "gain_db": _signed_rational_document(band.gain_db),
        "q": _signed_rational_document(band.q),
    }


def _equalizer_document(equalizer: AudioEqualizer) -> dict[str, JSONValue]:
    return {
        "enabled": equalizer.enabled,
        "low_shelf": _eq_band_document(equalizer.low_shelf),
        "peaking": _eq_band_document(equalizer.peaking),
        "high_shelf": _eq_band_document(equalizer.high_shelf),
    }


def _compressor_document(
    compressor: AudioCompressor,
) -> dict[str, JSONValue]:
    return {
        "enabled": compressor.enabled,
        "threshold_db": _signed_rational_document(compressor.threshold_db),
        "ratio": _signed_rational_document(compressor.ratio),
        "attack_ms": _signed_rational_document(compressor.attack_ms),
        "release_ms": _signed_rational_document(compressor.release_ms),
        "knee_db": _signed_rational_document(compressor.knee_db),
        "makeup_db": _signed_rational_document(compressor.makeup_db),
    }


def _parse_audio_effects(
    value: object, path: str
) -> AudioElementEffects:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"equalizer", "compressor"})
    if not data:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD,
            "Audio effects must declare at least one stage; omit the field "
            "for no effects",
            path=path,
        )
    return AudioElementEffects(
        equalizer=(
            None
            if "equalizer" not in data
            else _parse_equalizer(data["equalizer"], f"{path}.equalizer")
        ),
        compressor=(
            None
            if "compressor" not in data
            else _parse_compressor(data["compressor"], f"{path}.compressor")
        ),
    )


def _parse_eq_band(value: object, path: str) -> AudioEqBand:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"frequency_hz", "gain_db", "q"})
    try:
        return AudioEqBand(
            frequency_hz=_parse_signed_rational(
                _required(data, "frequency_hz", f"{path}.frequency_hz"),
                f"{path}.frequency_hz",
            ),
            gain_db=_parse_signed_rational(
                _required(data, "gain_db", f"{path}.gain_db"),
                f"{path}.gain_db",
            ),
            q=_parse_signed_rational(
                _required(data, "q", f"{path}.q"),
                f"{path}.q",
            ),
        )
    except CoreError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD, error.message, path=path,
        ) from error


def _parse_equalizer(value: object, path: str) -> AudioEqualizer:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(
        data,
        path,
        {"enabled", "low_shelf", "peaking", "high_shelf"},
    )
    try:
        return AudioEqualizer(
            low_shelf=_parse_eq_band(
                _required(data, "low_shelf", f"{path}.low_shelf"),
                f"{path}.low_shelf",
            ),
            peaking=_parse_eq_band(
                _required(data, "peaking", f"{path}.peaking"),
                f"{path}.peaking",
            ),
            high_shelf=_parse_eq_band(
                _required(data, "high_shelf", f"{path}.high_shelf"),
                f"{path}.high_shelf",
            ),
            enabled=_boolean(
                _required(data, "enabled", f"{path}.enabled"),
                f"{path}.enabled",
            ),
        )
    except CoreError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD, error.message, path=path,
        ) from error


def _parse_compressor(value: object, path: str) -> AudioCompressor:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(
        data,
        path,
        {
            "enabled",
            "threshold_db",
            "ratio",
            "attack_ms",
            "release_ms",
            "knee_db",
            "makeup_db",
        },
    )

    def rational(name: str) -> Fraction:
        return _parse_signed_rational(
            _required(data, name, f"{path}.{name}"), f"{path}.{name}"
        )

    try:
        return AudioCompressor(
            threshold_db=rational("threshold_db"),
            ratio=rational("ratio"),
            attack_ms=rational("attack_ms"),
            release_ms=rational("release_ms"),
            knee_db=rational("knee_db"),
            makeup_db=rational("makeup_db"),
            enabled=_boolean(
                _required(data, "enabled", f"{path}.enabled"),
                f"{path}.enabled",
            ),
        )
    except CoreError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD, error.message, path=path,
        ) from error


def _parse_element(value: object, path: str) -> ClipElement:
    data = _closed_mapping(value, path, None)
    kind = _string(_required(data, "kind", f"{path}.kind"), f"{path}.kind")
    if kind == "video":
        _require_closed_fields(data, path, _MEDIA_ELEMENT_FIELDS)
        return _parse_video_element(data, path)
    if kind == "audio":
        _require_closed_fields(data, path, _AUDIO_ELEMENT_FIELDS)
        return _parse_audio_element(data, path)
    raise ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        "Element kind must be video or audio",
        path=f"{path}.kind",
        details={"value": kind},
    )


def _parse_video_element(
    data: Mapping[str, object], path: str
) -> VideoElement:
    fields = _element_identity_fields(data, path)
    try:
        return VideoElement(
            id=fields["id"],
            asset_id=fields["asset_id"],
            stream_id=fields["stream_id"],
            source_range=fields["source_range"],
            clip_range=fields["clip_range"],
            conform=fields["conform"],
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_audio_element(
    data: Mapping[str, object], path: str
) -> AudioElement:
    fields = _element_identity_fields(data, path)
    muted = _boolean(
        _required(data, "muted", f"{path}.muted"),
        f"{path}.muted",
    )
    try:
        return AudioElement(
            id=fields["id"],
            asset_id=fields["asset_id"],
            stream_id=fields["stream_id"],
            source_range=fields["source_range"],
            clip_range=fields["clip_range"],
            conform=fields["conform"],
            muted=muted,
            mix=_parse_audio_mix(
                _required(data, "mix", f"{path}.mix"), f"{path}.mix",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_audio_mix(value: object, path: str) -> AudioElementMix:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, {"level_db", "channels", "effects"})
    level = _parse_signed_rational(
        _required(data, "level_db", f"{path}.level_db"),
        f"{path}.level_db",
    )
    channels = _required(data, "channels", f"{path}.channels")
    if channels is not None:
        channels = tuple(_array(channels, f"{path}.channels"))
    effects = (
        None
        if "effects" not in data
        else _parse_audio_effects(data["effects"], f"{path}.effects")
    )
    try:
        return AudioElementMix(level, channels, effects)
    except CoreError as error:
        raise ProjectFormatError(
            ProjectFormatErrorCode.INVALID_FIELD, error.message, path=path,
        ) from error


def _element_identity_fields(
    data: Mapping[str, object], path: str
) -> dict[str, object]:
    conform = _parse_enum(
        ConformPolicy,
        _required(data, "conform", f"{path}.conform"),
        f"{path}.conform",
    )
    if not isinstance(conform, ConformPolicy):  # pragma: no cover - defensive
        _invalid_field(f"{path}.conform", conform, "conform policy")
    return {
        "id": _string(_required(data, "id", f"{path}.id"), f"{path}.id"),
        "asset_id": _string(
            _required(data, "asset_id", f"{path}.asset_id"),
            f"{path}.asset_id",
        ),
        "stream_id": _string(
            _required(data, "stream_id", f"{path}.stream_id"),
            f"{path}.stream_id",
        ),
        "source_range": _parse_range(
            _required(data, "source_range", f"{path}.source_range"),
            f"{path}.source_range",
        ),
        "clip_range": _parse_range(
            _required(data, "clip_range", f"{path}.clip_range"),
            f"{path}.clip_range",
        ),
        "conform": conform,
    }
