"""Public pure-value face for the single shared Caption rasterizer.

This module owns the movix.media side of the one physical caption stage:
it accepts an already-resolved Core CaptionStyle plus cue text, encodes the
exact style fractions for the native boundary, and returns the updated Program
Canvas RGB24 bytes.  It never interprets Project/Timeline semantics and never
owns a second text layout or glyph rasterizer.  Preview and Export reach the
same Rust caption::paint_rgb24 through this entry (or through
compose_program_canvas_layers(..., caption=...)).

The native implementation uses cosmic-text for system font discovery,
UAX#14 line breaking, shaping and glyph rasterization.  A missing font is a
typed failure; missing glyphs are always reported, and a system fallback face is
only used when CaptionPaint.allow_fallback asks for the restricted preview
behavior.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from movix.core import (
    CAPTION_TEXT_MAX_CHARACTERS,
    CaptionFont,
    CaptionStyle,
    ProgramCanvas,
)

from ._native import load_native_module
from .canvas_raster import canvas_raster_size
from .compositing import _native_error_parts
from .errors import MediaError, _media_error

if TYPE_CHECKING:  # pragma: no cover - typing-only import
    from types import ModuleType


@dataclass(frozen=True, slots=True)
class CaptionFontObservation:
    """The requested font identity and the closest installed face.

    available is False only when the family does not exist at all.  A family
    that exists but lacks the exact weight/posture is still available;
    matched_weight and matched_italic describe the face that was actually
    selected.
    """

    family: str
    weight: int
    italic: bool
    available: bool
    resolved_family: str | None
    matched_weight: int
    matched_italic: bool


@dataclass(frozen=True, slots=True)
class CaptionPaint:
    """One immutable caption text + Core style paint request."""

    text: str
    style: CaptionStyle
    allow_fallback: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("CaptionPaint text must be a string")
        if not isinstance(self.style, CaptionStyle):
            raise TypeError("CaptionPaint style must be a CaptionStyle")
        if not isinstance(self.allow_fallback, bool):
            raise TypeError("CaptionPaint allow_fallback must be a boolean")
        if not self.text.strip():
            raise ValueError(
                "CaptionPaint text must not be empty or whitespace only"
            )
        if len(self.text) > CAPTION_TEXT_MAX_CHARACTERS:
            raise _media_error(
                "caption_text_too_long",
                "Caption text exceeds the supported length",
                details={"length": len(self.text)},
            )


@dataclass(frozen=True, slots=True)
class CaptionPaintReport:
    """The result of one successful caption paint."""

    painted: bool
    used_fallback: bool
    missing_glyphs: tuple[int, ...]
    resolved_family: str
    layout_width: int
    layout_height: int


def _pack_rgba(color: object) -> int:
    return (
        (int(color.red) << 24)
        | (int(color.green) << 16)
        | (int(color.blue) << 8)
        | int(color.alpha)
    )


def _to_native_caption(module: ModuleType, paint: CaptionPaint) -> object:
    """Encode one CaptionPaint as the native pure-value layer.

    Every persistent fraction is passed as an exact numerator/denominator pair;
    no float is introduced at the boundary.
    """

    if not isinstance(paint, CaptionPaint):
        raise TypeError("caption must be a CaptionPaint")
    style = paint.style
    font = style.font
    return module.NativeCaptionLayer(
        paint.text,
        font.family,
        font.weight,
        font.italic,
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
        style.background.enabled,
        _pack_rgba(style.background.color),
        style.background.padding_fraction.numerator,
        style.background.padding_fraction.denominator,
        style.position.x_fraction.numerator,
        style.position.x_fraction.denominator,
        style.position.y_fraction.numerator,
        style.position.y_fraction.denominator,
        style.max_width_fraction.numerator,
        style.max_width_fraction.denominator,
        allow_fallback=paint.allow_fallback,
    )


def _native_error(error: BaseException) -> MediaError:
    code, message, index = _native_error_parts(error)
    return _media_error(code, message, container_stream_index=index)


def caption_font_families() -> tuple[str, ...]:
    """Return every installed font family as a sorted tuple."""

    module = load_native_module()
    try:
        families = module.caption_font_families()
    except module.NativeMediaError as error:
        raise _native_error(error) from None
    return tuple(sorted(str(family) for family in families))


def observe_caption_font(font: CaptionFont) -> CaptionFontObservation:
    """Observe one Core caption font identity."""

    if not isinstance(font, CaptionFont):
        raise TypeError("font must be a CaptionFont")
    module = load_native_module()
    try:
        available, resolved, matched_weight, matched_italic = (
            module.caption_observe_font(font.family, font.weight, font.italic)
        )
    except module.NativeMediaError as error:
        raise _native_error(error) from None
    return CaptionFontObservation(
        family=font.family,
        weight=font.weight,
        italic=font.italic,
        available=bool(available),
        resolved_family=None if resolved is None else str(resolved),
        matched_weight=int(matched_weight),
        matched_italic=bool(matched_italic),
    )


def caption_missing_glyphs(
    font: CaptionFont,
    texts: Sequence[str],
) -> tuple[int, ...]:
    """Return the sorted code points missing from the selected face only.

    No fallback face is consulted, so this is the reliability observation used
    before a burn-in.  Space and newline never count as missing glyphs.
    """

    if not isinstance(font, CaptionFont):
        raise TypeError("font must be a CaptionFont")
    if isinstance(texts, (str, bytes)) or not isinstance(texts, Sequence):
        raise TypeError("texts must be a sequence of strings")
    materialized = tuple(texts)
    if any(not isinstance(text, str) for text in materialized):
        raise TypeError("texts must contain strings")
    module = load_native_module()
    try:
        missing = module.caption_missing_glyphs(
            font.family,
            font.weight,
            font.italic,
            list(materialized),
        )
    except module.NativeMediaError as error:
        raise _native_error(error) from None
    return tuple(int(code_point) for code_point in missing)


@dataclass(frozen=True, slots=True)
class CaptionFontResolution:
    """The font a restricted monitor frame may actually paint with.

    ``effective`` equals ``requested`` when the requested family is installed
    and covers every character. Otherwise it names the substitute family that is
    really used for this restricted frame, so the substitution is always
    visible and the Project's font identity is never rewritten. Export never
    takes this route: a missing font or glyph blocks burn-in instead.
    """

    requested: CaptionFont
    effective: CaptionFont
    substituted: bool
    missing_glyphs: tuple[int, ...]


def caption_display_raster_size(canvas: ProgramCanvas) -> tuple[int, int]:
    """Return the display-raster size the shared caption stage accepts.

    This is the one size a consumer must hand the stage.  It is the single
    shared canvas raster derivation (:func:`canvas_raster_size`) at the
    canonical tier, so the caption stage, the graphics stage, the animation
    sticker raster and the compositor can never disagree about it.
    """

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    return canvas_raster_size(canvas)


def resolve_caption_font_for_preview(
    font: CaptionFont,
    text: str,
) -> CaptionFontResolution:
    """Resolve the font one restricted preview frame may paint with.

    The policy is owned here, once, and it keeps the two failure kinds apart:

    * an **unavailable family** is replaced by the first installed family that
      can draw every non-space character (else the first installed family), so
      the frame still shows something and the substitution is reported;
    * an **available family with missing glyphs** keeps the requested identity:
      the shared stage paints it with ``allow_fallback`` and reports exactly
      which code points came from another face.

    Callers must report ``substituted`` and ``missing_glyphs``; a restricted
    frame may never be presented as a reliable program result. Export never
    takes this route: a missing font or glyph blocks burn-in instead.
    """

    if not isinstance(font, CaptionFont):
        raise TypeError("font must be a CaptionFont")
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    module = load_native_module()
    try:
        available = bool(
            module.caption_observe_font(font.family, font.weight, font.italic)[0]
        )
    except module.NativeMediaError as error:
        raise _native_error(error) from None
    if available:
        return CaptionFontResolution(
            requested=font,
            effective=font,
            substituted=False,
            missing_glyphs=caption_missing_glyphs(font, (text,)),
        )
    families = caption_font_families()
    if not families:
        return CaptionFontResolution(
            requested=font,
            effective=font,
            substituted=False,
            missing_glyphs=(),
        )
    for family in families:
        candidate = CaptionFont(family, font.weight, font.italic)
        try:
            if not caption_missing_glyphs(candidate, (text,)):
                return CaptionFontResolution(
                    requested=font,
                    effective=candidate,
                    substituted=family != font.family,
                    missing_glyphs=(),
                )
        except MediaError:
            continue
    fallback = CaptionFont(families[0], font.weight, font.italic)
    return CaptionFontResolution(
        requested=font,
        effective=fallback,
        substituted=fallback.family != font.family,
        missing_glyphs=(),
    )


def _caption_raster_size(
    canvas: ProgramCanvas,
    raster_size: tuple[int, int] | None,
) -> tuple[int, int]:
    if raster_size is None:
        return caption_display_raster_size(canvas)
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


def paint_caption_on_canvas(
    canvas_rgb24: bytes,
    canvas: ProgramCanvas,
    paint: CaptionPaint,
    *,
    raster_size: tuple[int, int] | None = None,
) -> tuple[bytes, CaptionPaintReport]:
    """Paint one caption over a tightly packed Program Canvas RGB24 raster.

    canvas_rgb24 must already be the display-raster RGB24 bytes, exactly the
    representation returned by compose_program_canvas_layers.  The returned
    bytes are the same raster with the caption composited on top.

    ``raster_size`` overrides the canonical display raster size for one derived
    preview raster tier.  It must be the exact raster the caller hands in (the
    delivered preview frame), so the layout is painted once at the resolution
    it is displayed at and the cue cannot drift from the video it overlays.
    """

    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    if not isinstance(paint, CaptionPaint):
        raise TypeError("paint must be a CaptionPaint")
    if not isinstance(canvas_rgb24, bytes):
        raise TypeError("canvas_rgb24 must be bytes")
    width, height = _caption_raster_size(canvas, raster_size)
    expected = width * height * 3
    if len(canvas_rgb24) != expected:
        raise _media_error(
            "caption_canvas_invalid",
            "Caption canvas must be tightly packed RGB24",
            details={
                "expected_bytes": expected,
                "actual_bytes": len(canvas_rgb24),
            },
        )
    module = load_native_module()
    native_caption = _to_native_caption(module, paint)
    try:
        payload, native_report = module.paint_caption_rgb24(
            width,
            height,
            canvas_rgb24,
            native_caption,
        )
    except module.NativeMediaError as error:
        raise _native_error(error) from None
    return bytes(payload), CaptionPaintReport(
        painted=True,
        used_fallback=bool(native_report.used_fallback),
        missing_glyphs=tuple(
            int(code_point) for code_point in native_report.missing_glyphs
        ),
        resolved_family=str(native_report.resolved_family),
        layout_width=int(native_report.layout_width),
        layout_height=int(native_report.layout_height),
    )


__all__ = [
    "CaptionFontObservation",
    "CaptionFontResolution",
    "CaptionPaint",
    "CaptionPaintReport",
    "caption_display_raster_size",
    "caption_font_families",
    "caption_missing_glyphs",
    "observe_caption_font",
    "paint_caption_on_canvas",
    "resolve_caption_font_for_preview",
]
