"""Named Title / Lower Third text style presets and their explicit application.

Owner: `movix.app`. This module owns the product's built-in style card library
(the stable preset identity, its declared style fields and the exact subset of
Core style parameters one application may change). It never owns a second text
model: applying a preset only replaces the declared fields of an existing Core
`GraphicsTextStyle`, so text content, object identity, program range, own Fade,
background and the monitor/Export pixel path stay exactly as they were.

Documented policy:

* a preset declares font weight, size, color, alignment, line spacing, letter
  spacing, one outline and one shadow -- the style capabilities Core already
  owns. It never bundles, embeds or substitutes a font file; the block's
  current font family is kept, so applying a preset can never fail because a
  machine lacks the family a preset author had;
* position (`x_fraction`/`y_fraction`) and `max_width_fraction` are placement,
  not style: a preset never moves or re-wraps an object;
* browsing a preset changes nothing. Application is one explicit user action
  that produces one complete replacement value, so the Workspace router commits
  it as one `SetGraphicsObjectEdit` transaction;
* a Lower Third applies the preset to both lines and keeps its hierarchy by
  scaling the secondary line with the preset's documented `secondary_scale`;
* a `GraphicObject` has no text block and therefore has no applicable preset.

The preset definitions are authored here (colors, weights, spacing and outline
values), contain no third-party asset, and are stable product data: a preset id
is the reproducible identity, never a translated label.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

from movix.core import (
    GRAPHICS_SIZE_FRACTION_MAX,
    GRAPHICS_SIZE_FRACTION_MIN,
    GRAPHICS_WEIGHTS,
    GraphicObject,
    GraphicsAlignment,
    GraphicsColor,
    GraphicsItem,
    GraphicsOutline,
    GraphicsShadow,
    GraphicsTextBlock,
    GraphicsTextStyle,
    LowerThirdObject,
    TitleObject,
)

__all__ = (
    "GRAPHICS_STYLE_PRESETS",
    "GraphicsStylePreset",
    "apply_graphics_style_preset",
    "graphics_style_preset",
)

_OUTLINE_WIDTH = Fraction(1, 250)
_SECONDARY_SCALE = Fraction(1, 2)


def _color(red: int, green: int, blue: int, alpha: int = 255) -> GraphicsColor:
    return GraphicsColor(red, green, blue, alpha)


def _shadow(
    offset: Fraction = Fraction(3, 1000),
    color: GraphicsColor | None = None,
) -> GraphicsShadow:
    return GraphicsShadow(
        enabled=True,
        offset_x_fraction=offset,
        offset_y_fraction=offset,
        color=_color(0, 0, 0, 170) if color is None else color,
    )


def _outline(color: GraphicsColor) -> GraphicsOutline:
    return GraphicsOutline(
        enabled=True,
        width_fraction=_OUTLINE_WIDTH,
        color=color,
    )


@dataclass(frozen=True, slots=True)
class GraphicsStylePreset:
    """One named, reproducible text style card.

    Every field except ``preset_id`` and ``label`` is a declared style value;
    ``label`` is the English i18n source string, while ``preset_id`` is the
    stable identity used by tests, tooling and future custom presets.
    """

    preset_id: str
    label: str
    weight: int
    size_fraction: Fraction
    color: GraphicsColor
    alignment: GraphicsAlignment
    line_spacing: Fraction
    letter_spacing: Fraction
    outline: GraphicsOutline
    shadow: GraphicsShadow
    secondary_scale: Fraction = _SECONDARY_SCALE

    def __post_init__(self) -> None:
        if not isinstance(self.preset_id, str) or not self.preset_id.strip():
            raise ValueError("preset_id must be a non-empty string")
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError("label must be a non-empty string")
        if self.weight not in GRAPHICS_WEIGHTS:
            raise ValueError("weight must be one of 100..900 step 100")
        if not (
            GRAPHICS_SIZE_FRACTION_MIN
            <= self.size_fraction
            <= GRAPHICS_SIZE_FRACTION_MAX
        ):
            raise ValueError("size_fraction is outside the supported range")
        if not Fraction(0) < self.secondary_scale <= Fraction(1):
            raise ValueError("secondary_scale must be inside (0, 1]")

    def style_for(
        self,
        origin: GraphicsTextStyle,
        *,
        size_scale: Fraction = Fraction(1),
    ) -> GraphicsTextStyle:
        """Return ``origin`` with exactly the preset's declared fields applied.

        The font family, position and wrap width of the object are kept, so a
        preset never changes where the text sits or which installed family
        covers its characters.
        """

        if not isinstance(origin, GraphicsTextStyle):
            raise TypeError("origin must be a GraphicsTextStyle")
        size = self.size_fraction * size_scale
        size = min(
            GRAPHICS_SIZE_FRACTION_MAX,
            max(GRAPHICS_SIZE_FRACTION_MIN, size),
        )
        return replace(
            origin,
            font=replace(origin.font, weight=self.weight),
            size_fraction=size,
            color=self.color,
            alignment=self.alignment,
            line_spacing=self.line_spacing,
            letter_spacing=self.letter_spacing,
            outline=self.outline,
            shadow=self.shadow,
        )


GRAPHICS_STYLE_PRESETS: tuple[GraphicsStylePreset, ...] = (
    GraphicsStylePreset(
        preset_id="clean_white",
        label="Clean White",
        weight=700,
        size_fraction=Fraction(8, 100),
        color=_color(255, 255, 255),
        alignment=GraphicsAlignment.CENTER,
        line_spacing=Fraction(6, 5),
        letter_spacing=Fraction(0),
        outline=GraphicsOutline(),
        shadow=_shadow(),
    ),
    GraphicsStylePreset(
        preset_id="bold_shadow",
        label="Bold Shadow",
        weight=900,
        size_fraction=Fraction(9, 100),
        color=_color(255, 255, 255),
        alignment=GraphicsAlignment.CENTER,
        line_spacing=Fraction(6, 5),
        letter_spacing=Fraction(1, 100),
        outline=GraphicsOutline(),
        shadow=_shadow(Fraction(5, 1000), _color(0, 0, 0, 210)),
    ),
    GraphicsStylePreset(
        preset_id="yellow_pop",
        label="Yellow Pop",
        weight=900,
        size_fraction=Fraction(9, 100),
        color=_color(255, 214, 0),
        alignment=GraphicsAlignment.CENTER,
        line_spacing=Fraction(6, 5),
        letter_spacing=Fraction(1, 100),
        outline=_outline(_color(0, 0, 0)),
        shadow=_shadow(Fraction(3, 1000), _color(0, 0, 0, 200)),
    ),
    GraphicsStylePreset(
        preset_id="red_outline",
        label="Red Outline",
        weight=800,
        size_fraction=Fraction(9, 100),
        color=_color(245, 66, 54),
        alignment=GraphicsAlignment.CENTER,
        line_spacing=Fraction(6, 5),
        letter_spacing=Fraction(0),
        outline=_outline(_color(255, 255, 255)),
        shadow=_shadow(Fraction(2, 1000)),
    ),
    GraphicsStylePreset(
        preset_id="editorial_light",
        label="Editorial Light",
        weight=500,
        size_fraction=Fraction(6, 100),
        color=_color(255, 255, 255),
        alignment=GraphicsAlignment.LEFT,
        line_spacing=Fraction(11, 10),
        letter_spacing=Fraction(2, 100),
        outline=GraphicsOutline(),
        shadow=_shadow(Fraction(2, 1000), _color(0, 0, 0, 120)),
    ),
    GraphicsStylePreset(
        preset_id="ink_on_light",
        label="Ink on Light",
        weight=800,
        size_fraction=Fraction(8, 100),
        color=_color(16, 16, 16),
        alignment=GraphicsAlignment.CENTER,
        line_spacing=Fraction(6, 5),
        letter_spacing=Fraction(0),
        outline=_outline(_color(255, 255, 255)),
        shadow=GraphicsShadow(),
    ),
)

_PRESETS_BY_ID = {
    preset.preset_id: preset for preset in GRAPHICS_STYLE_PRESETS
}


def graphics_style_preset(preset_id: str) -> GraphicsStylePreset:
    """Return the one built-in preset with this stable id."""

    if not isinstance(preset_id, str):
        raise TypeError("preset_id must be a string")
    try:
        return _PRESETS_BY_ID[preset_id]
    except KeyError:
        raise ValueError(
            f"unknown graphics style preset: {preset_id!r}"
        ) from None


def _apply_to_block(
    block: GraphicsTextBlock,
    preset: GraphicsStylePreset,
    *,
    size_scale: Fraction,
) -> GraphicsTextBlock:
    return block.with_style(
        preset.style_for(block.style, size_scale=size_scale)
    )


def apply_graphics_style_preset(
    item: GraphicsItem,
    preset: GraphicsStylePreset,
) -> GraphicsItem:
    """Return ``item`` with the preset's declared style fields applied.

    Text, identity, program range, own Fade, background and (once delivered)
    text animation are preserved. A Graphic object has no text block, so it is
    a typed rejection instead of a silent no-op.
    """

    if not isinstance(preset, GraphicsStylePreset):
        raise TypeError("preset must be a GraphicsStylePreset")
    if isinstance(item, TitleObject):
        return replace(
            item,
            text=_apply_to_block(
                item.text,
                preset,
                size_scale=Fraction(1),
            ),
        )
    if isinstance(item, LowerThirdObject):
        secondary = item.secondary
        return replace(
            item,
            primary=_apply_to_block(
                item.primary,
                preset,
                size_scale=Fraction(1),
            ),
            secondary=(
                None
                if secondary is None
                else _apply_to_block(
                    secondary,
                    preset,
                    size_scale=preset.secondary_scale,
                )
            ),
        )
    if isinstance(item, GraphicObject):
        raise ValueError("graphics_style_preset_requires_text_object")
    raise TypeError("item must be a graphics object value")
