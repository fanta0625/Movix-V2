"""Public pure-value entry for the single shared Program compositor.

This module owns the ``movix.media`` face of the one physical compositor: it
accepts already normalized 8-bit RGB24 layer rasters plus the caller's Core
display transform, source pixel aspect, Clip transform and Normal opacity, and
returns the final Canvas RGB24 bytes.  It never imports ``movix.program`` or
``movix.export`` and never reads Project/Timeline semantics; the caller (the
Program/Export adapter) decides the ordered layer stack and every parameter.

The physical implementation is the local Rust ``movix._native`` compositor;
Preview and Export both call this one entry, so there is no second
implementation.  Per the Color Management Contract the caller supplies the
normalized BT.709 RGB24 raster and the resolved Clip grade kernel; physical
normalization and grading happen before this sampling/compositing stage.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import TYPE_CHECKING

from movix.core import (
    BlurEffectParams,
    ChromaKeyEffectParams,
    ClipBlendMode,
    ClipColorAdjustments,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CropEffectParams,
    EffectMask,
    EffectMaskShape,
    ProgramCanvas,
    SharpenEffectParams,
    VideoDisplayTransform,
)

from ._native import load_native_module
from .color import encode_native_color_grade
from .errors import _media_error
from .lut import ResolvedCreativeLut, encode_native_lut

if TYPE_CHECKING:  # pragma: no cover - typing-only import
    from .caption_rendering import CaptionPaint
    from .graphics_rendering import GraphicsPaint


@dataclass(frozen=True, slots=True)
class CanvasCompositorLayer:
    """One normalized RGB24 layer and its exact compositing parameters.

    ``raster`` is tightly packed RGB24 (``width * height * 3`` bytes) in the
    normalized input representation.  ``display_transform`` is the Core
    ``VideoDisplayTransform`` (horizontal mirror first, then clockwise
    rotation) and ``source_pixel_aspect_ratio`` is the admission resource fact.
    ``transform`` / ``opacity`` / ``blend_mode`` are the Clip-owned values;
    ``transform.mirror_horizontal`` is the Clip-owned geometry switch applied
    by the compositor after the effect stack and before scale/rotation.
    """

    raster: bytes
    width: int
    height: int
    display_transform: VideoDisplayTransform
    source_pixel_aspect_ratio: Fraction
    transform: ClipTransform
    opacity: Fraction
    blend_mode: ClipBlendMode = ClipBlendMode.NORMAL
    transition_group: int | None = None
    mix_weight: Fraction = Fraction(1)
    fade_color: tuple[int, int, int] | None = None
    effects: tuple[ClipEffect, ...] = ()
    color: ClipColorAdjustments = field(
        default_factory=ClipColorAdjustments
    )
    lut: ResolvedCreativeLut | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.raster, bytes):
            raise TypeError("CanvasCompositorLayer raster must be bytes")
        for field_name in ("width", "height"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(
                    f"CanvasCompositorLayer {field_name} must be a positive integer"
                )
        expected = self.width * self.height * 3
        if len(self.raster) != expected:
            raise ValueError(
                "CanvasCompositorLayer raster must be tightly packed RGB24"
            )
        if not isinstance(self.display_transform, VideoDisplayTransform):
            raise TypeError(
                "CanvasCompositorLayer display_transform must be a "
                "VideoDisplayTransform"
            )
        if (
            not isinstance(self.source_pixel_aspect_ratio, Fraction)
            or self.source_pixel_aspect_ratio <= 0
        ):
            raise ValueError(
                "CanvasCompositorLayer source_pixel_aspect_ratio must be a "
                "positive Fraction"
            )
        if not isinstance(self.transform, ClipTransform):
            raise TypeError("CanvasCompositorLayer transform must be a ClipTransform")
        if not isinstance(self.opacity, Fraction) or not 0 <= self.opacity <= 1:
            raise ValueError("CanvasCompositorLayer opacity must be a Fraction in [0, 1]")
        if not isinstance(self.blend_mode, ClipBlendMode):
            raise TypeError("CanvasCompositorLayer blend_mode must be a ClipBlendMode")
        if self.transition_group is not None and (
            isinstance(self.transition_group, bool)
            or not isinstance(self.transition_group, int)
            or self.transition_group < 0
        ):
            raise ValueError(
                "CanvasCompositorLayer transition_group must be a "
                "non-negative integer or None"
            )
        if (
            not isinstance(self.mix_weight, Fraction)
            or isinstance(self.mix_weight, bool)
            or not 0 <= self.mix_weight <= 1
        ):
            raise ValueError(
                "CanvasCompositorLayer mix_weight must be a Fraction in [0, 1]"
            )
        if self.transition_group is None and (
            self.mix_weight != Fraction(1) or self.fade_color is not None
        ):
            raise ValueError(
                "transition parameters require a transition_group"
            )
        if self.fade_color is not None:
            if (
                not isinstance(self.fade_color, tuple)
                or len(self.fade_color) != 3
                or any(
                    isinstance(value, bool)
                    or not isinstance(value, int)
                    or not 0 <= value <= 255
                    for value in self.fade_color
                )
            ):
                raise ValueError(
                    "CanvasCompositorLayer fade_color must be an RGB triple"
                )
        if not isinstance(self.effects, tuple) or any(
            not isinstance(effect, ClipEffect) or not effect.enabled
            for effect in self.effects
        ):
            raise TypeError(
                "CanvasCompositorLayer effects must be a tuple of enabled "
                "ClipEffect values"
            )
        if not isinstance(self.color, ClipColorAdjustments):
            raise TypeError(
                "CanvasCompositorLayer color must be ClipColorAdjustments"
            )
        if self.lut is not None and not isinstance(
            self.lut, ResolvedCreativeLut
        ):
            raise TypeError(
                "CanvasCompositorLayer lut must be a ResolvedCreativeLut or "
                "None"
            )


def compose_program_canvas_layers(
    canvas: ProgramCanvas,
    layers: Sequence[CanvasCompositorLayer],
    *,
    caption: CaptionPaint | None = None,
    graphics: GraphicsPaint | None = None,
    raster_scale: Fraction = Fraction(1),
) -> bytes:
    """Compose ordered layers (bottom-to-top) into the final Canvas RGB24.

    The returned bytes are tightly packed ``round(CW * CP * S) x round(CH * S)``
    RGB24 where ``S`` is ``raster_scale``.  ``S = 1`` is the canonical Program
    canvas raster that Export always uses.  A preview tier passes its exact
    derived scale, so the whole composition (and the shared overlay stages) run
    at the raster that is actually displayed: the canvas extent, the Clip
    positions in canvas pixels and the effects that are defined per source
    display pixel follow the same exact factor, so the composition, the effect
    order and the effect strength never depend on the tier.

    Every layer must already be normalized RGB24; this function does not decode,
    interpret color, re-select layers or re-order them.  An optional caption is
    painted by the same native caption stage used by
    ``paint_caption_on_canvas``, and optional Title/Graphics objects by the same
    native graphics stage used by ``paint_graphics_on_canvas``, both after the
    video layers are composed (video first, then Title/Graphics in Track order,
    then the main Caption Track).
    """

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    if not isinstance(raster_scale, Fraction) or isinstance(raster_scale, bool):
        raise TypeError("raster_scale must be an exact Fraction")
    if not Fraction(0) < raster_scale <= Fraction(1):
        raise ValueError("raster_scale must stay inside (0, 1]")
    if isinstance(layers, (str, bytes)) or not isinstance(layers, Sequence):
        raise TypeError("layers must be a sequence of CanvasCompositorLayer")
    materialized = tuple(layers)
    for layer in materialized:
        if not isinstance(layer, CanvasCompositorLayer):
            raise TypeError("layers must contain CanvasCompositorLayer values")
    module = load_native_module()
    native_layers = [_to_native_layer(module, layer) for layer in materialized]
    native_caption = None
    if caption is not None:
        from .caption_rendering import CaptionPaint, _to_native_caption

        if not isinstance(caption, CaptionPaint):
            raise TypeError("caption must be a CaptionPaint")
        native_caption = _to_native_caption(module, caption)
    native_graphics = None
    if graphics is not None:
        from .graphics_rendering import GraphicsPaint, _to_native_graphics

        if not isinstance(graphics, GraphicsPaint):
            raise TypeError("graphics must be a GraphicsPaint")
        fonts = getattr(graphics, "fonts", None)
        native_graphics = _to_native_graphics(
            module,
            graphics,
            fonts if isinstance(fonts, tuple) else None,
            canvas,
        )
    aspect = canvas.pixel_aspect_ratio
    try:
        payload = module.compose_canvas_layers(
            canvas.width_pixels,
            canvas.height_pixels,
            aspect.numerator,
            aspect.denominator,
            native_layers,
            caption=native_caption,
            graphics=native_graphics,
            preview_scale_num=raster_scale.numerator,
            preview_scale_den=raster_scale.denominator,
        )
    except module.NativeMediaError as error:
        code, message, index = _native_error_parts(error)
        raise _media_error(code, message, container_stream_index=index) from None
    return bytes(payload)


def _to_native_layer(module: object, layer: CanvasCompositorLayer) -> object:
    transform = layer.transform
    return module.NativeCompositorLayer(
        layer.raster,
        layer.width,
        layer.height,
        layer.display_transform.mirrored_horizontally,
        layer.display_transform.rotation_degrees_cw,
        layer.source_pixel_aspect_ratio.numerator,
        layer.source_pixel_aspect_ratio.denominator,
        transform.position_x.numerator,
        transform.position_x.denominator,
        transform.position_y.numerator,
        transform.position_y.denominator,
        transform.scale.numerator,
        transform.scale.denominator,
        transform.rotation_degrees_cw.numerator,
        transform.rotation_degrees_cw.denominator,
        layer.opacity.numerator,
        layer.opacity.denominator,
        -1 if layer.transition_group is None else layer.transition_group,
        layer.mix_weight.numerator,
        layer.mix_weight.denominator,
        None if layer.fade_color is None else layer.fade_color[0],
        None if layer.fade_color is None else layer.fade_color[1],
        None if layer.fade_color is None else layer.fade_color[2],
        blend_mode=layer.blend_mode.value,
        effects=[_to_native_effect(module, effect) for effect in layer.effects],
        color_grade=encode_native_color_grade(module, layer.color),
        clip_mirrored_horizontally=transform.mirror_horizontal,
        creative_lut=(
            None
            if layer.lut is None
            else encode_native_lut(
                module,
                size=layer.lut.grid.size,
                intensity=layer.lut.intensity,
                data=layer.lut.grid.data,
            )
        ),
    )


_EFFECT_KIND_TOKENS = {
    ClipEffectKind.CROP: 0,
    ClipEffectKind.BLUR: 1,
    ClipEffectKind.SHARPEN: 2,
    ClipEffectKind.CHROMA_KEY: 3,
}
_MASK_SHAPE_TOKENS = {
    EffectMaskShape.RECTANGLE: 0,
    EffectMaskShape.ELLIPSE: 1,
}


def _to_native_effect(module: object, effect: ClipEffect) -> object:
    """Encode one exact effect entry as a native pure value.

    Only the branch that matches the closed kind is filled; the other exact
    fields keep their neutral default so an unused field can never leak into
    the pixel stage. A crop entry can never carry a mask (Core already rejects
    that), so the native mask is attached only for blur/sharpen.
    """

    crop_left = crop_top = crop_right = crop_bottom = Fraction(0)
    blur_radius = Fraction(0)
    sharpen_amount = Fraction(0)
    key_red = key_green = key_blue = Fraction(0)
    key_similarity = key_feather = Fraction(0)
    params = effect.params
    if isinstance(params, CropEffectParams):
        crop_left = params.left
        crop_top = params.top
        crop_right = params.right
        crop_bottom = params.bottom
    elif isinstance(params, BlurEffectParams):
        blur_radius = params.radius
    elif isinstance(params, SharpenEffectParams):
        sharpen_amount = params.amount
    elif isinstance(params, ChromaKeyEffectParams):
        key_red = params.key_red
        key_green = params.key_green
        key_blue = params.key_blue
        key_similarity = params.similarity
        key_feather = params.feather
    else:  # pragma: no cover - Core already rejects unknown params
        raise TypeError("effect carries unsupported params")
    mask = None
    if effect.mask is not None:
        mask = _to_native_mask(module, effect.mask)
    return module.NativeEffect(
        _EFFECT_KIND_TOKENS[effect.kind],
        crop_left.numerator,
        crop_left.denominator,
        crop_top.numerator,
        crop_top.denominator,
        crop_right.numerator,
        crop_right.denominator,
        crop_bottom.numerator,
        crop_bottom.denominator,
        blur_radius.numerator,
        blur_radius.denominator,
        sharpen_amount.numerator,
        sharpen_amount.denominator,
        mask=mask,
        key_red_num=key_red.numerator,
        key_red_den=key_red.denominator,
        key_green_num=key_green.numerator,
        key_green_den=key_green.denominator,
        key_blue_num=key_blue.numerator,
        key_blue_den=key_blue.denominator,
        key_similarity_num=key_similarity.numerator,
        key_similarity_den=key_similarity.denominator,
        key_feather_num=key_feather.numerator,
        key_feather_den=key_feather.denominator,
    )


def encode_native_effect(module: object, effect: ClipEffect) -> object:
    """Encode one Core effect entry as the native pure-value effect.

    Preview and the offline offline compositor transport the exact same Core
    values; this is the single encoder so both paths cannot drift.
    """

    if not isinstance(effect, ClipEffect):
        raise TypeError("effect must be a ClipEffect")
    return _to_native_effect(module, effect)


def _to_native_mask(module: object, mask: EffectMask) -> object:
    return module.NativeEffectMask(
        _MASK_SHAPE_TOKENS[mask.shape],
        mask.center_x.numerator,
        mask.center_x.denominator,
        mask.center_y.numerator,
        mask.center_y.denominator,
        mask.width.numerator,
        mask.width.denominator,
        mask.height.numerator,
        mask.height.denominator,
        mask.feather.numerator,
        mask.feather.denominator,
        mask.invert,
    )


def _native_error_parts(error: BaseException) -> tuple[str, str, int | None]:
    args = getattr(error, "args", ())
    code = str(args[0]) if len(args) > 0 else "media_compose_failed"
    message = str(args[1]) if len(args) > 1 else code
    index = args[2] if len(args) > 2 else None
    if isinstance(index, bool) or not isinstance(index, int):
        index = None
    return code, message, index


__all__ = [
    "CanvasCompositorLayer",
    "compose_program_canvas_layers",
    "encode_native_effect",
]
