"""Project JSON Title/Graphics Track document fragment.

Owner: `movix.core`. This module encodes and decodes the single persistent
shape of a Title/Graphics Track payload: the ordered object list with each
object's kind, exact program range, own Fade and its text/shape parameter set.
It is the only graphics document codec; there is no second object shape, no
per-run style and no compatibility reader for a retired clip-as-title form.

Wiring chain: production consumer of `movix.core._graphics` value objects; its
consumer is `_timeline_codec` (the Title/Graphics payload of `tracks[]`) and,
through it, the sole Project reader/writer and the semantic snapshot.
"""

from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction

from ._animation_sticker import (
    AnimationPlayback,
    AnimationStickerObject,
)
from ._graphics import (
    GraphicObject,
    GraphicsAlignment,
    GraphicsColor,
    GraphicsFade,
    GraphicsFont,
    GraphicsKind,
    GraphicsOutline,
    GraphicsShadow,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextAnimation,
    GraphicsTextAnimationEasing,
    GraphicsTextAnimationPreset,
    GraphicsTextBlock,
    GraphicsTextStyle,
    GraphicsTrack,
    LowerThirdObject,
    TitleObject,
)
from ._project_document_fields import (
    ProjectFormatError,
    ProjectFormatErrorCode,
    _array,
    _boolean,
    _closed_mapping,
    _format_from_core,
    _integer,
    _parse_enum,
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
from .errors import CoreError

__all__ = (
    "graphics_document",
    "parse_graphics",
)

GRAPHICS_DOCUMENT_FIELDS = frozenset({"objects"})
OBJECT_DOCUMENT_FIELDS = frozenset(
    {
        "id",
        "kind",
        "timeline_range",
        "fade",
        "text",
        "primary",
        "secondary",
        "background",
        "shape",
        "text_animation",
        "resource_id",
        "playback",
        "rect",
        "opacity",
    }
)
TEXT_BLOCK_DOCUMENT_FIELDS = frozenset({"text", "style"})
TEXT_STYLE_DOCUMENT_FIELDS = frozenset(
    {
        "font",
        "size_fraction",
        "color",
        "alignment",
        "line_spacing",
        "letter_spacing",
        "outline",
        "shadow",
        "x_fraction",
        "y_fraction",
        "max_width_fraction",
    }
)
FONT_DOCUMENT_FIELDS = frozenset({"family", "weight"})
OUTLINE_DOCUMENT_FIELDS = frozenset({"enabled", "width_fraction", "color"})
SHADOW_DOCUMENT_FIELDS = frozenset(
    {"enabled", "offset_x_fraction", "offset_y_fraction", "color"}
)
COLOR_DOCUMENT_FIELDS = frozenset({"red", "green", "blue", "alpha"})
SHAPE_DOCUMENT_FIELDS = frozenset(
    {
        "shape",
        "x_fraction",
        "y_fraction",
        "width_fraction",
        "height_fraction",
        "color",
        "opacity",
    }
)
FADE_DOCUMENT_FIELDS = frozenset({"fade_in", "fade_out"})
TEXT_ANIMATION_DOCUMENT_FIELDS = frozenset({"preset", "duration", "easing"})
PLAYBACK_DOCUMENT_FIELDS = frozenset(
    {"speed", "loop", "source_start_frame"}
)
STICKER_RECT_DOCUMENT_FIELDS = frozenset(
    {"x_fraction", "y_fraction", "width_fraction"}
)

_TEXT_FIELDS = ("text", "primary", "secondary")
_SHAPE_FIELDS = ("background", "shape")


def graphics_document(graphics: GraphicsTrack) -> dict[str, JSONValue]:
    """Encode one Title/Graphics Track payload as a closed document."""

    if not isinstance(graphics, GraphicsTrack):
        raise TypeError("graphics_document requires a GraphicsTrack")
    return {
        "objects": [_object_document(item) for item in graphics.objects],
    }


def _object_document(item: object) -> dict[str, JSONValue]:
    kind = item.kind  # type: ignore[attr-defined]
    document = {
        "id": item.id,  # type: ignore[attr-defined]
        "kind": kind.value,
        "timeline_range": _range_document(
            item.timeline_range  # type: ignore[attr-defined]
        ),
        "fade": {
            "fade_in": _time_document(
                item.fade.fade_in  # type: ignore[attr-defined]
            ),
            "fade_out": _time_document(
                item.fade.fade_out  # type: ignore[attr-defined]
            ),
        },
        "text": None,
        "primary": None,
        "secondary": None,
        "background": None,
        "shape": None,
        "resource_id": None,
        "playback": None,
        "rect": None,
        "opacity": None,
    }
    if isinstance(item, TitleObject):
        document["text"] = _text_block_document(item.text)
        if item.background is not None:
            document["background"] = _shape_document(item.background)
    elif isinstance(item, LowerThirdObject):
        document["primary"] = _text_block_document(item.primary)
        if item.secondary is not None:
            document["secondary"] = _text_block_document(item.secondary)
        if item.background is not None:
            document["background"] = _shape_document(item.background)
    elif isinstance(item, GraphicObject):
        document["shape"] = _shape_document(item.shape)
    elif isinstance(item, AnimationStickerObject):
        document["resource_id"] = item.resource_id
        document["playback"] = _playback_document(item.playback)
        document["rect"] = {
            "x_fraction": _signed_rational_document(item.x_fraction),
            "y_fraction": _signed_rational_document(item.y_fraction),
            "width_fraction": _signed_rational_document(
                item.width_fraction
            ),
        }
        document["opacity"] = _signed_rational_document(item.opacity)
    else:  # pragma: no cover - GraphicsTrack rejects this earlier
        raise TypeError("graphics_document requires graphics object values")
    animation = getattr(item, "text_animation", None)
    if animation is not None:
        document["text_animation"] = _text_animation_document(animation)
    return document


def _playback_document(
    playback: AnimationPlayback,
) -> dict[str, JSONValue]:
    return {
        "speed": _signed_rational_document(playback.speed),
        "loop": playback.loop,
        "source_start_frame": playback.source_start_frame,
    }


def _text_block_document(block: GraphicsTextBlock) -> dict[str, JSONValue]:
    style = block.style
    return {
        "text": block.text,
        "style": {
            "font": {
                "family": style.font.family,
                "weight": style.font.weight,
            },
            "size_fraction": _signed_rational_document(style.size_fraction),
            "color": _color_document(style.color),
            "alignment": style.alignment.value,
            "line_spacing": _signed_rational_document(style.line_spacing),
            "letter_spacing": _signed_rational_document(style.letter_spacing),
            "outline": {
                "enabled": style.outline.enabled,
                "width_fraction": _signed_rational_document(
                    style.outline.width_fraction
                ),
                "color": _color_document(style.outline.color),
            },
            "shadow": {
                "enabled": style.shadow.enabled,
                "offset_x_fraction": _signed_rational_document(
                    style.shadow.offset_x_fraction
                ),
                "offset_y_fraction": _signed_rational_document(
                    style.shadow.offset_y_fraction
                ),
                "color": _color_document(style.shadow.color),
            },
            "x_fraction": _signed_rational_document(style.x_fraction),
            "y_fraction": _signed_rational_document(style.y_fraction),
            "max_width_fraction": _signed_rational_document(
                style.max_width_fraction
            ),
        },
    }


def _text_animation_document(
    animation: GraphicsTextAnimation,
) -> dict[str, JSONValue]:
    return {
        "preset": animation.preset.value,
        "duration": _time_document(animation.duration),
        "easing": animation.easing.value,
    }


def _color_document(color: GraphicsColor) -> dict[str, JSONValue]:
    return {
        "red": color.red,
        "green": color.green,
        "blue": color.blue,
        "alpha": color.alpha,
    }


def _shape_document(shape: GraphicsShapeStyle) -> dict[str, JSONValue]:
    return {
        "shape": shape.shape.value,
        "x_fraction": _signed_rational_document(shape.x_fraction),
        "y_fraction": _signed_rational_document(shape.y_fraction),
        "width_fraction": _signed_rational_document(shape.width_fraction),
        "height_fraction": _signed_rational_document(shape.height_fraction),
        "color": _color_document(shape.color),
        "opacity": _signed_rational_document(shape.opacity),
    }


def parse_graphics(value: object, path: str) -> GraphicsTrack:
    """Decode a closed Title/Graphics Track document into a GraphicsTrack."""

    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(GRAPHICS_DOCUMENT_FIELDS))
    objects = [
        _parse_object(item, f"{path}.objects[{index}]")
        for index, item in enumerate(
            _array(
                _required(data, "objects", f"{path}.objects"),
                f"{path}.objects",
            )
        )
    ]
    try:
        return GraphicsTrack(tuple(objects))
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_object(
    value: object,
    path: str,
) -> TitleObject | LowerThirdObject | GraphicObject:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(OBJECT_DOCUMENT_FIELDS))
    kind = _parse_enum(
        GraphicsKind,
        _required(data, "kind", f"{path}.kind"),
        f"{path}.kind",
    )
    object_id = _string(_required(data, "id", f"{path}.id"), f"{path}.id")
    timeline_range = _parse_range(
        _required(data, "timeline_range", f"{path}.timeline_range"),
        f"{path}.timeline_range",
    )
    fade = _parse_fade(
        _required(data, "fade", f"{path}.fade"),
        f"{path}.fade",
    )
    text = _optional_text_block(data, "text", path)
    primary = _optional_text_block(data, "primary", path)
    secondary = _optional_text_block(data, "secondary", path)
    background = _optional_shape(data, "background", path)
    shape = _optional_shape(data, "shape", path)
    text_animation = _optional_text_animation(data, path)
    resource_id_value = data.get("resource_id")
    resource_id = (
        None
        if resource_id_value is None
        else _string(resource_id_value, f"{path}.resource_id")
    )
    playback = _optional_playback(data.get("playback"), path)
    rect = _optional_sticker_rect(data.get("rect"), path)
    opacity = _optional_rational(data.get("opacity"), path)
    try:
        if kind is GraphicsKind.ANIMATION_STICKER:
            _require_only(
                path,
                present=(
                    ("text", text is not None),
                    ("primary", primary is not None),
                    ("secondary", secondary is not None),
                    ("background", background is not None),
                    ("shape", shape is not None),
                    ("text_animation", text_animation is not None),
                    ("resource_id", resource_id is not None),
                    ("playback", playback is not None),
                    ("rect", rect is not None),
                    ("opacity", opacity is not None),
                ),
                required=(
                    "resource_id",
                    "playback",
                    "rect",
                    "opacity",
                ),
            )
            if resource_id is None or playback is None or rect is None:
                raise _missing_field(path, "resource_id")
            if opacity is None:
                raise _missing_field(path, "opacity")
            return AnimationStickerObject(
                object_id,
                timeline_range,
                fade,
                resource_id,
                playback,
                rect[0],
                rect[1],
                rect[2],
                opacity,
            )
        _require_only(
            path,
            present=(
                ("resource_id", resource_id is not None),
                ("playback", playback is not None),
                ("rect", rect is not None),
                ("opacity", opacity is not None),
            ),
            required=(),
        )
        if kind is GraphicsKind.TITLE:
            _require_only(
                path,
                present=(
                    ("text", text is not None),
                    ("primary", primary is not None),
                    ("secondary", secondary is not None),
                    ("shape", shape is not None),
                ),
                required=("text",),
            )
            if text is None:  # pragma: no cover - guarded above
                raise _missing_field(path, "text")
            return TitleObject(
                object_id,
                timeline_range,
                fade,
                text,
                background,
                text_animation,
            )
        if kind is GraphicsKind.LOWER_THIRD:
            _require_only(
                path,
                present=(
                    ("text", text is not None),
                    ("primary", primary is not None),
                    ("shape", shape is not None),
                ),
                required=("primary",),
            )
            if primary is None:  # pragma: no cover - guarded above
                raise _missing_field(path, "primary")
            return LowerThirdObject(
                object_id,
                timeline_range,
                fade,
                primary,
                secondary,
                background,
                text_animation,
            )
        _require_only(
            path,
            present=(
                ("text", text is not None),
                ("primary", primary is not None),
                ("secondary", secondary is not None),
                ("background", background is not None),
            ),
            required=(),
        )
        if text_animation is not None:
            raise ProjectFormatError(
                ProjectFormatErrorCode.INVALID_FIELD,
                "A Graphic object does not accept a text animation",
                path=f"{path}.text_animation",
            )
        if shape is None:
            raise _missing_field(path, "shape")
        return GraphicObject(object_id, timeline_range, fade, shape)
    except CoreError as error:
        raise _format_from_core(error) from error


def _optional_playback(
    value: object, path: str
) -> AnimationPlayback | None:
    if value is None:
        return None
    playback_path = f"{path}.playback"
    data = _closed_mapping(value, playback_path, PLAYBACK_DOCUMENT_FIELDS)
    _require_closed_fields(data, playback_path, PLAYBACK_DOCUMENT_FIELDS)
    try:
        return AnimationPlayback(
            speed=_parse_signed_rational(
                _required(data, "speed", f"{playback_path}.speed"),
                f"{playback_path}.speed",
            ),
            loop=_boolean(
                _required(data, "loop", f"{playback_path}.loop"),
                f"{playback_path}.loop",
            ),
            source_start_frame=_integer(
                _required(
                    data,
                    "source_start_frame",
                    f"{playback_path}.source_start_frame",
                ),
                f"{playback_path}.source_start_frame",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _optional_sticker_rect(
    value: object, path: str
) -> tuple[Fraction, Fraction, Fraction] | None:
    if value is None:
        return None
    rect_path = f"{path}.rect"
    data = _closed_mapping(value, rect_path, STICKER_RECT_DOCUMENT_FIELDS)
    _require_closed_fields(data, rect_path, STICKER_RECT_DOCUMENT_FIELDS)
    values = tuple(
        _parse_signed_rational(
            _required(data, name, f"{rect_path}.{name}"),
            f"{rect_path}.{name}",
        )
        for name in ("x_fraction", "y_fraction", "width_fraction")
    )
    return values[0], values[1], values[2]


def _optional_rational(value: object, path: str) -> Fraction | None:
    if value is None:
        return None
    return _parse_signed_rational(value, f"{path}.opacity")


def _missing_field(path: str, field: str) -> ProjectFormatError:
    return ProjectFormatError(
        ProjectFormatErrorCode.INVALID_FIELD,
        f"Graphics object kind requires a {field} value",
        path=f"{path}.{field}",
    )


def _require_only(
    path: str,
    *,
    present: tuple[tuple[str, bool], ...],
    required: tuple[str, ...],
) -> None:
    supplied = {field for field, value in present if value}
    for field in required:
        if field not in supplied:
            raise _missing_field(path, field)
    for field, _ in present:
        if field not in required and field in supplied:
            raise ProjectFormatError(
                ProjectFormatErrorCode.INVALID_FIELD,
                "Graphics object kind does not accept this field",
                path=f"{path}.{field}",
                details={"field": field},
            )


def _optional_text_block(
    data: object,
    field: str,
    path: str,
) -> GraphicsTextBlock | None:
    raw = _required(data, field, f"{path}.{field}")  # type: ignore[arg-type]
    if raw is None:
        return None
    return _parse_text_block(raw, f"{path}.{field}")


def _optional_shape(
    data: object,
    field: str,
    path: str,
) -> GraphicsShapeStyle | None:
    raw = _required(data, field, f"{path}.{field}")  # type: ignore[arg-type]
    if raw is None:
        return None
    return _parse_shape(raw, f"{path}.{field}")


def _optional_text_animation(
    data: object,
    path: str,
) -> GraphicsTextAnimation | None:
    """Decode the optional per-character reveal of one text object.

    The field is additive inside the current schema: an omitted field means
    "no animation", so documents written before this capability stay valid.
    """

    if not isinstance(data, Mapping) or "text_animation" not in data:
        return None
    raw = data["text_animation"]
    if raw is None:
        return None
    animation_path = f"{path}.text_animation"
    mapping = _closed_mapping(raw, animation_path, None)
    _require_closed_fields(
        mapping, animation_path, set(TEXT_ANIMATION_DOCUMENT_FIELDS)
    )
    try:
        return GraphicsTextAnimation(
            preset=_parse_enum(
                GraphicsTextAnimationPreset,
                _required(mapping, "preset", f"{animation_path}.preset"),
                f"{animation_path}.preset",
            ),
            duration=_parse_time(
                _required(mapping, "duration", f"{animation_path}.duration"),
                f"{animation_path}.duration",
            ),
            easing=_parse_enum(
                GraphicsTextAnimationEasing,
                _required(mapping, "easing", f"{animation_path}.easing"),
                f"{animation_path}.easing",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_fade(value: object, path: str) -> GraphicsFade:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(FADE_DOCUMENT_FIELDS))
    try:
        return GraphicsFade(
            fade_in=_parse_time(
                _required(data, "fade_in", f"{path}.fade_in"),
                f"{path}.fade_in",
            ),
            fade_out=_parse_time(
                _required(data, "fade_out", f"{path}.fade_out"),
                f"{path}.fade_out",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_color(value: object, path: str) -> GraphicsColor:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(COLOR_DOCUMENT_FIELDS))
    try:
        return GraphicsColor(
            _integer(_required(data, "red", f"{path}.red"), f"{path}.red"),
            _integer(
                _required(data, "green", f"{path}.green"), f"{path}.green"
            ),
            _integer(
                _required(data, "blue", f"{path}.blue"), f"{path}.blue"
            ),
            _integer(
                _required(data, "alpha", f"{path}.alpha"), f"{path}.alpha"
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_text_block(value: object, path: str) -> GraphicsTextBlock:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(TEXT_BLOCK_DOCUMENT_FIELDS))
    style_path = f"{path}.style"
    style_data = _closed_mapping(
        _required(data, "style", style_path), style_path, None
    )
    _require_closed_fields(
        style_data, style_path, set(TEXT_STYLE_DOCUMENT_FIELDS)
    )
    font_path = f"{style_path}.font"
    font_data = _closed_mapping(
        _required(style_data, "font", font_path), font_path, None
    )
    _require_closed_fields(font_data, font_path, set(FONT_DOCUMENT_FIELDS))
    outline_path = f"{style_path}.outline"
    outline_data = _closed_mapping(
        _required(style_data, "outline", outline_path), outline_path, None
    )
    _require_closed_fields(
        outline_data, outline_path, set(OUTLINE_DOCUMENT_FIELDS)
    )
    shadow_path = f"{style_path}.shadow"
    shadow_data = _closed_mapping(
        _required(style_data, "shadow", shadow_path), shadow_path, None
    )
    _require_closed_fields(
        shadow_data, shadow_path, set(SHADOW_DOCUMENT_FIELDS)
    )
    try:
        return GraphicsTextBlock(
            _string(
                _required(data, "text", f"{path}.text"), f"{path}.text"
            ),
            GraphicsTextStyle(
                font=GraphicsFont(
                    family=_string(
                        _required(
                            font_data, "family", f"{font_path}.family"
                        ),
                        f"{font_path}.family",
                    ),
                    weight=_integer(
                        _required(
                            font_data, "weight", f"{font_path}.weight"
                        ),
                        f"{font_path}.weight",
                    ),
                ),
                size_fraction=_parse_signed_rational(
                    _required(
                        style_data,
                        "size_fraction",
                        f"{style_path}.size_fraction",
                    ),
                    f"{style_path}.size_fraction",
                ),
                color=_parse_color(
                    _required(style_data, "color", f"{style_path}.color"),
                    f"{style_path}.color",
                ),
                alignment=_parse_enum(
                    GraphicsAlignment,
                    _required(
                        style_data, "alignment", f"{style_path}.alignment"
                    ),
                    f"{style_path}.alignment",
                ),
                line_spacing=_parse_signed_rational(
                    _required(
                        style_data,
                        "line_spacing",
                        f"{style_path}.line_spacing",
                    ),
                    f"{style_path}.line_spacing",
                ),
                letter_spacing=_parse_signed_rational(
                    _required(
                        style_data,
                        "letter_spacing",
                        f"{style_path}.letter_spacing",
                    ),
                    f"{style_path}.letter_spacing",
                ),
                outline=GraphicsOutline(
                    enabled=_boolean(
                        _required(
                            outline_data,
                            "enabled",
                            f"{outline_path}.enabled",
                        ),
                        f"{outline_path}.enabled",
                    ),
                    width_fraction=_parse_signed_rational(
                        _required(
                            outline_data,
                            "width_fraction",
                            f"{outline_path}.width_fraction",
                        ),
                        f"{outline_path}.width_fraction",
                    ),
                    color=_parse_color(
                        _required(
                            outline_data,
                            "color",
                            f"{outline_path}.color",
                        ),
                        f"{outline_path}.color",
                    ),
                ),
                shadow=GraphicsShadow(
                    enabled=_boolean(
                        _required(
                            shadow_data,
                            "enabled",
                            f"{shadow_path}.enabled",
                        ),
                        f"{shadow_path}.enabled",
                    ),
                    offset_x_fraction=_parse_signed_rational(
                        _required(
                            shadow_data,
                            "offset_x_fraction",
                            f"{shadow_path}.offset_x_fraction",
                        ),
                        f"{shadow_path}.offset_x_fraction",
                    ),
                    offset_y_fraction=_parse_signed_rational(
                        _required(
                            shadow_data,
                            "offset_y_fraction",
                            f"{shadow_path}.offset_y_fraction",
                        ),
                        f"{shadow_path}.offset_y_fraction",
                    ),
                    color=_parse_color(
                        _required(
                            shadow_data, "color", f"{shadow_path}.color"
                        ),
                        f"{shadow_path}.color",
                    ),
                ),
                x_fraction=_parse_signed_rational(
                    _required(
                        style_data, "x_fraction", f"{style_path}.x_fraction"
                    ),
                    f"{style_path}.x_fraction",
                ),
                y_fraction=_parse_signed_rational(
                    _required(
                        style_data, "y_fraction", f"{style_path}.y_fraction"
                    ),
                    f"{style_path}.y_fraction",
                ),
                max_width_fraction=_parse_signed_rational(
                    _required(
                        style_data,
                        "max_width_fraction",
                        f"{style_path}.max_width_fraction",
                    ),
                    f"{style_path}.max_width_fraction",
                ),
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_shape(value: object, path: str) -> GraphicsShapeStyle:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(SHAPE_DOCUMENT_FIELDS))
    try:
        return GraphicsShapeStyle(
            shape=_parse_enum(
                GraphicsShape,
                _required(data, "shape", f"{path}.shape"),
                f"{path}.shape",
            ),
            x_fraction=_parse_signed_rational(
                _required(data, "x_fraction", f"{path}.x_fraction"),
                f"{path}.x_fraction",
            ),
            y_fraction=_parse_signed_rational(
                _required(data, "y_fraction", f"{path}.y_fraction"),
                f"{path}.y_fraction",
            ),
            width_fraction=_parse_signed_rational(
                _required(data, "width_fraction", f"{path}.width_fraction"),
                f"{path}.width_fraction",
            ),
            height_fraction=_parse_signed_rational(
                _required(data, "height_fraction", f"{path}.height_fraction"),
                f"{path}.height_fraction",
            ),
            color=_parse_color(
                _required(data, "color", f"{path}.color"),
                f"{path}.color",
            ),
            opacity=_parse_signed_rational(
                _required(data, "opacity", f"{path}.opacity"),
                f"{path}.opacity",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error
