from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Final
from uuid import uuid4

from movix.core import (
    EntityId,
    FrameRate,
    MarkerColor,
    SequenceMarker,
    Time,
    TimeRange,
    TrackKind,
)

from .time_mapping import pixel_x_to_time
from .timeline import (
    CaptionCueView,
    ClipKind,
    ClipView,
    TimelineViewModel,
    TrackView,
    _clip_filmstrip_region_height,
    _format_time_label,
)


TIMELINE_GUTTER_WIDTH: Final[int] = 128
_GRID_Z_ORDER: Final[int] = 0
_CLIP_Z_ORDER: Final[int] = 10
# Caption cue rectangles are drawn above their own Track lane and below the
# interactive card/drag layers; they never overlap a Media card.
_CAPTION_CUE_Z_ORDER: Final[int] = _CLIP_Z_ORDER + 2
_CAPTION_CUE_THEME_TOKEN: Final[str] = "brand_violet"
_GRAPHICS_OBJECT_THEME_TOKEN: Final[str] = "brand_violet"
_CAPTION_CUE_KIND: Final[str] = "caption_cue"
_GRAPHICS_OBJECT_KIND: Final[str] = "graphics_object"
_TRACK_OBJECT_KINDS: Final[tuple[str, ...]] = (
    _CAPTION_CUE_KIND,
    _GRAPHICS_OBJECT_KIND,
    "clip_effect",
    "transition",
)
_LABEL_LIMIT: Final[int] = 80
_RULER_TARGET_TICK_PIXELS: Final[int] = 96
_RULER_MAX_TICK_COUNT: Final[int] = 512
_RULER_NICE_SECOND_STEPS: Final[tuple[int, ...]] = (1, 2, 5, 10, 15, 30)
# The Qt Quick adapter already transports labels as strings. This private
# prefix keeps system fallback labels distinguishable without changing that
# adapter boundary or exposing translation metadata as project data.
_SYSTEM_FALLBACK_PREFIX: Final[str] = "\x1f"
_TIMELINE_RESOURCE_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "pending",
        "match",
        "unverified",
        "changed",
        "missing",
        "offline",
        "unsupported",
        "observation_failed",
        "unbound",
        "binding_mismatch",
    }
)
_TIMELINE_RESOURCE_PLACEHOLDER_STYLES: Final[frozenset[str]] = frozenset(
    {"none", "pending", "unverified", "warning"}
)
_PLAYHEAD_THEME_TOKEN: Final[str] = "playhead"
_PLAYHEAD_Z_ORDER: Final[int] = 30
_PLAYHEAD_TEMPORAL_TOKENS: Final[frozenset[str]] = frozenset(
    {"before_eos", "at_eos", "after_eos"}
)
_DRAG_OVERLAY_MODE_TOKENS: Final[frozenset[str]] = frozenset(
    {
        "move",
        "trim_start",
        "trim_end",
        "ripple_trim_start",
        "ripple_trim_end",
        "roll_trim",
        "slip",
        "slide",
    }
)
_DRAG_OVERLAY_STATE_TOKENS: Final[frozenset[str]] = frozenset({"active"})
_DRAG_OVERLAY_Z_ORDER: Final[int] = _CLIP_Z_ORDER + 15
_SELECTION_VISUAL_TOKENS: Final[frozenset[str]] = frozenset(
    {"selected", "primary"}
)

# Controlled Core marker color tokens map to the closed theme token set; the
# Qt layer resolves them to concrete colors. Core never persists raw RGB.
_MARKER_COLOR_THEME_TOKENS: Final[dict[MarkerColor, str]] = {
    MarkerColor.DEFAULT: "accent",
    MarkerColor.RED: "error",
    MarkerColor.AMBER: "warning",
    MarkerColor.GREEN: "success",
    MarkerColor.BLUE: "brand_blue",
    MarkerColor.VIOLET: "brand_violet",
    MarkerColor.MAGENTA: "brand_magenta",
}
_MARKER_Z_ORDER: Final[int] = 34
_MARKER_HIT_LANE_HEIGHT: Final[int] = 14

# Filmstrip sampling is a Timeline presentation specification, not a Product
# or performance guarantee. One sample cell is a fixed number of screen
# logical pixels, so content-space sampling positions depend only on the
# current zoom and the Clip start, never on scroll or viewport size.
_FILMSTRIP_CELL_SCREEN_PX: Final[int] = 80
_FILMSTRIP_MAX_CELLS_PER_CARD: Final[int] = 64
_FILMSTRIP_MAX_SAMPLE_PIXELS: Final[int] = 512
# Neighbouring-viewport prefetch is bounded per card and per side. It only
# spends decode budget on cells the user is about to scroll into, and it is
# always scheduled after the visible viewport (see the filmstrip owner).
_FILMSTRIP_PREFETCH_CELLS_PER_SIDE: Final[int] = 6
_TIMELINE_FILMSTRIP_SAMPLE_STATES: Final[frozenset[str]] = frozenset(
    {"pending", "preview", "ready", "failed"}
)

# Waveform peaks are sampled on a fixed source-sample grid in ``movix.media``
# and only re-aggregated to the screen here. One waveform cell is a small fixed
# number of screen pixels, so the aggregation window (and therefore the
# visible detail) follows zoom; the sample key stays anchored to the absolute
# source grid so scroll, move and trim reuse already accepted peaks.
_WAVEFORM_CELL_SCREEN_PX: Final[int] = 3
_WAVEFORM_MAX_CELLS_PER_CARD: Final[int] = 1024
_TIMELINE_WAVEFORM_SAMPLE_STATES: Final[frozenset[str]] = frozenset(
    {"pending", "ready", "failed"}
)

# Composite Clip card layout (product decision 2026-09-29): one card is one
# Timeline entity. A card that owns a Video Element reserves its upper portion
# for the filmstrip and a fixed lower band for every Audio Element; an
# audio-only card uses the whole card for its stacked waveforms. Track/card
# height never grows with the number of audio Elements.
_TIMELINE_CARD_FILMSTRIP_FRACTION: Final[Fraction] = Fraction(65, 100)
_TIMELINE_WAVEFORM_LANE_MIN_PX: Final[int] = 6
_TIMELINE_WAVEFORM_LAYOUT_FULL: Final[str] = "full"
_TIMELINE_WAVEFORM_LAYOUT_BAND: Final[str] = "band"
_TIMELINE_WAVEFORM_MODE_DETAILED: Final[str] = "detailed"
_TIMELINE_WAVEFORM_MODE_COMPACT: Final[str] = "compact"

# Clip volume line. The line is drawn on the same taper as a mixer fader so a
# drag reads like a fader move, and the persisted value is the exact dB level of
# one Audio Element (never the Track level). Points are (dB, position 0..1).
_AUDIO_LEVEL_TAPER: Final[tuple[tuple[Fraction, Fraction], ...]] = (
    (Fraction(-60), Fraction(0)),
    (Fraction(-48), Fraction(10, 100)),
    (Fraction(-36), Fraction(22, 100)),
    (Fraction(-24), Fraction(36, 100)),
    (Fraction(-18), Fraction(44, 100)),
    (Fraction(-12), Fraction(53, 100)),
    (Fraction(-6), Fraction(64, 100)),
    (Fraction(0), Fraction(76, 100)),
    (Fraction(6), Fraction(87, 100)),
    (Fraction(12), Fraction(94, 100)),
    (Fraction(24), Fraction(100, 100)),
)
# A persisted level has two decimals (the Workspace slider resolution); a drag
# therefore never invents a level the audio panel could not also enter.
_AUDIO_LEVEL_QUANTUM: Final[Fraction] = Fraction(1, 100)


@dataclass(frozen=True, slots=True)
class _PixelGeometry:
    x: Fraction
    y: Fraction
    width: Fraction
    height: Fraction


@dataclass(frozen=True, slots=True)
class _TimelineRenderRuler:
    geometry: _PixelGeometry
    label: str
    visual_kind: str
    theme_token: str
    visual_key: str
    z_order: int


@dataclass(frozen=True, slots=True)
class _TimelineRenderTrack:
    geometry: _PixelGeometry
    label: str
    track_kind: str
    track_index: int
    visual_kind: str
    theme_token: str
    visual_key: str
    z_order: int
    can_move_up: bool
    can_move_down: bool
    locked: bool
    sync_locked: bool
    muted: bool = False
    soloed: bool = False
    audio_solo_filtered: bool = False
    is_main_track: bool = False
    lane_group: str = "media"


@dataclass(frozen=True, slots=True)
class _TimelineTrackTarget:
    """Private edit target retained outside the QML projection."""

    track_id: EntityId
    name: str
    move_up_ordinal: int | None
    move_down_ordinal: int | None
    locked: bool
    sync_locked: bool
    muted: bool = False
    soloed: bool = False


@dataclass(frozen=True, slots=True)
class _TimelineRenderTick:
    geometry: _PixelGeometry
    label: str
    is_major: bool
    visual_kind: str
    theme_token: str
    visual_key: str
    z_order: int


@dataclass(frozen=True, slots=True)
class _TimelineRenderClip:
    geometry: _PixelGeometry
    label: str
    visual_kind: str
    theme_token: str
    visual_key: str
    z_order: int
    muted: bool = False
    has_audio: bool = False


@dataclass(frozen=True, slots=True)
class _TimelineResourceVisual:
    """Leaf-safe resource state keyed only by an opaque clip visual key."""

    visual_key: str
    token: str
    placeholder_style: str
    status_text: str

    def __post_init__(self) -> None:
        _identity(self.visual_key, "resource visual_key")
        if self.token not in _TIMELINE_RESOURCE_TOKENS:
            raise ValueError("resource token is not supported")
        if self.placeholder_style not in _TIMELINE_RESOURCE_PLACEHOLDER_STYLES:
            raise ValueError("resource placeholder_style is not supported")
        normalized = _short_label(
            self.status_text,
            fallback="Media status unavailable",
        )
        if normalized in {"Checking media", "Media status unavailable"}:
            normalized = _system_fallback_label(normalized)
        if not normalized:
            raise ValueError("resource status_text must be non-empty")
        object.__setattr__(self, "status_text", normalized)


@dataclass(frozen=True, slots=True)
class _TimelineRenderCard:
    """One visible card projected from exactly one underlying Clip."""

    geometry: _PixelGeometry
    label: str
    theme_token: str
    visual_key: str
    role: str
    z_order: int
    muted: bool = False
    has_audio: bool = False
    audio_levels: tuple[_TimelineAudioLevelLine, ...] = ()

    def __post_init__(self) -> None:
        _identity(self.visual_key, "card visual_key")
        if not isinstance(self.label, str) or not self.label:
            raise ValueError("card label must be non-empty")
        _identity(self.theme_token, "card theme_token")
        if self.role not in {"video", "audio"}:
            raise ValueError("card role is not supported")
        if type(self.has_audio) is not bool:
            raise TypeError("card has_audio must be a bool")
        if not isinstance(self.audio_levels, tuple):
            raise TypeError("card audio_levels must be a tuple")
        if any(
            not isinstance(item, _TimelineAudioLevelLine)
            for item in self.audio_levels
        ):
            raise TypeError(
                "card audio_levels must contain _TimelineAudioLevelLine values"
            )
        keys = tuple(item.element_visual_key for item in self.audio_levels)
        if len(set(keys)) != len(keys):
            raise ValueError("card audio_levels must not repeat an element")
        if not self.has_audio and self.audio_levels:
            raise ValueError("a card without audio cannot project volume lines")


@dataclass(frozen=True, slots=True)
class _TimelineFilmstripSample:
    """Leaf-safe filmstrip cell: stable sample key, token and local geometry.

    ``sample_key`` is the render-projection identity of the cell (owning card +
    requested source time). It is always present, so a Qt model can keep the
    same row/delegate across a pending->ready transition or a geometry change
    and only emit role changes; ``token`` stays empty unless the sample is
    ready.
    """

    token: str
    state: str
    local_x: Fraction
    local_width: Fraction
    sample_key: str

    def __post_init__(self) -> None:
        if not isinstance(self.token, str):
            raise TypeError("filmstrip sample token must be a string")
        if self.state not in _TIMELINE_FILMSTRIP_SAMPLE_STATES:
            raise ValueError("filmstrip sample state is not supported")
        if self.state in {"preview", "ready"}:
            _identity(self.token, "filmstrip sample token")
        elif self.token != "":
            raise ValueError(
                "pending or failed filmstrip sample must not expose a token"
            )
        _identity(self.sample_key, "filmstrip sample key")
        _fraction_scalar(self.local_x, "filmstrip sample local_x")
        _fraction_scalar(self.local_width, "filmstrip sample local_width")
        if self.local_x < 0:
            raise ValueError("filmstrip sample local_x must not be negative")
        if self.local_width <= 0:
            raise ValueError("filmstrip sample local_width must be positive")


@dataclass(frozen=True, slots=True)
class _TimelineFilmstripVisual:
    """Leaf-safe filmstrip samples for one opaque card visual key."""

    card_visual_key: str
    samples: tuple[_TimelineFilmstripSample, ...]

    def __post_init__(self) -> None:
        _identity(self.card_visual_key, "filmstrip card_visual_key")
        if not isinstance(self.samples, tuple):
            raise TypeError("filmstrip samples must be a tuple")
        if any(
            not isinstance(sample, _TimelineFilmstripSample)
            for sample in self.samples
        ):
            raise TypeError(
                "filmstrip samples must contain _TimelineFilmstripSample values"
            )


@dataclass(frozen=True, slots=True)
class _TimelineFilmstripCell:
    """One planned visible sample: Timeline time, geometry and identity.

    ``sample_key`` is the row identity (owning card + zoom step + absolute
    source grid index); it is stable across scroll, move, trim and slip and
    changes with zoom. ``source_time`` is the exact requested Asset
    presentation time the Clip mapping resolves, and is what decides whether
    an already accepted token may still be carried over.
    """

    timeline_time: Time
    local_x: Fraction
    local_width: Fraction
    sample_key: str
    source_time: Time

    def __post_init__(self) -> None:
        if not isinstance(self.timeline_time, Time):
            raise TypeError("filmstrip cell timeline_time must be a Time")
        if self.timeline_time < Time.zero():
            raise ValueError("filmstrip cell time must be non-negative")
        _identity(self.sample_key, "filmstrip cell sample_key")
        if not isinstance(self.source_time, Time):
            raise TypeError("filmstrip cell source_time must be a Time")
        if self.source_time < Time.zero():
            raise ValueError(
                "filmstrip cell source_time must be non-negative"
            )


@dataclass(frozen=True, slots=True)
class _TimelineFilmstripSource:
    """Private per-card source mapping for viewport-dependent sampling.

    ``element_id`` is the exact video Element identity for a composite Clip
    (``None`` for a legacy v0.4 member).
    """

    card_visual_key: str
    primary_clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    timeline_start: Time
    source_start: Time
    duration: Time
    card_x: Fraction
    card_width: Fraction
    card_y: Fraction
    card_height: Fraction
    element_id: EntityId | None = None


@dataclass(frozen=True, slots=True)
class _TimelineFilmstripPlan:
    """Private viewport-dependent filmstrip plan for one card.

    ``cells`` are the visible samples the leaf draws. ``prefetch_cells`` are
    the same grid cells just outside the visible window (bounded on both
    sides); they are never projected to the leaf and exist only so a scroll
    into the neighbouring viewport finds already decoded pixels instead of an
    empty strip.
    """

    card_visual_key: str
    primary_clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    sample_width_pixels: int
    sample_height_pixels: int
    cells: tuple[_TimelineFilmstripCell, ...]
    element_id: EntityId | None = None
    prefetch_cells: tuple[_TimelineFilmstripCell, ...] = ()
    # Exact source-time distance between two adjacent planned cells at this
    # zoom. The Qt runtime uses it as the explicit bound for reusing a nearby
    # cached image as a temporary placeholder (at most one cell away).
    source_step_seconds: Fraction = Fraction(0)


def _audio_level_position(level_db: Fraction) -> Fraction:
    """Return the 0..1 fader position of one exact dB level."""

    if level_db <= _AUDIO_LEVEL_TAPER[0][0]:
        return Fraction(0)
    for (db0, pos0), (db1, pos1) in zip(
        _AUDIO_LEVEL_TAPER, _AUDIO_LEVEL_TAPER[1:]
    ):
        if level_db <= db1:
            return pos0 + (pos1 - pos0) * (level_db - db0) / (db1 - db0)
    return Fraction(1)


def _audio_level_from_position(position: Fraction) -> Fraction:
    """Return the exact dB level at one 0..1 fader position.

    The result is quantized to the same two decimals the audio panel edits, so
    a drag and a typed value always describe the same persisted level.
    """

    bounded = min(Fraction(1), max(Fraction(0), position))
    for (db0, pos0), (db1, pos1) in zip(
        _AUDIO_LEVEL_TAPER, _AUDIO_LEVEL_TAPER[1:]
    ):
        if bounded <= pos1:
            if pos1 == pos0:
                return db1
            span = (bounded - pos0) / (pos1 - pos0)
            value = db0 + (db1 - db0) * span
            break
    else:
        value = _AUDIO_LEVEL_TAPER[-1][0]
    quantized = round(value / _AUDIO_LEVEL_QUANTUM) * _AUDIO_LEVEL_QUANTUM
    low, high = _AUDIO_LEVEL_TAPER[0][0], _AUDIO_LEVEL_TAPER[-1][0]
    return min(high, max(low, quantized))


@dataclass(frozen=True, slots=True)
class _TimelineAudioLevelLine:
    """One Audio Element's volume line inside its own card lane.

    The line presents exactly one persisted ``AudioElementMix.level_db``; it
    never becomes a second level owner, a Track control or a keyframe lane.
    ``lane_top``/``lane_height`` are content pixels relative to the card top, so
    the Qt leaf and the adapter hit test share exactly one geometry.
    """

    element_visual_key: str
    lane_index: int
    lane_count: int
    lane_top: Fraction
    lane_height: Fraction
    level_db: Fraction
    muted: bool = False

    def __post_init__(self) -> None:
        _identity(self.element_visual_key, "audio level line key")
        if (
            isinstance(self.lane_index, bool)
            or not isinstance(self.lane_index, int)
            or self.lane_index < 0
        ):
            raise ValueError("audio level line lane_index must be non-negative")
        if (
            isinstance(self.lane_count, bool)
            or not isinstance(self.lane_count, int)
            or self.lane_count < 1
            or self.lane_index >= self.lane_count
        ):
            raise ValueError(
                "audio level line lane_count must cover lane_index"
            )
        _fraction_scalar(self.lane_top, "audio level line lane_top")
        _fraction_scalar(self.lane_height, "audio level line lane_height")
        if self.lane_top < 0:
            raise ValueError("audio level line lane_top must not be negative")
        if self.lane_height <= 0:
            raise ValueError("audio level line lane_height must be positive")
        if not isinstance(self.level_db, Fraction):
            raise TypeError("audio level line level_db must be exact")
        if type(self.muted) is not bool:
            raise TypeError("audio level line muted must be a bool")


@dataclass(frozen=True, slots=True)
class _TimelineWaveformSample:
    """Leaf-safe waveform cell with true per-window min/max and geometry.

    The same stored min/max serves both card appearances: a card whose primary
    element is a Video Element draws the single-sided peak
    ``max(|minimum|, |maximum|)`` upward from its lane baseline, while an
    audio-only card draws the two-sided envelope between ``minimum`` and
    ``maximum``. Only the drawing rule differs, so switching appearance
    (Detach/Undo) never re-decodes media.

    ``lane_index``/``lane_count`` place the cell inside the card's stacked
    audio lanes (Clip.elements order); the lanes stay part of one card and
    never become independent hit/selection owners.
    """

    state: str
    local_x: Fraction
    local_width: Fraction
    minimum: float
    maximum: float
    sample_key: str
    lane_index: int = 0
    lane_count: int = 1

    def __post_init__(self) -> None:
        if self.state not in _TIMELINE_WAVEFORM_SAMPLE_STATES:
            raise ValueError("waveform sample state is not supported")
        if (
            isinstance(self.lane_index, bool)
            or not isinstance(self.lane_index, int)
            or self.lane_index < 0
        ):
            raise ValueError("waveform sample lane_index must be non-negative")
        if (
            isinstance(self.lane_count, bool)
            or not isinstance(self.lane_count, int)
            or self.lane_count < 1
            or self.lane_index >= self.lane_count
        ):
            raise ValueError(
                "waveform sample lane_count must cover lane_index"
            )
        _identity(self.sample_key, "waveform sample key")
        _fraction_scalar(self.local_x, "waveform sample local_x")
        _fraction_scalar(self.local_width, "waveform sample local_width")
        if self.local_x < 0:
            raise ValueError("waveform sample local_x must not be negative")
        if self.local_width <= 0:
            raise ValueError("waveform sample local_width must be positive")
        minimum = _finite_scalar(self.minimum, "waveform sample minimum")
        maximum = _finite_scalar(self.maximum, "waveform sample maximum")
        object.__setattr__(self, "minimum", minimum)
        object.__setattr__(self, "maximum", maximum)
        if minimum > maximum:
            raise ValueError("waveform sample minimum must not exceed maximum")
        if self.state != "ready" and (minimum != 0.0 or maximum != 0.0):
            raise ValueError(
                "non-ready waveform sample must not expose peak values"
            )


@dataclass(frozen=True, slots=True)
class _TimelineWaveformVisual:
    """Leaf-safe waveform samples for one opaque card visual key.

    ``layout`` is ``full`` for an audio-only card (whole card height) and
    ``band`` for a card that owns a Video Element (fixed lower audio band).
    ``mode`` is ``compact`` when the region is too short for every lane to get
    a visible minimum height; the leaf then draws a compressed overview plus
    the lane count instead of growing the card.
    """

    card_visual_key: str
    samples: tuple[_TimelineWaveformSample, ...]
    layout: str = _TIMELINE_WAVEFORM_LAYOUT_FULL
    mode: str = _TIMELINE_WAVEFORM_MODE_DETAILED
    lane_count: int = 1

    def __post_init__(self) -> None:
        _identity(self.card_visual_key, "waveform card_visual_key")
        if self.layout not in {
            _TIMELINE_WAVEFORM_LAYOUT_FULL,
            _TIMELINE_WAVEFORM_LAYOUT_BAND,
        }:
            raise ValueError("waveform layout is not supported")
        if self.mode not in {
            _TIMELINE_WAVEFORM_MODE_DETAILED,
            _TIMELINE_WAVEFORM_MODE_COMPACT,
        }:
            raise ValueError("waveform mode is not supported")
        if (
            isinstance(self.lane_count, bool)
            or not isinstance(self.lane_count, int)
            or self.lane_count < 1
        ):
            raise ValueError("waveform lane_count must be positive")
        if not isinstance(self.samples, tuple):
            raise TypeError("waveform samples must be a tuple")
        if any(
            not isinstance(sample, _TimelineWaveformSample)
            for sample in self.samples
        ):
            raise TypeError(
                "waveform samples must contain _TimelineWaveformSample values"
            )


@dataclass(frozen=True, slots=True)
class _TimelineWaveformCell:
    """One planned visible waveform cell: source window, geometry, identity.

    ``sample_key`` is the row identity (owning card + zoom step + absolute
    source grid index); it is stable across scroll, move and left/right trim
    and changes with zoom. ``source_start``/``source_end`` are the exact Asset
    presentation-time window the cell aggregates, and decide whether an
    already accepted peak can be carried over.
    """

    local_x: Fraction
    local_width: Fraction
    source_start: Time
    source_end: Time
    sample_key: str

    def __post_init__(self) -> None:
        _fraction_scalar(self.local_x, "waveform cell local_x")
        _fraction_scalar(self.local_width, "waveform cell local_width")
        if self.local_x < 0:
            raise ValueError("waveform cell local_x must not be negative")
        if self.local_width <= 0:
            raise ValueError("waveform cell local_width must be positive")
        if not isinstance(self.source_start, Time):
            raise TypeError("waveform cell source_start must be a Time")
        if not isinstance(self.source_end, Time):
            raise TypeError("waveform cell source_end must be a Time")
        if self.source_start < Time.zero() or self.source_end <= self.source_start:
            raise ValueError("waveform cell source window must be positive")
        _identity(self.sample_key, "waveform cell sample_key")


@dataclass(frozen=True, slots=True)
class _TimelineWaveformSource:
    """Private per-lane audio mapping for viewport-dependent peak sampling.

    One source is one Audio Element of one card. ``element_id`` is the exact
    Audio Element identity for a composite Clip (``None`` for a legacy v0.4
    member); ``lane_index`` follows the stable ``Clip.elements`` order.
    """

    card_visual_key: str
    audio_clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    linked: bool
    timeline_start: Time
    source_start: Time
    duration: Time
    card_x: Fraction
    card_width: Fraction
    card_y: Fraction
    card_height: Fraction
    element_id: EntityId | None = None
    lane_index: int = 0


@dataclass(frozen=True, slots=True)
class _TimelineWaveformLane:
    """One independent Audio Element lane inside a card's waveform plan."""

    element_id: EntityId | None
    audio_clip_id: EntityId
    asset_id: EntityId
    stream_id: EntityId
    timeline_start: Time
    source_start: Time
    duration: Time
    lane_index: int
    cells: tuple[_TimelineWaveformCell, ...]


@dataclass(frozen=True, slots=True)
class _TimelineWaveformPlan:
    """Private viewport-dependent waveform plan for one card.

    One plan per card holds every Audio Element of that card as an ordered
    ``lanes`` tuple (Clip.elements order). ``layout`` is ``full`` for an
    audio-only card (the whole card height is the waveform region) and ``band``
    for a card that owns a Video Element (a fixed lower band below the
    filmstrip). ``mode`` is ``compact`` when the region cannot give every lane
    a visible minimum height; the caller then draws a compressed overview plus
    the lane count instead of hiding lanes or growing the card.
    """

    card_visual_key: str
    linked: bool
    layout: str
    mode: str
    lane_count: int
    lanes: tuple[_TimelineWaveformLane, ...]

    @property
    def element_id(self) -> EntityId | None:
        return self.lanes[0].element_id

    @property
    def audio_clip_id(self) -> EntityId:
        return self.lanes[0].audio_clip_id

    @property
    def asset_id(self) -> EntityId:
        return self.lanes[0].asset_id

    @property
    def stream_id(self) -> EntityId:
        return self.lanes[0].stream_id

    @property
    def cells(self) -> tuple[_TimelineWaveformCell, ...]:
        return self.lanes[0].cells


@dataclass(frozen=True, slots=True)
class _TimelineSelectionVisualClip:
    """Leaf-safe selection tokens for one opaque clip visual key."""

    visual_key: str
    tokens: frozenset[str]

    def __post_init__(self) -> None:
        _identity(self.visual_key, "visual_key")
        object.__setattr__(
            self,
            "tokens",
            _selection_clip_tokens(self.tokens),
        )


@dataclass(frozen=True, slots=True)
class _TimelineSelectionVisual:
    """Immutable visual-only selection state safe to pass to a render leaf."""

    clips: tuple[_TimelineSelectionVisualClip, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.clips, tuple):
            raise TypeError("clips must be a tuple")
        if any(not isinstance(item, _TimelineSelectionVisualClip) for item in self.clips):
            raise TypeError("clips must contain _TimelineSelectionVisualClip values")
        clip_keys = tuple(item.visual_key for item in self.clips)
        if len(set(clip_keys)) != len(clip_keys):
            raise ValueError("clips must not contain duplicate visual keys")
        if sum("primary" in item.tokens for item in self.clips) > 1:
            raise ValueError("selection visual must contain at most one primary")


@dataclass(frozen=True, slots=True)
class _TimelineDragOverlayVisual:
    """Immutable visual-only geometry for one active drag member."""

    visual_key: str
    geometry: _PixelGeometry
    mode: str
    state: str
    z_order: int

    def __post_init__(self) -> None:
        _identity(self.visual_key, "visual_key")
        object.__setattr__(
            self,
            "geometry",
            _drag_overlay_geometry(self.geometry),
        )
        if type(self.mode) is not str or self.mode not in _DRAG_OVERLAY_MODE_TOKENS:
            raise ValueError("drag overlay mode is not supported")
        if type(self.state) is not str or self.state not in _DRAG_OVERLAY_STATE_TOKENS:
            raise ValueError("drag overlay state is not supported")
        if type(self.z_order) is not int or self.z_order < 0:
            raise ValueError("drag overlay z_order must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class _TimelineDragOverlay:
    """Immutable visual-only drag state safe to pass to the render leaf."""

    clips: tuple[_TimelineDragOverlayVisual, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.clips, tuple):
            raise TypeError("clips must be a tuple")
        if any(
            not isinstance(item, _TimelineDragOverlayVisual)
            for item in self.clips
        ):
            raise TypeError(
                "clips must contain _TimelineDragOverlayVisual values"
            )
        visual_keys = tuple(item.visual_key for item in self.clips)
        if len(set(visual_keys)) != len(visual_keys):
            raise ValueError("drag overlay clips must not duplicate visual keys")
        if self.clips:
            states = {item.state for item in self.clips}
            z_orders = {item.z_order for item in self.clips}
            if len(states) != 1 or len(z_orders) != 1:
                raise ValueError(
                    "drag overlay clips must share state and z_order"
                )
            modes = {item.mode for item in self.clips}
            if len(modes) != 1:
                raise ValueError(
                    "drag overlay clips must share mode, state, and z_order"
                )


_TIMELINE_SNAP_TARGET_KINDS: Final[frozenset[str]] = frozenset(
    {
        "playhead",
        "sequence_start",
        "marker",
        "content_eos",
        "clip_edge",
    }
)
_TIMELINE_SNAP_TARGET_PRIORITY: Final[dict[str, int]] = {
    "playhead": 0,
    "sequence_start": 1,
    "marker": 2,
    "content_eos": 3,
    "clip_edge": 4,
}
_TIMELINE_SNAP_EDGES: Final[frozenset[str]] = frozenset(
    {"move_start", "move_end", "trim_start", "trim_end", "marker"}
)


@dataclass(frozen=True, slots=True)
class _TimelineSnapTarget:
    """One visible, explainable session-only Timeline snap target."""

    kind: str
    label: str
    time: Time
    content_x: Fraction

    def __post_init__(self) -> None:
        if self.kind not in _TIMELINE_SNAP_TARGET_KINDS:
            raise ValueError("snap target kind is not supported")
        if not isinstance(self.label, str) or not self.label:
            raise ValueError("snap target label must be a non-empty string")
        if not isinstance(self.time, Time):
            raise TypeError("snap target time must be a Time")
        _fraction_scalar(self.content_x, "snap target content_x")


@dataclass(frozen=True, slots=True)
class _TimelineSnapProposal:
    """Immutable session-only snap resolution for one pointer edge.

    ``raw_time`` is the edge time implied by the pointer before snapping and
    ``snapped_time`` is the exact time that will be committed.  ``target`` is
    the visible guide that produced the snap.
    """

    edge: str
    raw_time: Time
    snapped_time: Time
    target: _TimelineSnapTarget

    def __post_init__(self) -> None:
        if self.edge not in _TIMELINE_SNAP_EDGES:
            raise ValueError("snap proposal edge is not supported")
        if not isinstance(self.raw_time, Time):
            raise TypeError("snap proposal raw_time must be a Time")
        if not isinstance(self.snapped_time, Time):
            raise TypeError("snap proposal snapped_time must be a Time")
        if not isinstance(self.target, _TimelineSnapTarget):
            raise TypeError(
                "snap proposal target must be a _TimelineSnapTarget"
            )


def _build_snap_targets(
    snapshot: _TimelineRenderSnapshot,
    viewport_visual: _TimelineViewportVisual,
    *,
    playhead: Time,
    duration: Time,
    pixels_per_second: int,
    edit_rate: FrameRate,
    exclude_visual_key: str | None = None,
    exclude_marker_id: str | None = None,
) -> tuple[_TimelineSnapTarget, ...]:
    """Enumerate the visible, explainable P0 snap targets for one viewport.

    Only targets whose exact guide is inside the current visible scene are
    returned; hidden or filtered objects never become snap targets.
    """

    if not isinstance(snapshot, _TimelineRenderSnapshot):
        raise TypeError("snapshot must be a _TimelineRenderSnapshot")
    if not isinstance(viewport_visual, _TimelineViewportVisual):
        raise TypeError("viewport_visual must be a _TimelineViewportVisual")
    if not isinstance(playhead, Time):
        raise TypeError("playhead must be a Time")
    if not isinstance(duration, Time):
        raise TypeError("duration must be a Time")
    if isinstance(pixels_per_second, bool) or not isinstance(
        pixels_per_second, int
    ):
        raise TypeError("pixels_per_second must be an int")
    if pixels_per_second <= 0:
        raise ValueError("pixels_per_second must be positive")
    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")

    visible = viewport_visual.visible_scene_geometry
    visible_end = visible.x + visible.width

    def is_visible(content_x: Fraction) -> bool:
        return visible.x <= content_x <= visible_end

    def time_for(content_x: Fraction) -> Time:
        return pixel_x_to_time(
            content_x,
            pixels_per_second=pixels_per_second,
            edit_rate=edit_rate,
        )

    targets: list[_TimelineSnapTarget] = []
    playhead_x = snapshot.playhead.line_geometry.x
    if is_visible(playhead_x):
        targets.append(
            _TimelineSnapTarget("playhead", "Playhead", playhead, playhead_x)
        )
    for card in snapshot.cards:
        if exclude_visual_key is not None and card.visual_key == exclude_visual_key:
            continue
        for content_x in (
            card.geometry.x,
            card.geometry.x + card.geometry.width,
        ):
            if is_visible(content_x):
                targets.append(
                    _TimelineSnapTarget(
                        "clip_edge",
                        "Clip edge",
                        time_for(content_x),
                        content_x,
                    )
                )
    sequence_start = Fraction(0, 1)
    if is_visible(sequence_start):
        targets.append(
            _TimelineSnapTarget(
                "sequence_start",
                "Sequence start",
                Time.zero(),
                sequence_start,
            )
        )
    content_eos = duration.to_fraction() * Fraction(pixels_per_second, 1)
    if is_visible(content_eos):
        targets.append(
            _TimelineSnapTarget("content_eos", "Content EOS", duration, content_eos)
        )
    for marker in snapshot.markers:
        if exclude_marker_id is not None and marker.marker_id == exclude_marker_id:
            continue
        if is_visible(marker.content_x):
            targets.append(
                _TimelineSnapTarget(
                    "marker",
                    "Marker",
                    marker.time,
                    marker.content_x,
                )
            )
    return tuple(targets)


@dataclass(frozen=True, slots=True)
class _TimelineViewportVisual:
    """Immutable scalar viewport state safe to pass to a render leaf."""

    logical_viewport_size: tuple[Fraction, Fraction]
    pixel_scroll_offset: tuple[Fraction, Fraction]
    scale_x: Fraction
    dpr: Fraction
    visible_scene_geometry: _PixelGeometry
    framing_inset_x: Fraction = Fraction(0)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "logical_viewport_size",
            _scalar_pair(
                self.logical_viewport_size,
                "logical_viewport_size",
                non_negative=False,
            ),
        )
        object.__setattr__(
            self,
            "pixel_scroll_offset",
            _scalar_pair(
                self.pixel_scroll_offset,
                "pixel_scroll_offset",
                non_negative=True,
            ),
        )
        object.__setattr__(self, "scale_x", _positive_scalar(self.scale_x, "scale_x"))
        object.__setattr__(self, "dpr", _positive_scalar(self.dpr, "dpr"))
        geometry = self.visible_scene_geometry
        if not isinstance(geometry, _PixelGeometry):
            raise TypeError("visible_scene_geometry must be a _PixelGeometry")
        normalized_geometry = _PixelGeometry(
            x=_fraction_scalar(geometry.x, "visible_scene_geometry.x"),
            y=_fraction_scalar(geometry.y, "visible_scene_geometry.y"),
            width=_fraction_scalar(
                geometry.width,
                "visible_scene_geometry.width",
            ),
            height=_fraction_scalar(
                geometry.height,
                "visible_scene_geometry.height",
            ),
        )
        if normalized_geometry.x < 0 or normalized_geometry.y < 0:
            raise ValueError("visible_scene_geometry origin must not be negative")
        if normalized_geometry.width <= 0 or normalized_geometry.height <= 0:
            raise ValueError("visible_scene_geometry size must be positive")
        object.__setattr__(self, "visible_scene_geometry", normalized_geometry)
        framing_inset_x = _fraction_scalar(
            self.framing_inset_x,
            "framing_inset_x",
        )
        if framing_inset_x < 0:
            raise ValueError("framing_inset_x must not be negative")
        object.__setattr__(self, "framing_inset_x", framing_inset_x)

    @property
    def logical_width(self) -> Fraction:
        return self.logical_viewport_size[0]

    @property
    def logical_height(self) -> Fraction:
        return self.logical_viewport_size[1]

    @property
    def pixel_scroll_x(self) -> Fraction:
        return self.pixel_scroll_offset[0]

    @property
    def pixel_scroll_y(self) -> Fraction:
        return self.pixel_scroll_offset[1]


@dataclass(frozen=True, slots=True)
class _TimelineRenderMarker:
    """One visible Sequence point marker projected onto the ruler."""

    marker_id: str
    label: str
    time: Time
    content_x: Fraction
    color_token: str
    z_order: int = _MARKER_Z_ORDER

    def __post_init__(self) -> None:
        _identity(self.marker_id, "marker_id")
        if not isinstance(self.label, str):
            raise TypeError("marker label must be a string")
        if not isinstance(self.time, Time):
            raise TypeError("marker time must be a Time")
        if self.time < Time.zero():
            raise ValueError("marker time must not be negative")
        _fraction_scalar(self.content_x, "marker content_x")
        _identity(self.color_token, "marker color_token")


@dataclass(frozen=True, slots=True)
class _TimelineRenderCaptionCue:
    """One leaf-safe Caption Track cue rectangle.

    ``start``/``duration`` are the exact Core ``Time`` values and ``geometry``
    is the already-projected content-space rectangle, so the render leaf never
    computes time or owns cue data. ``locked`` is the owning Track lock, which
    keeps a locked lane's cues visible but non-editable without leaking a
    Track identity to QML.
    """

    visual_key: str
    track_visual_key: str
    label: str
    start: Time
    duration: Time
    geometry: _PixelGeometry
    locked: bool
    theme_token: str
    z_order: int
    # ``caption_cue`` for a Caption Track cue and ``graphics_object`` for a
    # Title/Lower Third/Graphic object. Both are Track-held program objects
    # rendered by the same leaf rectangle, but they stay distinguishable all the
    # way down to the adapter so each one dispatches its own edit.
    kind: str = _CAPTION_CUE_KIND

    def __post_init__(self) -> None:
        _identity(self.visual_key, "caption cue visual_key")
        _identity(self.track_visual_key, "caption cue track_visual_key")
        if not isinstance(self.label, str) or not self.label:
            raise ValueError("caption cue label must be non-empty")
        if not isinstance(self.start, Time):
            raise TypeError("caption cue start must be a Time")
        if self.start < Time.zero():
            raise ValueError("caption cue start must not be negative")
        if not isinstance(self.duration, Time):
            raise TypeError("caption cue duration must be a Time")
        if self.duration <= Time.zero():
            raise ValueError("caption cue duration must be positive")
        if not isinstance(self.geometry, _PixelGeometry):
            raise TypeError("caption cue geometry must be a _PixelGeometry")
        if self.geometry.width <= 0 or self.geometry.height <= 0:
            raise ValueError("caption cue geometry must be positive")
        if type(self.locked) is not bool:
            raise TypeError("caption cue locked must be a bool")
        _identity(self.theme_token, "caption cue theme_token")
        if type(self.z_order) is not int or self.z_order < 0:
            raise ValueError("caption cue z_order must be a non-negative integer")
        if self.kind not in _TRACK_OBJECT_KINDS:
            raise ValueError("timeline track object kind is not supported")


@dataclass(frozen=True, slots=True)
class _TimelineCaptionCueTarget:
    """Private edit target of one rendered caption cue.

    Retained in the projection so only the Python adapter resolves an opaque cue
    visual key back to the real ``Track``/cue identity. It never enters the
    leaf-safe snapshot.
    """

    visual_key: str
    track_id: EntityId
    track_visual_key: str
    cue_id: EntityId
    start: Time
    duration: Time
    locked: bool
    kind: str = _CAPTION_CUE_KIND


@dataclass(frozen=True, slots=True)
class _TimelineRenderPlayhead:
    """Leaf-only playhead visual projected from one per-tab runtime Time."""

    line_geometry: _PixelGeometry
    handle_geometry: _PixelGeometry
    label: str
    theme_token: str
    temporal_token: str
    z_order: int

    def __post_init__(self) -> None:
        if self.temporal_token not in _PLAYHEAD_TEMPORAL_TOKENS:
            raise ValueError("playhead temporal_token is not supported")


@dataclass(frozen=True, slots=True)
class _TimelineRenderSnapshot:
    content_width: Fraction
    content_height: Fraction
    playhead: _TimelineRenderPlayhead
    ruler: _TimelineRenderRuler
    tracks: tuple[_TimelineRenderTrack, ...]
    ticks: tuple[_TimelineRenderTick, ...]
    clips: tuple[_TimelineRenderClip, ...]
    cards: tuple[_TimelineRenderCard, ...]
    resource_visuals: tuple[_TimelineResourceVisual, ...]
    markers: tuple[_TimelineRenderMarker, ...] = ()
    caption_cues: tuple[_TimelineRenderCaptionCue, ...] = ()
    filmstrip_visuals: tuple[_TimelineFilmstripVisual, ...] = ()
    waveform_visuals: tuple[_TimelineWaveformVisual, ...] = ()
    # ``TE-REQ-156``: reserved presentation band above the video band. It is
    # not a Track; the snapshot only carries the scene rectangle the leaf draws
    # and the adapter hit-tests.
    new_track_band: _PixelGeometry | None = None

    def __post_init__(self) -> None:
        if self.new_track_band is not None and not isinstance(
            self.new_track_band, _PixelGeometry
        ):
            raise TypeError("new_track_band must be a _PixelGeometry or None")
        if not isinstance(self.markers, tuple):
            raise TypeError("markers must be a tuple")
        if any(
            not isinstance(marker, _TimelineRenderMarker)
            for marker in self.markers
        ):
            raise TypeError("markers must contain _TimelineRenderMarker values")
        if not isinstance(self.caption_cues, tuple):
            raise TypeError("caption_cues must be a tuple")
        if any(
            not isinstance(cue, _TimelineRenderCaptionCue)
            for cue in self.caption_cues
        ):
            raise TypeError(
                "caption_cues must contain _TimelineRenderCaptionCue values"
            )
        cue_keys = tuple(cue.visual_key for cue in self.caption_cues)
        if len(cue_keys) != len(set(cue_keys)):
            raise ValueError("caption_cues must not contain duplicate keys")
        if not isinstance(self.filmstrip_visuals, tuple):
            raise TypeError("filmstrip_visuals must be a tuple")
        if any(
            not isinstance(value, _TimelineFilmstripVisual)
            for value in self.filmstrip_visuals
        ):
            raise TypeError(
                "filmstrip_visuals must contain _TimelineFilmstripVisual values"
            )
        if not isinstance(self.waveform_visuals, tuple):
            raise TypeError("waveform_visuals must be a tuple")
        if any(
            not isinstance(value, _TimelineWaveformVisual)
            for value in self.waveform_visuals
        ):
            raise TypeError(
                "waveform_visuals must contain _TimelineWaveformVisual values"
            )
        if not isinstance(self.resource_visuals, tuple):
            raise TypeError("resource_visuals must be a tuple")
        if any(
            not isinstance(value, _TimelineResourceVisual)
            for value in self.resource_visuals
        ):
            raise TypeError(
                "resource_visuals must contain _TimelineResourceVisual values"
            )
        if not isinstance(self.cards, tuple):
            raise TypeError("cards must be a tuple")
        if any(
            not isinstance(card, _TimelineRenderCard) for card in self.cards
        ):
            raise TypeError("cards must contain _TimelineRenderCard values")
        clip_keys = {clip.visual_key for clip in self.clips}
        card_keys = tuple(card.visual_key for card in self.cards)
        if len(card_keys) != len(set(card_keys)):
            raise ValueError("cards must not contain duplicate visual keys")
        if any(card.visual_key not in clip_keys for card in self.cards):
            raise ValueError("card visual key must belong to a rendered Clip")
        media_keys = {clip.visual_key for clip in self.clips}
        resource_keys = tuple(value.visual_key for value in self.resource_visuals)
        if len(resource_keys) != len(set(resource_keys)):
            raise ValueError("resource_visuals must not contain duplicate keys")
        if set(resource_keys) != media_keys:
            raise ValueError(
                "resource_visuals must cover each Clip exactly once"
            )
        if any(value.visual_key not in clip_keys for value in self.resource_visuals):
            raise ValueError("resource visual key must belong to a rendered Clip")


@dataclass(frozen=True, slots=True)
class _TimelineViewportPayload:
    """Private, Qt-independent scalar state for one Timeline viewport."""

    horizontal_scale: Fraction
    offset: tuple[Fraction, Fraction]
    logical_viewport_size: tuple[Fraction, Fraction]
    normalized_dpr: Fraction
    visible_time_range: TimeRange
    framing_inset_x: Fraction = Fraction(0)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "horizontal_scale",
            _positive_scalar(self.horizontal_scale, "horizontal_scale"),
        )
        object.__setattr__(
            self,
            "offset",
            _scalar_pair(self.offset, "offset", non_negative=True),
        )
        object.__setattr__(
            self,
            "logical_viewport_size",
            _scalar_pair(
                self.logical_viewport_size,
                "logical_viewport_size",
                non_negative=False,
            ),
        )
        object.__setattr__(
            self,
            "normalized_dpr",
            _positive_scalar(self.normalized_dpr, "normalized_dpr"),
        )
        if not isinstance(self.visible_time_range, TimeRange):
            raise TypeError("visible_time_range must be a TimeRange")
        framing_inset_x = _fraction_scalar(
            self.framing_inset_x,
            "framing_inset_x",
        )
        if framing_inset_x < 0:
            raise ValueError("framing_inset_x must not be negative")
        if (
            framing_inset_x * 2 + TIMELINE_GUTTER_WIDTH
            >= self.logical_width
        ):
            raise ValueError(
                "framing_inset_x must leave positive Timeline content space"
            )
        object.__setattr__(self, "framing_inset_x", framing_inset_x)

    @property
    def offset_x(self) -> Fraction:
        return self.offset[0]

    @property
    def offset_y(self) -> Fraction:
        return self.offset[1]

    @property
    def logical_width(self) -> Fraction:
        return self.logical_viewport_size[0]

    @property
    def logical_height(self) -> Fraction:
        return self.logical_viewport_size[1]

    @property
    def dpr(self) -> Fraction:
        return self.normalized_dpr


@dataclass(frozen=True, slots=True)
class _TimelineViewportProposal:
    """Private immutable proposal emitted by the Qt scalar adapter."""

    payload: _TimelineViewportPayload
    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    base_viewport_revision: int
    renderer_epoch: int
    render_generation: int

    @property
    def viewport(self) -> _TimelineViewportPayload:
        return self.payload


@dataclass(frozen=True, slots=True)
class _TimelineRenderEnvelope:
    """Private immutable payload accepted by one Timeline render consumer."""

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    tab_revision: int
    session_revision: int
    project_revision: int
    runtime_revision: int
    selection_correlation: str
    renderer_epoch: int
    render_generation: int
    viewport_revision: int
    viewport: _TimelineViewportPayload
    viewport_visual: _TimelineViewportVisual
    snapshot: _TimelineRenderSnapshot
    selection_visual: _TimelineSelectionVisual
    drag_overlay: _TimelineDragOverlay
    caption_selection: str | None = None

    @property
    def viewport_payload(self) -> _TimelineViewportPayload:
        return self.viewport


class _TimelineClipKeyRegistry:
    """Runtime-lifetime stable opaque Clip visual keys for one render owner.

    A Clip's leaf identity must not follow its ordinal position: inserting or
    removing a Clip ahead of it (or Undo/Redo restoring the same clip id) must
    keep the same opaque key so Qt Quick never rebinds an existing card
    delegate to a different Clip. Keys are allocated once per clip id and kept
    for the owner's lifetime (a session-only, bounded set of edited clips).
    """

    __slots__ = ("_keys", "_next_index", "_prefix")

    def __init__(self, prefix: str = "clip") -> None:
        if not isinstance(prefix, str) or not prefix:
            raise ValueError("key prefix must be a non-empty string")
        self._prefix = prefix
        self._keys: dict[EntityId, str] = {}
        self._next_index = 0

    def key_for(self, clip_id: EntityId) -> str:
        if not isinstance(clip_id, str) or not clip_id:
            raise ValueError("clip_id must be a non-empty string")
        key = self._keys.get(clip_id)
        if key is None:
            key = f"{self._prefix}-{self._next_index:08d}"
            self._next_index += 1
            self._keys[clip_id] = key
        return key


class _TimelineRenderProjection:
    """Own the private visual projection and its Qt-adapter resolver."""

    __slots__ = (
        "_audio_element_id_by_level_key",
        "_caption_cue_keys_by_id",
        "_caption_cue_targets_by_visual_key",
        "_clip_ids_by_visual_key",
        "_cue_key_registry",
        "_duration",
        "_edit_rate",
        "_filmstrip_plans",
        "_filmstrip_sources",
        "_markers",
        "_member_track_locked_by_visual_key",
        "_member_track_id_by_visual_key",
        "_playhead",
        "_pixels_per_second",
        "_snapshot",
        "_tick_horizon",
        "_track_height",
        "_track_key_namespace",
        "_track_targets_by_visual_key",
        "_visual_keys_by_clip_id",
        "_waveform_plans",
        "_waveform_sources",
    )

    def __init__(
        self,
        view_model: TimelineViewModel,
        *,
        markers: tuple[SequenceMarker, ...] = (),
        playhead: Time | None = None,
        track_key_namespace: str | None = None,
        clip_key_registry: _TimelineClipKeyRegistry | None = None,
        cue_key_registry: _TimelineClipKeyRegistry | None = None,
    ) -> None:
        if not isinstance(view_model, TimelineViewModel):
            raise TypeError("view_model must be a TimelineViewModel")
        self._pixels_per_second = view_model.pixels_per_second
        self._track_height = view_model.track_height
        self._edit_rate = view_model.edit_rate
        self._duration = view_model.duration
        self._markers = tuple(markers)
        self._playhead = _validate_playhead(            Time.zero() if playhead is None else playhead
        )
        self._clip_ids_by_visual_key: dict[str, EntityId] = {}
        self._visual_keys_by_clip_id: dict[EntityId, str] = {}
        self._caption_cue_keys_by_id: dict[EntityId, str] = {}
        self._caption_cue_targets_by_visual_key: dict[
            str, _TimelineCaptionCueTarget
        ] = {}
        self._cue_key_registry = cue_key_registry
        self._member_track_locked_by_visual_key: dict[str, bool] = {}
        self._member_track_id_by_visual_key: dict[str, str] = {}
        self._audio_element_id_by_level_key: dict[str, EntityId] = {}
        self._track_targets_by_visual_key: dict[str, _TimelineTrackTarget] = {}
        self._track_key_namespace = track_key_namespace
        self._filmstrip_sources: dict[str, _TimelineFilmstripSource] = {}
        self._filmstrip_plans: dict[str, _TimelineFilmstripPlan] = {}
        self._waveform_sources: dict[
            str, tuple[_TimelineWaveformSource, ...]
        ] = {}
        self._waveform_plans: dict[str, _TimelineWaveformPlan] = {}
        self._snapshot = self._build_snapshot(
            view_model,
            clip_key_registry=clip_key_registry,
            cue_key_registry=cue_key_registry,
        )
        self._tick_horizon: tuple[Fraction, Fraction, Fraction, Fraction] | None = None

    @property
    def snapshot(self) -> _TimelineRenderSnapshot:
        return self._snapshot

    @property
    def track_height(self) -> int:
        """Baseline lane height a newly created secondary Media lane shows."""

        return self._track_height

    def _with_playhead(self, playhead: Time) -> _TimelineRenderProjection:
        resolved_playhead = _validate_playhead(playhead)
        if resolved_playhead == self._playhead:
            return self

        projection = object.__new__(type(self))
        projection._pixels_per_second = self._pixels_per_second
        projection._track_height = self._track_height
        projection._edit_rate = self._edit_rate
        projection._duration = self._duration
        projection._markers = self._markers
        projection._playhead = resolved_playhead
        projection._clip_ids_by_visual_key = dict(self._clip_ids_by_visual_key)
        projection._visual_keys_by_clip_id = dict(self._visual_keys_by_clip_id)
        projection._caption_cue_keys_by_id = dict(self._caption_cue_keys_by_id)
        projection._caption_cue_targets_by_visual_key = dict(
            self._caption_cue_targets_by_visual_key
        )
        projection._cue_key_registry = self._cue_key_registry
        projection._member_track_locked_by_visual_key = dict(
            self._member_track_locked_by_visual_key
        )
        projection._member_track_id_by_visual_key = dict(
            self._member_track_id_by_visual_key
        )
        projection._audio_element_id_by_level_key = dict(
            self._audio_element_id_by_level_key
        )
        projection._track_targets_by_visual_key = dict(
            self._track_targets_by_visual_key
        )
        projection._track_key_namespace = self._track_key_namespace
        projection._tick_horizon = self._tick_horizon
        projection._filmstrip_sources = dict(self._filmstrip_sources)
        projection._filmstrip_plans = dict(self._filmstrip_plans)
        projection._waveform_sources = dict(self._waveform_sources)
        projection._waveform_plans = dict(self._waveform_plans)
        projection._snapshot = replace(
            self._snapshot,
            playhead=_build_playhead_visual(
                resolved_playhead,
                duration=self._duration,
                pixels_per_second=self._pixels_per_second,
                content_height=self._snapshot.content_height,
                ruler_height=self._snapshot.ruler.geometry.height,
            ),
        )
        return projection

    def _with_resource_visuals(
        self,
        resource_visuals: tuple[_TimelineResourceVisual, ...],
    ) -> _TimelineRenderProjection:
        if not isinstance(resource_visuals, tuple):
            raise TypeError("resource_visuals must be a tuple")
        expected_keys = tuple(
            visual.visual_key for visual in self._snapshot.resource_visuals
        )
        actual_keys = tuple(visual.visual_key for visual in resource_visuals)
        if actual_keys != expected_keys:
            raise ValueError(
                "resource_visuals must preserve the current Clip visual scope"
            )
        projection = object.__new__(type(self))
        projection._pixels_per_second = self._pixels_per_second
        projection._track_height = self._track_height
        projection._edit_rate = self._edit_rate
        projection._duration = self._duration
        projection._markers = self._markers
        projection._playhead = self._playhead
        projection._clip_ids_by_visual_key = dict(self._clip_ids_by_visual_key)
        projection._visual_keys_by_clip_id = dict(self._visual_keys_by_clip_id)
        projection._caption_cue_keys_by_id = dict(self._caption_cue_keys_by_id)
        projection._caption_cue_targets_by_visual_key = dict(
            self._caption_cue_targets_by_visual_key
        )
        projection._cue_key_registry = self._cue_key_registry
        projection._member_track_locked_by_visual_key = dict(
            self._member_track_locked_by_visual_key
        )
        projection._member_track_id_by_visual_key = dict(
            self._member_track_id_by_visual_key
        )
        projection._audio_element_id_by_level_key = dict(
            self._audio_element_id_by_level_key
        )
        projection._track_targets_by_visual_key = dict(
            self._track_targets_by_visual_key
        )
        projection._track_key_namespace = self._track_key_namespace
        projection._tick_horizon = self._tick_horizon
        projection._filmstrip_sources = dict(self._filmstrip_sources)
        projection._filmstrip_plans = dict(self._filmstrip_plans)
        projection._waveform_sources = dict(self._waveform_sources)
        projection._waveform_plans = dict(self._waveform_plans)
        projection._snapshot = replace(
            self._snapshot,
            resource_visuals=resource_visuals,
        )
        return projection

    def _with_viewport(
        self,
        payload: _TimelineViewportPayload,
    ) -> _TimelineRenderProjection:
        """Project ruler density for one accepted viewport."""

        if not isinstance(payload, _TimelineViewportPayload):
            raise TypeError("payload must be a _TimelineViewportPayload")
        visible_start = max(
            Fraction(0),
            payload.visible_time_range.start.to_fraction(),
        )
        visible_end = max(
            visible_start + self._edit_rate.frame_duration.to_fraction(),
            payload.visible_time_range.end.to_fraction(),
        )
        content_scene_width = (
            payload.logical_width
            - Fraction(TIMELINE_GUTTER_WIDTH)
            - 2 * payload.framing_inset_x
        ) / payload.horizontal_scale
        if content_scene_width <= 0:
            content_scene_width = Fraction(1)
        content_end_scene_x = payload.offset_x + content_scene_width
        # The right inset is presentation-only; only the render horizon grows.
        presentation_scene_width = content_scene_width + (
            payload.framing_inset_x / payload.horizontal_scale
        )
        presentation_end_scene_x = (
            payload.offset_x + presentation_scene_width
        )
        visible_end = max(
            visible_end,
            content_end_scene_x / self._pixels_per_second,
        )
        base_ruler_width = self._snapshot.content_width + Fraction(
            TIMELINE_GUTTER_WIDTH
        )
        ruler_width = max(
            base_ruler_width,
            Fraction(TIMELINE_GUTTER_WIDTH) + presentation_end_scene_x,
        )
        tick_horizon_end = max(
            visible_end,
            (ruler_width - Fraction(TIMELINE_GUTTER_WIDTH))
            / self._pixels_per_second,
        )
        # A smooth pan only slides the visible window inside the existing
        # ruler horizon. Reusing that horizon keeps the whole tick set (and its
        # QML conversion) stable across the pan; the horizon is rebuilt when a
        # pan reveals content left of it or when the ruler was density-capped.
        ruler_height = self._snapshot.ruler.geometry.height
        cached_horizon = self._tick_horizon
        reuse_ticks = (
            cached_horizon is not None
            and cached_horizon[2] == payload.horizontal_scale
            and cached_horizon[3] == ruler_height
            and len(self._snapshot.ticks) < _RULER_MAX_TICK_COUNT
            and visible_start >= cached_horizon[0]
            and tick_horizon_end <= cached_horizon[1]
        )
        if reuse_ticks:
            ticks = self._snapshot.ticks
            tick_horizon = cached_horizon
        else:
            ticks = _build_render_ticks(
                edit_rate=self._edit_rate,
                pixels_per_second=self._pixels_per_second,
                horizontal_scale=payload.horizontal_scale,
                visible_start=visible_start,
                visible_end=tick_horizon_end,
                ruler_height=ruler_height,
            )
            tick_horizon = (
                visible_start,
                tick_horizon_end,
                payload.horizontal_scale,
                ruler_height,
            )
        tracks = tuple(
            replace(
                track,
                geometry=replace(track.geometry, width=ruler_width),
            )
            for track in self._snapshot.tracks
        )
        projection = object.__new__(type(self))
        projection._pixels_per_second = self._pixels_per_second
        projection._track_height = self._track_height
        projection._edit_rate = self._edit_rate
        projection._duration = self._duration
        projection._markers = self._markers
        projection._playhead = self._playhead
        projection._clip_ids_by_visual_key = dict(self._clip_ids_by_visual_key)
        projection._visual_keys_by_clip_id = dict(self._visual_keys_by_clip_id)
        projection._caption_cue_keys_by_id = dict(self._caption_cue_keys_by_id)
        projection._caption_cue_targets_by_visual_key = dict(
            self._caption_cue_targets_by_visual_key
        )
        projection._cue_key_registry = self._cue_key_registry
        projection._member_track_locked_by_visual_key = dict(
            self._member_track_locked_by_visual_key
        )
        projection._member_track_id_by_visual_key = dict(
            self._member_track_id_by_visual_key
        )
        projection._audio_element_id_by_level_key = dict(
            self._audio_element_id_by_level_key
        )
        projection._track_targets_by_visual_key = dict(
            self._track_targets_by_visual_key
        )
        projection._track_key_namespace = self._track_key_namespace
        projection._tick_horizon = tick_horizon
        projection._filmstrip_sources = dict(self._filmstrip_sources)
        projection._filmstrip_plans = plans = _filmstrip_plans(
            self._filmstrip_sources,
            payload,
            pixels_per_second=self._pixels_per_second,
            edit_rate=self._edit_rate,
        )
        projection._waveform_sources = dict(self._waveform_sources)
        projection._waveform_plans = waveform_plans = _waveform_plans(
            self._waveform_sources,
            payload,
            pixels_per_second=self._pixels_per_second,
            previous_plans=self._waveform_plans,
        )
        projection._snapshot = replace(
            self._snapshot,
            ruler=replace(
                self._snapshot.ruler,
                geometry=replace(
                    self._snapshot.ruler.geometry,
                    width=ruler_width,
                ),
            ),
            tracks=tracks,
            ticks=ticks,
            filmstrip_visuals=_carry_over_filmstrip_visuals(
                self._filmstrip_plans,
                self._snapshot.filmstrip_visuals,
                plans,
            ),
            waveform_visuals=_carry_over_waveform_visuals(
                self._waveform_plans,
                self._snapshot.waveform_visuals,
                waveform_plans,
            ),
        )
        return projection

    def _with_filmstrip_visuals(
        self,
        filmstrip_visuals: tuple[_TimelineFilmstripVisual, ...],
    ) -> _TimelineRenderProjection:
        if not isinstance(filmstrip_visuals, tuple):
            raise TypeError("filmstrip_visuals must be a tuple")
        expected = tuple(sorted(self._filmstrip_plans))
        actual = tuple(sorted(value.card_visual_key for value in filmstrip_visuals))
        if actual != expected:
            raise ValueError(
                "filmstrip_visuals must cover the current filmstrip plan"
            )
        for value in filmstrip_visuals:
            plan = self._filmstrip_plans[value.card_visual_key]
            expected_cells = tuple(
                (cell.local_x, cell.local_width) for cell in plan.cells
            )
            actual_cells = tuple(
                (sample.local_x, sample.local_width)
                for sample in value.samples
            )
            if actual_cells != expected_cells:
                raise ValueError(
                    "filmstrip samples must match the accepted plan geometry"
                )
        projection = object.__new__(type(self))
        projection._pixels_per_second = self._pixels_per_second
        projection._track_height = self._track_height
        projection._edit_rate = self._edit_rate
        projection._duration = self._duration
        projection._markers = self._markers
        projection._playhead = self._playhead
        projection._clip_ids_by_visual_key = dict(self._clip_ids_by_visual_key)
        projection._visual_keys_by_clip_id = dict(self._visual_keys_by_clip_id)
        projection._caption_cue_keys_by_id = dict(self._caption_cue_keys_by_id)
        projection._caption_cue_targets_by_visual_key = dict(
            self._caption_cue_targets_by_visual_key
        )
        projection._cue_key_registry = self._cue_key_registry
        projection._member_track_locked_by_visual_key = dict(
            self._member_track_locked_by_visual_key
        )
        projection._member_track_id_by_visual_key = dict(
            self._member_track_id_by_visual_key
        )
        projection._audio_element_id_by_level_key = dict(
            self._audio_element_id_by_level_key
        )
        projection._track_targets_by_visual_key = dict(
            self._track_targets_by_visual_key
        )
        projection._track_key_namespace = self._track_key_namespace
        projection._tick_horizon = self._tick_horizon
        projection._filmstrip_sources = dict(self._filmstrip_sources)
        projection._filmstrip_plans = dict(self._filmstrip_plans)
        projection._waveform_sources = dict(self._waveform_sources)
        projection._waveform_plans = dict(self._waveform_plans)
        projection._snapshot = replace(
            self._snapshot,
            filmstrip_visuals=filmstrip_visuals,
        )
        return projection

    def _with_waveform_visuals(
        self,
        waveform_visuals: tuple[_TimelineWaveformVisual, ...],
    ) -> _TimelineRenderProjection:
        if not isinstance(waveform_visuals, tuple):
            raise TypeError("waveform_visuals must be a tuple")
        expected = tuple(sorted(self._waveform_plans))
        actual = tuple(
            sorted(value.card_visual_key for value in waveform_visuals)
        )
        if actual != expected:
            raise ValueError(
                "waveform_visuals must cover the current waveform plan"
            )
        for value in waveform_visuals:
            plan = self._waveform_plans[value.card_visual_key]
            expected_cells = tuple(
                (lane.lane_index, cell.local_x, cell.local_width)
                for lane in plan.lanes
                for cell in lane.cells
            )
            actual_cells = tuple(
                (sample.lane_index, sample.local_x, sample.local_width)
                for sample in value.samples
            )
            if actual_cells != expected_cells:
                raise ValueError(
                    "waveform samples must match the accepted plan geometry"
                )
            if value.lane_count != plan.lane_count:
                raise ValueError(
                    "waveform lane_count must match the accepted plan"
                )
        projection = object.__new__(type(self))
        projection._pixels_per_second = self._pixels_per_second
        projection._track_height = self._track_height
        projection._edit_rate = self._edit_rate
        projection._duration = self._duration
        projection._markers = self._markers
        projection._playhead = self._playhead
        projection._clip_ids_by_visual_key = dict(self._clip_ids_by_visual_key)
        projection._visual_keys_by_clip_id = dict(self._visual_keys_by_clip_id)
        projection._caption_cue_keys_by_id = dict(self._caption_cue_keys_by_id)
        projection._caption_cue_targets_by_visual_key = dict(
            self._caption_cue_targets_by_visual_key
        )
        projection._cue_key_registry = self._cue_key_registry
        projection._member_track_locked_by_visual_key = dict(
            self._member_track_locked_by_visual_key
        )
        projection._member_track_id_by_visual_key = dict(
            self._member_track_id_by_visual_key
        )
        projection._audio_element_id_by_level_key = dict(
            self._audio_element_id_by_level_key
        )
        projection._track_targets_by_visual_key = dict(
            self._track_targets_by_visual_key
        )
        projection._track_key_namespace = self._track_key_namespace
        projection._tick_horizon = self._tick_horizon
        projection._filmstrip_sources = dict(self._filmstrip_sources)
        projection._filmstrip_plans = dict(self._filmstrip_plans)
        projection._waveform_sources = dict(self._waveform_sources)
        projection._waveform_plans = dict(self._waveform_plans)
        projection._snapshot = replace(
            self._snapshot,
            waveform_visuals=waveform_visuals,
        )
        return projection

    def _build_caption_cues(
        self,
        view_model: TimelineViewModel,
        *,
        cue_key_registry: _TimelineClipKeyRegistry | None,
        track_visual_keys: dict[int, str],
    ) -> tuple[_TimelineRenderCaptionCue, ...]:
        """Project every Caption Track cue into one leaf-safe rectangle.

        Cues are not Clips: they carry their own identity, text and exact range,
        and the owning Track's lock decides editability. The projection keeps
        the opaque key -> ``(track_id, cue_id)`` resolver private so the adapter
        can turn a hit back into an exact edit target without exposing a Core
        identity to QML.
        """

        cues: list[_TimelineRenderCaptionCue] = []
        for index, cue in enumerate(view_model.caption_cues):
            if cue.id in self._caption_cue_keys_by_id:
                raise ValueError(
                    f"Timeline caption cue id is not unique: {cue.id}"
                )
            visual_key = (
                f"cue-{index:08d}"
                if cue_key_registry is None
                else cue_key_registry.key_for(cue.id)
            )
            track_visual_key = track_visual_keys.get(cue.track_index)
            if track_visual_key is None:
                continue
            self._caption_cue_keys_by_id[cue.id] = visual_key
            self._caption_cue_targets_by_visual_key[visual_key] = (
                _TimelineCaptionCueTarget(
                    visual_key=visual_key,
                    track_id=cue.track_id,
                    track_visual_key=track_visual_key,
                    cue_id=cue.id,
                    start=cue.start,
                    duration=cue.duration,
                    locked=cue.locked,
                )
            )
            cues.append(
                _TimelineRenderCaptionCue(
                    visual_key=visual_key,
                    track_visual_key=track_visual_key,
                    label=_render_label(
                        cue.label,
                        fallback="Caption",
                        forbidden=(cue.id,),
                    ),
                    start=cue.start,
                    duration=cue.duration,
                    geometry=_PixelGeometry(
                        x=cue.x,
                        y=cue.y,
                        width=cue.width,
                        height=Fraction(cue.height),
                    ),
                    locked=cue.locked,
                    theme_token=_CAPTION_CUE_THEME_TOKEN,
                    z_order=_CAPTION_CUE_Z_ORDER,
                )
            )
        for index, graphic in enumerate((*view_model.graphics_objects, *view_model.overlay_objects)):
            if graphic.id in self._caption_cue_keys_by_id:
                raise ValueError(
                    f"Timeline graphics object id is not unique: {graphic.id}"
                )
            visual_key = (
                f"graphics-{index:08d}"
                if cue_key_registry is None
                else cue_key_registry.key_for(graphic.id)
            )
            track_visual_key = track_visual_keys.get(graphic.track_index)
            if track_visual_key is None:
                continue
            self._caption_cue_keys_by_id[graphic.id] = visual_key
            self._caption_cue_targets_by_visual_key[visual_key] = (
                _TimelineCaptionCueTarget(
                    visual_key=visual_key,
                    track_id=graphic.track_id,
                    track_visual_key=track_visual_key,
                    cue_id=graphic.id,
                    start=graphic.start,
                    duration=graphic.duration,
                    locked=graphic.locked,
                    kind=(graphic.kind if graphic.kind in ("clip_effect", "transition")
                          else _GRAPHICS_OBJECT_KIND),
                )
            )
            cues.append(
                _TimelineRenderCaptionCue(
                    visual_key=visual_key,
                    track_visual_key=track_visual_key,
                    label=_render_label(
                        graphic.label,
                        fallback="Graphics",
                        forbidden=(graphic.id,),
                    ),
                    start=graphic.start,
                    duration=graphic.duration,
                    geometry=_PixelGeometry(
                        x=graphic.x,
                        y=graphic.y,
                        width=graphic.width,
                        height=Fraction(graphic.height),
                    ),
                    locked=graphic.locked,
                    theme_token=(
                        "brand_blue" if graphic.kind == "clip_effect"
                        else "brand_magenta" if graphic.kind == "transition"
                        else _GRAPHICS_OBJECT_THEME_TOKEN
                    ),
                    z_order=_CAPTION_CUE_Z_ORDER,
                    kind=(graphic.kind if graphic.kind in ("clip_effect", "transition")
                          else _GRAPHICS_OBJECT_KIND),
                )
            )
        return tuple(cues)

    def _resolve_caption_cue_target(
        self,
        visual_key: str,
    ) -> _TimelineCaptionCueTarget:
        if not isinstance(visual_key, str):
            raise TypeError("visual_key must be a string")
        try:
            return self._caption_cue_targets_by_visual_key[visual_key]
        except KeyError as error:
            raise KeyError(
                f"Unknown Timeline caption cue visual key: {visual_key}"
            ) from error

    def _resolve_caption_cue_visual_key(self, cue_id: EntityId) -> str:
        if not isinstance(cue_id, str):
            raise TypeError("cue_id must be a string")
        try:
            return self._caption_cue_keys_by_id[cue_id]
        except KeyError as error:
            raise KeyError(
                f"Unknown Timeline caption cue id: {cue_id}"
            ) from error

    def _resolve_clip_id(self, visual_key: str) -> EntityId:
        if not isinstance(visual_key, str):
            raise TypeError("visual_key must be a string")
        try:
            return self._clip_ids_by_visual_key[visual_key]
        except KeyError as error:
            raise KeyError(f"Unknown Timeline visual key: {visual_key}") from error

    def _resolve_visual_key(self, clip_id: EntityId) -> str:
        if not isinstance(clip_id, str):
            raise TypeError("clip_id must be a string")
        try:
            return self._visual_keys_by_clip_id[clip_id]
        except KeyError as error:
            raise KeyError(f"Unknown Timeline clip id: {clip_id}") from error

    def _member_track_locked(self, visual_key: str) -> bool:
        """Return the owning Track lock for one opaque member visual key."""

        if not isinstance(visual_key, str):
            raise TypeError("visual_key must be a string")
        return bool(self._member_track_locked_by_visual_key.get(visual_key, False))

    def _resolve_audio_level_element(self, level_key: str) -> EntityId:
        """Return the Audio Element identity of one volume-line key.

        Private sibling of the leaf-safe line: a consumer that turns a user
        gesture into an edit needs the Core identity, while the render snapshot
        never carries it.
        """

        if not isinstance(level_key, str):
            raise TypeError("level_key must be a string")
        try:
            return self._audio_element_id_by_level_key[level_key]
        except KeyError as error:
            raise KeyError(
                f"Unknown Timeline audio level key: {level_key}"
            ) from error

    def _member_track_id(self, visual_key: str) -> str | None:
        """Return the opaque owning Track id for one member visual key.

        Private sibling of ``_track_targets_by_visual_key``: it lets a
        consumer resolve an existing Clip's real Track without putting opaque
        ids into the leaf-safe render snapshot.
        """

        if not isinstance(visual_key, str):
            raise TypeError("visual_key must be a string")
        return self._member_track_id_by_visual_key.get(visual_key)

    def _resolve_track_target(self, visual_key: str) -> _TimelineTrackTarget:
        if not isinstance(visual_key, str):
            raise TypeError("visual_key must be a string")
        try:
            return self._track_targets_by_visual_key[visual_key]
        except KeyError as error:
            raise KeyError(
                f"Unknown Timeline track visual key: {visual_key}"
            ) from error

    def _time_for_content_x(self, x: Fraction) -> Time:
        return pixel_x_to_time(
            x,
            pixels_per_second=self._pixels_per_second,
            edit_rate=self._edit_rate,
        )

    def _build_snapshot(
        self,
        view_model: TimelineViewModel,
        *,
        clip_key_registry: _TimelineClipKeyRegistry | None = None,
        cue_key_registry: _TimelineClipKeyRegistry | None = None,
    ) -> _TimelineRenderSnapshot:
        content_width = Fraction(view_model.content_width)
        marker_visuals = tuple(
            _TimelineRenderMarker(
                marker_id=marker.id,
                label=_render_label(
                    marker.name,
                    fallback=_system_fallback_label("Marker"),
                    forbidden=(marker.id,),
                ),
                time=marker.time,
                content_x=(
                    marker.time.to_fraction()
                    * view_model.pixels_per_second
                ),
                color_token=_MARKER_COLOR_THEME_TOKENS[marker.color],
            )
            for marker in self._markers
        )
        if marker_visuals:
            content_width = max(
                content_width,
                max(marker.content_x for marker in marker_visuals),
            )

        solo_active = any(
            track.kind is TrackKind.MEDIA and track.soloed
            for track in view_model.tracks
        )
        visible_track_views: list[tuple[TrackView, Fraction, int]] = [
            (track, track.y, index)
            for index, track in enumerate(view_model.tracks)
        ]
        if visible_track_views:
            last_track = visible_track_views[-1][0]
            content_height = last_track.y + Fraction(last_track.height)
        else:
            content_height = Fraction(view_model.ruler_height)
        full_width = content_width + TIMELINE_GUTTER_WIDTH

        ruler = _TimelineRenderRuler(
            geometry=_PixelGeometry(
                Fraction(0),
                Fraction(0),
                full_width,
                Fraction(view_model.ruler_height),
            ),
            label=_render_label(
                view_model.timeline_name,
                fallback="Timeline",
                forbidden=(view_model.timeline_id,),
            ),
            visual_kind="ruler",
            theme_token="timeline_ruler",
            visual_key="ruler-00000000",
            z_order=_GRID_Z_ORDER,
        )

        # Reorder siblings are the movable lanes of one presentation group: the
        # main Media Track's display position is derived from its identity, so it
        # never becomes a reorder neighbour. Ordinals stay Core indices, never
        # display positions.
        lane_siblings: dict[str, list[TrackView]] = {}
        for track in view_model.tracks:
            if track.id == view_model.main_media_track_id:
                continue
            lane_siblings.setdefault(track.lane_group, []).append(track)

        tracks: list[_TimelineRenderTrack] = []
        track_visual_keys: dict[int, str] = {}
        for track, track_y, order in visible_track_views:
            siblings = lane_siblings.get(track.lane_group, [])
            visible_ordinal = (
                siblings.index(track) if track in siblings else None
            )
            move_up_ordinal = (
                None
                if visible_ordinal is None or visible_ordinal == 0
                else siblings[visible_ordinal - 1].persistent_index
            )
            move_down_ordinal = (
                None
                if visible_ordinal is None
                or visible_ordinal + 1 == len(siblings)
                else siblings[visible_ordinal + 1].persistent_index
            )
            visual_key = (
                f"track-{track.persistent_index:08d}"
                if self._track_key_namespace is None
                else (
                    f"track-{self._track_key_namespace}"
                    f"-{track.persistent_index:08d}"
                )
            )
            track_visual_keys[track.index] = visual_key
            self._track_targets_by_visual_key[visual_key] = (
                _TimelineTrackTarget(
                    track_id=track.id,
                    name=track.name,
                    move_up_ordinal=move_up_ordinal,
                    move_down_ordinal=move_down_ordinal,
                    locked=track.locked,
                    sync_locked=track.sync_locked,
                    muted=track.muted,
                    soloed=track.soloed,
                )
            )
            tracks.append(
                _TimelineRenderTrack(
                    geometry=_PixelGeometry(
                        Fraction(0),
                        track_y,
                        full_width,
                        Fraction(track.height),
                    ),
                    label=_render_label(
                        track.name,
                        fallback=(
                            f"{track.kind.value.title()} track "
                            f"{track.index + 1}"
                        ),
                        forbidden=(track.id,),
                    ),
                    track_kind=track.kind.value,
                    track_index=track.index,
                    visual_kind=f"{track.kind.value}_track",
                    theme_token=(
                        "surface"
                        if order % 2 == 0
                        else "elevated_surface"
                    ),
                    visual_key=visual_key,
                    z_order=_GRID_Z_ORDER,
                    can_move_up=move_up_ordinal is not None,
                    can_move_down=move_down_ordinal is not None,
                    locked=track.locked,
                    sync_locked=track.sync_locked,
                    muted=track.muted,
                    soloed=track.soloed,
                    audio_solo_filtered=(
                        track.kind is TrackKind.MEDIA
                        and solo_active
                        and not track.soloed
                    ),
                    is_main_track=(
                        track.id == view_model.main_media_track_id
                    ),
                    lane_group=track.lane_group,
                )
            )

        caption_cues = self._build_caption_cues(
            view_model,
            cue_key_registry=cue_key_registry,
            track_visual_keys=track_visual_keys,
        )

        ticks = _build_render_ticks(
            edit_rate=view_model.edit_rate,
            pixels_per_second=view_model.pixels_per_second,
            horizontal_scale=Fraction(1),
            visible_start=Fraction(0),
            visible_end=max(
                view_model.duration.to_fraction(),
                view_model.edit_rate.frame_duration.to_fraction(),
            ),
            ruler_height=Fraction(view_model.ruler_height),
        )

        visual_key_by_clip_id = {
            clip.id: (
                f"clip-{index:08d}"
                if clip_key_registry is None
                else clip_key_registry.key_for(clip.id)
            )
            for index, clip in enumerate(view_model.clips)
        }
        clip_view_by_id = {clip.id: clip for clip in view_model.clips}
        clips: list[_TimelineRenderClip] = []
        for index, clip in enumerate(view_model.clips):
            visual_key = visual_key_by_clip_id[clip.id]
            if clip.id in self._visual_keys_by_clip_id:
                raise ValueError(f"Timeline clip id is not unique: {clip.id}")
            self._clip_ids_by_visual_key[visual_key] = clip.id
            self._visual_keys_by_clip_id[clip.id] = visual_key
            self._member_track_locked_by_visual_key[visual_key] = (
                view_model.tracks[clip.track_index].locked
            )
            self._member_track_id_by_visual_key[visual_key] = (
                view_model.tracks[clip.track_index].id
            )

            visual_kind = _clip_visual_kind(clip)
            clips.append(
                _TimelineRenderClip(
                    geometry=_PixelGeometry(
                        Fraction(clip.x),
                        Fraction(clip.y),
                        Fraction(clip.width),
                        Fraction(clip.height),
                    ),
                    label=_render_label(
                        clip.label,
                        fallback=f"{_clip_label_kind(visual_kind)} {index + 1}",
                        forbidden=(clip.id,),
                    ),
                    visual_kind=visual_kind,
                    theme_token=_clip_theme_token(visual_kind),
                    visual_key=visual_key,
                    z_order=_CLIP_Z_ORDER,
                    muted=clip.muted,
                    has_audio=clip.has_audio,
                )
            )

        cards: list[_TimelineRenderCard] = []
        for clip in clips:
            level_lines, level_element_ids = _card_audio_levels(
                clip_view_by_id.get(
                    self._clip_ids_by_visual_key[clip.visual_key]
                ),
                card_height=clip.geometry.height,
                card_visual_key=clip.visual_key,
            )
            self._audio_element_id_by_level_key.update(level_element_ids)
            cards.append(
                _TimelineRenderCard(
                    geometry=clip.geometry,
                    label=clip.label,
                    theme_token=clip.theme_token,
                    visual_key=clip.visual_key,
                    role=(
                        "audio"
                        if clip.visual_kind == "audio_clip"
                        else "video"
                    ),
                    z_order=clip.z_order,
                    muted=clip.muted,
                    has_audio=clip.has_audio,
                    audio_levels=level_lines,
                )
            )

        resource_visuals = tuple(
            _make_timeline_resource_visual(
                clip.visual_key,
                token="pending",
                status_text=_system_fallback_label("Checking media"),
            )
            for clip in clips
        )

        rendered_by_visual_key = {clip.visual_key: clip for clip in clips}
        for card in cards:
            rendered = rendered_by_visual_key.get(card.visual_key)
            if rendered is None or rendered.visual_kind != "video_clip":
                continue
            clip_id = self._clip_ids_by_visual_key[card.visual_key]
            clip_view = clip_view_by_id.get(clip_id)
            if clip_view is None or clip_view.asset_id is None:
                continue
            if clip_view.stream_id is None or clip_view.source_start is None:
                continue
            if clip_view.duration <= Time.zero() or card.geometry.width <= 0:
                continue
            self._filmstrip_sources[card.visual_key] = _TimelineFilmstripSource(
                card_visual_key=card.visual_key,
                primary_clip_id=clip_id,
                asset_id=clip_view.asset_id,
                stream_id=clip_view.stream_id,
                timeline_start=clip_view.start,
                source_start=clip_view.source_start,
                duration=clip_view.duration,
                card_x=card.geometry.x,
                card_width=card.geometry.width,
                card_y=card.geometry.y,
                card_height=card.geometry.height,
                element_id=_composite_element_id(
                    clip_view,
                    "video",
                    clip_view.asset_id,
                    clip_view.stream_id,
                ),
            )

        for card in cards:
            # Every Audio Element of the card is one independent lane, in the
            # stable Clip.elements order. The lanes stay inside one card and
            # never become independent hit/selection owners.
            lanes: list[_TimelineWaveformSource] = []
            primary_clip_id = self._clip_ids_by_visual_key.get(card.visual_key)
            primary_view = clip_view_by_id.get(primary_clip_id)
            if primary_view is not None and primary_view.elements:
                if card.geometry.width > 0:
                    lane_index = 0
                    for element in _audio_lane_elements(primary_view):
                        lanes.append(
                            _TimelineWaveformSource(
                                card_visual_key=card.visual_key,
                                audio_clip_id=primary_clip_id,
                                asset_id=element.asset_id,
                                stream_id=element.stream_id,
                                linked=primary_view.has_video,
                                timeline_start=(
                                    primary_view.start + element.local_start
                                ),
                                source_start=element.source_start,
                                duration=element.local_duration,
                                card_x=card.geometry.x,
                                card_width=card.geometry.width,
                                card_y=card.geometry.y,
                                card_height=card.geometry.height,
                                element_id=element.id,
                                lane_index=lane_index,
                            )
                        )
                        lane_index += 1
            if lanes:
                self._waveform_sources[card.visual_key] = tuple(lanes)

        return _TimelineRenderSnapshot(
            content_width=content_width,
            content_height=content_height,
            playhead=_build_playhead_visual(
                self._playhead,
                duration=view_model.duration,
                pixels_per_second=view_model.pixels_per_second,
                content_height=content_height,
                ruler_height=Fraction(view_model.ruler_height),
            ),
            ruler=ruler,
            tracks=tuple(tracks),
            ticks=ticks,
            clips=tuple(clips),
            cards=tuple(cards),
            resource_visuals=resource_visuals,
            markers=marker_visuals,
            caption_cues=caption_cues,
            new_track_band=(
                None
                if view_model.new_track_band is None
                else _PixelGeometry(
                    Fraction(0),
                    view_model.new_track_band.y,
                    full_width,
                    Fraction(view_model.new_track_band.height),
                )
            ),
        )
class _TimelineRenderProjectionOwner:
    """Own one private Timeline projection and its acceptance envelope."""

    __slots__ = (
        "_active",
        "_caption_selection",
        "_clip_key_registry",
        "_cue_key_registry",
        "_envelope",
        "_projection",
        "_render_generation",
        "_renderer_epoch",
        "_selection_identity",
        "_viewport_payload",
        "_viewport_revision",
        "_runtime_generation",
        "_runtime_id",
        "_session_id",
        "_tab_id",
    )

    def __init__(
        self,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
    ) -> None:
        _identity(tab_id, "tab_id")
        _identity(session_id, "session_id")
        _identity(runtime_id, "runtime_id")
        _revision(runtime_generation, "runtime_generation")
        self._tab_id = tab_id
        self._session_id = session_id
        self._runtime_id = runtime_id
        self._runtime_generation = runtime_generation
        self._projection: _TimelineRenderProjection | None = None
        self._envelope: _TimelineRenderEnvelope | None = None
        self._renderer_epoch = 1
        self._render_generation = 0
        self._selection_identity: tuple[tuple[str, ...], str | None] | None = None
        self._viewport_payload = _default_viewport_payload()
        self._viewport_revision = 0
        self._active = True
        self._clip_key_registry = _TimelineClipKeyRegistry()
        self._cue_key_registry = _TimelineClipKeyRegistry("cue")
        self._caption_selection: str | None = None

    @property
    def caption_selection(self) -> str | None:
        """Return the accepted selected caption cue visual key, if any."""

        return self._caption_selection

    @property
    def projection(self) -> _TimelineRenderProjection | None:
        return self._projection

    @property
    def envelope(self) -> _TimelineRenderEnvelope | None:
        return self._envelope

    @property
    def renderer_epoch(self) -> int:
        return self._renderer_epoch

    @property
    def render_generation(self) -> int:
        return self._render_generation

    @property
    def viewport_payload(self) -> _TimelineViewportPayload:
        return self._viewport_payload

    @property
    def viewport_revision(self) -> int:
        return self._viewport_revision

    def publish_view_model(
        self,
        view_model: TimelineViewModel,
        *,
        markers: tuple[SequenceMarker, ...] = (),
        playhead: Time | None = None,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        tab_revision: int,
        session_revision: int,
        project_revision: int,
        runtime_revision: int,
        selection_correlation: str,
        selected_clip_ids: tuple[str, ...],
        primary_clip_id: str | None,
        expected_renderer_epoch: int,
        expected_render_generation: int,
        caption_cue_id: str | None = None,
    ) -> _TimelineRenderEnvelope | None:
        if not isinstance(view_model, TimelineViewModel):
            raise TypeError("view_model must be a TimelineViewModel")
        try:
            resolved_playhead = _requested_playhead(playhead, self._projection)
        except ValueError:
            return None
        projection = _TimelineRenderProjection(
            view_model,
            markers=tuple(markers),
            playhead=resolved_playhead,
            track_key_namespace=uuid4().hex,
            clip_key_registry=self._clip_key_registry,
            cue_key_registry=self._cue_key_registry,
        )
        projection = projection._with_viewport(self._viewport_payload)
        projection = self._inherit_filmstrip_visuals(projection)
        projection = self._inherit_waveform_visuals(projection)
        return self._publish(
            projection=projection,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            tab_revision=tab_revision,
            session_revision=session_revision,
            project_revision=project_revision,
            runtime_revision=runtime_revision,
            selection_correlation=selection_correlation,
            selected_clip_ids=selected_clip_ids,
            primary_clip_id=primary_clip_id,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
            caption_cue_id=caption_cue_id,
            update_caption_selection=True,
        )

    def _inherit_filmstrip_visuals(
        self,
        projection: _TimelineRenderProjection,
    ) -> _TimelineRenderProjection:
        """Keep accepted filmstrip pixels across a plan-preserving republish.

        Reuse is decided per sample identity - the card's Clip/Asset/Stream
        and sample pixel size plus the exact Timeline time resolved through
        that Clip's source mapping - so an unrelated edit (selection, another
        Clip moving) leaves untouched Clips' samples, tokens and delegates
        intact. Cards or cells whose identity changed fall back to honest
        pending placeholders and are re-sampled normally.
        """

        previous = self._envelope
        previous_projection = self._projection
        if previous is None or previous_projection is None:
            return projection
        visuals = _carry_over_filmstrip_visuals(
            previous_projection._filmstrip_plans,
            previous.snapshot.filmstrip_visuals,
            projection._filmstrip_plans,
        )
        try:
            return projection._with_filmstrip_visuals(visuals)
        except ValueError:
            return projection

    def _inherit_waveform_visuals(
        self,
        projection: _TimelineRenderProjection,
    ) -> _TimelineRenderProjection:
        """Keep accepted peaks across a plan-preserving republish.

        Reuse is decided per sample identity - the card's audio Clip/Asset/
        Stream and the exact accepted source window - so an unrelated edit
        leaves untouched Clips' accepted peaks and delegates intact, while a
        changed mapping falls back to an honest pending placeholder.
        """

        previous = self._envelope
        previous_projection = self._projection
        if previous is None or previous_projection is None:
            return projection
        visuals = _carry_over_waveform_visuals(
            previous_projection._waveform_plans,
            previous.snapshot.waveform_visuals,
            projection._waveform_plans,
        )
        try:
            return projection._with_waveform_visuals(visuals)
        except ValueError:
            return projection

    def publish_viewport(
        self,
        payload: _TimelineViewportPayload,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        current_tab_id: str | None,
        base_viewport_revision: int,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        if not isinstance(payload, _TimelineViewportPayload):
            raise TypeError("payload must be a _TimelineViewportPayload")
        if current_tab_id is not None and not isinstance(current_tab_id, str):
            raise TypeError("current_tab_id must be a string or None")
        for identity, name in (
            (tab_id, "tab_id"),
            (session_id, "session_id"),
            (runtime_id, "runtime_id"),
        ):
            _identity(identity, name)
        _revision(runtime_generation, "runtime_generation")
        _revision(base_viewport_revision, "base_viewport_revision")
        _revision(expected_renderer_epoch, "expected_renderer_epoch")
        _revision(expected_render_generation, "expected_render_generation")
        if (
            current_tab_id != self._tab_id
            or not self._acceptance_matches(
                tab_id=tab_id,
                session_id=session_id,
                runtime_id=runtime_id,
                runtime_generation=runtime_generation,
                expected_renderer_epoch=expected_renderer_epoch,
                expected_render_generation=expected_render_generation,
            )
            or base_viewport_revision != self._viewport_revision
            or self._envelope is None
        ):
            return None
        if payload == self._viewport_payload:
            return self._envelope

        current = self._envelope
        projection = self._projection
        if projection is None:
            return None
        projection = projection._with_viewport(payload)
        return self._publish(
            projection=projection,
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            tab_revision=current.tab_revision,
            session_revision=current.session_revision,
            project_revision=current.project_revision,
            runtime_revision=current.runtime_revision,
            selection_correlation=current.selection_correlation,
            selected_clip_ids=(),
            primary_clip_id=None,
            opaque_selection=current.selection_visual,
            selection_identity=self._selection_identity,
            viewport_payload=payload,
            drag_overlay=current.drag_overlay,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def publish_drag_overlay(
        self,
        overlay: _TimelineDragOverlay,
        *,
        selection_visual: _TimelineSelectionVisual | None = None,
        selection_identity: tuple[tuple[str, ...], str | None] | None = None,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        if not isinstance(overlay, _TimelineDragOverlay):
            raise TypeError("overlay must be a _TimelineDragOverlay")
        if selection_visual is not None and not isinstance(
            selection_visual, _TimelineSelectionVisual
        ):
            raise TypeError(
                "selection_visual must be a _TimelineSelectionVisual or None"
            )
        if selection_identity is not None:
            _selection_identity(selection_identity)
        _revision(expected_renderer_epoch, "expected_renderer_epoch")
        _revision(expected_render_generation, "expected_render_generation")
        current = self._envelope
        if (
            current is None
            or not self._acceptance_matches(
                tab_id=current.tab_id,
                session_id=current.session_id,
                runtime_id=current.runtime_id,
                runtime_generation=current.runtime_generation,
                expected_renderer_epoch=expected_renderer_epoch,
                expected_render_generation=expected_render_generation,
            )
        ):
            return None
        next_selection = (
            current.selection_visual
            if selection_visual is None
            else selection_visual
        )
        next_selection_identity = (
            self._selection_identity
            if selection_identity is None
            else selection_identity
        )
        if (
            overlay == current.drag_overlay
            and next_selection is current.selection_visual
            and next_selection_identity == self._selection_identity
        ):
            return current
        return self._publish(
            projection=self._projection,
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            tab_revision=current.tab_revision,
            session_revision=current.session_revision,
            project_revision=current.project_revision,
            runtime_revision=current.runtime_revision,
            selection_correlation=current.selection_correlation,
            selected_clip_ids=(),
            primary_clip_id=None,
            opaque_selection=next_selection,
            selection_identity=next_selection_identity,
            viewport_payload=current.viewport,
            drag_overlay=overlay,
            allow_selection_identity_change=selection_identity is not None,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def publish_selection(
        self,
        *,
        playhead: Time | None = None,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        tab_revision: int,
        session_revision: int,
        project_revision: int,
        runtime_revision: int,
        selection_correlation: str,
        selected_clip_ids: tuple[str, ...],
        primary_clip_id: str | None,
        expected_renderer_epoch: int,
        expected_render_generation: int,
        caption_cue_id: str | None = None,
    ) -> _TimelineRenderEnvelope | None:
        projection = self._projection
        if projection is None:
            return None
        try:
            projection = projection._with_playhead(
                _requested_playhead(playhead, projection)
            )
        except ValueError:
            return None
        return self._publish(
            projection=projection,
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            tab_revision=tab_revision,
            session_revision=session_revision,
            project_revision=project_revision,
            runtime_revision=runtime_revision,
            selection_correlation=selection_correlation,
            selected_clip_ids=selected_clip_ids,
            primary_clip_id=primary_clip_id,
            drag_overlay=(
                self._envelope.drag_overlay
                if self._envelope is not None
                else _TimelineDragOverlay(())
            ),
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
            caption_cue_id=caption_cue_id,
            update_caption_selection=True,
        )

    def publish_resource_visuals(
        self,
        resource_visuals: tuple[_TimelineResourceVisual, ...],
        *,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        """Publish accepted Timeline resource visuals through the private gate."""

        if not isinstance(resource_visuals, tuple):
            raise TypeError("resource_visuals must be a tuple")
        current = self._envelope
        if current is None or not self._acceptance_matches(
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        ):
            return None
        if self._projection is None:
            return None
        if resource_visuals == current.snapshot.resource_visuals:
            return current
        projection = self._projection._with_resource_visuals(resource_visuals)
        return self._publish(
            projection=projection,
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            tab_revision=current.tab_revision,
            session_revision=current.session_revision,
            project_revision=current.project_revision,
            runtime_revision=current.runtime_revision,
            selection_correlation=current.selection_correlation,
            selected_clip_ids=(),
            primary_clip_id=None,
            opaque_selection=current.selection_visual,
            selection_identity=self._selection_identity,
            viewport_payload=current.viewport,
            drag_overlay=current.drag_overlay,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def publish_filmstrip(
        self,
        filmstrip_visuals: tuple[_TimelineFilmstripVisual, ...],
        *,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        """Publish accepted filmstrip samples through the private gate."""

        if not isinstance(filmstrip_visuals, tuple):
            raise TypeError("filmstrip_visuals must be a tuple")
        current = self._envelope
        if current is None or not self._acceptance_matches(
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        ):
            return None
        if self._projection is None:
            return None
        if filmstrip_visuals == current.snapshot.filmstrip_visuals:
            return current
        try:
            projection = self._projection._with_filmstrip_visuals(
                filmstrip_visuals
            )
        except ValueError:
            return None
        return self._publish(
            projection=projection,
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            tab_revision=current.tab_revision,
            session_revision=current.session_revision,
            project_revision=current.project_revision,
            runtime_revision=current.runtime_revision,
            selection_correlation=current.selection_correlation,
            selected_clip_ids=(),
            primary_clip_id=None,
            opaque_selection=current.selection_visual,
            selection_identity=self._selection_identity,
            viewport_payload=current.viewport,
            drag_overlay=current.drag_overlay,
            # Derived, rebuildable filmstrip pixels must never advance the
            # render generation: that generation freezes pointer/edit
            # correlations (for example the blade press target), so a late
            # sample must not invalidate an in-flight gesture.
            advance_generation=False,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def publish_waveform(
        self,
        waveform_visuals: tuple[_TimelineWaveformVisual, ...],
        *,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> _TimelineRenderEnvelope | None:
        """Publish accepted waveform peaks through the private gate."""

        if not isinstance(waveform_visuals, tuple):
            raise TypeError("waveform_visuals must be a tuple")
        current = self._envelope
        if current is None or not self._acceptance_matches(
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        ):
            return None
        if self._projection is None:
            return None
        if waveform_visuals == current.snapshot.waveform_visuals:
            return current
        try:
            projection = self._projection._with_waveform_visuals(
                waveform_visuals
            )
        except ValueError:
            return None
        return self._publish(
            projection=projection,
            tab_id=current.tab_id,
            session_id=current.session_id,
            runtime_id=current.runtime_id,
            runtime_generation=current.runtime_generation,
            tab_revision=current.tab_revision,
            session_revision=current.session_revision,
            project_revision=current.project_revision,
            runtime_revision=current.runtime_revision,
            selection_correlation=current.selection_correlation,
            selected_clip_ids=(),
            primary_clip_id=None,
            opaque_selection=current.selection_visual,
            selection_identity=self._selection_identity,
            viewport_payload=current.viewport,
            drag_overlay=current.drag_overlay,
            # Derived, rebuildable peaks must never advance the render
            # generation that freezes an in-flight pointer/edit gesture.
            advance_generation=False,
            expected_renderer_epoch=expected_renderer_epoch,
            expected_render_generation=expected_render_generation,
        )

    def revoke(self) -> None:
        if not self._active:
            return
        self._active = False
        self._renderer_epoch += 1
        self._render_generation += 1
        self._projection = None
        self._envelope = None
        self._selection_identity = None
        self._caption_selection = None

    def accepts(self, envelope: _TimelineRenderEnvelope) -> bool:
        return (
            self._active
            and self._envelope is envelope
            and envelope.renderer_epoch == self._renderer_epoch
            and envelope.render_generation == self._render_generation
        )

    def _publish(
        self,
        *,
        projection: _TimelineRenderProjection | None,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        tab_revision: int,
        session_revision: int,
        project_revision: int,
        runtime_revision: int,
        selection_correlation: str,
        selected_clip_ids: tuple[str, ...],
        primary_clip_id: str | None,
        opaque_selection: _TimelineSelectionVisual | None = None,
        selection_identity: tuple[tuple[str, ...], str | None] | None = None,
        viewport_payload: _TimelineViewportPayload | None = None,
        drag_overlay: _TimelineDragOverlay | None = None,
        allow_selection_identity_change: bool = False,
        advance_generation: bool = True,
        expected_renderer_epoch: int,
        expected_render_generation: int,
        caption_cue_id: str | None = None,
        update_caption_selection: bool = False,
    ) -> _TimelineRenderEnvelope | None:
        for identity, name in (
            (tab_id, "tab_id"),
            (session_id, "session_id"),
            (runtime_id, "runtime_id"),
            (selection_correlation, "selection_correlation"),
        ):
            _identity(identity, name)
        for revision, name in (
            (runtime_generation, "runtime_generation"),
            (tab_revision, "tab_revision"),
            (session_revision, "session_revision"),
            (project_revision, "project_revision"),
            (runtime_revision, "runtime_revision"),
            (expected_renderer_epoch, "expected_renderer_epoch"),
            (expected_render_generation, "expected_render_generation"),
        ):
            _revision(revision, name)

        if (
            not self._active
            or (tab_id, session_id, runtime_id, runtime_generation)
            != (
                self._tab_id,
                self._session_id,
                self._runtime_id,
                self._runtime_generation,
            )
            or expected_renderer_epoch != self._renderer_epoch
            or expected_render_generation != self._render_generation
        ):
            return None

        if projection is None:
            return None
        if opaque_selection is None:
            selection = _selection_visual(
                projection,
                selected_clip_ids=selected_clip_ids,
                primary_clip_id=primary_clip_id,
            )
            if selection is not None:
                selection_identity = (selected_clip_ids, primary_clip_id)
        else:
            selection = opaque_selection
        if selection is None:
            return None
        if selection_identity is None:
            return None

        if drag_overlay is None:
            drag_overlay = _TimelineDragOverlay(())
        elif not isinstance(drag_overlay, _TimelineDragOverlay):
            raise TypeError("drag_overlay must be a _TimelineDragOverlay")
        render_visual_keys = {
            clip.visual_key for clip in projection.snapshot.clips
        }
        if any(
            item.visual_key not in render_visual_keys
            for item in drag_overlay.clips
        ):
            return None

        current = self._envelope
        next_viewport = (
            self._viewport_payload
            if viewport_payload is None
            else viewport_payload
        )
        if not isinstance(next_viewport, _TimelineViewportPayload):
            raise TypeError("viewport_payload must be a _TimelineViewportPayload")
        next_viewport_visual = (
            current.viewport_visual
            if current is not None and next_viewport == current.viewport
            else _build_viewport_visual(next_viewport)
        )
        next_viewport_revision = self._viewport_revision + int(
            next_viewport != self._viewport_payload
        )

        if current is not None:
            for value, previous in (
                (tab_revision, current.tab_revision),
                (session_revision, current.session_revision),
                (project_revision, current.project_revision),
                (runtime_revision, current.runtime_revision),
            ):
                if value < previous:
                    return None
            if selection_correlation == current.selection_correlation:
                if (
                    not allow_selection_identity_change
                    and selection_identity != self._selection_identity
                ):
                    return None
            elif runtime_revision == current.runtime_revision:
                return None

        # The selected caption cue is session-only presentation state, so it is
        # projected from the single per-tab value the shell passes in and is
        # dropped whenever the exact cue is not rendered by this projection.
        next_caption_selection = (
            self._resolve_rendered_caption_cue(projection, caption_cue_id)
            if update_caption_selection
            else self._caption_selection
        )
        if next_caption_selection is not None and not any(
            cue.visual_key == next_caption_selection
            for cue in projection.snapshot.caption_cues
        ):
            next_caption_selection = None

        envelope = _TimelineRenderEnvelope(
            tab_id=tab_id,
            session_id=session_id,
            runtime_id=runtime_id,
            runtime_generation=runtime_generation,
            tab_revision=tab_revision,
            session_revision=session_revision,
            project_revision=project_revision,
            runtime_revision=runtime_revision,
            selection_correlation=selection_correlation,
            renderer_epoch=self._renderer_epoch,
            render_generation=self._render_generation + int(advance_generation),
            viewport_revision=next_viewport_revision,
            viewport=next_viewport,
            viewport_visual=next_viewport_visual,
            snapshot=projection.snapshot,
            selection_visual=selection,
            drag_overlay=drag_overlay,
            caption_selection=next_caption_selection,
        )
        self._projection = projection
        self._envelope = envelope
        self._render_generation = envelope.render_generation
        self._selection_identity = selection_identity
        self._viewport_payload = next_viewport
        self._viewport_revision = next_viewport_revision
        self._caption_selection = next_caption_selection
        return envelope

    @staticmethod
    def _resolve_rendered_caption_cue(
        projection: _TimelineRenderProjection,
        cue_id: str | None,
    ) -> str | None:
        if cue_id is None:
            return None
        try:
            visual_key = projection._resolve_caption_cue_visual_key(cue_id)
        except (KeyError, TypeError):
            return None
        return visual_key

    def _acceptance_matches(
        self,
        *,
        tab_id: str,
        session_id: str,
        runtime_id: str,
        runtime_generation: int,
        expected_renderer_epoch: int,
        expected_render_generation: int,
    ) -> bool:
        return (
            self._active
            and (tab_id, session_id, runtime_id, runtime_generation)
            == (
                self._tab_id,
                self._session_id,
                self._runtime_id,
                self._runtime_generation,
            )
            and expected_renderer_epoch == self._renderer_epoch
            and expected_render_generation == self._render_generation
        )


def _selection_visual(
    projection: _TimelineRenderProjection,
    *,
    selected_clip_ids: tuple[str, ...],
    primary_clip_id: str | None,
) -> _TimelineSelectionVisual | None:
    if not isinstance(selected_clip_ids, tuple):
        raise TypeError("selected_clip_ids must be a tuple")
    if any(not isinstance(clip_id, str) for clip_id in selected_clip_ids):
        raise TypeError("selected_clip_ids must contain strings")
    if len(set(selected_clip_ids)) != len(selected_clip_ids):
        raise ValueError("selected_clip_ids must not contain duplicates")
    if primary_clip_id is not None and not isinstance(primary_clip_id, str):
        raise TypeError("primary_clip_id must be a string or None")
    if primary_clip_id is not None and primary_clip_id not in selected_clip_ids:
        return None

    selected_card_keys: list[str] = []
    for clip_id in selected_clip_ids:
        try:
            visual_key = projection._resolve_visual_key(clip_id)
        except KeyError:
            return None
        if visual_key not in selected_card_keys:
            selected_card_keys.append(visual_key)

    primary_clip_key: str | None = None
    if primary_clip_id is not None:
        try:
            primary_clip_key = projection._resolve_visual_key(primary_clip_id)
        except KeyError:
            return None
        if primary_clip_key not in selected_card_keys:
            return None

    clip_visuals = tuple(
        _TimelineSelectionVisualClip(
            visual_key=card_key,
            tokens=frozenset(
                {
                    "selected",
                    *(
                        ("primary",)
                        if card_key == primary_clip_key
                        else ()
                    ),
                }
            ),
        )
        for card_key in selected_card_keys
    )
    return _TimelineSelectionVisual(clips=clip_visuals)


def _requested_playhead(
    playhead: Time | None,
    current_projection: _TimelineRenderProjection | None,
) -> Time:
    if playhead is None:
        return (
            Time.zero()
            if current_projection is None
            else current_projection._playhead
        )
    return _validate_playhead(playhead)


def _validate_playhead(playhead: Time) -> Time:
    if not isinstance(playhead, Time):
        raise TypeError("playhead must be a Time")
    if playhead < Time.zero():
        raise ValueError("playhead must not be negative")
    return playhead


def _build_playhead_visual(
    playhead: Time,
    *,
    duration: Time,
    pixels_per_second: int,
    content_height: Fraction,
    ruler_height: Fraction,
) -> _TimelineRenderPlayhead:
    temporal_token = (
        "before_eos"
        if playhead < duration
        else "at_eos"
        if playhead == duration
        else "after_eos"
    )
    x = playhead.to_fraction() * pixels_per_second
    return _TimelineRenderPlayhead(
        line_geometry=_PixelGeometry(
            x=x,
            y=Fraction(0),
            width=Fraction(2),
            height=content_height,
        ),
        handle_geometry=_PixelGeometry(
            x=x - Fraction(6),
            y=Fraction(0),
            width=Fraction(12),
            height=min(Fraction(12), max(Fraction(1), ruler_height)),
        ),
        label=_format_time_label(playhead),
        theme_token=_PLAYHEAD_THEME_TOKEN,
        temporal_token=temporal_token,
        z_order=_PLAYHEAD_Z_ORDER,
    )


def _build_render_ticks(
    *,
    edit_rate: FrameRate,
    pixels_per_second: int,
    horizontal_scale: Fraction,
    visible_start: Fraction,
    visible_end: Fraction,
    ruler_height: Fraction,
) -> tuple[_TimelineRenderTick, ...]:
    """Build a bounded, frame-aligned ruler for the current viewport."""

    if not isinstance(edit_rate, FrameRate):
        raise TypeError("edit_rate must be a FrameRate")
    if pixels_per_second <= 0 or horizontal_scale <= 0:
        raise ValueError("Timeline ruler scale must be positive")
    visible_start = max(Fraction(0), Fraction(visible_start))
    visible_end = max(visible_start, Fraction(visible_end))
    frame_rate = edit_rate._fraction()
    target_frames = Fraction(
        _RULER_TARGET_TICK_PIXELS * edit_rate.numerator,
        pixels_per_second * horizontal_scale * edit_rate.denominator,
    )
    density_target_frames = target_frames
    start_frame = visible_start * frame_rate
    end_frame = visible_end * frame_rate
    while True:
        major_frame_step = max(
            2,
            _nice_major_frame_step(frame_rate, density_target_frames),
        )
        minor_frame_step = max(1, major_frame_step // 5)
        first_minor_frame = max(
            0,
            _floor_fraction(start_frame / minor_frame_step) * minor_frame_step
            - minor_frame_step,
        )
        last_minor_frame = max(
            first_minor_frame,
            _ceil_fraction(end_frame / minor_frame_step) * minor_frame_step,
        )
        first_major_frame = max(
            0,
            _floor_fraction(start_frame / major_frame_step) * major_frame_step,
        )
        last_major_frame = max(
            first_major_frame,
            _ceil_fraction(end_frame / major_frame_step) * major_frame_step,
        )
        minor_count = (
            (last_minor_frame - first_minor_frame) // minor_frame_step + 1
        )
        major_count = (
            (last_major_frame - first_major_frame) // major_frame_step + 1
        )
        if minor_count + major_count <= _RULER_MAX_TICK_COUNT:
            break
        density_target_frames *= 2

    tick_frames = set(
        range(
            first_minor_frame,
            last_minor_frame + 1,
            minor_frame_step,
        )
    )
    tick_frames.update(
        range(
            first_major_frame,
            last_major_frame + 1,
            major_frame_step,
        )
    )
    ticks: list[_TimelineRenderTick] = []
    for frame_count in sorted(tick_frames):
        time = Time.frames(frame_count, edit_rate)
        is_major = frame_count % major_frame_step == 0
        ticks.append(
            _TimelineRenderTick(
                geometry=_PixelGeometry(
                    time.to_fraction() * pixels_per_second,
                    Fraction(0),
                    Fraction(0),
                    ruler_height,
                ),
                label=(
                    _format_ruler_time_label(
                        time,
                        edit_rate=edit_rate,
                        frame_count=frame_count,
                        show_frames=major_frame_step < frame_rate,
                    )
                    if is_major
                    else ""
                ),
                is_major=is_major,
                visual_kind="tick",
                theme_token="timeline_grid",
                visual_key=f"tick-{frame_count:08d}",
                z_order=_GRID_Z_ORDER,
            )
        )
    return tuple(ticks)


def _nice_major_frame_step(
    frame_rate: Fraction,
    target_frames: Fraction,
) -> int:
    frame_rate = Fraction(frame_rate)
    target_frames = max(Fraction(1), Fraction(target_frames))
    target_seconds = target_frames / frame_rate
    if target_seconds >= Fraction(1, 4):
        for exponent in range(0, 16):
            minute_scale = 60**exponent
            for base in _RULER_NICE_SECOND_STEPS:
                seconds = Fraction(base * minute_scale, 1)
                if seconds >= target_seconds:
                    return max(1, _round_fraction(seconds * frame_rate))

    candidates: set[int] = set()
    for exponent in range(0, 16):
        multiplier = 10**exponent
        for base in _RULER_NICE_SECOND_STEPS[:3]:
            candidates.add(base * multiplier)
    candidates.add(max(1, _round_fraction(target_frames)))
    return min(
        candidates,
        key=lambda candidate: (
            abs(Fraction(candidate) - target_frames),
            candidate,
        ),
    )


def _format_ruler_time_label(
    time: Time,
    *,
    edit_rate: FrameRate,
    frame_count: int,
    show_frames: bool,
) -> str:
    """Format an exact ruler tick without exposing Fraction internals."""

    seconds = time.to_fraction()
    whole_seconds = seconds.numerator // seconds.denominator
    show_frames = show_frames or seconds.denominator != 1
    if not show_frames:
        return _format_clock_time(whole_seconds)

    nominal_fps = max(1, _round_fraction(edit_rate._fraction()))
    frame_number = frame_count - whole_seconds * nominal_fps
    while frame_number < 0:
        whole_seconds -= 1
        frame_number += nominal_fps
    while frame_number >= nominal_fps:
        whole_seconds += 1
        frame_number -= nominal_fps
    frame_width = max(2, len(str(nominal_fps - 1)))
    return (
        f"{_format_clock_time(whole_seconds)}:"
        f"{frame_number:0{frame_width}d}"
    )


def _format_clock_time(total_seconds: int) -> str:
    hours, remainder = divmod(total_seconds, 3_600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def _round_fraction(value: Fraction) -> int:
    value = Fraction(value)
    return (value.numerator * 2 + value.denominator) // (
        2 * value.denominator
    )


def _floor_fraction(value: Fraction) -> int:
    value = Fraction(value)
    return value.numerator // value.denominator


def _ceil_fraction(value: Fraction) -> int:
    value = Fraction(value)
    return -((-value.numerator) // value.denominator)


def _selection_token_set(value: object, name: str) -> frozenset[str]:
    if not isinstance(value, frozenset):
        raise TypeError(f"{name} must be a frozenset")
    if any(type(token) is not str for token in value):
        raise TypeError(f"{name} must contain strings")
    if not value:
        raise ValueError(f"{name} must not be empty")
    unknown = value - _SELECTION_VISUAL_TOKENS
    if unknown:
        raise ValueError(f"{name} contains unsupported tokens: {sorted(unknown)}")
    return value


def _drag_overlay_geometry(value: object) -> _PixelGeometry:
    if not isinstance(value, _PixelGeometry):
        raise TypeError("drag overlay geometry must be a _PixelGeometry")
    geometry = _PixelGeometry(
        x=_fraction_scalar(value.x, "drag overlay geometry.x"),
        y=_fraction_scalar(value.y, "drag overlay geometry.y"),
        width=_fraction_scalar(value.width, "drag overlay geometry.width"),
        height=_fraction_scalar(value.height, "drag overlay geometry.height"),
    )
    if geometry.width <= 0 or geometry.height <= 0:
        raise ValueError("drag overlay geometry must have positive size")
    return geometry


def _selection_clip_tokens(value: object) -> frozenset[str]:
    tokens = _selection_token_set(value, "clip selection tokens")
    if "primary" in tokens and "selected" not in tokens:
        raise ValueError("primary requires selected")
    return tokens


def _selection_identity(
    value: object,
) -> tuple[tuple[str, ...], str | None]:
    if not isinstance(value, tuple) or len(value) != 2:
        raise TypeError("selection_identity must be a two-value tuple")
    selected_clip_ids, primary_clip_id = value
    if not isinstance(selected_clip_ids, tuple):
        raise TypeError("selection_identity clip ids must be a tuple")
    if any(type(clip_id) is not str for clip_id in selected_clip_ids):
        raise TypeError("selection_identity clip ids must contain strings")
    if len(set(selected_clip_ids)) != len(selected_clip_ids):
        raise ValueError("selection_identity clip ids must not duplicate")
    if primary_clip_id is not None and type(primary_clip_id) is not str:
        raise TypeError("selection_identity primary must be a string or None")
    if primary_clip_id is not None and primary_clip_id not in selected_clip_ids:
        raise ValueError("selection_identity primary must be selected")
    return selected_clip_ids, primary_clip_id


def _identity(value: str, name: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if not value:
        raise ValueError(f"{name} must not be empty")


def _positive_scalar(value: object, name: str) -> Fraction:
    scalar = _fraction_scalar(value, name)
    if scalar <= 0:
        raise ValueError(f"{name} must be greater than zero")
    return scalar


def _fraction_scalar(value: object, name: str) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise TypeError(f"{name} must be an integer or Fraction")
    return Fraction(value)


def _finite_scalar(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number")
    resolved = float(value)
    if resolved != resolved or resolved in (float("inf"), float("-inf")):
        raise ValueError(f"{name} must be finite")
    return resolved


def _scalar_pair(
    value: object,
    name: str,
    *,
    non_negative: bool,
) -> tuple[Fraction, Fraction]:
    if not isinstance(value, tuple) or len(value) != 2:
        raise TypeError(f"{name} must be a two-value tuple")
    pair = (
        _fraction_scalar(value[0], f"{name}[0]"),
        _fraction_scalar(value[1], f"{name}[1]"),
    )
    if non_negative and any(item < 0 for item in pair):
        raise ValueError(f"{name} must not contain negative values")
    if not non_negative and any(item <= 0 for item in pair):
        raise ValueError(f"{name} must contain positive values")
    return pair


def _default_viewport_payload() -> _TimelineViewportPayload:
    return _TimelineViewportPayload(
        horizontal_scale=Fraction(1, 1),
        offset=(Fraction(0, 1), Fraction(0, 1)),
        logical_viewport_size=(
            Fraction(TIMELINE_GUTTER_WIDTH + 1, 1),
            Fraction(1, 1),
        ),
        normalized_dpr=Fraction(1, 1),
        visible_time_range=TimeRange(Time.zero(), Time.seconds(1)),
    )


def _build_viewport_visual(
    payload: _TimelineViewportPayload,
) -> _TimelineViewportVisual:
    if not isinstance(payload, _TimelineViewportPayload):
        raise TypeError("payload must be a _TimelineViewportPayload")
    visible_width = (
        payload.logical_width
        - Fraction(TIMELINE_GUTTER_WIDTH)
        - 2 * payload.framing_inset_x
    ) / payload.horizontal_scale
    if visible_width <= 0:
        visible_width = Fraction(1)
    return _TimelineViewportVisual(
        logical_viewport_size=payload.logical_viewport_size,
        pixel_scroll_offset=(
            payload.offset_x * payload.horizontal_scale,
            payload.offset_y,
        ),
        scale_x=payload.horizontal_scale,
        dpr=payload.normalized_dpr,
        visible_scene_geometry=_PixelGeometry(
            x=payload.offset_x,
            y=payload.offset_y,
            width=visible_width,
            height=payload.logical_height,
        ),
        framing_inset_x=payload.framing_inset_x,
    )


def _revision(value: int, name: str) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be an integer")
    if value < 0:
        raise ValueError(f"{name} must not be negative")


def _clip_visual_kind(clip: ClipView) -> str:
    # The element composition decides the visual role of a composite card.
    return "video_clip" if clip.has_video else "audio_clip"


def _composite_element_id(
    clip: ClipView | None,
    kind: str,
    asset_id: object,
    stream_id: object,
):
    """Return the exact composite element ID matching kind/asset/stream."""

    if clip is None:
        return None
    for element in clip.elements:
        if (
            element.kind.value == kind
            and element.asset_id == asset_id
            and element.stream_id == stream_id
        ):
            return element.id
    return None


def _clip_theme_token(visual_kind: str) -> str:
    if visual_kind == "audio_clip":
        return "audio_clip"
    return "video_clip"


def _clip_label_kind(visual_kind: str) -> str:
    return visual_kind.removesuffix("_clip").title() + " clip"


def _filmstrip_plans(
    sources: dict[str, _TimelineFilmstripSource],
    payload: _TimelineViewportPayload,
    *,
    pixels_per_second: int,
    edit_rate: FrameRate,
) -> dict[str, _TimelineFilmstripPlan]:
    """Plan visible filmstrip cells for one accepted viewport.

    Cell positions live in content space and are anchored to each Clip start,
    so scrolling never changes a Clip's established sampling positions at the
    same zoom. Only cells intersecting the visible content window are planned.
    """

    frame_duration = edit_rate.frame_duration
    content_scene_width = (
        payload.logical_width
        - Fraction(TIMELINE_GUTTER_WIDTH)
        - 2 * payload.framing_inset_x
    ) / payload.horizontal_scale
    if content_scene_width <= 0:
        content_scene_width = Fraction(1)
    visible_start = payload.offset_x
    visible_end = visible_start + content_scene_width
    visible_top = payload.offset_y
    visible_bottom = visible_top + payload.logical_height
    sample_width = min(
        _FILMSTRIP_MAX_SAMPLE_PIXELS,
        max(
            1,
            _ceil_fraction(Fraction(_FILMSTRIP_CELL_SCREEN_PX) * payload.dpr),
        ),
    )
    plans: dict[str, _TimelineFilmstripPlan] = {}
    for card_visual_key in sorted(sources):
        source = sources[card_visual_key]
        if source.card_width <= 0 or source.duration <= Time.zero():
            continue
        if (
            source.card_y + source.card_height <= visible_top
            or source.card_y >= visible_bottom
        ):
            # Vertically hidden tracks do not spend sample work.
            continue
        sample_height = min(
            _FILMSTRIP_MAX_SAMPLE_PIXELS,
            max(1, _ceil_fraction(source.card_height * payload.dpr)),
        )
        # The sampling grid is anchored to the Asset presentation-time origin,
        # not to the Clip start. Cell *source* times therefore stay identical
        # across left trim, slip and split, so unchanged samples keep their
        # identity and cached pixels instead of being re-sampled.
        step_content_x = (
            Fraction(_FILMSTRIP_CELL_SCREEN_PX, 1) / payload.horizontal_scale
        )
        step_source = step_content_x / pixels_per_second
        source_start = source.source_start.to_fraction()
        source_end = source_start + source.duration.to_fraction()
        visible_source_start = source_start + (
            (visible_start - source.card_x) / pixels_per_second
        )
        visible_source_end = source_start + (
            (visible_end - source.card_x) / pixels_per_second
        )
        first_cell = max(
            _floor_fraction(visible_source_start / step_source),
            _floor_fraction(source_start / step_source),
        )
        last_cell = min(
            _ceil_fraction(visible_source_end / step_source),
            _ceil_fraction(source_end / step_source),
            first_cell + _FILMSTRIP_MAX_CELLS_PER_CARD,
        )
        cells: list[_TimelineFilmstripCell] = []

        def _cell_at(index: int) -> _TimelineFilmstripCell | None:
            """Build one grid cell; visibility is the caller's decision."""

            cell_source_start = step_source * index
            cell_source_end = cell_source_start + step_source
            if cell_source_end <= source_start or cell_source_start >= source_end:
                return None
            local_x = (cell_source_start - source_start) * pixels_per_second
            if local_x < 0:
                local_x = Fraction(0)
            if local_x >= source.card_width:
                return None
            local_width = min(step_content_x, source.card_width - local_x)
            center_source = cell_source_start + step_source / 2
            # The requested sample time is the cell centre snapped to the
            # nearest exact edit-rate frame, exactly like the contract's
            # "center, then nearest edit frame": a cell centre that is not
            # frame aligned must never make the Core resolver reject the
            # sample time, and it keeps the identity an edit-rate frame.
            clamped_time = _clamp_filmstrip_time(
                _aligned_edit_time(
                    source.timeline_start.to_fraction()
                    + (center_source - source_start),
                    edit_rate,
                ),
                source,
                frame_duration,
            )
            return _TimelineFilmstripCell(
                timeline_time=clamped_time,
                local_x=local_x,
                local_width=local_width,
                # The sample identity is the absolute source grid cell
                # (zoom step + grid index), which is invariant under
                # scroll, Clip move, left/right trim and slip and changes
                # with zoom - exactly the point where the media sample is
                # re-derived. The grid index alone can repeat across zoom
                # levels, so the step is part of the key.
                sample_key=f"{card_visual_key}|{step_source}|{index}",
                source_time=(
                    source.source_start
                    + (clamped_time - source.timeline_start)
                ),
            )

        for index in range(first_cell, last_cell):
            cell = _cell_at(index)
            if cell is None:
                continue
            cell_start_x = source.card_x + cell.local_x
            if cell_start_x >= visible_end:
                break
            if cell_start_x + cell.local_width <= visible_start:
                continue
            cells.append(cell)
        prefetch_cells: list[_TimelineFilmstripCell] = []
        # One bounded margin on each side of the visible window. Cells that
        # already belong to the visible plan are never prefetched again.
        prefetch_first_cell = max(
            _floor_fraction(source_start / step_source),
            first_cell - _FILMSTRIP_PREFETCH_CELLS_PER_SIDE,
        )
        prefetch_last_cell = min(
            _ceil_fraction(source_end / step_source),
            last_cell + _FILMSTRIP_PREFETCH_CELLS_PER_SIDE,
        )
        for index in range(prefetch_first_cell, prefetch_last_cell):
            if first_cell <= index < last_cell:
                continue
            cell = _cell_at(index)
            if cell is not None:
                prefetch_cells.append(cell)
        plans[card_visual_key] = _TimelineFilmstripPlan(
            card_visual_key=card_visual_key,
            primary_clip_id=source.primary_clip_id,
            asset_id=source.asset_id,
            stream_id=source.stream_id,
            sample_width_pixels=sample_width,
            sample_height_pixels=sample_height,
            cells=tuple(cells),
            element_id=source.element_id,
            prefetch_cells=tuple(prefetch_cells),
            source_step_seconds=step_source,
        )
    return plans


def _aligned_edit_time(value: Fraction, edit_rate: FrameRate) -> Time:
    """Snap one Timeline fraction to the nearest exact edit-rate frame."""

    if value <= 0:
        return Time.zero()
    frame_duration = edit_rate.frame_duration.to_fraction()
    if frame_duration <= 0:
        raise ValueError("edit rate must have a positive frame duration")
    position = value / frame_duration
    index = (
        position.numerator * 2 + position.denominator
    ) // (2 * position.denominator)
    return Time.frames(index, edit_rate)


def _clamp_filmstrip_time(
    value: Time,
    source: _TimelineFilmstripSource,
    frame_duration: Time,
) -> Time:
    if source.duration <= frame_duration:
        return source.timeline_start
    latest = source.timeline_start + source.duration - frame_duration
    if value < source.timeline_start:
        return source.timeline_start
    if value > latest:
        return latest
    return value


def _filmstrip_plan_sample_spec(
    plan: _TimelineFilmstripPlan,
) -> tuple[str, str, str, int, int]:
    """Identity-bearing card-level sample spec, without viewport geometry."""

    return (
        plan.primary_clip_id,
        plan.asset_id,
        plan.stream_id,
        plan.element_id or "",
        plan.sample_width_pixels,
        plan.sample_height_pixels,
    )


def _carry_over_filmstrip_visuals(
    previous_plans: dict[str, _TimelineFilmstripPlan],
    previous_visuals: tuple[_TimelineFilmstripVisual, ...],
    plans: dict[str, _TimelineFilmstripPlan],
) -> tuple[_TimelineFilmstripVisual, ...]:
    """Keep accepted samples whose exact source identity is still planned.

    A sample identity is fully described by the owning Clip/Asset/Stream, the
    sample pixel size and the cell's projected ``sample_key`` (owning card,
    zoom step and absolute source grid index). That key is invariant under
    scroll, Clip move, left/right trim and slip while it changes for zoom,
    split and media changes. Matching on it preserves the accepted token (and
    its delegate) only when the sample is genuinely still the same source
    frame; everything else becomes an honest pending placeholder.
    """

    visuals_by_key = {
        visual.card_visual_key: visual for visual in previous_visuals
    }
    carried: list[_TimelineFilmstripVisual] = []
    for card_visual_key in sorted(plans):
        plan = plans[card_visual_key]
        previous_plan = previous_plans.get(card_visual_key)
        previous_visual = visuals_by_key.get(card_visual_key)
        previous_samples: dict[str, _TimelineFilmstripSample] = {}
        previous_cells: dict[str, _TimelineFilmstripCell] = {}
        if (
            previous_plan is not None
            and previous_visual is not None
            and _filmstrip_plan_sample_spec(previous_plan)
            == _filmstrip_plan_sample_spec(plan)
            and len(previous_plan.cells) == len(previous_visual.samples)
        ):
            for cell, sample in zip(previous_plan.cells, previous_visual.samples):
                previous_samples[cell.sample_key] = sample
                previous_cells[cell.sample_key] = cell
        samples: list[_TimelineFilmstripSample] = []
        for cell in plan.cells:
            sample = previous_samples.get(cell.sample_key)
            previous_cell = previous_cells.get(cell.sample_key)
            if (
                sample is not None
                and previous_cell is not None
                and previous_cell.source_time == cell.source_time
            ):
                # The accepted token/state survives, but it is re-anchored to
                # the new cell geometry (for example a left trim moves every
                # in-range cell on the card).
                samples.append(
                    _TimelineFilmstripSample(
                        token=sample.token,
                        state=sample.state,
                        local_x=cell.local_x,
                        local_width=cell.local_width,
                        sample_key=cell.sample_key,
                    )
                )
            else:
                # Same display row, but the resolved source frame changed (a
                # clamped boundary cell, a slip or a media change): keep the
                # row identity and honestly fall back to pending rather than
                # carrying a token that no longer matches the mapping.
                samples.append(
                    _TimelineFilmstripSample(
                        token="",
                        state="pending",
                        local_x=cell.local_x,
                        local_width=cell.local_width,
                        sample_key=cell.sample_key,
                    )
                )
        carried.append(
            _TimelineFilmstripVisual(
                card_visual_key=card_visual_key,
                samples=tuple(samples),
            )
        )
    return tuple(carried)


def _waveform_plans(
    sources: dict[str, tuple[_TimelineWaveformSource, ...]],
    payload: _TimelineViewportPayload,
    *,
    pixels_per_second: int,
    previous_plans: dict[str, _TimelineWaveformPlan] | None = None,
) -> dict[str, _TimelineWaveformPlan]:
    """Plan visible waveform cells for one accepted viewport.

    Cell positions live in source-presentation time anchored to the Asset
    origin, so scrolling never changes a card's established sampling window at
    the same zoom and a left trim/slip only drops or adds boundary cells. Each
    cell covers one zoom-dependent source window; the Qt runtime aggregates
    the cached base peak buckets inside that window. Every Audio Element of a
    card is planned as its own lane.
    """

    content_scene_width = (
        payload.logical_width
        - Fraction(TIMELINE_GUTTER_WIDTH)
        - 2 * payload.framing_inset_x
    ) / payload.horizontal_scale
    if content_scene_width <= 0:
        content_scene_width = Fraction(1)
    visible_start = payload.offset_x
    visible_end = visible_start + content_scene_width
    visible_top = payload.offset_y
    visible_bottom = visible_top + payload.logical_height
    step_content_x = (
        Fraction(_WAVEFORM_CELL_SCREEN_PX, 1) / payload.horizontal_scale
    )
    step_source = step_content_x / pixels_per_second
    plans: dict[str, _TimelineWaveformPlan] = {}
    for card_visual_key in sorted(sources):
        card_sources = sources[card_visual_key]
        if not card_sources:
            continue
        first = card_sources[0]
        if (
            first.card_y + first.card_height <= visible_top
            or first.card_y >= visible_bottom
        ):
            # Vertically hidden tracks do not spend peak work.
            continue
        lane_height_px = _waveform_lane_height_px(
            card_height=first.card_height,
            lane_count=len(card_sources),
            layout=(
                _TIMELINE_WAVEFORM_LAYOUT_BAND
                if first.linked
                else _TIMELINE_WAVEFORM_LAYOUT_FULL
            ),
        )
        lanes: list[_TimelineWaveformLane] = []
        previous_plan = (previous_plans or {}).get(card_visual_key)
        previous_lanes = {
            lane.lane_index: lane
            for lane in (() if previous_plan is None else previous_plan.lanes)
        }
        for source in card_sources:
            if source.card_width <= 0 or source.duration <= Time.zero():
                continue
            cells = _waveform_lane_cells(
                source,
                visible_start=visible_start,
                visible_end=visible_end,
                step_source=step_source,
                pixels_per_second=pixels_per_second,
                previous_cells={
                    cell.sample_key: cell
                    for cell in (
                        previous_lanes[source.lane_index].cells
                        if source.lane_index in previous_lanes else ()
                    )
                },
                retain_horizon=previous_plans is not None,
            )
            lanes.append(
                _TimelineWaveformLane(
                    element_id=source.element_id,
                    audio_clip_id=source.audio_clip_id,
                    asset_id=source.asset_id,
                    stream_id=source.stream_id,
                    timeline_start=source.timeline_start,
                    source_start=source.source_start,
                    duration=source.duration,
                    lane_index=source.lane_index,
                    cells=tuple(cells),
                )
            )
        if not lanes:
            continue
        lane_count = len(lanes)
        plans[card_visual_key] = _TimelineWaveformPlan(
            card_visual_key=card_visual_key,
            linked=first.linked,
            layout=(
                _TIMELINE_WAVEFORM_LAYOUT_BAND
                if first.linked
                else _TIMELINE_WAVEFORM_LAYOUT_FULL
            ),
            mode=(
                _TIMELINE_WAVEFORM_MODE_COMPACT
                if lane_height_px < _TIMELINE_WAVEFORM_LANE_MIN_PX
                else _TIMELINE_WAVEFORM_MODE_DETAILED
            ),
            lane_count=lane_count,
            lanes=tuple(lanes),
        )
    return plans


def _audio_lane_elements(clip_view: ClipView) -> tuple[object, ...]:
    """Return the Audio Elements that own a lane in this card, in stable order.

    The waveform plan and the volume lines share this one filter, so a volume
    line can never point at a lane the waveform does not draw.
    """

    return tuple(
        element
        for element in clip_view.elements
        if element.kind.value == "audio"
        and element.asset_id is not None
        and element.stream_id is not None
        and element.source_start is not None
        and element.local_duration > Time.zero()
    )


def _card_audio_levels(
    clip_view: ClipView | None,
    *,
    card_height: int,
    card_visual_key: str,
) -> tuple[
    tuple[_TimelineAudioLevelLine, ...], dict[str, EntityId]
]:
    """Project one volume line per playable Audio Element of a card.

    The line binds exactly one ``AudioElementMix.level_db``; the Track level
    stays a separate mixer control and is never folded into this value. The
    returned mapping is the projection's private element-identity resolver: the
    leaf-safe line itself never carries a Core identity.
    """

    if clip_view is None or not clip_view.has_audio or card_height <= 0:
        return (), {}
    elements = _audio_lane_elements(clip_view)
    if not elements:
        return (), {}
    lane_count = len(elements)
    region_top = (
        _clip_filmstrip_region_height(card_height)
        if clip_view.has_video
        else 0
    )
    region_height = max(1, card_height - region_top)
    lane_height = Fraction(region_height, lane_count)
    lines: list[_TimelineAudioLevelLine] = []
    element_ids: dict[str, EntityId] = {}
    for index, element in enumerate(elements):
        level_key = f"{card_visual_key}|lane-{index}"
        element_ids[level_key] = str(element.id)
        level = element.level_db
        lines.append(
            _TimelineAudioLevelLine(
                element_visual_key=level_key,
                lane_index=index,
                lane_count=lane_count,
                lane_top=Fraction(region_top) + lane_height * index,
                lane_height=lane_height,
                level_db=Fraction(0) if level is None else level,
                muted=bool(element.muted),
            )
        )
    return tuple(lines), element_ids


def _waveform_lane_height_px(
    *,
    card_height: int,
    lane_count: int,
    layout: str,
) -> float:
    """Per-lane pixel height inside the card's waveform region."""

    if lane_count <= 0:
        return 0.0
    if layout == _TIMELINE_WAVEFORM_LAYOUT_FULL:
        region = float(card_height)
    else:
        region = float(card_height) * (
            1.0 - float(_TIMELINE_CARD_FILMSTRIP_FRACTION)
        )
    return region / lane_count


def _waveform_lane_cells(
    source: _TimelineWaveformSource,
    *,
    visible_start: Fraction,
    visible_end: Fraction,
    step_source: Fraction,
    pixels_per_second: int,
    previous_cells: dict[str, _TimelineWaveformCell] | None = None,
    retain_horizon: bool = False,
) -> list[_TimelineWaveformCell]:
    """Visible cells for one Audio Element lane, in its own source window."""

    source_start = source.source_start.to_fraction()
    source_end = source_start + source.duration.to_fraction()
    visible_source_start = source_start + (
        (visible_start - source.card_x) / pixels_per_second
    )
    visible_source_end = source_start + (
        (visible_end - source.card_x) / pixels_per_second
    )
    first_cell = max(
        _floor_fraction(visible_source_start / step_source),
        _floor_fraction(source_start / step_source),
    )
    last_cell = min(
        _ceil_fraction(visible_source_end / step_source),
        _ceil_fraction(source_end / step_source),
        first_cell + _WAVEFORM_MAX_CELLS_PER_CARD,
    )
    cells: list[_TimelineWaveformCell] = []
    lane_key = source.element_id or f"lane-{source.lane_index}"
    key_prefix = f"{source.card_visual_key}|{lane_key}|{step_source}|"
    if retain_horizon and last_cell > first_cell:
        if (
            previous_cells
            and f"{key_prefix}{first_cell}" in previous_cells
            and f"{key_prefix}{last_cell - 1}" in previous_cells
        ):
            return list(previous_cells.values())
        # Bound overscan by both a quarter viewport on each side and the
        # existing per-lane cell budget. Never evict visible cells for overscan.
        margin = min(
            (last_cell - first_cell) // 4,
            (_WAVEFORM_MAX_CELLS_PER_CARD - last_cell + first_cell) // 2,
        )
        first_cell = max(
            first_cell - margin,
            _floor_fraction(source_start / step_source),
        )
        last_cell = min(
            last_cell + margin,
            _ceil_fraction(source_end / step_source),
        )
    for index in range(first_cell, last_cell):
        sample_key = (
            f"{source.card_visual_key}|{lane_key}|{step_source}|{index}"
        )
        # Only viewport updates pass prior cells from these unchanged sources.
        # The key includes the exact zoom grid; a zoom cannot reuse old cells.
        previous = (previous_cells or {}).get(sample_key)
        if previous is not None:
            cells.append(previous)
            continue
        cell_source_start = step_source * index
        cell_source_end = cell_source_start + step_source
        if cell_source_end <= source_start or cell_source_start >= source_end:
            continue
        clamped_start = max(cell_source_start, source_start)
        clamped_end = min(cell_source_end, source_end)
        if clamped_end <= clamped_start:
            continue
        local_x = (clamped_start - source_start) * pixels_per_second
        if local_x < 0:
            local_x = Fraction(0)
        if local_x >= source.card_width:
            break
        # A boundary cell only covers the intersection of its grid window
        # with the Clip source range, so its drawn width must match the
        # clamped source range rather than the full zoom step.
        local_width = min(
            (clamped_end - clamped_start) * pixels_per_second,
            source.card_width - local_x,
        )
        if local_width <= 0:
            continue
        cell_start_x = source.card_x + local_x
        if not retain_horizon:
            if cell_start_x >= visible_end:
                break
            if cell_start_x + local_width <= visible_start:
                continue
        cells.append(
            _TimelineWaveformCell(
                local_x=local_x,
                local_width=local_width,
                source_start=Time.seconds(clamped_start),
                source_end=Time.seconds(clamped_end),
                sample_key=sample_key,
            )
        )
    return cells


def _waveform_lane_sample_spec(lane: _TimelineWaveformLane) -> tuple[object, ...]:
    """Identity-bearing per-lane waveform spec, without viewport geometry."""

    return (
        lane.lane_index,
        lane.audio_clip_id,
        lane.asset_id,
        lane.stream_id,
        lane.element_id or "",
    )


def _carry_over_waveform_visuals(
    previous_plans: dict[str, _TimelineWaveformPlan],
    previous_visuals: tuple[_TimelineWaveformVisual, ...],
    plans: dict[str, _TimelineWaveformPlan],
) -> tuple[_TimelineWaveformVisual, ...]:
    """Keep accepted peaks whose exact source window is still planned.

    A sample survives only while its owning Audio Element lane (Clip/Asset/
    Stream/Element identity) and its projected source window are unchanged.
    Scroll, move and left/right trim therefore preserve accepted peaks (and
    their delegates); zoom, slip, split and media changes honestly fall back
    to pending rather than drawing a peak that no longer matches the mapping.
    """

    visuals_by_key = {
        visual.card_visual_key: visual for visual in previous_visuals
    }
    carried: list[_TimelineWaveformVisual] = []
    for card_visual_key in sorted(plans):
        plan = plans[card_visual_key]
        previous_plan = previous_plans.get(card_visual_key)
        previous_visual = visuals_by_key.get(card_visual_key)
        if previous_visual is not None and previous_plan == plan:
            carried.append(previous_visual)
            continue
        previous_lane_cells: dict[int, dict[str, _TimelineWaveformCell]] = {}
        previous_lane_samples: dict[int, dict[str, _TimelineWaveformSample]] = {}
        if previous_plan is not None and previous_visual is not None:
            previous_samples_by_lane: dict[
                int, dict[str, _TimelineWaveformSample]
            ] = {}
            for sample in previous_visual.samples:
                previous_samples_by_lane.setdefault(sample.lane_index, {})[
                    sample.sample_key
                ] = sample
            for lane in previous_plan.lanes:
                spec = _waveform_lane_sample_spec(lane)
                match = next(
                    (
                        candidate
                        for candidate in plan.lanes
                        if _waveform_lane_sample_spec(candidate) == spec
                    ),
                    None,
                )
                if match is None:
                    continue
                previous_lane_cells[lane.lane_index] = {
                    cell.sample_key: cell for cell in lane.cells
                }
                previous_lane_samples[lane.lane_index] = (
                    previous_samples_by_lane.get(lane.lane_index, {})
                )
        samples: list[_TimelineWaveformSample] = []
        for lane in plan.lanes:
            cells_by_key = previous_lane_cells.get(lane.lane_index, {})
            samples_by_key = previous_lane_samples.get(lane.lane_index, {})
            for cell in lane.cells:
                sample = samples_by_key.get(cell.sample_key)
                previous_cell = cells_by_key.get(cell.sample_key)
                if (
                    sample is not None
                    and previous_cell is not None
                    and previous_cell.source_start == cell.source_start
                    and previous_cell.source_end == cell.source_end
                ):
                    if (
                        sample.local_x == cell.local_x
                        and sample.local_width == cell.local_width
                        and sample.lane_count == plan.lane_count
                    ):
                        samples.append(sample)
                        continue
                    samples.append(
                        _TimelineWaveformSample(
                            state=sample.state,
                            local_x=cell.local_x,
                            local_width=cell.local_width,
                            minimum=sample.minimum,
                            maximum=sample.maximum,
                            sample_key=cell.sample_key,
                            lane_index=lane.lane_index,
                            lane_count=plan.lane_count,
                        )
                    )
                else:
                    samples.append(
                        _TimelineWaveformSample(
                            state="pending",
                            local_x=cell.local_x,
                            local_width=cell.local_width,
                            minimum=0.0,
                            maximum=0.0,
                            sample_key=cell.sample_key,
                            lane_index=lane.lane_index,
                            lane_count=plan.lane_count,
                        )
                    )
        carried.append(
            _TimelineWaveformVisual(
                card_visual_key=card_visual_key,
                samples=tuple(samples),
                layout=plan.layout,
                mode=plan.mode,
                lane_count=plan.lane_count,
            )
        )
    return tuple(carried)


def _make_timeline_resource_visual(
    visual_key: str,
    *,
    token: str,
    status_text: str,
) -> _TimelineResourceVisual:
    return _TimelineResourceVisual(
        visual_key=visual_key,
        token=token,
        placeholder_style=_resource_placeholder_style(token),
        status_text=status_text,
    )


def _resource_placeholder_style(token: str) -> str:
    if token == "pending":
        return "pending"
    if token == "match":
        return "none"
    if token == "unverified":
        return "unverified"
    if token in _TIMELINE_RESOURCE_TOKENS:
        return "warning"
    raise ValueError("resource token is not supported")


def _short_label(
    value: str,
    *,
    fallback: str,
    forbidden: tuple[str, ...] = (),
) -> str:
    if not isinstance(value, str):
        return fallback
    normalized = " ".join(value.split())
    if (
        not normalized
        or normalized in forbidden
        or _looks_like_external_location(normalized)
    ):
        normalized = fallback
    if len(normalized) <= _LABEL_LIMIT:
        return normalized
    return normalized[: _LABEL_LIMIT - 3].rstrip() + "..."


def _system_fallback_label(source_text: str) -> str:
    if not isinstance(source_text, str) or not source_text:
        raise ValueError("system fallback source_text must be non-empty")
    return _SYSTEM_FALLBACK_PREFIX + source_text


def _render_label(
    value: object,
    *,
    fallback: str,
    forbidden: tuple[str, ...] = (),
) -> str:
    """Keep system fallback labels auditable in the existing string payload."""

    if not isinstance(value, str):
        return _system_fallback_label(fallback)
    normalized = " ".join(value.split())
    if (
        not normalized
        or normalized in forbidden
        or _looks_like_external_location(normalized)
    ):
        return _system_fallback_label(fallback)
    label = _short_label(normalized, fallback=fallback)
    if label.startswith(_SYSTEM_FALLBACK_PREFIX):
        return _SYSTEM_FALLBACK_PREFIX + label
    return label


def _looks_like_external_location(value: str) -> bool:
    return (
        "://" in value
        or value.startswith(("/", "\\"))
        or (len(value) >= 3 and value[1] == ":" and value[2] in "/\\")
    )


__all__: list[str] = []
