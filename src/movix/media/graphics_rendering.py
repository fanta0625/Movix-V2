"""Public pure-value face for the single shared Title/Graphics rasterizer.

This module owns the `movix.media` side of the one physical graphics stage: it
accepts already-resolved Core graphics objects (Title, Lower Third, Graphic) with
their own Fade alpha for one program frame, encodes the exact style fractions for
the native boundary, and returns the updated Program Canvas RGB24 bytes. It never
interprets Project/Timeline semantics, never chooses which object is visible and
never owns a second text layout or glyph rasterizer.

Preview and Export reach the same Rust `graphics::paint_rgb24` (which paints text
blocks through the single `caption::paint_text_block` layout and glyph
rasterizer) through this entry, or through
`compose_program_canvas_layers(..., graphics=...)`.

Font reliability follows the same policy as the Caption stage: a missing family
is a typed burn-in failure, missing glyphs are always reported, and a system
fallback face is only used when the caller asks for the restricted preview
behavior. Substituted fonts are reported and never written back to the Project.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import TYPE_CHECKING

from movix.core import (
    GRAPHICS_TEXT_MAX_CHARACTERS,
    AnimationStickerObject,
    GraphicObject,
    GraphicsColor,
    GraphicsFont,
    GraphicsItem,
    GraphicsShapeStyle,
    GraphicsTextAnimation,
    GraphicsTextBlock,
    GraphicsTextStyle,
    LowerThirdObject,
    ProgramCanvas,
    Time,
    TitleObject,
)

from ._native import load_native_module
from .animation import AnimationRaster
from .canvas_raster import canvas_raster_size
from .compositing import _native_error_parts
from .errors import MediaError, _media_error

if TYPE_CHECKING:  # pragma: no cover - typing-only import
    from types import ModuleType


@dataclass(frozen=True, slots=True)
class AnimationStickerRaster:
    """One already-rasterized animation sticker frame for one program frame.

    ``raster`` carries straight-alpha RGBA bytes rendered by the single
    ``movix.media.animation`` entry; ``source_width``/``source_height`` are the
    resource's declared composition facts, used to preserve the aspect ratio
    when the sticker is placed on the Program Canvas. No placement, opacity or
    Fade is resolved here: those stay Core values on the sticker object.
    """

    raster: AnimationRaster
    source_width: int
    source_height: int

    def __post_init__(self) -> None:
        if not isinstance(self.raster, AnimationRaster):
            raise TypeError("raster must be an AnimationRaster")
        for name, value in (
            ("source_width", self.source_width),
            ("source_height", self.source_height),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True, slots=True)
class GraphicsObjectPaint:
    """One graphics object plus the exact per-frame values resolved for it.

    ``opacity`` is the object's own Fade alpha for this frame. ``reveal_elapsed``
    is the per-character reveal elapsed time measured from the object's start
    (``None`` when the object owns no text animation); the shared text stage
    turns it into per-grapheme-cluster alpha, so Preview and Export never
    compute their own reveal schedule.
    """

    graphic: GraphicsItem
    opacity: Fraction = Fraction(1)
    reveal_elapsed: Time | None = None
    sticker: AnimationStickerRaster | None = None

    def __post_init__(self) -> None:
        if not isinstance(
            self.graphic,
            (
                TitleObject,
                LowerThirdObject,
                GraphicObject,
                AnimationStickerObject,
            ),
        ):
            raise TypeError(
                "graphic must be a Title/Lower Third/Graphic/AnimationSticker "
                "value"
            )
        if isinstance(self.graphic, AnimationStickerObject):
            if not isinstance(self.sticker, AnimationStickerRaster):
                raise TypeError(
                    "an animation sticker requires its rendered frame raster"
                )
        elif self.sticker is not None:
            raise ValueError(
                "only an animation sticker accepts a rendered frame raster"
            )
        if isinstance(self.opacity, bool) or not isinstance(
            self.opacity, Fraction
        ):
            raise TypeError("opacity must be an exact Fraction")
        if not (Fraction(0) <= self.opacity <= Fraction(1)):
            raise ValueError("opacity must stay inside 0..1")
        if self.reveal_elapsed is not None and not isinstance(
            self.reveal_elapsed, Time
        ):
            raise TypeError("reveal_elapsed must be a Time or None")


@dataclass(frozen=True, slots=True)
class GraphicsPaint:
    """One immutable graphics paint request, ordered bottom to top."""

    objects: tuple[GraphicsObjectPaint, ...]
    allow_fallback: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.objects, tuple) or any(
            not isinstance(item, GraphicsObjectPaint)
            for item in self.objects
        ):
            raise TypeError("objects must contain GraphicsObjectPaint values")
        if not isinstance(self.allow_fallback, bool):
            raise TypeError("allow_fallback must be a boolean")


@dataclass(frozen=True, slots=True)
class GraphicsPaintReport:
    """The result of one successful graphics paint."""

    painted_objects: int
    used_fallback: bool
    missing_glyphs: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class GraphicsFontResolution:
    """How one text block's requested font was resolved for this paint."""

    object_id: str
    requested: GraphicsFont
    effective: GraphicsFont
    substituted: bool
    missing_glyphs: tuple[int, ...]
    available: bool = True


@dataclass(frozen=True, slots=True)
class GraphicsPreviewPaint:
    """A preview-only paint whose fonts are safe to draw, plus its report.

    ``fonts`` stays aligned with ``paint.objects``; an empty tuple at one index
    means that object carries no text block.
    """

    paint: GraphicsPaint
    resolutions: tuple[GraphicsFontResolution, ...]
    fonts: tuple[GraphicsFont | None, ...] = ()

    @property
    def restricted(self) -> bool:
        """True when this frame is not a reliable graphics result."""

        return any(
            resolution.substituted or resolution.missing_glyphs
            for resolution in self.resolutions
        )


def _pack_rgba(color: GraphicsColor) -> int:
    return (
        (int(color.red) << 24)
        | (int(color.green) << 16)
        | (int(color.blue) << 8)
        | int(color.alpha)
    )


def _text_blocks(graphic: GraphicsItem) -> tuple[GraphicsTextBlock, ...]:
    return tuple(block for _, block in graphic.text_blocks)


def _shapes(graphic: GraphicsItem) -> tuple[GraphicsShapeStyle, ...]:
    if isinstance(graphic, AnimationStickerObject):
        return ()
    if isinstance(graphic, GraphicObject):
        return (graphic.shape,)
    if graphic.background is None:
        return ()
    return (graphic.background,)


def _to_native_text_layer(
    module: ModuleType,
    block: GraphicsTextBlock,
    font: GraphicsFont,
) -> object:
    """Encode one text block through the one shared native text block codec.

    A Title/Lower Third text block and a caption cue therefore reach the same
    cosmic-text layout and glyph rasterizer with the same style parameters; the
    caption-only padded background stays disabled because graphics objects own
    their explicit background shapes.
    """

    style: GraphicsTextStyle = block.style
    return module.NativeCaptionLayer(
        block.text,
        font.family,
        font.weight,
        False,
        style.size_fraction.numerator,
        style.size_fraction.denominator,
        _pack_rgba(style.color),
        style.alignment.value,
        style.outline.enabled,
        style.outline.width_fraction.numerator,
        style.outline.width_fraction.denominator,
        _pack_rgba(style.outline.color),
        style.shadow.enabled,
        style.shadow.offset_x_fraction.numerator,
        style.shadow.offset_x_fraction.denominator,
        style.shadow.offset_y_fraction.numerator,
        style.shadow.offset_y_fraction.denominator,
        _pack_rgba(style.shadow.color),
        False,
        0,
        0,
        1,
        style.x_fraction.numerator,
        style.x_fraction.denominator,
        style.y_fraction.numerator,
        style.y_fraction.denominator,
        style.max_width_fraction.numerator,
        style.max_width_fraction.denominator,
        allow_fallback=False,
    )


def _to_native_shape(module: ModuleType, shape: GraphicsShapeStyle) -> object:
    return module.NativeGraphicsShape(
        shape.shape.value,
        shape.x_fraction.numerator,
        shape.x_fraction.denominator,
        shape.y_fraction.numerator,
        shape.y_fraction.denominator,
        shape.width_fraction.numerator,
        shape.width_fraction.denominator,
        shape.height_fraction.numerator,
        shape.height_fraction.denominator,
        _pack_rgba(shape.color),
        shape.opacity.numerator,
        shape.opacity.denominator,
    )


def _native_reveal(
    animation: GraphicsTextAnimation | None,
    elapsed: Time | None,
) -> tuple[str, int, int, int, int, str] | None:
    """Encode one reveal as (preset, elapsed, duration, easing) exact values."""

    if animation is None or elapsed is None:
        return None
    elapsed_fraction = elapsed.to_fraction()
    duration_fraction = animation.duration.to_fraction()
    return (
        animation.preset.value,
        elapsed_fraction.numerator,
        elapsed_fraction.denominator,
        duration_fraction.numerator,
        duration_fraction.denominator,
        animation.easing.value,
    )


def _sticker_raster(
    module: ModuleType,
    item: GraphicsObjectPaint,
    canvas: ProgramCanvas,
) -> object:
    """Encode one rendered sticker frame with its exact display rectangle.

    The Core sticker owns the normalized top-left position and width; the height
    is derived from the resource's declared aspect ratio and the display-raster
    aspect, so placement stays one persistent value and the same projection runs
    in Preview and Export.
    """

    sticker = item.graphic
    frame = item.sticker
    if not isinstance(sticker, AnimationStickerObject):
        raise TypeError("item.graphic must be an animation sticker")
    if not isinstance(frame, AnimationStickerRaster):
        raise TypeError("an animation sticker requires a rendered frame raster")
    display_width, display_height = graphics_display_raster_size(canvas)
    height_fraction = (
        sticker.width_fraction
        * Fraction(frame.source_height, frame.source_width)
        * Fraction(display_width, display_height)
    )
    return module.NativeGraphicsRaster(
        sticker.x_fraction.numerator,
        sticker.x_fraction.denominator,
        sticker.y_fraction.numerator,
        sticker.y_fraction.denominator,
        sticker.width_fraction.numerator,
        sticker.width_fraction.denominator,
        height_fraction.numerator,
        height_fraction.denominator,
        frame.raster.width,
        frame.raster.height,
        frame.raster.rgba,
    )


def _to_native_graphics(
    module: ModuleType,
    paint: GraphicsPaint,
    fonts: Sequence[GraphicsFont | None] | None,
    canvas: ProgramCanvas,
) -> object:
    """Encode one GraphicsPaint as the native pure-value layer."""

    if not isinstance(paint, GraphicsPaint):
        raise TypeError("paint must be a GraphicsPaint")
    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    objects = []
    for index, item in enumerate(paint.objects):
        graphic = item.graphic
        override = None if fonts is None else fonts[index]
        reveal = _native_reveal(
            getattr(graphic, "text_animation", None),
            item.reveal_elapsed,
        )
        texts = []
        for block in _text_blocks(graphic):
            font = block.style.font if override is None else override
            texts.append(
                (
                    _to_native_text_layer(module, block, font),
                    block.style.line_spacing.numerator,
                    block.style.line_spacing.denominator,
                    block.style.letter_spacing.numerator,
                    block.style.letter_spacing.denominator,
                    reveal,
                )
            )
        rasters = (
            []
            if item.sticker is None
            else [_sticker_raster(module, item, canvas)]
        )
        objects.append(
            module.NativeGraphicsObject(
                item.opacity.numerator,
                item.opacity.denominator,
                [
                    _to_native_shape(module, shape)
                    for shape in _shapes(graphic)
                ],
                texts,
                rasters,
            )
        )
    return module.NativeGraphicsLayer(
        objects,
        allow_fallback=paint.allow_fallback,
    )


def _native_error(error: BaseException) -> MediaError:
    code, message, index = _native_error_parts(error)
    return _media_error(code, message, container_stream_index=index)


def graphics_display_raster_size(canvas: ProgramCanvas) -> tuple[int, int]:
    """Return the display-raster size the shared graphics stage accepts.

    It is the single shared canvas raster derivation
    (:func:`canvas_raster_size`) at the canonical tier.
    """

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    return canvas_raster_size(canvas)


def graphics_text_length_ok(graphic: GraphicsItem) -> bool:
    """True when every text block stays inside the supported length."""

    return all(
        len(block.text) <= GRAPHICS_TEXT_MAX_CHARACTERS
        for block in _text_blocks(graphic)
    )


def graphics_font_reliability(
    paint: GraphicsPaint,
) -> tuple[GraphicsFontResolution, ...]:
    """Observe every text block font of one paint without any substitution.

    This is the reliability observation a Burn-in preflight uses: an unavailable
    family or a missing code point in the selected face means the frame is not a
    reliable graphics result and a new burn-in Export must be blocked until the
    user explicitly replaces the font (the Project is never rewritten here).
    """

    if not isinstance(paint, GraphicsPaint):
        raise TypeError("paint must be a GraphicsPaint")
    module = load_native_module()
    resolutions: list[GraphicsFontResolution] = []
    for item in paint.objects:
        for block in _text_blocks(item.graphic):
            font = block.style.font
            try:
                available = bool(
                    module.caption_observe_font(
                        font.family, font.weight, False
                    )[0]
                )
                missing: tuple[int, ...] = ()
                if available:
                    missing = tuple(
                        int(codepoint)
                        for codepoint in module.caption_missing_glyphs(
                            font.family,
                            font.weight,
                            False,
                            [block.text],
                        )
                    )
            except module.NativeMediaError as error:
                raise _native_error(error) from None
            resolutions.append(
                GraphicsFontResolution(
                    object_id=item.graphic.id,
                    requested=font,
                    effective=font,
                    substituted=False,
                    missing_glyphs=missing,
                    available=available,
                )
            )
    return tuple(resolutions)


def resolve_graphics_fonts_for_preview(
    paint: GraphicsPaint,
) -> GraphicsPreviewPaint:
    """Resolve the fonts one restricted preview frame may paint with.

    The policy mirrors the Caption stage and keeps the two failure kinds apart:
    an unavailable family is replaced by the first installed family that covers
    the text, while an available family with missing glyphs keeps its requested
    identity and lets the shared stage report the substituted code points. Export
    never takes this route.
    """

    if not isinstance(paint, GraphicsPaint):
        raise TypeError("paint must be a GraphicsPaint")
    module = load_native_module()
    fonts: list[GraphicsFont | None] = []
    resolutions: list[GraphicsFontResolution] = []
    families: tuple[str, ...] | None = None
    for item in paint.objects:
        blocks = _text_blocks(item.graphic)
        if not blocks:
            fonts.append(None)
            continue
        requested = blocks[0].style.font
        try:
            available = bool(
                module.caption_observe_font(
                    requested.family, requested.weight, False
                )[0]
            )
        except module.NativeMediaError as error:
            raise _native_error(error) from None
        if available:
            fonts.append(requested)
            missing: list[int] = []
            for block in blocks:
                try:
                    missing.extend(
                        int(codepoint)
                        for codepoint in module.caption_missing_glyphs(
                            requested.family,
                            requested.weight,
                            False,
                            [block.text],
                        )
                    )
                except module.NativeMediaError as error:
                    raise _native_error(error) from None
            resolutions.append(
                GraphicsFontResolution(
                    object_id=item.graphic.id,
                    requested=requested,
                    effective=requested,
                    substituted=False,
                    missing_glyphs=tuple(sorted(set(missing))),
                )
            )
            continue
        if families is None:
            families = tuple(
                sorted(str(family) for family in module.caption_font_families())
            )
        chosen = families[0] if families else requested.family
        for family in families:
            candidate = GraphicsFont(family, requested.weight)
            try:
                covers = all(
                    not module.caption_missing_glyphs(
                        candidate.family,
                        candidate.weight,
                        False,
                        [block.text],
                    )
                    for block in blocks
                )
            except module.NativeMediaError:
                continue
            if covers:
                chosen = family
                break
        effective = GraphicsFont(chosen, requested.weight)
        fonts.append(effective)
        resolutions.append(
            GraphicsFontResolution(
                object_id=item.graphic.id,
                requested=requested,
                effective=effective,
                substituted=effective.family != requested.family,
                missing_glyphs=(),
            )
        )
    return GraphicsPreviewPaint(
        paint=paint,
        resolutions=tuple(resolutions),
        fonts=tuple(fonts),
    )


def _graphics_raster_size(
    canvas: ProgramCanvas,
    raster_size: tuple[int, int] | None,
) -> tuple[int, int]:
    if raster_size is None:
        return graphics_display_raster_size(canvas)
    if (
        not isinstance(raster_size, tuple)
        or len(raster_size) != 2
        or any(
            isinstance(value, bool)
            or not isinstance(value, int)
            or value <= 0
            for value in raster_size
        )
    ):
        raise TypeError("raster_size must be a pair of positive integers")
    return raster_size


def _paint(
    canvas_rgb24: object,
    canvas: object,
    paint: GraphicsPaint,
    fonts: Sequence[GraphicsFont | None] | None,
    raster_size: tuple[int, int] | None = None,
) -> tuple[bytes, GraphicsPaintReport]:
    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    if not isinstance(paint, GraphicsPaint):
        raise TypeError("paint must be a GraphicsPaint")
    if not isinstance(canvas_rgb24, bytes):
        raise TypeError("canvas_rgb24 must be bytes")
    width, height = _graphics_raster_size(canvas, raster_size)
    expected = width * height * 3
    if len(canvas_rgb24) != expected:
        raise _media_error(
            "graphics_canvas_invalid",
            "Graphics canvas must be tightly packed RGB24",
            details={
                "expected_bytes": expected,
                "actual_bytes": len(canvas_rgb24),
            },
        )
    module = load_native_module()
    try:
        payload, native_report = module.paint_graphics_rgb24(
            width,
            height,
            canvas_rgb24,
            _to_native_graphics(module, paint, fonts, canvas),
        )
    except module.NativeMediaError as error:
        raise _native_error(error) from None
    return bytes(payload), GraphicsPaintReport(
        painted_objects=int(native_report.painted_objects),
        used_fallback=bool(native_report.used_fallback),
        missing_glyphs=tuple(
            int(codepoint) for codepoint in native_report.missing_glyphs
        ),
    )


def paint_graphics_on_canvas(
    canvas_rgb24: bytes,
    canvas: ProgramCanvas,
    paint: GraphicsPaint,
    *,
    raster_size: tuple[int, int] | None = None,
) -> tuple[bytes, GraphicsPaintReport]:
    """Paint every graphics object over a tightly packed Program Canvas RGB24.

    `canvas_rgb24` must already be the display-raster RGB24 bytes, exactly the
    representation returned by `compose_program_canvas_layers`.

    ``raster_size`` overrides the canonical display raster size for one derived
    preview raster tier, so one Title/Graphic is laid out exactly once at the
    resolution it is displayed at. Object rectangles, font sizes and Fade stay
    the same normalized values, so the composition never changes with the tier.
    """

    return _paint(canvas_rgb24, canvas, paint, None, raster_size)


def paint_graphics_preview_on_canvas(
    canvas_rgb24: bytes,
    canvas: ProgramCanvas,
    preview: GraphicsPreviewPaint,
    *,
    raster_size: tuple[int, int] | None = None,
) -> tuple[bytes, GraphicsPaintReport]:
    """Paint one restricted preview frame with its resolved fonts."""

    if not isinstance(preview, GraphicsPreviewPaint):
        raise TypeError("preview must be a GraphicsPreviewPaint")
    fonts: Sequence[GraphicsFont | None] = (
        preview.fonts
        if len(preview.fonts) == len(preview.paint.objects)
        else None
    )
    return _paint(canvas_rgb24, canvas, preview.paint, fonts, raster_size)


__all__ = [
    "AnimationStickerRaster",
    "GraphicsFontResolution",
    "GraphicsObjectPaint",
    "GraphicsPaint",
    "GraphicsPaintReport",
    "GraphicsPreviewPaint",
    "graphics_display_raster_size",
    "graphics_font_reliability",
    "graphics_text_length_ok",
    "paint_graphics_on_canvas",
    "paint_graphics_preview_on_canvas",
    "resolve_graphics_fonts_for_preview",
]
