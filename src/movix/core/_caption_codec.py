"""Project JSON v0.11 Caption Track document fragment.

Owner: movix.core. This module encodes and decodes the single persistent shape
of a Caption Track payload: language, unified style and cue list. It is the
only caption document codec; there is no second cue shape, no per-cue style and
no compatibility reader for the retired SubtitleElement form.

Wiring chain: production consumer of movix.core._caption value objects; its
consumer is _timeline_codec (the Caption Track payload of tracks[]) and, through
it, the sole Project reader/writer and the semantic snapshot.
"""

from __future__ import annotations

from ._caption import (
    CaptionAlignment,
    CaptionBackground,
    CaptionColor,
    CaptionCue,
    CaptionFont,
    CaptionLanguage,
    CaptionOutline,
    CaptionPosition,
    CaptionShadow,
    CaptionStyle,
    CaptionTrack,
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
    _range_document,
    _required,
    _require_closed_fields,
    _signed_rational_document,
    _string,
)
from ._types import JSONValue
from .errors import CoreError

__all__ = (
    "caption_document",
    "parse_caption",
)

CAPTION_DOCUMENT_FIELDS = frozenset({"language", "style", "cues"})
STYLE_DOCUMENT_FIELDS = frozenset(
    {
        "font",
        "size_fraction",
        "color",
        "alignment",
        "outline",
        "shadow",
        "background",
        "position",
        "max_width_fraction",
    }
)
FONT_DOCUMENT_FIELDS = frozenset({"family", "weight", "italic"})
COLOR_DOCUMENT_FIELDS = frozenset({"red", "green", "blue", "alpha"})
OUTLINE_DOCUMENT_FIELDS = frozenset({"enabled", "width_fraction", "color"})
SHADOW_DOCUMENT_FIELDS = frozenset(
    {
        "enabled",
        "offset_x_fraction",
        "offset_y_fraction",
        "color",
    }
)
BACKGROUND_DOCUMENT_FIELDS = frozenset(
    {"enabled", "color", "padding_fraction"}
)
POSITION_DOCUMENT_FIELDS = frozenset({"x_fraction", "y_fraction"})
CUE_DOCUMENT_FIELDS = frozenset({"id", "text", "timeline_range"})


def caption_document(caption: CaptionTrack) -> dict[str, JSONValue]:
    """Encode one Caption Track payload as a closed document."""

    if not isinstance(caption, CaptionTrack):
        raise TypeError("caption_document requires a CaptionTrack")
    return {
        "language": caption.language.tag,
        "style": _style_document(caption.style),
        "cues": [
            {
                "id": cue.id,
                "text": cue.text,
                "timeline_range": _range_document(cue.timeline_range),
            }
            for cue in caption.cues
        ],
    }


def parse_caption(value: object, path: str) -> CaptionTrack:
    """Decode a closed Caption Track document into a CaptionTrack value."""

    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(CAPTION_DOCUMENT_FIELDS))
    cues = [
        _parse_cue(
            item,
            f"{path}.cues[{index}]",
        )
        for index, item in enumerate(
            _array(_required(data, "cues", f"{path}.cues"), f"{path}.cues")
        )
    ]
    try:
        return CaptionTrack(
            language=CaptionLanguage(
                _string(
                    _required(data, "language", f"{path}.language"),
                    f"{path}.language",
                )
            ),
            style=_parse_style(
                _required(data, "style", f"{path}.style"),
                f"{path}.style",
            ),
            cues=cues,
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _style_document(style: CaptionStyle) -> dict[str, JSONValue]:
    return {
        "font": {
            "family": style.font.family,
            "weight": style.font.weight,
            "italic": style.font.italic,
        },
        "size_fraction": _signed_rational_document(style.size_fraction),
        "color": _color_document(style.color),
        "alignment": style.alignment.value,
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
        "background": {
            "enabled": style.background.enabled,
            "color": _color_document(style.background.color),
            "padding_fraction": _signed_rational_document(
                style.background.padding_fraction
            ),
        },
        "position": {
            "x_fraction": _signed_rational_document(
                style.position.x_fraction
            ),
            "y_fraction": _signed_rational_document(
                style.position.y_fraction
            ),
        },
        "max_width_fraction": _signed_rational_document(
            style.max_width_fraction
        ),
    }


def _color_document(color: CaptionColor) -> dict[str, JSONValue]:
    return {
        "red": color.red,
        "green": color.green,
        "blue": color.blue,
        "alpha": color.alpha,
    }


def _parse_color(value: object, path: str) -> CaptionColor:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(COLOR_DOCUMENT_FIELDS))
    try:
        return CaptionColor(
            _integer(
                _required(data, "red", f"{path}.red"), f"{path}.red"
            ),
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


def _parse_style(value: object, path: str) -> CaptionStyle:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(STYLE_DOCUMENT_FIELDS))
    font_path = f"{path}.font"
    font = _closed_mapping(
        _required(data, "font", font_path), font_path, None
    )
    _require_closed_fields(font, font_path, set(FONT_DOCUMENT_FIELDS))
    outline_path = f"{path}.outline"
    outline = _closed_mapping(
        _required(data, "outline", outline_path), outline_path, None
    )
    _require_closed_fields(
        outline, outline_path, set(OUTLINE_DOCUMENT_FIELDS)
    )
    shadow_path = f"{path}.shadow"
    shadow = _closed_mapping(
        _required(data, "shadow", shadow_path), shadow_path, None
    )
    _require_closed_fields(shadow, shadow_path, set(SHADOW_DOCUMENT_FIELDS))
    background_path = f"{path}.background"
    background = _closed_mapping(
        _required(data, "background", background_path), background_path, None
    )
    _require_closed_fields(
        background, background_path, set(BACKGROUND_DOCUMENT_FIELDS)
    )
    position_path = f"{path}.position"
    position = _closed_mapping(
        _required(data, "position", position_path), position_path, None
    )
    _require_closed_fields(
        position, position_path, set(POSITION_DOCUMENT_FIELDS)
    )
    try:
        return CaptionStyle(
            font=CaptionFont(
                family=_string(
                    _required(font, "family", f"{font_path}.family"),
                    f"{font_path}.family",
                ),
                weight=_integer(
                    _required(font, "weight", f"{font_path}.weight"),
                    f"{font_path}.weight",
                ),
                italic=_boolean(
                    _required(font, "italic", f"{font_path}.italic"),
                    f"{font_path}.italic",
                ),
            ),
            size_fraction=_parse_signed_rational(
                _required(
                    data, "size_fraction", f"{path}.size_fraction"
                ),
                f"{path}.size_fraction",
            ),
            color=_parse_color(
                _required(data, "color", f"{path}.color"),
                f"{path}.color",
            ),
            alignment=_parse_enum(
                CaptionAlignment,
                _required(data, "alignment", f"{path}.alignment"),
                f"{path}.alignment",
            ),
            outline=CaptionOutline(
                enabled=_boolean(
                    _required(
                        outline, "enabled", f"{outline_path}.enabled"
                    ),
                    f"{outline_path}.enabled",
                ),
                width_fraction=_parse_signed_rational(
                    _required(
                        outline,
                        "width_fraction",
                        f"{outline_path}.width_fraction",
                    ),
                    f"{outline_path}.width_fraction",
                ),
                color=_parse_color(
                    _required(
                        outline, "color", f"{outline_path}.color"
                    ),
                    f"{outline_path}.color",
                ),
            ),
            shadow=CaptionShadow(
                enabled=_boolean(
                    _required(
                        shadow, "enabled", f"{shadow_path}.enabled"
                    ),
                    f"{shadow_path}.enabled",
                ),
                offset_x_fraction=_parse_signed_rational(
                    _required(
                        shadow,
                        "offset_x_fraction",
                        f"{shadow_path}.offset_x_fraction",
                    ),
                    f"{shadow_path}.offset_x_fraction",
                ),
                offset_y_fraction=_parse_signed_rational(
                    _required(
                        shadow,
                        "offset_y_fraction",
                        f"{shadow_path}.offset_y_fraction",
                    ),
                    f"{shadow_path}.offset_y_fraction",
                ),
                color=_parse_color(
                    _required(shadow, "color", f"{shadow_path}.color"),
                    f"{shadow_path}.color",
                ),
            ),
            background=CaptionBackground(
                enabled=_boolean(
                    _required(
                        background,
                        "enabled",
                        f"{background_path}.enabled",
                    ),
                    f"{background_path}.enabled",
                ),
                color=_parse_color(
                    _required(
                        background,
                        "color",
                        f"{background_path}.color",
                    ),
                    f"{background_path}.color",
                ),
                padding_fraction=_parse_signed_rational(
                    _required(
                        background,
                        "padding_fraction",
                        f"{background_path}.padding_fraction",
                    ),
                    f"{background_path}.padding_fraction",
                ),
            ),
            position=CaptionPosition(
                x_fraction=_parse_signed_rational(
                    _required(
                        position,
                        "x_fraction",
                        f"{position_path}.x_fraction",
                    ),
                    f"{position_path}.x_fraction",
                ),
                y_fraction=_parse_signed_rational(
                    _required(
                        position,
                        "y_fraction",
                        f"{position_path}.y_fraction",
                    ),
                    f"{position_path}.y_fraction",
                ),
            ),
            max_width_fraction=_parse_signed_rational(
                _required(
                    data,
                    "max_width_fraction",
                    f"{path}.max_width_fraction",
                ),
                f"{path}.max_width_fraction",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error


def _parse_cue(value: object, path: str) -> CaptionCue:
    data = _closed_mapping(value, path, None)
    _require_closed_fields(data, path, set(CUE_DOCUMENT_FIELDS))
    try:
        return CaptionCue(
            id=_string(_required(data, "id", f"{path}.id"), f"{path}.id"),
            text=_string(
                _required(data, "text", f"{path}.text"),
                f"{path}.text",
            ),
            timeline_range=_parse_range(
                _required(
                    data, "timeline_range", f"{path}.timeline_range"
                ),
                f"{path}.timeline_range",
            ),
        )
    except CoreError as error:
        raise _format_from_core(error) from error
