"""Caption Track payload: language, unified style and non-overlapping cues.

Owner: movix.core (Captions domain inside Core). A Track with
TrackKind.CAPTION is the one Timeline container for captions: the Timeline
still owns ordering, lock, naming and structure edits, while this module owns
the caption-specific payload -- the persistent language, the one unified visual
style of that track, and its ordered cue set.

Status: **production model.** Captions are a Core Project fact: they are
persisted by the sole Project JSON codec (movix.project.v0.11), included in the
semantic snapshot, edited through the unified history and evaluated by the
shared Program evaluator. There is no second caption model, no Qt-owned text
truth and no cue-as-Clip adapter: the retired SubtitleElement route is deleted
rather than kept as a compatibility alias (ADR-0006, ADR-0008).

Key invariants owned here:

* one cue = stable identity + non-empty text + one exact, frame-aligned program
  range; cues of a track never overlap and are stored sorted by (start, id);
* every cue inherits the single track style; the style is a closed, controlled
  parameter set (font, size, weight, color, alignment, outline, shadow, solid
  background, screen position, wrap width) with no per-cue overrides;
* the language identity is an explicit, normalised BCP-47 tag chosen by the
  user; it is never derived from the file name, system locale or track order;
* the SRT millisecond/frame conversion policy lives here once, because both the
  SRT import candidate and the SRT sidecar writer must use the same documented
  rule.

The module is pure: it contains no Qt, font runtime handle, layout cache or
rasterisation state.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from ._types import EntityId
from ._validation import validate_entity_id, validate_entity_time_range
from .errors import CoreError, ErrorCode
from .time import FrameRate, Time, TimeRange

__all__ = (
    "CAPTION_BACKGROUND_PADDING_FRACTION_MAX",
    "CAPTION_MAX_WIDTH_FRACTION_MAX",
    "CAPTION_MAX_WIDTH_FRACTION_MIN",
    "CAPTION_OUTLINE_WIDTH_FRACTION_MAX",
    "CAPTION_SHADOW_OFFSET_FRACTION_MAX",
    "CAPTION_SIZE_FRACTION_MAX",
    "CAPTION_SIZE_FRACTION_MIN",
    "CAPTION_TEXT_MAX_CHARACTERS",
    "CAPTION_WEIGHTS",
    "CaptionAlignment",
    "CaptionBackground",
    "CaptionColor",
    "CaptionCue",
    "CaptionFont",
    "CaptionLanguage",
    "CaptionOutline",
    "CaptionPosition",
    "CaptionShadow",
    "CaptionStyle",
    "CaptionTrack",
    "caption_frame_for_milliseconds",
    "caption_milliseconds_for_time",
    "caption_time_for_frame",
    "validate_caption_cues_against_program",
)

CAPTION_SIZE_FRACTION_MIN = Fraction(1, 200)
CAPTION_SIZE_FRACTION_MAX = Fraction(1, 5)
CAPTION_OUTLINE_WIDTH_FRACTION_MAX = Fraction(1, 50)
CAPTION_SHADOW_OFFSET_FRACTION_MAX = Fraction(1, 10)
CAPTION_BACKGROUND_PADDING_FRACTION_MAX = Fraction(1, 10)
CAPTION_MAX_WIDTH_FRACTION_MIN = Fraction(1, 10)
CAPTION_MAX_WIDTH_FRACTION_MAX = Fraction(1)
CAPTION_TEXT_MAX_CHARACTERS = 2048
CAPTION_WEIGHTS = (100, 200, 300, 400, 500, 600, 700, 800, 900)

_LANGUAGE_TAG_PATTERN = re.compile(r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{1,8})*$")
_FONT_FAMILY_MAX_CHARACTERS = 128


def _caption_error(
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
        ErrorCode.INVALID_CAPTION,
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
    entity_id: EntityId | None,
) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, Fraction):
        raise _caption_error(
            reason,
            f"{field} must be an exact Fraction",
            entity_id=entity_id,
            path=field,
            details={"value": repr(value)},
        )
    return value


def _require_color(value: object, *, field: str) -> None:
    if not isinstance(value, CaptionColor):
        raise _caption_error(
            "invalid_caption_style",
            f"{field} must be a CaptionColor",
            path=field,
            details={"value_type": type(value).__name__},
        )


@dataclass(frozen=True, slots=True)
class CaptionColor:
    """An 8-bit RGBA caption color in the program color intent."""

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
                raise _caption_error(
                    "invalid_caption_color",
                    "Caption color channels must be ints in 0..255",
                    path=f"caption_style.color.{field_name}",
                    details={field_name: repr(value)},
                )


@dataclass(frozen=True, slots=True)
class CaptionLanguage:
    """An explicit BCP-47 language tag normalised to a canonical spelling.

    The tag is the persistent caption language identity. The normaliser only
    fixes case and separator shape; it never substitutes a language, never
    guesses from a file name and never invents a default when the value is
    absent or unsupported.
    """

    tag: str

    def __post_init__(self) -> None:
        if not isinstance(self.tag, str):
            raise _caption_error(
                "invalid_caption_language",
                "Caption language must be a BCP-47 tag string",
                path="caption.language",
                details={"value_type": type(self.tag).__name__},
            )
        if not self.tag or self.tag != self.tag.strip():
            raise _caption_error(
                "invalid_caption_language",
                "Caption language must be a non-empty tag without padding",
                path="caption.language",
                details={"tag": repr(self.tag)},
            )
        if len(self.tag) > 35 or not _LANGUAGE_TAG_PATTERN.match(self.tag):
            raise _caption_error(
                "invalid_caption_language",
                "Caption language is not a BCP-47 shaped tag",
                path="caption.language",
                details={"tag": self.tag},
            )
        object.__setattr__(self, "tag", _normalise_language_tag(self.tag))

    def __str__(self) -> str:
        return self.tag


def _normalise_language_tag(tag: str) -> str:
    subtags = tag.split("-")
    normalised = [subtags[0].lower()]
    for index, subtag in enumerate(subtags[1:], start=1):
        if len(subtag) == 4 and subtag.isalpha():
            normalised.append(subtag[:1].upper() + subtag[1:].lower())
        elif len(subtag) == 2 and subtag.isalpha():
            # A two-letter alphabetic subtag is a region; variants are longer
            # or start with a digit, so they stay lower case.
            normalised.append(subtag.upper())
        else:
            normalised.append(subtag.lower())
    return "-".join(normalised)


@dataclass(frozen=True, slots=True)
class CaptionFont:
    """A persistent font identity: family + weight + italic posture.

    Only the user-recognisable identity is stored. A runtime font handle, a
    font file path resolved on one machine, or a layout cache is never part of
    the Project.
    """

    family: str
    weight: int = 400
    italic: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.family, str):
            raise _caption_error(
                "invalid_caption_font",
                "Caption font family must be a string",
                path="caption_style.font.family",
                details={"value_type": type(self.family).__name__},
            )
        if (
            not self.family
            or self.family != self.family.strip()
            or len(self.family) > _FONT_FAMILY_MAX_CHARACTERS
        ):
            raise _caption_error(
                "invalid_caption_font",
                "Caption font family must be a trimmed, bounded name",
                path="caption_style.font.family",
                details={"family": repr(self.family)},
            )
        if any(ord(character) < 32 for character in self.family):
            raise _caption_error(
                "invalid_caption_font",
                "Caption font family must not contain control characters",
                path="caption_style.font.family",
                details={"family": repr(self.family)},
            )
        if (
            isinstance(self.weight, bool)
            or not isinstance(self.weight, int)
            or self.weight not in CAPTION_WEIGHTS
        ):
            raise _caption_error(
                "invalid_caption_font",
                "Caption font weight must be one of 100..900 step 100",
                path="caption_style.font.weight",
                details={"weight": repr(self.weight)},
            )
        if not isinstance(self.italic, bool):
            raise _caption_error(
                "invalid_caption_font",
                "Caption font italic must be a boolean",
                path="caption_style.font.italic",
                details={"italic": repr(self.italic)},
            )


class CaptionAlignment(str, Enum):
    """Closed horizontal alignment inside the caption layout box."""

    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"


@dataclass(frozen=True, slots=True)
class CaptionOutline:
    """One controlled outline around every glyph of a caption track."""

    enabled: bool = True
    width_fraction: Fraction = Fraction(1, 500)
    color: CaptionColor = CaptionColor(0, 0, 0, 255)

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise _caption_error(
                "invalid_caption_style",
                "Caption outline enabled must be a boolean",
                path="caption_style.outline.enabled",
            )
        width = _require_fraction(
            self.width_fraction,
            reason="invalid_caption_style",
            field="caption_style.outline.width_fraction",
            entity_id=None,
        )
        if not (0 <= width <= CAPTION_OUTLINE_WIDTH_FRACTION_MAX):
            raise _caption_error(
                "invalid_caption_style",
                "Caption outline width is outside the supported range",
                path="caption_style.outline.width_fraction",
                details={"width_fraction": str(width)},
            )
        if self.enabled and width == 0:
            raise _caption_error(
                "invalid_caption_style",
                "An enabled caption outline needs a positive width",
                path="caption_style.outline.width_fraction",
            )
        _require_color(self.color, field="caption_style.outline.color")


@dataclass(frozen=True, slots=True)
class CaptionShadow:
    """One controlled offset shadow behind caption glyphs."""

    enabled: bool = False
    offset_x_fraction: Fraction = Fraction(3, 1000)
    offset_y_fraction: Fraction = Fraction(3, 1000)
    color: CaptionColor = CaptionColor(0, 0, 0, 160)

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise _caption_error(
                "invalid_caption_style",
                "Caption shadow enabled must be a boolean",
                path="caption_style.shadow.enabled",
            )
        for field_name in ("offset_x_fraction", "offset_y_fraction"):
            value = _require_fraction(
                getattr(self, field_name),
                reason="invalid_caption_style",
                field=f"caption_style.shadow.{field_name}",
                entity_id=None,
            )
            if abs(value) > CAPTION_SHADOW_OFFSET_FRACTION_MAX:
                raise _caption_error(
                    "invalid_caption_style",
                    "Caption shadow offset is outside the supported range",
                    path=f"caption_style.shadow.{field_name}",
                    details={field_name: str(value)},
                )
        _require_color(self.color, field="caption_style.shadow.color")


@dataclass(frozen=True, slots=True)
class CaptionBackground:
    """One solid rectangle behind the caption layout box."""

    enabled: bool = False
    color: CaptionColor = CaptionColor(0, 0, 0, 160)
    padding_fraction: Fraction = Fraction(1, 125)

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise _caption_error(
                "invalid_caption_style",
                "Caption background enabled must be a boolean",
                path="caption_style.background.enabled",
            )
        padding = _require_fraction(
            self.padding_fraction,
            reason="invalid_caption_style",
            field="caption_style.background.padding_fraction",
            entity_id=None,
        )
        if not (0 <= padding <= CAPTION_BACKGROUND_PADDING_FRACTION_MAX):
            raise _caption_error(
                "invalid_caption_style",
                "Caption background padding is outside the supported range",
                path="caption_style.background.padding_fraction",
                details={"padding_fraction": str(padding)},
            )
        _require_color(self.color, field="caption_style.background.color")


@dataclass(frozen=True, slots=True)
class CaptionPosition:
    """The normalised canvas anchor of the caption layout box.

    x_fraction/y_fraction are fractions of the Program Canvas width and
    height. The x anchor is the alignment edge (left/center/right) of the text
    block and the y anchor is the vertical centre of the block. Monitor zoom,
    fit, window resize and DPI only change how the canvas is observed.
    """

    x_fraction: Fraction
    y_fraction: Fraction

    def __post_init__(self) -> None:
        for field_name in ("x_fraction", "y_fraction"):
            value = _require_fraction(
                getattr(self, field_name),
                reason="invalid_caption_style",
                field=f"caption_style.position.{field_name}",
                entity_id=None,
            )
            if not (Fraction(0) <= value <= Fraction(1)):
                raise _caption_error(
                    "invalid_caption_style",
                    "Caption position must stay inside the Program Canvas",
                    path=f"caption_style.position.{field_name}",
                    details={field_name: str(value)},
                )


@dataclass(frozen=True, slots=True)
class CaptionStyle:
    """The single controlled visual style of one Caption Track.

    Every cue of the track inherits exactly this style. The parameter set is
    closed and deliberately small: no rich text, no per-cue override, no
    keyframes, no effect stack entry and no Title Fade.
    """

    font: CaptionFont
    size_fraction: Fraction
    color: CaptionColor
    alignment: CaptionAlignment
    outline: CaptionOutline
    shadow: CaptionShadow
    background: CaptionBackground
    position: CaptionPosition
    max_width_fraction: Fraction

    def __post_init__(self) -> None:
        if not isinstance(self.font, CaptionFont):
            raise _caption_error(
                "invalid_caption_style",
                "Caption style font must be a CaptionFont",
                path="caption_style.font",
            )
        size = _require_fraction(
            self.size_fraction,
            reason="invalid_caption_style",
            field="caption_style.size_fraction",
            entity_id=None,
        )
        if not (CAPTION_SIZE_FRACTION_MIN <= size <= CAPTION_SIZE_FRACTION_MAX):
            raise _caption_error(
                "invalid_caption_style",
                "Caption font size is outside the supported range",
                path="caption_style.size_fraction",
                details={"size_fraction": str(size)},
            )
        _require_color(self.color, field="caption_style.color")
        if not isinstance(self.alignment, CaptionAlignment):
            raise _caption_error(
                "invalid_caption_style",
                "Caption alignment is not a controlled token",
                path="caption_style.alignment",
                details={"alignment": repr(self.alignment)},
            )
        for field_name, expected in (
            ("outline", CaptionOutline),
            ("shadow", CaptionShadow),
            ("background", CaptionBackground),
        ):
            value = getattr(self, field_name)
            if not isinstance(value, expected):
                raise _caption_error(
                    "invalid_caption_style",
                    f"Caption style {field_name} must be a {expected.__name__}",
                    path=f"caption_style.{field_name}",
                )
        if not isinstance(self.position, CaptionPosition):
            raise _caption_error(
                "invalid_caption_style",
                "Caption style position must be a CaptionPosition",
                path="caption_style.position",
            )
        width = _require_fraction(
            self.max_width_fraction,
            reason="invalid_caption_style",
            field="caption_style.max_width_fraction",
            entity_id=None,
        )
        if not (
            CAPTION_MAX_WIDTH_FRACTION_MIN
            <= width
            <= CAPTION_MAX_WIDTH_FRACTION_MAX
        ):
            raise _caption_error(
                "invalid_caption_style",
                "Caption wrap width is outside the supported range",
                path="caption_style.max_width_fraction",
                details={"max_width_fraction": str(width)},
            )

    @classmethod
    def default(cls, *, font_family: str) -> "CaptionStyle":
        """Return the documented default style for one explicit font family."""

        return cls(
            font=CaptionFont(font_family),
            size_fraction=Fraction(6, 100),
            color=CaptionColor(255, 255, 255, 255),
            alignment=CaptionAlignment.CENTER,
            outline=CaptionOutline(),
            shadow=CaptionShadow(),
            background=CaptionBackground(),
            position=CaptionPosition(Fraction(1, 2), Fraction(9, 10)),
            max_width_fraction=Fraction(4, 5),
        )


@dataclass(frozen=True, slots=True)
class CaptionCue:
    """One immutable caption cue: identity, text and an exact program range."""

    id: EntityId
    text: str
    timeline_range: TimeRange

    def __init__(
        self,
        id: EntityId,
        text: str,
        timeline_range: TimeRange,
    ) -> None:
        cue_id = validate_entity_id(id)
        resolved_text = _validate_caption_text(text, entity_id=cue_id)
        resolved_range = validate_entity_time_range(
            timeline_range,
            field="timeline_range",
            entity_id=cue_id,
        )
        object.__setattr__(self, "id", cue_id)
        object.__setattr__(self, "text", resolved_text)
        object.__setattr__(self, "timeline_range", resolved_range)

    @property
    def start(self) -> Time:
        return self.timeline_range.start

    @property
    def end(self) -> Time:
        return self.timeline_range.end

    @property
    def duration(self) -> Time:
        return self.timeline_range.duration


def _validate_caption_text(text: object, *, entity_id: EntityId) -> str:
    if not isinstance(text, str):
        raise _caption_error(
            "caption_text_invalid",
            "Caption cue text must be a string",
            entity_id=entity_id,
            path="caption_text",
            details={"value_type": type(text).__name__},
        )
    if not text.strip():
        raise _caption_error(
            "caption_text_empty",
            "Caption cue text must not be empty or whitespace only",
            entity_id=entity_id,
            path="caption_text",
        )
    if len(text) > CAPTION_TEXT_MAX_CHARACTERS:
        raise _caption_error(
            "caption_text_too_long",
            "Caption cue text exceeds the supported length",
            entity_id=entity_id,
            path="caption_text",
            details={"length": len(text)},
        )
    for character in text:
        code = ord(character)
        if character == "\n":
            continue
        if code < 32 or code == 127:
            raise _caption_error(
                "caption_text_control_character",
                "Caption cue text contains an unsupported control character",
                entity_id=entity_id,
                path="caption_text",
                details={"code_point": code},
            )
    return text


@dataclass(frozen=True, slots=True)
class CaptionTrack:
    """Language + unified style + non-overlapping cues of one Timeline Track."""

    language: CaptionLanguage
    style: CaptionStyle
    cues: tuple[CaptionCue, ...]

    def __init__(
        self,
        language: CaptionLanguage,
        style: CaptionStyle,
        cues: Sequence[CaptionCue] = (),
    ) -> None:
        if not isinstance(language, CaptionLanguage):
            raise _caption_error(
                "invalid_caption_language",
                "Caption track language must be a CaptionLanguage",
                path="caption.language",
                details={"value_type": type(language).__name__},
            )
        if not isinstance(style, CaptionStyle):
            raise _caption_error(
                "invalid_caption_style",
                "Caption track style must be a CaptionStyle",
                path="caption.style",
                details={"value_type": type(style).__name__},
            )
        try:
            cue_values = tuple(cues)
        except TypeError as error:
            raise _caption_error(
                "invalid_caption_cue",
                "Caption cues must be a sequence",
                path="caption.cues",
            ) from error
        seen: set[EntityId] = set()
        for index, cue in enumerate(cue_values):
            if not isinstance(cue, CaptionCue):
                raise _caption_error(
                    "invalid_caption_cue",
                    "Caption cues must contain CaptionCue values",
                    path=f"caption.cues[{index}]",
                    details={"value_type": type(cue).__name__},
                )
            if cue.id in seen:
                raise CoreError(
                    ErrorCode.DUPLICATE_ID,
                    "Caption cue IDs must be unique within a Caption Track",
                    entity_id=cue.id,
                    path=f"caption.cues.{cue.id}",
                )
            seen.add(cue.id)
        sorted_cues = tuple(
            sorted(
                cue_values,
                key=lambda cue: (cue.start.to_fraction(), cue.id),
            )
        )
        for previous, current in zip(sorted_cues, sorted_cues[1:]):
            if previous.timeline_range.overlaps(current.timeline_range):
                raise CoreError(
                    ErrorCode.CAPTION_OVERLAP,
                    "Caption cues cannot overlap within a Caption Track",
                    entity_id=current.id,
                    path=f"caption.cues.{current.id}",
                    details={
                        "conflicting_cue_id": previous.id,
                        "conflicting_start": str(previous.start.to_fraction()),
                        "conflicting_end": str(previous.end.to_fraction()),
                        "overlap_start": str(current.start.to_fraction()),
                        "overlap_end": str(
                            min(previous.end, current.end).to_fraction()
                        ),
                    },
                )
        object.__setattr__(self, "language", language)
        object.__setattr__(self, "style", style)
        object.__setattr__(self, "cues", sorted_cues)

    def cue(self, cue_id: EntityId) -> CaptionCue:
        requested = validate_entity_id(cue_id)
        for cue in self.cues:
            if cue.id == requested:
                return cue
        raise CoreError(
            ErrorCode.ENTITY_NOT_FOUND,
            "Caption cue was not found in this Caption Track",
            entity_id=requested,
            path=f"caption.cues.{requested}",
            details={"entity_type": "caption_cue"},
        )

    def cues_at(self, time: Time) -> tuple[CaptionCue, ...]:
        """Return the cues visible at the given program time."""

        if not isinstance(time, Time):
            raise CoreError(
                ErrorCode.INVALID_TIME,
                "time must be a Time",
                details={"value": repr(time)},
            )
        return tuple(
            cue for cue in self.cues if cue.timeline_range.contains(time)
        )

    def with_language(self, language: CaptionLanguage) -> "CaptionTrack":
        return CaptionTrack(language, self.style, self.cues)

    def with_style(self, style: CaptionStyle) -> "CaptionTrack":
        return CaptionTrack(self.language, style, self.cues)

    def with_cues(self, cues: Sequence[CaptionCue]) -> "CaptionTrack":
        return CaptionTrack(self.language, self.style, cues)

    def add_cue(self, cue: CaptionCue) -> "CaptionTrack":
        return self.with_cues((*self.cues, cue))

    def replace_cue(self, cue: CaptionCue) -> "CaptionTrack":
        self.cue(cue.id)
        return self.with_cues(
            tuple(cue if value.id == cue.id else value for value in self.cues)
        )

    def remove_cue(self, cue_id: EntityId) -> "CaptionTrack":
        self.cue(cue_id)
        return self.with_cues(
            tuple(value for value in self.cues if value.id != cue_id)
        )


def validate_caption_cues_against_program(
    caption: CaptionTrack,
    *,
    edit_rate: FrameRate,
    track_id: EntityId,
) -> None:
    """Reject cues that are not aligned to the Sequence edit rate."""

    for cue in caption.cues:
        if not edit_rate.is_aligned(cue.start):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Caption cue start is not aligned to the Sequence edit rate",
                entity_id=cue.id,
                path=f"tracks.{track_id}.caption.cues.{cue.id}.start",
                details={"time": repr(cue.start)},
            )
        if not edit_rate.is_aligned(cue.end):
            raise CoreError(
                ErrorCode.FRAME_MISALIGNED,
                "Caption cue end is not aligned to the Sequence edit rate",
                entity_id=cue.id,
                path=f"tracks.{track_id}.caption.cues.{cue.id}.end",
                details={"time": repr(cue.end)},
            )


def caption_frame_for_milliseconds(
    milliseconds: int,
    edit_rate: FrameRate,
) -> int:
    """Return the program frame index for an SRT millisecond timestamp.

    Documented conversion policy (the single owner of the SRT/frame mapping):

    * the exact rational milliseconds * edit_rate / 1000 is rounded to the
      nearest frame with ties rounded up (round half up);
    * no frame is silently dropped or extended: a start and end that collapse
      onto the same frame produce equal indices, and the caller must report a
      zero-duration candidate instead of inventing a one-frame cue;
    * the value is an index from program time zero.

    The caller always shows both the original millisecond timestamp and the
    canonical program time so the conversion is visible, never silent.
    """

    if isinstance(milliseconds, bool) or not isinstance(milliseconds, int):
        raise _caption_error(
            "invalid_srt_time",
            "SRT milliseconds must be an integer",
            path="srt.milliseconds",
            details={"milliseconds": repr(milliseconds)},
        )
    if milliseconds < 0:
        raise _caption_error(
            "invalid_srt_time",
            "SRT milliseconds must not be negative",
            path="srt.milliseconds",
            details={"milliseconds": milliseconds},
        )
    if not isinstance(edit_rate, FrameRate):
        raise _caption_error(
            "invalid_srt_time",
            "edit_rate must be a FrameRate",
            path="srt.edit_rate",
        )
    scaled = (
        Fraction(milliseconds)
        * Fraction(edit_rate.numerator, edit_rate.denominator)
        / 1000
    )
    return int(scaled + Fraction(1, 2))


def caption_time_for_frame(frame_index: int, edit_rate: FrameRate) -> Time:
    """Return the exact program time of one program frame index."""

    if isinstance(frame_index, bool) or not isinstance(frame_index, int):
        raise _caption_error(
            "invalid_srt_time",
            "frame_index must be an integer",
            path="srt.frame_index",
            details={"frame_index": repr(frame_index)},
        )
    if frame_index < 0:
        raise _caption_error(
            "invalid_srt_time",
            "frame_index must not be negative",
            path="srt.frame_index",
            details={"frame_index": frame_index},
        )
    return Time.frames(frame_index, edit_rate)


def caption_milliseconds_for_time(time: Time) -> int:
    """Return the SRT millisecond timestamp for an exact program time.

    The same documented policy as caption_frame_for_milliseconds: nearest
    millisecond with ties rounded up. Every stored cue boundary is frame
    aligned, so the writer reports the canonical SRT timestamp of that exact
    boundary.
    """

    if not isinstance(time, Time):
        raise _caption_error(
            "invalid_srt_time",
            "time must be a Time",
            path="srt.time",
        )
    scaled = time.to_fraction() * 1000
    return int(scaled + Fraction(1, 2))
