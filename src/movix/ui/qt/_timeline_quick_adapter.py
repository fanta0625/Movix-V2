"""Private Qt Quick Timeline leaf for the immutable render envelope."""

from __future__ import annotations

import math
from dataclasses import dataclass, fields
from enum import Enum
from fractions import Fraction
from pathlib import Path
from typing import Final

try:
    from PySide6.QtCore import (
        QCoreApplication,
        QEvent,
        QPoint,
        QPointF,
        QRectF,
        QTimer,
        QUrl,
        Qt,
        Signal,
        Slot as _Slot,
    )
    from PySide6.QtGui import QCloseEvent, QColor, QImage
    from PySide6.QtQml import QQmlComponent
    from PySide6.QtQuick import QQuickImageProvider, QQuickView
    from PySide6.QtWidgets import (
        QApplication,
        QAbstractSlider,
        QScrollBar,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Qt Quick Timeline leaf."
        ) from error
    raise

from shiboken6 import isValid

from movix.app import CommandId, MonitorAudioLevelDraft
from movix.app.target_patch import (
    MediaDragIdentity,
    TargetPatchBlocker,
    TargetPatchBlockerCode,
)
from movix.core import Time, TimeRange
from movix.ui import (
    MoveClipIntent,
    MoveMarkerIntent,
    RippleTrimClipEndIntent,
    RippleTrimClipStartIntent,
    RollTrimIntent,
    SlideClipIntent,
    SlipClipIntent,
    SplitClipIntent,
    TrimClipEndIntent,
    TrimClipStartIntent,
)
from movix.ui.viewmodel.timeline import (
    _LANE_GROUP_AUDIO,
    _LANE_GROUP_CAPTION,
    _LANE_GROUP_GRAPHICS,
    _LANE_GROUP_VIDEO,
    _card_overlay_band,
    _format_decimal_seconds_label,
    _format_time_label,
)
from movix.ui.viewmodel._timeline_render_projection import (
    _PixelGeometry,
    _TimelineDragOverlay,
    _TimelineDragOverlayVisual,
    _TimelineRenderCaptionCue,
    _TimelineRenderCard,
    _TimelineRenderEnvelope,
    _TimelineRenderMarker,
    _TimelineRenderPlayhead,
    _TimelineRenderRuler,
    _TimelineRenderSnapshot,
    _TimelineRenderTick,
    _TimelineRenderTrack,
    _TimelineRenderProjectionOwner,
    _TimelineAudioLevelLine,
    _TimelineFilmstripSample,
    _TimelineFilmstripVisual,
    _TimelineWaveformSample,
    _TimelineWaveformVisual,
    _TimelineSnapProposal,
    _TimelineSnapTarget,
    _TIMELINE_SNAP_TARGET_PRIORITY,
    TIMELINE_GUTTER_WIDTH,
    _TimelineResourceVisual,
    _TimelineSelectionVisual,
    _audio_level_from_position,
    _audio_level_position,
    _build_snap_targets,
    _selection_visual,
    _TimelineViewportPayload,
    _TimelineViewportProposal,
    _TimelineViewportVisual,
)
from ._timeline_card_models import (
    _TimelineCardsModel,
    _TimelineFilmstripSamplesModel,
    _TimelineWaveformSamplesModel,
)
from ._workspace_icons import _WorkspaceIcon, workspace_icon_pixmap

_QML_PATH: Final[Path] = (
    Path(__file__).resolve().parent
    / "resources"
    / "timeline"
    / "timeline_leaf.qml"
)
_FRAME_WATCHDOG_MILLISECONDS: Final[int] = 1000
# Keys the Timeline leaf consumes itself; the window QAction table does not
# own them. The keyboard reference reads this single list, so the displayed
# scope cannot drift from the handler that implements it.
_TIMELINE_DELETE_KEYS: Final[frozenset[int]] = frozenset(
    {Qt.Key.Key_Delete, Qt.Key.Key_Backspace}
)
TIMELINE_FOCUS_SHORTCUTS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("edit.delete", ("Delete", "Backspace")),
    ("timeline.cancel", ("Esc",)),
    ("timeline.suspend_snap", ("Alt",)),
)
_FILMSTRIP_IMAGE_PROVIDER_NAME: Final[str] = "movix-timeline-filmstrip"
_TIMELINE_ICON_IMAGE_PROVIDER_NAME: Final[str] = "movix-timeline-icon"
_RENDERER_STATES: Final[frozenset[str]] = frozenset(
    {
        "loading",
        "ready",
        "renderer_unavailable",
        "renderer_failed",
        "degraded",
        "closed",
    }
)
_RENDERER_FAILURE_CODES: Final[frozenset[str]] = frozenset(
    {
        "qml_load",
        "rhi",
        "scenegraph",
        "frame_lifecycle",
        "projection_apply",
    }
)
_TIMELINE_RENDERER_BACKEND_TOKENS: Final[dict[str, str]] = {
    "OpenGL": "opengl",
    "OpenGLRhi": "opengl",
    "OpenVG": "openvg",
    "Direct3D11": "direct3d11",
    "Direct3D11Rhi": "direct3d11",
    "Direct3D12": "direct3d12",
    "Vulkan": "vulkan",
    "VulkanRhi": "vulkan",
    "Metal": "metal",
    "MetalRhi": "metal",
    "Software": "software",
    "Null": "null",
    "NullRhi": "null",
}
_TIMELINE_RENDERER_DEVICE_STATES: Final[frozenset[str]] = frozenset(
    {"present", "null", "unavailable"}
)
_TIMELINE_RENDERER_LIFECYCLES: Final[frozenset[str]] = frozenset(
    {
        "initialization",
        "scenegraph",
        "after_synchronizing",
        "after_frame_end",
        "typed_failure",
        "release",
    }
)
_TIMELINE_RENDERER_LIFECYCLE_ORDER: Final[dict[str, int]] = {
    "initialization": 0,
    "scenegraph": 1,
    "after_synchronizing": 2,
    "after_frame_end": 3,
    "typed_failure": 4,
    "release": 5,
}
_MAX_TIMELINE_RENDERER_GENERATIONS: Final[int] = 32
_RENDERER_CAPABILITIES: Final[frozenset[str]] = frozenset(
    {
        "unknown",
        "hardware_rhi",
        "software_rhi",
        "degraded",
        "unavailable",
    }
)
_EDGE_LANE_WIDTH: Final[Fraction] = Fraction(14, 1)
# A card narrower than its two fixed 14 logical-px edge lanes has overlapping
# lanes. The nearest precise edge still wins, but an equidistant center stays
# the sole body (``TE-REQ-042``; Timeline Rendering Architecture §5.4a) so a
# narrow card cannot silently become a trim. Pointer coordinates are quantized
# to whole logical pixels, so "equidistant" must tolerate one pixel: a pointer
# aimed at the visible center is at most half a pixel off, which doubles to one
# pixel in the difference between the two edge distances.
_NARROW_CARD_CENTER_TOLERANCE: Final[Fraction] = Fraction(1, 1)
_EDGE_GRIP_WIDTH: Final[Fraction] = Fraction(4, 1)
_EDGE_GRIP_HEIGHT: Final[Fraction] = Fraction(30, 1)
_HIT_TIE_EPSILON: Final[Fraction] = Fraction(1, 10_000_000)
_MIN_HORIZONTAL_SCALE: Final[Fraction] = Fraction(1, 100)
_MAX_HORIZONTAL_SCALE: Final[Fraction] = Fraction(16, 1)
_FIT_PADDING: Final[Fraction] = Fraction(32, 1)
_TIMELINE_GUTTER_WIDTH: Final[Fraction] = Fraction(
    TIMELINE_GUTTER_WIDTH,
    1,
)
_NAVIGATION_TAIL_MINIMUM: Final[Fraction] = Fraction(10, 1)
# ``TE-REQ-039A``: pan horizontally once the advancing playhead crosses this
# fraction of the visible editing canvas, returning it to the reset fraction.
_PLAYHEAD_FOLLOW_TRIGGER: Final[Fraction] = Fraction(75, 100)
_PLAYHEAD_FOLLOW_RESET: Final[Fraction] = Fraction(35, 100)
# ``TE-REQ-039A``: the horizontal pan is a short, continuous sequence of
# exact viewport proposals rather than one jump. Each tick still travels the
# existing acceptance path and never advances or interpolates the playhead.
_PLAYHEAD_FOLLOW_TICK_MS: Final[int] = 16
_PLAYHEAD_FOLLOW_STEPS: Final[int] = 8
_WHEEL_SCROLL_STEP: Final[Fraction] = Fraction(40, 1)
_SCROLLBAR_MAXIMUM: Final[int] = 1_000_000
_SNAP_THRESHOLD_LOGICAL_PIXELS: Final[Fraction] = Fraction(8, 1)
# Hold this modifier to temporarily invert the per-tab snap toggle for the
# current gesture only; it never changes the saved preference.
_SNAP_INVERT_MODIFIER: Final[Qt.KeyboardModifier] = (
    Qt.KeyboardModifier.AltModifier
)
# Placeholder lane height for the empty-Timeline drop ghost; the Track the editor
# actually creates uses the existing Track Add default, not this presentation
# value.
_EMPTY_TIMELINE_LANE_HEIGHT: Final[Fraction] = Fraction(64, 1)
# During a Media drag, holding the pointer in this margin along the bottom edge
# of the editing canvas triggers bounded auto-scrolling down to reveal the
# presentation-only new-Track band.
_MEDIA_DRAG_AUTOSCROLL_INTERVAL_MS: Final[int] = 30
_MEDIA_DRAG_AUTOSCROLL_STEP_PX: Final[int] = 24
_MEDIA_DRAG_AUTOSCROLL_EDGE_PX: Final[float] = 32.0
# Hold this modifier to promote a Clip edge drag into a ripple trim, or a
# shared-seam drag into a roll trim.  Together with Shift it promotes a Clip
# body drag into a slip (Ctrl) or slide (Ctrl+Shift).  It never changes the
# saved preference.
_ADVANCED_TRIM_MODIFIER: Final[Qt.KeyboardModifier] = (
    Qt.KeyboardModifier.ControlModifier
)
# Additional modifier that selects slide over slip inside the advanced body
# gesture only.
_ADVANCED_SLIDE_MODIFIER: Final[Qt.KeyboardModifier] = (
    Qt.KeyboardModifier.ShiftModifier
)
_MARKER_HIT_HALF_WIDTH: Final[Fraction] = Fraction(6, 1)
_PLAYHEAD_LINE_HIT_HALF_WIDTH: Final[Fraction] = Fraction(5, 1)
# A caption cue is a shorter rectangle than a Clip card, so its two trim lanes
# are narrower while staying a fixed logical-pixel width at every zoom. A cue
# narrower than both lanes resolves to its body at the exact center, exactly
# like a narrow Clip card.
_CAPTION_CUE_EDGE_LANE_WIDTH: Final[Fraction] = Fraction(8, 1)
# A very short timed rectangle (a one-second transition in the default
# viewport is only a few logical pixels wide) stays reachable by widening the
# *hit lane* alone to this minimum, centered on the accepted geometry. The
# width only decides reachability: the pointer mode always resolves from the
# drawn rectangle (``_timed_rect_hit_mode``), so a widened lane can never turn
# a visible trim border into a body move. The drawn rectangle keeps its exact
# duration-derived width, so the pointer target never claims a duration the
# Program does not have.
_MIN_TIMED_RECT_HIT_WIDTH: Final[Fraction] = Fraction(16, 1)
# The leaf paints each trim grip as a 4 logical-pixel bar centred on the border,
# so half of it sits outside the drawn rectangle. The hit lane reaches out by
# that half width on both sides; otherwise half of the visible grip would be a
# dead pixel. This only ever resolves to that side's trim, never to the body.
_TIMED_RECT_GRIP_REACH: Final[Fraction] = Fraction(2, 1)
# Vertical press tolerance of one Clip volume line. The line is a 1 px target,
# so the tolerance is what makes it grabbable with a real pointer; it is wider
# than the drawn line and narrower than half an audio lane. Volume lines also
# resolve before a placed transition's body block: the transition covers the
# Clip body, but the thin Element line must stay reachable.
_VOLUME_LINE_HIT_PX: Final[Fraction] = Fraction(5, 1)


class _PointerMode(str, Enum):
    MOVE = "move"
    TRIM_START = "trim_start"
    TRIM_END = "trim_end"
    RIPPLE_TRIM_START = "ripple_trim_start"
    RIPPLE_TRIM_END = "ripple_trim_end"
    ROLL_TRIM = "roll_trim"
    SLIP = "slip"
    SLIDE = "slide"

    @property
    def is_start_edge(self) -> bool:
        return self in (
            _PointerMode.TRIM_START,
            _PointerMode.RIPPLE_TRIM_START,
        )

    @property
    def is_end_edge(self) -> bool:
        return self in (
            _PointerMode.TRIM_END,
            _PointerMode.RIPPLE_TRIM_END,
        )

    @property
    def is_ripple(self) -> bool:
        return self in (
            _PointerMode.RIPPLE_TRIM_START,
            _PointerMode.RIPPLE_TRIM_END,
        )

    @property
    def is_advanced_body(self) -> bool:
        return self in (_PointerMode.SLIP, _PointerMode.SLIDE)


class _TrackHeaderAction(str, Enum):
    RENAME = "rename"
    MOVE_UP = "move_up"
    MOVE_DOWN = "move_down"
    ADD_VIDEO_TRACK = "add_video_track"
    ADD_AUDIO_TRACK = "add_audio_track"
    DELETE_TRACK = "delete_track"
    TOGGLE_LOCK = "toggle_lock"
    TOGGLE_SYNC_LOCK = "toggle_sync_lock"
    TOGGLE_MUTE = "toggle_mute"
    TOGGLE_SOLO = "toggle_solo"
    SET_MAIN_TRACK = "set_main_track"
    CLEAR_MAIN_TRACK = "clear_main_track"
    TOGGLE_MAGNETIC = "toggle_magnetic"


@dataclass(frozen=True, slots=True)
class _BladePressCorrelation:
    """Frozen identity of the render envelope that armed one razor."""

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    tab_revision: int
    session_revision: int
    project_revision: int
    runtime_revision: int
    render_generation: int


@dataclass(frozen=True, slots=True)
class _PendingBlade:
    """One session-only razor press waiting for its release."""

    visual_key: str
    clip_id: str
    at: Time
    press_window_x: Fraction
    press_window_y: Fraction
    correlation: _BladePressCorrelation


@dataclass(frozen=True, slots=True)
class _MediaDropPlacement:
    """One exact, normalized drop placement resolved from a pointer position."""

    asset_id: str
    track_id: str | None
    track_kind: str
    at: Time
    track_y: Fraction
    track_height: Fraction
    valid: bool
    blocker_code: TargetPatchBlockerCode | None
    # ``TE-REQ-052A`` empty-Timeline exception: the drop landed on the canvas of
    # a Project with no Tracks, so the app plan will create the required Tracks
    # in the same transaction instead of targeting an existing Track.
    empty_timeline: bool = False
    # ``TE-REQ-115``: the drop landed on the explicit new-Track canvas outside
    # every real lane, so the app plan creates the Tracks the participating
    # components need at the exact pointer time. Always true for the
    # empty-Timeline canvas too; the commit path keys off ``track_id is None``.
    new_track: bool = False
    # ``TE-REQ-156``/``TE-REQ-157``: the drop landed on the reserved band
    # above the video band, so the created Media Track is inserted at the top of
    # the video band instead of appended after the whole stack. The flag is the
    # frozen intent carried to the app plan; it never changes the submitted time
    # or Track kind.
    video_band_top: bool = False


@dataclass(frozen=True, slots=True)
class _MediaDropReveal:
    """One frozen new-Track reveal awaiting its committed render envelope.

    ``TE-REQ-119``: releasing a Track-creating Media drag must not clamp the
    viewport back to the old content height before the new Track exists. This
    presentation-only record keeps the reached vertical position and the Track
    set the release saw, so the adapter can clamp against the new
    ``content_height`` and reveal the created Track only after the accepted
    envelope contains it. It never enters Project, history or schema.
    """

    offset_y: Fraction
    track_ids: frozenset[str]


@dataclass(frozen=True, slots=True)
class _BladeSplitRequest:
    """One typed razor result with its frozen press correlation."""

    intent: SplitClipIntent
    correlation: _BladePressCorrelation


@dataclass(slots=True)
class _VolumeLinePointerState:
    """One in-flight Clip volume-line drag.

    It carries only the presentation identity, the exact accepted base level
    and the gesture correlation. No Project value is written until the release
    turns it into one typed commit request.
    """

    card_visual_key: str
    element_visual_key: str
    clip_id: str
    element_id: str
    track_id: str
    press_window_y: Fraction
    lane_height: Fraction
    base_position: Fraction
    base_level_db: Fraction
    correlation: _CaptionCuePressCorrelation
    pending_level_db: Fraction
    feedback_active: bool = False


@dataclass(frozen=True, slots=True)
class _AudioLevelEditRequest:
    """One release of a Clip volume-line drag, resolved to an exact level."""

    clip_id: str
    element_id: str
    track_id: str
    level_db: Fraction

    def __post_init__(self) -> None:
        for name in ("clip_id", "element_id", "track_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty EntityId")
        if not isinstance(self.level_db, Fraction):
            raise TypeError("level_db must be an exact Fraction")


@dataclass(frozen=True, slots=True)
class _TransitionDropCandidate:
    """One library-drag transition candidate, resolved by the app layer.

    It carries only what the leaf must draw: the exact candidate Program range,
    whether the drop is accepted, the kind label and which clip edge the drag is
    aiming at. It is presentation input, never Project state.
    """

    start: Time
    duration: Time
    accepted: bool
    label: str
    edge: str
    clip_id: str
    cut: Time | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.start, Time):
            raise TypeError("start must be a Time")
        if not isinstance(self.duration, Time) or self.duration <= Time.zero():
            raise ValueError("duration must be a positive Time")
        if type(self.accepted) is not bool:
            raise TypeError("accepted must be a bool")
        if not isinstance(self.label, str) or not self.label:
            raise ValueError("label must be a non-empty string")
        if self.edge not in {"start", "end"}:
            raise ValueError("edge must be start or end")
        if not isinstance(self.clip_id, str) or not self.clip_id:
            raise ValueError("clip_id must be a non-empty EntityId")
        if self.cut is not None and not isinstance(self.cut, Time):
            raise TypeError("cut must be a Time or None")


@dataclass(frozen=True, slots=True)
class _PointerHit:
    visual_key: str
    edge: _PointerMode | None
    edge_x: Fraction
    geometry: _PixelGeometry
    seam_partner_visual_key: str | None = None


@dataclass(frozen=True, slots=True)
class _SharedSeamEntry:
    seam_x: Fraction
    visual_key: str
    edge: _PointerMode
    partner_visual_key: str | None = None


@dataclass(slots=True)
class _PointerState:
    visual_key: str
    mode: _PointerMode
    press_window_x: Fraction
    press_window_y: Fraction
    press_scale: Fraction
    base_geometry: _PixelGeometry
    feedback_active: bool
    seam_partner_visual_key: str | None = None
    # ``TE-REQ-057A``/``TE-REQ-057B``: Ctrl/Ctrl+Shift on a card body is both a
    # multi-select toggle click and the slip/slide modifier. The press must keep
    # the pointer primary inside the selection closure so the drag binding can be
    # created, so the toggle-off half of a click is deferred to a release that
    # never crossed the drag threshold. ``None`` means the click resolution
    # already matches the press-time selection.
    click_selection: tuple[str, ...] | None = None
    press_scroll_y: Fraction = Fraction(0)


@dataclass(slots=True)
class _MarkerPointerState:
    """One session-only Sequence marker drag gesture."""

    marker_id: str
    press_window_x: Fraction
    press_scale: Fraction
    base_time: Time
    feedback_active: bool = False


@dataclass(frozen=True, slots=True)
class _CaptionCuePressCorrelation:
    """Frozen identity of the render envelope that armed one cue gesture.

    Releasing a caption cue gesture may only commit to the exact
    tab/session/runtime/generation and Project identity it started on. Program
    transport and selection observations only advance the runtime revision, so
    they are deliberately excluded: they cannot change what the gesture commits,
    while a tab switch, a different Project revision or a replaced cue identity
    must abort it. It is private adapter state and never enters the leaf
    projection.
    """

    tab_id: str
    session_id: str
    runtime_id: str
    runtime_generation: int
    tab_revision: int
    session_revision: int
    project_revision: int


@dataclass(frozen=True, slots=True)
class _CaptionCueEditRequest:
    """One exact caption cue move/trim result awaiting the single Router owner.

    ``text`` is deliberately absent: the Project cue text is read by the
    ``movix.app`` command owner at dispatch time, so Qt never owns cue text.
    """

    visual_key: str
    track_id: str
    cue_id: str
    start: Time
    duration: Time
    mode: str
    correlation: _CaptionCuePressCorrelation
    kind: str = "caption_cue"


@dataclass(slots=True)
class _CaptionCuePointerState:
    """One session-only caption cue move/trim gesture."""

    visual_key: str
    track_id: str
    cue_id: str
    mode: str
    press_window_x: Fraction
    press_window_y: Fraction
    press_scale: Fraction
    base_geometry: _PixelGeometry
    base_start: Time
    base_duration: Time
    correlation: _CaptionCuePressCorrelation
    kind: str = "caption_cue"
    feedback_active: bool = False
    drag_geometry: _PixelGeometry | None = None
    pending_start: Time | None = None
    pending_duration: Time | None = None


@dataclass(frozen=True, slots=True)
class _CaptionCueHit:
    """One resolved caption cue hit: the cue and its trim/body lane."""

    visual_key: str
    track_id: str
    cue_id: str
    mode: str
    geometry: _PixelGeometry
    locked: bool
    kind: str = "caption_cue"


@dataclass(slots=True)
class _PlayheadPointerState:
    """One session-only ruler/playhead press before seek or continuous scrub.

    The press keeps the exact normalized Sequence time resolved at press time;
    a release that never crossed the drag threshold is a discrete seek, while a
    crossed press starts continuous Program scrub through the existing Preview
    owner. It never enters Project, history, schema or selection.
    """

    press_window_x: Fraction
    press_time: Time
    scrub_started: bool = False


@dataclass(slots=True)
class _PlayheadFollowAnimation:
    """One session-only horizontal pan from a fixed start to a fixed target.

    Only the viewport offset is interpolated; the playhead stays the owner's
    accepted value. Each step is published as an exact viewport proposal and
    the animation stops with zero further change on reject, revoke, disarm or
    an active pointer gesture.
    """

    start_offset_x: Fraction
    target_offset_x: Fraction
    step: int = 0


@dataclass(frozen=True, slots=True)
class _ActiveMoveBounds:
    """Press-frozen Move gesture identity and compatible target Tracks.

    ``TE-REQ-056`` free drag visual: the press freezes the primary Clip and
    which kind-compatible, unlocked Tracks the gesture may target. The exact
    drop time and its collision legality are evaluated per pointer candidate by
    the app-owned candidate callback, so no single press-time gap limits the
    transient overlay.
    """

    clip_id: str
    primary_track_id: str | None = None
    target_track_ids: frozenset[str] = frozenset()
    new_track_id: str | None = None
    new_track_kind: str | None = None


@dataclass(frozen=True, slots=True)
class _ActiveTrimBounds:
    clip_id: str
    start_min: Time
    start_max: Time
    end_min: Time
    end_max: Time | None


@dataclass(frozen=True, slots=True)
class _ActiveRippleTrimBounds:
    clip_id: str
    start_min: Time
    start_max: Time
    end_min: Time
    end_max: Time | None


@dataclass(frozen=True, slots=True)
class _ActiveRollTrimBounds:
    clip_id: str
    right_clip_id: str
    delta_min: Time
    delta_max: Time


@dataclass(frozen=True, slots=True)
class _ActiveSlipBounds:
    clip_id: str
    delta_min: Time
    delta_max: Time | None


@dataclass(frozen=True, slots=True)
class _ActiveSlideBounds:
    clip_id: str
    delta_min: Time
    delta_max: Time
    left_clip_ids: tuple[str, ...]
    right_clip_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _TrackHeaderIntent:
    """One track-header intent resolved from an accepted render envelope."""

    action: _TrackHeaderAction
    visual_key: str
    track_id: str
    current_name: str
    target_ordinal: int | None
    locked: bool
    sync_locked: bool
    envelope: _TimelineRenderEnvelope
    muted: bool = False
    soloed: bool = False


@dataclass(frozen=True, slots=True)
class _TimelineScrollBarLayout:
    """Resolved adapter geometry for one accepted Timeline envelope."""

    inner_width: int
    inner_height: int
    horizontal_visible: bool
    vertical_visible: bool
    horizontal_extent: int
    vertical_extent: int
    navigation_end_scene_x: Fraction
    horizontal_max_offset: Fraction
    vertical_max_offset: Fraction

    @property
    def inner_size(self) -> tuple[int, int]:
        return self.inner_width, self.inner_height

    @property
    def visible_bar_set(self) -> tuple[bool, bool]:
        return self.horizontal_visible, self.vertical_visible


class _TimelineFilmstripImageProvider(QQuickImageProvider):
    """GUI-thread image sink for accepted filmstrip sample tokens.

    QML only receives opaque sample tokens; this provider is the single private
    texture source. The owning runtime replaces the live set after each
    accepted envelope so retained textures stay bounded to the visible plan.
    """

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._images: dict[str, QImage] = {}

    def set_images(self, images: dict[str, QImage]) -> None:
        for token, image in images.items():
            self._images[token] = image

    def retain(self, tokens: set[str]) -> None:
        for token in tuple(self._images):
            if token not in tokens:
                del self._images[token]

    def token_count(self) -> int:
        return len(self._images)

    def clear(self) -> None:
        self._images.clear()

    def requestImage(self, image_id, size, requested_size):
        image = self._images.get(image_id)
        if image is None:
            return QImage()
        if size is not None:
            size.setWidth(image.width())
            size.setHeight(image.height())
        return image


_TIMELINE_ICON_KINDS: Final[dict[str, _WorkspaceIcon]] = {
    "mute": _WorkspaceIcon.MUTE,
    "solo": _WorkspaceIcon.SOLO,
    "magnet": _WorkspaceIcon.MAGNET,
    "sync_lock": _WorkspaceIcon.SYNC_LOCK,
    "lock": _WorkspaceIcon.LOCK,
    "unlock": _WorkspaceIcon.UNLOCK,
    "track_menu": _WorkspaceIcon.TRACK_MENU,
}


class _TimelineIconImageProvider(QQuickImageProvider):
    """Rasterize the shared linear workspace glyphs for the QML track header.

    QML owns no icon geometry: it only asks this provider for one private
    workspace glyph in an explicit theme colour. The single drawing owner stays
    ``_workspace_icons``; this provider only adapts it to a QML texture.
    """

    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._cache: dict[str, QImage] = {}

    def requestImage(self, image_id, size, requested_size):
        image = self._cache.get(image_id)
        if image is None:
            image = self._rasterize(image_id)
            self._cache[image_id] = image
        if size is not None:
            size.setWidth(image.width())
            size.setHeight(image.height())
        return image

    @staticmethod
    def _rasterize(image_id: str) -> QImage:
        token = image_id.partition("?")[0]
        kind_token, separator, color_token = token.rpartition("_")
        kind = _TIMELINE_ICON_KINDS.get(kind_token)
        if separator != "_" or kind is None or not color_token:
            return QImage()
        color = QColor(f"#{color_token}")
        if not color.isValid():
            return QImage()
        pixmap = workspace_icon_pixmap(kind, color)
        image = pixmap.toImage()
        image.setDevicePixelRatio(pixmap.devicePixelRatio())
        return image


class _TimelineQuickAdapter(QWidget):
    """Consume one accepted Timeline envelope with one Qt Quick leaf."""

    render_envelope_changed = Signal(object)
    renderer_state_changed = Signal(str)
    renderer_capability_changed = Signal(str)
    move_intent_created = Signal(object)
    trim_start_intent_created = Signal(object)
    trim_end_intent_created = Signal(object)
    ripple_trim_start_intent_created = Signal(object)
    ripple_trim_end_intent_created = Signal(object)
    roll_trim_intent_created = Signal(object)
    slip_intent_created = Signal(object)
    slide_intent_created = Signal(object)
    split_intent_created = Signal(object)
    playhead_seek_requested = Signal(object)
    playhead_scrub_started = Signal()
    playhead_scrub_updated = Signal(object)
    playhead_scrub_released = Signal()
    media_drop_requested = Signal(object, object, object, object)
    media_drop_rejected = Signal(object)
    media_drag_finished = Signal()
    media_drag_cancelled = Signal(str)
    media_drop_release_resolved = Signal(object)
    media_drag_pointer_moved = Signal(object)
    library_drag_pointer_moved = Signal(object)
    blade_enabled_changed = Signal(bool)
    command_requested = Signal(object, object)
    track_header_intent_created = Signal(object)
    clip_context_menu_requested = Signal(str, object)
    # One card double-click on the clip body: the Workspace reveals that
    # Clip's properties. The transition overlay keeps its own duration editor.
    clip_activation_requested = Signal(str)
    selected_clip_id_changed = Signal(object)
    selection_changed = Signal(object)
    selection_gesture_changed = Signal(bool)
    marker_selection_changed = Signal(object)
    move_marker_intent_created = Signal(object)
    marker_action_requested = Signal(object, object, object)
    caption_cue_selected = Signal(object)
    graphics_object_selected = Signal(object)
    clip_overlay_selected = Signal(str, str)
    caption_cue_edit_requested = Signal(object)
    # One Clip volume-line gesture: the live monitor draft, the single commit
    # request on release, and the cancellation that reclaims the draft.
    audio_level_draft_previewed = Signal(object)
    audio_level_commit_requested = Signal(object)
    audio_level_preview_cleared = Signal()
    # A Clip volume-line drag is a Timeline-local gesture: it owns no Project
    # drag binding, so it only needs Escape arbitration to stand down while it
    # is held.
    audio_level_gesture_changed = Signal(bool)
    # A double-click on a placed transition asks its existing editor for the
    # exact frame duration; the Timeline never opens a second duration owner.
    overlay_duration_requested = Signal(str, str)
    drag_active_changed = Signal(bool)
    viewport_proposal = Signal(object)
    viewport_feedback = Signal(str)
    snap_enabled_changed = Signal(bool)
    magnetic_enabled_changed = Signal(bool)
    magnetic_track_changed = Signal(str, bool)
    _renderer_observation_bridge = Signal(int, str, str, str, str)
    _renderer_teardown_bridge = Signal(int)

    def __init__(
        self,
        render_owner: _TimelineRenderProjectionOwner,
        parent: QWidget | None = None,
        *,
        diagnostics_observer: object | None = None,
    ) -> None:
        if not isinstance(render_owner, _TimelineRenderProjectionOwner):
            raise TypeError(
                "render_owner must be a _TimelineRenderProjectionOwner"
            )
        super().__init__(parent)
        self._render_owner = render_owner
        self._diagnostics_observer = diagnostics_observer
        self._accepted_render_envelope: _TimelineRenderEnvelope | None = None
        self._qml_core_projection: dict[str, object] | None = None
        self._qml_projection_ticks: list[object] = []
        self._qml_projection_playhead: dict[str, object] | None = None
        self._qml_scrub_playhead: dict[str, object] = {}
        self._qml_projection_viewport: dict[str, object] | None = None
        self._cards_model = _TimelineCardsModel(self)
        self._filmstrip_models: dict[
            str, _TimelineFilmstripSamplesModel
        ] = {}
        self._waveform_models: dict[
            str, _TimelineWaveformSamplesModel
        ] = {}
        self._qml_cards_model: object | None = None
        self._qml_card_visuals: dict[str, object] = {}
        self._qml_card_geometry: dict[str, object] = {}
        self._qml_card_move_preview: dict[str, object] = {}
        self._qml_card_filmstrip: dict[str, object] = {}
        self._qml_card_waveform: dict[str, object] = {}
        self._qml_card_resources: dict[str, object] = {}
        self._qml_selection_visual: list[object] | None = None

        self._quick_view: QQuickView | None = None
        self._qml_component: QQmlComponent | None = None
        self._container: QWidget | None = None
        self._horizontal_scrollbar = QScrollBar(
            Qt.Orientation.Horizontal,
            self,
        )
        self._vertical_scrollbar = QScrollBar(
            Qt.Orientation.Vertical,
            self,
        )
        self._scrollbar_layout: _TimelineScrollBarLayout | None = None
        self._scrollbar_syncing = False
        self._last_accepted_scrollbar_values = (0, 0)
        self._scrollbar_pointer_axis: str | None = None
        self._scrollbar_tail_extension_consumed = False
        self._renderer_state = "loading"
        self._renderer_failure_code: str | None = None
        self._renderer_capability = "unknown"
        self._renderer_generation = 0
        self._acceptance_generation = 0
        self._acceptance_active = True
        self._closed = False
        self._frame_serial = 0
        self._frame_request_serial = 0
        self._frame_request_token: tuple[int, int, int] | None = None
        self._frame_sync_request_token: tuple[int, int, int] | None = None
        self._pending_frame_token: tuple[int, int, int, int] | None = None
        self._needs_owner_envelope = False
        self._pointer_state: _PointerState | None = None
        self._marker_pointer: _MarkerPointerState | None = None
        self._playhead_pointer: _PlayheadPointerState | None = None
        # Presentation-only scrub position (``TE-REQ-035``): the exact pointer
        # target as a scene x while a ruler/playhead drag is in flight. It
        # never enters the projection, Project, history or transport truth; it
        # only lets the visible playhead follow the pointer without claiming an
        # unexecuted or failed target as the accepted Program position.
        self._scrub_playhead_scene_x: Fraction | None = None
        # Session-only per-tab follow-ready state for TE-REQ-039A. It is armed
        # by an accepted discrete seek or explicit Program Play/Resume/Replay
        # and disarmed by pause, manual navigation, zoom or a continuous scrub.
        self._playhead_follow_armed = False
        self._playhead_follow_animation: _PlayheadFollowAnimation | None = None
        self._playhead_follow_timer = QTimer(self)
        self._playhead_follow_timer.setInterval(_PLAYHEAD_FOLLOW_TICK_MS)
        self._playhead_follow_timer.timeout.connect(self._advance_playhead_follow)
        self._selected_marker_id: str | None = None
        self._marker_drag_content_x: Fraction | None = None
        self._qml_caption_cues: list[object] | None = None
        self._caption_cue_pointer: _CaptionCuePointerState | None = None
        self._volume_line_pointer: _VolumeLinePointerState | None = None
        self._hover_volume_line_key: str | None = None
        self._qml_audio_level_pointer: dict[str, object] | None = None
        self._qml_transition_drop_candidate: dict[str, object] | None = None
        self._overlay_bounds: dict[str, tuple[Time, Time, Time | None, bool]] = {}
        self._hover_caption_cue_key: str | None = None
        self._last_caption_cue_request: _CaptionCueEditRequest | None = None
        self._selected_clip_id: str | None = None
        self._marquee_origin: QPointF | None = None
        self._marquee_envelope: _TimelineRenderEnvelope | None = None
        self._marquee_additive = False
        self._selected_clip_ids: tuple[str, ...] = ()
        self._left_press_handled = False
        self._media_drag_context: MediaDragIdentity | None = None
        self._media_drag_autoscroll_timer: QTimer | None = None
        self._last_media_drag_window_pos: QPointF | None = None
        self._library_drag_global: QPointF | None = None
        self._media_drop_visual: dict[str, object] | None = None
        self._last_media_drag_global: QPointF | None = None
        self._media_drop_placement: _MediaDropPlacement | None = None
        self._shared_seam_entry: _SharedSeamEntry | None = None
        self._last_hit_window_x: Fraction | None = None
        self._hover_hit: _PointerHit | None = None
        self._pointer_capture_active = False
        self._pointer_capture_target: str | None = None
        self._pointer_visuals: tuple[dict[str, object], ...] = ()
        self._last_move_intent: MoveClipIntent | None = None
        self._last_trim_start_intent: TrimClipStartIntent | None = None
        self._last_trim_end_intent: TrimClipEndIntent | None = None
        self._last_ripple_trim_start_intent: RippleTrimClipStartIntent | None = None
        self._last_ripple_trim_end_intent: RippleTrimClipEndIntent | None = None
        self._last_roll_trim_intent: RollTrimIntent | None = None
        self._last_slip_intent: SlipClipIntent | None = None
        self._last_slide_intent: SlideClipIntent | None = None
        self._last_blade_request: _BladeSplitRequest | None = None
        self._blade_enabled = False
        self._blade_pending: _PendingBlade | None = None
        self._blade_visual: dict[str, object] | None = None
        self._viewport_schedule_serial = 0
        self._active_move_bounds: _ActiveMoveBounds | None = None
        # ``TE-REQ-056`` three-state cross-Track move: the raw lane under the
        # pointer, the final commit candidate the existing app rules accept,
        # and the transient overlay drawn from the continuous pointer position.
        self._hovered_track_id: str | None = None
        self._commit_target_track_id: str | None = None
        self._move_drag_window_y: Fraction | None = None
        self._rejection_from_drag = False
        self._media_drop_reveal: _MediaDropReveal | None = None
        self._active_trim_bounds: _ActiveTrimBounds | None = None
        self._active_ripple_trim_bounds: _ActiveRippleTrimBounds | None = None
        self._active_roll_trim_bounds: _ActiveRollTrimBounds | None = None
        self._active_slip_bounds: _ActiveSlipBounds | None = None
        self._active_slide_bounds: _ActiveSlideBounds | None = None
        self._rejection_visual: dict[str, str] | None = None
        self._snap_enabled = False
        self._snap_inverted = False
        # Per-track preferences are session-only. Without an explicit override,
        # only the current main MEDIA Track is magnetic; secondary Tracks start
        # disabled. Keep overrides by Track ID across Undo/Redo in this tab.
        # Save/Reopen creates a new runtime and restores these defaults.
        self._magnetic_track_overrides: dict[str, bool] = {}
        self._magnetic_snap: object | None = None
        self._move_candidate: object | None = None
        # Session-only magnetic insert preview derived from the exact app
        # candidate operation. It never mutates Project/history/dirty/revision.
        self._move_preview_moves: tuple[object, ...] = ()
        self._move_preview_track_id: str | None = None
        self._media_drop_time: object | None = None
        self._media_drop_insert_conflict: object | None = None
        self._media_drop_insert_moves: object | None = None
        self._snap_feedback: _TimelineSnapProposal | None = None
        self._resume_viewport_sync_pending = False
        self._initial_framing_pending = True
        self._default_viewport_initialized = False
        self._last_pointer_window_x: Fraction | None = None
        self._navigation_tail_high_water: Fraction | None = None
        self._pending_navigation_tail_high_water: tuple[
            _TimelineViewportPayload, Fraction
        ] | None = None
        self._last_viewport_feedback: str | None = None
        self._viewport_proposal_requires_focus = True
        self._viewport_schedule_pending = False
        self._viewport_schedule_key: tuple[object, ...] | None = None
        self._timeline_observation_gates: dict[int, set[str]] = {}
        self._timeline_observation_last_stage: dict[int, int] = {}
        self._timeline_observation_pending: set[tuple[int, str]] = set()
        self._timeline_observation_generations: set[int] = set()
        self._timeline_renderer_token_cache: dict[int, tuple[str, str]] = {}

        self._renderer_observation_bridge.connect(
            self._deliver_renderer_observation
        )
        self._renderer_teardown_bridge.connect(
            self._schedule_failed_renderer_teardown
        )

        from .semantic_theme import _default_theme_tokens

        self._semantic_theme_tokens = _default_theme_tokens()
        self._filmstrip_provider: _TimelineFilmstripImageProvider | None = None

        self._configure_scrollbars()
        self._build_renderer()

    @property
    def selected_clip_id(self) -> str | None:
        return self._selected_clip_id

    @property
    def has_active_drag(self) -> bool:
        return (
            self._pointer_state is not None
            or self._marquee_origin is not None
            or self._volume_line_pointer is not None
        )

    @property
    def has_active_marker_drag(self) -> bool:
        return self._marker_pointer is not None

    @property
    def has_active_caption_cue_drag(self) -> bool:
        """Return whether a caption cue move/trim gesture is in progress."""

        return self._caption_cue_pointer is not None

    @property
    def last_caption_cue_request(self) -> _CaptionCueEditRequest | None:
        """Return the last typed caption cue result, for owner validation."""

        return self._last_caption_cue_request

    @property
    def has_active_playhead_scrub(self) -> bool:
        """Return whether a ruler/playhead pointer gesture is in progress."""

        return self._playhead_pointer is not None

    @property
    def navigation_tail_high_water(self) -> Fraction | None:
        return self._navigation_tail_high_water

    @property
    def last_viewport_feedback(self) -> str | None:
        return self._last_viewport_feedback

    @property
    def last_move_intent(self) -> MoveClipIntent | None:
        return self._last_move_intent

    @property
    def last_trim_start_intent(self) -> TrimClipStartIntent | None:
        return self._last_trim_start_intent

    @property
    def last_trim_end_intent(self) -> TrimClipEndIntent | None:
        return self._last_trim_end_intent

    @property
    def last_ripple_trim_start_intent(self) -> RippleTrimClipStartIntent | None:
        return self._last_ripple_trim_start_intent

    @property
    def last_ripple_trim_end_intent(self) -> RippleTrimClipEndIntent | None:
        return self._last_ripple_trim_end_intent

    @property
    def last_roll_trim_intent(self) -> RollTrimIntent | None:
        return self._last_roll_trim_intent

    @property
    def last_slip_intent(self) -> SlipClipIntent | None:
        return self._last_slip_intent

    @property
    def last_slide_intent(self) -> SlideClipIntent | None:
        return self._last_slide_intent

    @property
    def last_split_intent(self) -> SplitClipIntent | None:
        request = self._last_blade_request
        return None if request is None else request.intent

    @property
    def last_blade_request(self) -> _BladeSplitRequest | None:
        return self._last_blade_request

    @property
    def blade_enabled(self) -> bool:
        return self._blade_enabled

    @property
    def has_active_blade(self) -> bool:
        return self._blade_pending is not None

    def set_blade_enabled(self, enabled: bool) -> None:
        """Set this tab's session-only razor tool preference."""

        if type(enabled) is not bool:
            raise TypeError("enabled must be a bool")
        if self._blade_enabled == enabled:
            return
        self._blade_enabled = enabled
        if not enabled:
            self._cancel_pending_blade()
        self.blade_enabled_changed.emit(enabled)
        self._set_pointer_cursor(
            Qt.CursorShape.CrossCursor
            if enabled
            else Qt.CursorShape.ArrowCursor
        )

    def take_split_intent(self) -> SplitClipIntent | None:
        request = self._last_blade_request
        self._last_blade_request = None
        return None if request is None else request.intent

    @property
    def snap_enabled(self) -> bool:
        return self._snap_enabled

    @property
    def snap_inverted(self) -> bool:
        return self._snap_inverted

    def _snap_active(self) -> bool:
        """Resolve the effective session-only snap state for one gesture."""

        return self._snap_enabled != self._snap_inverted

    def set_snap_enabled(self, enabled: bool) -> None:
        """Set this tab's non-persistent snap preference."""

        if type(enabled) is not bool:
            raise TypeError("enabled must be a bool")
        if self._snap_enabled == enabled:
            return
        self._snap_enabled = enabled
        self._snap_feedback = None
        self.snap_enabled_changed.emit(enabled)
        self._publish_snap_visual()

    @property
    def magnetic_enabled(self) -> bool:
        """Legacy main-Track view of the per-Track magnetic preference."""

        track_id = self._main_track_id()
        if track_id is None:
            return True
        return self.magnetic_track_enabled(track_id)

    def set_magnetic_enabled(self, enabled: bool) -> None:
        """Set the main Track's non-persistent magnetic preference."""

        track_id = self._main_track_id()
        if track_id is None:
            return
        self.set_magnetic_track_enabled(track_id, enabled)

    def magnetic_track_enabled(self, track_id: str) -> bool:
        """Whether one Track currently participates in magnetic editing."""

        if not isinstance(track_id, str) or not track_id:
            raise TypeError("track_id must be a non-empty string")
        return self._magnetic_track_overrides.get(
            track_id, track_id == self._main_track_id()
        )

    def set_magnetic_track_enabled(self, track_id: str, enabled: bool) -> None:
        """Toggle one Track's session-only magnetic preference."""

        if not isinstance(track_id, str) or not track_id:
            raise TypeError("track_id must be a non-empty string")
        if type(enabled) is not bool:
            raise TypeError("enabled must be a bool")
        if self.magnetic_track_enabled(track_id) == enabled:
            return
        self._magnetic_track_overrides[track_id] = enabled
        self.magnetic_track_changed.emit(track_id, enabled)
        self.magnetic_enabled_changed.emit(self.magnetic_enabled)
        self._publish_snap_visual()

    def magnetic_enabled_track_ids(self) -> frozenset[str]:
        """Every MEDIA Track id that currently participates in magnetic edits."""

        envelope = self._accepted_render_envelope
        if envelope is None:
            return frozenset()
        enabled: set[str] = set()
        for track in envelope.snapshot.tracks:
            if track.track_kind != "media":
                continue
            track_id = self._track_track_id(envelope, track)
            if track_id is not None and self.magnetic_track_enabled(track_id):
                enabled.add(track_id)
        return frozenset(enabled)

    def _main_track_id(self) -> str | None:
        envelope = self._accepted_render_envelope
        if envelope is None:
            return None
        for track in envelope.snapshot.tracks:
            if track.is_main_track:
                return self._track_track_id(envelope, track)
        return None

    def set_magnetic_snap(self, callback: object | None) -> None:
        """Install the app-owned main-Track boundary resolver for the ghost.

        ``callback(raw_time, target_track_id) -> Time`` is the single app
        magnetic rule; the adapter never re-derives Track boundaries itself.
        """

        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable or None")
        self._magnetic_snap = callback

    def set_move_candidate(self, callback: object | None) -> None:
        """Install the app-owned exact Move candidate resolver.

        ``callback(target_track_id: str, new_start: Time)`` returns the app-owned
        release candidate for the hovered Track and exact frame time; its
        ``blocker`` attribute is the structured cause code when the final state
        is illegal, or ``None`` when it is a commit candidate. The adapter never
        re-derives collision, lock or compatibility rules itself.
        """

        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable or None")
        self._move_candidate = callback

    def set_media_drop_time(self, callback: object | None) -> None:
        """Install the single app-owned Media Panel drop-time resolver.

        ``callback(raw_time, target_track_id, new_track) -> Time`` resolves the
        exact placement time for a direct Add, including the empty-Timeline
        start, the auto main-Track sequential append, the exact pointer time on
        any other lane and the exact pointer time of a Track-creating drop
        (``TE-REQ-113``/``TE-REQ-117``). The adapter passes the lane it resolved
        from the view hit and never re-derives main content EOS, durations,
        gaps or which lane may use them; the same callable decides the ghost and
        the committed placement.
        """

        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable or None")
        self._media_drop_time = callback

    def set_media_drop_insert_conflict(self, callback: object | None) -> None:
        """Install the app-owned magnetic composite insert conflict resolver.

        ``callback(target_track_id, at) -> bool`` reports whether a magnetic
        insert at the snapped boundary would cross a participating Clip. The
        single rule is owned by the app magnetic plan and the editing candidate;
        the adapter only asks it, so the ghost cannot promise an insert that the
        final commit rejects and never re-derives ``sync_locked`` participation
        or any other participation inference in Qt.
        """

        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable or None")
        self._media_drop_insert_conflict = callback

    def set_media_drop_insert_moves(self, callback: object | None) -> None:
        """Install the app magnetic insertion displacement projection."""
        if callback is not None and not callable(callback):
            raise TypeError("callback must be callable or None")
        self._media_drop_insert_moves = callback

    @property
    def _applied_viewport_visual(self) -> _TimelineViewportVisual | None:
        envelope = self._accepted_render_envelope
        return None if envelope is None else envelope.viewport_visual

    def take_move_intent(self) -> MoveClipIntent | None:
        intent = self._last_move_intent
        self._last_move_intent = None
        return intent

    def take_trim_start_intent(self) -> TrimClipStartIntent | None:
        intent = self._last_trim_start_intent
        self._last_trim_start_intent = None
        return intent

    def take_trim_end_intent(self) -> TrimClipEndIntent | None:
        intent = self._last_trim_end_intent
        self._last_trim_end_intent = None
        return intent

    def take_ripple_trim_start_intent(
        self,
    ) -> RippleTrimClipStartIntent | None:
        intent = self._last_ripple_trim_start_intent
        self._last_ripple_trim_start_intent = None
        return intent

    def take_ripple_trim_end_intent(
        self,
    ) -> RippleTrimClipEndIntent | None:
        intent = self._last_ripple_trim_end_intent
        self._last_ripple_trim_end_intent = None
        return intent

    def take_roll_trim_intent(self) -> RollTrimIntent | None:
        intent = self._last_roll_trim_intent
        self._last_roll_trim_intent = None
        return intent

    def take_slip_intent(self) -> SlipClipIntent | None:
        intent = self._last_slip_intent
        self._last_slip_intent = None
        return intent

    def take_slide_intent(self) -> SlideClipIntent | None:
        intent = self._last_slide_intent
        self._last_slide_intent = None
        return intent

    def _input_envelope(self) -> _TimelineRenderEnvelope | None:
        envelope = self._accepted_render_envelope
        if (
            self._closed
            or not self._acceptance_active
            or self._renderer_state not in {"ready", "degraded"}
            or envelope is None
            or not self._render_owner.accepts(envelope)
        ):
            self._clear_marquee()
            if self._pointer_state is not None:
                self._cancel_pointer_interaction(publish_overlay=False)
            if self._playhead_pointer is not None:
                self._cancel_pointer_interaction(publish_overlay=False)
            if self._caption_cue_pointer is not None:
                self._cancel_pointer_interaction(publish_overlay=False)
            return None
        return envelope

    @_Slot(str, str)
    def _on_marker_action_requested(
        self,
        marker_id: str,
        action_value: str,
        content_x: float,
    ) -> None:
        if not isinstance(marker_id, str) or not isinstance(action_value, str):
            return
        try:
            resolved_x = _fraction_from_float(float(content_x))
        except (TypeError, ValueError):
            return
        self.marker_action_requested.emit(
            marker_id,
            action_value,
            max(Fraction(0, 1), resolved_x),
        )

    def _request_clip_activation(self, window_pos: QPointF) -> bool:
        """Resolve a double-click on a Clip card into one open request.

        Double-clicking the body of a Clip means "open this for editing", the
        same gesture the Media Panel uses to open a source. A transition seam
        keeps its own duration editor and is resolved before this runs.
        """

        envelope = self._input_envelope()
        projection = self._render_owner.projection
        if envelope is None or projection is None:
            return False
        if self._qml_owns_pointer_at(window_pos):
            return False
        hit = self._hit_test_at(window_pos, envelope)
        if hit is None:
            return False
        try:
            clip_id = projection._resolve_clip_id(hit.visual_key)
        except (KeyError, TypeError):
            return False
        self.clip_activation_requested.emit(clip_id)
        return True

    def _request_clip_context_menu(self, window_pos: QPointF) -> bool:
        """Resolve a right-click on a Clip card into a context menu request.

        The adapter owns the pointer hit surface; the app/Window owns the
        Element list and the command router, so this only resolves the real
        Clip identity and its global anchor. A right-click also selects the
        Clip it landed on, which is the gesture users read as "act on this".
        """

        envelope = self._input_envelope()
        projection = self._render_owner.projection
        if envelope is None or projection is None:
            return False
        if self._qml_owns_pointer_at(window_pos):
            return False
        hit = self._hit_test_at(window_pos, envelope)
        if hit is None:
            return False
        try:
            clip_id = projection._resolve_clip_id(hit.visual_key)
        except (KeyError, TypeError):
            return False
        self._focus_input()
        if clip_id not in self._selected_clip_ids:
            self._publish_selection((clip_id,), primary_clip_id=clip_id)
        anchor = self.mapToGlobal(
            QPoint(int(window_pos.x()), int(window_pos.y()))
        )
        self.clip_context_menu_requested.emit(clip_id, anchor)
        return True

    def _on_track_header_action_requested(
        self,
        visual_key: str,
        action_value: str,
    ) -> None:
        envelope = self._input_envelope()
        projection = self._render_owner.projection
        if envelope is None or projection is None:
            return
        try:
            action = _TrackHeaderAction(action_value)
            target = projection._resolve_track_target(visual_key)
        except (KeyError, TypeError, ValueError):
            return
        target_ordinal = {
            _TrackHeaderAction.RENAME: None,
            _TrackHeaderAction.MOVE_UP: target.move_up_ordinal,
            _TrackHeaderAction.MOVE_DOWN: target.move_down_ordinal,
            _TrackHeaderAction.ADD_VIDEO_TRACK: None,
            _TrackHeaderAction.ADD_AUDIO_TRACK: None,
            _TrackHeaderAction.DELETE_TRACK: None,
            _TrackHeaderAction.TOGGLE_LOCK: None,
            _TrackHeaderAction.TOGGLE_SYNC_LOCK: None,
            _TrackHeaderAction.TOGGLE_MUTE: None,
            _TrackHeaderAction.TOGGLE_SOLO: None,
            _TrackHeaderAction.SET_MAIN_TRACK: None,
            _TrackHeaderAction.CLEAR_MAIN_TRACK: None,
            _TrackHeaderAction.TOGGLE_MAGNETIC: None,
        }[action]
        if action in (_TrackHeaderAction.MOVE_UP, _TrackHeaderAction.MOVE_DOWN) and target_ordinal is None:
            return
        if action is _TrackHeaderAction.TOGGLE_MAGNETIC and not any(
            track.visual_key == visual_key and track.track_kind == "media"
            for track in envelope.snapshot.tracks
        ):
            # Subtitle Tracks never carry a magnetic switch.
            return
        self._focus_input()
        self.track_header_intent_created.emit(
            _TrackHeaderIntent(
                action=action,
                visual_key=visual_key,
                track_id=target.track_id,
                current_name=target.name,
                target_ordinal=target_ordinal,
                locked=target.locked,
                sync_locked=target.sync_locked,
                envelope=envelope,
                muted=target.muted,
                soloed=target.soloed,
            )
        )

    def _track_header_intent_is_current(
        self,
        intent: _TrackHeaderIntent,
    ) -> bool:
        if not isinstance(intent, _TrackHeaderIntent):
            return False
        envelope = self._input_envelope()
        projection = self._render_owner.projection
        if envelope is None or projection is None:
            return False
        # A pending header intent freezes the accepted envelope so a real
        # Track/selection/viewport change rejects it. An async resource-only
        # publish (filmstrip/waveform pixels or a status token) legitimately
        # replaces the accepted envelope while a modal intent is pending, and
        # must not invalidate it. Compare the logical render identity and the
        # content/selection revisions instead of object identity.
        frozen = intent.envelope
        if (
            envelope.tab_id != frozen.tab_id
            or envelope.session_id != frozen.session_id
            or envelope.runtime_id != frozen.runtime_id
            or envelope.runtime_generation != frozen.runtime_generation
            or envelope.tab_revision != frozen.tab_revision
            or envelope.session_revision != frozen.session_revision
            or envelope.project_revision != frozen.project_revision
            or envelope.runtime_revision != frozen.runtime_revision
        ):
            return False
        try:
            target = projection._resolve_track_target(intent.visual_key)
        except (KeyError, TypeError):
            return False
        return (
            target.track_id == intent.track_id
            and target.name == intent.current_name
            and target.locked == intent.locked
            and target.sync_locked == intent.sync_locked
            and target.muted == intent.muted
            and target.soloed == intent.soloed
            and (
                intent.action in (
                    _TrackHeaderAction.RENAME,
                    _TrackHeaderAction.ADD_VIDEO_TRACK,
                    _TrackHeaderAction.ADD_AUDIO_TRACK,
                    _TrackHeaderAction.DELETE_TRACK,
                    _TrackHeaderAction.TOGGLE_LOCK,
                    _TrackHeaderAction.TOGGLE_SYNC_LOCK,
                    _TrackHeaderAction.TOGGLE_MUTE,
                    _TrackHeaderAction.TOGGLE_SOLO,
                    _TrackHeaderAction.SET_MAIN_TRACK,
                    _TrackHeaderAction.CLEAR_MAIN_TRACK,
                    _TrackHeaderAction.TOGGLE_MAGNETIC,
                )
                or intent.target_ordinal
                == {
                    _TrackHeaderAction.MOVE_UP: target.move_up_ordinal,
                    _TrackHeaderAction.MOVE_DOWN: target.move_down_ordinal,
                }[intent.action]
            )
        )

    def handle_mouse_press(
        self,
        window_pos: QPointF,
        modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
    ) -> bool:
        """Translate one QQuickWindow press into selection or drag state."""

        self._last_move_intent = None
        self._last_trim_start_intent = None
        self._last_trim_end_intent = None
        self._last_ripple_trim_start_intent = None
        self._last_ripple_trim_end_intent = None
        self._last_roll_trim_intent = None
        self._last_slip_intent = None
        self._last_slide_intent = None
        self._last_caption_cue_request = None
        # A new pointer gesture owns its own feedback. Any rejection shown for
        # the previous drop (set after that gesture already ended) must not
        # survive into this one or accumulate across gestures.
        if self._rejection_visual is not None:
            self._clear_timeline_rejection_feedback()
        if modifiers & _SNAP_INVERT_MODIFIER:
            self._snap_inverted = True
        self._left_press_handled = True
        envelope = self._input_envelope()
        if envelope is None:
            self._left_press_handled = False
            return False

        position = _as_qpointf(window_pos)
        self._last_pointer_window_x = _fraction_from_float(position.x())
        self._focus_input()
        marker = self._marker_hit_at(position, envelope)
        if marker is not None:
            self._selected_marker_id = marker.marker_id
            self._marker_drag_content_x = marker.content_x
            self._marker_pointer = _MarkerPointerState(
                marker_id=marker.marker_id,
                press_window_x=_fraction_from_float(position.x()),
                press_scale=envelope.viewport_visual.scale_x,
                base_time=marker.time,
            )
            self._hover_hit = None
            self._set_pointer_visual()
            self._publish_marker_visual()
            self.marker_selection_changed.emit(marker.marker_id)
            self._set_pointer_cursor(Qt.CursorShape.SizeHorCursor)
            self._capture_pointer()
            self.drag_active_changed.emit(True)
            return True
        if self._selected_marker_id is not None:
            self._selected_marker_id = None
            self._publish_marker_visual()
            self.marker_selection_changed.emit(None)
        ruler_time = self._ruler_navigation_time(position, envelope)
        if ruler_time is not None:
            # ``TE-REQ-035``/``TE-REQ-036``: the ruler, handle and visible
            # body line share navigation. A press never changes selection or
            # Project state; release resolves it to one discrete seek or a
            # continuous Program scrub.
            self._hover_hit = None
            self._playhead_pointer = _PlayheadPointerState(
                press_window_x=_fraction_from_float(position.x()),
                press_time=ruler_time,
            )
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.SizeHorCursor)
            self._capture_pointer()
            self.drag_active_changed.emit(True)
            return True
        if self._begin_caption_cue_press(position, envelope):
            # A Caption Track cue owns its own gesture; it is not a Clip card
            # and never enters the Clip selection, blade or drag binding path.
            return True
        if self._blade_enabled:
            return self._begin_blade_press(position, envelope)
        hit = self._hit_test_at(position, envelope)
        self._hover_hit = hit
        volume_line = (
            self._volume_line_at(position, envelope)
            if not self._blade_enabled
            and hit is not None
            and hit.edge is None
            and not modifiers & _ADVANCED_TRIM_MODIFIER
            else None
        )
        if hit is None:
            layout = self._scrollbar_layout
            if (layout is not None
                    and _TIMELINE_GUTTER_WIDTH <= position.x()
                    < layout.inner_width
                    and envelope.snapshot.ruler.geometry.height
                    <= position.y() < layout.inner_height):
                self._marquee_origin = position
                self._marquee_envelope = envelope
                self._marquee_additive = _quick_selection_modifier_active(
                    modifiers
                )
                self._capture_pointer()
                self.selection_gesture_changed.emit(True)
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return True

        advanced_edge = hit.edge is not None and bool(
            modifiers & _ADVANCED_TRIM_MODIFIER
        )
        advanced_body = hit.edge is None and bool(
            modifiers & _ADVANCED_TRIM_MODIFIER
        )
        advanced_slide = advanced_body and bool(
            modifiers & _ADVANCED_SLIDE_MODIFIER
        )
        if advanced_body:
            selected, primary, click_selection = self._advanced_body_press(
                hit.visual_key,
                envelope,
            )
        else:
            selected, primary = self._selection_after_press(
                hit.visual_key,
                (
                    Qt.KeyboardModifier.NoModifier
                    if advanced_edge
                    else modifiers
                ),
                envelope,
            )
            click_selection = None
        if not self._publish_selection(selected, primary_clip_id=primary):
            self._left_press_handled = False
            return False
        envelope = self._input_envelope()
        card = None if envelope is None else self._card_for_key(
            envelope,
            hit.visual_key,
        )
        if envelope is None or card is None:
            self._left_press_handled = True
            return True
        if (
            not advanced_edge
            and not advanced_body
            and _quick_selection_modifier_active(modifiers)
        ):
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return True
        if volume_line is not None and self._begin_volume_line_press(
            position, envelope
        ):
            # A press on a Clip's volume line selects the Clip (above) and then
            # owns a vertical level drag instead of moving the card.
            return True

        mode = hit.edge or _PointerMode.MOVE
        if advanced_body:
            mode = _PointerMode.SLIDE if advanced_slide else _PointerMode.SLIP
        elif advanced_edge:
            if hit.seam_partner_visual_key is not None:
                mode = _PointerMode.ROLL_TRIM
            elif hit.edge is _PointerMode.TRIM_START:
                mode = _PointerMode.RIPPLE_TRIM_START
            else:
                mode = _PointerMode.RIPPLE_TRIM_END
        self._pointer_state = _PointerState(
            visual_key=card.visual_key,
            mode=mode,
            press_window_x=_fraction_from_float(position.x()),
            press_window_y=_fraction_from_float(position.y()),
            press_scale=envelope.viewport_visual.scale_x,
            base_geometry=card.geometry,
            feedback_active=mode
            not in (
                _PointerMode.MOVE,
                _PointerMode.SLIP,
                _PointerMode.SLIDE,
            ),
            seam_partner_visual_key=(
                hit.seam_partner_visual_key
                if mode is _PointerMode.ROLL_TRIM
                else None
            ),
            click_selection=click_selection,
            press_scroll_y=envelope.viewport.offset_y,
        )
        self._set_pointer_visual()
        self._set_pointer_cursor(
            Qt.CursorShape.SizeHorCursor
            if hit.edge is not None or mode.is_advanced_body
            else Qt.CursorShape.ArrowCursor
        )
        self._capture_pointer()
        self.drag_active_changed.emit(True)
        return True

    def handle_mouse_move(self, window_pos: QPointF) -> bool:
        """Translate one QQuickWindow move into opaque drag geometry."""

        envelope = self._input_envelope()
        if envelope is None:
            return False
        position = _as_qpointf(window_pos)
        self._last_pointer_window_x = _fraction_from_float(position.x())
        if self._marquee_origin is not None:
            self._show_marquee(position)
            return True
        if self._playhead_pointer is not None:
            return self._apply_playhead_scrub(position, envelope)
        if self._marker_pointer is not None:
            return self._apply_marker_drag(position, envelope)
        if self._caption_cue_pointer is not None:
            return self._apply_caption_cue_drag(position, envelope)
        if self._volume_line_pointer is not None:
            return self._apply_volume_line_drag(position, envelope)
        if self._blade_pending is not None:
            if _pointer_distance_from_anchor(
                self._blade_pending.press_window_x,
                self._blade_pending.press_window_y,
                position,
            ) >= QApplication.startDragDistance():
                # A razor is a click: moving the pointer abandons the press.
                self._cancel_blade_gesture()
            return True
        state = self._pointer_state
        if state is None:
            self.update_hover(position)
            return True

        current_x = _fraction_from_float(position.x())
        requested_screen_delta = current_x - state.press_window_x
        if (
            state.mode
            in (
                _PointerMode.MOVE,
                _PointerMode.SLIP,
                _PointerMode.SLIDE,
            )
            and not state.feedback_active
            and _pointer_drag_distance(state, position)
            < QApplication.startDragDistance()
        ):
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return True
        if not state.feedback_active:
            state.feedback_active = True
        if state.mode is _PointerMode.MOVE:
            self._move_drag_window_y = _fraction_from_float(position.y())
            self._resolve_active_move_target(position, envelope)
        delta = self._effective_drag_delta(
            state,
            requested_screen_delta / state.press_scale,
        )
        if state.mode in (_PointerMode.MOVE, _PointerMode.SLIDE):
            delta, proposal = self._snap_move_proposal(state, delta, envelope)
        elif state.mode is _PointerMode.SLIP:
            proposal = None
        else:
            delta, proposal = self._snap_trim_proposal(state, delta, envelope)
        self._set_snap_feedback(proposal)
        if state.mode is _PointerMode.MOVE:
            self._update_move_candidate(state, delta, envelope)
        if not self._publish_drag_overlay(
            self._build_drag_overlay(
                state,
                max(
                    requested_screen_delta / state.press_scale,
                    -state.base_geometry.x,
                )
                if state.mode is _PointerMode.MOVE
                else delta,
                envelope,
            )
        ):
            self._cancel_pointer_interaction(publish_overlay=False)
            return True
        self._set_pointer_visual()
        self._set_pointer_cursor(
            Qt.CursorShape.SizeAllCursor
            if state.mode is _PointerMode.MOVE
            else Qt.CursorShape.SizeHorCursor
        )
        return True

    def handle_mouse_release(
        self,
        window_pos: QPointF,
    ) -> (
        MoveClipIntent
        | TrimClipStartIntent
        | TrimClipEndIntent
        | RippleTrimClipStartIntent
        | RippleTrimClipEndIntent
        | RollTrimIntent
        | SlipClipIntent
        | SlideClipIntent
        | _BladeSplitRequest
        | None
    ):
        """Translate one release into at most one typed edit intent."""

        state = self._pointer_state
        envelope = self._input_envelope()
        if self._marquee_origin is not None:
            self._release_marquee(_as_qpointf(window_pos), envelope)
            return None
        if self._playhead_pointer is not None:
            self._release_playhead_pointer()
            return None
        if self._blade_pending is not None:
            if envelope is None:
                self._cancel_blade_gesture()
                return None
            return self._release_blade_pending(_as_qpointf(window_pos), envelope)
        if self._marker_pointer is not None:
            if envelope is None:
                self._finish_marker_gesture()
                return None
            return self._release_marker_pointer(_as_qpointf(window_pos), envelope)
        if self._caption_cue_pointer is not None:
            if envelope is None:
                self._cancel_caption_cue_gesture()
                return None
            return self._release_caption_cue_pointer(
                _as_qpointf(window_pos),
                envelope,
            )
        if self._volume_line_pointer is not None:
            if envelope is None:
                self._cancel_volume_line_gesture()
                return None
            return self._release_volume_line_pointer(
                _as_qpointf(window_pos),
                envelope,
            )
        if state is None:
            self._left_press_handled = False
            self._clear_shared_seam_state()
            return None
        if envelope is None:
            self._cancel_pointer_interaction(publish_overlay=False)
            return None

        current_x = _fraction_from_float(_as_qpointf(window_pos).x())
        requested_screen_delta = current_x - state.press_window_x
        if (
            state.mode
            in (
                _PointerMode.MOVE,
                _PointerMode.SLIP,
                _PointerMode.SLIDE,
            )
            and not state.feedback_active
            and _pointer_drag_distance(state, _as_qpointf(window_pos))
            < QApplication.startDragDistance()
        ):
            # ``TE-REQ-056``/``TE-REQ-057``: a Ctrl/Ctrl+Shift body press that
            # never crossed the drag threshold resolves as a multi-select
            # toggle click instead of a slip/slide edit.
            click_selection = state.click_selection
            self._finish_pointer_gesture()
            if click_selection is not None:
                self._publish_selection(click_selection)
            self.update_hover(_as_qpointf(window_pos))
            return None

        if state.mode is _PointerMode.MOVE:
            self._move_drag_window_y = _fraction_from_float(
                _as_qpointf(window_pos).y()
            )
            self._resolve_active_move_target(_as_qpointf(window_pos), envelope)
        delta = self._effective_drag_delta(
            state,
            requested_screen_delta / state.press_scale,
        )
        if state.mode in (_PointerMode.MOVE, _PointerMode.SLIDE):
            delta, proposal = self._snap_move_proposal(state, delta, envelope)
        elif state.mode is _PointerMode.SLIP:
            proposal = None
        else:
            delta, proposal = self._snap_trim_proposal(state, delta, envelope)
        self._set_snap_feedback(proposal)
        resolved_target = None
        no_lane = False
        if state.mode is _PointerMode.MOVE:
            self._update_move_candidate(state, delta, envelope)
            resolved_target = self._move_resolved_target_track_id()
            no_lane = self._hovered_track_id is None
        if state.mode is _PointerMode.MOVE and no_lane:
            # ``TE-REQ-056``: releasing outside every real lane (ruler, gutter,
            # scrollbar or window outside) creates no Move intent at all. The
            # explicit new-Track region resolves to its app-reserved identity.
            intent = None
        else:
            target_changed = (
                resolved_target is not None
                and resolved_target != self._primary_track_id()
            )
            intent = (
                None
                if delta == 0 and not target_changed
                else self._create_pointer_intent(state, delta, envelope)
            )
        bounds = self._active_move_bounds
        if (
            isinstance(intent, MoveClipIntent)
            and bounds is not None
            and bounds.new_track_id is not None
            and intent.target_track_id == bounds.new_track_id
        ):
            self._arm_media_drop_reveal()
        self._finish_pointer_gesture()
        self.update_hover(_as_qpointf(window_pos))
        if isinstance(intent, MoveClipIntent):
            self.move_intent_created.emit(intent)
        elif isinstance(intent, TrimClipStartIntent):
            self.trim_start_intent_created.emit(intent)
        elif isinstance(intent, TrimClipEndIntent):
            self.trim_end_intent_created.emit(intent)
        elif isinstance(intent, RippleTrimClipStartIntent):
            self.ripple_trim_start_intent_created.emit(intent)
        elif isinstance(intent, RippleTrimClipEndIntent):
            self.ripple_trim_end_intent_created.emit(intent)
        elif isinstance(intent, RollTrimIntent):
            self.roll_trim_intent_created.emit(intent)
        elif isinstance(intent, SlipClipIntent):
            self.slip_intent_created.emit(intent)
        elif isinstance(intent, SlideClipIntent):
            self.slide_intent_created.emit(intent)
        return intent

    def cancel_active_drag(self) -> None:
        """Cancel the current pointer gesture without creating an intent."""

        self._cancel_pending_blade()
        self._cancel_pointer_interaction()
        if self._media_drag_context is not None:
            self._cancel_media_drag("cancelled")

    @property
    def media_drag_active(self) -> bool:
        return self._media_drag_context is not None

    def media_drop_preview(self) -> dict[str, object] | None:
        """Return the current immutable placement ghost, if any."""

        if self._media_drop_visual is None:
            return None
        return dict(self._media_drop_visual)

    def media_drop_placement(self) -> object | None:
        """Return the last resolved immutable placement, if any.

        Read-only: it exists so the app-side Diagnostics observer can record
        the exact destination without re-resolving geometry or holding a
        second placement owner.
        """

        return self._media_drop_placement

    def begin_media_drag(self, context: MediaDragIdentity) -> bool:
        """Arm one Media Panel drag for this exact tab and live envelope."""

        if not isinstance(context, MediaDragIdentity):
            raise TypeError("context must be a MediaDragIdentity")
        envelope = self._accepted_render_envelope
        if self._closed or envelope is None or envelope.tab_id != context.tab_id:
            return False
        if self._pointer_state is not None or self._left_press_handled:
            self._cancel_pointer_interaction()
        self._media_drop_reveal = None
        self._media_drag_context = context
        self._media_drop_placement = None
        self._publish_media_drop_visual(None)
        self._set_pointer_cursor(Qt.CursorShape.DragCopyCursor)
        # Reveal the reachable new-Track band for the duration of the drag.
        self._sync_scrollbars(envelope)
        return True

    def update_media_drag_global(self, global_position: QPointF) -> bool:
        """Publish the exact hover placement for one global pointer position."""

        if self._media_drag_context is None:
            return False
        if not isinstance(global_position, QPointF):
            global_position = _as_qpointf(global_position)
        try:
            inside = self.rect().contains(
                self.mapFromGlobal(global_position.toPoint())
            )
        except RuntimeError:
            inside = False
        if not inside:
            self._stop_media_drag_autoscroll()
            self._last_media_drag_window_pos = None
            self._media_drop_placement = None
            self._publish_media_drop_visual(None)
            return False
        window = self._global_to_quick_window(global_position)
        if window is None:
            self._stop_media_drag_autoscroll()
            self._last_media_drag_window_pos = None
            self._media_drop_placement = None
            self._publish_media_drop_visual(None)
            return False
        return self.update_media_drag_window(window)

    def update_media_drag_window(self, window_position: QPointF) -> bool:
        """Publish the hover placement for a point in this leaf's coordinates.

        The Media Panel starts the drag, but once the held pointer crosses into
        the embedded Qt Quick native child window this leaf receives the real
        moves. Both sources resolve to the same immutable placement, so the
        ghost and the commit never depend on which widget owns the pointer.
        """

        if self._media_drag_context is None:
            return False
        if not isinstance(window_position, QPointF):
            window_position = _as_qpointf(window_position)
        self._last_media_drag_window_pos = window_position
        placement = self._resolve_media_drop_placement_at_window(window_position)
        self._media_drop_placement = placement
        self._publish_media_drop_visual(placement)
        self._publish_media_drag_pointer(window_position)
        if self._is_pointer_at_bottom_edge(window_position):
            if self._can_media_drag_autoscroll_down():
                self._start_media_drag_autoscroll()
            else:
                self._stop_media_drag_autoscroll()
        else:
            self._stop_media_drag_autoscroll()
        return placement is not None

    def _is_pointer_at_bottom_edge(self, window_position: QPointF) -> bool:
        """Whether the held pointer sits in the editing canvas bottom scroll zone."""

        layout = self._scrollbar_layout
        quick_view = self._quick_view
        if layout is None or quick_view is None:
            return False
        envelope = self._accepted_render_envelope
        if envelope is None or not envelope.snapshot.tracks:
            return False
        ruler_height = float(envelope.snapshot.ruler.geometry.height)
        inner_width = float(layout.inner_width)
        inner_height = float(layout.inner_height)
        x = float(window_position.x())
        y = float(window_position.y())
        if x < float(_TIMELINE_GUTTER_WIDTH) or x > inner_width:
            return False
        top_bound = max(
            ruler_height,
            inner_height - _MEDIA_DRAG_AUTOSCROLL_EDGE_PX,
        )
        bottom_bound = inner_height + 4.0
        return top_bound <= y <= bottom_bound

    def _can_media_drag_autoscroll_down(self) -> bool:
        """Whether the canvas can still be scrolled down to reveal the band."""

        if (self._media_drag_context is None
                and self._library_drag_global is None):
            return False
        envelope = self._accepted_render_envelope
        layout = self._scrollbar_layout
        if envelope is None or layout is None or not envelope.snapshot.tracks:
            return False
        return envelope.viewport.offset_y < layout.vertical_max_offset

    def _start_media_drag_autoscroll(self) -> None:
        """Start the bounded timer that scrolls down to reveal the new-Track band."""

        if not self._can_media_drag_autoscroll_down():
            return
        if self._media_drag_autoscroll_timer is None:
            self._media_drag_autoscroll_timer = QTimer(self)
            self._media_drag_autoscroll_timer.setInterval(
                _MEDIA_DRAG_AUTOSCROLL_INTERVAL_MS
            )
            self._media_drag_autoscroll_timer.timeout.connect(
                self._on_media_drag_autoscroll_tick
            )
        if not self._media_drag_autoscroll_timer.isActive():
            self._media_drag_autoscroll_timer.start()

    def _stop_media_drag_autoscroll(self) -> None:
        """Stop the drag auto-scroll timer immediately."""

        if (
            self._media_drag_autoscroll_timer is not None
            and self._media_drag_autoscroll_timer.isActive()
        ):
            self._media_drag_autoscroll_timer.stop()

    def _on_media_drag_autoscroll_tick(self) -> None:
        """Advance vertical offset by one bounded step towards vertical_max_offset."""

        if not self._can_media_drag_autoscroll_down():
            self._stop_media_drag_autoscroll()
            return
        envelope = self._accepted_render_envelope
        layout = self._scrollbar_layout
        if envelope is None or layout is None:
            self._stop_media_drag_autoscroll()
            return
        step = Fraction(_MEDIA_DRAG_AUTOSCROLL_STEP_PX, 1)
        next_y = min(
            layout.vertical_max_offset,
            envelope.viewport.offset_y + step,
        )
        framing_inset = self._viewport_framing_inset(envelope)
        payload = self._viewport_payload_from_qt(
            offset=(envelope.viewport.offset_x, next_y),
            logical_viewport_size=(
                Fraction(layout.inner_width),
                Fraction(layout.inner_height),
            ),
            framing_inset_x=framing_inset,
            navigation_end_scene_x=layout.navigation_end_scene_x,
        )
        if payload is None:
            self._stop_media_drag_autoscroll()
            return
        self._emit_viewport_proposal(payload, requires_focus=False)
        accepted = self._accepted_render_envelope
        if (
            accepted is not None
            and accepted.viewport.offset_y >= layout.vertical_max_offset
        ):
            self._stop_media_drag_autoscroll()
        if self._last_media_drag_window_pos is not None:
            pos = self._last_media_drag_window_pos
            placement = self._resolve_media_drop_placement_at_window(pos)
            self._media_drop_placement = placement
            self._publish_media_drop_visual(placement)
        if self._library_drag_global is not None:
            self.library_drag_pointer_moved.emit(self._library_drag_global)

    def update_library_drag_pointer(self, position: QPointF | None) -> None:
        """Share the media edge-scroll owner and timer for library gestures."""
        changed = (self._library_drag_global is None) != (position is None)
        self._library_drag_global = position
        if changed and self._accepted_render_envelope is not None:
            self._sync_scrollbars(self._accepted_render_envelope)
        window_position = (
            self._global_to_quick_window(position) if position is not None
            else None
        )
        if (window_position is not None
                and self._is_pointer_at_bottom_edge(window_position)):
            self._start_media_drag_autoscroll()
        else:
            self._stop_media_drag_autoscroll()

    def _publish_media_drag_pointer(self, window_position: QPointF) -> None:
        """Report the held global pointer while the embedded window owns it.

        Once the Media Panel drag crosses into the embedded Qt Quick native
        window this leaf receives the real moves, so it is the only place that
        knows where the pointer is. The follow-pointer preview consumes this
        fact; placement and commit still come from the same resolver.
        """

        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            origin = quick_view.mapToGlobal(QPoint(0, 0))
        except RuntimeError:
            return
        global_position = QPointF(
            float(origin.x()) + window_position.x(),
            float(origin.y()) + window_position.y(),
        )
        self._last_media_drag_global = global_position
        self.media_drag_pointer_moved.emit(global_position)

    def _report_media_drag_exit(self) -> None:
        """Tell the follow-pointer owner the held pointer left the canvas."""

        global_position = self._last_media_drag_global
        if global_position is None:
            return
        self.media_drag_pointer_moved.emit(global_position)

    def release_media_drag_global(self, global_position: QPointF) -> bool:
        """Commit the one exact placement and clear the ghost.

        Returns whether a typed drop intent was delivered. An unusable lane,
        incompatible component, locked target or collision delivers nothing;
        the owner still makes the final atomic decision.
        """

        self._stop_media_drag_autoscroll()
        context = self._media_drag_context
        if context is None:
            return False
        placement = self._media_drop_release_placement(
            self._resolve_media_drop_placement(global_position)
        )
        return self._commit_media_drag(context, placement)

    def release_media_drag_window(self, window_position: QPointF) -> bool:
        """Commit the one exact placement from this leaf's own pointer release."""

        self._stop_media_drag_autoscroll()
        context = self._media_drag_context
        if context is None:
            return False
        placement = self._media_drop_release_placement(
            self._resolve_media_drop_placement_at_window(window_position)
        )
        return self._commit_media_drag(context, placement)

    def _media_drop_release_placement(
        self,
        fresh: _MediaDropPlacement | None,
    ) -> _MediaDropPlacement | None:
        """Keep one Track-creating release at the exact time its ghost promised.

        ``TE-REQ-117``/``TE-REQ-119``: a Track-creating drop resolves the frame
        time from the pointer position, and the pointer-move path already
        published that exact immutable ``_MediaDropPlacement`` as the ghost.
        The release event can carry a different position for the same canvas
        region (the cross-widget/native-window handoff is owned by the platform),
        so re-deriving the time here would place the Clip somewhere the preview
        never showed. The published Track-creating ghost is reused only while the
        release still resolves the same valid Track-creating target: the release
        keeps owning its own result for an existing lane, for a forbidden or
        blocked target and for a release that leaves the canvas, so a release
        that lands on a real Track never creates a sub-Track by accident.
        """

        if fresh is None:
            return None
        shown = self._media_drop_placement
        if (
            shown is not None
            and shown.new_track
            and shown.valid
            and fresh.new_track
            and fresh.valid
            and shown.track_kind == fresh.track_kind
            and shown.video_band_top == fresh.video_band_top
        ):
            return shown
        return fresh

    def _commit_media_drag(
        self,
        context: MediaDragIdentity,
        placement: _MediaDropPlacement | None,
    ) -> bool:
        """Commit exactly one drop for this drag and invalidate its context."""

        # Both pointer paths (the Media card's held pointer and the embedded
        # Qt Quick native window) funnel through here, so the app-side
        # Diagnostics observer sees one release fact with its exact placement.
        self.media_drop_release_resolved.emit(placement)
        if (
            placement is not None
            and placement.valid
            and placement.new_track
        ):
            # ``TE-REQ-119``: freeze the reached vertical position and the Track
            # set before the drag band is released, so a Track-creating drop
            # does not clamp back to the old content height while its fresh
            # admission and commit are still in flight.
            self._arm_media_drop_reveal()
        if self._end_media_drag_session():
            self.media_drag_finished.emit()
        if placement is None:
            return False
        if not placement.valid:
            if placement.blocker_code is not None:
                self.media_drop_rejected.emit(
                    TargetPatchBlocker.build(
                        placement.blocker_code,
                        track_id=placement.track_id,
                    )
                )
            return False
        self.media_drop_requested.emit(
            context.asset_id,
            placement.track_id,
            placement.at,
            placement.video_band_top,
        )
        return True

    def cancel_media_drag(self, reason: str = "superseded") -> None:
        """Cancel the drag session, its ghost and its context."""

        self._cancel_media_drag(reason)

    def _new_track_band_active(self, *, has_tracks: bool) -> bool:
        """Whether the presentation-only new-Track band is currently reserved.

        The band is active during Media placement or a Clip Move that can
        create a Track, and while release awaits its committed render envelope.
        It is presentation only: it never enters Project, schema or history.
        """

        if not has_tracks:
            return False
        return (
            self._media_drag_context is not None
            or self._library_drag_global is not None
            or self._media_drop_reveal is not None
            or (
                self._active_move_bounds is not None
                and self._active_move_bounds.new_track_id is not None
            )
        )

    def _arm_media_drop_reveal(self) -> None:
        """Freeze the current vertical offset and Track set for one drop."""

        envelope = self._accepted_render_envelope
        if envelope is None or not envelope.snapshot.tracks:
            return
        self._media_drop_reveal = _MediaDropReveal(
            offset_y=envelope.viewport.offset_y,
            track_ids=frozenset(
                track_id
                for track_id in (
                    self._track_track_id(envelope, track)
                    for track in envelope.snapshot.tracks
                )
                if track_id is not None
            ),
        )

    def finish_media_drop_reveal(self) -> bool:
        """Clamp to the accepted content height and reveal a created Track.

        Called by the owning shell once the Media drop gesture is terminal. On
        success the accepted envelope already contains the new Track, so the
        frozen vertical position is clamped against the new ``content_height``
        and the created Track is made visible. On any other outcome the frozen
        position is safely clamped back to the real content height. The reveal
        never changes zoom, the horizontal offset, playhead, selection or
        history.
        """

        reveal = self._media_drop_reveal
        if reveal is None:
            return False
        self._media_drop_reveal = None
        envelope = self._accepted_render_envelope
        if envelope is None or not envelope.snapshot.tracks:
            return False
        layout = self._sync_scrollbars(envelope, schedule_proposal=False)
        new_track_ids = [
            track_id
            for track_id in (
                self._track_track_id(envelope, track)
                for track in envelope.snapshot.tracks
            )
            if track_id is not None and track_id not in reveal.track_ids
        ]
        offset_y = reveal.offset_y
        if new_track_ids:
            inner_height = Fraction(layout.inner_height)
            new_lanes = [
                track
                for track in envelope.snapshot.tracks
                if self._track_track_id(envelope, track) in new_track_ids
            ]
            # A created Media lane joins its own presentation band, so it can
            # appear above or below the frozen window: reveal it in either
            # direction instead of only scrolling down.
            top = min(track.geometry.y for track in new_lanes)
            bottom = max(
                track.geometry.y + track.geometry.height for track in new_lanes
            )
            offset_y = min(offset_y, top)
            offset_y = max(offset_y, bottom - inner_height)
        target_y = min(
            max(Fraction(0), offset_y),
            layout.vertical_max_offset,
        )
        current_y = envelope.viewport.offset_y
        if target_y == current_y:
            if self._scrollbar_layout_needs_proposal(envelope, layout):
                return self._request_viewport_proposal()
            return True
        payload = self._viewport_payload_from_qt(
            offset=(envelope.viewport.offset_x, target_y),
            logical_viewport_size=(
                Fraction(layout.inner_width),
                Fraction(layout.inner_height),
            ),
            framing_inset_x=self._viewport_framing_inset(envelope),
            navigation_end_scene_x=layout.navigation_end_scene_x,
        )
        if payload is None:
            return False
        return self._emit_viewport_proposal(payload, requires_focus=False)

    def _cancel_media_drag(self, reason: str = "superseded") -> None:
        self._media_drop_reveal = None
        if not self._end_media_drag_session():
            return
        self.media_drag_finished.emit()
        self.media_drag_cancelled.emit(reason)

    def _end_media_drag_session(self) -> bool:
        """Clear the armed context, ghost and cursor; report whether it was armed."""

        self._stop_media_drag_autoscroll()
        self._last_media_drag_window_pos = None
        if self._media_drag_context is None and self._media_drop_visual is None:
            return False
        was_active = self._media_drag_context is not None
        self._media_drag_context = None
        self._media_drop_placement = None
        self._last_media_drag_global = None
        self._publish_media_drop_visual(None)
        self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        envelope = self._accepted_render_envelope
        if envelope is not None:
            # Release the drag-time new-Track band again.
            layout = self._sync_scrollbars(envelope, schedule_proposal=False)
            if self._scrollbar_layout_needs_proposal(envelope, layout):
                self._request_viewport_proposal()
        return was_active

    def _global_to_quick_window(self, global_position: QPointF) -> QPointF | None:
        quick_view = self._quick_view
        if quick_view is None:
            return None
        try:
            origin = quick_view.mapToGlobal(QPoint(0, 0))
        except RuntimeError:
            return None
        return QPointF(
            global_position.x() - origin.x(),
            global_position.y() - origin.y(),
        )

    def library_drop_hits(
        self, global_position: QPointF,
    ) -> tuple[tuple[str, Fraction, Fraction], ...]:
        """Return video hit identities and signed distances to their edges.

        Coordinates come from the accepted render envelope, just as media
        placement and pointer editing do. No selection or Project is changed.
        """
        position = self._global_to_quick_window(global_position)
        envelope = self._input_envelope()
        projection = self._render_owner.projection
        if position is None or envelope is None or projection is None:
            return ()
        if not self.rect().contains(
            self.mapFromGlobal(global_position.toPoint())
        ) or position.x() < _TIMELINE_GUTTER_WIDTH:
            return ()
        layout = self._scrollbar_layout
        if (layout is None or position.x() >= layout.inner_width
                or position.y() >= layout.inner_height
                or position.y() < envelope.snapshot.ruler.geometry.height):
            return ()
        hits = []
        for card in reversed(envelope.snapshot.cards):
            if card.role != "video":
                continue
            left, top, width, height = self._card_window_geometry(card, envelope)
            x = _fraction_from_float(position.x())
            y = _fraction_from_float(position.y())
            if top <= y <= top + height and left - 8 <= x <= left + width + 8:
                hits.append((
                    str(projection._resolve_clip_id(card.visual_key)),
                    x - left,
                    x - left - width,
                ))
        return tuple(hits)

    def graphics_drop_position(
        self, global_position: QPointF,
    ) -> tuple[str | None, Time] | None:
        """Resolve a graphics lane or the same blank new-lane region as media."""
        envelope = self._input_envelope()
        projection = self._render_owner.projection
        position = self._global_to_quick_window(global_position)
        if envelope is None or projection is None or position is None:
            return None
        if not self.rect().contains(self.mapFromGlobal(global_position.toPoint())):
            return None
        layout = self._scrollbar_layout
        if (layout is None or position.x() >= layout.inner_width
                or position.y() >= layout.inner_height):
            return None
        if (position.x() < _TIMELINE_GUTTER_WIDTH
                or position.y() < envelope.snapshot.ruler.geometry.height):
            return None
        track_id = self._target_track_at(position, envelope)
        if track_id is None and envelope.snapshot.tracks:
            bottom = max(t.geometry.y + t.geometry.height
                         for t in envelope.snapshot.tracks)
            if position.y() + envelope.viewport_visual.pixel_scroll_y < bottom:
                return None
        content_x = self._marker_content_x_for_window_x(
            _fraction_from_float(position.x()), envelope,
        )
        at = max(Time.zero(), projection._time_for_content_x(content_x))
        if callable(self._media_drop_time):
            at = self._media_drop_time(at, None, True)
        return track_id, at

    def show_graphics_drop_target(
        self, track_id: str | None, at: Time, duration: Time,
    ) -> None:
        """Show the same timed footprint that the object command will create."""
        envelope = self._input_envelope()
        projection = self._render_owner.projection
        view = self._quick_view
        if envelope is None or projection is None or view is None:
            return
        root = view.rootObject()
        if root is None:
            return
        tracks = envelope.snapshot.tracks
        track = next((item for item in tracks
                      if self._track_track_id(envelope, item) == track_id), None)
        visual = envelope.viewport_visual
        top = (track.geometry.y if track is not None else max(
            (item.geometry.y + item.geometry.height for item in tracks),
            default=envelope.snapshot.ruler.geometry.height,
        )) - visual.pixel_scroll_y
        left = (Fraction(_TIMELINE_GUTTER_WIDTH) + visual.framing_inset_x
                + at.to_fraction() * projection._pixels_per_second
                * visual.scale_x - visual.pixel_scroll_x)
        width = duration.to_fraction() * projection._pixels_per_second
        root.setProperty("libraryDropTarget", {
            "x": float(left), "y": float(top),
            "width": float(width * visual.scale_x),
            "height": float(track.geometry.height if track
                            else _EMPTY_TIMELINE_LANE_HEIGHT),
        })

    def show_library_drop_target(
        self,
        clip_id: str | None,
        *,
        edge: str | None = None,
        rejected: bool = False,
    ) -> None:
        """Present a target outline without changing the accepted selection.

        ``rejected`` keeps the same geometry but marks it as an explicit
        refusal (locked Track), so a user never mistakes it for a legal target.
        """
        envelope = self._input_envelope()
        view = self._quick_view
        if view is None or view.rootObject() is None:
            return
        card = (
            self._card_for_clip_id(envelope, clip_id)
            if envelope is not None and clip_id is not None else None
        )
        payload = {}
        if card is not None:
            left, top, width, height = self._card_window_geometry(card, envelope)
            if edge is not None:
                left = left + (width if edge == "end" else 0) - 4
                width = 8
            payload = dict(x=float(left), y=float(top),
                           width=float(width), height=float(height),
                           rejected=bool(rejected))
        root = view.rootObject()
        if root is not None:
            root.setProperty("libraryDropTarget", payload)

    def show_transition_drop_candidate(
        self, candidate: _TransitionDropCandidate | None,
    ) -> None:
        """Previews the exact transition a library drop would commit.

        The accepted envelope remains the only geometry owner: the candidate
        Program range is converted here with the same time-to-pixel mapping the
        cards use, so the previewed coverage and the committed transition can
        never disagree about their span.
        """

        envelope = self._input_envelope()
        projection = self._render_owner.projection
        view = self._quick_view
        if view is None:
            return
        try:
            root = view.rootObject()
        except RuntimeError:
            root = None
        if root is None:
            return
        payload: dict[str, object] = {}
        if (
            envelope is not None
            and projection is not None
            and candidate is not None
        ):
            visual = envelope.viewport_visual
            card = self._card_for_clip_id(envelope, candidate.clip_id)
            pps = Fraction(projection._pixels_per_second)
            left = (
                Fraction(_TIMELINE_GUTTER_WIDTH)
                + visual.framing_inset_x
                + candidate.start.to_fraction() * pps * visual.scale_x
                - visual.pixel_scroll_x
            )
            width = candidate.duration.to_fraction() * pps * visual.scale_x
            cut_x = -1.0
            if candidate.cut is not None:
                cut_x = float(
                    Fraction(_TIMELINE_GUTTER_WIDTH)
                    + visual.framing_inset_x
                    + candidate.cut.to_fraction() * pps * visual.scale_x
                    - visual.pixel_scroll_x
                )
            band_top = 0.0
            band_height = 0.0
            if card is not None:
                top, bottom = _card_overlay_band(
                    card.geometry.y,
                    card.geometry.height,
                    has_video=card.role == "video",
                    has_audio=card.has_audio,
                )
                band_top = float(top) - float(visual.pixel_scroll_y)
                band_height = float(bottom - top)
            payload = {
                "x": float(left),
                "y": band_top,
                "width": float(width),
                "height": band_height,
                "accepted": candidate.accepted,
                "label": candidate.label,
                "edge": candidate.edge,
                "cutX": cut_x,
            }
        if payload != self._qml_transition_drop_candidate:
            root.setProperty("transitionDropCandidate", payload)
            self._qml_transition_drop_candidate = payload

    def _resolve_media_drop_placement(
        self,
        global_position: QPointF,
    ) -> _MediaDropPlacement | None:
        if not isinstance(global_position, QPointF):
            global_position = _as_qpointf(global_position)
        try:
            inside = self.rect().contains(
                self.mapFromGlobal(global_position.toPoint())
            )
        except RuntimeError:
            return None
        if not inside:
            return None
        window = self._global_to_quick_window(global_position)
        if window is None:
            return None
        return self._resolve_media_drop_placement_at_window(window)

    def _resolve_media_drop_placement_at_window(
        self,
        window_position: QPointF,
    ) -> _MediaDropPlacement | None:
        context = self._media_drag_context
        envelope = self._accepted_render_envelope
        projection = self._render_owner.projection
        if context is None or envelope is None or projection is None:
            return None
        if not isinstance(window_position, QPointF):
            window_position = _as_qpointf(window_position)
        quick_view = self._quick_view
        if quick_view is None:
            return None
        try:
            size = quick_view.size()
        except RuntimeError:
            return None
        window_x = _fraction_from_float(window_position.x())
        window_y = _fraction_from_float(window_position.y())
        if not (
            Fraction(0) <= window_x <= size.width()
            and Fraction(0) <= window_y <= size.height()
        ):
            return None
        if window_x < _TIMELINE_GUTTER_WIDTH:
            # The in-window track header / gutter is not an editing-canvas
            # drop region; it must never look like a legal lane.
            return None
        if not envelope.snapshot.tracks and context.timeline_empty:
            return self._resolve_empty_timeline_placement(
                context,
                envelope,
                projection,
                window_x,
                window_y,
            )
        if self._new_track_band_contains(window_x, window_y, envelope):
            return self._resolve_video_band_top_placement(
                context,
                envelope,
                projection,
                window_x,
            )
        track_id = self._target_track_at(window_position, envelope)
        if track_id is None:
            # Not over a real lane: the blank editing canvas below the whole
            # Track stack is the explicit new-Track region (``TE-REQ-115``).
            # Inter-Track decorative gaps are above the last lane and stay
            # unroutable.
            return self._resolve_new_track_placement(
                context,
                envelope,
                projection,
                window_x,
                window_y,
            )
        track = next(
            (
                item
                for item in envelope.snapshot.tracks
                if self._track_track_id(envelope, item) == track_id
            ),
            None,
        )
        if track is None:
            return None
        content_x = self._marker_content_x_for_window_x(
            window_x,
            envelope,
        )
        at = max(Time.zero(), projection._time_for_content_x(content_x))
        if callable(self._media_drop_time):
            # The app owns the single direct-Add time rule; the adapter only
            # supplies the lane it resolved from the view hit so the app can
            # keep a non-main lane at its exact pointer time.
            at = self._media_drop_time(at, track_id, False)
        valid, blocker = self._media_drop_legality(
            context,
            track,
            track_id,
            envelope,
            at,
            projection,
        )
        return _MediaDropPlacement(
            asset_id=context.asset_id,
            track_id=track_id,
            track_kind=track.track_kind,
            at=at,
            track_y=track.geometry.y,
            track_height=track.geometry.height,
            valid=valid,
            blocker_code=blocker,
        )

    def _new_track_band_contains(
        self,
        window_x: Fraction,
        window_y: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        """Whether the pointer is inside the reserved band above the video band.

        ``TE-REQ-156``: the band owns real scene space, so the hit follows the
        projected rectangle exactly and scrolls with the Track stack. It sits
        right of the gutter and below the ruler like every other editing-canvas
        target.
        """

        band = envelope.snapshot.new_track_band
        if band is None:
            return False
        if window_x < _TIMELINE_GUTTER_WIDTH:
            return False
        if window_y < envelope.snapshot.ruler.geometry.height:
            return False
        top = band.y - envelope.viewport_visual.pixel_scroll_y
        return top <= window_y <= top + band.height

    def _resolve_video_band_top_placement(
        self,
        context: MediaDragIdentity,
        envelope: _TimelineRenderEnvelope,
        projection: object,
        window_x: Fraction,
    ) -> _MediaDropPlacement:
        """Resolve a drop on the band that creates a new topmost video Track.

        ``TE-REQ-156``: the zone only creates a video-bearing Media lane, so an
        audio-only drag reports the existing incompatible-target rejection
        instead of changing the audio layout. The horizontal position keeps the
        existing exact frame time rule of a Track-creating drop, and the ghost
        is drawn at the display slot the created lane will really occupy: the
        first video lane, directly under the band. Hover never creates a Track.
        """

        content_x = self._marker_content_x_for_window_x(window_x, envelope)
        at = max(Time.zero(), projection._time_for_content_x(content_x))
        if callable(self._media_drop_time):
            at = self._media_drop_time(at, None, True)
        blocker = context.drop_blocker
        if blocker is None and not (context.has_video and context.video_enabled):
            blocker = TargetPatchBlockerCode.DROP_TARGET_INCOMPATIBLE
        track_y, track_height = _video_band_top_slot_geometry(
            envelope.snapshot.tracks,
            track_height=(
                self._render_owner.projection.track_height
                if self._render_owner.projection is not None
                else _EMPTY_TIMELINE_LANE_HEIGHT
            ),
        )
        return _MediaDropPlacement(
            asset_id=context.asset_id,
            track_id=None,
            track_kind="media",
            at=at,
            track_y=track_y,
            track_height=track_height,
            valid=blocker is None,
            blocker_code=blocker,
            empty_timeline=False,
            new_track=True,
            video_band_top=True,
        )

    def _resolve_new_track_placement(
        self,
        context: MediaDragIdentity,
        envelope: _TimelineRenderEnvelope,
        projection: object,
        window_x: Fraction,
        window_y: Fraction,
    ) -> _MediaDropPlacement | None:
        """Resolve a drop on the new-Track canvas of a non-empty Timeline.

        ``TE-REQ-115``--``TE-REQ-117``: the region is the visible editing canvas
        below the last real lane, right of the gutter and below the ruler.
        Inter-Track gaps stay unroutable because they sit above that bottom
        edge. The ghost is drawn at the position the new Track will actually
        occupy (appended after the whole stack by the existing Track Add
        order), never at the pointer's y, so no pixel y is promised. The lane
        kind and blocker all come from the app ``MediaDragIdentity``
        projection; this resolver only maps the pointer.
        """

        tracks = envelope.snapshot.tracks
        if not tracks:
            return None
        ruler_bottom = envelope.snapshot.ruler.geometry.height
        if window_y < ruler_bottom:
            return None
        scroll_y = envelope.viewport_visual.pixel_scroll_y
        last = tracks[-1]
        stack_bottom = last.geometry.y + last.geometry.height
        if window_y + scroll_y < stack_bottom:
            return None
        track_gap = Fraction(0)
        if len(tracks) >= 2:
            previous = tracks[-2]
            track_gap = last.geometry.y - (
                previous.geometry.y + previous.geometry.height
            )
        lane_kind = _new_track_lane_kind(context)
        ghost_track_y, ghost_height = _new_track_slot_geometry(
            tracks,
            lane_kind,
            track_gap,
            has_video=context.has_video and context.video_enabled,
        )
        content_x = self._marker_content_x_for_window_x(window_x, envelope)
        at = max(Time.zero(), projection._time_for_content_x(content_x))
        if callable(self._media_drop_time):
            # The app rule keeps a new-Track drop at its exact frame time; the
            # ghost must show the same value the commit will use.
            at = self._media_drop_time(at, None, True)
        valid = context.drop_blocker is None
        blocker = context.drop_blocker
        return _MediaDropPlacement(
            asset_id=context.asset_id,
            track_id=None,
            track_kind=lane_kind,
            at=at,
            track_y=ghost_track_y,
            track_height=ghost_height,
            valid=valid,
            blocker_code=blocker,
            empty_timeline=context.timeline_empty,
            new_track=True,
        )

    def _resolve_empty_timeline_placement(
        self,
        context: MediaDragIdentity,
        envelope: _TimelineRenderEnvelope,
        projection: object,
        window_x: Fraction,
        window_y: Fraction,
    ) -> _MediaDropPlacement | None:
        """Resolve a drop on the canvas of a Project with no Tracks.

        ``TE-REQ-052A`` empty-Timeline exception and ``TE-SC-031``: the accept
        region is the real Timeline editing canvas below the ruler, so the time
        ruler, toolbar and other panels never create a Track. The lane kind and
        placeholder geometry only describe the ghost; the app resolver still
        owns which components participate and which Tracks are created. This
        never fires once any Track exists.

        The landing frame marks the first Track at the ruler bottom. The
        held card follows the raw pointer through the shared drag feedback
        projection, so no presentation coordinate reaches the Project.
        """

        ruler_bottom = envelope.snapshot.ruler.geometry.height
        if window_y < ruler_bottom:
            return None
        if window_x < _TIMELINE_GUTTER_WIDTH:
            return None
        # The lane kind only names the ghost placeholder; the app plan still
        # decides which Tracks are created. Without a participating component
        # the ghost is still shown as invalid with its structured blocker.
        lane_kind = _new_track_lane_kind(context)
        content_x = self._marker_content_x_for_window_x(window_x, envelope)
        at = max(Time.zero(), projection._time_for_content_x(content_x))
        if callable(self._media_drop_time):
            # The app rule fixes an empty-Timeline drop at exact ``0`` and
            # owns every other placement time; the landing frame shows it.
            at = self._media_drop_time(at, None, True)
        # The app projection is the single range/participation rule; the ghost
        # is only honest when that projection could actually be placed.
        blocker = context.drop_blocker
        return _MediaDropPlacement(
            asset_id=context.asset_id,
            track_id=None,
            track_kind=lane_kind,
            at=at,
            track_y=envelope.snapshot.ruler.geometry.height,
            track_height=_EMPTY_TIMELINE_LANE_HEIGHT,
            valid=blocker is None,
            blocker_code=blocker,
            empty_timeline=True,
            new_track=True,
        )

    def _media_drop_legality(
        self,
        context: MediaDragIdentity,
        track: _TimelineRenderTrack,
        track_id: str,
        envelope: _TimelineRenderEnvelope,
        at: Time,
        projection: object,
    ) -> tuple[bool, TargetPatchBlockerCode | None]:
        """Project honest hover legality; the owner still decides the commit.

        A v0.5 Project stores one Media Track per composite Clip, so the app
        projected one shared participation/range gate. A hovered Media lane is
        the only direct target; a Subtitle lane is incompatible. The ghost
        never promises a placement the drop resolver would reject (disabled
        participation, unprovable range, locked Track or collision).
        """

        if track.track_kind != "media":
            return False, TargetPatchBlockerCode.DROP_TARGET_INCOMPATIBLE
        if context.drop_blocker is not None:
            return False, context.drop_blocker
        if track.locked:
            return False, TargetPatchBlockerCode.TARGET_LOCKED

        pixels_per_second = projection._pixels_per_second
        start_x = at.to_fraction() * pixels_per_second
        duration = context.duration
        end_x = (
            start_x + 1
            if duration is None or duration <= Time.zero()
            else (at + duration).to_fraction() * pixels_per_second
        )
        # TE-REQ-102: a magnetic main-Track drop inserts at the snapped
        # boundary and pushes every participating item that starts at or after
        # it, so those overlaps are legal; a straddling item still collides.
        # The participating set (the main Media Track plus every
        # ``sync_locked`` Track) and the crossing rule are owned by the app
        # plan and the editing candidate, so the ghost asks that single rule
        # instead of re-deriving participation here.
        magnetic_insert = self.magnetic_track_enabled(
            track_id
        )
        if magnetic_insert and callable(self._media_drop_insert_conflict):
            if self._media_drop_insert_conflict(track_id, at):
                return False, TargetPatchBlockerCode.TARGET_COLLISION
        elif self._track_clips_collide(
            projection,
            envelope,
            track_id,
            start_x,
            end_x,
            magnetic_insert=magnetic_insert,
        ):
            return False, TargetPatchBlockerCode.TARGET_COLLISION
        return True, None

    @staticmethod
    def _track_clips_collide(
        projection: object,
        envelope: _TimelineRenderEnvelope,
        track_id: str,
        start_x: Fraction,
        end_x: Fraction,
        *,
        magnetic_insert: bool,
    ) -> bool:
        """Whether the planned range overlaps an existing Clip on one Track.

        Resolves each rendered Clip's real owning Track through the
        projection's private member map, so a collision is always reported on
        the Track that actually owns the Clip.
        ``magnetic_insert`` skips items that the magnetic insert will displace
        (they start at or after the snapped boundary).
        """

        for clip in envelope.snapshot.clips:
            if projection._member_track_id(clip.visual_key) != track_id:
                continue
            left = clip.geometry.x
            right = clip.geometry.x + clip.geometry.width
            if start_x < right and end_x > left:
                if magnetic_insert and left >= start_x:
                    continue
                return True
        return False

    def _media_drop_visual_payload(
        self,
        placement: _MediaDropPlacement | None,
    ) -> dict[str, object] | None:
        context = self._media_drag_context
        projection = self._render_owner.projection
        if placement is None or context is None or projection is None:
            return None
        pixels_per_second = projection._pixels_per_second
        duration = context.duration
        width = (
            24.0
            if duration is None
            else max(24.0, float(duration.to_fraction()) * pixels_per_second)
        )
        return {
            "active": True,
            "x": float(placement.at.to_fraction() * pixels_per_second),
            "y": float(placement.track_y),
            "width": width,
            "height": float(placement.track_height),
            "valid": placement.valid,
            "label": (
                _empty_timeline_ghost_label(context)
                if placement.empty_timeline
                else context.label
            ),
            "timeLabel": _format_time_label(placement.at),
            # The held card uses the committed Clip's theme tokens. Both
            # values are the app projection:
            # participants come from the frozen ``MediaDragIdentity`` and the
            # lane kind from the resolved placement, never re-derived in QML.
            "themeToken": _media_drop_theme_token(
                placement.track_kind,
                context.video_enabled,
            ),
            "linked": context.video_enabled and context.audio_enabled,
            "trackKind": placement.track_kind,
            "emptyTimeline": placement.empty_timeline,
            "newTrack": placement.new_track,
            "videoBandTop": placement.video_band_top,
            "blockerCode": (
                None
                if placement.blocker_code is None
                else placement.blocker_code.value
            ),
        }

    def _media_drag_visual_payload(self) -> dict[str, object]:
        """Project the held media card independently of its planned landing."""

        payload = self._media_drop_visual_payload(self._media_drop_placement)
        envelope = self._accepted_render_envelope
        position = self._last_media_drag_window_pos
        if payload is None or envelope is None or position is None:
            return {}
        payload["x"] = max(0.0, float(self._marker_content_x_for_window_x(
            _fraction_from_float(position.x()), envelope,
        )))
        payload["y"] = (
            position.y() + float(envelope.viewport_visual.pixel_scroll_y)
        )
        return payload

    def _set_qml_drag_placement_preview(self, root: object) -> None:
        """Publish the same final-position frames for Move and Media Drop."""

        envelope = self._accepted_render_envelope
        frames = (
            self._build_move_placement_preview(envelope)
            if envelope is not None else []
        )
        placement = self._media_drop_visual_payload(self._media_drop_placement)
        if placement is not None and placement["valid"]:
            frames.append({**placement, "visualKey": "media-drag"})
        root.setProperty("dragPlacementPreview", frames)
        root.setProperty("mediaDragVisual", self._media_drag_visual_payload())

    def _publish_card_move_preview(self) -> None:
        """Publish magnetic offsets immediately for a live drag gesture."""

        quick_view = self._quick_view
        envelope = self._accepted_render_envelope
        if quick_view is None or envelope is None:
            return
        try:
            root = quick_view.rootObject()
        except RuntimeError:
            return
        if root is None:
            return
        root.setProperty(
            "cardMovePreview",
            self._build_move_preview_offsets(envelope),
        )

    def _publish_media_drop_visual(
        self,
        placement: _MediaDropPlacement | None,
    ) -> None:
        payload = self._media_drop_visual_payload(placement)
        self._media_drop_visual = payload
        self._publish_card_move_preview()
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                root.setProperty(
                    "placementVisual",
                    {} if payload is None else dict(payload),
                )
                self._set_qml_drag_placement_preview(root)
        except RuntimeError:
            return

    def _set_qml_placement_visual(self, root: object) -> None:
        payload = self._media_drop_visual_payload(self._media_drop_placement)
        self._media_drop_visual = payload
        root.setProperty(
            "placementVisual",
            {} if payload is None else dict(payload),
        )
        self._set_qml_drag_placement_preview(root)

    def _begin_blade_press(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        """Arm one session-only razor press without moving Project state."""

        self._left_press_handled = True
        self._focus_input()
        hit = self._hit_test_at(position, envelope)
        self._hover_hit = None
        target = self._blade_target(hit, envelope, position)
        if target is None:
            # Edge, gap, EOS, locked or unprovable razor targets keep the last
            # legal state: no selection change, no intent and no history.
            self._cancel_pending_blade()
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.CrossCursor)
            return True
        card, clip_id, at = target
        if not self._publish_selection((clip_id,), primary_clip_id=clip_id):
            self._left_press_handled = False
            return False
        current = self._input_envelope()
        if current is None:
            self._left_press_handled = False
            return False
        self._blade_pending = _PendingBlade(
            visual_key=card.visual_key,
            clip_id=clip_id,
            at=at,
            press_window_x=_fraction_from_float(position.x()),
            press_window_y=_fraction_from_float(position.y()),
            correlation=self._blade_correlation(current),
        )
        self._set_pointer_visual()
        self._publish_blade_visual()
        self._set_pointer_cursor(Qt.CursorShape.CrossCursor)
        self._capture_pointer()
        self.drag_active_changed.emit(True)
        return True

    @staticmethod
    def _blade_correlation(
        envelope: _TimelineRenderEnvelope,
    ) -> _BladePressCorrelation:
        return _BladePressCorrelation(
            tab_id=envelope.tab_id,
            session_id=envelope.session_id,
            runtime_id=envelope.runtime_id,
            runtime_generation=envelope.runtime_generation,
            tab_revision=envelope.tab_revision,
            session_revision=envelope.session_revision,
            project_revision=envelope.project_revision,
            runtime_revision=envelope.runtime_revision,
            render_generation=envelope.render_generation,
        )

    @staticmethod
    def _blade_correlation_matches(
        correlation: _BladePressCorrelation,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        return correlation == _TimelineQuickAdapter._blade_correlation(envelope)

    def _blade_target(
        self,
        hit: _PointerHit | None,
        envelope: _TimelineRenderEnvelope,
        position: QPointF,
    ) -> tuple[_TimelineRenderCard, str, Time] | None:
        """Resolve one opaque razor target or reject without side effects."""

        if hit is None or hit.edge is not None:
            return None
        projection = self._render_owner.projection
        if projection is None:
            return None
        card = self._card_for_key(envelope, hit.visual_key)
        if card is None:
            return None
        content_x = self._marker_content_x_for_window_x(
            _fraction_from_float(position.x()),
            envelope,
        )
        left = card.geometry.x
        right = card.geometry.x + card.geometry.width
        if not (left < content_x < right):
            return None
        at = projection._time_for_content_x(content_x)
        card_start = projection._time_for_content_x(left)
        card_end = projection._time_for_content_x(right)
        if not (card_start < at < card_end):
            return None
        if self._card_tracks_locked(envelope, card):
            return None
        try:
            clip_id = str(projection._resolve_clip_id(card.visual_key))
        except (KeyError, TypeError):
            return None
        return card, clip_id, at

    def _card_tracks_locked(
        self,
        envelope: _TimelineRenderEnvelope,
        card: _TimelineRenderCard,
    ) -> bool:
        del envelope
        projection = self._render_owner.projection
        if projection is None:
            return True
        return projection._member_track_locked(card.visual_key)

    def _release_blade_pending(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> _BladeSplitRequest | None:
        pending = self._blade_pending
        self._blade_pending = None
        if pending is None:
            return None
        moved = _pointer_distance_from_anchor(
            pending.press_window_x,
            pending.press_window_y,
            position,
        ) >= QApplication.startDragDistance()
        self._publish_blade_visual()
        self._release_pointer_capture()
        self._set_pointer_cursor(
            Qt.CursorShape.CrossCursor
            if self._blade_enabled
            else Qt.CursorShape.ArrowCursor
        )
        self._left_press_handled = False
        self._hover_hit = None
        self.drag_active_changed.emit(False)
        if moved:
            return None
        # A razor result is only valid for the exact envelope that armed it.
        if not self._blade_correlation_matches(pending.correlation, envelope):
            return None
        card = self._card_for_key(envelope, pending.visual_key)
        if card is None:
            return None
        request = _BladeSplitRequest(
            intent=SplitClipIntent(clip_id=pending.clip_id, at=pending.at),
            correlation=pending.correlation,
        )
        self._last_blade_request = request
        self.split_intent_created.emit(request)
        return request

    def _cancel_pending_blade(self) -> None:
        if self._blade_pending is None and self._blade_visual is None:
            return
        self._blade_pending = None
        self._publish_blade_visual()
        self._set_pointer_cursor(
            Qt.CursorShape.CrossCursor
            if self._blade_enabled
            else Qt.CursorShape.ArrowCursor
        )

    def _cancel_blade_gesture(self) -> bool:
        """Cancel one armed razor press and release its transient capture."""

        if self._blade_pending is None:
            return False
        self._blade_pending = None
        self._publish_blade_visual()
        self._release_pointer_capture()
        self._left_press_handled = False
        self._hover_hit = None
        self._set_pointer_cursor(
            Qt.CursorShape.CrossCursor
            if self._blade_enabled
            else Qt.CursorShape.ArrowCursor
        )
        self.drag_active_changed.emit(False)
        return True

    def _blade_visual_payload(self) -> dict[str, object] | None:
        envelope = self._accepted_render_envelope
        pending = self._blade_pending
        if envelope is None or pending is None:
            return None
        card = self._card_for_key(envelope, pending.visual_key)
        if card is None:
            return None
        projection = self._render_owner.projection
        if projection is None:
            return None
        return {
            "active": True,
            "visualKey": card.visual_key,
            # Project the normalized, frame-aligned hit time so the razor line
            # matches the exact split point rather than the raw press pixel.
            "x": float(
                pending.at.to_fraction() * projection._pixels_per_second
            ),
            "y": float(card.geometry.y),
            "height": float(card.geometry.height),
        }

    def _publish_blade_visual(self) -> None:
        payload = self._blade_visual_payload()
        self._blade_visual = payload
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                root.setProperty(
                    "bladeVisual",
                    {} if payload is None else dict(payload),
                )
        except RuntimeError:
            return

    def _set_qml_blade_visual(self, root: object) -> None:
        payload = self._blade_visual_payload()
        self._blade_visual = payload
        root.setProperty("bladeVisual", {} if payload is None else dict(payload))

    def _primary_track_id(self) -> str | None:
        bounds = self._active_move_bounds
        return None if bounds is None else bounds.primary_track_id

    def _move_resolved_target_track_id(self) -> str | None:
        """Return the exact Track id one release would commit to.

        A legal hovered lane commits to itself. An illegal hovered lane still
        returns the hovered Track so the owner rejects it with a structured
        reason instead of silently dropping the gesture or falling back to a
        neighbouring usable lane. A release that never moved off the primary
        lane keeps the primary Track.
        """

        if self._commit_target_track_id is not None:
            return self._commit_target_track_id
        hovered = self._hovered_track_id
        if hovered is None:
            # No real lane under the pointer: there is no release target at all.
            return None
        primary = self._primary_track_id()
        if primary is None or hovered == primary:
            # Staying on the primary lane keeps the existing same-track intent
            # shape (``target_track_id=None``). Without a press-frozen plan the
            # adapter only knows one lane and stays in the same-track shape.
            return None
        return hovered

    def _set_timeline_rejection_feedback(
        self,
        clip_id: str | None,
        code: str | None,
        *,
        from_drag: bool = False,
    ) -> bool:
        if not isinstance(clip_id, str) or not clip_id or not isinstance(code, str):
            return False
        if not code:
            return False
        projection = self._render_owner.projection
        envelope = self._input_envelope()
        if projection is None or envelope is None:
            return False
        try:
            visual_key = projection._resolve_visual_key(clip_id)
        except (KeyError, TypeError):
            return False
        if self._card_for_key(envelope, visual_key) is None:
            return False
        self._rejection_visual = {"visualKey": visual_key, "code": code}
        self._rejection_from_drag = bool(from_drag)
        self._publish_rejection_visual()
        return True

    def _clear_timeline_rejection_feedback(self) -> None:
        self._rejection_visual = None
        self._rejection_from_drag = False
        self._publish_rejection_visual()

    def _set_viewport_feedback(self, message: str) -> None:
        if not isinstance(message, str) or not message:
            raise ValueError("viewport feedback must be a non-empty string")
        self._last_viewport_feedback = message
        self.viewport_feedback.emit(message)

    def _set_active_move_bounds(
        self,
        *,
        clip_id: str,
        primary_track_id: str | None = None,
        target_track_ids: tuple[str, ...] = (),
        new_track_id: str | None = None,
        new_track_kind: str | None = None,
    ) -> bool:
        state = self._pointer_state
        projection = self._render_owner.projection
        if state is None or projection is None:
            return False
        try:
            resolved_clip_id = projection._resolve_clip_id(state.visual_key)
        except (KeyError, TypeError):
            return False
        if resolved_clip_id != clip_id:
            return False
        if state.mode is not _PointerMode.MOVE:
            return True
        resolved_targets = frozenset(
            track_id
            for track_id in (
                primary_track_id,
                *target_track_ids,
            )
            if isinstance(track_id, str) and track_id
        )
        self._active_move_bounds = _ActiveMoveBounds(
            clip_id=clip_id,
            primary_track_id=primary_track_id,
            target_track_ids=resolved_targets,
            new_track_id=new_track_id,
            new_track_kind=new_track_kind,
        )
        self._hovered_track_id = primary_track_id
        self._commit_target_track_id = primary_track_id
        self._move_drag_window_y = None
        if (
            new_track_id is not None
            and self._accepted_render_envelope is not None
        ):
            self._sync_scrollbars(self._accepted_render_envelope)
        return True

    def _set_active_trim_bounds(
        self,
        *,
        clip_id: str,
        start_min: Time,
        start_max: Time,
        end_min: Time,
        end_max: Time | None,
    ) -> bool:
        state = self._pointer_state
        projection = self._render_owner.projection
        if state is None or projection is None:
            return False
        try:
            resolved_clip_id = projection._resolve_clip_id(state.visual_key)
        except (KeyError, TypeError):
            return False
        if resolved_clip_id != clip_id:
            return False
        if state.mode not in (
            _PointerMode.TRIM_START,
            _PointerMode.TRIM_END,
        ):
            return True
        self._active_trim_bounds = _ActiveTrimBounds(
            clip_id=clip_id,
            start_min=start_min,
            start_max=start_max,
            end_min=end_min,
            end_max=end_max,
        )
        return True

    def _set_active_ripple_trim_bounds(
        self,
        *,
        clip_id: str,
        start_min: Time,
        start_max: Time,
        end_min: Time,
        end_max: Time | None,
    ) -> bool:
        state = self._pointer_state
        projection = self._render_owner.projection
        if state is None or projection is None:
            return False
        try:
            resolved_clip_id = projection._resolve_clip_id(state.visual_key)
        except (KeyError, TypeError):
            return False
        if resolved_clip_id != clip_id:
            return False
        if not state.mode.is_ripple:
            return True
        self._active_ripple_trim_bounds = _ActiveRippleTrimBounds(
            clip_id=clip_id,
            start_min=start_min,
            start_max=start_max,
            end_min=end_min,
            end_max=end_max,
        )
        return True

    def _set_active_roll_trim_bounds(
        self,
        *,
        clip_id: str,
        right_clip_id: str,
        delta_min: Time,
        delta_max: Time,
    ) -> bool:
        state = self._pointer_state
        projection = self._render_owner.projection
        if state is None or projection is None:
            return False
        if state.mode is not _PointerMode.ROLL_TRIM:
            return True
        try:
            resolved_clip_id = projection._resolve_clip_id(state.visual_key)
        except (KeyError, TypeError):
            return False
        if resolved_clip_id != clip_id:
            return False
        self._active_roll_trim_bounds = _ActiveRollTrimBounds(
            clip_id=clip_id,
            right_clip_id=right_clip_id,
            delta_min=delta_min,
            delta_max=delta_max,
        )
        return True

    def _set_active_slip_bounds(
        self,
        *,
        clip_id: str,
        delta_min: Time,
        delta_max: Time | None,
    ) -> bool:
        state = self._pointer_state
        projection = self._render_owner.projection
        if state is None or projection is None:
            return False
        if state.mode is not _PointerMode.SLIP:
            return True
        try:
            resolved_clip_id = projection._resolve_clip_id(state.visual_key)
        except (KeyError, TypeError):
            return False
        if resolved_clip_id != clip_id:
            return False
        self._active_slip_bounds = _ActiveSlipBounds(
            clip_id=clip_id,
            delta_min=delta_min,
            delta_max=delta_max,
        )
        return True

    def _set_active_slide_bounds(
        self,
        *,
        clip_id: str,
        delta_min: Time,
        delta_max: Time,
        left_clip_ids: tuple[str, ...],
        right_clip_ids: tuple[str, ...],
    ) -> bool:
        state = self._pointer_state
        projection = self._render_owner.projection
        if state is None or projection is None:
            return False
        if state.mode is not _PointerMode.SLIDE:
            return True
        try:
            resolved_clip_id = projection._resolve_clip_id(state.visual_key)
        except (KeyError, TypeError):
            return False
        if resolved_clip_id != clip_id:
            return False
        self._active_slide_bounds = _ActiveSlideBounds(
            clip_id=clip_id,
            delta_min=delta_min,
            delta_max=delta_max,
            left_clip_ids=tuple(str(value) for value in left_clip_ids),
            right_clip_ids=tuple(str(value) for value in right_clip_ids),
        )
        return True

    def update_hover(self, window_pos: QPointF) -> Qt.CursorShape:
        """Update opaque pointer feedback without changing owner state."""

        self._last_pointer_window_x = _fraction_from_float(window_pos.x())
        if (
            self._pointer_state is not None
            or self._caption_cue_pointer is not None
            or self._volume_line_pointer is not None
        ):
            if self._volume_line_pointer is not None:
                cursor = Qt.CursorShape.SizeVerCursor
            elif (
                self._pointer_state is not None
                and self._pointer_state.mode is _PointerMode.MOVE
            ) or (
                self._caption_cue_pointer is not None
                and self._caption_cue_pointer.mode == "move"
            ):
                cursor = Qt.CursorShape.SizeAllCursor
            else:
                cursor = Qt.CursorShape.SizeHorCursor
            self._set_pointer_cursor(cursor)
            return cursor
        envelope = self._input_envelope()
        if envelope is None:
            self._hover_hit = None
            self._hover_caption_cue_key = None
            self._set_hover_volume_line(None)
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return Qt.CursorShape.ArrowCursor
        if (
            self._marker_hit_at(_as_qpointf(window_pos), envelope) is not None
            or self._playhead_body_hit_at(_as_qpointf(window_pos), envelope)
        ):
            self._hover_hit = None
            self._hover_caption_cue_key = None
            self._set_hover_volume_line(None)
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.SizeHorCursor)
            return Qt.CursorShape.SizeHorCursor
        volume_hit = self._volume_line_at(_as_qpointf(window_pos), envelope)
        if volume_hit is not None:
            # The volume line is the innermost precise target of a card, so it
            # resolves before the card body and before a placed transition
            # block that covers the same area.
            card, line = volume_hit
            projection = self._render_owner.projection
            locked = projection is not None and (
                projection._member_track_locked(card.visual_key)
            )
            self._hover_hit = None
            self._hover_caption_cue_key = None
            self._set_hover_volume_line(
                None if locked else line.element_visual_key
            )
            self._set_pointer_visual()
            cursor = (
                Qt.CursorShape.ArrowCursor
                if locked
                else Qt.CursorShape.SizeVerCursor
            )
            self._set_pointer_cursor(cursor)
            return cursor
        self._set_hover_volume_line(None)
        cue_hit = self._caption_cue_hit_at(_as_qpointf(window_pos), envelope)
        if cue_hit is not None:
            # A locked Caption Track still shows its cues and their truthful
            # non-editable cursor instead of pretending to be a trim lane.
            self._hover_hit = None
            self._hover_caption_cue_key = cue_hit.visual_key
            self._set_pointer_visual()
            cursor = (
                Qt.CursorShape.ArrowCursor
                if cue_hit.mode == "move" or cue_hit.locked
                else Qt.CursorShape.SizeHorCursor
            )
            self._set_pointer_cursor(cursor)
            return cursor
        self._hover_caption_cue_key = None
        self._hover_hit = self._hit_test_at(_as_qpointf(window_pos), envelope)
        if self._blade_enabled:
            self._hover_hit = None
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.CrossCursor)
            return Qt.CursorShape.CrossCursor
        cursor = (
            Qt.CursorShape.SizeHorCursor
            if self._hover_hit is not None and self._hover_hit.edge is not None
            else Qt.CursorShape.ArrowCursor
        )
        self._set_pointer_visual()
        self._set_pointer_cursor(cursor)
        return cursor

    def _advanced_body_press(
        self,
        visual_key: str,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[tuple[str, ...], str | None, tuple[str, ...] | None]:
        """Resolve the press-time selection for a Ctrl/Ctrl+Shift body gesture.

        ``TE-REQ-056``/``TE-REQ-057A``/``TE-REQ-057B``: Ctrl/Ctrl+Shift on a
        card body is both the multi-select toggle and the slip/slide modifier.
        The drag binding is built from the press-time selection, so the pointer
        primary must stay inside the selection closure whether or not the card
        was selected before the press; otherwise the toggle-off half of a click
        would cancel the whole gesture. A press that never crosses the drag
        threshold still resolves as the toggle click on release.
        """

        projection = self._render_owner.projection
        if projection is None:
            return (), None, None
        card = self._card_for_key(envelope, visual_key)
        if card is None:
            return (), None, None
        primary_clip_id = str(
            projection._resolve_clip_id(card.visual_key)
        )
        current = list(self._selected_clip_ids)
        if primary_clip_id in current:
            click_selection = tuple(
                clip_id
                for clip_id in current
                if clip_id != primary_clip_id
            )
            return tuple(current), primary_clip_id, click_selection
        gesture_selection = (*current, primary_clip_id)
        return gesture_selection, primary_clip_id, None

    def _marquee_rect(self, position: QPointF) -> QRectF:
        origin = self._marquee_origin
        assert origin is not None
        layout = self._scrollbar_layout
        envelope = self._marquee_envelope
        assert layout is not None and envelope is not None
        bounds = QRectF(
            float(_TIMELINE_GUTTER_WIDTH),
            float(envelope.snapshot.ruler.geometry.height),
            float(layout.inner_width - _TIMELINE_GUTTER_WIDTH),
            float(layout.inner_height - envelope.snapshot.ruler.geometry.height),
        )
        return QRectF(origin, position).normalized().intersected(bounds)

    def _show_marquee(self, position: QPointF) -> None:
        rect = self._marquee_rect(position)
        root = self._quick_view.rootObject()
        root.setProperty("selectionMarquee", {
            "x": rect.x(), "y": rect.y(),
            "width": rect.width(), "height": rect.height(),
        })

    def _clear_marquee(self) -> None:
        if self._marquee_origin is None:
            return
        self._marquee_origin = None
        self._marquee_envelope = None
        self._left_press_handled = False
        if self._quick_view is not None:
            root = self._quick_view.rootObject()
            if root is not None:
                root.setProperty("selectionMarquee", {})
        self._release_pointer_capture()
        self.selection_gesture_changed.emit(False)

    def _release_marquee(
        self, position: QPointF, envelope: _TimelineRenderEnvelope | None,
    ) -> None:
        projection = self._render_owner.projection
        if envelope is None or projection is None:
            self._clear_marquee()
            return
        rect = self._marquee_rect(position)
        origin = self._marquee_origin
        moved = (position - origin).manhattanLength()
        selected = list(self._selected_clip_ids) if self._marquee_additive else []
        if moved >= QApplication.startDragDistance():
            for card in envelope.snapshot.cards:
                geometry = self._card_window_geometry(card, envelope)
                if rect.intersects(QRectF(*(float(v) for v in geometry))):
                    clip_id = str(projection._resolve_clip_id(card.visual_key))
                    if clip_id not in selected:
                        selected.append(clip_id)
        self._clear_marquee()
        self._publish_selection(tuple(selected))

    def _selection_after_press(
        self,
        visual_key: str,
        modifiers: Qt.KeyboardModifier,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[tuple[str, ...], str | None]:
        projection = self._render_owner.projection
        if projection is None:
            return (), None
        card = self._card_for_key(envelope, visual_key)
        if card is None:
            return (), None
        primary_clip_id = str(
            projection._resolve_clip_id(card.visual_key)
        )
        selected = list(self._selected_clip_ids)
        if _quick_selection_modifier_active(modifiers):
            if primary_clip_id in selected:
                selected.remove(primary_clip_id)
            else:
                selected.append(primary_clip_id)
        elif primary_clip_id not in selected:
            selected = [primary_clip_id]
        next_primary = (
            primary_clip_id
            if primary_clip_id in selected
            else (selected[-1] if selected else None)
        )
        return tuple(selected), next_primary

    def _publish_selection(
        self,
        selected_clip_ids: tuple[str, ...],
        *,
        primary_clip_id: str | None = None,
    ) -> bool:
        if not isinstance(selected_clip_ids, tuple):
            raise TypeError("selected_clip_ids must be a tuple")
        projection = self._render_owner.projection
        envelope = self._input_envelope()
        if projection is None or envelope is None:
            return False
        normalized_ids = tuple(str(value) for value in selected_clip_ids)
        selection_visual = _selection_visual(
            projection,
            selected_clip_ids=normalized_ids,
            primary_clip_id=primary_clip_id,
        )
        if selection_visual is None:
            return False
        next_primary = primary_clip_id
        if next_primary is None and normalized_ids:
            next_primary = (
                self._selected_clip_id
                if self._selected_clip_id in normalized_ids
                else normalized_ids[-1]
            )
        ordered_ids = normalized_ids
        if next_primary is not None and next_primary in normalized_ids:
            ordered_ids = (next_primary,) + tuple(
                value for value in normalized_ids if value != next_primary
            )
        if not self._publish_drag_overlay(
            envelope.drag_overlay,
            selection_visual=selection_visual,
            selection_identity=(ordered_ids, next_primary),
        ):
            self._sync_selected_clip_id(envelope)
            return False
        self._selected_clip_ids = ordered_ids
        self._set_selected_clip_id(next_primary)
        self.selection_changed.emit(ordered_ids)
        return True

    def _set_selected_clip_id(self, clip_id: str | None) -> None:
        if self._selected_clip_id == clip_id:
            return
        self._selected_clip_id = clip_id
        self.selected_clip_id_changed.emit(clip_id)

    def _selection_pointer_ids(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[str, ...]:
        projection = self._render_owner.projection
        if projection is None:
            return ()
        values: list[str] = []
        for visual in envelope.selection_visual.clips:
            try:
                values.append(
                    str(projection._resolve_clip_id(visual.visual_key))
                )
            except (KeyError, TypeError):
                continue
        return tuple(values)

    def _sync_selected_clip_id(self, envelope: _TimelineRenderEnvelope) -> None:
        selected = self._selection_pointer_ids(envelope)
        self._selected_clip_ids = selected
        projection = self._render_owner.projection
        primary = next(
            (
                visual.visual_key
                for visual in envelope.selection_visual.clips
                if "primary" in visual.tokens
            ),
            None,
        )
        if projection is None or primary is None:
            self._selected_clip_id = None
            return
        try:
            self._selected_clip_id = str(projection._resolve_clip_id(primary))
        except (KeyError, TypeError):
            self._selected_clip_id = None

    def _selection_identity_payload(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[tuple[str, ...], str | None]:
        del envelope
        selected = self._selected_clip_ids
        primary = self._selected_clip_id
        if primary not in selected:
            primary = None if not selected else selected[0]
        return selected, primary

    def _card_for_key(
        self,
        envelope: _TimelineRenderEnvelope,
        visual_key: str,
    ) -> _TimelineRenderCard | None:
        return next(
            (
                card
                for card in envelope.snapshot.cards
                if card.visual_key == visual_key
            ),
            None,
        )

    def _card_window_geometry(
        self,
        card: _TimelineRenderCard,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[Fraction, Fraction, Fraction, Fraction]:
        visual = envelope.viewport_visual
        scale = visual.scale_x
        return (
            _TIMELINE_GUTTER_WIDTH
            + visual.framing_inset_x
            + card.geometry.x * scale
            - visual.pixel_scroll_x,
            card.geometry.y - visual.pixel_scroll_y,
            card.geometry.width * scale,
            card.geometry.height,
        )

    def _track_track_id(
        self,
        envelope: _TimelineRenderEnvelope,
        track: _TimelineRenderTrack,
    ) -> str | None:
        del envelope
        projection = self._render_owner.projection
        if projection is None:
            return None
        try:
            return str(projection._resolve_track_target(track.visual_key).track_id)
        except (KeyError, TypeError):
            return None

    def _target_track_at(
        self,
        window_pos: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> str | None:
        """Resolve the visible lane under the pointer to its opaque Track id.

        ``TE-REQ-056``: only a point inside the real editing canvas routes to a
        Track. The ruler, the track header/gutter, the horizontal/vertical
        scrollbar area, the blank canvas outside every lane and anything outside
        the leaf surface are not drop lanes and return ``None``.
        """

        quick_view = self._quick_view
        if quick_view is None:
            return None
        try:
            size = quick_view.size()
        except RuntimeError:
            return None
        current_x = _fraction_from_float(window_pos.x())
        current_y = _fraction_from_float(window_pos.y())
        if not (
            Fraction(0) <= current_x <= Fraction(size.width())
            and Fraction(0) <= current_y <= Fraction(size.height())
        ):
            return None
        if current_x < _TIMELINE_GUTTER_WIDTH:
            return None
        if current_y < envelope.snapshot.ruler.geometry.height:
            return None
        visual = envelope.viewport_visual
        for track in envelope.snapshot.tracks:
            top = track.geometry.y - visual.pixel_scroll_y
            if top <= current_y <= top + track.geometry.height:
                return self._track_track_id(envelope, track)
        return None

    def _resolve_active_move_target(
        self,
        window_pos: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> str | None:
        """Resolve the real lane under the pointer, if any.

        ``TE-REQ-056``: the hovered lane is decided only by the pointer hit and
        may be an incompatible, locked or colliding lane. It never silently
        falls back to the last legal lane; the commit candidate is evaluated
        separately against the exact pointer time. A pointer that is not over a
        real editing lane or the explicit new-Track region clears the hovered
        lane instead of keeping the last one. The new-Track identity is issued
        by the same app binding that validates and commits the final Move.
        """

        resolved = self._target_track_at(window_pos, envelope)
        bounds = self._active_move_bounds
        view = self._quick_view
        if (
            resolved is None
            and bounds is not None
            and bounds.new_track_id is not None
            and view is not None
            and envelope.snapshot.tracks
        ):
            bottom = max(
                track.geometry.y + track.geometry.height
                for track in envelope.snapshot.tracks
            ) - envelope.viewport_visual.pixel_scroll_y
            if (
                _TIMELINE_GUTTER_WIDTH <= window_pos.x() < view.width()
                and max(bottom, envelope.snapshot.ruler.geometry.height)
                < window_pos.y() < view.height()
            ):
                resolved = bounds.new_track_id
        self._hovered_track_id = resolved
        return resolved

    def _update_move_candidate(
        self,
        state: _PointerState,
        delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> str | None:
        """Evaluate the exact release candidate for the current pointer.

        ``TE-REQ-056``: the transient visual follows the raw pointer, but the
        commit candidate is the app-owned final-state result for the hovered
        Track at the exact frame time. A blocked candidate clears the commit
        target and reuses the existing rejection visual; moving back into a
        legal range restores the candidate. This never mutates Project,
        history, dirty or revision.
        """

        bounds = self._active_move_bounds
        projection = self._render_owner.projection
        card = self._card_for_key(envelope, state.visual_key)
        if bounds is None or projection is None or card is None:
            self._commit_target_track_id = None
            self._clear_move_preview()
            return None
        target_track_id = self._hovered_track_id
        clip_id = str(projection._resolve_clip_id(state.visual_key))
        if target_track_id is None:
            # ``TE-REQ-056``: no real lane under the pointer means no candidate
            # and no release target, never a fallback to the source Track.
            self._commit_target_track_id = None
            self._clear_move_preview()
            self._publish_move_candidate_feedback(clip_id, None)
            return None
        new_start = projection._time_for_content_x(card.geometry.x + delta)
        candidate = (
            self._move_candidate(target_track_id, new_start)
            if callable(self._move_candidate)
            else None
        )
        if candidate is None:
            # A candidate the owner cannot evaluate is not a legal result.
            self._commit_target_track_id = None
            self._clear_move_preview()
            self._publish_move_candidate_feedback(clip_id, None)
            return None
        code = getattr(candidate, "blocker", None)
        if code is None:
            self._commit_target_track_id = target_track_id
            self._set_move_preview(candidate, target_track_id)
        else:
            self._commit_target_track_id = None
            self._clear_move_preview()
        self._publish_move_candidate_feedback(clip_id, code)
        return code

    def _set_move_preview(self, candidate: object, target_track_id: str) -> None:
        """Retain the exact app candidate's final layout for the preview."""

        operation = getattr(candidate, "operation", None)
        moves = getattr(operation, "moves", None)
        if not moves:
            self._clear_move_preview()
            return
        self._move_preview_moves = tuple(moves)
        self._move_preview_track_id = target_track_id

    def _clear_move_preview(self) -> None:
        self._move_preview_moves = ()
        self._move_preview_track_id = None

    def _build_move_placement_preview(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> list[dict[str, object]]:
        """Project selected Clips at the app candidate's final positions."""

        state = self._pointer_state
        projection = self._render_owner.projection
        if (
            state is None
            or state.mode is not _PointerMode.MOVE
            or not state.feedback_active
            or projection is None
            or self._commit_target_track_id is None
        ):
            return []
        selected = set(self._selected_clip_ids) or {
            str(projection._resolve_clip_id(state.visual_key))
        }
        bounds = self._active_move_bounds
        preview: list[dict[str, object]] = []
        for move in self._move_preview_moves:
            if str(move.clip_id) not in selected:
                continue
            visual_key = str(projection._resolve_visual_key(move.clip_id))
            card = self._card_for_key(envelope, visual_key)
            if card is None:
                continue
            target = next(
                (
                    track for track in envelope.snapshot.tracks
                    if self._track_track_id(envelope, track)
                    == str(move.target_track_id)
                ),
                None,
            )
            new_track = (
                bounds is not None
                and str(move.target_track_id) == bounds.new_track_id
            )
            if target is not None:
                y = target.geometry.y
                height = target.geometry.height
            elif new_track:
                tracks = envelope.snapshot.tracks
                gap = (
                    tracks[-1].geometry.y - tracks[-2].geometry.y
                    - tracks[-2].geometry.height
                    if len(tracks) > 1 else Fraction(0)
                )
                y, height = _new_track_slot_geometry(
                    tracks,
                    bounds.new_track_kind,
                    gap,
                    has_video=card.role == "video",
                )
            else:
                continue
            preview.append({
                "visualKey": visual_key,
                "x": float(
                    move.at.to_fraction() * projection._pixels_per_second
                ),
                "y": float(y),
                "width": float(card.geometry.width),
                "height": float(height),
                "newTrack": new_track,
            })
        return preview

    def _build_move_preview_offsets(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> dict[str, object]:
        """Presentation-only offset for the Clips the magnetic insert displaces.

        The target geometry is read straight from the app candidate's exact
        ``MoveClipsEdit`` (the same final-state plan the release commits), so
        the preview and the committed target-Track layout are value-identical.
        The leaf moves the *real* displaced card by this content-space delta
        instead of drawing a second translucent block, so the user sees the
        following cards reorder to their final positions. The dragged
        selection is drawn by the move ghost instead, and a move out of the
        main Track never previews source-Track compaction (the two-phase
        feedback exception); only target-Track moves are shown.
        """

        placement = self._media_drop_placement
        context = self._media_drag_context
        media_preview_active = (
            placement is not None
            and placement.valid
            and context is not None
            and placement.track_id is not None
            and self.magnetic_track_enabled(placement.track_id)
            and context.duration is not None
            and context.duration > Time.zero()
            and callable(self._media_drop_insert_moves)
        )
        if not self._move_preview_moves and not media_preview_active:
            return {}
        projection = self._render_owner.projection
        if projection is None:
            return {}
        selected = set(self._selected_clip_ids)
        pixels_per_second = projection._pixels_per_second
        preview: dict[str, object] = {}
        if self._move_preview_track_id is not None:
            for move in self._move_preview_moves:
                clip_id = getattr(move, "clip_id", None)
                if clip_id is None or clip_id in selected:
                    continue
                if getattr(move, "target_track_id", None) != self._move_preview_track_id:
                    continue
                try:
                    visual_key = str(projection._resolve_visual_key(clip_id))
                except (KeyError, TypeError):
                    continue
                if visual_key in preview:
                    continue
                card = self._card_for_key(envelope, visual_key)
                if card is None:
                    continue
                at = getattr(move, "at", None)
                if at is None:
                    continue
                target_x = at.to_fraction() * pixels_per_second
                preview[visual_key] = {
                    "x": float(target_x - card.geometry.x),
                    "y": 0.0,
                }

        # Media Panel insertion has no existing MoveClipsEdit until release,
        # but its magnetic placement still has to show the same final spacing
        # while the pointer is held. Shift the rendered cards at or after the
        # insertion boundary by the incoming composite Clip duration.
        if media_preview_active:
            moves = self._media_drop_insert_moves(
                placement.track_id, placement.at, context.duration,
            )
            for move in moves:
                key = str(projection._resolve_visual_key(move.clip_id))
                card = self._card_for_key(envelope, key)
                if card is not None:
                    preview[key] = {
                        "x": float(
                            move.at.to_fraction() * pixels_per_second
                            - card.geometry.x
                        ),
                        "y": 0.0,
                    }
        return preview

    def _publish_move_candidate_feedback(
        self,
        clip_id: str,
        code: str | None,
    ) -> None:
        """Project the current candidate rejection onto the feedback leaf."""

        if code is None:
            if self._rejection_from_drag:
                self._clear_timeline_rejection_feedback()
            return
        self._set_timeline_rejection_feedback(
            clip_id,
            code,
            from_drag=True,
        )

    def _marker_window_x(
        self,
        marker: _TimelineRenderMarker,
        envelope: _TimelineRenderEnvelope,
    ) -> Fraction:
        visual = envelope.viewport_visual
        return (
            _TIMELINE_GUTTER_WIDTH
            + visual.framing_inset_x
            + marker.content_x * visual.scale_x
            - visual.pixel_scroll_x
        )

    def _marker_hit_at(
        self,
        window_pos: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> _TimelineRenderMarker | None:
        """Resolve the nearest visible marker pin under a pointer position."""

        ruler_height = envelope.snapshot.ruler.geometry.height
        window_y = _fraction_from_float(window_pos.y())
        if window_y < 0 or window_y > ruler_height:
            return None
        current_x = _fraction_from_float(window_pos.x())
        best: _TimelineRenderMarker | None = None
        best_distance: Fraction | None = None
        for marker in envelope.snapshot.markers:
            distance = abs(current_x - self._marker_window_x(marker, envelope))
            if distance > _MARKER_HIT_HALF_WIDTH:
                continue
            if best_distance is None or distance < best_distance:
                best = marker
                best_distance = distance
        return best

    def _marker_content_x_for_window_x(
        self,
        window_x: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> Fraction:
        visual = envelope.viewport_visual
        return (
            window_x
            - _TIMELINE_GUTTER_WIDTH
            - visual.framing_inset_x
            + visual.pixel_scroll_x
        ) / visual.scale_x

    def _time_for_window_x(
        self,
        window_x: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> Time | None:
        """Resolve one pointer x to an exact, normalized Sequence time."""

        projection = self._render_owner.projection
        if projection is None:
            return None
        content_x = max(
            Fraction(0),
            self._marker_content_x_for_window_x(window_x, envelope),
        )
        return projection._time_for_content_x(content_x)

    def _ruler_navigation_time(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> Time | None:
        """Resolve navigation on the ruler or visible playhead body line."""

        ruler_height = envelope.snapshot.ruler.geometry.height
        window_y = _fraction_from_float(position.y())
        if window_y < 0 or (
            window_y > ruler_height
            and not self._playhead_body_hit_at(position, envelope)
        ):
            return None
        window_x = _fraction_from_float(position.x())
        if window_x < _TIMELINE_GUTTER_WIDTH:
            return None
        return self._time_for_window_x(window_x, envelope)

    def _playhead_body_hit_at(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        """Hit the visible line, excluding scrollbars, gutter and trim grips."""

        x = _fraction_from_float(position.x())
        y = _fraction_from_float(position.y())
        layout = self._scrollbar_layout
        if not (
            _TIMELINE_GUTTER_WIDTH <= x < layout.inner_width
            and envelope.snapshot.ruler.geometry.height
            < y < layout.inner_height
        ):
            return False
        line_x = self._playhead_window_x(envelope)
        if not (
            _TIMELINE_GUTTER_WIDTH <= line_x < layout.inner_width
            and abs(x - line_x) <= _PLAYHEAD_LINE_HIT_HALF_WIDTH
        ):
            return False
        hit = self._hit_test_at(position, envelope)
        if hit is not None and hit.edge is not None:
            return False
        # Track objects (Caption cues and Title/Graphics objects) are drawn on
        # their own lane rectangles and are interactive in their own right: a
        # press inside such a rectangle belongs to that object, never to the
        # thin playhead line that happens to cross it. Without this the playhead
        # line silently stole every press on an object whose rectangle starts at
        # (or near) the current playhead time.
        return self._caption_cue_hit_at(position, envelope) is None

    def _playhead_window_x(self, envelope: _TimelineRenderEnvelope) -> Fraction:
        """Return the exact playhead center in logical window coordinates."""

        visual = envelope.viewport_visual
        return (
            _TIMELINE_GUTTER_WIDTH
            + visual.framing_inset_x
            + envelope.snapshot.playhead.line_geometry.x * visual.scale_x
            - visual.pixel_scroll_x
        )

    def arm_playhead_follow(self) -> None:
        """Enter this tab's session-only follow-ready state (``TE-REQ-039A``)."""

        self._playhead_follow_armed = True

    def disarm_playhead_follow(self) -> None:
        """Leave follow-ready and stop any in-flight pan without moving state."""

        self._playhead_follow_armed = False
        self._stop_playhead_follow_animation()

    @property
    def playhead_follow_armed(self) -> bool:
        return self._playhead_follow_armed

    @property
    def playhead_follow_animating(self) -> bool:
        return self._playhead_follow_animation is not None

    def _playhead_follow_gesture_active(self) -> bool:
        return (
            self._pointer_state is not None
            or self._playhead_pointer is not None
            or self._marker_pointer is not None
            or self._blade_pending is not None
            or self._left_press_handled
        )

    def _stop_playhead_follow_animation(self) -> None:
        self._playhead_follow_timer.stop()
        self._playhead_follow_animation = None

    def apply_playhead_follow(self) -> bool:
        """Pan an off-left or past-75% playhead back into the visible canvas.

        The pan publishes a bounded sequence of exact viewport proposals so the
        offset transitions visibly and continuously; the playhead itself is
        never interpolated and remains the owner's accepted value. It is a
        no-op while a pointer gesture is active, when follow is disarmed, when
        the playhead is visible below the trigger, or the target offset is
        not expressible.
        """

        if not self._playhead_follow_armed:
            return False
        if self._playhead_follow_animation is not None:
            # A pan is already in flight; let it finish rather than restarting
            # on every advancing frame.
            return False
        if self._playhead_follow_gesture_active():
            return False
        envelope = self._input_envelope()
        layout = self._scrollbar_layout
        projection = self._render_owner.projection
        if envelope is None or layout is None or projection is None:
            return False
        scale = envelope.viewport.horizontal_scale
        if scale <= 0:
            return False
        framing_inset = self._viewport_framing_inset(envelope)
        canvas_width = (
            Fraction(layout.inner_width)
            - _TIMELINE_GUTTER_WIDTH
            - 2 * framing_inset
        )
        if canvas_width <= 0:
            return False
        playhead_window_x = self._playhead_window_x(envelope)
        trigger_x = (
            _TIMELINE_GUTTER_WIDTH
            + framing_inset
            + canvas_width * _PLAYHEAD_FOLLOW_TRIGGER
        )
        canvas_left = _TIMELINE_GUTTER_WIDTH + framing_inset
        if canvas_left <= playhead_window_x < trigger_x:
            return False
        visible_scene_width = canvas_width / scale
        playhead_scene_x = envelope.snapshot.playhead.line_geometry.x
        target_offset_x = (
            playhead_scene_x
            - visible_scene_width * _PLAYHEAD_FOLLOW_RESET
        )
        target_offset_x = min(
            max(Fraction(0), target_offset_x),
            layout.horizontal_max_offset,
        )
        current_offset_x = envelope.viewport.offset_x
        if target_offset_x == current_offset_x:
            self._stop_playhead_follow_animation()
            return False
        # Validate the target before starting so an inexpressible goal leaves
        # the viewport untouched with no animation state.
        if (
            self._viewport_payload_from_qt(
                offset=(target_offset_x, envelope.viewport.offset_y),
                logical_viewport_size=(
                    Fraction(layout.inner_width),
                    Fraction(layout.inner_height),
                ),
                framing_inset_x=framing_inset,
                navigation_end_scene_x=layout.navigation_end_scene_x,
            )
            is None
        ):
            return False
        self._playhead_follow_animation = _PlayheadFollowAnimation(
            start_offset_x=current_offset_x,
            target_offset_x=target_offset_x,
        )
        self._playhead_follow_timer.start()
        return True

    def _advance_playhead_follow(self) -> None:
        animation = self._playhead_follow_animation
        if animation is None:
            self._playhead_follow_timer.stop()
            return
        if not self._playhead_follow_armed or self._playhead_follow_gesture_active():
            self._stop_playhead_follow_animation()
            return
        envelope = self._input_envelope()
        layout = self._scrollbar_layout
        if envelope is None or layout is None:
            self._stop_playhead_follow_animation()
            return
        animation.step += 1
        fraction = min(Fraction(1), Fraction(animation.step, _PLAYHEAD_FOLLOW_STEPS))
        eased = _smoothstep(fraction)
        # Track the playhead as it advances: the target is recomputed from the
        # current accepted position so the pan converges to the reset fraction
        # instead of a stale trigger-time target.
        scale = envelope.viewport.horizontal_scale
        if scale > 0:
            framing_inset = self._viewport_framing_inset(envelope)
            canvas_width = (
                Fraction(layout.inner_width)
                - _TIMELINE_GUTTER_WIDTH
                - 2 * framing_inset
            )
            if canvas_width > 0:
                target_offset_x = (
                    envelope.snapshot.playhead.line_geometry.x
                    - (canvas_width / scale) * _PLAYHEAD_FOLLOW_RESET
                )
                animation.target_offset_x = min(
                    max(Fraction(0), target_offset_x),
                    layout.horizontal_max_offset,
                )
        offset_x = (
            animation.start_offset_x
            + (animation.target_offset_x - animation.start_offset_x) * eased
        )
        offset_x = min(
            max(Fraction(0), offset_x),
            layout.horizontal_max_offset,
        )
        payload = self._viewport_payload_from_qt(
            offset=(offset_x, envelope.viewport.offset_y),
            logical_viewport_size=(
                Fraction(layout.inner_width),
                Fraction(layout.inner_height),
            ),
            framing_inset_x=self._viewport_framing_inset(envelope),
            navigation_end_scene_x=layout.navigation_end_scene_x,
        )
        if payload is None:
            self._stop_playhead_follow_animation()
            return
        if not self._emit_viewport_proposal(payload, requires_focus=False):
            self._stop_playhead_follow_animation()
            return
        accepted = self._accepted_render_envelope
        if accepted is None or accepted.viewport != payload:
            # Exact acceptance did not keep this step (stale, revoke or a
            # rejected proposal): stop with zero further change.
            self._stop_playhead_follow_animation()
            return
        if animation.step >= _PLAYHEAD_FOLLOW_STEPS:
            self._stop_playhead_follow_animation()

    def _apply_playhead_scrub(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        pointer = self._playhead_pointer
        if pointer is None:
            return False
        current_x = _fraction_from_float(position.x())
        if not pointer.scrub_started:
            if (
                abs(current_x - pointer.press_window_x)
                < QApplication.startDragDistance()
            ):
                return True
            pointer.scrub_started = True
            self.playhead_scrub_started.emit()
        time = self._time_for_window_x(current_x, envelope)
        if time is not None:
            projection = self._render_owner.projection
            if projection is None:
                return True
            time = min(time, projection._duration)
            self._set_scrub_playhead(time)
            self.playhead_scrub_updated.emit(time)
        return True

    def _set_scrub_playhead(self, time: Time) -> None:
        """Track one exact pointer scrub target as presentation-only feedback.

        The scene x mirrors the projection playhead geometry formula so the
        QML leaf can draw the pending position with the same coordinate math.
        A discrete seek result still owns the accepted Program position; this
        value only follows the pointer while the gesture is live.
        """

        projection = self._render_owner.projection
        if projection is None:
            return
        scene_x = time.to_fraction() * projection._pixels_per_second
        if scene_x == self._scrub_playhead_scene_x:
            return
        self._scrub_playhead_scene_x = scene_x
        self._publish_scrub_playhead()

    def _clear_scrub_playhead(self) -> None:
        """Drop the transient scrub feedback without touching owner truth."""

        if self._scrub_playhead_scene_x is None:
            return
        self._scrub_playhead_scene_x = None
        self._publish_scrub_playhead()

    def _publish_scrub_playhead(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
        except RuntimeError:
            return
        if root is None:
            return
        scene_x = self._scrub_playhead_scene_x
        value: dict[str, object] = (
            {}
            if scene_x is None
            else {"sceneX": float(scene_x), "themeToken": "playhead"}
        )
        if value == self._qml_scrub_playhead:
            return
        try:
            root.setProperty("scrubPlayhead", value)
        except RuntimeError:
            return
        self._qml_scrub_playhead = value

    def _release_playhead_pointer(self) -> None:
        pointer = self._playhead_pointer
        if pointer is None:
            return
        self._playhead_pointer = None
        self._left_press_handled = False
        self._hover_hit = None
        self._clear_scrub_playhead()
        self._release_pointer_capture()
        self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        self._set_pointer_visual()
        if pointer.scrub_started:
            self.playhead_scrub_released.emit()
        else:
            self.playhead_seek_requested.emit(pointer.press_time)
        self.drag_active_changed.emit(False)

    def _hit_test_at(
        self,
        window_pos: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> _PointerHit | None:
        current_x = _fraction_from_float(window_pos.x())
        previous_x = self._last_hit_window_x
        self._last_hit_window_x = current_x
        cards = tuple(reversed(envelope.snapshot.cards))
        body_card: _TimelineRenderCard | None = None
        edge_candidates: list[
            tuple[Fraction, _TimelineRenderCard, _PointerMode, Fraction]
        ] = []
        for card in cards:
            left, top, width, height = self._card_window_geometry(
                card,
                envelope,
            )
            local_y = _fraction_from_float(window_pos.y()) - top
            if 0 <= local_y <= height:
                if left <= current_x <= left + width:
                    if self._narrow_card_center_at(
                        current_x,
                        left,
                        width,
                    ):
                        # ``TE-REQ-042``/§5.4a: overlapping edge lanes on one
                        # narrow card. An equidistant center is its body; only
                        # one end nearer the precise edge starts a trim.
                        self._clear_shared_seam_state()
                        return _PointerHit(
                            card.visual_key,
                            None,
                            Fraction(0),
                            card.geometry,
                        )
                    body_card = card if body_card is None else body_card
                for mode, edge_x in (
                    (_PointerMode.TRIM_START, left),
                    (_PointerMode.TRIM_END, left + width),
                ):
                    distance = abs(current_x - edge_x)
                    if distance <= _EDGE_LANE_WIDTH / 2:
                        edge_candidates.append(
                            (distance, card, mode, edge_x)
                        )
        if edge_candidates:
            nearest_distance = min(item[0] for item in edge_candidates)
            nearest = tuple(
                (card, mode, edge_x)
                for distance, card, mode, edge_x in edge_candidates
                if abs(distance - nearest_distance) <= _HIT_TIE_EPSILON
            )
            seam_hit = self._shared_seam_hit(
                nearest,
                current_x=current_x,
                previous_x=previous_x,
                envelope=envelope,
            )
            if seam_hit is not None:
                return seam_hit
            if len(nearest) == 1:
                card, mode, edge_x = nearest[0]
                self._clear_shared_seam_state()
                return _PointerHit(card.visual_key, mode, edge_x, card.geometry)
        self._clear_shared_seam_state()
        if body_card is None:
            return None
        return _PointerHit(
            body_card.visual_key,
            None,
            Fraction(0),
            body_card.geometry,
        )

    @staticmethod
    def _narrow_card_center_at(
        current_x: Fraction,
        left: Fraction,
        width: Fraction,
    ) -> bool:
        """Return whether overlapping edge lanes on one card resolve to body.

        ``TE-REQ-042`` and Timeline Rendering Architecture §5.4a keep each edge
        lane at a fixed 14 logical px, so a card narrower than both lanes has
        overlapping lanes. The end nearest the precise edge still wins; an
        equidistant center stays the sole body so a narrow card remains
        draggable instead of silently becoming a duration edit.
        """

        start_distance = abs(current_x - left)
        end_distance = abs(current_x - (left + width))
        if start_distance > _EDGE_LANE_WIDTH / 2:
            return False
        if end_distance > _EDGE_LANE_WIDTH / 2:
            return False
        return abs(start_distance - end_distance) <= (
            _NARROW_CARD_CENTER_TOLERANCE
        )

    def _shared_seam_hit(
        self,
        nearest: tuple[
            tuple[_TimelineRenderCard, _PointerMode, Fraction], ...
        ],
        *,
        current_x: Fraction,
        previous_x: Fraction | None,
        envelope: _TimelineRenderEnvelope,
    ) -> _PointerHit | None:
        candidates_by_seam: dict[
            Fraction,
            list[tuple[_TimelineRenderCard, _PointerMode]],
        ] = {}
        for card, mode, edge_x in nearest:
            candidates_by_seam.setdefault(edge_x, []).append((card, mode))

        shared_groups: list[
            tuple[
                Fraction,
                tuple[tuple[_TimelineRenderCard, _PointerMode], ...],
            ]
        ] = []
        for seam_x, candidates in candidates_by_seam.items():
            if len(candidates) != 2:
                continue
            cards = {card.visual_key for card, _mode in candidates}
            modes = {mode for _card, mode in candidates}
            if len(cards) != 2 or modes != {
                _PointerMode.TRIM_START,
                _PointerMode.TRIM_END,
            }:
                continue
            first = self._card_window_geometry(candidates[0][0], envelope)
            second = self._card_window_geometry(candidates[1][0], envelope)
            if first[1] != second[1] or first[3] != second[3]:
                continue
            shared_groups.append((seam_x, tuple(candidates)))
        if len(shared_groups) != 1:
            return None
        seam_x, candidates = shared_groups[0]
        if len(candidates) != len(nearest):
            return None

        if current_x < seam_x - _HIT_TIE_EPSILON:
            preferred_edge = _PointerMode.TRIM_END
            preferred_key = None
        elif current_x > seam_x + _HIT_TIE_EPSILON:
            preferred_edge = _PointerMode.TRIM_START
            preferred_key = None
        else:
            entry = self._shared_seam_entry
            if (
                entry is None
                or entry.seam_x != seam_x
                or previous_x is None
                or abs(previous_x - seam_x)
                > _EDGE_LANE_WIDTH / 2 + _HIT_TIE_EPSILON
            ):
                return None
            preferred_edge = entry.edge
            preferred_key = entry.visual_key
        selected = next(
            (
                (card, mode)
                for card, mode in candidates
                if mode is preferred_edge
                and (preferred_key is None or card.visual_key == preferred_key)
            ),
            None,
        )
        if selected is None:
            return None
        card, edge = selected
        partner_visual_key = next(
            (
                candidate.visual_key
                for candidate, _mode in candidates
                if candidate.visual_key != card.visual_key
            ),
            None,
        )
        self._shared_seam_entry = _SharedSeamEntry(
            seam_x=seam_x,
            visual_key=card.visual_key,
            edge=edge,
            partner_visual_key=partner_visual_key,
        )
        return _PointerHit(
            card.visual_key,
            edge,
            seam_x,
            card.geometry,
            seam_partner_visual_key=partner_visual_key,
        )

    def _clear_shared_seam_state(self) -> None:
        self._shared_seam_entry = None
        self._last_hit_window_x = None

    def _active_target_is_main_track(self) -> bool:
        """Whether the lane under the pointer is the main video Track.

        ``TE-REQ-104``: the app magnetic boundary owns the landing only when the
        lane under the pointer is the main Track (a main-Track reorder or a move
        into the main Track). A move out of the main Track keeps the exact
        pointer time, and the app magnetic planner decides final-state legality
        at release.
        """

        envelope = self._input_envelope()
        if envelope is None:
            return False
        track_id = self._hovered_track_id
        if track_id is None:
            return False
        for track in envelope.snapshot.tracks:
            if self._track_track_id(envelope, track) == track_id:
                return track.is_main_track
        return False

    def _active_target_is_magnetic(self) -> bool:
        """Whether the hovered MEDIA lane currently participates in magnetic edits."""

        track_id = self._hovered_track_id
        if track_id is None:
            return False
        return track_id in self.magnetic_enabled_track_ids()

    def _magnetic_disabled_visual_keys(self) -> dict[str, bool]:
        """Map every magnetic-disabled Track visual key to ``True`` for QML.

        QML reads only this opaque, session-only projection; it never reads
        Core or re-derives Track participation.
        """

        envelope = self._accepted_render_envelope
        if envelope is None:
            return {}
        disabled: dict[str, bool] = {}
        for track in envelope.snapshot.tracks:
            track_id = self._track_track_id(envelope, track)
            if track_id is None:
                continue
            if not self.magnetic_track_enabled(track_id):
                disabled[track.visual_key] = True
        return disabled

    def _effective_drag_delta(
        self,
        state: _PointerState,
        delta: Fraction,
    ) -> Fraction:
        minimum_width = Fraction(1, 1)
        projection = self._render_owner.projection
        pixels_per_second = (
            Fraction(1, 1)
            if projection is None
            else Fraction(projection._pixels_per_second, 1)
        )
        if state.mode is _PointerMode.MOVE:
            # Timeline 0 bounds the candidate time. The free overlay applies
            # the same zero bound separately, before magnetic/Snap resolution.
            # Collisions and target participation remain final-state gates.
            effective = max(delta, -state.base_geometry.x)
            current_start = state.base_geometry.x / pixels_per_second
            if (
                callable(self._magnetic_snap)
                and self._active_target_is_magnetic()
                and projection is not None
            ):
                # TE-REQ-104: a main-Track magnetic reorder or a move into the
                # main Track may enter the occupied slots because the app
                # planner pushes neighbours; the placement frame uses the same
                # app-owned candidate the commit will use. A move out of the
                # main Track keeps the exact pointer time.
                proposed_x = state.base_geometry.x + effective
                proposed = projection._time_for_content_x(proposed_x)
                snapped = self._magnetic_snap(proposed, self._hovered_track_id)
                return (
                    snapped.to_fraction() - current_start
                ) * pixels_per_second
            return effective
        if state.mode is _PointerMode.ROLL_TRIM:
            bounds = self._active_roll_trim_bounds
            if bounds is None:
                return delta
            seam_x = (
                state.base_geometry.x + state.base_geometry.width
            ) / pixels_per_second
            next_seam = seam_x + delta / pixels_per_second
            next_seam = max(bounds.delta_min.to_fraction() + seam_x, next_seam)
            next_seam = min(bounds.delta_max.to_fraction() + seam_x, next_seam)
            return (next_seam - seam_x) * pixels_per_second
        if state.mode is _PointerMode.SLIP:
            bounds = self._active_slip_bounds
            if bounds is None:
                return delta
            requested = delta / pixels_per_second
            requested = max(bounds.delta_min.to_fraction(), requested)
            if bounds.delta_max is not None:
                requested = min(bounds.delta_max.to_fraction(), requested)
            return requested * pixels_per_second
        if state.mode is _PointerMode.SLIDE:
            bounds = self._active_slide_bounds
            if bounds is None:
                return delta
            current_start = state.base_geometry.x / pixels_per_second
            next_start = current_start + delta / pixels_per_second
            next_start = max(
                current_start + bounds.delta_min.to_fraction(),
                next_start,
            )
            next_start = min(
                current_start + bounds.delta_max.to_fraction(),
                next_start,
            )
            return (next_start - current_start) * pixels_per_second
        if state.mode.is_start_edge:
            effective = min(delta, state.base_geometry.width - minimum_width)
            bounds = (
                self._active_ripple_trim_bounds
                if state.mode.is_ripple
                else self._active_trim_bounds
            )
            if bounds is None:
                return effective
            current_start = state.base_geometry.x / pixels_per_second
            next_start = current_start + effective / pixels_per_second
            next_start = max(bounds.start_min.to_fraction(), next_start)
            next_start = min(bounds.start_max.to_fraction(), next_start)
            return (next_start - current_start) * pixels_per_second
        effective = max(delta, -(state.base_geometry.width - minimum_width))
        bounds = (
            self._active_ripple_trim_bounds
            if state.mode.is_ripple
            else self._active_trim_bounds
        )
        if bounds is None:
            return effective
        current_end = (
            state.base_geometry.x + state.base_geometry.width
        ) / pixels_per_second
        next_end = current_end + effective / pixels_per_second
        next_end = max(bounds.end_min.to_fraction(), next_end)
        if bounds.end_max is not None:
            next_end = min(bounds.end_max.to_fraction(), next_end)
        return (next_end - current_end) * pixels_per_second

    @staticmethod
    def _move_snap_edges(
        state: _PointerState,
    ) -> tuple[tuple[str, Fraction], ...]:
        return (
            ("move_start", state.base_geometry.x),
            (
                "move_end",
                state.base_geometry.x + state.base_geometry.width,
            ),
        )

    @staticmethod
    def _trim_snap_edges(
        state: _PointerState,
    ) -> tuple[tuple[str, Fraction], ...]:
        if state.mode is _PointerMode.ROLL_TRIM:
            return (
                (
                    "trim_end",
                    state.base_geometry.x + state.base_geometry.width,
                ),
            )
        if state.mode.is_start_edge:
            return (("trim_start", state.base_geometry.x),)
        return (
            (
                "trim_end",
                state.base_geometry.x + state.base_geometry.width,
            ),
        )

    def _select_snap_candidate(
        self,
        state: _PointerState,
        requested_delta: Fraction,
        edges: tuple[tuple[str, Fraction], ...],
        targets: tuple[_TimelineSnapTarget, ...],
    ) -> tuple[Fraction, _TimelineSnapTarget | None, str | None]:
        """Pick the nearest still-legal snap for the requested edge(s)."""

        candidates: list[
            tuple[
                Fraction,
                int,
                int,
                Fraction,
                _TimelineSnapTarget,
                str,
            ]
        ] = []
        for target in targets:
            for edge_index, (edge_name, edge_x) in enumerate(edges):
                candidate_delta = target.content_x - edge_x
                if (
                    self._effective_drag_delta(state, candidate_delta)
                    != candidate_delta
                ):
                    continue
                screen_distance = (
                    abs(candidate_delta - requested_delta) * state.press_scale
                )
                if screen_distance > _SNAP_THRESHOLD_LOGICAL_PIXELS:
                    continue
                candidates.append(
                    (
                        screen_distance,
                        _TIMELINE_SNAP_TARGET_PRIORITY[target.kind],
                        edge_index,
                        candidate_delta,
                        target,
                        edge_name,
                    )
                )
        if not candidates:
            return requested_delta, None, None
        _, _, _, snapped_delta, target, edge_name = min(
            candidates,
            key=lambda candidate: candidate[:4],
        )
        return snapped_delta, target, edge_name

    def _snap_move_result(
        self,
        state: _PointerState,
        requested_delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[Fraction, _TimelineSnapTarget | None, str | None]:
        if not self._snap_active():
            return requested_delta, None, None
        return self._select_snap_candidate(
            state,
            requested_delta,
            self._move_snap_edges(state),
            self._visible_snap_targets(state, envelope),
        )

    def _snap_trim_result(
        self,
        state: _PointerState,
        requested_delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[Fraction, _TimelineSnapTarget | None, str | None]:
        if not self._snap_active():
            return requested_delta, None, None
        return self._select_snap_candidate(
            state,
            requested_delta,
            self._trim_snap_edges(state),
            self._visible_snap_targets(state, envelope),
        )

    def _snap_move_delta(
        self,
        state: _PointerState,
        requested_delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[Fraction, _TimelineSnapTarget | None]:
        """Snap a legal body-move delta to one visible target."""

        snapped, target, _edge = self._snap_move_result(
            state,
            requested_delta,
            envelope,
        )
        return snapped, target

    def _snap_move_proposal(
        self,
        state: _PointerState,
        requested_delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[Fraction, _TimelineSnapProposal | None]:
        snapped, target, edge = self._snap_move_result(
            state,
            requested_delta,
            envelope,
        )
        return snapped, self._build_snap_proposal(
            state,
            requested_delta,
            target,
            edge,
        )

    def _snap_trim_proposal(
        self,
        state: _PointerState,
        requested_delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[Fraction, _TimelineSnapProposal | None]:
        snapped, target, edge = self._snap_trim_result(
            state,
            requested_delta,
            envelope,
        )
        return snapped, self._build_snap_proposal(
            state,
            requested_delta,
            target,
            edge,
        )

    def _build_snap_proposal(
        self,
        state: _PointerState,
        raw_delta: Fraction,
        target: _TimelineSnapTarget | None,
        edge: str | None,
    ) -> _TimelineSnapProposal | None:
        """Project one immutable snap resolution for feedback."""

        if target is None or edge is None:
            return None
        projection = self._render_owner.projection
        if projection is None:
            return None
        if edge in ("move_start", "trim_start"):
            edge_x = state.base_geometry.x
        else:
            edge_x = state.base_geometry.x + state.base_geometry.width
        raw_time = projection._time_for_content_x(edge_x + raw_delta)
        return _TimelineSnapProposal(
            edge=edge,
            raw_time=raw_time,
            snapped_time=target.time,
            target=target,
        )

    def _visible_snap_targets(
        self,
        state: _PointerState,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[_TimelineSnapTarget, ...]:
        """Resolve targets whose exact guide is visible in this viewport."""

        projection = self._render_owner.projection
        if projection is None:
            return ()
        return _build_snap_targets(
            envelope.snapshot,
            envelope.viewport_visual,
            playhead=projection._playhead,
            duration=projection._duration,
            pixels_per_second=projection._pixels_per_second,
            edit_rate=projection._edit_rate,
            exclude_visual_key=state.visual_key,
        )

    def _set_snap_feedback(
        self,
        proposal: _TimelineSnapProposal | None,
    ) -> None:
        if self._snap_feedback == proposal:
            return
        self._snap_feedback = proposal
        self._publish_snap_visual()

    def _publish_snap_visual(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                self._set_qml_snap_visual(root)
        except RuntimeError:
            return

    def _set_qml_snap_visual(self, root: object) -> None:
        proposal = self._snap_feedback
        root.setProperty("snapEnabled", self._snap_enabled)
        root.setProperty("snapInverted", self._snap_inverted)
        root.setProperty("magneticEnabled", self.magnetic_enabled)
        root.setProperty(
            "magneticDisabledTracks",
            self._magnetic_disabled_visual_keys(),
        )
        root.setProperty(
            "snapFeedback",
            {}
            if proposal is None
            else {
                "active": True,
                "kind": proposal.target.kind,
                "label": proposal.target.label,
                "time": _format_time_label(proposal.target.time),
                "x": float(proposal.target.content_x),
                "edge": proposal.edge,
                "rawTime": _format_time_label(proposal.raw_time),
                "snappedTime": _format_time_label(proposal.snapped_time),
            },
        )

    def _publish_marker_visual(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                self._set_qml_marker_visual(root)
        except RuntimeError:
            return

    def _set_qml_marker_visual(self, root: object) -> None:
        drag_x = self._marker_drag_content_x
        pointer = self._marker_pointer
        root.setProperty("markerSelectionId", self._selected_marker_id or "")
        root.setProperty(
            "markerDrag",
            {}
            if pointer is None or drag_x is None
            else {
                "active": True,
                "markerId": pointer.marker_id,
                "x": float(drag_x),
            },
        )

    def _marker_snap_result(
        self,
        envelope: _TimelineRenderEnvelope,
        *,
        requested_content_x: Fraction,
        exclude_marker_id: str,
    ) -> tuple[Fraction, _TimelineSnapTarget | None]:
        if not self._snap_active():
            return requested_content_x, None
        projection = self._render_owner.projection
        if projection is None:
            return requested_content_x, None
        targets = _build_snap_targets(
            envelope.snapshot,
            envelope.viewport_visual,
            playhead=projection._playhead,
            duration=projection._duration,
            pixels_per_second=projection._pixels_per_second,
            edit_rate=projection._edit_rate,
            exclude_marker_id=exclude_marker_id,
        )
        candidates: list[
            tuple[Fraction, int, Fraction, _TimelineSnapTarget]
        ] = []
        for target in targets:
            screen_distance = (
                abs(target.content_x - requested_content_x)
                * envelope.viewport_visual.scale_x
            )
            if screen_distance > _SNAP_THRESHOLD_LOGICAL_PIXELS:
                continue
            candidates.append(
                (
                    screen_distance,
                    _TIMELINE_SNAP_TARGET_PRIORITY[target.kind],
                    target.content_x,
                    target,
                )
            )
        if not candidates:
            return requested_content_x, None
        _, _, snapped, target = min(candidates, key=lambda item: item[:2])
        return snapped, target

    def _marker_snap_proposal(
        self,
        envelope: _TimelineRenderEnvelope,
        *,
        requested_content_x: Fraction,
        exclude_marker_id: str,
    ) -> tuple[Fraction, _TimelineSnapProposal | None]:
        snapped, target = self._marker_snap_result(
            envelope,
            requested_content_x=requested_content_x,
            exclude_marker_id=exclude_marker_id,
        )
        if target is None:
            return snapped, None
        projection = self._render_owner.projection
        if projection is None:
            return snapped, None
        return snapped, _TimelineSnapProposal(
            edge="marker",
            raw_time=projection._time_for_content_x(requested_content_x),
            snapped_time=target.time,
            target=target,
        )

    def _build_drag_overlay(
        self,
        state: _PointerState,
        delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> _TimelineDragOverlay:
        if state.mode is _PointerMode.SLIP:
            return self._build_slip_drag_overlay(state)
        if state.mode is _PointerMode.SLIDE:
            return self._build_slide_drag_overlay(state, delta, envelope)
        if state.mode is not _PointerMode.MOVE:
            return self._build_edge_drag_overlay(state, delta, envelope)
        projection = self._render_owner.projection
        if projection is None:
            return _TimelineDragOverlay(())
        primary_visual_key = state.visual_key
        # ``TE-REQ-056``: the primary card follows the continuous pointer
        # offset so it passes through every lane it crosses, including a
        # locked, incompatible or colliding one, instead of jumping to the last
        # legal lane. Only the primary card changes lane; the other selected
        # cards keep their own Track.
        primary_y = state.base_geometry.y
        if self._move_drag_window_y is not None:
            primary_y = state.base_geometry.y + (
                self._move_drag_window_y - state.press_window_y
                + envelope.viewport.offset_y - state.press_scroll_y
            )
        selected = self._selected_clip_ids or (
            str(projection._resolve_clip_id(primary_visual_key)),
        )
        visuals: list[_TimelineDragOverlayVisual] = []
        seen: set[str] = set()
        for clip_id in selected:
            try:
                visual_key = str(projection._resolve_visual_key(clip_id))
            except (KeyError, TypeError):
                continue
            if visual_key in seen:
                continue
            card = self._card_for_key(envelope, visual_key)
            if card is None:
                continue
            seen.add(visual_key)
            geometry = _PixelGeometry(
                x=card.geometry.x + delta,
                y=(
                    primary_y
                    if visual_key == primary_visual_key
                    else card.geometry.y
                ),
                width=card.geometry.width,
                height=card.geometry.height,
            )
            visuals.append(
                _TimelineDragOverlayVisual(
                    visual_key=visual_key,
                    geometry=geometry,
                    mode=state.mode.value,
                    state="active",
                    z_order=25,
                )
            )
        return _TimelineDragOverlay(tuple(visuals))

    def _build_slip_drag_overlay(
        self,
        state: _PointerState,
    ) -> _TimelineDragOverlay:
        # A slip keeps the card in place; the tint communicates that the
        # source window, not the Program position, is moving.
        return _TimelineDragOverlay(
            (
                _TimelineDragOverlayVisual(
                    visual_key=state.visual_key,
                    geometry=state.base_geometry,
                    mode=state.mode.value,
                    state="active",
                    z_order=25,
                ),
            )
        )

    def _build_slide_drag_overlay(
        self,
        state: _PointerState,
        delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> _TimelineDragOverlay:
        bounds = self._active_slide_bounds
        base = state.base_geometry
        visuals: list[_TimelineDragOverlayVisual] = [
            _TimelineDragOverlayVisual(
                visual_key=state.visual_key,
                geometry=_PixelGeometry(
                    x=base.x + delta,
                    y=base.y,
                    width=base.width,
                    height=base.height,
                ),
                mode=state.mode.value,
                state="active",
                z_order=25,
            )
        ]
        seen = {state.visual_key}
        if bounds is not None:
            for clip_id in bounds.left_clip_ids:
                card = self._card_for_clip_id(envelope, clip_id)
                if card is None or card.visual_key in seen:
                    continue
                seen.add(card.visual_key)
                visuals.append(
                    _TimelineDragOverlayVisual(
                        visual_key=card.visual_key,
                        geometry=_PixelGeometry(
                            x=card.geometry.x,
                            y=card.geometry.y,
                            width=card.geometry.width + delta,
                            height=card.geometry.height,
                        ),
                        mode=state.mode.value,
                        state="active",
                        z_order=25,
                    )
                )
            for clip_id in bounds.right_clip_ids:
                card = self._card_for_clip_id(envelope, clip_id)
                if card is None or card.visual_key in seen:
                    continue
                seen.add(card.visual_key)
                visuals.append(
                    _TimelineDragOverlayVisual(
                        visual_key=card.visual_key,
                        geometry=_PixelGeometry(
                            x=card.geometry.x + delta,
                            y=card.geometry.y,
                            width=card.geometry.width - delta,
                            height=card.geometry.height,
                        ),
                        mode=state.mode.value,
                        state="active",
                        z_order=25,
                    )
                )
        return _TimelineDragOverlay(tuple(visuals))

    def _card_for_clip_id(
        self,
        envelope: _TimelineRenderEnvelope,
        clip_id: str,
    ) -> _TimelineRenderCard | None:
        projection = self._render_owner.projection
        if projection is None:
            return None
        try:
            visual_key = str(projection._resolve_visual_key(clip_id))
        except (KeyError, TypeError):
            return None
        return self._card_for_key(envelope, visual_key)

    def _build_edge_drag_overlay(
        self,
        state: _PointerState,
        delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> _TimelineDragOverlay:
        if state.mode is _PointerMode.ROLL_TRIM:
            return self._build_roll_drag_overlay(state, delta, envelope)
        geometry = state.base_geometry
        if state.mode.is_start_edge:
            geometry = _PixelGeometry(
                x=geometry.x + delta,
                y=geometry.y,
                width=geometry.width - delta,
                height=geometry.height,
            )
        else:
            geometry = _PixelGeometry(
                x=geometry.x,
                y=geometry.y,
                width=geometry.width + delta,
                height=geometry.height,
            )
        return _TimelineDragOverlay(
            (
                _TimelineDragOverlayVisual(
                    visual_key=state.visual_key,
                    geometry=geometry,
                    mode=state.mode.value,
                    state="active",
                    z_order=25,
                ),
            )
        )

    def _build_roll_drag_overlay(
        self,
        state: _PointerState,
        delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> _TimelineDragOverlay:
        left = _PixelGeometry(
            x=state.base_geometry.x,
            y=state.base_geometry.y,
            width=state.base_geometry.width + delta,
            height=state.base_geometry.height,
        )
        visuals = [
            _TimelineDragOverlayVisual(
                visual_key=state.visual_key,
                geometry=left,
                mode=state.mode.value,
                state="active",
                z_order=25,
            )
        ]
        partner_key = state.seam_partner_visual_key
        partner = (
            None
            if partner_key is None
            else self._card_for_key(envelope, partner_key)
        )
        if partner is not None:
            right = _PixelGeometry(
                x=partner.geometry.x + delta,
                y=partner.geometry.y,
                width=partner.geometry.width - delta,
                height=partner.geometry.height,
            )
            visuals.append(
                _TimelineDragOverlayVisual(
                    visual_key=partner_key,
                    geometry=right,
                    mode=state.mode.value,
                    state="active",
                    z_order=25,
                )
            )
        return _TimelineDragOverlay(tuple(visuals))

    def _publish_drag_overlay(
        self,
        overlay: _TimelineDragOverlay,
        *,
        selection_visual: _TimelineSelectionVisual | None = None,
        selection_identity: tuple[tuple[str, ...], str | None] | None = None,
    ) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        next_selection = (
            envelope.selection_visual
            if selection_visual is None
            else selection_visual
        )
        accepted = self._render_owner.publish_drag_overlay(
            overlay,
            selection_visual=next_selection,
            selection_identity=(
                self._selection_identity_payload(envelope)
                if selection_identity is None
                else selection_identity
            ),
            expected_renderer_epoch=envelope.renderer_epoch,
            expected_render_generation=envelope.render_generation,
        )
        if accepted is None:
            return False
        if accepted is not envelope:
            return self._set_render_envelope(accepted)
        return True

    def _create_pointer_intent(
        self,
        state: _PointerState,
        delta: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> (
        MoveClipIntent
        | TrimClipStartIntent
        | TrimClipEndIntent
        | RippleTrimClipStartIntent
        | RippleTrimClipEndIntent
        | RollTrimIntent
        | SlipClipIntent
        | SlideClipIntent
        | None
    ):
        projection = self._render_owner.projection
        card = self._card_for_key(envelope, state.visual_key)
        if projection is None or card is None:
            return None
        clip_id = str(projection._resolve_clip_id(state.visual_key))
        if state.mode is _PointerMode.MOVE:
            intent = MoveClipIntent(
                clip_id=clip_id,
                new_start=projection._time_for_content_x(
                    card.geometry.x + delta,
                ),
                target_track_id=self._move_resolved_target_track_id(),
            )
            self._last_move_intent = intent
            return intent
        if state.mode is _PointerMode.SLIP:
            slip_delta = projection._time_for_content_x(
                card.geometry.x + delta,
            ) - projection._time_for_content_x(card.geometry.x)
            intent = SlipClipIntent(clip_id=clip_id, delta=slip_delta)
            self._last_slip_intent = intent
            return intent
        if state.mode is _PointerMode.SLIDE:
            slide_delta = projection._time_for_content_x(
                card.geometry.x + delta,
            ) - projection._time_for_content_x(card.geometry.x)
            intent = SlideClipIntent(clip_id=clip_id, delta=slide_delta)
            self._last_slide_intent = intent
            return intent
        if state.mode is _PointerMode.ROLL_TRIM:
            roll_delta = projection._time_for_content_x(
                card.geometry.x + card.geometry.width + delta,
            ) - projection._time_for_content_x(
                card.geometry.x + card.geometry.width,
            )
            intent = RollTrimIntent(clip_id=clip_id, delta=roll_delta)
            self._last_roll_trim_intent = intent
            return intent
        new_edge = projection._time_for_content_x(
            (
                card.geometry.x + delta
                if state.mode.is_start_edge
                else card.geometry.x + card.geometry.width + delta
            )
        )
        if state.mode is _PointerMode.RIPPLE_TRIM_START:
            intent = RippleTrimClipStartIntent(clip_id=clip_id, new_start=new_edge)
            self._last_ripple_trim_start_intent = intent
            return intent
        if state.mode is _PointerMode.RIPPLE_TRIM_END:
            intent = RippleTrimClipEndIntent(clip_id=clip_id, new_end=new_edge)
            self._last_ripple_trim_end_intent = intent
            return intent
        if state.mode is _PointerMode.TRIM_START:
            intent = TrimClipStartIntent(clip_id=clip_id, new_start=new_edge)
            self._last_trim_start_intent = intent
            return intent
        intent = TrimClipEndIntent(clip_id=clip_id, new_end=new_edge)
        self._last_trim_end_intent = intent
        return intent

    def _apply_marker_drag(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        pointer = self._marker_pointer
        projection = self._render_owner.projection
        if pointer is None or projection is None:
            return False
        current_x = _fraction_from_float(position.x())
        if not pointer.feedback_active:
            if abs(current_x - pointer.press_window_x) < QApplication.startDragDistance():
                return True
            pointer.feedback_active = True
        requested = self._marker_content_x_for_window_x(current_x, envelope)
        requested = max(Fraction(0, 1), requested)
        snapped, proposal = self._marker_snap_proposal(
            envelope,
            requested_content_x=requested,
            exclude_marker_id=pointer.marker_id,
        )
        self._marker_drag_content_x = max(Fraction(0, 1), snapped)
        self._set_snap_feedback(proposal)
        self._publish_marker_visual()
        self._set_pointer_cursor(Qt.CursorShape.SizeHorCursor)
        return True

    def _release_marker_pointer(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> MoveMarkerIntent | None:
        pointer = self._marker_pointer
        projection = self._render_owner.projection
        if pointer is None or projection is None:
            self._finish_marker_gesture()
            return None
        current_x = _fraction_from_float(position.x())
        if (
            not pointer.feedback_active
            and abs(current_x - pointer.press_window_x)
            < QApplication.startDragDistance()
        ):
            self._finish_marker_gesture()
            self.update_hover(position)
            return None
        requested = self._marker_content_x_for_window_x(current_x, envelope)
        requested = max(Fraction(0, 1), requested)
        snapped, _proposal = self._marker_snap_proposal(
            envelope,
            requested_content_x=requested,
            exclude_marker_id=pointer.marker_id,
        )
        new_time = projection._time_for_content_x(max(Fraction(0, 1), snapped))
        intent = (
            None
            if new_time == pointer.base_time
            else MoveMarkerIntent(pointer.marker_id, new_time)
        )
        self._finish_marker_gesture()
        self.update_hover(position)
        if intent is not None:
            self.move_marker_intent_created.emit(intent)
        return intent

    def _finish_marker_gesture(self) -> None:
        was_active = self._marker_pointer is not None
        self._marker_pointer = None
        self._marker_drag_content_x = None
        self._set_snap_feedback(None)
        self._left_press_handled = False
        self._hover_hit = None
        self._last_pointer_window_x = None
        self._set_pointer_visual()
        self._release_pointer_capture()
        self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        self._publish_marker_visual()
        if was_active:
            self.drag_active_changed.emit(False)

    # -- caption cue gesture -------------------------------------------

    def _caption_cue_window_geometry(
        self,
        cue: _TimelineRenderCaptionCue,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[Fraction, Fraction, Fraction, Fraction]:
        """Map one projected cue rectangle into QQuickWindow logical pixels.

        The mapping is the same one the QML leaf draws from and the same one the
        Clip card hit test uses, so zoom, horizontal scroll and vertical scroll
        can never desynchronize the hit area from the drawn rectangle.
        """

        visual = envelope.viewport_visual
        scale = visual.scale_x
        return (
            _TIMELINE_GUTTER_WIDTH
            + visual.framing_inset_x
            + cue.geometry.x * scale
            - visual.pixel_scroll_x,
            cue.geometry.y - visual.pixel_scroll_y,
            cue.geometry.width * scale,
            cue.geometry.height,
        )

    def _caption_cue_target(self, visual_key: str) -> object | None:
        projection = self._render_owner.projection
        if projection is None:
            return None
        try:
            return projection._resolve_caption_cue_target(visual_key)
        except (KeyError, TypeError):
            return None

    def _caption_cue_hit_at(
        self,
        window_pos: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> _CaptionCueHit | None:
        """Resolve the rendered caption cue and edge lane under the pointer."""

        current_x = _fraction_from_float(window_pos.x())
        current_y = _fraction_from_float(window_pos.y())
        # Several timed rectangles can overlap at low zoom (a fade to colour and
        # a centred dissolve share the same cut). The rectangle the user can
        # actually see under the pointer wins over one that is only reachable
        # through its widened lane, and otherwise the nearest drawn centre wins;
        # iteration order only breaks exact ties.
        best_cue: object | None = None
        best_rank: tuple[int, float] | None = None
        hit_drawn: tuple[float, float] | None = None
        for cue in envelope.snapshot.caption_cues:
            left, top, width, height = self._caption_cue_window_geometry(
                cue,
                envelope,
            )
            if not (0 <= current_y - top <= height):
                continue
            drawn_left = left
            drawn_width = width
            # A rectangle narrower than the minimum hit lane accepts the
            # pointer inside a centered lane of that width instead of only
            # inside its own drawn pixels. A wider rectangle still accepts the
            # pointer over the visible grip it paints on each border. The
            # candidate geometry, the coverage and the committed duration are
            # never widened; only the target is.
            grow = _TIMED_RECT_GRIP_REACH
            if width < _MIN_TIMED_RECT_HIT_WIDTH:
                grow = max(
                    grow,
                    (_MIN_TIMED_RECT_HIT_WIDTH - width) / 2,
                )
            left = left - grow
            width = width + 2 * grow
            if not (left <= current_x <= left + width):
                continue
            inside_drawn = drawn_left <= current_x <= drawn_left + drawn_width
            distance = abs(current_x - (drawn_left + drawn_width / 2))
            rank = (0 if inside_drawn else 1, distance)
            if best_rank is None or rank < best_rank:
                best_rank = rank
                best_cue = cue
                hit_drawn = (drawn_left, drawn_width)
        if best_cue is None or hit_drawn is None:
            return None
        cue = best_cue
        mode = self._timed_rect_hit_mode(current_x, *hit_drawn)
        target = self._caption_cue_target(cue.visual_key)
        if target is None:
            return None
        return _CaptionCueHit(
            visual_key=cue.visual_key,
            track_id=str(target.track_id),
            cue_id=str(target.cue_id),
            mode=mode,
            geometry=cue.geometry,
            locked=cue.locked,
            kind=getattr(target, "kind", "caption_cue"),
        )

    @staticmethod
    def _timed_rect_hit_mode(
        current_x: Fraction,
        left: float,
        width: float,
    ) -> str:
        """Resolve one timed-rectangle press into body or edge.

        The widened hit lane only decides *reachability*: a pointer outside the
        drawn rectangle but inside the lane always belongs to the nearest
        visible edge, so a visible border (and the grip painted on it) can
        never become a body move. Inside the drawn rectangle the two edge lanes
        keep their fixed ``_CAPTION_CUE_EDGE_LANE_WIDTH``, but they may never
        eat the whole block: on a short block each band is capped at a third of
        the drawn width, which keeps the visible centre movable while both
        visible borders stay trim handles. A third equals half the edge lane at
        three lane halves, so wide rectangles keep the fixed lanes unchanged.
        """

        if current_x < left:
            return "trim_start"
        if current_x > left + width:
            return "trim_end"
        band = min(float(_CAPTION_CUE_EDGE_LANE_WIDTH) / 2, width / 3)
        if current_x - left <= band:
            return "trim_start"
        if left + width - current_x <= band:
            return "trim_end"
        return "move"

    def _caption_cue_correlation(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> _CaptionCuePressCorrelation:
        return _CaptionCuePressCorrelation(
            tab_id=envelope.tab_id,
            session_id=envelope.session_id,
            runtime_id=envelope.runtime_id,
            runtime_generation=envelope.runtime_generation,
            tab_revision=envelope.tab_revision,
            session_revision=envelope.session_revision,
            project_revision=envelope.project_revision,
        )

    def _caption_cue_correlation_matches(
        self,
        state: _CaptionCuePointerState,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        """Return whether one frozen cue gesture is still current."""

        if self._closed or not self._acceptance_active:
            return False
        if not self._render_owner.accepts(envelope):
            return False
        if self._caption_cue_correlation(envelope) != state.correlation:
            return False
        # The exact cue must still be rendered by the accepted projection;
        # an edit that removed or replaced it aborts the gesture.
        return any(
            cue.visual_key == state.visual_key
            for cue in envelope.snapshot.caption_cues
        )

    def _begin_caption_cue_press(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        """Arm one caption cue gesture, or show why it cannot be edited.

        A caption cue selection is session-only: ``_TabRuntime
        .caption_selected_cue_id`` stays the single owner and this adapter only
        publishes the intent plus, on release, one typed edit request.
        """

        hit = self._caption_cue_hit_at(position, envelope)
        if hit is None:
            return False
        self._hover_hit = None
        self._hover_caption_cue_key = hit.visual_key
        if hit.kind in ("clip_effect", "transition"):
            self.clip_overlay_selected.emit(hit.kind, hit.cue_id)
        elif hit.kind == "graphics_object":
            self.graphics_object_selected.emit(hit.cue_id)
        else:
            self.caption_cue_selected.emit(hit.cue_id)
        if hit.locked:
            # A locked Caption Track keeps showing its cues and can still be
            # selected read-only, but never arms a gesture and never dispatches.
            self._set_caption_cue_rejection_feedback(
                hit.visual_key,
                "caption_cue_locked",
            )
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return True
        if hit.kind in ("clip_effect", "transition"):
            bounds = self._overlay_bounds.get(hit.cue_id)
            # A one-sided Fade is anchored to its Clip edge: its body is
            # selectable but never a free move, so no drag gesture is armed.
            # Both fades and dissolves keep their two edge lanes for duration.
            if bounds is not None and not bounds[3] and hit.mode == "move":
                self._hover_hit = None
                self._hover_caption_cue_key = hit.visual_key
                self._set_pointer_visual()
                self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
                return True
        envelope = self._input_envelope()
        if envelope is None:
            return True
        cue = next(
            (
                item
                for item in envelope.snapshot.caption_cues
                if item.visual_key == hit.visual_key
            ),
            None,
        )
        if cue is None:
            return True
        self._caption_cue_pointer = _CaptionCuePointerState(
            visual_key=cue.visual_key,
            track_id=hit.track_id,
            cue_id=hit.cue_id,
            kind=hit.kind,
            mode=hit.mode,
            press_window_x=_fraction_from_float(position.x()),
            press_window_y=_fraction_from_float(position.y()),
            press_scale=envelope.viewport_visual.scale_x,
            base_geometry=cue.geometry,
            base_start=cue.start,
            base_duration=cue.duration,
            correlation=self._caption_cue_correlation(envelope),
        )
        self._rejection_from_drag = False
        self._set_pointer_visual()
        self._set_pointer_cursor(
            Qt.CursorShape.SizeHorCursor
            if hit.mode != "move"
            else Qt.CursorShape.ArrowCursor
        )
        self._capture_pointer()
        self.drag_active_changed.emit(True)
        return True

    def _caption_cue_drag_result(
        self,
        state: _CaptionCuePointerState,
        requested_delta: Fraction,
    ) -> tuple[Time, Time, _PixelGeometry] | None:
        """Resolve one cue gesture into frame-aligned start/duration/geometry.

        Every boundary goes through the exact ``Time``/``FrameRate`` mapping the
        Clip move and trim paths use, so a cue can only ever land on an exact
        Sequence frame. A trim hard-stops one frame short of collapsing the cue,
        which keeps every candidate a legal non-empty range.
        """

        projection = self._render_owner.projection
        if projection is None:
            return None
        pixels_per_second = Fraction(projection._pixels_per_second, 1)
        frame_duration = projection._edit_rate.frame_duration
        base = state.base_geometry
        if state.kind in ("clip_effect", "transition"):
            return self._clip_overlay_drag_result(state, requested_delta)
        if state.mode == "move":
            requested_x = max(Fraction(0), base.x + requested_delta)
            start = projection._time_for_content_x(requested_x)
            duration = state.base_duration
            return (
                start,
                duration,
                _PixelGeometry(
                    x=start.to_fraction() * pixels_per_second,
                    y=base.y,
                    width=duration.to_fraction() * pixels_per_second,
                    height=base.height,
                ),
            )
        base_end = state.base_start + state.base_duration
        if state.mode == "trim_start":
            requested_x = max(Fraction(0), base.x + requested_delta)
            start = projection._time_for_content_x(requested_x)
            start = min(start, base_end - frame_duration)
            duration = base_end - start
            return (
                start,
                duration,
                _PixelGeometry(
                    x=start.to_fraction() * pixels_per_second,
                    y=base.y,
                    width=duration.to_fraction() * pixels_per_second,
                    height=base.height,
                ),
            )
        requested_end_x = base.x + base.width + requested_delta
        end = projection._time_for_content_x(requested_end_x)
        end = max(end, state.base_start + frame_duration)
        duration = end - state.base_start
        return (
            state.base_start,
            duration,
            _PixelGeometry(
                x=base.x,
                y=base.y,
                width=duration.to_fraction() * pixels_per_second,
                height=base.height,
            ),
        )

    def _clip_overlay_drag_result(
        self, state: _CaptionCuePointerState, delta: Fraction,
    ) -> tuple[Time, Time, _PixelGeometry] | None:
        projection = self._render_owner.projection
        if projection is None:
            return None
        bounds = self._overlay_bounds.get(state.cue_id)
        if bounds is None:
            return None
        lower, upper, cut, movable = bounds
        frame = projection._edit_rate.frame_duration
        scale = Fraction(projection._pixels_per_second)
        boundary = state.base_start
        if state.mode == "trim_end":
            boundary += state.base_duration
        change = projection._time_for_content_x(
            max(Fraction(0), boundary.to_fraction() * scale + delta)
        ) - boundary
        start = state.base_start
        end = start + state.base_duration
        if state.mode == "move":
            if not movable:
                return None
            start = max(lower, min(start + change, upper - state.base_duration))
            if cut is not None:
                start = max(cut - state.base_duration, min(start, cut))
            end = start + state.base_duration
        elif state.mode == "trim_start":
            start = max(lower, min(start + change, end - frame))
            if cut is not None:
                start = min(start, cut)
            elif not movable and state.base_start == lower:
                start = state.base_start
        else:
            end = min(upper, max(end + change, start + frame))
            if cut is not None:
                end = max(end, cut)
            elif not movable and state.base_start != lower:
                end = state.base_start + state.base_duration
        return start, end - start, _PixelGeometry(
            start.to_fraction() * scale, state.base_geometry.y,
            (end - start).to_fraction() * scale, state.base_geometry.height,
        )

    def _apply_caption_cue_drag(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        state = self._caption_cue_pointer
        if state is None:
            return False
        if not self._caption_cue_correlation_matches(state, envelope):
            # A stale gesture never keeps painting or moves toward a commit.
            self._cancel_caption_cue_gesture()
            return True
        current_x = _fraction_from_float(position.x())
        requested_screen_delta = current_x - state.press_window_x
        if (
            not state.feedback_active
            and abs(requested_screen_delta) < QApplication.startDragDistance()
        ):
            return True
        state.feedback_active = True
        result = self._caption_cue_drag_result(
            state,
            requested_screen_delta / state.press_scale,
        )
        if result is None:
            self._cancel_caption_cue_gesture()
            return True
        start, duration, geometry = result
        state.pending_start = start
        state.pending_duration = duration
        state.drag_geometry = geometry
        self._publish_caption_cue_visual()
        self._set_pointer_cursor(
            Qt.CursorShape.SizeAllCursor
            if state.mode == "move"
            else Qt.CursorShape.SizeHorCursor
        )
        return True

    def _release_caption_cue_pointer(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> _CaptionCueEditRequest | None:
        """Turn one release into at most one typed caption cue request."""

        state = self._caption_cue_pointer
        if state is None:
            return None
        if not self._caption_cue_correlation_matches(state, envelope):
            # A tab switch, an unrelated Project edit or a stale revision
            # aborts the gesture without dispatching anything.
            self._cancel_caption_cue_gesture()
            return None
        requested_screen_delta = (
            _fraction_from_float(position.x()) - state.press_window_x
        )
        if (
            not state.feedback_active
            and abs(requested_screen_delta) < QApplication.startDragDistance()
        ):
            # A click selected the cue at press time; it is not an edit.
            self._finish_caption_cue_gesture()
            return None
        result = self._caption_cue_drag_result(
            state,
            requested_screen_delta / state.press_scale,
        )
        request: _CaptionCueEditRequest | None = None
        if result is not None:
            start, duration, _geometry = result
            if start != state.base_start or duration != state.base_duration:
                request = _CaptionCueEditRequest(
                    visual_key=state.visual_key,
                    track_id=state.track_id,
                    cue_id=state.cue_id,
                    start=start,
                    duration=duration,
                    mode=state.mode,
                    correlation=state.correlation,
                    kind=state.kind,
                )
        self._finish_caption_cue_gesture()
        if request is not None:
            self._last_caption_cue_request = request
            self.caption_cue_edit_requested.emit(request)
        return request

    def _clear_caption_cue_state(self) -> None:
        self._caption_cue_pointer = None
        self._left_press_handled = False
        self._hover_hit = None
        self._last_pointer_window_x = None

    def _finish_caption_cue_gesture(self) -> None:
        was_active = self._caption_cue_pointer is not None
        self._clear_caption_cue_state()
        self._set_pointer_visual()
        self._release_pointer_capture()
        self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        if was_active:
            self.drag_active_changed.emit(False)

    def _cancel_caption_cue_gesture(self) -> bool:
        """Abort one caption cue gesture with zero Project side effects."""

        if self._caption_cue_pointer is None:
            return False
        self._finish_caption_cue_gesture()
        return True

    def _request_overlay_duration(self, window_pos: QPointF) -> bool:
        """Ask the existing transition editor for the exact frame duration.

        A double-click is the FilmCraft gesture for Set Transition Duration. The
        Timeline never opens a second duration owner: it selects the transition
        and reveals the one editor that already owns the frame spin box.
        """

        envelope = self._input_envelope()
        if envelope is None:
            return False
        if self._media_drag_context is not None or self._blade_enabled:
            return False
        if self._qml_owns_pointer_at(window_pos):
            return False
        hit = self._caption_cue_hit_at(_as_qpointf(window_pos), envelope)
        if hit is None or hit.kind != "transition":
            return False
        self._hover_hit = None
        self._hover_caption_cue_key = hit.visual_key
        self._set_pointer_visual()
        self.clip_overlay_selected.emit(hit.kind, hit.cue_id)
        self.overlay_duration_requested.emit(hit.kind, hit.cue_id)
        return True

    # -- Clip volume line gesture ---------------------------------------

    def _volume_line_window_y(
        self,
        card: _TimelineRenderCard,
        line: _TimelineAudioLevelLine,
        position: Fraction,
        envelope: _TimelineRenderEnvelope,
    ) -> Fraction:
        """Return the window-space y of one volume line at `position`."""

        _left, top, _width, _height = self._card_window_geometry(
            card, envelope
        )
        offset = line.lane_top + line.lane_height * (
            Fraction(1) - position
        )
        return top + offset

    def _volume_line_at(
        self,
        window_pos: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[_TimelineRenderCard, _TimelineAudioLevelLine] | None:
        """Resolve the Audio Element volume line under the pointer.

        The line is the innermost precise target of a card: it is checked
        before the card body and before a placed transition block, and it never
        widens the card's own trim lanes.
        """

        current_x = _fraction_from_float(window_pos.x())
        current_y = _fraction_from_float(window_pos.y())
        for card in reversed(envelope.snapshot.cards):
            if not card.audio_levels:
                continue
            left, top, width, height = self._card_window_geometry(
                card, envelope
            )
            if not (left <= current_x <= left + width):
                continue
            if current_x - left <= _EDGE_LANE_WIDTH / 2:
                continue
            if left + width - current_x <= _EDGE_LANE_WIDTH / 2:
                continue
            for line in card.audio_levels:
                line_y = self._volume_line_window_y(
                    card,
                    line,
                    _audio_level_position(line.level_db),
                    envelope,
                )
                if top > line_y or line_y > top + height:
                    continue
                if abs(current_y - line_y) <= _VOLUME_LINE_HIT_PX:
                    return card, line
        return None

    def _set_hover_volume_line(self, element_visual_key: str | None) -> None:
        """Publish the hovered volume line without repeating a value."""

        if self._hover_volume_line_key == element_visual_key:
            return
        self._hover_volume_line_key = element_visual_key
        self._publish_audio_level_pointer()

    def _begin_volume_line_press(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        """Arm one volume-line drag on an unlocked Media Track."""

        hit = self._volume_line_at(position, envelope)
        if hit is None:
            return False
        card, line = hit
        projection = self._render_owner.projection
        if projection is None:
            return False
        clip_id = str(projection._resolve_clip_id(card.visual_key))
        track_id = projection._member_track_id(card.visual_key)
        if track_id is None:
            return False
        self._hover_hit = None
        self._hover_caption_cue_key = None
        self._hover_volume_line_key = line.element_visual_key
        if projection._member_track_locked(card.visual_key):
            # A locked Media Track keeps showing its levels read-only and never
            # arms a gesture or dispatches a level edit.
            self._set_pointer_visual()
            self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
            return True
        self._volume_line_pointer = _VolumeLinePointerState(
            card_visual_key=card.visual_key,
            element_visual_key=line.element_visual_key,
            clip_id=clip_id,
            element_id=str(
                projection._resolve_audio_level_element(
                    line.element_visual_key
                )
            ),
            track_id=track_id,
            press_window_y=_fraction_from_float(position.y()),
            lane_height=line.lane_height,
            base_position=_audio_level_position(line.level_db),
            base_level_db=line.level_db,
            correlation=self._caption_cue_correlation(envelope),
            pending_level_db=line.level_db,
        )
        self._rejection_from_drag = False
        self._publish_audio_level_pointer()
        self._set_pointer_visual()
        self._set_pointer_cursor(Qt.CursorShape.SizeVerCursor)
        self._capture_pointer()
        self.audio_level_gesture_changed.emit(True)
        return True

    def _volume_line_gesture_current(
        self,
        state: _VolumeLinePointerState,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        """Return whether one frozen volume drag is still current."""

        if self._closed or not self._acceptance_active:
            return False
        if not self._render_owner.accepts(envelope):
            return False
        if self._caption_cue_correlation(envelope) != state.correlation:
            return False
        card = self._card_for_key(envelope, state.card_visual_key)
        if card is None:
            return False
        return any(
            line.element_visual_key == state.element_visual_key
            for line in card.audio_levels
        )

    def _audio_level_candidate(
        self,
        state: _VolumeLinePointerState,
        window_y: Fraction,
    ) -> Fraction:
        """Resolve the pointer height into one exact candidate level."""

        if state.lane_height <= 0:
            return state.base_level_db
        delta = (state.press_window_y - window_y) / state.lane_height
        return _audio_level_from_position(state.base_position + delta)

    def _apply_volume_line_drag(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> bool:
        state = self._volume_line_pointer
        if state is None:
            return False
        if not self._volume_line_gesture_current(state, envelope):
            self._cancel_volume_line_gesture()
            return True
        window_y = _fraction_from_float(position.y())
        if not state.feedback_active and abs(
            window_y - state.press_window_y
        ) < QApplication.startDragDistance():
            return True
        state.feedback_active = True
        level = self._audio_level_candidate(state, window_y)
        if level != state.pending_level_db:
            state.pending_level_db = level
            if level == state.base_level_db:
                self.audio_level_preview_cleared.emit()
            else:
                self.audio_level_draft_previewed.emit(
                    MonitorAudioLevelDraft(
                        state.track_id,
                        clip_id=state.clip_id,
                        element_id=state.element_id,
                        element_level_adjustment_db=(
                            level - state.base_level_db
                        ),
                    )
                )
        self._publish_audio_level_pointer()
        self._set_pointer_cursor(Qt.CursorShape.SizeVerCursor)
        return True

    def _release_volume_line_pointer(
        self,
        position: QPointF,
        envelope: _TimelineRenderEnvelope,
    ) -> _AudioLevelEditRequest | None:
        """Turn one release into at most one exact level commit request."""

        state = self._volume_line_pointer
        if state is None:
            return None
        if not self._volume_line_gesture_current(state, envelope):
            self._cancel_volume_line_gesture()
            return None
        window_y = _fraction_from_float(position.y())
        request: _AudioLevelEditRequest | None = None
        if state.feedback_active:
            level = self._audio_level_candidate(state, window_y)
            if level != state.base_level_db:
                request = _AudioLevelEditRequest(
                    clip_id=state.clip_id,
                    element_id=state.element_id,
                    track_id=state.track_id,
                    level_db=level,
                )
        self._finish_volume_line_gesture()
        if request is None:
            self.audio_level_preview_cleared.emit()
        else:
            self.audio_level_commit_requested.emit(request)
        return request

    def _clear_volume_line_state(self) -> None:
        self._volume_line_pointer = None
        self._left_press_handled = False
        self._hover_hit = None
        self._last_pointer_window_x = None
        self._hover_volume_line_key = None

    def _finish_volume_line_gesture(self) -> None:
        was_active = self._volume_line_pointer is not None
        self._clear_volume_line_state()
        self._publish_audio_level_pointer()
        self._release_pointer_capture()
        self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        if was_active:
            self.audio_level_gesture_changed.emit(False)

    def _cancel_volume_line_gesture(self) -> bool:
        """Abort one volume drag, reclaiming its monitor draft."""

        if self._volume_line_pointer is None:
            return False
        self._finish_volume_line_gesture()
        self.audio_level_preview_cleared.emit()
        return True

    def _publish_audio_level_pointer(self) -> None:
        view = self._quick_view
        if view is None:
            return
        try:
            root = view.rootObject()
        except RuntimeError:
            return
        if root is None:
            return
        state = self._volume_line_pointer
        if state is not None:
            card_left, _top, card_width, _height = 0.0, 0.0, 0.0, 0.0
            envelope = self._accepted_render_envelope
            card = (
                self._card_for_key(envelope, state.card_visual_key)
                if envelope is not None else None
            )
            if card is not None and envelope is not None:
                left, top, width, height = self._card_window_geometry(
                    card, envelope
                )
                card_left, _top, card_width, _height = (
                    float(left), float(top), float(width), float(height)
                )
            pointer_x = 0.0
            if self._last_pointer_window_x is not None and card_width > 0:
                pointer_x = min(
                    max(
                        float(self._last_pointer_window_x) - card_left,
                        0.0,
                    ),
                    card_width,
                )
            payload: dict[str, object] = {
                "cardKey": state.card_visual_key,
                "elementKey": state.element_visual_key,
                "pressed": True,
                "dragging": state.feedback_active,
                "pointerX": pointer_x,
                "position": float(
                    _audio_level_position(state.pending_level_db)
                ),
                "tipText": _audio_level_tip(state.pending_level_db),
            }
        elif self._hover_volume_line_key is not None:
            payload = {
                "elementKey": self._hover_volume_line_key,
                "pressed": False,
                "dragging": False,
            }
        else:
            payload = {}
        if payload == self._qml_audio_level_pointer:
            return
        root.setProperty("audioLevelPointer", payload)
        self._qml_audio_level_pointer = payload


    def _publish_caption_cue_visual(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                self._set_qml_caption_cue_visual(root)
        except RuntimeError:
            return

    def _set_qml_caption_cue_visual(self, root: object) -> None:
        state = self._caption_cue_pointer
        hover_key = self._hover_caption_cue_key
        if state is not None:
            pointer: dict[str, object] = {
                "visualKey": state.visual_key,
                "edge": "" if state.mode == "move" else state.mode,
                "pressed": True,
                "dragging": state.feedback_active,
            }
        elif hover_key is not None:
            pointer = {
                "visualKey": hover_key,
                "edge": "",
                "pressed": False,
                "dragging": False,
            }
        else:
            pointer = {}
        root.setProperty("captionCuePointer", pointer)
        geometry = None if state is None else state.drag_geometry
        if state is None or geometry is None:
            root.setProperty("captionCueDrag", {})
            return
        root.setProperty(
            "captionCueDrag",
            {
                "visualKey": state.visual_key,
                "mode": state.mode,
                "x": float(geometry.x),
                "y": float(geometry.y),
                "width": float(geometry.width),
                "height": float(geometry.height),
            },
        )

    def _set_caption_cue_rejection_feedback(
        self,
        visual_key: str,
        code: str,
    ) -> bool:
        """Show one structured cue rejection on the exact rendered cue."""

        if not isinstance(visual_key, str) or not visual_key:
            return False
        if not isinstance(code, str) or not code:
            return False
        envelope = self._accepted_render_envelope
        if envelope is None or not any(
            cue.visual_key == visual_key
            for cue in envelope.snapshot.caption_cues
        ):
            return False
        self._rejection_visual = {"visualKey": visual_key, "code": code}
        self._rejection_from_drag = False
        self._publish_rejection_visual()
        return True

    def _finish_pointer_gesture(self) -> None:
        was_active = self._pointer_state is not None
        had_new_track_band = (
            self._active_move_bounds is not None
            and self._active_move_bounds.new_track_id is not None
        )
        if was_active:
            self._publish_drag_overlay(_TimelineDragOverlay(()))
        self._set_snap_feedback(None)
        if self._rejection_from_drag:
            self._clear_timeline_rejection_feedback()
        self._pointer_state = None
        self._active_move_bounds = None
        self._active_trim_bounds = None
        self._active_ripple_trim_bounds = None
        self._active_roll_trim_bounds = None
        self._active_slip_bounds = None
        self._active_slide_bounds = None
        self._hovered_track_id = None
        self._commit_target_track_id = None
        self._clear_move_preview()
        self._move_drag_window_y = None
        self._left_press_handled = False
        self._hover_hit = None
        self._last_pointer_window_x = None
        self._last_viewport_feedback = None
        self._viewport_proposal_requires_focus = True
        self._clear_shared_seam_state()
        self._set_pointer_visual()
        self._release_pointer_capture()
        self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        if had_new_track_band and self._accepted_render_envelope is not None:
            self._sync_scrollbars(self._accepted_render_envelope)
        if was_active:
            self.drag_active_changed.emit(False)

    def _cancel_pointer_interaction(
        self,
        *,
        publish_overlay: bool = True,
    ) -> None:
        self._clear_marquee()
        if self._playhead_pointer is not None:
            pointer = self._playhead_pointer
            self._playhead_pointer = None
            self._left_press_handled = False
            self._clear_scrub_playhead()
            if pointer.scrub_started:
                self.playhead_scrub_released.emit()
            self.drag_active_changed.emit(False)
        if self._marker_pointer is not None:
            self._marker_pointer = None
            self._marker_drag_content_x = None
            self._publish_marker_visual()
            self.drag_active_changed.emit(False)
        caption_cue_active = self._caption_cue_pointer is not None
        if caption_cue_active:
            # Cancel keeps the pre-drag geometry: the accepted envelope is
            # untouched and only the presentation-only drag visual is dropped.
            self._clear_caption_cue_state()
        volume_active = self._volume_line_pointer is not None
        if volume_active:
            self._clear_volume_line_state()
            self._publish_audio_level_pointer()
            self.audio_level_preview_cleared.emit()
            # This gesture owns its own Escape arbitration (it opens no Clip
            # drag binding), so it must end exactly once on every cancel path.
            self.audio_level_gesture_changed.emit(False)
        was_active = self._pointer_state is not None
        had_new_track_band = (
            self._active_move_bounds is not None
            and self._active_move_bounds.new_track_id is not None
        )
        if publish_overlay and was_active:
            self._publish_drag_overlay(_TimelineDragOverlay(()))
        self._set_snap_feedback(None)
        if self._rejection_visual is not None:
            self._clear_timeline_rejection_feedback()
        self._pointer_state = None
        self._active_move_bounds = None
        self._active_trim_bounds = None
        self._active_ripple_trim_bounds = None
        self._active_roll_trim_bounds = None
        self._active_slip_bounds = None
        self._active_slide_bounds = None
        self._hovered_track_id = None
        self._commit_target_track_id = None
        self._clear_move_preview()
        self._move_drag_window_y = None
        self._left_press_handled = False
        self._hover_hit = None
        self._clear_shared_seam_state()
        self._set_pointer_visual()
        self._release_pointer_capture()
        self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        if had_new_track_band and self._accepted_render_envelope is not None:
            self._sync_scrollbars(self._accepted_render_envelope)
        if was_active or caption_cue_active:
            self.drag_active_changed.emit(False)

    def _set_pointer_visual(self) -> None:
        view = self._quick_view
        root = None
        if view is not None:
            try:
                root = view.rootObject()
            except RuntimeError:
                # The renderer can be torn down (for example a queued drag
                # release landing after the window is disposed) while the
                # adapter still holds the view wrapper.
                root = None
        if root is not None:
            self._set_qml_drag_placement_preview(root)
            self._set_qml_caption_cue_visual(root)
        envelope = self._accepted_render_envelope
        hit = self._hover_hit
        if envelope is None:
            self._pointer_visuals = ()
        else:
            state = self._pointer_state
            if state is not None:
                card = self._card_for_key(envelope, state.visual_key)
                if card is None:
                    self._pointer_visuals = ()
                else:
                    self._pointer_visuals = (
                        _pointer_visual_payload(
                            card,
                            edge=(
                                None
                                if state.mode is _PointerMode.MOVE
                                or state.mode.is_advanced_body
                                else state.mode
                            ),
                            mode=(
                                state.mode.value
                                if state.mode.is_advanced_body
                                else None
                            ),
                            pressed=state.mode is not _PointerMode.MOVE,
                            dragging=state.feedback_active,
                        ),
                    )
            elif hit is None:
                self._pointer_visuals = ()
            else:
                card = self._card_for_key(envelope, hit.visual_key)
                self._pointer_visuals = (
                    ()
                    if card is None
                    else (
                        _pointer_visual_payload(
                            card,
                            edge=hit.edge,
                            pressed=False,
                            dragging=False,
                        ),
                    )
                )
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                root.setProperty("pointerVisual", list(self._pointer_visuals))
        except RuntimeError:
            return

    def _set_pointer_cursor(self, cursor: Qt.CursorShape) -> None:
        quick_view = self._quick_view
        container = self._container
        if quick_view is not None:
            try:
                quick_view.setCursor(cursor)
            except RuntimeError:
                pass
        if container is not None:
            try:
                container.setCursor(cursor)
            except RuntimeError:
                pass

    def _focus_input(self) -> None:
        container = self._container
        if container is not None:
            try:
                container.setFocus(Qt.FocusReason.MouseFocusReason)
            except RuntimeError:
                pass
        quick_view = self._quick_view
        if quick_view is not None:
            try:
                quick_view.requestActivate()
            except RuntimeError:
                pass

    def _capture_pointer(self) -> bool:
        if self._pointer_capture_active:
            return True
        quick_view = self._quick_view
        if quick_view is not None:
            try:
                quick_view.setMouseGrabEnabled(True)
                self._pointer_capture_target = "quick_window"
                self._pointer_capture_active = True
                return True
            except (AttributeError, RuntimeError):
                pass
        container = self._container
        if container is None:
            return False
        try:
            container.grabMouse()
            self._pointer_capture_target = "container"
            self._pointer_capture_active = QWidget.mouseGrabber() is container
            return self._pointer_capture_active
        except RuntimeError:
            return False

    def _release_pointer_capture(self) -> None:
        if not self._pointer_capture_active:
            return
        target = self._pointer_capture_target
        quick_view = self._quick_view
        container = self._container
        try:
            if target == "quick_window" and quick_view is not None:
                quick_view.setMouseGrabEnabled(False)
            elif target == "container" and container is not None:
                if QWidget.mouseGrabber() is container:
                    container.releaseMouse()
        except (AttributeError, RuntimeError):
            pass
        finally:
            self._pointer_capture_target = None
            self._pointer_capture_active = False

    def _widgets_to_quick_window(self, position: QPointF) -> QPointF:
        container = self._container
        quick_view = self._quick_view
        if container is None or quick_view is None:
            return _as_qpointf(position)
        try:
            global_position = container.mapToGlobal(QPoint(0, 0))
            window_position = quick_view.mapToGlobal(QPoint(0, 0))
        except RuntimeError:
            return _as_qpointf(position)
        return QPointF(
            position.x() + global_position.x() - window_position.x(),
            position.y() + global_position.y() - window_position.y(),
        )

    def _quick_window_to_widgets(self, position: QPointF) -> QPointF:
        container = self._container
        quick_view = self._quick_view
        if container is None or quick_view is None:
            return _as_qpointf(position)
        try:
            global_position = quick_view.mapToGlobal(QPoint(0, 0))
            container_position = container.mapToGlobal(QPoint(0, 0))
        except RuntimeError:
            return _as_qpointf(position)
        return QPointF(
            position.x() + global_position.x() - container_position.x(),
            position.y() + global_position.y() - container_position.y(),
        )

    def _configure_scrollbars(self) -> None:
        for axis, bar, object_name in (
            (
                "horizontal",
                self._horizontal_scrollbar,
                "timelineHorizontalScrollBar",
            ),
            (
                "vertical",
                self._vertical_scrollbar,
                "timelineVerticalScrollBar",
            ),
        ):
            bar.setObjectName(object_name)
            bar.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            bar.setTracking(True)
            bar.installEventFilter(self)
            bar.valueChanged.connect(
                lambda value, name=axis: self._on_scrollbar_value_changed(
                    name,
                    value,
                )
            )
            bar.actionTriggered.connect(
                lambda action, name=axis: self._on_scrollbar_action_triggered(
                    name,
                    action,
                )
            )
            bar.hide()
            bar.setEnabled(False)

    def _scrollbar_gutter(self) -> tuple[int, int]:
        try:
            self._horizontal_scrollbar.ensurePolished()
            self._vertical_scrollbar.ensurePolished()
            horizontal_size = self._horizontal_scrollbar.sizeHint()
            vertical_size = self._vertical_scrollbar.sizeHint()
            return (
                max(1, int(horizontal_size.height())),
                max(1, int(vertical_size.width())),
            )
        except RuntimeError:
            return 1, 1

    def _calculate_scrollbar_layout(
        self,
        envelope: _TimelineRenderEnvelope,
        *,
        horizontal_scale: Fraction | None = None,
        navigation_end_scene_x: Fraction | None = None,
        framing_inset_x: Fraction | None = None,
    ) -> _TimelineScrollBarLayout:
        projection = self._render_owner.projection
        if projection is None:
            raise RuntimeError("Timeline projection is unavailable")
        scale = (
            envelope.viewport.horizontal_scale
            if horizontal_scale is None
            else Fraction(horizontal_scale)
        )
        if scale <= 0:
            raise ValueError("Timeline scrollbar scale must be positive")
        navigation_end = (
            self._current_navigation_end_scene_x()
            if navigation_end_scene_x is None
            else Fraction(navigation_end_scene_x)
        )
        navigation_end = max(Fraction(0), navigation_end)
        inset = (
            self._viewport_framing_inset(envelope)
            if framing_inset_x is None
            else Fraction(framing_inset_x)
        )
        if inset < 0:
            raise ValueError("Timeline scrollbar framing inset is negative")
        horizontal_extent, vertical_extent = self._scrollbar_gutter()
        outer_width, outer_height = self._outer_size()
        # ``TE-REQ-115``: while a Media drag is armed on a non-empty
        # Timeline the presentation reserves one extra reachable band below the
        # last Track, so the explicit new-Track canvas stays reachable even when
        # the Track stack fills the viewport. The band is presentation only: it
        # is never a real Track and never enters Project/schema/history.
        band = (
            _EMPTY_TIMELINE_LANE_HEIGHT
            if self._new_track_band_active(
                has_tracks=bool(envelope.snapshot.tracks)
            )
            else Fraction(0)
        )
        content_height = projection.snapshot.content_height + band
        horizontal_visible = False
        vertical_visible = False
        for _ in range(4):
            inner_width = max(
                0,
                outer_width
                - (vertical_extent if vertical_visible else 0),
            )
            inner_height = max(
                0,
                outer_height
                - (horizontal_extent if horizontal_visible else 0),
            )
            horizontal_overflow = (
                inner_width <= 0
                or inner_width - _TIMELINE_GUTTER_WIDTH - 2 * inset <= 0
                or navigation_end * scale
                + _TIMELINE_GUTTER_WIDTH
                + 2 * inset
                > inner_width
            )
            vertical_overflow = (
                inner_height <= 0
                or content_height > inner_height
            )
            next_visible = horizontal_overflow, vertical_overflow
            if next_visible == (horizontal_visible, vertical_visible):
                break
            horizontal_visible, vertical_visible = next_visible

        inner_width = max(
            0,
            outer_width - (vertical_extent if vertical_visible else 0),
        )
        inner_height = max(
            0,
            outer_height - (horizontal_extent if horizontal_visible else 0),
        )
        visible_width = max(
            Fraction(0),
            Fraction(inner_width) - _TIMELINE_GUTTER_WIDTH - 2 * inset,
        )
        visible_scene_width = visible_width / scale
        horizontal_max_offset = max(
            Fraction(0),
            navigation_end - visible_scene_width,
        )
        vertical_max_offset = max(
            Fraction(0),
            content_height - inner_height,
        )
        return _TimelineScrollBarLayout(
            inner_width=inner_width,
            inner_height=inner_height,
            horizontal_visible=horizontal_visible,
            vertical_visible=vertical_visible,
            horizontal_extent=horizontal_extent,
            vertical_extent=vertical_extent,
            navigation_end_scene_x=navigation_end,
            horizontal_max_offset=horizontal_max_offset,
            vertical_max_offset=vertical_max_offset,
        )

    def _scrollbar_layout_key(
        self,
        envelope: _TimelineRenderEnvelope,
        layout: _TimelineScrollBarLayout,
    ) -> tuple[object, ...]:
        return (
            self._acceptance_generation,
            envelope.renderer_epoch,
            envelope.render_generation,
            envelope.viewport_revision,
            layout.inner_width,
            layout.inner_height,
            layout.horizontal_visible,
            layout.vertical_visible,
        )

    def _sync_scrollbars(
        self,
        envelope: _TimelineRenderEnvelope,
        *,
        schedule_proposal: bool = True,
    ) -> _TimelineScrollBarLayout:
        layout = self._calculate_scrollbar_layout(envelope)
        self._scrollbar_layout = layout
        self._apply_scrollbar_layout(
            envelope,
            layout,
            framing_inset_x=self._viewport_framing_inset(envelope),
        )
        needs_proposal = self._scrollbar_layout_needs_proposal(
            envelope,
            layout,
        )
        if schedule_proposal and needs_proposal:
            self._schedule_viewport_proposal()
        elif not needs_proposal and self._viewport_schedule_pending:
            self._viewport_schedule_serial += 1
            self._viewport_schedule_pending = False
            self._viewport_schedule_key = None
        return layout

    def _calculate_default_horizontal_scale(
        self,
        usable_width: Fraction,
        pixels_per_second: int,
    ) -> Fraction:
        span_seconds = Fraction(120, 1)
        raw_scale = usable_width / (Fraction(pixels_per_second) * span_seconds)
        return min(
            _MAX_HORIZONTAL_SCALE,
            max(_MIN_HORIZONTAL_SCALE, raw_scale),
        )

    def _scrollbar_layout_needs_proposal(
        self,
        envelope: _TimelineRenderEnvelope,
        layout: _TimelineScrollBarLayout,
    ) -> bool:
        expected_size = tuple(Fraction(value) for value in layout.inner_size)
        clamped_offset = (
            min(
                max(Fraction(0), envelope.viewport.offset_x),
                layout.horizontal_max_offset,
            ),
            min(
                max(Fraction(0), envelope.viewport.offset_y),
                layout.vertical_max_offset,
            ),
        )
        needs_default_scale = (
            not self._default_viewport_initialized
            and (
                Fraction(layout.inner_width)
                - _TIMELINE_GUTTER_WIDTH
                - 2 * self._viewport_framing_inset(envelope)
            ) > 100
        )
        return (
            needs_default_scale
            or envelope.viewport.framing_inset_x
            != self._viewport_framing_inset(envelope)
            or envelope.viewport.logical_viewport_size != expected_size
            or envelope.viewport.offset != clamped_offset
        )

    def _apply_scrollbar_layout(
        self,
        envelope: _TimelineRenderEnvelope,
        layout: _TimelineScrollBarLayout,
        *,
        framing_inset_x: Fraction | None = None,
    ) -> None:
        container = self._container
        if container is not None:
            try:
                container.setGeometry(
                    0,
                    0,
                    layout.inner_width,
                    layout.inner_height,
                )
                container.show()
            except RuntimeError:
                pass

        horizontal = self._horizontal_scrollbar
        vertical = self._vertical_scrollbar
        horizontal_value = _scrollbar_value_for_offset(
            envelope.viewport.offset_x,
            layout.horizontal_max_offset,
        )
        vertical_value = _scrollbar_value_for_offset(
            envelope.viewport.offset_y,
            layout.vertical_max_offset,
        )
        self._scrollbar_syncing = True
        try:
            horizontal.setGeometry(
                0,
                layout.inner_height,
                layout.inner_width,
                layout.horizontal_extent if layout.horizontal_visible else 0,
            )
            vertical.setGeometry(
                layout.inner_width,
                0,
                layout.vertical_extent if layout.vertical_visible else 0,
                layout.inner_height,
            )
            self._configure_scrollbar(
                horizontal,
                visible=layout.horizontal_visible,
                value=horizontal_value,
                maximum_offset=layout.horizontal_max_offset,
                page_extent=self._horizontal_page_extent(
                    envelope,
                    layout,
                    framing_inset_x=framing_inset_x,
                ),
            )
            self._configure_scrollbar(
                vertical,
                visible=layout.vertical_visible,
                value=vertical_value,
                maximum_offset=layout.vertical_max_offset,
                page_extent=Fraction(layout.inner_height),
            )
        finally:
            self._scrollbar_syncing = False
        self._last_accepted_scrollbar_values = (
            horizontal.value(),
            vertical.value(),
        )

    def _horizontal_page_extent(
        self,
        envelope: _TimelineRenderEnvelope,
        layout: _TimelineScrollBarLayout,
        *,
        framing_inset_x: Fraction | None = None,
    ) -> Fraction:
        inset = (
            self._viewport_framing_inset(envelope)
            if framing_inset_x is None
            else Fraction(framing_inset_x)
        )
        visible_width = max(
            Fraction(0),
            Fraction(layout.inner_width)
            - _TIMELINE_GUTTER_WIDTH
            - 2 * inset,
        )
        return visible_width / envelope.viewport.horizontal_scale

    def _configure_scrollbar(
        self,
        bar: QScrollBar,
        *,
        visible: bool,
        value: int,
        maximum_offset: Fraction,
        page_extent: Fraction,
    ) -> None:
        if visible:
            bar.setRange(0, _SCROLLBAR_MAXIMUM)
            bar.setPageStep(
                max(
                    1,
                    _scrollbar_value_for_offset(page_extent, maximum_offset),
                )
            )
            bar.setSingleStep(
                max(
                    1,
                    _scrollbar_value_for_offset(
                        min(maximum_offset, Fraction(_WHEEL_SCROLL_STEP)),
                        maximum_offset,
                    ),
                )
            )
            bar.setValue(value)
            bar.setEnabled(True)
            bar.show()
            return
        bar.setRange(0, 0)
        bar.setPageStep(0)
        bar.setSingleStep(1)
        bar.setValue(0)
        bar.setEnabled(False)
        bar.hide()

    def _on_scrollbar_value_changed(self, axis: str, value: int) -> None:
        if self._scrollbar_syncing:
            return
        self.disarm_playhead_follow()
        envelope = self._input_envelope()
        layout = self._scrollbar_layout
        if envelope is None or layout is None:
            self._restore_scrollbar_values()
            return
        if axis == "horizontal":
            maximum_offset = layout.horizontal_max_offset
            next_x = _offset_for_scrollbar_value(value, maximum_offset)
            next_offset = next_x, envelope.viewport.offset_y
        elif axis == "vertical":
            maximum_offset = layout.vertical_max_offset
            next_y = _offset_for_scrollbar_value(value, maximum_offset)
            next_offset = envelope.viewport.offset_x, next_y
        else:
            raise ValueError("unsupported Timeline scrollbar axis")
        if next_offset == envelope.viewport.offset:
            return
        framing_inset = self._viewport_framing_inset(envelope)
        payload = self._viewport_payload_from_qt(
            offset=next_offset,
            logical_viewport_size=(
                Fraction(layout.inner_width),
                Fraction(layout.inner_height),
            ),
            framing_inset_x=framing_inset,
            navigation_end_scene_x=layout.navigation_end_scene_x,
        )
        if payload is None:
            self._restore_scrollbar_values()
            return
        self._focus_input()
        previous = self._accepted_render_envelope
        self._emit_viewport_proposal(payload, requires_focus=False)
        accepted = self._accepted_render_envelope
        if (
            accepted is None
            or accepted is previous
            or accepted.viewport != payload
        ):
            self._restore_scrollbar_values()

    def _on_scrollbar_action_triggered(
        self,
        axis: str,
        action: object,
    ) -> None:
        if axis != "horizontal" or self._scrollbar_pointer_axis != axis:
            return
        single_step_forward = (
            QAbstractSlider.SliderAction.SliderSingleStepAdd
        )
        action_value = getattr(action, "value", action)
        single_step_forward_value = getattr(
            single_step_forward,
            "value",
            single_step_forward,
        )
        is_single_step_forward = (
            action_value == single_step_forward_value
        )
        if (
            not is_single_step_forward
            or self._scrollbar_tail_extension_consumed
        ):
            return

        envelope = self._input_envelope()
        layout = self._scrollbar_layout
        if envelope is None or layout is None or not layout.horizontal_visible:
            self._restore_scrollbar_values()
            self._clear_scrollbar_pointer_press()
            return
        horizontal = self._horizontal_scrollbar
        if (
            horizontal.value() != horizontal.maximum()
            or envelope.viewport.offset_x != layout.horizontal_max_offset
        ):
            return

        single_step_offset = _offset_for_scrollbar_value(
            horizontal.singleStep(),
            layout.horizontal_max_offset,
        )
        if single_step_offset <= 0:
            self._restore_scrollbar_values()
            self._clear_scrollbar_pointer_press()
            return

        self._scrollbar_tail_extension_consumed = True
        previous = self._accepted_render_envelope
        previous_high_water = self._navigation_tail_high_water
        previous_pending_tail = self._pending_navigation_tail_high_water
        previous_feedback = self._last_viewport_feedback
        self._propose_scroll(
            single_step_offset * envelope.viewport.horizontal_scale,
            Fraction(0),
        )
        accepted = self._accepted_render_envelope
        current_high_water = self._navigation_tail_high_water
        high_water_extended = (
            (
                previous_high_water is None
                and current_high_water is not None
            )
            or (
                previous_high_water is not None
                and current_high_water is not None
                and current_high_water > previous_high_water
            )
        )
        accepted_tail = (
            previous is not None
            and accepted is not None
            and accepted is not previous
            and accepted.viewport.offset_x > previous.viewport.offset_x
            and high_water_extended
        )
        if accepted_tail:
            return

        self._navigation_tail_high_water = previous_high_water
        self._last_viewport_feedback = previous_feedback
        if self._pending_navigation_tail_high_water is not (
            previous_pending_tail
        ):
            self._pending_navigation_tail_high_water = previous_pending_tail
        if (
            not self._acceptance_active
            or self._accepted_render_envelope is None
        ):
            self._reset_scrollbars()
            return
        self._restore_scrollbar_values()
        self._clear_scrollbar_pointer_press()

    def _clear_scrollbar_pointer_press(self) -> None:
        self._scrollbar_pointer_axis = None
        self._scrollbar_tail_extension_consumed = False

    def _restore_scrollbar_values(self) -> None:
        horizontal_value, vertical_value = (
            self._last_accepted_scrollbar_values
        )
        self._scrollbar_syncing = True
        try:
            self._horizontal_scrollbar.setValue(horizontal_value)
            self._vertical_scrollbar.setValue(vertical_value)
        finally:
            self._scrollbar_syncing = False

    def _reset_scrollbars(self) -> None:
        self._scrollbar_layout = None
        self._last_accepted_scrollbar_values = (0, 0)
        self._clear_scrollbar_pointer_press()
        self._scrollbar_syncing = True
        try:
            for bar in (
                self._horizontal_scrollbar,
                self._vertical_scrollbar,
            ):
                bar.setRange(0, 0)
                bar.setPageStep(0)
                bar.setValue(0)
                bar.setEnabled(False)
                bar.hide()
        finally:
            self._scrollbar_syncing = False
        container = self._container
        if container is not None:
            try:
                width, height = self._outer_size()
                container.setGeometry(0, 0, width, height)
            except RuntimeError:
                pass

    def _outer_size(self) -> tuple[int, int]:
        return max(0, int(self.width())), max(0, int(self.height()))

    def _viewport_size(self) -> tuple[int, int]:
        container = self._container
        if container is not None:
            width = container.width()
            height = container.height()
        else:
            quick_view = self._quick_view
            width = 0 if quick_view is None else quick_view.width()
            height = 0 if quick_view is None else quick_view.height()
        return max(0, int(width)), max(0, int(height))

    def _viewport_framing_inset(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> Fraction:
        if self._initial_framing_pending:
            return _FIT_PADDING
        return envelope.viewport.framing_inset_x

    def _base_navigation_end_seconds(self) -> Fraction:
        projection = self._render_owner.projection
        if projection is None:
            return Fraction(1, 1)
        pixels_per_second = Fraction(projection._pixels_per_second)
        content_seconds = (
            Fraction(projection.snapshot.content_width) / pixels_per_second
        )
        duration_seconds = projection._duration.to_fraction()
        playhead_seconds = projection._playhead.to_fraction()
        return max(
            Fraction(1, 1),
            content_seconds,
            duration_seconds,
            playhead_seconds,
        )

    def _current_navigation_end_scene_x(self) -> Fraction:
        projection = self._render_owner.projection
        if projection is None:
            return Fraction(0, 1)
        base_seconds = self._base_navigation_end_seconds()
        high_water = max(
            base_seconds,
            self._navigation_tail_high_water or Fraction(0, 1),
        )
        return high_water * Fraction(
            projection._pixels_per_second
        )

    def reset_navigation_tail_high_water(self) -> None:
        """Reset the navigation tail high-water when project content shrinks."""
        self._navigation_tail_high_water = None
        self._pending_navigation_tail_high_water = None

    def _navigation_end_scene_x(self) -> Fraction:
        projection = self._render_owner.projection
        if projection is None:
            return Fraction(0, 1)
        base_seconds = self._base_navigation_end_seconds()
        self._navigation_tail_high_water = max(
            base_seconds,
            self._navigation_tail_high_water or Fraction(0, 1),
        )
        return self._navigation_tail_high_water * Fraction(
            projection._pixels_per_second
        )

    def _update_navigation_range(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> None:
        del envelope
        self._navigation_end_scene_x()

    def _viewport_payload_from_qt(
        self,
        *,
        horizontal_scale: Fraction | None = None,
        offset: tuple[Fraction, Fraction] | None = None,
        logical_viewport_size: tuple[Fraction, Fraction] | None = None,
        framing_inset_x: Fraction | None = None,
        navigation_end_scene_x: Fraction | None = None,
    ) -> _TimelineViewportPayload | None:
        envelope = self._accepted_render_envelope
        projection = self._render_owner.projection
        if envelope is None or projection is None:
            return None
        scale = (
            envelope.viewport.horizontal_scale
            if horizontal_scale is None
            else horizontal_scale
        )
        if scale <= 0:
            return None
        current_offset = envelope.viewport.offset if offset is None else offset
        if logical_viewport_size is None:
            width, height = self._viewport_size()
            size = (Fraction(width), Fraction(height))
        else:
            size = logical_viewport_size
        viewport_width, viewport_height = size
        if viewport_width <= 0 or viewport_height <= 0:
            return None
        inset = (
            self._viewport_framing_inset(envelope)
            if framing_inset_x is None
            else Fraction(framing_inset_x)
        )
        if (
            inset < 0
            or inset * 2 + _TIMELINE_GUTTER_WIDTH >= viewport_width
        ):
            return None
        offset = self._clamp_viewport_offset(
            scale,
            current_offset,
            size,
            framing_inset_x=inset,
            navigation_end_scene_x=navigation_end_scene_x,
        )
        navigation_end = (
            self._current_navigation_end_scene_x()
            if navigation_end_scene_x is None
            else Fraction(navigation_end_scene_x)
        )
        visible_start_x = min(max(offset[0], Fraction(0)), navigation_end)
        visible_end_x = min(
            offset[0]
            + (
                viewport_width
                - _TIMELINE_GUTTER_WIDTH
                - 2 * inset
            )
            / scale,
            navigation_end,
        )
        if visible_end_x <= visible_start_x:
            visible_start_x = Fraction(0)
            visible_end_x = min(
                navigation_end,
                (viewport_width - _TIMELINE_GUTTER_WIDTH) / scale,
            )
        pixels_per_second = Fraction(projection._pixels_per_second)
        visible_time_range = TimeRange.from_start_end(
            Time.seconds(visible_start_x / pixels_per_second),
            Time.seconds(visible_end_x / pixels_per_second),
        )
        quick_view = self._quick_view
        dpr_value = 1.0 if quick_view is None else quick_view.devicePixelRatio()
        return _TimelineViewportPayload(
            horizontal_scale=scale,
            offset=offset,
            logical_viewport_size=size,
            normalized_dpr=_normalized_dpr(dpr_value),
            visible_time_range=visible_time_range,
            framing_inset_x=inset,
        )

    def _clamp_viewport_offset(
        self,
        scale: Fraction,
        offset: tuple[Fraction, Fraction],
        size: tuple[Fraction, Fraction],
        *,
        framing_inset_x: Fraction = Fraction(0),
        navigation_end_scene_x: Fraction | None = None,
    ) -> tuple[Fraction, Fraction]:
        projection = self._render_owner.projection
        if projection is None:
            return offset
        width, height = size
        navigation_end = (
            self._current_navigation_end_scene_x()
            if navigation_end_scene_x is None
            else Fraction(navigation_end_scene_x)
        )
        max_x = max(
            Fraction(0),
            navigation_end
            - (
                width
                - _TIMELINE_GUTTER_WIDTH
                - 2 * framing_inset_x
            )
            / scale,
        )
        band = (
            _EMPTY_TIMELINE_LANE_HEIGHT
            if self._new_track_band_active(
                has_tracks=bool(projection.snapshot.tracks)
            )
            else Fraction(0)
        )
        content_height = Fraction(projection.snapshot.content_height) + band
        max_y = max(
            Fraction(0),
            content_height - height,
        )
        return (
            min(max(Fraction(0), offset[0]), max_x),
            min(max(Fraction(0), offset[1]), max_y),
        )

    def _request_viewport_proposal(self) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        layout = self._sync_scrollbars(
            envelope,
            schedule_proposal=False,
        )
        scale = None
        if not self._default_viewport_initialized:
            usable_width = (
                Fraction(layout.inner_width)
                - _TIMELINE_GUTTER_WIDTH
                - 2 * self._viewport_framing_inset(envelope)
            )
            projection = self._render_owner.projection
            pps = 100 if projection is None else projection._pixels_per_second
            if usable_width > 100:
                scale = self._calculate_default_horizontal_scale(usable_width, pps)
                self._default_viewport_initialized = True

        payload = self._viewport_payload_from_qt(
            horizontal_scale=scale,
            logical_viewport_size=(
                Fraction(layout.inner_width),
                Fraction(layout.inner_height),
            ),
            framing_inset_x=self._viewport_framing_inset(envelope),
            navigation_end_scene_x=layout.navigation_end_scene_x,
        )
        if payload is None:
            return False
        return self._emit_viewport_proposal(
            payload,
            requires_focus=False,
        )

    def _emit_viewport_proposal(
        self,
        payload: _TimelineViewportPayload,
        *,
        requires_focus: bool = True,
    ) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        if not isinstance(requires_focus, bool):
            raise TypeError("requires_focus must be a bool")
        proposal = _TimelineViewportProposal(
            payload=payload,
            tab_id=envelope.tab_id,
            session_id=envelope.session_id,
            runtime_id=envelope.runtime_id,
            runtime_generation=envelope.runtime_generation,
            base_viewport_revision=envelope.viewport_revision,
            renderer_epoch=envelope.renderer_epoch,
            render_generation=envelope.render_generation,
        )
        previous_requires_focus = self._viewport_proposal_requires_focus
        self._viewport_proposal_requires_focus = requires_focus
        try:
            self.viewport_proposal.emit(proposal)
        finally:
            self._viewport_proposal_requires_focus = previous_requires_focus
        return True

    def _resolve_anchor_x(self, anchor_x: Fraction | None) -> Fraction:
        width, _height = self._viewport_size()
        viewport_width = Fraction(width)
        candidates = (anchor_x, self._last_pointer_window_x)
        for candidate in candidates:
            if candidate is not None and 0 <= candidate <= viewport_width:
                return candidate
        envelope = self._accepted_render_envelope
        projection = self._render_owner.projection
        if envelope is not None and projection is not None:
            inset = self._viewport_framing_inset(envelope)
            playhead_x = projection._playhead.to_fraction() * Fraction(
                projection._pixels_per_second
            )
            playhead_window_x = (
                playhead_x - envelope.viewport.offset_x
            ) * envelope.viewport.horizontal_scale + inset
            playhead_window_x += _TIMELINE_GUTTER_WIDTH
            body_left = _TIMELINE_GUTTER_WIDTH + inset
            body_right = viewport_width - inset
            if body_left <= playhead_window_x <= body_right:
                return playhead_window_x
        return viewport_width / 2

    def _resolve_manual_scale(
        self,
        scale: Fraction,
        *,
        current_scale: Fraction | None = None,
    ) -> tuple[Fraction, str | None]:
        requested = Fraction(scale)
        if current_scale is not None:
            current = Fraction(current_scale)
            if current < _MIN_HORIZONTAL_SCALE:
                if requested <= current:
                    return current, "Timeline zoom minimum"
                if requested > _MAX_HORIZONTAL_SCALE:
                    return _MAX_HORIZONTAL_SCALE, "Timeline zoom maximum"
                return requested, None
            if current > _MAX_HORIZONTAL_SCALE:
                if requested >= current:
                    return current, "Timeline zoom maximum"
                if requested < _MIN_HORIZONTAL_SCALE:
                    return _MIN_HORIZONTAL_SCALE, "Timeline zoom minimum"
                return requested, None
        if requested < _MIN_HORIZONTAL_SCALE:
            return _MIN_HORIZONTAL_SCALE, "Timeline zoom minimum"
        if requested > _MAX_HORIZONTAL_SCALE:
            return _MAX_HORIZONTAL_SCALE, "Timeline zoom maximum"
        return requested, None

    def _viewport_payload_for_scale(
        self,
        scale: Fraction,
        *,
        anchor_x: Fraction | None,
    ) -> _TimelineViewportPayload | None:
        envelope = self._input_envelope()
        if envelope is None:
            return None
        scale = Fraction(scale)
        if scale <= 0:
            return None
        resolved_anchor = self._resolve_anchor_x(anchor_x)
        current_scale = envelope.viewport.horizontal_scale
        inset = self._viewport_framing_inset(envelope)
        current_layout = self._scrollbar_layout
        if current_layout is None:
            current_layout = self._sync_scrollbars(
                envelope,
                schedule_proposal=False,
            )
        candidate_layout = self._calculate_scrollbar_layout(
            envelope,
            horizontal_scale=scale,
            framing_inset_x=inset,
        )
        viewport_width = Fraction(current_layout.inner_width)
        visible_width = (
            viewport_width - _TIMELINE_GUTTER_WIDTH - 2 * inset
        )
        visible_start = envelope.viewport.offset_x
        visible_end = visible_start + visible_width / current_scale
        content_origin = _TIMELINE_GUTTER_WIDTH + inset
        scene_x = envelope.viewport.offset_x + (
            resolved_anchor - content_origin
        ) / current_scale
        scene_x = min(max(scene_x, visible_start), visible_end)
        next_offset = (
            scene_x - (resolved_anchor - content_origin) / scale,
            envelope.viewport.offset_y,
        )
        return self._viewport_payload_from_qt(
            horizontal_scale=scale,
            offset=next_offset,
            logical_viewport_size=(
                Fraction(candidate_layout.inner_width),
                Fraction(candidate_layout.inner_height),
            ),
            framing_inset_x=inset,
            navigation_end_scene_x=candidate_layout.navigation_end_scene_x,
        )

    def _propose_horizontal_scale(
        self,
        scale: Fraction,
        *,
        anchor_x: Fraction | None = None,
        requires_focus: bool = True,
    ) -> bool:
        self.disarm_playhead_follow()
        envelope = self._input_envelope()
        if envelope is None:
            return False
        current_scale = envelope.viewport.horizontal_scale
        resolved_scale, feedback = self._resolve_manual_scale(
            scale,
            current_scale=current_scale,
        )
        if feedback is not None:
            self._set_viewport_feedback(feedback)
        if resolved_scale == current_scale:
            return True
        payload = self._viewport_payload_for_scale(
            resolved_scale,
            anchor_x=anchor_x,
        )
        if payload is None:
            return False
        return self._emit_viewport_proposal(
            payload,
            requires_focus=requires_focus,
        )

    def reset_zoom(self) -> None:
        return

    def zoom_in(self) -> None:
        envelope = self._accepted_render_envelope
        if envelope is not None:
            self._propose_horizontal_scale(
                envelope.viewport.horizontal_scale * Fraction(6, 5),
            )

    def zoom_out(self) -> None:
        envelope = self._accepted_render_envelope
        if envelope is not None:
            self._propose_horizontal_scale(
                envelope.viewport.horizontal_scale * Fraction(5, 6),
            )

    def _selection_fit_bounds(
        self,
        envelope: _TimelineRenderEnvelope,
    ) -> tuple[Fraction, Fraction] | None:
        selected_visual_keys = {
            visual.visual_key for visual in envelope.selection_visual.clips
        }
        cards = tuple(
            card
            for card in envelope.snapshot.cards
            if card.visual_key in selected_visual_keys
        )
        if not cards:
            return None
        start = min(card.geometry.x for card in cards)
        end = max(card.geometry.x + card.geometry.width for card in cards)
        return start, end

    def _fit_payload(
        self,
        *,
        start: Fraction,
        end: Fraction,
    ) -> _TimelineViewportPayload | None:
        envelope = self._input_envelope()
        projection = self._render_owner.projection
        if envelope is None or projection is None:
            return None
        try:
            start = Fraction(start)
            end = Fraction(end)
        except (TypeError, ValueError, ZeroDivisionError, OverflowError):
            self._set_viewport_feedback("Timeline fit unavailable")
            return None
        span = end - start
        if start < 0 or span <= 0:
            self._set_viewport_feedback("Timeline fit unavailable")
            return None
        navigation_end = self._current_navigation_end_scene_x()
        layout = self._calculate_scrollbar_layout(
            envelope,
            horizontal_scale=Fraction(1, 1),
            navigation_end_scene_x=navigation_end,
            framing_inset_x=_FIT_PADDING,
        )
        requested_scale: Fraction | None = None
        for _ in range(8):
            width, height = layout.inner_size
            usable_width = (
                Fraction(width)
                - _TIMELINE_GUTTER_WIDTH
                - 2 * _FIT_PADDING
            )
            if width <= 0 or height <= 0 or usable_width <= 0:
                self._set_viewport_feedback("Timeline fit unavailable")
                return None
            requested_scale = usable_width / span
            next_layout = self._calculate_scrollbar_layout(
                envelope,
                horizontal_scale=requested_scale,
                navigation_end_scene_x=navigation_end,
                framing_inset_x=_FIT_PADDING,
            )
            if (
                next_layout.inner_size == layout.inner_size
                and next_layout.visible_bar_set == layout.visible_bar_set
            ):
                layout = next_layout
                break
            layout = next_layout
        if requested_scale is None:
            self._set_viewport_feedback("Timeline fit unavailable")
            return None
        width, height = layout.inner_size
        if width <= 0 or height <= 0:
            self._set_viewport_feedback("Timeline fit unavailable")
            return None
        quick_view = self._quick_view
        try:
            dpr_value = (
                1.0 if quick_view is None else quick_view.devicePixelRatio()
            )
            normalized_dpr = _normalized_dpr(dpr_value)
        except (TypeError, ValueError, OverflowError):
            self._set_viewport_feedback("Timeline fit unavailable")
            return None
        if not _fit_payload_is_expressible(
            requested_scale,
            start,
            end,
            min(
                max(Fraction(0), envelope.viewport.offset_y),
                layout.vertical_max_offset,
            ),
            width,
            height,
            framing_inset_x=_FIT_PADDING,
            timeline_gutter_width=_TIMELINE_GUTTER_WIDTH,
            normalized_dpr=normalized_dpr,
            pixels_per_second=Fraction(projection._pixels_per_second),
            navigation_end_scene_x=navigation_end,
            snapshot=envelope.snapshot,
            drag_overlay=envelope.drag_overlay,
        ):
            self._set_viewport_feedback("Timeline fit unavailable")
            return None
        payload = self._viewport_payload_from_qt(
            horizontal_scale=requested_scale,
            offset=(
                start,
                min(
                    max(Fraction(0), envelope.viewport.offset_y),
                    layout.vertical_max_offset,
                ),
            ),
            logical_viewport_size=(Fraction(width), Fraction(height)),
            framing_inset_x=_FIT_PADDING,
            navigation_end_scene_x=navigation_end,
        )
        if payload is None or payload.visible_time_range.start.to_fraction() != (
            start
            / Fraction(projection._pixels_per_second)
        ):
            self._set_viewport_feedback("Timeline fit unavailable")
            return None
        if payload.visible_time_range.end.to_fraction() != (
            end
            / Fraction(projection._pixels_per_second)
        ):
            self._set_viewport_feedback("Timeline fit unavailable")
            return None
        return payload

    def fit_sequence(self) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        navigation_end = self._current_navigation_end_scene_x()
        payload = self._fit_payload(start=Fraction(0), end=navigation_end)
        if payload is None:
            return False
        return self._emit_viewport_proposal(
            payload,
        )

    def fit_selection(self) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        bounds = self._selection_fit_bounds(envelope)
        if bounds is None:
            self._set_viewport_feedback("NO_SELECTION")
            return False
        payload = self._fit_payload(start=bounds[0], end=bounds[1])
        if payload is None:
            return False
        return self._emit_viewport_proposal(
            payload,
        )

    def ensure_time_range_visible(self, time_range: TimeRange) -> bool:
        """Scroll minimally so that time_range is visible, preserving zoom.

        The Timeline viewport offset/anchor is expressed in the Projection's
        content scene units (``Time * pixels_per_second``), while the horizontal
        zoom ``horizontal_scale`` only maps those units to device pixels. The
        visible scene width is therefore the device body width divided by the
        zoom, not the raw widget width. Mixing the two made a post-commit
        refresh compare an already-correct offset against the wrong units and
        scroll the Timeline back toward the sequence start.
        """

        envelope = self._input_envelope()
        layout = self._scrollbar_layout
        projection = self._render_owner.projection
        if envelope is None or layout is None or projection is None:
            return False

        scale = envelope.viewport.horizontal_scale
        pixels_per_second = Fraction(projection._pixels_per_second)
        framing_inset = self._viewport_framing_inset(envelope)
        visible_scene_width = max(
            Fraction(0),
            (
                Fraction(layout.inner_width)
                - _TIMELINE_GUTTER_WIDTH
                - 2 * framing_inset
            )
            / scale,
        )
        start_x = Fraction(time_range.start.to_fraction()) * pixels_per_second
        end_x = Fraction(time_range.end.to_fraction()) * pixels_per_second
        cur_offset_x = envelope.viewport.offset_x
        max_offset = layout.horizontal_max_offset

        new_offset_x = cur_offset_x
        if end_x > cur_offset_x + visible_scene_width:
            if (end_x - start_x) <= visible_scene_width:
                new_offset_x = end_x - visible_scene_width
            else:
                new_offset_x = start_x
        elif start_x < cur_offset_x:
            new_offset_x = start_x

        new_offset_x = min(max(Fraction(0), new_offset_x), max_offset)
        if new_offset_x == cur_offset_x:
            return True

        payload = self._viewport_payload_from_qt(
            offset=(new_offset_x, envelope.viewport.offset_y),
            logical_viewport_size=(
                Fraction(layout.inner_width),
                Fraction(layout.inner_height),
            ),
            framing_inset_x=framing_inset,
            navigation_end_scene_x=layout.navigation_end_scene_x,
        )
        if payload is None:
            return False
        return self._emit_viewport_proposal(payload, requires_focus=False)

    def _viewport_proposal_for_command(
        self,
        command_id: CommandId,
    ) -> _TimelineViewportProposal | None:
        self.disarm_playhead_follow()
        envelope = self._input_envelope()
        if envelope is None:
            return None
        payload: _TimelineViewportPayload | None
        if command_id is CommandId.VIEW_TIMELINE_ZOOM_IN:
            scale, feedback = self._resolve_manual_scale(
                envelope.viewport.horizontal_scale * Fraction(6, 5),
                current_scale=envelope.viewport.horizontal_scale,
            )
            if feedback is not None:
                self._set_viewport_feedback(feedback)
            payload = (
                envelope.viewport
                if scale == envelope.viewport.horizontal_scale
                else self._viewport_payload_for_scale(scale, anchor_x=None)
            )
        elif command_id is CommandId.VIEW_TIMELINE_ZOOM_OUT:
            scale, feedback = self._resolve_manual_scale(
                envelope.viewport.horizontal_scale * Fraction(5, 6),
                current_scale=envelope.viewport.horizontal_scale,
            )
            if feedback is not None:
                self._set_viewport_feedback(feedback)
            payload = (
                envelope.viewport
                if scale == envelope.viewport.horizontal_scale
                else self._viewport_payload_for_scale(scale, anchor_x=None)
            )
        elif command_id is CommandId.VIEW_TIMELINE_FIT_SEQUENCE:
            payload = self._fit_payload(
                start=Fraction(0),
                end=self._current_navigation_end_scene_x(),
            )
        elif command_id is CommandId.VIEW_TIMELINE_FIT_SELECTION:
            bounds = self._selection_fit_bounds(envelope)
            if bounds is None:
                return None
            payload = self._fit_payload(start=bounds[0], end=bounds[1])
        else:
            raise ValueError("command_id is not a Timeline viewport command")
        if payload is None:
            return None
        return _TimelineViewportProposal(
            payload=payload,
            tab_id=envelope.tab_id,
            session_id=envelope.session_id,
            runtime_id=envelope.runtime_id,
            runtime_generation=envelope.runtime_generation,
            base_viewport_revision=envelope.viewport_revision,
            renderer_epoch=envelope.renderer_epoch,
            render_generation=envelope.render_generation,
        )

    def _reapply_render_envelope(self) -> bool:
        if self._quick_view is None:
            if not self._resume_renderer():
                return False
        envelope = self._render_owner.envelope
        if envelope is None:
            return False
        return self._set_render_envelope(envelope)

    def _resume_renderer(self) -> bool:
        if self._closed:
            return False
        if self._quick_view is not None:
            return True
        if self._renderer_state != "loading":
            return False
        self._resume_viewport_sync_pending = True
        resumed = self._build_renderer()
        if not resumed:
            self._resume_viewport_sync_pending = False
        elif self.isVisible():
            QTimer.singleShot(0, self._release_resume_viewport_sync)
        return resumed

    def _release_resume_viewport_sync(self) -> None:
        try:
            if (
                not isValid(self)
                or self._closed
                or not self._resume_viewport_sync_pending
            ):
                return
        except RuntimeError:
            return
        self._resume_viewport_sync_pending = False
        self._schedule_viewport_proposal()

    def request_split(self, at: Time) -> bool:
        if not isinstance(at, Time):
            raise TypeError("at must be a Time")
        if (
            self._input_envelope() is None
            or self._selected_clip_id is None
            or self.has_active_drag
        ):
            return False
        self.command_requested.emit(CommandId.EDIT_SPLIT, at)
        return True

    def _propose_scroll(
        self,
        delta_x: Fraction,
        delta_y: Fraction,
    ) -> bool:
        self.disarm_playhead_follow()
        envelope = self._input_envelope()
        if envelope is None:
            return False
        current = envelope.viewport
        layout = self._scrollbar_layout
        if layout is None:
            layout = self._sync_scrollbars(
                envelope,
                schedule_proposal=False,
            )
        width, height = layout.inner_size
        if width <= 0 or height <= 0:
            return False
        requested_offset_x = (
            current.offset_x + Fraction(delta_x) / current.horizontal_scale
        )
        requested_offset_y = current.offset_y + Fraction(delta_y)
        moves_right = requested_offset_x > current.offset_x
        next_high_water: Fraction | None = None
        if requested_offset_x < 0:
            self._set_viewport_feedback("Timeline start boundary")
            requested_offset_x = Fraction(0)
        viewport_scene_width = (
            Fraction(width)
            - _TIMELINE_GUTTER_WIDTH
            - 2 * self._viewport_framing_inset(envelope)
        ) / current.horizontal_scale
        navigation_end = layout.navigation_end_scene_x
        requested_right = requested_offset_x + viewport_scene_width
        if moves_right and requested_right > navigation_end:
            projection = self._render_owner.projection
            if projection is None:
                return False
            pixels_per_second = Fraction(projection._pixels_per_second)
            viewport_time_width = viewport_scene_width / pixels_per_second
            extension = max(viewport_time_width, _NAVIGATION_TAIL_MINIMUM)
            current_high_water = max(
                self._base_navigation_end_seconds(),
                self._navigation_tail_high_water or Fraction(0, 1),
            )
            next_high_water = current_high_water + extension
            navigation_end = next_high_water * pixels_per_second
            max_offset_x = max(
                Fraction(0),
                navigation_end
                - (
                    Fraction(width)
                    - _TIMELINE_GUTTER_WIDTH
                    - 2 * self._viewport_framing_inset(envelope)
                )
                / current.horizontal_scale,
            )
            requested_offset_x = min(requested_offset_x, max_offset_x)
            self._set_viewport_feedback("Timeline navigation tail extended")
        candidate_layout = self._calculate_scrollbar_layout(
            envelope,
            framing_inset_x=self._viewport_framing_inset(envelope),
            navigation_end_scene_x=navigation_end,
        )
        payload = self._viewport_payload_from_qt(
            offset=(
                requested_offset_x,
                requested_offset_y,
            ),
            logical_viewport_size=(
                Fraction(candidate_layout.inner_width),
                Fraction(candidate_layout.inner_height),
            ),
            framing_inset_x=self._viewport_framing_inset(envelope),
            navigation_end_scene_x=navigation_end,
        )
        if payload is None:
            return False
        if payload == current:
            return True
        if next_high_water is not None:
            self._pending_navigation_tail_high_water = (
                payload,
                next_high_water,
            )
        return self._emit_viewport_proposal(
            payload,
        )

    @staticmethod
    def _continuous_scale_factor(device_delta: object) -> Fraction:
        delta = Fraction(str(device_delta))
        if delta == 0:
            return Fraction(1, 1)
        exponent = float(delta / 120)
        return Fraction(str(math.pow(6 / 5, exponent))).limit_denominator(
            1_000_000
        )

    def _handle_native_gesture(
        self,
        event: object,
        window_pos: QPointF,
    ) -> bool:
        gesture_type_method = getattr(event, "gestureType", None)
        value_method = getattr(event, "value", None)
        if not callable(gesture_type_method) or not callable(value_method):
            return False
        gesture_type = gesture_type_method()
        zoom_type = getattr(
            getattr(Qt, "NativeGestureType", object),
            "ZoomNativeGesture",
            None,
        )
        if zoom_type is not None and gesture_type != zoom_type:
            return False
        if zoom_type is None and "zoom" not in getattr(
            gesture_type,
            "name",
            "",
        ).lower():
            return False
        amount = value_method()
        if amount == 0:
            return True
        envelope = self._input_envelope()
        if envelope is None:
            return False
        factor = Fraction(
            str(math.pow(6 / 5, float(amount)))
        ).limit_denominator(1_000_000)
        self._propose_horizontal_scale(
            envelope.viewport.horizontal_scale * factor,
            anchor_x=_fraction_from_float(window_pos.x()),
        )
        return True

    def _handle_wheel(self, event: object, window_pos: QPointF) -> bool:
        envelope = self._input_envelope()
        if envelope is None:
            return False
        modifiers = getattr(event, "modifiers")()
        angle_delta = getattr(event, "angleDelta")()
        pixel_delta = getattr(event, "pixelDelta")()
        if modifiers & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.MetaModifier
        ):
            amount = (
                pixel_delta.y()
                if pixel_delta.y() != 0
                else angle_delta.y()
            )
            if amount == 0:
                return True
            factor = self._continuous_scale_factor(amount)
            scale = envelope.viewport.horizontal_scale * factor
            self._propose_horizontal_scale(
                scale,
                anchor_x=_fraction_from_float(window_pos.x()),
            )
            return True

        delta_x = pixel_delta.x()
        delta_y = pixel_delta.y()
        if delta_x == 0 and delta_y == 0:
            delta_x = angle_delta.x() * _WHEEL_SCROLL_STEP / 120
            delta_y = angle_delta.y() * _WHEEL_SCROLL_STEP / 120
        if modifiers & Qt.KeyboardModifier.ShiftModifier and delta_x == 0:
            delta_x, delta_y = delta_y, 0
        self._propose_scroll(-delta_x, -delta_y)
        return True

    def _schedule_viewport_proposal(self) -> None:
        if (
            self._accepted_render_envelope is None
            or self._resume_viewport_sync_pending
        ):
            return
        layout = self._scrollbar_layout
        envelope = self._accepted_render_envelope
        schedule_key = (
            None
            if layout is None or envelope is None
            else self._scrollbar_layout_key(envelope, layout)
        )
        if (
            self._viewport_schedule_pending
            and schedule_key == self._viewport_schedule_key
        ):
            return
        self._viewport_schedule_serial += 1
        self._viewport_schedule_pending = True
        self._viewport_schedule_key = schedule_key
        token = (
            self._renderer_generation,
            self._acceptance_generation,
            self._viewport_schedule_serial,
        )
        QTimer.singleShot(
            0,
            lambda expected=token: self._emit_scheduled_viewport(expected),
        )

    def _emit_scheduled_viewport(self, token: tuple[int, int, int]) -> None:
        if not self._renderer_callback_is_current(token[0]):
            return
        if token != (
            self._renderer_generation,
            self._acceptance_generation,
            self._viewport_schedule_serial,
        ):
            return
        self._viewport_schedule_pending = False
        self._viewport_schedule_key = None
        self._request_viewport_proposal()

    def eventFilter(self, watched: object, event: object) -> bool:
        if (
            watched is self._horizontal_scrollbar
            or watched is self._vertical_scrollbar
        ):
            event_type = event.type()
            if event_type is QEvent.Type.MouseButtonPress:
                if event.button() != Qt.MouseButton.LeftButton:
                    self._clear_scrollbar_pointer_press()
                else:
                    self._focus_input()
                    self._scrollbar_pointer_axis = (
                        "horizontal"
                        if watched is self._horizontal_scrollbar
                        else "vertical"
                    )
                    self._scrollbar_tail_extension_consumed = False
            elif event_type is QEvent.Type.MouseButtonRelease:
                result = super().eventFilter(watched, event)
                self._clear_scrollbar_pointer_press()
                return result
            elif event_type in {
                QEvent.Type.FocusOut,
                QEvent.Type.WindowDeactivate,
            }:
                self._clear_scrollbar_pointer_press()
            return super().eventFilter(watched, event)
        if watched is not self._quick_view and watched is not self._container:
            return super().eventFilter(watched, event)
        event_type = event.type()
        if event_type in {
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.WindowStateChange,
        }:
            self._on_renderer_surface_changed(self._renderer_generation)
        elif event_type in {
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonRelease,
        }:
            position = self._event_window_position(watched, event)
            if position is None:
                return super().eventFilter(watched, event)
            if self._media_drag_context is not None:
                # The Media Panel owns the drag identity; this leaf owns the
                # target geometry. Once the held pointer is over this embedded
                # native window, its own move/release events are the only
                # reliable cross-control signal, so finish the drop here too.
                if event_type is QEvent.Type.MouseMove:
                    self.update_media_drag_window(position)
                elif event_type is QEvent.Type.MouseButtonRelease:
                    self.release_media_drag_window(position)
                event.accept()
                return True
            if self._qml_owns_pointer_at(position):
                return super().eventFilter(watched, event)
            if event_type is QEvent.Type.MouseButtonPress:
                if event.button() == Qt.MouseButton.RightButton:
                    if self._request_clip_context_menu(position):
                        event.accept()
                        return True
                    return super().eventFilter(watched, event)
                if event.button() != Qt.MouseButton.LeftButton:
                    return super().eventFilter(watched, event)
                handled = self.handle_mouse_press(position, event.modifiers())
            elif event_type is QEvent.Type.MouseMove:
                handled = self.handle_mouse_move(position)
            else:
                was_handled = (
                    self._left_press_handled or self._pointer_state is not None
                )
                self.handle_mouse_release(position)
                handled = was_handled
            if handled:
                event.accept()
                return True
        elif event_type is getattr(QEvent.Type, "MouseButtonDblClick", None):
            position = self._event_window_position(watched, event)
            if position is not None and self._request_overlay_duration(
                position
            ):
                event.accept()
                return True
            if position is not None and self._request_clip_activation(
                position
            ):
                event.accept()
                return True
            return super().eventFilter(watched, event)
        elif event_type is QEvent.Type.Wheel:
            position = self._event_window_position(watched, event)
            if position is not None:
                if self._qml_action_menu_open():
                    # A QML action menu owns the wheel so its Flickable can
                    # scroll an overflowing list. It must never zoom or scroll
                    # the Timeline underneath, the way an open menu already
                    # owns mouse presses.
                    return super().eventFilter(watched, event)
                if self._handle_wheel(event, position):
                    event.accept()
                    return True
        elif event_type == getattr(QEvent.Type, "NativeGesture", None):
            position = self._event_window_position(watched, event)
            if position is not None and self._handle_native_gesture(
                event,
                position,
            ):
                event.accept()
                return True
        elif event_type is QEvent.Type.KeyPress:
            if self._handle_key_press(event):
                event.accept()
                return True
        elif event_type is QEvent.Type.KeyRelease:
            if self._handle_key_release(event):
                event.accept()
                return True
        elif event_type in {
            QEvent.Type.FocusOut,
            QEvent.Type.WindowDeactivate,
        }:
            if self._snap_inverted:
                self._snap_inverted = False
                self._publish_snap_visual()
            if self._blade_pending is not None:
                self._cancel_blade_gesture()
            if self._pointer_state is not None or self._left_press_handled:
                self._cancel_pointer_interaction()
            if (
                event_type is QEvent.Type.WindowDeactivate
                and self._media_drag_context is not None
            ):
                # A deactivated window can no longer track the held pointer; drop
                # the ghost, capture and pending placement instead of committing.
                self._cancel_media_drag("window_deactivate")
        elif event_type is QEvent.Type.Leave:
            self._stop_media_drag_autoscroll()
            self._last_media_drag_window_pos = None
            self._last_pointer_window_x = None
            if self._media_drag_context is not None:
                # The pointer left the Timeline surface: hide the ghost but keep
                # the drag armed so re-entering recomputes a fresh placement.
                # Outside the canvas the follow-pointer card takes over again;
                # report the last known global pointer so it can be restored
                # even when no further move reaches this leaf.
                self._media_drop_placement = None
                self._publish_media_drop_visual(None)
                self._report_media_drag_exit()
            if self._pointer_state is None:
                self._hover_hit = None
                self._clear_shared_seam_state()
                self._set_pointer_visual()
                self._set_pointer_cursor(Qt.CursorShape.ArrowCursor)
        elif event_type in {
            QEvent.Type.Resize,
            QEvent.Type.DevicePixelRatioChange,
        }:
            envelope = self._accepted_render_envelope
            if envelope is not None:
                self._sync_scrollbars(
                    envelope,
                    schedule_proposal=False,
                )
            self._schedule_viewport_proposal()
        return super().eventFilter(watched, event)

    def _qml_action_menu_open(self) -> bool:
        """Return whether a QML Timeline action menu currently owns input."""

        view = self._quick_view
        root = None if view is None else view.rootObject()
        if root is None:
            return False
        return bool(
            root.property("trackActionMenuKey")
            or root.property("markerActionMenuKey")
        )

    def _qml_owns_pointer_at(self, position: QPointF) -> bool:
        if self._pointer_state is not None or self._left_press_handled:
            return False
        view = self._quick_view
        root = None if view is None else view.rootObject()
        if root is None:
            return False
        if self._qml_action_menu_open():
            return True
        try:
            gutter_width = float(
                root.property("renderedTimelineGutterWidth")
            )
        except (TypeError, ValueError):
            gutter_width = float(_TIMELINE_GUTTER_WIDTH)
        return 0 <= position.x() < gutter_width

    def _event_window_position(
        self,
        watched: object,
        event: object,
    ) -> QPointF | None:
        position_method = getattr(event, "position", None)
        if not callable(position_method):
            return None
        position = _as_qpointf(position_method())
        if watched is self._container:
            return self._widgets_to_quick_window(position)
        return position

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        envelope = self._accepted_render_envelope
        if envelope is not None:
            self._sync_scrollbars(
                envelope,
                schedule_proposal=False,
            )
        self._schedule_viewport_proposal()

    def showEvent(self, event: object) -> None:
        super().showEvent(event)
        generation = self._renderer_generation
        self._on_renderer_surface_changed(generation)
        QTimer.singleShot(
            0,
            lambda token=generation: self._on_renderer_surface_changed(token),
        )
        if self._resume_viewport_sync_pending:
            QTimer.singleShot(0, self._release_resume_viewport_sync)
        envelope = self._accepted_render_envelope
        if envelope is not None:
            self._sync_scrollbars(
                envelope,
                schedule_proposal=False,
            )
        self._schedule_viewport_proposal()

    def hideEvent(self, event: object) -> None:
        self._disarm_frame_watchdog()
        super().hideEvent(event)

    def keyPressEvent(self, event: object) -> None:
        if self._handle_key_press(event):
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: object) -> None:
        if self._handle_key_release(event):
            event.accept()
            return
        super().keyReleaseEvent(event)

    def _handle_key_release(self, event: object) -> bool:
        if event.isAutoRepeat():
            return False
        if event.key() == Qt.Key.Key_Alt:
            if self._snap_inverted:
                self._snap_inverted = False
                self._publish_snap_visual()
            return True
        return False

    def _handle_key_press(self, event: object) -> bool:
        if event.isAutoRepeat():
            return False
        if event.key() == Qt.Key.Key_Alt:
            # Track the temporary snap inversion without consuming Alt so the
            # application-level Alt shortcuts keep working.
            if not self._snap_inverted:
                self._snap_inverted = True
                self._publish_snap_visual()
            return False
        if (
            event.key() == Qt.Key.Key_Escape
            and self._media_drag_context is not None
        ):
            self._cancel_media_drag("escape")
            return True
        if (
            event.key() == Qt.Key.Key_Escape
            and self._cancel_blade_gesture()
        ):
            return True
        if (
            event.key() == Qt.Key.Key_Escape
            and (
                self._pointer_state is not None
                or self._caption_cue_pointer is not None
                or self._volume_line_pointer is not None
                or self._left_press_handled
            )
        ):
            self._cancel_pointer_interaction()
            return True
        if (
            event.key() in _TIMELINE_DELETE_KEYS
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
            and self._selected_clip_id is not None
            and not self.has_active_drag
            and self._input_envelope() is not None
        ):
            self.command_requested.emit(CommandId.EDIT_DELETE, None)
            return True
        return False

    def _set_render_envelope(self, envelope: _TimelineRenderEnvelope) -> bool:
        """Apply an owner-accepted immutable envelope to the QML leaf."""

        if not isinstance(envelope, _TimelineRenderEnvelope):
            raise TypeError("envelope must be a _TimelineRenderEnvelope")
        if (
            self._closed
            or not self._acceptance_active
            or self._renderer_state not in {"ready", "degraded"}
        ):
            return False
        if not self._render_owner.accepts(envelope):
            return False
        marquee = self._marquee_envelope
        if marquee is not None and any(
            getattr(marquee, name) != getattr(envelope, name)
            for name in (
                "tab_id", "session_id", "runtime_id", "runtime_generation",
                "project_revision", "renderer_epoch", "viewport",
                "selection_visual",
            )
        ):
            self._clear_marquee()
        if (
            self._volume_line_pointer is not None
            and not self._volume_line_gesture_current(
                self._volume_line_pointer,
                envelope,
            )
        ):
            # A Project edit, a replaced Clip/Element or a changed tab identity
            # ends the level gesture right here, so its session-only draft is
            # reclaimed promptly instead of waiting for the next pointer event.
            self._cancel_volume_line_gesture()
        if (
            self._caption_cue_pointer is not None
            and not self._caption_cue_correlation_matches(
                self._caption_cue_pointer,
                envelope,
            )
        ):
            # A Project edit made elsewhere, a replaced cue or a changed tab
            # identity aborts the gesture here instead of leaving a stale
            # preview on screen; no Project mutation is produced either way.
            self._cancel_caption_cue_gesture()
        previous = self._accepted_render_envelope
        if (
            self._pointer_state is not None
            and previous is not None
            and (
                previous.snapshot.clips != envelope.snapshot.clips
                or previous.snapshot.cards != envelope.snapshot.cards
                or previous.snapshot.resource_visuals
                != envelope.snapshot.resource_visuals
                or _track_pointer_scope(previous.snapshot.tracks)
                != _track_pointer_scope(envelope.snapshot.tracks)
                or previous.selection_visual != envelope.selection_visual
                or previous.tab_id != envelope.tab_id
                or previous.session_id != envelope.session_id
                or previous.runtime_id != envelope.runtime_id
                or previous.runtime_generation != envelope.runtime_generation
                or previous.tab_revision != envelope.tab_revision
                or previous.session_revision != envelope.session_revision
                or previous.project_revision != envelope.project_revision
                or previous.runtime_revision != envelope.runtime_revision
                or previous.renderer_epoch != envelope.renderer_epoch
            )
        ):
            self._cancel_pointer_interaction(publish_overlay=False)
            if envelope.drag_overlay.clips:
                cleared = self._render_owner.publish_drag_overlay(
                    _TimelineDragOverlay(()),
                    expected_renderer_epoch=envelope.renderer_epoch,
                    expected_render_generation=envelope.render_generation,
                )
                if cleared is None:
                    return False
                envelope = cleared
        needs_frame = self._render_envelope_requires_frame(previous, envelope)
        quick_view = self._quick_view
        if quick_view is None:
            return False
        try:
            root = quick_view.rootObject()
        except RuntimeError:
            return False
        if root is None:
            self._needs_owner_envelope = True
            return False

        try:
            self._set_qml_theme_tokens(root)
            self._set_qml_snap_visual(root)
            self._set_qml_marker_visual(root)
            self._set_qml_blade_visual(root)
            self._set_qml_placement_visual(root)
            self._apply_qml_projection(root, envelope)
            self._set_qml_rejection_visual(root)
        except Exception:
            self._mark_renderer_failure(
                "projection_apply",
                generation=self._renderer_generation,
            )
            return False

        self._accepted_render_envelope = envelope
        self._needs_owner_envelope = False
        pending_tail = self._pending_navigation_tail_high_water
        if pending_tail is not None:
            if pending_tail[0] is envelope.viewport:
                self._navigation_tail_high_water = max(
                    self._navigation_tail_high_water or Fraction(0, 1),
                    pending_tail[1],
                )
            self._pending_navigation_tail_high_water = None
        self._update_navigation_range(envelope)
        try:
            layout = self._sync_scrollbars(envelope)
        except (RuntimeError, TypeError, ValueError):
            self._mark_renderer_failure(
                "projection_apply",
                generation=self._renderer_generation,
            )
            return False
        if (
            self._initial_framing_pending
            and envelope.viewport.framing_inset_x == _FIT_PADDING
            and not self._scrollbar_layout_needs_proposal(envelope, layout)
        ):
            self._initial_framing_pending = False
        if self._rejection_visual is not None and not (
            any(
                card.visual_key == self._rejection_visual["visualKey"]
                for card in envelope.snapshot.cards
            )
            or any(
                cue.visual_key == self._rejection_visual["visualKey"]
                for cue in envelope.snapshot.caption_cues
            )
        ):
            self._rejection_visual = None
        if self._blade_pending is not None and not any(
            card.visual_key == self._blade_pending.visual_key
            for card in envelope.snapshot.cards
        ):
            self._cancel_blade_gesture()
        self._sync_selected_clip_id(envelope)
        self._publish_rejection_visual()
        self._set_pointer_visual()
        if needs_frame:
            self._begin_frame_request()
        self._schedule_frame_watchdog()
        self.render_envelope_changed.emit(envelope)
        return True

    @staticmethod
    def _render_envelope_requires_frame(
        previous: _TimelineRenderEnvelope | None,
        current: _TimelineRenderEnvelope,
    ) -> bool:
        if previous is None:
            return True
        return (
            previous.snapshot != current.snapshot
            or previous.selection_visual != current.selection_visual
            or previous.drag_overlay != current.drag_overlay
            or previous.viewport_visual != current.viewport_visual
        )

    def _build_renderer(self) -> bool:
        if self._closed:
            return False

        self._renderer_generation += 1
        generation = self._renderer_generation
        self._acceptance_active = True
        self._renderer_failure_code = None
        self._renderer_capability = "unknown"
        self._set_renderer_state("loading")

        if not _QML_PATH.is_file():
            self._mark_renderer_failure(
                "qml_load",
                generation=generation,
                unavailable=True,
            )
            return False

        try:
            quick_view = QQuickView()
        except Exception:
            self._mark_renderer_failure(
                "rhi",
                generation=generation,
                unavailable=True,
            )
            return False

        self._quick_view = quick_view
        try:
            self._connect_renderer_signals(quick_view, generation)
        except Exception:
            self._mark_renderer_failure(
                "scenegraph",
                generation=generation,
            )
            self._teardown_renderer()
            return False
        try:
            quick_view.setObjectName("movix-timeline-quick-view")
            provider = _TimelineFilmstripImageProvider()
            quick_view.engine().addImageProvider(
                _FILMSTRIP_IMAGE_PROVIDER_NAME,
                provider,
            )
            self._filmstrip_provider = provider
            icon_provider = _TimelineIconImageProvider()
            quick_view.engine().addImageProvider(
                _TIMELINE_ICON_IMAGE_PROVIDER_NAME,
                icon_provider,
            )
            quick_view.setResizeMode(
                QQuickView.ResizeMode.SizeRootObjectToView
            )
            quick_view.setColor(Qt.GlobalColor.transparent)
            qml_url = QUrl.fromLocalFile(str(_QML_PATH))
            component = QQmlComponent(quick_view.engine(), quick_view)
            component.loadUrl(
                qml_url,
                QQmlComponent.CompilationMode.PreferSynchronous,
            )
            if component.status() == QQmlComponent.Status.Error:
                raise RuntimeError("Timeline QML component failed to load")
            quick_root = component.create()
            if quick_root is None:
                raise RuntimeError("Timeline QML root is unavailable")
            quick_root.trackHeaderActionRequested.connect(
                self._on_track_header_action_requested
            )
            quick_root.markerActionRequested.connect(
                self._on_marker_action_requested
            )
            quick_view.setContent(qml_url, component, quick_root)
            self._qml_component = component
        except Exception:
            self._mark_renderer_failure(
                "qml_load",
                generation=generation,
                unavailable=True,
            )
            self._teardown_renderer()
            return False

        if not self._acceptance_active or self._quick_view_status_is_error(
            quick_view
        ):
            if self._acceptance_active:
                self._mark_renderer_failure(
                    "qml_load",
                    generation=generation,
                    unavailable=True,
                )
            self._teardown_renderer()
            return False

        try:
            container = QWidget.createWindowContainer(quick_view, self)
            container.setObjectName("movix-timeline-quick-container")
            container.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            quick_view.installEventFilter(self)
            container.installEventFilter(self)
            self._container = container
            self._reset_scrollbars()
        except Exception:
            self._mark_renderer_failure(
                "rhi",
                generation=generation,
                unavailable=True,
            )
            self._teardown_renderer()
            return False

        self._queue_renderer_observation(generation, "initialization")
        self._set_renderer_state("ready")
        self._observe_renderer_capability(generation)
        quick_root = quick_view.rootObject()
        if quick_root is not None:
            self._set_qml_theme_tokens(quick_root)
            self._set_qml_snap_visual(quick_root)
            self._set_qml_marker_visual(quick_root)
        self._apply_current_owner_envelope()
        return self._renderer_state in {"ready", "degraded"}

    def _connect_renderer_signals(
        self,
        quick_view: QQuickView,
        generation: int,
    ) -> None:
        quick_view.statusChanged.connect(
            lambda status, token=generation: self._on_status_changed(
                token,
                status,
            )
        )
        quick_view.sceneGraphInitialized.connect(
            lambda token=generation: self._on_scene_graph_initialized(token)
        )
        quick_view.afterSynchronizing.connect(
            lambda token=generation: self._on_after_synchronizing(token)
        )
        quick_view.sceneGraphError.connect(
            lambda error, _message, token=generation: (
                self._on_scene_graph_error(token, error)
            )
        )
        quick_view.afterFrameEnd.connect(
            lambda token=generation: self._on_after_frame_end(token)
        )
        quick_view.widthChanged.connect(
            lambda _value, token=generation: self._on_renderer_resize(token)
        )
        quick_view.heightChanged.connect(
            lambda _value, token=generation: self._on_renderer_resize(token)
        )
        quick_view.destroyed.connect(
            lambda _object=None, token=generation: self._on_renderer_destroyed(
                token
            )
        )
        exposed_changed = getattr(quick_view, "exposedChanged", None)
        if exposed_changed is not None:
            try:
                exposed_changed.connect(
                    lambda _value, token=generation: (
                        self._on_renderer_surface_changed(token)
                    )
                )
            except (AttributeError, RuntimeError, TypeError):
                pass

    def _queue_renderer_observation(
        self,
        generation: int,
        lifecycle: str,
        failure_code: str = "-",
    ) -> None:
        if (
            type(generation) is not int
            or generation < 0
            or type(lifecycle) is not str
            or lifecycle not in _TIMELINE_RENDERER_LIFECYCLES
            or type(failure_code) is not str
            or (
                lifecycle == "typed_failure"
                and failure_code not in _RENDERER_FAILURE_CODES
            )
            or (lifecycle != "typed_failure" and failure_code != "-")
            or generation != self._renderer_generation
        ):
            return
        if lifecycle != "release" and not self._renderer_callback_is_current(
            generation
        ):
            return

        key = (generation, lifecycle)
        gates = self._timeline_observation_gates.get(generation)
        if (gates is not None and lifecycle in gates) or key in (
            self._timeline_observation_pending
        ):
            return
        if (
            generation not in self._timeline_observation_generations
            and len(self._timeline_observation_generations)
            >= _MAX_TIMELINE_RENDERER_GENERATIONS
        ):
            return

        backend, device_state = self._timeline_renderer_tokens(generation)
        self._timeline_observation_generations.add(generation)
        self._timeline_observation_pending.add(key)
        self._renderer_observation_bridge.emit(
            generation,
            lifecycle,
            failure_code,
            backend,
            device_state,
        )

    @_Slot(int, str, str, str, str)
    def _deliver_renderer_observation(
        self,
        generation: int,
        lifecycle: str,
        failure_code: str,
        backend: str,
        device_state: str,
    ) -> None:
        if type(generation) is not int or type(lifecycle) is not str:
            return
        key = (generation, lifecycle)
        pending = key in self._timeline_observation_pending
        self._timeline_observation_pending.discard(key)
        if (
            generation < 0
            or lifecycle not in _TIMELINE_RENDERER_LIFECYCLES
            or type(failure_code) is not str
            or type(backend) is not str
            or backend not in _TIMELINE_RENDERER_BACKEND_TOKENS.values()
            or type(device_state) is not str
            or device_state not in _TIMELINE_RENDERER_DEVICE_STATES
            or (
                lifecycle == "typed_failure"
                and failure_code not in _RENDERER_FAILURE_CODES
            )
            or (lifecycle != "typed_failure" and failure_code != "-")
        ):
            return

        if lifecycle == "release":
            if not pending and generation != self._renderer_generation:
                return
        elif lifecycle == "typed_failure" and pending:
            try:
                if (
                    not isValid(self)
                    or self._closed
                    or generation != self._renderer_generation
                ):
                    return
            except RuntimeError:
                return
        elif not self._renderer_callback_is_current(generation):
            return

        gates = self._timeline_observation_gates.get(generation)
        if gates is None:
            if (
                generation not in self._timeline_observation_generations
                and len(self._timeline_observation_generations)
                >= _MAX_TIMELINE_RENDERER_GENERATIONS
            ):
                return
            self._timeline_observation_generations.add(generation)
            gates = set()
            self._timeline_observation_gates[generation] = gates
        if lifecycle in gates:
            return

        stage = _TIMELINE_RENDERER_LIFECYCLE_ORDER[lifecycle]
        last_stage = self._timeline_observation_last_stage.get(generation, -1)
        if stage <= last_stage:
            return
        if "release" in gates or (
            lifecycle not in {"typed_failure", "release"}
            and "typed_failure" in gates
        ):
            return
        gates.add(lifecycle)
        self._timeline_observation_last_stage[generation] = stage

        observer = self._diagnostics_observer
        try:
            observe = getattr(
                observer,
                "_observe_timeline_renderer_runtime_observation",
                None,
            )
        except Exception:
            return
        if not callable(observe):
            return
        observe(
            source="qt",
            category="timeline_renderer_runtime_observation",
            origin="timeline_quick_adapter",
            embedding="qquickview_window_container",
            backend=backend,
            device_state=device_state,
            generation=generation,
            lifecycle=lifecycle,
            failure_code=failure_code,
        )

    def _timeline_renderer_tokens(self, generation: int) -> tuple[str, str]:
        cached = self._timeline_renderer_token_cache.get(generation)
        if generation != self._renderer_generation or self._quick_view is None:
            return cached or ("unavailable", "unavailable")
        backend = self._timeline_renderer_backend(self._quick_view)
        device_state = self._timeline_renderer_device_state(self._quick_view)
        tokens = (backend, device_state)
        self._timeline_renderer_token_cache[generation] = tokens
        return tokens

    @staticmethod
    def _timeline_renderer_backend(quick_view: QQuickView) -> str:
        try:
            renderer_interface = quick_view.rendererInterface()
            if renderer_interface is None:
                return "unavailable"
            graphics_api = renderer_interface.graphicsApi()
            if type(graphics_api) is str:
                api_name = graphics_api
            else:
                api_name = getattr(graphics_api, "name", None)
        except Exception:
            return "unavailable"
        if type(api_name) is not str:
            return "unavailable"
        return _TIMELINE_RENDERER_BACKEND_TOKENS.get(
            api_name,
            "unavailable",
        )

    @staticmethod
    def _timeline_renderer_device_state(quick_view: QQuickView) -> str:
        try:
            graphics_device = quick_view.graphicsDevice()
            is_null = getattr(graphics_device, "isNull", None)
            if not callable(is_null):
                return "unavailable"
            is_null_value = is_null()
        except Exception:
            return "unavailable"
        if type(is_null_value) is not bool:
            return "unavailable"
        return "null" if is_null_value else "present"

    def _on_status_changed(self, generation: int, status: object) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        try:
            is_error = status == QQuickView.Status.Error
        except Exception:
            is_error = getattr(status, "name", "") == "Error"
        if is_error:
            self._mark_renderer_failure(
                "qml_load",
                generation=generation,
                unavailable=True,
            )
            return
        if getattr(status, "name", "") == "Ready":
            if self._renderer_state == "loading":
                self._set_renderer_state("ready")
            self._apply_current_owner_envelope()

    def _on_scene_graph_initialized(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        self._queue_renderer_observation(generation, "scenegraph")
        if self._renderer_state == "loading":
            self._set_renderer_state("ready")
        self._observe_renderer_capability(generation)
        self._apply_current_owner_envelope()

    def _on_after_synchronizing(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        self._queue_renderer_observation(generation, "after_synchronizing")
        request = self._frame_request_token
        if request is None or request[:2] != (
            generation,
            self._acceptance_generation,
        ):
            return
        self._frame_sync_request_token = request
        self._schedule_frame_watchdog()

    def _on_scene_graph_error(self, generation: int, error: object) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        error_name = getattr(error, "name", "")
        code = "rhi" if error_name == "ContextNotAvailable" else "scenegraph"
        self._mark_renderer_failure(code, generation=generation)

    def _on_renderer_destroyed(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        self._mark_renderer_failure("scenegraph", generation=generation)

    def _on_after_frame_end(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        self._queue_renderer_observation(generation, "after_frame_end")
        request = self._frame_request_token
        if request is None or request[:2] != (
            generation,
            self._acceptance_generation,
        ):
            return
        if self._frame_sync_request_token != request:
            return
        self._pending_frame_token = None
        self._frame_sync_request_token = None
        self._frame_request_token = None

    def _frame_watchdog_surface_is_eligible(self) -> bool:
        if (
            self._closed
            or not self._acceptance_active
            or self._renderer_state not in {"ready", "degraded"}
        ):
            return False
        quick_view = self._quick_view
        container = self._container
        if quick_view is None or container is None:
            return False
        try:
            if not self.isVisible() or not self.window().isVisible():
                return False
            if self._qt_window_is_minimized(self.window()):
                return False
            if not container.isVisible() or not quick_view.isVisible():
                return False
            if self._qt_window_is_minimized(quick_view):
                return False
            is_exposed = getattr(quick_view, "isExposed", None)
            if callable(is_exposed) and not is_exposed():
                return False
        except (RuntimeError, AttributeError):
            return False
        return True

    @staticmethod
    def _qt_window_is_minimized(window: object) -> bool:
        is_minimized = getattr(window, "isMinimized", None)
        if callable(is_minimized):
            try:
                return bool(is_minimized())
            except (RuntimeError, TypeError):
                return True
        window_state = getattr(window, "windowState", None)
        minimized = getattr(
            getattr(Qt, "WindowState", object),
            "WindowMinimized",
            None,
        )
        if not callable(window_state) or minimized is None:
            return False
        try:
            return bool(window_state() & minimized)
        except (RuntimeError, TypeError):
            return True

    def _on_renderer_surface_changed(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        if self._frame_watchdog_surface_is_eligible():
            self._schedule_frame_watchdog()
        else:
            self._disarm_frame_watchdog()

    def _disarm_frame_watchdog(self) -> None:
        self._pending_frame_token = None

    def _begin_frame_request(self) -> None:
        self._frame_request_serial += 1
        self._frame_request_token = (
            self._renderer_generation,
            self._acceptance_generation,
            self._frame_request_serial,
        )
        self._frame_sync_request_token = None
        self._pending_frame_token = None

    def _on_renderer_resize(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        self._schedule_viewport_proposal()

    def _schedule_frame_watchdog(self) -> None:
        request = self._frame_request_token
        if request is None or request[:2] != (
            self._renderer_generation,
            self._acceptance_generation,
        ):
            return
        if not self._frame_watchdog_surface_is_eligible():
            return
        if self._pending_frame_token is not None:
            return
        self._frame_serial += 1
        token = (
            request[0],
            request[1],
            request[2],
            self._frame_serial,
        )
        self._pending_frame_token = token
        QTimer.singleShot(
            _FRAME_WATCHDOG_MILLISECONDS,
            lambda expected=token: self._on_frame_watchdog(expected),
        )

    def _on_frame_watchdog(self, token: tuple[int, int, int, int]) -> None:
        if not isinstance(token, tuple) or len(token) != 4:
            return
        if not self._renderer_callback_is_current(token[0]):
            return
        if (
            self._closed
            or not self._acceptance_active
            or token != self._pending_frame_token
            or token[:3] != self._frame_request_token
        ):
            return
        if not self._frame_watchdog_surface_is_eligible():
            self._disarm_frame_watchdog()
            return
        self._mark_renderer_failure(
            "frame_lifecycle",
            generation=token[0],
        )

    def _observe_renderer_capability(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            renderer_interface = quick_view.rendererInterface()
            graphics_api = (
                None
                if renderer_interface is None
                else renderer_interface.graphicsApi()
            )
            api_name = getattr(graphics_api, "name", "")
            if api_name == "Software":
                capability = "software_rhi"
            elif api_name in {"", "Unknown"}:
                capability = "unknown"
            else:
                capability = "hardware_rhi"
        except Exception:
            capability = "degraded"
        self._set_renderer_capability(capability)

    def _set_renderer_capability(self, capability: str) -> None:
        if capability not in _RENDERER_CAPABILITIES:
            capability = "degraded"
        self._renderer_capability = capability
        if capability == "degraded" and self._renderer_state == "ready":
            self._set_renderer_state("degraded")
        elif (
            capability != "degraded"
            and self._renderer_state == "degraded"
        ):
            self._set_renderer_state("ready")
        else:
            self._publish_renderer_state()
        self.renderer_capability_changed.emit(capability)

    def _set_renderer_state(self, state: str) -> None:
        if state not in _RENDERER_STATES:
            raise ValueError("unsupported private renderer state")
        self._renderer_state = state
        self._publish_renderer_state()
        self.renderer_state_changed.emit(state)

    def _publish_renderer_state(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is None:
                return
            root.setProperty("rendererState", self._renderer_state)
            root.setProperty("rendererCapability", self._renderer_capability)
        except Exception:
            return

    def _mark_renderer_failure(
        self,
        failure_code: str,
        *,
        generation: int,
        unavailable: bool = False,
    ) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        if failure_code not in _RENDERER_FAILURE_CODES:
            failure_code = "scenegraph"
        self._queue_renderer_observation(
            generation,
            "typed_failure",
            failure_code,
        )
        self._revoke_acceptance(clear_projection=True)
        self._renderer_failure_code = failure_code
        self._renderer_capability = (
            "unavailable" if unavailable else "degraded"
        )
        self._set_renderer_state(
            "renderer_unavailable" if unavailable else "renderer_failed"
        )
        self._renderer_teardown_bridge.emit(generation)

    @_Slot(int)
    def _schedule_failed_renderer_teardown(self, generation: int) -> None:
        QTimer.singleShot(
            0,
            lambda token=generation: self._teardown_failed_renderer(token),
        )

    def _teardown_failed_renderer(self, generation: int) -> None:
        try:
            if (
                not isValid(self)
                or self._closed
                or generation != self._renderer_generation
                or self._renderer_state
                not in {"renderer_unavailable", "renderer_failed"}
            ):
                return
        except RuntimeError:
            return
        self._teardown_renderer()

    def _apply_current_owner_envelope(self) -> bool:
        envelope = self._render_owner.envelope
        if envelope is None:
            self._needs_owner_envelope = False
            return True
        applied = self._set_render_envelope(envelope)
        if not applied and self._renderer_state in {"ready", "degraded"}:
            self._needs_owner_envelope = True
        return applied

    def _revoke_acceptance(self, *, clear_projection: bool) -> None:
        self._clear_scrollbar_pointer_press()
        provider = self._filmstrip_provider
        if provider is not None and isValid(provider):
            provider.clear()
        if self._acceptance_active:
            self._acceptance_generation += 1
        self._acceptance_active = False
        self._viewport_schedule_pending = False
        self._viewport_schedule_key = None
        self._reset_scrollbars()
        self._cancel_pointer_interaction(publish_overlay=False)
        self._cancel_blade_gesture()
        self._cancel_media_drag("renderer_revoked")
        self._snap_inverted = False
        self._accepted_render_envelope = None
        self._active_move_bounds = None
        self._active_trim_bounds = None
        self._hovered_track_id = None
        self._commit_target_track_id = None
        self._clear_move_preview()
        self._move_drag_window_y = None
        self._media_drop_reveal = None
        self._rejection_visual = None
        self._rejection_from_drag = False
        self._selected_clip_ids = ()
        self._selected_clip_id = None
        self._hover_hit = None
        self._clear_shared_seam_state()
        self._pending_frame_token = None
        self._frame_request_token = None
        self._frame_sync_request_token = None
        self._needs_owner_envelope = False
        self._resume_viewport_sync_pending = False
        self._last_pointer_window_x = None
        self._last_viewport_feedback = None
        self._pending_navigation_tail_high_water = None
        self._viewport_proposal_requires_focus = True
        self._set_pointer_visual()
        self._publish_rejection_visual()
        if clear_projection:
            self._clear_qml_projection()
    def _clear_qml_projection(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                root.setProperty("projection", _empty_qml_projection())
                root.setProperty("projectionTicks", [])
                root.setProperty("projectionPlayhead", _empty_qml_playhead())
                root.setProperty("projectionViewport", _empty_qml_viewport())
                root.setProperty("captionCues", [])
                root.setProperty("captionCuePointer", {})
                root.setProperty("captionCueDrag", {})
                root.setProperty("audioLevelPointer", {})
                root.setProperty("transitionDropCandidate", {})
                root.setProperty("scrubPlayhead", {})
                root.setProperty("cardVisuals", {})
                root.setProperty("cardGeometry", {})
                root.setProperty("cardFilmstrip", {})
                root.setProperty("cardWaveform", {})
                root.setProperty("cardResources", {})
                root.setProperty("selectionVisual", [])
        except Exception:
            return
        self._cards_model.set_keys(())
        for model in self._filmstrip_models.values():
            if isValid(model):
                model.deleteLater()
        self._filmstrip_models.clear()
        for model in self._waveform_models.values():
            if isValid(model):
                model.deleteLater()
        self._waveform_models.clear()
        self._qml_core_projection = None
        self._qml_projection_ticks = []
        self._qml_projection_playhead = None
        self._qml_projection_viewport = None
        self._qml_scrub_playhead = {}
        self._qml_cards_model = None
        self._qml_card_visuals = {}
        self._qml_card_geometry = {}
        self._qml_card_move_preview = {}
        self._qml_card_filmstrip = {}
        self._qml_card_waveform = {}
        self._qml_card_resources = {}
        self._qml_selection_visual = None
        self._qml_caption_cues = None
        self._qml_audio_level_pointer = None
        self._qml_transition_drop_candidate = None

    def _publish_rejection_visual(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                self._set_qml_rejection_visual(root)
        except RuntimeError:
            return

    def _set_qml_rejection_visual(self, root: object) -> None:
        root.setProperty(
            "rejectionVisual",
            {} if self._rejection_visual is None else dict(self._rejection_visual),
        )

    def _apply_qml_projection(
        self,
        root: object,
        envelope: _TimelineRenderEnvelope,
    ) -> None:
        """Publish the QML projection as stable, keyed parts.

        The card set is a private ``QAbstractListModel`` and each card owns a
        private incremental filmstrip sample model. Card insert/remove,
        geometry/selection/status updates and individual sample deliveries are
        therefore row/role-level changes: unchanged card and sample delegates
        (and their ``Image`` items) are never recreated.
        """

        snapshot = envelope.snapshot
        previous_envelope = self._accepted_render_envelope
        previous_snapshot = (
            None if previous_envelope is None else previous_envelope.snapshot
        )
        # The structural projection no longer carries the volatile playhead /
        # viewport / ticks, so an advancing playhead or a smooth pan updates a
        # small dedicated property instead of re-converting and re-evaluating
        # the whole structural map (and every tick) on the QML side. Each part
        # is also short-circuited by snapshot identity: a playhead-only frame
        # never re-converts unchanged ticks/tracks/markers at all.
        previous_core = self._qml_core_projection
        structural_unchanged = (
            previous_envelope is not None
            and previous_snapshot is not None
            and snapshot.ruler is previous_snapshot.ruler
            and snapshot.tracks is previous_snapshot.tracks
            and snapshot.markers is previous_snapshot.markers
            and envelope.drag_overlay is previous_envelope.drag_overlay
            and snapshot.content_width == previous_snapshot.content_width
            and snapshot.content_height == previous_snapshot.content_height
        )
        if structural_unchanged and previous_core is not None:
            core = previous_core
        else:
            core = _qml_projection_core(envelope)
            if previous_core is not None:
                for key in (
                    "ruler",
                    "tracks",
                    "markers",
                    "dragOverlay",
                ):
                    core[key] = _reuse_equal(previous_core.get(key), core[key])
            if core != previous_core:
                root.setProperty("projection", core)
                self._qml_core_projection = core

        # A magnetic insert preview is presentation-only card movement derived
        # from the same app candidate the release commits. It is published
        # separately from the structural projection and from the card
        # geometry so the leaf animates the real displaced cards without
        # rebuilding their delegates or drawing a second translucent block.
        move_preview = self._build_move_preview_offsets(envelope)
        if move_preview != self._qml_card_move_preview:
            root.setProperty("cardMovePreview", move_preview)
            self._qml_card_move_preview = move_preview

        if previous_snapshot is None or snapshot.ticks is not previous_snapshot.ticks:
            ticks = [_qml_tick(tick) for tick in snapshot.ticks]
            if ticks != self._qml_projection_ticks:
                root.setProperty("projectionTicks", ticks)
                self._qml_projection_ticks = ticks

        if (
            previous_snapshot is None
            or snapshot.playhead is not previous_snapshot.playhead
        ):
            playhead = _qml_playhead(snapshot.playhead)
            if playhead != self._qml_projection_playhead:
                root.setProperty("projectionPlayhead", playhead)
                self._qml_projection_playhead = playhead

        # Caption cue rectangles are a closed leaf collection driven only by the
        # accepted envelope. The selected cue is the single session-only value
        # the shell threads into the owner, so a selection change only repaints
        # this small collection and never re-derives time in QML.
        if (
            previous_snapshot is None
            or snapshot.caption_cues is not previous_snapshot.caption_cues
            or (
                previous_envelope is not None
                and envelope.caption_selection
                != previous_envelope.caption_selection
            )
        ):
            caption_cues = _qml_caption_cues(
                snapshot.caption_cues,
                selected_visual_key=envelope.caption_selection,
            )
            if caption_cues != self._qml_caption_cues:
                root.setProperty("captionCues", caption_cues)
                self._qml_caption_cues = caption_cues

        if (
            previous_envelope is None
            or envelope.viewport_visual is not previous_envelope.viewport_visual
        ):
            viewport = _qml_viewport(envelope.viewport_visual)
            if viewport != self._qml_projection_viewport:
                root.setProperty("projectionViewport", viewport)
                self._qml_projection_viewport = viewport

        # Transport-only updates must not reconvert media samples or touch
        # their Qt models. Selection is independent of the card projection.
        selection = _qml_selection(envelope.selection_visual)
        if selection != self._qml_selection_visual:
            root.setProperty("selectionVisual", selection)
            self._qml_selection_visual = selection
        if (
            previous_snapshot is not None
            and self._qml_cards_model is self._cards_model
            and snapshot.cards is previous_snapshot.cards
            and snapshot.resource_visuals is previous_snapshot.resource_visuals
            and snapshot.filmstrip_visuals is previous_snapshot.filmstrip_visuals
            and snapshot.waveform_visuals is previous_snapshot.waveform_visuals
        ):
            return

        if self._qml_cards_model is not self._cards_model:
            root.setProperty("cardsModel", self._cards_model)
            self._qml_cards_model = self._cards_model
        self._cards_model.set_keys(
            card.visual_key for card in snapshot.cards
        )

        resources_by_key = {
            visual.visual_key: visual for visual in snapshot.resource_visuals
        }
        filmstrip_by_key = {
            visual.card_visual_key: visual
            for visual in snapshot.filmstrip_visuals
        }
        waveform_by_key = {
            visual.card_visual_key: visual
            for visual in snapshot.waveform_visuals
        }
        previous_filmstrip = {
            visual.card_visual_key: visual
            for visual in (
                previous_snapshot.filmstrip_visuals
                if previous_snapshot is not None else ()
            )
        }
        previous_waveform = {
            visual.card_visual_key: visual
            for visual in (
                previous_snapshot.waveform_visuals
                if previous_snapshot is not None else ()
            )
        }
        visuals: dict[str, object] = {}
        geometry: dict[str, object] = {}
        filmstrips: dict[str, object] = {}
        waveforms: dict[str, object] = {}
        resources: dict[str, object] = {}
        live_models: dict[str, _TimelineFilmstripSamplesModel] = {}
        live_waveform_models: dict[str, _TimelineWaveformSamplesModel] = {}
        for card in snapshot.cards:
            key = card.visual_key
            visuals[key] = _reuse_equal(
                self._qml_card_visuals.get(key),
                _qml_card_visual(card),
            )
            geometry[key] = _reuse_equal(
                self._qml_card_geometry.get(key),
                _qml_geometry(card.geometry),
            )
            resources[key] = _reuse_equal(
                self._qml_card_resources.get(key),
                _qml_card_resources(card, resources_by_key),
            )
            model = self._filmstrip_models.get(key)
            if model is None:
                model = _TimelineFilmstripSamplesModel(self)
                self._filmstrip_models[key] = model
            filmstrip_visual = filmstrip_by_key.get(key)
            if (
                key not in self._qml_card_filmstrip
                or filmstrip_visual != previous_filmstrip.get(key)
            ):
                model.set_samples(_qml_card_filmstrip(filmstrip_visual))
            filmstrips[key] = model
            live_models[key] = model
            waveform_model = self._waveform_models.get(key)
            if waveform_by_key.get(key) is None:
                # Cards with no waveform plan (video-only, text) get no model
                # at all, so an audio-free layout costs nothing here.
                continue
            if waveform_model is None:
                waveform_model = _TimelineWaveformSamplesModel(self)
                self._waveform_models[key] = waveform_model
            waveform_visual = waveform_by_key.get(key)
            if (
                key not in self._qml_card_waveform
                or waveform_visual != previous_waveform.get(key)
            ):
                waveform_model.set_layout(
                    waveform_visual.layout, waveform_visual.mode
                )
                waveform_model.set_samples(
                    _qml_card_waveform(waveform_visual)
                )
            waveforms[key] = waveform_model
            live_waveform_models[key] = waveform_model
        for key in tuple(self._filmstrip_models):
            if key in live_models:
                continue
            retired = self._filmstrip_models.pop(key)
            if isValid(retired):
                retired.deleteLater()
        for key in tuple(self._waveform_models):
            if key in live_waveform_models:
                continue
            retired_waveform = self._waveform_models.pop(key)
            if isValid(retired_waveform):
                retired_waveform.deleteLater()
        if visuals != self._qml_card_visuals:
            root.setProperty("cardVisuals", visuals)
            self._qml_card_visuals = visuals
        if geometry != self._qml_card_geometry:
            root.setProperty("cardGeometry", geometry)
            self._qml_card_geometry = geometry
        if filmstrips != self._qml_card_filmstrip:
            root.setProperty("cardFilmstrip", filmstrips)
            self._qml_card_filmstrip = filmstrips
        if waveforms != self._qml_card_waveform:
            root.setProperty("cardWaveform", waveforms)
            self._qml_card_waveform = waveforms
        if resources != self._qml_card_resources:
            root.setProperty("cardResources", resources)
            self._qml_card_resources = resources

    def _set_filmstrip_images(self, images: dict[str, QImage]) -> None:
        """Publish the complete live filmstrip token set to the leaf."""

        if not isinstance(images, dict):
            raise TypeError("images must be a dict")
        provider = self._filmstrip_provider
        if provider is None or not isValid(provider):
            return
        provider.set_images(images)
        provider.retain(set(images))

    @property
    def _filmstrip_image_token_count(self) -> int:
        provider = self._filmstrip_provider
        if provider is None or not isValid(provider):
            return 0
        return provider.token_count()

    def _semantic_theme_sink_available(self) -> bool:
        if self._closed or self._renderer_state not in {"ready", "degraded"}:
            return False
        quick_view = self._quick_view
        if quick_view is None:
            return False
        try:
            return quick_view.rootObject() is not None
        except RuntimeError:
            return False

    def _capture_semantic_theme_snapshot(self) -> object:
        from .semantic_theme import _SemanticThemeTokens

        quick_view = self._quick_view
        if quick_view is None:
            raise RuntimeError("Timeline Quick theme sink has no QQuickView")
        root = quick_view.rootObject()
        if root is None:
            raise RuntimeError("Timeline Quick theme sink has no QML root")
        return (
            self._semantic_theme_tokens,
            root.property("themeTokens"),
        )

    def _apply_semantic_theme_tokens(self, tokens: object) -> None:
        from .semantic_theme import _SemanticThemeTokens

        if not isinstance(tokens, _SemanticThemeTokens):
            raise TypeError("tokens must be _SemanticThemeTokens")
        quick_view = self._quick_view
        if quick_view is None:
            raise RuntimeError("Timeline Quick theme sink has no QQuickView")
        root = quick_view.rootObject()
        if root is None:
            raise RuntimeError("Timeline Quick theme sink has no QML root")
        self._semantic_theme_tokens = tokens
        self._set_qml_theme_tokens(root)

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None:
        from .semantic_theme import _SemanticThemeTokens

        if (
            not isinstance(snapshot, tuple)
            or len(snapshot) != 2
            or not isinstance(snapshot[0], _SemanticThemeTokens)
            or not isinstance(snapshot[1], dict)
        ):
            raise TypeError("Timeline Quick theme snapshot is invalid")
        quick_view = self._quick_view
        if quick_view is None:
            raise RuntimeError("Timeline Quick theme sink has no QQuickView")
        root = quick_view.rootObject()
        if root is None:
            raise RuntimeError("Timeline Quick theme sink has no QML root")
        self._semantic_theme_tokens = snapshot[0]
        root.setProperty("themeTokens", dict(snapshot[1]))

    def _set_qml_theme_tokens(self, root: object) -> None:
        tokens = self._semantic_theme_tokens
        root.setProperty(
            "themeTokens",
            {field.name: getattr(tokens, field.name) for field in fields(tokens)},
        )

    def _teardown_renderer(self) -> None:
        self._stop_media_drag_autoscroll()
        self._library_drag_global = None
        self._media_drop_reveal = None
        if self._media_drag_autoscroll_timer is not None:
            self._media_drag_autoscroll_timer.stop()
            self._media_drag_autoscroll_timer.deleteLater()
            self._media_drag_autoscroll_timer = None
        generation = self._renderer_generation
        self._queue_renderer_observation(generation, "release")
        self._pending_frame_token = None
        self._frame_request_token = None
        self._frame_sync_request_token = None
        self._reset_scrollbars()
        self._release_pointer_capture()
        self._renderer_generation += 1
        container = self._container
        quick_view = self._quick_view
        self._container = None
        self._quick_view = None
        if container is not None:
            try:
                container.removeEventFilter(self)
            except RuntimeError:
                pass
        if quick_view is not None:
            try:
                quick_view.removeEventFilter(self)
            except RuntimeError:
                pass
        if container is not None:
            try:
                container.hide()
            except RuntimeError:
                pass
        if quick_view is not None:
            try:
                quick_view.close()
            except RuntimeError:
                pass
            try:
                quick_view.setContent(QUrl(), None, None)
            except (RuntimeError, TypeError):
                pass
        self._qml_component = None
        # The QML engine takes ownership of the image provider; drop the
        # Python handle with the engine so no invalid wrapper is reused.
        self._filmstrip_provider = None
        if container is not None:
            try:
                container.deleteLater()
            except RuntimeError:
                pass
        elif quick_view is not None:
            try:
                quick_view.deleteLater()
            except RuntimeError:
                pass

    def _suspend_renderer(self) -> None:
        if self._closed:
            return
        self._revoke_acceptance(clear_projection=True)
        self._teardown_renderer()
        self._renderer_failure_code = None
        self._renderer_capability = "unknown"
        self._set_renderer_state("loading")

    def _rebuild_renderer(self) -> bool:
        if self._closed:
            return False
        self._revoke_acceptance(clear_projection=True)
        self._teardown_renderer()
        if not self._build_renderer():
            return False
        return self._apply_current_owner_envelope()

    def _renderer_callback_is_current(self, generation: int) -> bool:
        try:
            return (
                isValid(self)
                and not self._closed
                and self._acceptance_active
                and generation == self._renderer_generation
            )
        except RuntimeError:
            return False

    def _quick_view_status_is_error(self, quick_view: QQuickView) -> bool:
        try:
            return quick_view.status() == QQuickView.Status.Error
        except Exception:
            return False

    def _close_renderer(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._stop_playhead_follow_animation()
        self._revoke_acceptance(clear_projection=True)
        self._renderer_failure_code = None
        self._set_renderer_state("closed")
        self._teardown_renderer()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._close_renderer()
        event.accept()
        super().closeEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Destroy:
            self._close_renderer()
        return super().event(event)

    @property
    def _accepted_envelope(self) -> _TimelineRenderEnvelope | None:
        return self._accepted_render_envelope


def _scrollbar_value_for_offset(
    offset: Fraction,
    maximum_offset: Fraction,
) -> int:
    if maximum_offset <= 0:
        return 0
    value = Fraction(offset) / maximum_offset * _SCROLLBAR_MAXIMUM
    value = min(
        max(Fraction(0), value),
        Fraction(_SCROLLBAR_MAXIMUM),
    )
    return int(value + Fraction(1, 2))


def _offset_for_scrollbar_value(
    value: int,
    maximum_offset: Fraction,
) -> Fraction:
    if maximum_offset <= 0:
        return Fraction(0)
    bounded_value = min(max(0, int(value)), _SCROLLBAR_MAXIMUM)
    return maximum_offset * Fraction(bounded_value, _SCROLLBAR_MAXIMUM)


def _empty_qml_playhead() -> dict[str, object]:
    empty_geometry = {
        "x": 0.0,
        "y": 0.0,
        "width": 0.0,
        "height": 0.0,
    }
    return {
        "line": empty_geometry.copy(),
        "handle": empty_geometry.copy(),
        "label": "",
        "themeToken": "playhead",
        "temporalToken": "empty",
        "layerZ": 0,
    }


def _empty_qml_viewport() -> dict[str, object]:
    empty_geometry = {
        "x": 0.0,
        "y": 0.0,
        "width": 0.0,
        "height": 0.0,
    }
    return {
        "width": 0.0,
        "height": 0.0,
        "scrollX": 0.0,
        "scrollY": 0.0,
        "scaleX": 1.0,
        "dpr": 1.0,
        "framingInsetX": 0.0,
        "visibleScene": empty_geometry.copy(),
    }


def _empty_qml_projection() -> dict[str, object]:
    empty_geometry = {
        "x": 0.0,
        "y": 0.0,
        "width": 0.0,
        "height": 0.0,
    }
    empty_layer = {
        "geometry": empty_geometry.copy(),
        "label": "",
        "visualKind": "empty",
        "themeToken": "surface",
        "visualKey": "",
        "layerZ": 0,
    }
    return {
        "contentWidth": 0.0,
        "contentHeight": 0.0,
        "gutterWidth": float(TIMELINE_GUTTER_WIDTH),
        "ruler": empty_layer.copy(),
        "tracks": [],
        "newTrackZone": {},
        "markers": [],
        "dragOverlay": [],
    }


def _new_track_slot_geometry(
    tracks: tuple[_TimelineRenderTrack, ...],
    lane_kind: str | None,
    track_gap: Fraction,
    *,
    has_video: bool,
) -> tuple[Fraction, Fraction]:
    """Scene geometry of the lane a created Media Track will display in.

    ``TE-REQ-116``: the frame must mark the real presentation position, not the
    pointer's y. The presentation order is the projected one: a video-bearing
    Media Track is appended to the canonical layer order, so it becomes the
    topmost video layer and therefore the first video lane of the display
    projection; an audio-only Media Track joins the audio band after its last
    lane. Neither is appended blindly at the stack bottom.
    """

    del lane_kind  # A created drop Track is always a MEDIA Track.
    index = _new_track_display_index(tracks, has_video=has_video)
    if index < len(tracks):
        lane = tracks[index]
        return (lane.geometry.y, lane.geometry.height)
    last = tracks[-1]
    return (
        last.geometry.y + last.geometry.height + track_gap,
        last.geometry.height,
    )


def _new_track_display_index(
    tracks: tuple[_TimelineRenderTrack, ...],
    *,
    has_video: bool,
) -> int:
    """Display position the created Media lane will occupy after commit."""

    if has_video:
        # The created Track is appended to the canonical bottom-to-top layer
        # order, so it composites on top of every existing video layer and the
        # display projection places it first in the video band.
        for index, track in enumerate(tracks):
            if track.lane_group == _LANE_GROUP_VIDEO:
                return index
        return 0
    last_audio: int | None = None
    for index, track in enumerate(tracks):
        if track.lane_group == _LANE_GROUP_AUDIO:
            last_audio = index
    if last_audio is not None:
        return last_audio + 1
    for index, track in enumerate(tracks):
        if track.lane_group in (_LANE_GROUP_GRAPHICS, _LANE_GROUP_CAPTION):
            return index
    return len(tracks)


def _video_band_top_slot_geometry(
    tracks: tuple[_TimelineRenderTrack, ...],
    *,
    track_height: int,
) -> tuple[Fraction, Fraction]:
    """Scene rectangle of the lane a video-band-top drop creates.

    ``TE-REQ-157``: the created Media Track owns the highest Core index in the
    video band, so it is both the top video layer and the first lane of the
    display projection; the reserved band sits directly above that lane. The
    ghost height is the projected baseline height of a secondary video-bearing
    Media lane, never the height of the lane it displaces.
    """

    height = Fraction(max(1, track_height))
    if tracks:
        return (tracks[0].geometry.y, height)
    return (Fraction(0), height)


def _new_track_lane_kind(context: MediaDragIdentity) -> str:
    """Ghost lane kind for a Track-creating drop (``TE-REQ-118``).

    A v0.5 Project always creates one ``MEDIA`` Track holding the whole Clip
    (ADR-0008), so its lane kind is ``media`` regardless of which components
    participate.
    """

    del context
    return "media"


def _empty_timeline_ghost_label(context: MediaDragIdentity) -> str:
    """Ghost label naming the Track an empty drop will create."""

    return f"{context.label}  M1"


def _media_drop_theme_token(track_kind: str, has_video: bool) -> str:
    """Card theme token for the placement ghost, matching the committed Clip.

    A Media lane with a video Element is Video-primary; only an audio-only
    participant uses the ``audio_clip`` token.
    """

    del track_kind
    return "video_clip" if has_video else "audio_clip"


def _as_qpointf(value: object) -> QPointF:
    if isinstance(value, QPointF):
        return QPointF(value)
    if isinstance(value, QPoint):
        return QPointF(value)
    raise TypeError("pointer position must be a QPointF or QPoint")


def _fraction_from_float(value: float) -> Fraction:
    return Fraction(str(value)).limit_denominator(1_000_000)


def _smoothstep(value: Fraction) -> Fraction:
    """Return the ease-in-out fraction for one ``[0, 1]`` follow step."""

    clamped = min(Fraction(1), max(Fraction(0), value))
    return clamped * clamped * (3 - 2 * clamped)


def _pointer_drag_distance(state: _PointerState, position: QPointF) -> float:
    dx = float(_fraction_from_float(position.x()) - state.press_window_x)
    dy = float(_fraction_from_float(position.y()) - state.press_window_y)
    return math.hypot(dx, dy)


def _pointer_distance_from_anchor(
    anchor_x: Fraction,
    anchor_y: Fraction,
    position: QPointF,
) -> float:
    dx = float(_fraction_from_float(position.x()) - anchor_x)
    dy = float(_fraction_from_float(position.y()) - anchor_y)
    return math.hypot(dx, dy)


def _track_pointer_scope(
    tracks: tuple[_TimelineRenderTrack, ...],
) -> tuple[tuple[object, ...], ...]:
    return tuple(
        (
            track.visual_key,
            track.label,
            track.track_kind,
            track.track_index,
            track.geometry.x,
            track.geometry.y,
            track.geometry.height,
            track.locked,
            track.sync_locked,
        )
        for track in tracks
    )


def _pointer_visual_payload(
    card: _TimelineRenderCard,
    *,
    edge: _PointerMode | None,
    pressed: bool,
    dragging: bool,
    mode: str | None = None,
) -> dict[str, object]:
    resolved_mode = "move" if edge is None else edge.value
    if mode is not None:
        resolved_mode = mode
    return {
        "visualKey": card.visual_key,
        "geometry": _qml_geometry(card.geometry),
        "edge": "" if edge is None else edge.value,
        "mode": resolved_mode,
        "highlighted": True,
        "primary": True,
        "pressed": pressed,
        "dragging": dragging,
    }


def _normalized_dpr(value: float) -> Fraction:
    if value <= 0:
        return Fraction(1, 1)
    return Fraction(str(value)).limit_denominator(10_000)


def _fit_payload_is_expressible(
    scale: Fraction,
    start: Fraction,
    end: Fraction,
    offset_y: Fraction,
    width: int,
    height: int,
    *,
    framing_inset_x: Fraction = _FIT_PADDING,
    timeline_gutter_width: Fraction = _TIMELINE_GUTTER_WIDTH,
    normalized_dpr: Fraction = Fraction(1, 1),
    pixels_per_second: Fraction = Fraction(1, 1),
    navigation_end_scene_x: Fraction | None = None,
    snapshot: _TimelineRenderSnapshot | None = None,
    drag_overlay: _TimelineDragOverlay | None = None,
) -> bool:
    """Check every numeric value the candidate viewport feeds to QML."""

    try:
        scale = Fraction(scale)
        start = Fraction(start)
        end = Fraction(end)
        offset_y = Fraction(offset_y)
        width = Fraction(width)
        height = Fraction(height)
        framing_inset_x = Fraction(framing_inset_x)
        timeline_gutter_width = Fraction(timeline_gutter_width)
        normalized_dpr = Fraction(normalized_dpr)
        pixels_per_second = Fraction(pixels_per_second)
        if navigation_end_scene_x is not None:
            navigation_end_scene_x = Fraction(navigation_end_scene_x)
        if scale <= 0 or width <= 0 or height <= 0:
            return False
        if (
            framing_inset_x < 0
            or timeline_gutter_width < 0
            or timeline_gutter_width + framing_inset_x * 2 >= width
        ):
            return False
        if pixels_per_second <= 0:
            return False

        visible_width = (
            width - timeline_gutter_width - 2 * framing_inset_x
        )
        visible_scene_width = visible_width / scale
        content_origin = timeline_gutter_width + framing_inset_x
        pixel_scroll_x = start * scale
        end_pixel = end * scale
        start_pixel = start * scale
        start_screen_x = content_origin + start_pixel - pixel_scroll_x
        end_screen_x = content_origin + end_pixel - pixel_scroll_x
        values: list[Fraction] = [
            scale,
            start,
            end,
            end - start,
            offset_y,
            width,
            height,
            framing_inset_x,
            timeline_gutter_width,
            normalized_dpr,
            visible_width,
            visible_scene_width,
            pixel_scroll_x,
            offset_y,
            start_pixel,
            end_pixel,
            (end - start) * scale,
            start_screen_x,
            end_screen_x,
            framing_inset_x - pixel_scroll_x,
            -offset_y,
            start / pixels_per_second,
            end / pixels_per_second,
            visible_scene_width / pixels_per_second,
        ]
        if navigation_end_scene_x is not None:
            values.extend(
                (
                    navigation_end_scene_x,
                    navigation_end_scene_x * scale,
                    navigation_end_scene_x / pixels_per_second,
                )
            )

        if snapshot is not None:
            values.extend(
                (
                    snapshot.content_width,
                    snapshot.content_height,
                    snapshot.content_width * scale,
                )
            )
            geometries = [
                snapshot.ruler.geometry,
                *(track.geometry for track in snapshot.tracks),
                *(tick.geometry for tick in snapshot.ticks),
                *(card.geometry for card in snapshot.cards),
                snapshot.playhead.line_geometry,
                snapshot.playhead.handle_geometry,
            ]
            if drag_overlay is not None:
                geometries.extend(
                    item.geometry for item in drag_overlay.clips
                )
            for geometry in geometries:
                scaled_x = geometry.x * scale
                scaled_width = geometry.width * scale
                values.extend(
                    (
                        geometry.x,
                        geometry.y,
                        geometry.width,
                        geometry.height,
                        scaled_x,
                        scaled_width,
                        content_origin + scaled_x - pixel_scroll_x,
                    )
                )
        float_scale = float(scale)
        float_start = float(start)
        float_end = float(end)
        float_offset_y = float(offset_y)
        float_inset = float(framing_inset_x)
        float_pixel_scroll_x = float(pixel_scroll_x)
        float_values = [
            float_scale,
            float_start,
            float_end,
            float_offset_y,
            float_inset,
            float(timeline_gutter_width),
            float_pixel_scroll_x,
            float(timeline_gutter_width)
            + float_inset
            - float_pixel_scroll_x,
            -float_offset_y,
            float_start * float_scale,
            float_end * float_scale,
            (float_end - float_start) * float_scale,
            float(timeline_gutter_width)
            + float_inset
            + float_start * float_scale
            - float_pixel_scroll_x,
            float(timeline_gutter_width)
            + float_inset
            + float_end * float_scale
            - float_pixel_scroll_x,
        ]
        if navigation_end_scene_x is not None:
            float_navigation_end = float(navigation_end_scene_x)
            float_values.extend(
                (
                    float_navigation_end,
                    float_navigation_end * float_scale,
                )
            )
        if snapshot is not None:
            float_values.extend(
                (
                    float(snapshot.content_width),
                    float(snapshot.content_height),
                    float(snapshot.content_width) * float_scale,
                )
            )
            for geometry in geometries:
                float_x = float(geometry.x)
                float_width = float(geometry.width)
                float_scaled_x = float_x * float_scale
                float_scaled_width = float_width * float_scale
                float_values.extend(
                    (
                        float_x,
                        float(geometry.y),
                        float_width,
                        float(geometry.height),
                        float_scaled_x,
                        float_scaled_width,
                        float(timeline_gutter_width)
                        + float_inset
                        + float_scaled_x
                        - float_pixel_scroll_x,
                    )
                )
        return all(
            math.isfinite(float(value)) for value in values
        ) and all(math.isfinite(value) for value in float_values)
    except (OverflowError, TypeError, ValueError, ZeroDivisionError):
        return False


def _quick_selection_modifier_active(
    modifiers: Qt.KeyboardModifier,
) -> bool:
    selection_modifiers = (
        Qt.KeyboardModifier.ControlModifier
        | Qt.KeyboardModifier.ShiftModifier
        | Qt.KeyboardModifier.MetaModifier
    )
    return bool(modifiers & selection_modifiers)


def _qml_projection_core(envelope: _TimelineRenderEnvelope) -> dict[str, object]:
    """QML projection without cards or selection.

    Cards and selection are published as separate keyed properties so a sample
    delivery, selection change or geometry edit never resets the card model.
    """

    snapshot = envelope.snapshot
    band = snapshot.new_track_band
    return {
        "contentWidth": float(snapshot.content_width),
        "contentHeight": float(snapshot.content_height),
        "gutterWidth": float(TIMELINE_GUTTER_WIDTH),
        "ruler": _qml_ruler(snapshot.ruler),
        "tracks": [_qml_track(track) for track in snapshot.tracks],
        "newTrackZone": (
            {}
            if band is None
            else {
                "x": float(band.x),
                "y": float(band.y),
                "width": float(band.width),
                "height": float(band.height),
            }
        ),
        "markers": [_qml_marker(marker) for marker in snapshot.markers],
        "dragOverlay": _qml_drag_overlay(envelope.drag_overlay),
    }


def _reuse_equal(previous: object, value: object) -> object:
    """Return the previous value when equal, preserving QML model identity."""

    if previous is not None and previous == value:
        return previous
    return value


def _qml_card_visual(card: _TimelineRenderCard) -> dict[str, object]:
    return {
        "label": card.label,
        "themeToken": card.theme_token,
        "muted": card.muted,
        "role": card.role,
        "hasAudio": card.has_audio,
        "layerZ": card.z_order,
        "audioLevels": [
            {
                "elementKey": line.element_visual_key,
                "laneIndex": line.lane_index,
                "laneCount": line.lane_count,
                "laneTop": float(line.lane_top),
                "laneHeight": float(line.lane_height),
                "position": float(_audio_level_position(line.level_db)),
                "muted": line.muted,
            }
            for line in card.audio_levels
        ],
    }


def _audio_level_tip(level_db: Fraction) -> str:
    """Return the dB readout shown next to the pointer while dragging."""

    if _audio_level_position(level_db) <= 0:
        return "-\u221e dB"
    return f"{float(level_db):+.2f} dB"


def _qml_card_resources(
    card: _TimelineRenderCard,
    resources_by_key: dict[str, _TimelineResourceVisual],
) -> list[dict[str, object]]:
    resource = resources_by_key.get(card.visual_key)
    if resource is None:
        return []
    return [
        _qml_resource_visual(
            resource,
            role=_resource_role_token(card.role),
        )
    ]


def _qml_card_filmstrip(
    filmstrip: _TimelineFilmstripVisual | None,
) -> list[dict[str, object]]:
    if filmstrip is None:
        return []
    return [_qml_filmstrip_sample(sample) for sample in filmstrip.samples]


def _qml_card_waveform(
    waveform: _TimelineWaveformVisual | None,
) -> list[dict[str, object]]:
    if waveform is None:
        return []
    return [_qml_waveform_sample(sample) for sample in waveform.samples]


def _qml_geometry(geometry: _PixelGeometry) -> dict[str, float]:
    return {
        "x": float(geometry.x),
        "y": float(geometry.y),
        "width": float(geometry.width),
        "height": float(geometry.height),
    }


def _qml_caption_cues(
    cues: tuple[_TimelineRenderCaptionCue, ...],
    *,
    selected_visual_key: str | None,
) -> list[dict[str, object]]:
    """Project the closed caption cue collection into leaf-safe QML values."""

    return [
        {
            "cueKey": cue.visual_key,
            "trackKey": cue.track_visual_key,
            "label": (
                QCoreApplication.translate("_WorkspaceLibrary", {
                    "crop": "Crop", "blur": "Blur", "sharpen": "Sharpen",
                    "cross_dissolve": "Cross Dissolve",
                    "fade_from_color": "Fade From Color",
                    "fade_to_color": "Fade To Color",
                }.get(cue.label, cue.label))
                if cue.kind in ("clip_effect", "transition") else cue.label
            ),
            # The seam block reports the exact persisted duration the same way
            # the Inspector does. It is a value, not a new source of truth: the
            # text comes from the accepted cue ``Time``.
            "durationLabel": (
                _format_decimal_seconds_label(cue.duration)
                if cue.kind == "transition" else ""
            ),
            "x": float(cue.geometry.x),
            "y": float(cue.geometry.y),
            "width": float(cue.geometry.width),
            "height": float(cue.geometry.height),
            "locked": cue.locked,
            "selected": cue.visual_key == selected_visual_key,
            "themeToken": cue.theme_token,
            "layerZ": cue.z_order,
            "kind": cue.kind,
        }
        for cue in cues
    ]


def _qml_marker(marker: _TimelineRenderMarker) -> dict[str, object]:    return {
        "markerId": marker.marker_id,
        "label": marker.label,
        "time": _format_time_label(marker.time),
        "x": float(marker.content_x),
        "colorToken": marker.color_token,
        "layerZ": marker.z_order,
    }


def _qml_ruler(ruler: _TimelineRenderRuler) -> dict[str, object]:
    return _qml_layer(
        geometry=ruler.geometry,
        label=ruler.label,
        visual_kind=ruler.visual_kind,
        theme_token=ruler.theme_token,
        visual_key=ruler.visual_key,
        z_order=ruler.z_order,
    )


def _qml_track(track: _TimelineRenderTrack) -> dict[str, object]:
    payload = _qml_layer(
        geometry=track.geometry,
        label=track.label,
        visual_kind=track.visual_kind,
        theme_token=track.theme_token,
        visual_key=track.visual_key,
        z_order=track.z_order,
    )
    payload.update(
        {
            "trackKind": track.track_kind,
            "trackIndex": track.track_index,
            "canMoveUp": track.can_move_up,
            "canMoveDown": track.can_move_down,
            "locked": track.locked,
            "syncLocked": track.sync_locked,
            "muted": track.muted,
            "soloed": track.soloed,
            "audioSoloFiltered": track.audio_solo_filtered,
            "isMainTrack": track.is_main_track,
        }
    )
    return payload


def _qml_tick(tick: _TimelineRenderTick) -> dict[str, object]:
    payload = _qml_layer(
        geometry=tick.geometry,
        label=tick.label,
        visual_kind=tick.visual_kind,
        theme_token=tick.theme_token,
        visual_key=tick.visual_key,
        z_order=tick.z_order,
    )
    payload["isMajor"] = tick.is_major
    return payload


def _qml_layer(
    *,
    geometry: _PixelGeometry,
    label: str,
    visual_kind: str,
    theme_token: str,
    visual_key: str,
    z_order: int,
) -> dict[str, object]:
    return {
        "geometry": _qml_geometry(geometry),
        "label": label,
        "visualKind": visual_kind,
        "themeToken": theme_token,
        "visualKey": visual_key,
        "layerZ": z_order,
    }


def _qml_filmstrip_sample(
    sample: _TimelineFilmstripSample,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "sampleKey": sample.sample_key,
        "state": sample.state,
        "x": float(sample.local_x),
        "width": float(sample.local_width),
    }
    if sample.state in {"preview", "ready"}:
        payload["source"] = (
            f"image://{_FILMSTRIP_IMAGE_PROVIDER_NAME}/{sample.token}"
        )
    else:
        payload["source"] = ""
    return payload


def _qml_waveform_sample(
    sample: _TimelineWaveformSample,
) -> dict[str, object]:
    return {
        "sampleKey": sample.sample_key,
        "state": sample.state,
        "x": float(sample.local_x),
        "width": float(sample.local_width),
        "minimum": float(sample.minimum),
        "maximum": float(sample.maximum),
        "laneIndex": sample.lane_index,
        "laneCount": sample.lane_count,
    }


def _qml_resource_visual(
    visual: _TimelineResourceVisual,
    *,
    role: str,
) -> dict[str, object]:
    return {
        "visualKey": visual.visual_key,
        "role": role,
        "token": visual.token,
        "themeToken": _resource_theme_token(visual.token),
        "placeholderStyle": visual.placeholder_style,
        "statusText": visual.status_text,
    }


def _resource_theme_token(token: str) -> str:
    if token == "match":
        return "success"
    if token in {"pending", "unverified", "offline", "unbound"}:
        return "warning"
    if token in {"changed", "missing", "unsupported", "observation_failed"}:
        return "error"
    if token == "binding_mismatch":
        return "accent_violet"
    return "text_secondary"


def _resource_role_token(role: str | None) -> str:
    if role == "video":
        return "V"
    if role == "audio":
        return "A"
    raise ValueError("unsupported Timeline resource visual role")


def _qml_playhead(playhead: _TimelineRenderPlayhead) -> dict[str, object]:
    return {
        "line": _qml_geometry(playhead.line_geometry),
        "handle": _qml_geometry(playhead.handle_geometry),
        "label": playhead.label,
        "themeToken": playhead.theme_token,
        "temporalToken": playhead.temporal_token,
        "layerZ": playhead.z_order,
    }


def _qml_selection(
    selection: _TimelineSelectionVisual,
) -> list[dict[str, object]]:
    return [
        {
            "visualKey": item.visual_key,
            "tokens": sorted(item.tokens),
        }
        for item in selection.clips
    ]


def _qml_drag_overlay(
    overlay: _TimelineDragOverlay,
) -> list[dict[str, object]]:
    return [
        {
            "visualKey": item.visual_key,
            "geometry": _qml_geometry(item.geometry),
            "mode": item.mode,
            "state": item.state,
            "layerZ": item.z_order,
        }
        for item in overlay.clips
    ]


def _qml_viewport(
    viewport: _TimelineViewportVisual,
) -> dict[str, object]:
    return {
        "width": float(viewport.logical_width),
        "height": float(viewport.logical_height),
        "scrollX": float(viewport.pixel_scroll_x),
        "scrollY": float(viewport.pixel_scroll_y),
        "scaleX": float(viewport.scale_x),
        "dpr": float(viewport.dpr),
        "framingInsetX": float(viewport.framing_inset_x),
        "visibleScene": _qml_geometry(viewport.visible_scene_geometry),
    }


__all__: list[str] = []
