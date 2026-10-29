"""Title / Lower Third / Graphic payload of one Title/Graphics Track.

Owner: `movix.core` (Titles / Graphics domain inside Core). A Track with
`TrackKind.GRAPHICS` is the one Timeline container for program graphics: the
Timeline still owns ordering, lock, naming and structure edits, while this
module owns the graphics-specific payload -- the ordered set of Title, Lower
Third and Graphic objects with their exact program ranges.

Status: **production model.** Titles / Graphics are a Core Project fact: the
sole Project JSON codec persists them, the semantic snapshot includes them, the
unified history edits them and the shared Program evaluator resolves which
objects are visible at one program frame. There is no second graphics model, no
Qt-owned text truth, no Clip-as-title adapter and no pre-rendered hidden video.

Key invariants owned here:

* every object has a stable identity, one exact frame-aligned program range and
  its own fixed Fade In / Fade Out in `Time`;
* objects of one Track never overlap and are stored sorted by `(start, id)`;
  several graphics Tracks may stack, and the visible Track order is the program
  stacking order;
* Title owns one multi-line text block and an optional single static shape
  background; Lower Third owns one required primary text block, one optional
  secondary text block and an optional single static shape background;
  Graphic owns exactly one static shape (rectangle, ellipse or solid color
  background) and no text;
* text and shape parameters are a closed, controlled set (font family, weight,
  size, color, alignment, line spacing, letter spacing, one outline, one shadow,
  normalised canvas position) with no rich text, no per-word style, no internal
  layer tree and no effect stack entry;
* a Title / Lower Third may additionally own one object-level per-character
  reveal (`GraphicsTextAnimation`: closed preset, exact positive duration and
  closed easing). This value owns only the persistent, validated parameters;
  grapheme segmentation, the slot schedule, easing and per-frame alpha belong to
  the one shared text rasterizer so Preview and Export cannot diverge;
* a Fade that cannot fit the object's own duration is rejected at construction
  time, so trim/split can never silently shorten or drop it;
* the per-frame Fade alpha policy lives here once, because Preview and Export
  must resolve the same program frame to the same result.

The module is pure: it contains no Qt object, font runtime handle, layout cache
or rasterisation state.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from ._types import EntityId
from ._validation import validate_entity_id, validate_entity_time_range
from .errors import CoreError, ErrorCode
from .time import FrameRate, Time, TimeRange

__all__ = (
    "GRAPHICS_FADE_PARTS",
    "GRAPHICS_LETTER_SPACING_MAX",
    "GRAPHICS_LETTER_SPACING_MIN",
    "GRAPHICS_LINE_SPACING_MAX",
    "GRAPHICS_LINE_SPACING_MIN",
    "GRAPHICS_MAX_WIDTH_FRACTION_MAX",
    "GRAPHICS_MAX_WIDTH_FRACTION_MIN",
    "GRAPHICS_OUTLINE_WIDTH_FRACTION_MAX",
    "GRAPHICS_SHADOW_OFFSET_FRACTION_MAX",
    "GRAPHICS_SHAPE_SIZE_FRACTION_MIN",
    "GRAPHICS_SIZE_FRACTION_MAX",
    "GRAPHICS_SIZE_FRACTION_MIN",
    "GRAPHICS_TEXT_MAX_CHARACTERS",
    "GRAPHICS_WEIGHTS",
    "GraphicObject",
    "GraphicsAlignment",
    "GraphicsColor",
    "GraphicsFade",
    "GraphicsFont",
    "GraphicsItem",
    "GraphicsKind",
    "GraphicsOutline",
    "GraphicsShadow",
    "GraphicsShape",
    "GraphicsShapeStyle",
    "GraphicsTextAnimation",
    "GraphicsTextAnimationEasing",
    "GraphicsTextAnimationPreset",
    "GraphicsTextBlock",
    "GraphicsTextStyle",
    "GraphicsTrack",
    "LowerThirdObject",
    "TitleObject",
    "graphics_fade_alpha",
    "validate_graphics_objects_against_program",
)

GRAPHICS_SIZE_FRACTION_MIN = Fraction(1, 200)
GRAPHICS_SIZE_FRACTION_MAX = Fraction(1, 5)
GRAPHICS_OUTLINE_WIDTH_FRACTION_MAX = Fraction(1, 50)
GRAPHICS_SHADOW_OFFSET_FRACTION_MAX = Fraction(1, 10)
GRAPHICS_MAX_WIDTH_FRACTION_MIN = Fraction(1, 10)
GRAPHICS_MAX_WIDTH_FRACTION_MAX = Fraction(1)
GRAPHICS_LINE_SPACING_MIN = Fraction(1, 2)
GRAPHICS_LINE_SPACING_MAX = Fraction(3)
GRAPHICS_LETTER_SPACING_MIN = Fraction(-1, 4)
GRAPHICS_LETTER_SPACING_MAX = Fraction(1, 2)
GRAPHICS_SHAPE_SIZE_FRACTION_MIN = Fraction(1, 1000)
GRAPHICS_TEXT_MAX_CHARACTERS = 2048
GRAPHICS_WEIGHTS = (100, 200, 300, 400, 500, 600, 700, 800, 900)

GRAPHICS_FADE_PARTS = ("fade_in", "fade_out")
"""The two fixed Fade properties every graphics object owns."""

GRAPHICS_TEXT_ANIMATION_PRESETS = ("appear", "fade")
"""The closed per-character reveal presets a text object may own.

``appear`` snaps one grapheme cluster on at its slot start; ``fade`` ramps it
over exactly one slot. The slot schedule itself is shared by both presets.
"""

GRAPHICS_TEXT_ANIMATION_EASINGS = (
    "linear",
    "ease_in",
    "ease_out",
    "ease_in_out",
)
"""The closed easing set applied to the whole reveal progress."""

_FONT_FAMILY_MAX_CHARACTERS = 128


def _graphics_error(
    reason: str,
    message: str,
    *,
    entity_id: EntityId | None = None,
    path: str | None = None,
    details: dict[str, object] | None = None,
) -> CoreError:
    error_details: dict[str, object] = {"reason": reason}
    if details is not None:
        error_details.update(details)
    return CoreError(
        ErrorCode.INVALID_GRAPHICS,
        message,
        entity_id=entity_id,
        path=path,
        details=error_details,
    )


def _require_fraction(
    value: object,
    *,
    reason: str,
    field: str,
) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, Fraction):
        raise _graphics_error(
            reason,
            f"{field} must be an exact Fraction",
            path=field,
            details={"value": repr(value)},
        )
    return value


def _require_fraction_in(
    value: object,
    *,
    field: str,
    minimum: Fraction,
    maximum: Fraction,
    reason: str = "invalid_graphics_style",
) -> Fraction:
    resolved = _require_fraction(value, reason=reason, field=field)
    if not (minimum <= resolved <= maximum):
        raise _graphics_error(
            reason,
            f"{field} is outside the supported range",
            path=field,
            details={
                "value": str(resolved),
                "minimum": str(minimum),
                "maximum": str(maximum),
            },
        )
    return resolved


def _require_color(value: object, *, field: str) -> "GraphicsColor":
    if not isinstance(value, GraphicsColor):
        raise _graphics_error(
            "invalid_graphics_style",
            f"{field} must be a GraphicsColor",
            path=field,
            details={"value_type": type(value).__name__},
        )
    return value


def _require_time(value: object, *, field: str, reason: str) -> Time:
    if not isinstance(value, Time):
        raise _graphics_error(
            reason,
            f"{field} must be a Time",
            path=field,
            details={"value_type": type(value).__name__},
        )
    return value


@dataclass(frozen=True, slots=True)
class GraphicsColor:
    """An 8-bit RGBA graphics color in the program color intent."""

    red: int
    green: int
    blue: int
    alpha: int = 255

    def __post_init__(self) -> None:
        for field_name in ("red", "green", "blue", "alpha"):
            value = getattr(self, field_name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not (0 <= value <= 255)
            ):
                raise _graphics_error(
                    "invalid_graphics_color",
                    "Graphics color channels must be ints in 0..255",
                    path=f"graphics.color.{field_name}",
                    details={field_name: repr(value)},
                )


@dataclass(frozen=True, slots=True)
class GraphicsFont:
    """A persistent font identity: family + weight.

    Only the user-recognisable identity is stored. A runtime font handle, a font
    file path resolved on one machine, or a layout cache is never part of the
    Project.
    """

    family: str
    weight: int = 400

    def __post_init__(self) -> None:
        if not isinstance(self.family, str):
            raise _graphics_error(
                "invalid_graphics_font",
                "Graphics font family must be a string",
                path="graphics.text.font.family",
                details={"value_type": type(self.family).__name__},
            )
        if (
            not self.family
            or self.family != self.family.strip()
            or len(self.family) > _FONT_FAMILY_MAX_CHARACTERS
        ):
            raise _graphics_error(
                "invalid_graphics_font",
                "Graphics font family must be a trimmed, bounded name",
                path="graphics.text.font.family",
                details={"family": repr(self.family)},
            )
        if any(ord(character) < 32 for character in self.family):
            raise _graphics_error(
                "invalid_graphics_font",
                "Graphics font family must not contain control characters",
                path="graphics.text.font.family",
                details={"family": repr(self.family)},
            )
        if (
            isinstance(self.weight, bool)
            or not isinstance(self.weight, int)
            or self.weight not in GRAPHICS_WEIGHTS
        ):
            raise _graphics_error(
                "invalid_graphics_font",
                "Graphics font weight must be one of 100..900 step 100",
                path="graphics.text.font.weight",
                details={"weight": repr(self.weight)},
            )


class GraphicsAlignment(str, Enum):
    """Closed horizontal alignment inside one graphics text block."""

    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"


class GraphicsShape(str, Enum):
    """Closed shape set of a graphics background or Graphic object."""

    RECTANGLE = "rectangle"
    ELLIPSE = "ellipse"
    SOLID = "solid"


class GraphicsKind(str, Enum):
    """Closed object kind token of a Title/Graphics Track."""

    TITLE = "title"
    LOWER_THIRD = "lower_third"
    GRAPHIC = "graphic"
    ANIMATION_STICKER = "animation_sticker"


class GraphicsTextAnimationPreset(str, Enum):
    """Closed per-character reveal preset set of one text-bearing object."""

    APPEAR = "appear"
    FADE = "fade"


class GraphicsTextAnimationEasing(str, Enum):
    """Closed easing set applied to the reveal progress."""

    LINEAR = "linear"
    EASE_IN = "ease_in"
    EASE_OUT = "ease_out"
    EASE_IN_OUT = "ease_in_out"


@dataclass(frozen=True, slots=True)
class GraphicsOutline:
    """One controlled outline around every glyph of a graphics text block."""

    enabled: bool = False
    width_fraction: Fraction = Fraction(1, 500)
    color: GraphicsColor = GraphicsColor(0, 0, 0, 255)

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise _graphics_error(
                "invalid_graphics_style",
                "Graphics outline enabled must be a boolean",
                path="graphics.text.outline.enabled",
            )
        width = _require_fraction_in(
            self.width_fraction,
            field="graphics.text.outline.width_fraction",
            minimum=Fraction(0),
            maximum=GRAPHICS_OUTLINE_WIDTH_FRACTION_MAX,
        )
        if self.enabled and width == 0:
            raise _graphics_error(
                "invalid_graphics_style",
                "An enabled graphics outline needs a positive width",
                path="graphics.text.outline.width_fraction",
            )
        _require_color(self.color, field="graphics.text.outline.color")


@dataclass(frozen=True, slots=True)
class GraphicsShadow:
    """One controlled offset shadow behind the glyphs of a text block."""

    enabled: bool = False
    offset_x_fraction: Fraction = Fraction(3, 1000)
    offset_y_fraction: Fraction = Fraction(3, 1000)
    color: GraphicsColor = GraphicsColor(0, 0, 0, 160)

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise _graphics_error(
                "invalid_graphics_style",
                "Graphics shadow enabled must be a boolean",
                path="graphics.text.shadow.enabled",
            )
        limit = GRAPHICS_SHADOW_OFFSET_FRACTION_MAX
        for field_name in ("offset_x_fraction", "offset_y_fraction"):
            value = _require_fraction(
                getattr(self, field_name),
                reason="invalid_graphics_style",
                field=f"graphics.text.shadow.{field_name}",
            )
            if abs(value) > limit:
                raise _graphics_error(
                    "invalid_graphics_style",
                    "Graphics shadow offset is outside the supported range",
                    path=f"graphics.text.shadow.{field_name}",
                    details={field_name: str(value)},
                )
        _require_color(self.color, field="graphics.text.shadow.color")


@dataclass(frozen=True, slots=True)
class GraphicsTextStyle:
    """The closed visual style of one Title / Lower Third text block.

    The parameter set is deliberately small: no rich text, no per-word style, no
    keyframes, no style-level animation and no effect stack entry. Position is the
    normalised
    canvas anchor of the block: x is the alignment edge and y is the vertical
    centre, so monitor zoom, fit, window resize and DPI only change how the canvas
    is observed.
    """

    font: GraphicsFont
    size_fraction: Fraction
    color: GraphicsColor
    alignment: GraphicsAlignment
    line_spacing: Fraction
    letter_spacing: Fraction
    outline: GraphicsOutline
    shadow: GraphicsShadow
    x_fraction: Fraction
    y_fraction: Fraction
    max_width_fraction: Fraction

    def __post_init__(self) -> None:
        if not isinstance(self.font, GraphicsFont):
            raise _graphics_error(
                "invalid_graphics_style",
                "Graphics text style font must be a GraphicsFont",
                path="graphics.text.font",
            )
        _require_fraction_in(
            self.size_fraction,
            field="graphics.text.size_fraction",
            minimum=GRAPHICS_SIZE_FRACTION_MIN,
            maximum=GRAPHICS_SIZE_FRACTION_MAX,
        )
        _require_color(self.color, field="graphics.text.color")
        if not isinstance(self.alignment, GraphicsAlignment):
            raise _graphics_error(
                "invalid_graphics_style",
                "Graphics text alignment is not a controlled token",
                path="graphics.text.alignment",
                details={"alignment": repr(self.alignment)},
            )
        _require_fraction_in(
            self.line_spacing,
            field="graphics.text.line_spacing",
            minimum=GRAPHICS_LINE_SPACING_MIN,
            maximum=GRAPHICS_LINE_SPACING_MAX,
        )
        _require_fraction_in(
            self.letter_spacing,
            field="graphics.text.letter_spacing",
            minimum=GRAPHICS_LETTER_SPACING_MIN,
            maximum=GRAPHICS_LETTER_SPACING_MAX,
        )
        for field_name, expected in (
            ("outline", GraphicsOutline),
            ("shadow", GraphicsShadow),
        ):
            value = getattr(self, field_name)
            if not isinstance(value, expected):
                raise _graphics_error(
                    "invalid_graphics_style",
                    f"Graphics text style {field_name} must be a "
                    f"{expected.__name__}",
                    path=f"graphics.text.{field_name}",
                )
        for field_name in ("x_fraction", "y_fraction"):
            _require_fraction_in(
                getattr(self, field_name),
                field=f"graphics.text.{field_name}",
                minimum=Fraction(0),
                maximum=Fraction(1),
            )
        _require_fraction_in(
            self.max_width_fraction,
            field="graphics.text.max_width_fraction",
            minimum=GRAPHICS_MAX_WIDTH_FRACTION_MIN,
            maximum=GRAPHICS_MAX_WIDTH_FRACTION_MAX,
        )

    @classmethod
    def default(
        cls,
        *,
        font_family: str,
        x_fraction: Fraction = Fraction(1, 2),
        y_fraction: Fraction = Fraction(1, 2),
        alignment: GraphicsAlignment = GraphicsAlignment.CENTER,
    ) -> "GraphicsTextStyle":
        """Return the documented default style of one explicit font family."""

        return cls(
            font=GraphicsFont(font_family),
            size_fraction=Fraction(8, 100),
            color=GraphicsColor(255, 255, 255, 255),
            alignment=alignment,
            line_spacing=Fraction(6, 5),
            letter_spacing=Fraction(0),
            outline=GraphicsOutline(),
            shadow=GraphicsShadow(),
            x_fraction=x_fraction,
            y_fraction=y_fraction,
            max_width_fraction=Fraction(4, 5),
        )


def _validate_graphics_text(text: object, *, entity_id: EntityId) -> str:
    if not isinstance(text, str):
        raise _graphics_error(
            "graphics_text_invalid",
            "Graphics text must be a string",
            entity_id=entity_id,
            path="graphics.text",
            details={"value_type": type(text).__name__},
        )
    if not text.strip():
        raise _graphics_error(
            "graphics_text_empty",
            "Graphics text must not be empty or whitespace only",
            entity_id=entity_id,
            path="graphics.text",
        )
    if len(text) > GRAPHICS_TEXT_MAX_CHARACTERS:
        raise _graphics_error(
            "graphics_text_too_long",
            "Graphics text exceeds the supported length",
            entity_id=entity_id,
            path="graphics.text",
            details={"length": len(text)},
        )
    for character in text:
        code = ord(character)
        if character in ("\n", "\t"):
            continue
        if code < 32 or code == 127:
            raise _graphics_error(
                "graphics_text_control_character",
                "Graphics text contains an unsupported control character",
                entity_id=entity_id,
                path="graphics.text",
                details={"code_point": code},
            )
    return text


@dataclass(frozen=True, slots=True)
class GraphicsTextBlock:
    """One multi-line text block with its exact session-independent style."""

    text: str
    style: GraphicsTextStyle

    def __post_init__(self) -> None:
        _validate_graphics_text(self.text, entity_id="")
        if not isinstance(self.style, GraphicsTextStyle):
            raise _graphics_error(
                "invalid_graphics_style",
                "Graphics text block style must be a GraphicsTextStyle",
                path="graphics.text.style",
            )

    def with_text(self, text: str) -> "GraphicsTextBlock":
        return GraphicsTextBlock(text, self.style)

    def with_style(self, style: GraphicsTextStyle) -> "GraphicsTextBlock":
        return GraphicsTextBlock(self.text, style)


@dataclass(frozen=True, slots=True)
class GraphicsShapeStyle:
    """One static pure-color rectangle, ellipse or solid canvas background.

    `x_fraction`/`y_fraction` are the normalised top-left of the shape and
    `width_fraction`/`height_fraction` its normalised size, both relative to
    the Program Canvas. A `SOLID` shape is the documented full-canvas color
    background, so its geometry is fixed at `(0, 0, 1, 1)` instead of being
    silently reinterpreted.
    """

    shape: GraphicsShape
    x_fraction: Fraction
    y_fraction: Fraction
    width_fraction: Fraction
    height_fraction: Fraction
    color: GraphicsColor
    opacity: Fraction = Fraction(1)

    def __post_init__(self) -> None:
        if not isinstance(self.shape, GraphicsShape):
            raise _graphics_error(
                "invalid_graphics_shape",
                "Graphics shape kind is not a controlled token",
                path="graphics.shape",
                details={"shape": repr(self.shape)},
            )
        for field_name in ("x_fraction", "y_fraction"):
            _require_fraction_in(
                getattr(self, field_name),
                field=f"graphics.shape.{field_name}",
                minimum=Fraction(0),
                maximum=Fraction(1),
            )
        for field_name in ("width_fraction", "height_fraction"):
            _require_fraction_in(
                getattr(self, field_name),
                field=f"graphics.shape.{field_name}",
                minimum=GRAPHICS_SHAPE_SIZE_FRACTION_MIN,
                maximum=Fraction(1),
            )
        _require_color(self.color, field="graphics.shape.color")
        _require_fraction_in(
            self.opacity,
            field="graphics.shape.opacity",
            minimum=Fraction(0),
            maximum=Fraction(1),
        )
        if self.shape is GraphicsShape.SOLID and (
            self.x_fraction != 0
            or self.y_fraction != 0
            or self.width_fraction != 1
            or self.height_fraction != 1
        ):
            raise _graphics_error(
                "invalid_graphics_shape",
                "A solid color background covers the whole Program Canvas",
                path="graphics.shape",
                details={
                    "x_fraction": str(self.x_fraction),
                    "y_fraction": str(self.y_fraction),
                    "width_fraction": str(self.width_fraction),
                    "height_fraction": str(self.height_fraction),
                },
            )

    @classmethod
    def solid(
        cls,
        color: GraphicsColor,
        opacity: Fraction = Fraction(1),
    ) -> "GraphicsShapeStyle":
        """Return the documented full-canvas solid color background."""

        return cls(
            shape=GraphicsShape.SOLID,
            x_fraction=Fraction(0),
            y_fraction=Fraction(0),
            width_fraction=Fraction(1),
            height_fraction=Fraction(1),
            color=color,
            opacity=opacity,
        )


@dataclass(frozen=True, slots=True)
class GraphicsFade:
    """The fixed Fade In / Fade Out of one graphics object.

    Both durations are exact `Time` values and belong to the object itself:
    they are not a Video Clip keyframe, transition or effect-stack entry. The
    total is validated against the object's own visible duration at object
    construction, so a trim that cannot hold the Fade is rejected instead of
    silently shortening it.
    """

    fade_in: Time = Time.zero()
    fade_out: Time = Time.zero()

    def __post_init__(self) -> None:
        for field_name in GRAPHICS_FADE_PARTS:
            value = _require_time(
                getattr(self, field_name),
                field=f"graphics.fade.{field_name}",
                reason="invalid_graphics_fade",
            )
            if value < Time.zero():
                raise _graphics_error(
                    "invalid_graphics_fade",
                    "Graphics Fade durations cannot be negative",
                    path=f"graphics.fade.{field_name}",
                    details={field_name: repr(value)},
                )

    @property
    def total(self) -> Time:
        return self.fade_in + self.fade_out

    @property
    def is_cleared(self) -> bool:
        return self.fade_in == Time.zero() and self.fade_out == Time.zero()

    def with_fade_in(self, fade_in: Time) -> "GraphicsFade":
        return GraphicsFade(fade_in, self.fade_out)

    def with_fade_out(self, fade_out: Time) -> "GraphicsFade":
        return GraphicsFade(self.fade_in, fade_out)


@dataclass(frozen=True, slots=True)
class GraphicsTextAnimation:
    """The per-character reveal of one text-bearing graphics object.

    The value is object-level, so a Title animates its one text block and a
    Lower Third animates both lines with the same preset, duration and easing
    (each line resolves its own grapheme slots). ``duration`` is measured from
    the object's own start and must fit that object's visible duration, so a
    trim can never silently stretch or drop it.

    Grapheme segmentation, the slot schedule and the easing curve are rendering
    facts evaluated by the single shared text rasterizer; this value owns only
    the persistent, validated parameters. The reveal multiplies the object's
    own Fade alpha, so Fade In/Out and the per-character reveal compose without
    a second alpha owner.
    """

    preset: GraphicsTextAnimationPreset
    duration: Time
    easing: GraphicsTextAnimationEasing = GraphicsTextAnimationEasing.LINEAR

    def __post_init__(self) -> None:
        if not isinstance(self.preset, GraphicsTextAnimationPreset):
            raise _graphics_error(
                "invalid_graphics_text_animation",
                "Graphics text animation preset is not a controlled token",
                path="graphics.text_animation.preset",
                details={"preset": repr(self.preset)},
            )
        if not isinstance(self.easing, GraphicsTextAnimationEasing):
            raise _graphics_error(
                "invalid_graphics_text_animation",
                "Graphics text animation easing is not a controlled token",
                path="graphics.text_animation.easing",
                details={"easing": repr(self.easing)},
            )
        duration = _require_time(
            self.duration,
            field="graphics.text_animation.duration",
            reason="invalid_graphics_text_animation",
        )
        if duration <= Time.zero():
            raise _graphics_error(
                "graphics_text_animation_zero_duration",
                "Graphics text animation duration must be positive; use None "
                "to clear the animation",
                path="graphics.text_animation.duration",
                details={"duration": repr(duration)},
            )

    def with_duration(self, duration: Time) -> "GraphicsTextAnimation":
        return GraphicsTextAnimation(self.preset, duration, self.easing)


def _validate_object_common(
    *,
    object_id: object,
    timeline_range: object,
    fade: object,
    text_animation: object = None,
) -> tuple[
    EntityId,
    TimeRange,
    GraphicsFade,
    GraphicsTextAnimation | None,
]:
    resolved_id = validate_entity_id(object_id)  # type: ignore[arg-type]
    resolved_range = validate_entity_time_range(
        timeline_range,
        field="timeline_range",
        entity_id=resolved_id,
    )
    if not isinstance(fade, GraphicsFade):
        raise _graphics_error(
            "invalid_graphics_fade",
            "Graphics fade must be a GraphicsFade",
            entity_id=resolved_id,
            path="graphics.fade",
            details={"value_type": type(fade).__name__},
        )
    if fade.total > resolved_range.duration:
        raise _graphics_error(
            "graphics_fade_exceeds_duration",
            "Graphics Fade In and Fade Out must fit the object duration",
            entity_id=resolved_id,
            path="graphics.fade",
            details={
                "fade_total": str(fade.total.to_fraction()),
                "duration": str(resolved_range.duration.to_fraction()),
                "fade_in": str(fade.fade_in.to_fraction()),
                "fade_out": str(fade.fade_out.to_fraction()),
            },
        )
    resolved_animation: GraphicsTextAnimation | None = None
    if text_animation is not None:
        if not isinstance(text_animation, GraphicsTextAnimation):
            raise _graphics_error(
                "invalid_graphics_text_animation",
                "Graphics text animation must be a GraphicsTextAnimation or "
                "None",
                entity_id=resolved_id,
                path="graphics.text_animation",
                details={"value_type": type(text_animation).__name__},
            )
        if text_animation.duration > resolved_range.duration:
            raise _graphics_error(
                "graphics_text_animation_exceeds_duration",
                "Graphics text animation must fit the object duration",
                entity_id=resolved_id,
                path="graphics.text_animation.duration",
                details={
                    "duration": str(text_animation.duration.to_fraction()),
                    "object_duration": str(
                        resolved_range.duration.to_fraction()
                    ),
                },
            )
        resolved_animation = text_animation
    return resolved_id, resolved_range, fade, resolved_animation


def _require_background(
    value: object,
    *,
    field: str,
    allowed: tuple[GraphicsShape, ...],
) -> "GraphicsShapeStyle | None":
    if value is None:
        return None
    if not isinstance(value, GraphicsShapeStyle):
        raise _graphics_error(
            "invalid_graphics_shape",
            f"{field} must be a GraphicsShapeStyle or None",
            path=field,
            details={"value_type": type(value).__name__},
        )
    if value.shape not in allowed:
        raise _graphics_error(
            "invalid_graphics_shape",
            f"{field} does not accept this shape kind",
            path=field,
            details={
                "shape": value.shape.value,
                "allowed": [item.value for item in allowed],
            },
        )
    return value


_BACKGROUND_SHAPES = (GraphicsShape.RECTANGLE, GraphicsShape.ELLIPSE)


@dataclass(frozen=True, slots=True, init=False)
class TitleObject:
    """One independent multi-line Title with an optional static background."""

    id: EntityId
    timeline_range: TimeRange
    fade: GraphicsFade
    text: GraphicsTextBlock
    background: GraphicsShapeStyle | None
    text_animation: GraphicsTextAnimation | None

    def __init__(
        self,
        id: EntityId,
        timeline_range: TimeRange,
        fade: GraphicsFade,
        text: GraphicsTextBlock,
        background: GraphicsShapeStyle | None = None,
        text_animation: GraphicsTextAnimation | None = None,
    ) -> None:
        (
            resolved_id,
            resolved_range,
            resolved_fade,
            resolved_animation,
        ) = _validate_object_common(
            object_id=id,
            timeline_range=timeline_range,
            fade=fade,
            text_animation=text_animation,
        )
        if not isinstance(text, GraphicsTextBlock):
            raise _graphics_error(
                "invalid_graphics_text",
                "A Title requires one GraphicsTextBlock",
                entity_id=resolved_id,
                path="graphics.text",
                details={"value_type": type(text).__name__},
            )
        object.__setattr__(self, "id", resolved_id)
        object.__setattr__(self, "timeline_range", resolved_range)
        object.__setattr__(self, "fade", resolved_fade)
        object.__setattr__(self, "text", text)
        object.__setattr__(
            self,
            "background",
            _require_background(
                background,
                field="graphics.background",
                allowed=_BACKGROUND_SHAPES,
            ),
        )
        object.__setattr__(self, "text_animation", resolved_animation)

    kind = GraphicsKind.TITLE

    @property
    def duration(self) -> Time:
        return self.timeline_range.duration

    @property
    def text_blocks(self) -> tuple[tuple[str, GraphicsTextBlock], ...]:
        """The tagged text blocks painted bottom-to-top by the shared stage."""

        return (("title", self.text),)

    def with_timeline_range(self, timeline_range: TimeRange) -> "TitleObject":
        return TitleObject(
            self.id,
            timeline_range,
            self.fade,
            self.text,
            self.background,
            self.text_animation,
        )

    def with_identity(self, object_id: EntityId) -> "TitleObject":
        return TitleObject(
            object_id,
            self.timeline_range,
            self.fade,
            self.text,
            self.background,
            self.text_animation,
        )

    def with_fade(self, fade: GraphicsFade) -> "TitleObject":
        return TitleObject(
            self.id,
            self.timeline_range,
            fade,
            self.text,
            self.background,
            self.text_animation,
        )

    def with_text_animation(
        self, text_animation: GraphicsTextAnimation | None
    ) -> "TitleObject":
        return TitleObject(
            self.id,
            self.timeline_range,
            self.fade,
            self.text,
            self.background,
            text_animation,
        )


@dataclass(frozen=True, slots=True, init=False)
class LowerThirdObject:
    """One flexible two-line Lower Third: primary, optional secondary, background.

    The structure is fixed and there is exactly one kind: an empty secondary line
    is expressed by `None` rather than by a second object type, and the primary
    line is always required. Nothing forces it to the bottom of the canvas.
    """

    id: EntityId
    timeline_range: TimeRange
    fade: GraphicsFade
    primary: GraphicsTextBlock
    secondary: GraphicsTextBlock | None
    background: GraphicsShapeStyle | None
    text_animation: GraphicsTextAnimation | None

    def __init__(
        self,
        id: EntityId,
        timeline_range: TimeRange,
        fade: GraphicsFade,
        primary: GraphicsTextBlock,
        secondary: GraphicsTextBlock | None = None,
        background: GraphicsShapeStyle | None = None,
        text_animation: GraphicsTextAnimation | None = None,
    ) -> None:
        (
            resolved_id,
            resolved_range,
            resolved_fade,
            resolved_animation,
        ) = _validate_object_common(
            object_id=id,
            timeline_range=timeline_range,
            fade=fade,
            text_animation=text_animation,
        )
        if not isinstance(primary, GraphicsTextBlock):
            raise _graphics_error(
                "invalid_graphics_text",
                "A Lower Third requires a primary GraphicsTextBlock",
                entity_id=resolved_id,
                path="graphics.primary",
                details={"value_type": type(primary).__name__},
            )
        if secondary is not None and not isinstance(
            secondary, GraphicsTextBlock
        ):
            raise _graphics_error(
                "invalid_graphics_text",
                "A Lower Third secondary line must be a GraphicsTextBlock or "
                "None",
                entity_id=resolved_id,
                path="graphics.secondary",
                details={"value_type": type(secondary).__name__},
            )
        object.__setattr__(self, "id", resolved_id)
        object.__setattr__(self, "timeline_range", resolved_range)
        object.__setattr__(self, "fade", resolved_fade)
        object.__setattr__(self, "primary", primary)
        object.__setattr__(self, "secondary", secondary)
        object.__setattr__(
            self,
            "background",
            _require_background(
                background,
                field="graphics.background",
                allowed=_BACKGROUND_SHAPES,
            ),
        )
        object.__setattr__(self, "text_animation", resolved_animation)

    kind = GraphicsKind.LOWER_THIRD

    @property
    def duration(self) -> Time:
        return self.timeline_range.duration

    @property
    def text_blocks(self) -> tuple[tuple[str, GraphicsTextBlock], ...]:
        if self.secondary is None:
            return (("primary", self.primary),)
        return (("primary", self.primary), ("secondary", self.secondary))

    def with_timeline_range(
        self, timeline_range: TimeRange
    ) -> "LowerThirdObject":
        return LowerThirdObject(
            self.id,
            timeline_range,
            self.fade,
            self.primary,
            self.secondary,
            self.background,
            self.text_animation,
        )

    def with_identity(self, object_id: EntityId) -> "LowerThirdObject":
        return LowerThirdObject(
            object_id,
            self.timeline_range,
            self.fade,
            self.primary,
            self.secondary,
            self.background,
            self.text_animation,
        )

    def with_fade(self, fade: GraphicsFade) -> "LowerThirdObject":
        return LowerThirdObject(
            self.id,
            self.timeline_range,
            fade,
            self.primary,
            self.secondary,
            self.background,
            self.text_animation,
        )

    def with_text_animation(
        self, text_animation: GraphicsTextAnimation | None
    ) -> "LowerThirdObject":
        return LowerThirdObject(
            self.id,
            self.timeline_range,
            self.fade,
            self.primary,
            self.secondary,
            self.background,
            text_animation,
        )


@dataclass(frozen=True, slots=True, init=False)
class GraphicObject:
    """One static rectangle / ellipse / solid color background object."""

    id: EntityId
    timeline_range: TimeRange
    fade: GraphicsFade
    shape: GraphicsShapeStyle

    def __init__(
        self,
        id: EntityId,
        timeline_range: TimeRange,
        fade: GraphicsFade,
        shape: GraphicsShapeStyle,
    ) -> None:
        (
            resolved_id,
            resolved_range,
            resolved_fade,
            _unused_animation,
        ) = _validate_object_common(
            object_id=id,
            timeline_range=timeline_range,
            fade=fade,
        )
        if not isinstance(shape, GraphicsShapeStyle):
            raise _graphics_error(
                "invalid_graphics_shape",
                "A Graphic requires one GraphicsShapeStyle",
                entity_id=resolved_id,
                path="graphics.shape",
                details={"value_type": type(shape).__name__},
            )
        object.__setattr__(self, "id", resolved_id)
        object.__setattr__(self, "timeline_range", resolved_range)
        object.__setattr__(self, "fade", resolved_fade)
        object.__setattr__(self, "shape", shape)

    kind = GraphicsKind.GRAPHIC

    @property
    def duration(self) -> Time:
        return self.timeline_range.duration

    @property
    def text_blocks(self) -> tuple[tuple[str, GraphicsTextBlock], ...]:
        return ()

    def with_timeline_range(
        self, timeline_range: TimeRange
    ) -> "GraphicObject":
        return GraphicObject(self.id, timeline_range, self.fade, self.shape)

    def with_identity(self, object_id: EntityId) -> "GraphicObject":
        return GraphicObject(object_id, self.timeline_range, self.fade, self.shape)

    def with_fade(self, fade: GraphicsFade) -> "GraphicObject":
        return GraphicObject(self.id, self.timeline_range, fade, self.shape)


from ._animation_sticker import AnimationStickerObject

GraphicsItem = (
    TitleObject
    | LowerThirdObject
    | GraphicObject
    | AnimationStickerObject
)


def _require_graphics_item(value: object, *, index: int) -> GraphicsItem:
    if not isinstance(
        value,
        (
            TitleObject,
            LowerThirdObject,
            GraphicObject,
            AnimationStickerObject,
        ),
    ):
        raise _graphics_error(
            "invalid_graphics_object",
            "Graphics objects must be TitleObject, LowerThirdObject, "
            "GraphicObject or AnimationStickerObject values",
            path=f"graphics.objects[{index}]",
            details={"value_type": type(value).__name__},
        )
    return value


@dataclass(frozen=True, slots=True, init=False)
class GraphicsTrack:
    """The ordered, non-overlapping object set of one Title/Graphics Track."""

    objects: tuple[GraphicsItem, ...]

    def __init__(self, objects: Sequence[GraphicsItem] = ()) -> None:
        try:
            values = tuple(
                _require_graphics_item(item, index=index)
                for index, item in enumerate(objects)
            )
        except TypeError as error:
            raise _graphics_error(
                "invalid_graphics_object",
                "Graphics objects must be a sequence",
                path="graphics.objects",
            ) from error
        seen: set[EntityId] = set()
        for item in values:
            if item.id in seen:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Graphics object IDs must be unique within a Track",
                    entity_id=item.id,
                    path=f"graphics.objects.{item.id}",
                )
            seen.add(item.id)
        sorted_objects = tuple(
            sorted(
                values,
                key=lambda item: (
                    item.timeline_range.start.to_fraction(),
                    item.id,
                ),
            )
        )
        for previous, current in zip(sorted_objects, sorted_objects[1:]):
            if previous.timeline_range.overlaps(current.timeline_range):
                raise CoreError(
                    ErrorCode.GRAPHICS_OVERLAP,
                    "Graphics objects cannot overlap within a Track",
                    entity_id=current.id,
                    path=f"graphics.objects.{current.id}",
                    details={
                        "conflicting_object_id": previous.id,
                        "overlap_start": str(
                            current.timeline_range.start.to_fraction()
                        ),
                        "overlap_end": str(
                            min(
                                previous.timeline_range.end,
                                current.timeline_range.end,
                            ).to_fraction()
                        ),
                    },
                )
        object.__setattr__(self, "objects", sorted_objects)

    def object(self, object_id: EntityId) -> GraphicsItem:
        requested = validate_entity_id(object_id)
        for item in self.objects:
            if item.id == requested:
                return item
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Graphics object was not found in this Track",
            entity_id=requested,
            path=f"graphics.objects.{requested}",
            details={"entity_type": "graphics_object"},
        )

    def objects_at(self, time: Time) -> tuple[GraphicsItem, ...]:
        """Return the objects visible at the given program time."""

        if not isinstance(time, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "time must be a Time",
                details={"value": repr(time)},
            )
        return tuple(
            item
            for item in self.objects
            if item.timeline_range.contains(time)
        )

    def with_objects(self, objects: Sequence[GraphicsItem]) -> "GraphicsTrack":
        return GraphicsTrack(objects)

    def add_object(self, item: GraphicsItem) -> "GraphicsTrack":
        return self.with_objects((*self.objects, item))

    def replace_object(self, item: GraphicsItem) -> "GraphicsTrack":
        self.object(item.id)
        return self.with_objects(
            tuple(
                item if value.id == item.id else value
                for value in self.objects
            )
        )

    def remove_object(self, object_id: EntityId) -> "GraphicsTrack":
        self.object(object_id)
        return self.with_objects(
            tuple(value for value in self.objects if value.id != object_id)
        )

    @property
    def duration(self) -> Time:
        duration = Time.zero()
        for item in self.objects:
            if item.timeline_range.end > duration:
                duration = item.timeline_range.end
        return duration


def graphics_fade_alpha(
    timeline_range: TimeRange,
    fade: GraphicsFade,
    at: Time,
) -> Fraction:
    """Return the exact Fade alpha of one object at one program time.

    This is the single Fade policy: Preview and Export must both resolve the same
    program frame through this function instead of approximating the ramp.
    `at` is measured from the object start for Fade In and to the object end
    for Fade Out, and the result is always in `[0, 1]`.
    """

    if not isinstance(timeline_range, TimeRange):
        raise _graphics_error(
            "invalid_graphics_fade",
            "timeline_range must be a TimeRange",
            path="graphics.fade",
        )
    if not isinstance(fade, GraphicsFade):
        raise _graphics_error(
            "invalid_graphics_fade",
            "fade must be a GraphicsFade",
            path="graphics.fade",
        )
    if not isinstance(at, Time):
        raise CoreError(
            ErrorCode.INVALID_TIME,
            "at must be a Time",
            details={"value": repr(at)},
        )
    if not timeline_range.contains(at):
        return Fraction(0)
    alpha = Fraction(1)
    if fade.fade_in > Time.zero():
        elapsed = at - timeline_range.start
        if elapsed < fade.fade_in:
            alpha = elapsed.to_fraction() / fade.fade_in.to_fraction()
    if fade.fade_out > Time.zero():
        remaining = timeline_range.end - at
        if remaining <= fade.fade_out:
            ramp = remaining.to_fraction() / fade.fade_out.to_fraction()
            if ramp < alpha:
                alpha = ramp
    if alpha < 0:
        return Fraction(0)
    if alpha > 1:
        return Fraction(1)
    return alpha


def validate_graphics_objects_against_program(
    graphics: GraphicsTrack,
    *,
    edit_rate: FrameRate,
    track_id: EntityId,
) -> None:
    """Reject objects, and object Fades, that are not edit-rate aligned."""

    for item in graphics.objects:
        for edge, value in (
            ("start", item.timeline_range.start),
            ("end", item.timeline_range.end),
        ):
            if not edit_rate.is_aligned(value):
                raise CoreError(
                    ErrorCode.FRAME_MISALIGNED,
                    "Graphics object boundary is not aligned to the Sequence "
                    "edit rate",
                    entity_id=item.id,
                    path=f"tracks.{track_id}.graphics.objects.{item.id}.{edge}",
                    details={"time": repr(value)},
                )
        for name in GRAPHICS_FADE_PARTS:
            value = getattr(item.fade, name)
            if value == Time.zero():
                continue
            if not edit_rate.is_aligned(value):
                raise CoreError(
                    ErrorCode.FRAME_MISALIGNED,
                    "Graphics Fade duration is not aligned to the Sequence "
                    "edit rate",
                    entity_id=item.id,
                    path=f"tracks.{track_id}.graphics.objects.{item.id}.fade",
                    details={"time": repr(value), "part": name},
                )
        animation = getattr(item, "text_animation", None)
        if animation is None:
            continue
        if not edit_rate.is_aligned(animation.duration):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Graphics text animation duration is not aligned to the "
                "Sequence edit rate",
                entity_id=item.id,
                path=(
                    f"tracks.{track_id}.graphics.objects.{item.id}."
                    "text_animation.duration"
                ),
                details={"time": repr(animation.duration)},
            )
