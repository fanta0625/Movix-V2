from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import math
import time

try:
    from PySide6.QtCore import (
        QCoreApplication,
        QEvent,
        QObject,
        QPointF,
        QRect,
        QRectF,
        QSize,
        QT_TRANSLATE_NOOP,
        QTimer,
        Qt,
        Signal,
    )
    from PySide6.QtGui import (
        QColor,
        QFont,
        QKeySequence,
        QHideEvent,
        QPainter,
        QPalette,
        QPen,
        QPixmap,
        QPolygonF,
        QResizeEvent,
        QShortcut,
    )
    from PySide6.QtWidgets import (
        QCheckBox,
        QComboBox,
        QDoubleSpinBox,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QListWidget,
        QListWidgetItem,
        QMenu,
        QPushButton,
        QSlider,
        QSizePolicy,
        QSpinBox,
        QToolButton,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from shiboken6 import isValid

from movix.core import (
    MAX_CLIP_SPEED,
    MIN_CLIP_SPEED,
    floor_to_edit_frames,
    AnimatableParameter,
    BlurEffectParams,
    CLIP_EFFECT_BLUR_RADIUS_MAX,
    ChromaKeyEffectParams,
    ClipBlendMode,
    ClipEffect,
    ClipEffectKind,
    ClipTransform,
    CoreError,
    CropEffectParams,
    EffectMask,
    EffectMaskShape,
    FrameRate,
    KeyframeInterpolation,
    PositionValue,
    ProgramCanvas,
    SharpenEffectParams,
    Time,
)
from movix.app import (
    AVPreviewState,
    AudioDeviceRunState,
    CLIP_ANIMATION_PRESET_DEFAULT_FRAMES,
    BatchRotateGesture,
    BatchScaleGesture,
    BatchTranslateGesture,
    BatchTransformPlan,
    ClipAnimationPreset,
    ClipFitMode,
    MonitorClipTransformDraft,
    MonitorEffectDraft,
    MonitorVideoParameterDraft,
    MonitorVideoTransformSetDraft,
    PlaybackStatus,
    PreviewDisplayCost,
    PreviewFrameIdentity,
    PreviewFrameStage,
    PreviewQualityChoice,
    VisualStatus,
    plan_batch_transform,
    preview_frame_ledger,
    same_preview_compositing_inputs,
)
from movix.app.batch_transform import (
    BATCH_TRANSFORM_ANIMATED_WITHOUT_KEYFRAME,
    BATCH_TRANSFORM_DEGENERATE_GESTURE,
    BATCH_TRANSFORM_MEMBER_NOT_VISIBLE,
    BATCH_TRANSFORM_NO_TARGET,
    BATCH_TRANSFORM_POSITION_OUT_OF_RANGE,
    BATCH_TRANSFORM_SCALE_OUT_OF_RANGE,
    BATCH_TRANSFORM_TRACK_LOCKED,
)
from movix.ui import PreviewRequest, PreviewState, PreviewStatus
from movix.ui._compositing_editor import (
    CANVAS_SNAP_ENTER_PIXELS,
    CANVAS_SNAP_EXIT_PIXELS,
    CROP_DRAG_INACTIVE,
    CROP_DRAG_INVALID,
    CanvasObject,
    CanvasEdgeSnap,
    CanvasSelectionProjection,
    CanvasSnapEdge,
    ClipAlignment,
    ClipCompositingEditorProjection,
    canvas_display_extent,
    canvas_hit_test,
    canvas_marquee_selection,
    composition_corners,
    crop_handle_display_points,
    crop_insets_from_display_point,
    crop_window_display_points,
    canvas_selection_bounds,
    display_delta_to_fraction,
    effect_crop_window,
    mask_boundary_points,
    rectangle_scale_from_corner,
    snap_scale_to_canvas_edges,
    snap_transform_to_canvas_edges,
    source_center_display,
    visible_quad_display,
)
from movix.ui._numeric_text import _fraction_text, _parse_fraction
from movix.ui._timecode import (
    TIMECODE_PROBLEM_DROP_FRAME_UNSUPPORTED,
    TIMECODE_PROBLEM_FIELD_OUT_OF_RANGE,
    TIMECODE_PROBLEM_FRAME_OUT_OF_RANGE,
    TIMECODE_PROBLEM_INVALID_TEXT,
    TIMECODE_PROBLEM_NOT_EXACT,
    TIMECODE_PROBLEM_OUT_OF_RANGE,
    _format_timecode,
    _timecode_label_rate,
)
from movix.ui._keyframe_editor import (
    ANIMATABLE_PARAMETERS,
    ClipKeyframeProjection,
    KeyframeParameterProjection,
    format_parameter_value,
)

from ._time_text import format_milliseconds_time
from .real_media import (
    CAPTION_REASON_CANVAS_MISMATCH,
    CAPTION_REASON_FALLBACK_REFUSED,
    CAPTION_REASON_FONT_UNAVAILABLE,
    CAPTION_REASON_MISSING_GLYPHS,
    CAPTION_REASON_PAINT_FAILED,
    QtAVPreviewFrame,
    QtPreviewCaptionPaint,
    QtPreviewFrame,
)
from ._color_panel import ClipColorPanel, ClipColorProjection, ProgramScopesPanel
from ._lut_panel import ClipLutPanel
from movix.ui import ClipLutProjection
from ._inspector_slider import _InspectorSliderField
from ._timecode_field import _TimecodeField
from ._workspace_icons import _WorkspaceIcon, workspace_icon
from .semantic_theme import (
    _REFERENCE_PREVIEW_PLACEHOLDER_OBJECT_NAME,
    _SemanticThemeTokens,
)


_PREVIEW_CONTEXT = "ReferencePreviewPanel"
# Sentinel for an unparseable Inspector candidate. One shared marker keeps the
# monitor draft and the commit boundary from disagreeing about validity.
_INVALID = object()
_PREVIEW_FAILURE_TEXT = QT_TRANSLATE_NOOP(
    "ReferencePreviewPanel",
    "PLAYBACK FAILURE\nThe preview playback failure is unavailable.",
)
_PREVIEW_LOADING_TEXT = QT_TRANSLATE_NOOP(
    "ReferencePreviewPanel",
    "LOADING\nMedia request in flight",
)
_PREVIEW_GAP_TEXT = QT_TRANSLATE_NOOP(
    "ReferencePreviewPanel",
    "GAP\nNo visible video at the playhead",
)
_PREVIEW_AV_GAP_TEXT = QT_TRANSLATE_NOOP(
    "ReferencePreviewPanel",
    "GAP\nNo visible video; canonical silence",
)
_PREVIEW_OUTSIDE_TEXT = QT_TRANSLATE_NOOP(
    "ReferencePreviewPanel",
    "OUTSIDE TIMELINE",
)
_PREVIEW_END_TEXT = QT_TRANSLATE_NOOP(
    "ReferencePreviewPanel",
    "END OF TIMELINE",
)
_PREVIEW_CLOSED_TEXT = QT_TRANSLATE_NOOP(
    "ReferencePreviewPanel",
    "PREVIEW CLOSED",
)
_EFFECT_KIND_TEXT = {
    ClipEffectKind.CROP: QT_TRANSLATE_NOOP("_ClipEffectsPanel", "Crop"),
    ClipEffectKind.BLUR: QT_TRANSLATE_NOOP("_ClipEffectsPanel", "Blur"),
    ClipEffectKind.SHARPEN: QT_TRANSLATE_NOOP(
        "_ClipEffectsPanel", "Sharpen"
    ),
    ClipEffectKind.CHROMA_KEY: QT_TRANSLATE_NOOP(
        "_ClipEffectsPanel", "Chroma Key"
    ),
}
_PREVIEW_STAGE_LABELS = {
    "frame": QT_TRANSLATE_NOOP("ReferencePreviewPanel", "Frame"),
    "loading": QT_TRANSLATE_NOOP("ReferencePreviewPanel", "Loading"),
    # The canvas may keep the last accepted picture while the current demand has
    # no accepted frame yet. The badge names which picture that is, so a picture
    # of another Program time is never read as "this target has arrived".
    "seeking": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Seeking exact frame",
    ),
    "temporary": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Temporary picture",
    ),
    "gap": QT_TRANSLATE_NOOP("ReferencePreviewPanel", "Gap"),
    "outside": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Outside timeline"
    ),
    "ended": QT_TRANSLATE_NOOP("ReferencePreviewPanel", "Ended"),
    "error": QT_TRANSLATE_NOOP("ReferencePreviewPanel", "Error"),
    "closed": QT_TRANSLATE_NOOP("ReferencePreviewPanel", "Closed"),
}
# One non-blocking notice for the single provisional Preview path: the media is
# shown from real on-demand frames while full verification is still running.
_PREVIEW_PROVISIONAL_STAGE = QT_TRANSLATE_NOOP(
    "ReferencePreviewPanel",
    "Verifying media",
)
# The same notice while the interaction has parked that verification: Preview
# still plays real frames, so the stage must not imply a blocking wait.
_PREVIEW_PROVISIONAL_PAUSED_STAGE = QT_TRANSLATE_NOOP(
    "ReferencePreviewPanel",
    "Preview available \u00b7 background verification paused",
)
# Joins the nature of the pixels on screen with an orthogonal notice (for
# example a temporary picture while the media is still being verified). Both
# parts come from the same translated catalogue; the separator is punctuation,
# not a second translator owner.
_PREVIEW_STAGE_NOTICE_SEPARATOR = " / "

_PREVIEW_TRANSPORT_BUTTON_SIZE = 28
_PREVIEW_TRANSPORT_GAP = 2
_PREVIEW_PLAYHEAD_MINIMUM_WIDTH = 120
_PREVIEW_TRANSPORT_HEIGHT = 30
_PREVIEW_RECORD_BAR_HEIGHT = 3


def _percent_as_fraction_text(percent: float) -> str:
    """Render a 0..100 slider position as the field's exact opacity text."""

    value = Fraction(round(max(0.0, min(100.0, percent))), 100)
    return _fraction_text(value)


def _point_in_polygon(
    x: float, y: float, points: tuple[tuple[float, float], ...]
) -> bool:
    """Ray-casting point-in-polygon test for the composition frame body."""

    inside = False
    count = len(points)
    for index in range(count):
        x0, y0 = points[index]
        x1, y1 = points[(index + 1) % count]
        if (y0 > y) != (y1 > y):
            x_at = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if x < x_at:
                inside = not inside
    return inside


def _visible_window(
    projection: ClipCompositingEditorProjection,
) -> tuple[Fraction, Fraction, Fraction, Fraction]:
    """Return the normalized source-display window visible at this instant.

    Core's own activation rule decides which Crop entry participates, so this
    is the one answer for "is the picture the gesture was computed against
    still the picture on screen".
    """

    return effect_crop_window(
        projection.effects, local_time=projection.local_time
    )


# Events that re-measure a monitor readout's text without publishing a new
# state: a font/QSS change resizes the text the readout already shows.
_READOUT_METRIC_EVENTS = frozenset(
    {
        QEvent.Type.FontChange,
        QEvent.Type.StyleChange,
        QEvent.Type.ApplicationFontChange,
    }
)


class _PreviewReadout(QLabel):
    """A monitor readout hosted by a layout-free slot (see ``_ReadoutSlot``).

    ``QLabel`` reports every text change as a size-hint change. Qt propagates
    that to the enclosing layout, and in the Workspace composition it ends in a
    whole-window repaint, so a readout that follows the accepted Program
    position - one text change per pushed state and per delivered frame - would
    decide how often the Preview can present a frame.

    The text is a real projection of the monitor and must not be deferred,
    throttled or repainted by a second implementation, so this readout keeps
    QLabel's own text (painting, QSS padding, text selection and the accessible
    text stay exactly as before) and reports only the two size changes the
    owning slot has to honour: a text that grew past the width it already
    covered, and a font/style change that re-measures the same text without any
    ``setText`` call. Neither is emitted per pushed state.
    """

    text_grew = Signal()
    metrics_changed = Signal()

    def setText(self, text: str) -> None:  # noqa: N802 - Qt API compatibility
        resolved = "" if text is None else str(text)
        if resolved == super().text():
            return
        previous_width = self.sizeHint().width()
        super().setText(resolved)
        if self.sizeHint().width() > previous_width:
            self.text_grew.emit()

    def event(self, event: QEvent) -> bool:  # noqa: N802 - Qt override
        handled = super().event(event)
        if event.type() in _READOUT_METRIC_EVENTS:
            # A font, QSS or application-font change re-measures this text
            # without touching it, so the width the slot must cover changed even
            # though no state was published.
            self.metrics_changed.emit()
        return handled


class _ReadoutSlot(QWidget):
    """The layout item that hosts one monitor readout.

    A layout-free parent is what stops Qt from turning a label's text change into
    a layout re-activation: the size-hint change is only propagated to a parent
    that owns a layout. The slot therefore takes the layout item and the
    readout's size policy, keeps the label at its own size, and forwards the size
    changes that do not fit any more (an hour digit in the transport clock, a
    larger readout font or its QSS padding).
    """

    def __init__(
        self,
        readout: _PreviewReadout,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(readout, _PreviewReadout):
            raise TypeError("readout must be a _PreviewReadout")
        self._readout = readout
        readout.setParent(self)
        self.setSizePolicy(readout.sizePolicy())
        self.setMinimumWidth(readout.minimumWidth())
        if readout.minimumHeight() == readout.maximumHeight():
            self.setFixedHeight(readout.minimumHeight())
        readout.text_grew.connect(self._on_text_grew)
        readout.metrics_changed.connect(self._on_metrics_changed)

    @property
    def readout(self) -> _PreviewReadout:
        return self._readout

    def resizeEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._readout.setGeometry(self.rect())

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return self._readout.sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return self._readout.minimumSizeHint()

    def _on_text_grew(self) -> None:
        self._cover_readout_width(allow_shrink=False)

    def _on_metrics_changed(self) -> None:
        self._cover_readout_width(allow_shrink=True)

    def _cover_readout_width(self, *, allow_shrink: bool) -> None:
        """Reserve the width this readout needs, and ask the row for it.

        The readout's own explicit minimum width is the floor: it is what the
        panel chose when it built the readout, so a font or style change may
        release room again. A text that only grew keeps the width it already
        won, so a per-frame text change never resizes the row.
        """

        if (
            self.sizePolicy().horizontalPolicy()
            is QSizePolicy.Policy.Ignored
        ):
            # A readout that takes the leftover row width is clipped by design;
            # its text length must never resize the row.
            return
        hint = self._readout.sizeHint().width()
        needed = max(self._readout.minimumWidth(), hint)
        current = self.minimumWidth()
        if allow_shrink:
            if needed != current:
                self.setMinimumWidth(needed)
        elif needed > current:
            self.setMinimumWidth(needed)
        if needed > self.width():
            self.updateGeometry()


class _PreviewCanvasLabel(QLabel):
    """Aspect-ratio-constrained canvas box rendering a pure black (#000000) frame."""

    composition_committed = Signal(object, object)
    composition_drag_changed = Signal(bool)
    # Visual Crop mode: one selected Crop entry's own rectangle is dragged on the
    # Program canvas. A preview publishes the candidate parameters as the
    # session-only monitor draft of this Clip; a release is the single commit
    # boundary and a refusal drops the whole gesture with no side effect.
    crop_params_previewed = Signal(object, object, object)
    crop_params_committed = Signal(object, object, object)
    crop_drag_changed = Signal(bool)
    crop_drag_refused = Signal(str)
    # Canvas multi-selection. A click and a blank sweep only change the one
    # existing selection owner (they never write Project state), and a gesture
    # on the shared visible boundary publishes one batch Transform draft.
    canvas_object_clicked = Signal(object, bool)
    canvas_marquee_selected = Signal(object, bool)
    batch_transform_previewed = Signal(object)
    batch_transform_committed = Signal(object)
    batch_transform_refused = Signal(str)
    # One context-menu request at a global position; the Workspace owns the menu
    # because it owns the QActions and their command-state projection.
    context_menu_requested = Signal(object)
    # Ctrl+wheel on the canvas asks for one monitor zoom step. The panel owns
    # the value so the Inspector's own field stays the single projection.
    monitor_zoom_requested = Signal(float)

    _HANDLE_RADIUS = 7
    # Snap guides reach a little past the canvas so the alignment is readable
    # even where the picture is clipped by the canvas border itself.
    _SNAP_GUIDE_OVERSHOOT = 12.0
    _SNAP_GUIDE_CORE = (0, 226, 255)
    _SNAP_GUIDE_HALO = (0, 0, 0, 150)
    # Shared-boundary handles: four corners plus one rotation handle above the
    # top edge. The radius matches the composition frame so both surfaces feel
    # the same under the pointer.
    _GROUP_HANDLE_RADIUS = 7
    _ROTATE_HANDLE_OFFSET = 28.0
    # A sweep shorter than this is a click on empty canvas, not a marquee.
    _MARQUEE_DRAG_PIXELS = 4.0
    _GROUP_HANDLE_NAMES = (
        "top_left",
        "top_right",
        "bottom_right",
        "bottom_left",
        "rotate",
    )
    # Arrow-key nudge: one display pixel per press, ten per press with Shift,
    # and one commit per held-key gesture once the keys rest for this long.
    _NUDGE_STEP_DISPLAY = 1.0
    _NUDGE_LARGE_STEP_DISPLAY = 10.0
    _NUDGE_IDLE_MILLISECONDS = 400

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._aspect_ratio: Fraction = Fraction(16, 9)
        self._placeholder_text: str = text
        self._current_pixmap: QPixmap | None = None
        # The frame these pixels belong to, so one paint can be attributed to
        # the exact delivered frame the ownership ledger already knows.
        self._canvas_frame_identity: PreviewFrameIdentity | None = None
        self._is_gap: bool = False
        self._compositing_projection: ClipCompositingEditorProjection | None = None
        self._monitor_zoom: float = 1.0
        self._draft_transform = None
        self._mask_overlay = None
        self._crop_effect: ClipEffect | None = None
        self._crop_active: bool = False
        self._crop_draft: CropEffectParams | None = None
        self._crop_handle: str | None = None
        self._drag_mode: str | None = None
        self._drag_corner: int | None = None
        self._drag_origin_transform = None
        self._drag_pointer_display: tuple[float, float] | None = None
        # Canvas-edge snapping: session-only interaction state for the current
        # drag. ``_snap_edges`` lists the canvas edges the current draft really
        # aligns with, so the guides and the committed Transform come from one
        # computation and are never re-derived at the commit boundary.
        self._snap_edges: tuple[CanvasSnapEdge, ...] = ()
        # Canvas multi-selection view: every hittable video object on the
        # current frame plus the selection membership the Workspace published.
        self._canvas_selection: CanvasSelectionProjection | None = None
        self._hover_clip_id: str | None = None
        self._canvas_drag: str | None = None
        self._canvas_handle: str | None = None
        self._canvas_plan: BatchTransformPlan | None = None
        self._canvas_pivot: tuple[float, float] | None = None
        self._canvas_press_display: tuple[float, float] | None = None
        self._canvas_press_distance: float | None = None
        self._canvas_press_angle: float | None = None
        self._marquee_origin_display: tuple[float, float] | None = None
        self._marquee_current_display: tuple[float, float] | None = None
        self._marquee_additive = False
        self._canvas_pending: str | None = None
        self._canvas_pending_hit: str | None = None
        self._canvas_pending_additive = False
        self._canvas_press_widget: tuple[float, float] | None = None
        # Session-only arrow-key draft: the gesture owner is this control, the
        # commit goes through the same transform command as the frame drag.
        self._nudge_origin_transform = None
        self._nudge_active = False
        self._nudge_timer = QTimer(self)
        self._nudge_timer.setObjectName("movix-preview-nudge-timer")
        self._nudge_timer.setSingleShot(True)
        self._nudge_timer.setInterval(self._NUDGE_IDLE_MILLISECONDS)
        self._nudge_timer.timeout.connect(self._commit_nudge)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def aspect_ratio(self) -> Fraction:
        return self._aspect_ratio

    def set_aspect_ratio(self, ratio: Fraction) -> None:
        if ratio > 0 and ratio != self._aspect_ratio:
            self._aspect_ratio = ratio
            self.update()

    def set_gap(self, is_gap: bool) -> None:
        if self._is_gap != is_gap:
            self._is_gap = is_gap
            self.update()

    def setText(self, text: str) -> None:  # noqa: N802 - Qt API compatibility
        """Publish the canvas placeholder without a QLabel content relayout.

        See :meth:`set_canvas_pixmap`: the stage paints this text itself, so
        the inherited text storage would only add an ``updateGeometry()`` that
        re-activates the whole Stage/Monitor/Workspace layout chain. The
        accessible description keeps the same text available to assistive
        technology, because that is what ``QLabel`` derives it from.
        """

        resolved = "" if text is None else str(text)
        if resolved == self._placeholder_text:
            return
        self._placeholder_text = resolved
        self.setAccessibleDescription(resolved)
        self.update()

    def text(self) -> str:  # noqa: N802 - Qt API compatibility
        """Return the placeholder text this label currently draws."""

        return self._placeholder_text

    def set_canvas_pixmap(
        self,
        pixmap: QPixmap | None,
        *,
        identity: PreviewFrameIdentity | None = None,
    ) -> None:
        """Publish the canvas pixels without a per-frame QLabel relayout.

        The stage is painted by :meth:`paintEvent` itself (aspect-fitted black
        box, then this pixmap, then the overlay layers), so the inherited
        ``QLabel`` pixmap storage is never what is displayed. Keeping it in
        sync through the parent setter would still run
        ``QLabelPrivate::updateLabel`` on every Program frame, whose
        ``updateGeometry()`` re-activates the whole Stage/Monitor/Workspace
        layout chain and repaints the entire window. Storing the pixmap here
        and repainting this label publishes exactly the same pixels.
        """

        if self._current_pixmap is pixmap:
            self._canvas_frame_identity = identity
            return
        self._current_pixmap = pixmap
        self._canvas_frame_identity = identity
        self.update()

    def pixmap(self) -> QPixmap:  # noqa: N802 - Qt API compatibility
        """Return the canvas pixels this label currently draws."""

        if self._current_pixmap is None:
            return QPixmap()
        return self._current_pixmap

    def clear(self) -> None:
        if self._current_pixmap is None and not self._placeholder_text:
            return
        self._current_pixmap = None
        self.setText("")
        self.update()

    def canvas_rect(self) -> QRect:
        return self._compute_canvas_rect()

    def _compute_canvas_rect(self) -> QRect:
        rect = self.contentsRect()
        if rect.width() <= 0 or rect.height() <= 0:
            return QRect()
        ratio = float(self._aspect_ratio)
        avail_w = rect.width()
        avail_h = rect.height()
        fit_w = avail_w
        fit_h = round(fit_w / ratio)
        if fit_h > avail_h:
            fit_h = avail_h
            fit_w = round(fit_h * ratio)
        fit_w = max(1, fit_w)
        fit_h = max(1, fit_h)
        x = rect.x() + (rect.width() - fit_w) // 2
        y = rect.y() + (rect.height() - fit_h) // 2
        base = QRect(x, y, fit_w, fit_h)
        if self._monitor_zoom != 1.0:
            zoomed_w = max(1, round(fit_w * self._monitor_zoom))
            zoomed_h = max(1, round(fit_h * self._monitor_zoom))
            base = QRect(
                round(base.center().x() - zoomed_w / 2.0),
                round(base.center().y() - zoomed_h / 2.0),
                zoomed_w,
                zoomed_h,
            )
        return base

    def paintEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        ledger = preview_frame_ledger()
        identity = self._canvas_frame_identity
        started = None if identity is None else ledger.start()
        self._paint_canvas(event)
        if started is not None:
            pixmap = self._current_pixmap
            ledger.record_copy(
                stage=PreviewFrameStage.CANVAS_PAINT,
                identity=identity,
                byte_count=0,
                nanos=ledger.elapsed(started),
                storage_key=0 if pixmap is None else int(pixmap.cacheKey()),
            )

    def _paint_canvas(self, event: QEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        canvas_box = self._compute_canvas_rect()
        if canvas_box.isEmpty():
            painter.end()
            return

        # 1. Fill the exact aspect-ratio fitted frame with pure black (#000000)
        painter.fillRect(canvas_box, QColor(0, 0, 0))

        # 2. Draw border around the pure black box
        painter.setPen(QColor(18, 18, 18))
        painter.drawRect(canvas_box.adjusted(0, 0, -1, -1))

        # 3. If there is a video pixmap, draw it inside the black canvas box
        if self._current_pixmap is not None and not self._current_pixmap.isNull():
            painter.drawPixmap(canvas_box, self._current_pixmap)
        elif not self._is_gap:
            # 4. If not gap, render the placeholder/error text centered inside the black box
            text = self.text()
            if text:
                painter.setPen(self.palette().color(QPalette.ColorRole.Text))
                painter.setFont(self.font())
                painter.drawText(
                    canvas_box,
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    text,
                )
        self._paint_canvas_selection(painter, canvas_box)
        self._paint_canvas_snap_guides(painter, canvas_box)
        self._paint_composition_frame(painter, canvas_box)
        self._paint_crop_overlay(painter, canvas_box)
        self._paint_mask_overlay(painter, canvas_box)
        self._paint_marquee(painter)
        painter.end()


    def _paint_composition_frame(
        self, painter: QPainter, canvas_box: QRect
    ) -> None:
        projection = self._active_composition_projection()
        if projection is None or canvas_box.isEmpty():
            return
        scale, _ = self._display_scale(canvas_box)
        if scale <= 0.0:
            return
        points = [
            self._display_to_widget(x, y)
            for x, y in composition_corners(projection)
        ]
        polygon = QPolygonF([QPointF(x, y) for x, y in points])
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = painter.pen()
        pen.setColor(QColor(255, 196, 0))
        pen.setWidthF(1.5)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(polygon)
        painter.setBrush(QColor(255, 196, 0))
        for x, y in points:
            painter.drawEllipse(
                QPointF(x, y), self._HANDLE_RADIUS, self._HANDLE_RADIUS
            )
        painter.restore()

    def _paint_mask_overlay(
        self, painter: QPainter, canvas_box: QRect
    ) -> None:
        if canvas_box.isEmpty():
            return
        points = self.mask_overlay_points()
        if not points:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = painter.pen()
        pen.setColor(QColor(80, 200, 255))
        pen.setWidthF(1.5)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        polygon = QPolygonF([QPointF(x, y) for x, y in points])
        painter.drawPolygon(polygon)
        painter.restore()

    def _paint_crop_overlay(
        self, painter: QPainter, canvas_box: QRect
    ) -> None:
        """Draw the selected Crop entry's own rectangle and its eight handles.

        Presentation only: the rectangle is the same normalized window the
        shared compositor clears alpha outside of, mapped through the same Clip
        Transform. An entry that does not participate at this Clip-local instant
        stays visible as a dashed outline without draggable handles, so the user
        can see that it is kept in the stack but inactive here.
        """

        projection = self._compositing_projection
        params = self._active_crop_params()
        if projection is None or params is None or canvas_box.isEmpty():
            return
        points = [
            self._display_to_widget(x, y)
            for x, y in crop_window_display_points(projection, params)
        ]
        active = self._crop_active
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = painter.pen()
        pen.setColor(
            QColor(80, 200, 255) if active else QColor(150, 150, 150)
        )
        pen.setWidthF(1.5)
        pen.setStyle(
            Qt.PenStyle.SolidLine if active else Qt.PenStyle.DashLine
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        if active:
            painter.setBrush(QColor(80, 200, 255))
            for _name, x, y in self._crop_widget_handles():
                painter.drawRect(QRectF(x - 4.0, y - 4.0, 8.0, 8.0))
        painter.restore()

    def _active_crop_params(self) -> CropEffectParams | None:
        """Return the crop insets the overlay currently shows (draft or accepted)."""

        if self._crop_draft is not None:
            return self._crop_draft
        effect = self._crop_effect
        params = None if effect is None else effect.params
        return params if isinstance(params, CropEffectParams) else None

    def _crop_widget_handles(self) -> tuple[tuple[str, float, float], ...]:
        projection = self._compositing_projection
        params = self._active_crop_params()
        if projection is None or params is None:
            return ()
        return tuple(
            (name, *self._display_to_widget(x, y))
            for name, x, y in crop_handle_display_points(projection, params)
        )

    def set_crop_selection(
        self, effect: ClipEffect | None, *, active: bool
    ) -> None:
        """Bind the visual Crop mode to one selected stack entry.

        The entry itself is the mode owner: what the canvas drags is exactly the
        entry the Inspector has selected, never an implicit new or different
        effect. ``active`` is the Core ``ClipEffect.active_at`` answer for the
        current Clip-local instant; an inactive entry keeps its outline but
        cannot be dragged.
        """

        if effect is not None and (
            not isinstance(effect, ClipEffect)
            or not isinstance(effect.params, CropEffectParams)
        ):
            raise TypeError("crop selection must be a Crop ClipEffect or None")
        if not isinstance(active, bool):
            raise TypeError("active must be a bool")
        self._cancel_crop_drag()
        if effect == self._crop_effect and active == self._crop_active:
            return
        self._crop_effect = effect
        self._crop_active = active and effect is not None
        self.update()

    def clear_crop_selection(self) -> None:
        self.set_crop_selection(None, active=False)

    def crop_selection(self) -> ClipEffect | None:
        return self._crop_effect

    def is_crop_mode(self) -> bool:
        return self._crop_effect is not None

    def is_crop_active(self) -> bool:
        return self._crop_active

    def crop_frame_points(self) -> tuple[tuple[float, float], ...]:
        projection = self._compositing_projection
        params = self._active_crop_params()
        if projection is None or params is None:
            return ()
        return tuple(
            self._display_to_widget(x, y)
            for x, y in crop_window_display_points(projection, params)
        )

    def crop_handle_points(self) -> tuple[tuple[str, float, float], ...]:
        return self._crop_widget_handles()

    def is_dragging_crop(self) -> bool:
        return self._crop_handle is not None

    def crop_draft_params(self) -> CropEffectParams | None:
        return self._crop_draft

    def _crop_hit_test(self, x: float, y: float) -> str | None:
        if not self._crop_active:
            return None
        return self._crop_boundary_hit_test(x, y)

    def _crop_boundary_hit_test(self, x: float, y: float) -> str | None:
        """Return the Crop handle under the pointer, active frame or not."""

        handles = self._crop_widget_handles()
        if not handles:
            return None
        ordered = sorted(
            handles, key=lambda item: 0 if "_" in item[0] else 1
        )
        for name, hx, hy in ordered:
            if (hx - x) ** 2 + (hy - y) ** 2 <= (self._HANDLE_RADIUS + 3) ** 2:
                return name
        return None

    def _cancel_crop_drag(self) -> None:
        """Drop an in-flight Crop gesture and reclaim its monitor draft."""

        was_dragging = self._crop_handle is not None
        had_draft = self._crop_draft is not None
        projection = self._compositing_projection
        clip_id = None if projection is None else projection.clip_id
        effect_id = None if self._crop_effect is None else self._crop_effect.id
        self._crop_handle = None
        self._crop_draft = None
        if was_dragging:
            self.update()
            self.crop_drag_changed.emit(False)
        if had_draft and clip_id is not None and effect_id is not None:
            self.crop_params_previewed.emit(clip_id, effect_id, None)

    def compositing_projection(self) -> ClipCompositingEditorProjection | None:
        return self._compositing_projection

    def set_compositing_projection(
        self, projection: ClipCompositingEditorProjection | None
    ) -> None:
        if projection is not None and not isinstance(
            projection, ClipCompositingEditorProjection
        ):
            raise TypeError(
                "projection must be a ClipCompositingEditorProjection or None"
            )
        if projection == self._compositing_projection:
            return
        if (
            projection is not None
            and self._compositing_projection is not None
            and replace(
                projection,
                local_time=self._compositing_projection.local_time,
            )
            == self._compositing_projection
        ):
            self._follow_compositing_instant(projection)
            return
        if self._drag_mode is not None:
            # A projection/identity/revision refresh discards any in-flight draft
            # without side effects (Contract §9 stale rule).
            self._cancel_composition_drag()
        if self._nudge_active:
            # A pending arrow-key draft belongs to the previous target/revision.
            self._cancel_nudge()
        self._cancel_crop_drag()
        self._cancel_canvas_gesture()
        self._compositing_projection = projection
        self._draft_transform = None
        self.update()

    def clear_compositing_projection(self) -> None:
        self.set_compositing_projection(None)

    def set_compositing_local_time(self, local_time: Time) -> None:
        """Advance the bound editor projection's Clip-local instant only.

        The accepted Program position owns the instant; the overlay never
        derives it. Rebinding the whole projection (and with it the Inspector
        panels) is not needed for a seek, so this keeps one source of truth for
        the geometry and no second time owner.
        """

        if not isinstance(local_time, Time):
            raise TypeError("local_time must be a Time")
        projection = self._compositing_projection
        if projection is None or projection.local_time == local_time:
            return
        self.set_compositing_projection(
            replace(projection, local_time=local_time)
        )

    def _follow_compositing_instant(
        self, projection: ClipCompositingEditorProjection
    ) -> None:
        """Adopt a new Clip-local instant without rebinding the projection.

        The visible geometry is instant scoped: a Crop entry with a persistent
        ``active_range`` participates only during its own span. When the new
        instant resolves a different visible window, any live composition draft
        and its guide were computed against the previous picture, so they are
        dropped through the ordinary stale rule instead of being committed.
        An instant change that resolves the same window (for example playback
        advancing inside one Crop span, or a Clip without Crop) keeps the
        gesture untouched.
        """

        previous = self._compositing_projection
        self._compositing_projection = projection
        if previous is not None and self._drag_mode is not None:
            if _visible_window(previous) != _visible_window(projection):
                self._cancel_composition_drag()
                return
        self.update()

    def set_mask_overlay(self, mask: EffectMask | None) -> None:
        """Show the selected effect's static mask outline (presentation only)."""

        if mask is not None and not isinstance(mask, EffectMask):
            raise TypeError("mask must be an EffectMask or None")
        if mask == self._mask_overlay:
            return
        self._mask_overlay = mask
        self.update()

    def mask_overlay_points(self) -> tuple[tuple[float, float], ...]:
        projection = self._active_composition_projection()
        mask = self._mask_overlay
        if projection is None or mask is None:
            return ()
        return tuple(
            self._display_to_widget(x, y)
            for x, y in mask_boundary_points(projection, mask)
        )

    def set_monitor_zoom(self, zoom: float) -> None:
        if not (0.05 <= float(zoom) <= 20.0):
            raise ValueError("monitor zoom must be within [0.05, 20]")
        if float(zoom) == self._monitor_zoom:
            return
        self._monitor_zoom = float(zoom)
        self.update()

    def monitor_zoom(self) -> float:
        return self._monitor_zoom

    def composition_frame_points(self) -> tuple[tuple[float, float], ...]:
        projection = self._active_composition_projection()
        if projection is None:
            return ()
        return tuple(
            self._display_to_widget(x, y)
            for x, y in composition_corners(projection)
        )

    def composition_handle_points(self) -> tuple[tuple[float, float], ...]:
        return self.composition_frame_points()

    def is_dragging_composition(self) -> bool:
        return self._drag_mode is not None

    # --- Canvas edge snapping and guides --------------------------------

    def snap_edges(self) -> tuple[CanvasSnapEdge, ...]:
        """Return the canvas edges the live drag really aligns with."""

        return self._snap_edges

    def snap_guide_lines(
        self,
    ) -> tuple[tuple[tuple[float, float], tuple[float, float]], ...]:
        """Return the visible snap guides as widget-space line segments.

        A guide sits exactly on the Program canvas boundary it belongs to (the
        same shared display mapping the gesture used), extended a little past
        the canvas into the surrounding edit space and clamped to this widget.
        Guides are paint-only: they are not hit targets, do not join the
        Project, the Program frame or the Export result.
        """

        canvas = self._overlay_canvas()
        if canvas is None or not self._snap_edges:
            return ()
        scale, box = self._display_scale()
        if scale <= 0.0 or box.isEmpty():
            return ()
        canvas_w, canvas_h = canvas_display_extent(canvas)
        left = float(box.x())
        right = float(box.x()) + float(canvas_w) * scale
        top = float(box.y())
        bottom = float(box.y()) + float(canvas_h) * scale
        area = self.rect()
        overshoot = self._SNAP_GUIDE_OVERSHOOT
        lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for edge in self._snap_edges:
            if edge.is_vertical:
                x = left if edge is CanvasSnapEdge.LEFT else right
                start = max(float(area.top()), top - overshoot)
                end = min(float(area.bottom()), bottom + overshoot)
                lines.append(((x, start), (x, end)))
                continue
            y = top if edge is CanvasSnapEdge.TOP else bottom
            start = max(float(area.left()), left - overshoot)
            end = min(float(area.right()), right + overshoot)
            lines.append(((start, y), (end, y)))
        return tuple(lines)

    def _paint_canvas_snap_guides(
        self, painter: QPainter, canvas_box: QRect
    ) -> None:
        if canvas_box.isEmpty():
            return
        lines = self.snap_guide_lines()
        if not lines:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        # A dark halo under a bright core keeps the guide readable over both a
        # bright and a dark picture, using the same overlay-only palette as the
        # rest of the Program Monitor decorations.
        for color, width in (
            (QColor(*self._SNAP_GUIDE_HALO), 3.0),
            (QColor(*self._SNAP_GUIDE_CORE), 1.2),
        ):
            pen = QPen(color)
            pen.setWidthF(width)
            painter.setPen(pen)
            for start, end in lines:
                painter.drawLine(
                    QPointF(start[0], start[1]), QPointF(end[0], end[1])
                )
        painter.restore()

    def _active_composition_projection(
        self,
    ) -> ClipCompositingEditorProjection | None:
        projection = self._compositing_projection
        if projection is None:
            return None
        if self._draft_transform is not None:
            return replace(projection, transform=self._draft_transform)
        return projection

    def _display_scale(self, canvas_box: QRect | None = None) -> tuple[float, QRect]:
        box = self._compute_canvas_rect() if canvas_box is None else canvas_box
        canvas = self._overlay_canvas()
        if canvas is None or box.isEmpty():
            return 0.0, box
        display_w, _ = canvas_display_extent(canvas)
        if display_w <= 0:
            return 0.0, box
        return box.width() / float(display_w), box

    def _overlay_canvas(self) -> ProgramCanvas | None:
        """Return the Program Canvas the overlay maps through, if any.

        The single-Clip composition editor and the multi-object canvas
        selection both describe the same Program Canvas; using whichever one is
        bound keeps every overlay on one display mapping.
        """

        projection = self._compositing_projection
        if projection is not None:
            return projection.canvas
        selection = self._canvas_selection
        if selection is not None:
            return selection.canvas
        return None

    def _display_to_widget(self, x: float, y: float) -> tuple[float, float]:
        scale, box = self._display_scale()
        return box.x() + x * scale, box.y() + y * scale

    def _widget_to_display(self, x: float, y: float) -> tuple[float, float]:
        scale, box = self._display_scale()
        if scale <= 0.0:
            return 0.0, 0.0
        return (x - box.x()) / scale, (y - box.y()) / scale

    def _hit_test(self, x: float, y: float) -> tuple[str, int | None] | None:
        points = self.composition_frame_points()
        if not points:
            return None
        for index, (px, py) in enumerate(points):
            if (px - x) ** 2 + (py - y) ** 2 <= (self._HANDLE_RADIUS + 3) ** 2:
                return "corner", index
        if _point_in_polygon(x, y, points):
            return "body", None
        return None

    def wheelEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        """Ctrl+wheel zooms the monitor; a plain wheel keeps scrolling."""

        if not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta == 0:
            event.ignore()
            return
        step = 1.1 if delta > 0 else 1 / 1.1
        self.monitor_zoom_requested.emit(step)
        event.accept()

    def contextMenuEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        """Route the mouse and Menu-key context request to the Workspace."""

        self.context_menu_requested.emit(event.globalPos())
        event.accept()

    def mousePressEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        if self._press_selected_clip_handles(event):
            event.accept()
            return
        if self._press_canvas_selection(event):
            event.accept()
            return
        super().mousePressEvent(event)

    def _press_selected_clip_handles(self, event: QEvent) -> bool:
        """Handle one press on an explicit Crop or composition-frame handle.

        Only explicit handles are claimed here: the Crop entry's eight handles
        and the selected Clip's four composition-frame corners. The frame
        **body** is not a handle - it is arbitrated with the selection layer so
        that a click can still change the selection while a drag moves the
        object (Contract §9.5).
        """

        projection = self._compositing_projection
        if projection is None:
            return False
        pos = event.position()
        handle = self._crop_hit_test(pos.x(), pos.y())
        if handle is None and self._crop_effect is not None:
            if self._crop_boundary_hit_test(pos.x(), pos.y()) is not None:
                # An inactive Crop entry keeps its outline so the user can see
                # it in the stack, but it cannot be dragged here: the gesture is
                # refused explicitly instead of silently moving the object.
                self.crop_drag_refused.emit(CROP_DRAG_INACTIVE)
                return True
        if handle is not None:
            # The Crop handles take priority over the composition frame: the
            # explicit Crop entry selection is what this drag edits.
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            if self._nudge_active:
                self._cancel_nudge()
            if self._drag_mode is not None:
                self._cancel_composition_drag()
            self._cancel_canvas_gesture()
            self._crop_handle = handle
            self._crop_draft = None
            self.crop_drag_changed.emit(True)
            self.update()
            return True
        hit = self._hit_test(pos.x(), pos.y())
        if hit is None or hit[0] != "corner":
            return False
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if self._nudge_active:
            # A new pointer gesture ends the pending keyboard draft without
            # committing it, so the two gesture owners never mix.
            self._cancel_nudge()
        self._cancel_canvas_gesture()
        self._drag_mode, self._drag_corner = hit
        self._drag_origin_transform = projection.transform
        self._draft_transform = projection.transform
        self._snap_edges = ()
        self._drag_pointer_display = self._widget_to_display(pos.x(), pos.y())
        self.composition_drag_changed.emit(True)
        self.update()
        return True

    def mouseMoveEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        if self._crop_handle is not None:
            self._move_crop_drag(event)
            return
        if self._canvas_drag == "marquee":
            pos = event.position()
            self._marquee_current_display = self._widget_to_display(
                pos.x(), pos.y()
            )
            self.update()
            return
        if self._canvas_pending is not None:
            self._pending_canvas_press_moved(event)
            return
        if self._canvas_drag is not None:
            self._move_canvas_gesture(event)
            return
        projection = self._compositing_projection
        if self._drag_mode is None or projection is None:
            self._update_canvas_hover(event)
            super().mouseMoveEvent(event)
            return
        self._move_composition_drag(event, projection)

    def _move_composition_drag(
        self, event: QEvent, projection: ClipCompositingEditorProjection
    ) -> None:
        """Update one in-flight single-Clip composition drag draft.

        The candidate is always derived from the gesture origin and the whole
        pointer delta (or the pointer's absolute distance for a corner), never
        from the previously snapped frame, so a boundary cannot accumulate
        drift. Snapping only rewrites the presentation draft: it never writes
        Project, history, revision or dirty, and the release still emits the one
        commit the gesture would have emitted without it.
        """

        pos = event.position()
        display_x, display_y = self._widget_to_display(pos.x(), pos.y())
        origin = self._drag_origin_transform
        assert origin is not None
        try:
            if self._drag_mode == "body":
                origin_pointer = self._drag_pointer_display
                assert origin_pointer is not None
                delta_x = display_x - origin_pointer[0]
                delta_y = display_y - origin_pointer[1]
                raw = replace(
                    origin,
                    position_x=(
                        origin.position_x + display_delta_to_fraction(delta_x)
                    ),
                    position_y=(
                        origin.position_y + display_delta_to_fraction(delta_y)
                    ),
                )
            else:
                assert self._drag_corner is not None
                scale = rectangle_scale_from_corner(
                    projection,
                    corner_index=self._drag_corner,
                    display_x=display_x,
                    display_y=display_y,
                )
                raw = replace(origin, scale=scale)
        except CoreError:
            # Invalid drafts cancel the whole gesture, including any earlier
            # valid movement. A later release must not commit a partial draft.
            self._cancel_composition_drag()
            return
        snapped = self._snap_draft(projection, raw)
        self._draft_transform = snapped.transform
        self._snap_edges = snapped.edges
        self.update()

    def _snap_draft(
        self, projection: ClipCompositingEditorProjection, raw: ClipTransform
    ) -> CanvasEdgeSnap:
        """Apply canvas-edge snapping to one raw pointer candidate.

        The two logical-pixel thresholds are converted with this widget's own
        display mapping (widget pixels per canvas display pixel), so the felt
        distance is the same at every monitor zoom and DPI and the values never
        become project pixels. A translate gesture may snap both axes; a corner
        scale gesture keeps its single uniform scale degree of freedom and can
        therefore align at most one edge.
        """

        scale, _ = self._display_scale()
        if scale <= 0.0:
            return CanvasEdgeSnap(raw, ())
        enter_display = CANVAS_SNAP_ENTER_PIXELS / scale
        exit_display = CANVAS_SNAP_EXIT_PIXELS / scale
        if self._drag_mode == "body":
            return snap_transform_to_canvas_edges(
                projection,
                candidate=raw,
                retained_edges=self._snap_edges,
                enter_display=enter_display,
                exit_display=exit_display,
            )
        retained = self._snap_edges[0] if len(self._snap_edges) == 1 else None
        return snap_scale_to_canvas_edges(
            projection,
            candidate=raw,
            retained_edge=retained,
            enter_display=enter_display,
            exit_display=exit_display,
        )

    def mouseReleaseEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        if self._crop_handle is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self._release_crop_drag()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            if self._canvas_pending is not None:
                self._finish_canvas_pending_click()
                event.accept()
                return
            if self._release_canvas_gesture(event):
                return
        if self._drag_mode is None:
            super().mouseReleaseEvent(event)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        projection = self._compositing_projection
        draft = self._draft_transform
        origin = self._drag_origin_transform
        clip_id = None if projection is None else projection.clip_id
        self._drag_mode = None
        self._drag_corner = None
        self._draft_transform = None
        self._drag_origin_transform = None
        self._drag_pointer_display = None
        self._snap_edges = ()
        self.update()
        self.composition_drag_changed.emit(False)
        if (
            projection is not None
            and draft is not None
            and origin is not None
            and draft != origin
            and clip_id is not None
        ):
            # Release is the single commit boundary; drag only ever moved the UI
            # draft (Contract §9).
            self.composition_committed.emit(clip_id, draft)

    def keyPressEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        if (
            self._canvas_drag is not None
            and event.key() == Qt.Key.Key_Escape
        ):
            self._cancel_canvas_gesture()
            event.accept()
            return
        if (
            self._crop_handle is not None
            and event.key() == Qt.Key.Key_Escape
        ):
            self._cancel_crop_drag()
            return
        if (
            self._drag_mode is not None
            and event.key() == Qt.Key.Key_Escape
        ):
            self._cancel_composition_drag()
            return
        if (
            self._nudge_active
            and event.key() == Qt.Key.Key_Escape
        ):
            self._cancel_nudge()
            return
        if self._handle_nudge_key(event):
            return
        super().keyPressEvent(event)

    def _handle_nudge_key(self, event: QEvent) -> bool:
        """Nudge the selected Clip with the arrow keys while the canvas owns them.

        The gesture belongs to this control: each press only moves a
        presentation draft, Escape restores the accepted value, and the draft is
        committed through the same transform command as a frame drag once a held
        key rests. A Timeline or text field never reaches this path because it has
        its own focus, and a locked Track or an out-of-range draft drops the whole
        gesture with no command.
        """

        steps = {
            Qt.Key.Key_Left: (-1.0, 0.0),
            Qt.Key.Key_Right: (1.0, 0.0),
            Qt.Key.Key_Up: (0.0, -1.0),
            Qt.Key.Key_Down: (0.0, 1.0),
        }
        delta = steps.get(event.key())
        if delta is None:
            return False
        projection = self._compositing_projection
        if projection is None or projection.track_locked:
            return False
        if self._drag_mode is not None:
            return False
        if event.key() == Qt.Key.Key_Escape:
            return False
        step = (
            self._NUDGE_LARGE_STEP_DISPLAY
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            else self._NUDGE_STEP_DISPLAY
        )
        base = (
            self._draft_transform
            if self._nudge_active and self._draft_transform is not None
            else projection.transform
        )
        if not self._nudge_active:
            self._nudge_origin_transform = projection.transform
            self._nudge_active = True
            # The gesture owns Escape until it commits or is cancelled, exactly
            # like a frame drag, so the window-level Escape shortcut yields.
            self.composition_drag_changed.emit(True)
        try:
            self._draft_transform = replace(
                base,
                position_x=(
                    base.position_x
                    + display_delta_to_fraction(delta[0] * step)
                ),
                position_y=(
                    base.position_y
                    + display_delta_to_fraction(delta[1] * step)
                ),
            )
        except (TypeError, ValueError, CoreError):
            # An out-of-range nudge cancels the whole gesture, including any
            # earlier valid step; nothing is committed.
            self._cancel_nudge()
            return True
        self._nudge_timer.start()
        self.update()
        event.accept()
        return True

    def _commit_nudge(self) -> None:
        """Commit the held-key nudge once, as one history transaction."""

        if not self._nudge_active:
            return
        projection = self._compositing_projection
        draft = self._draft_transform
        origin = self._nudge_origin_transform
        self._nudge_active = False
        self._nudge_origin_transform = None
        self._draft_transform = None
        self.update()
        self.composition_drag_changed.emit(False)
        if (
            projection is None
            or draft is None
            or origin is None
            or draft == origin
        ):
            return
        self.composition_committed.emit(projection.clip_id, draft)

    def _cancel_nudge(self) -> None:
        """Drop the arrow-key draft and restore the accepted transform."""

        self._nudge_timer.stop()
        was_active = self._nudge_active
        self._nudge_active = False
        self._nudge_origin_transform = None
        if was_active:
            self._draft_transform = None
            self.update()
            self.composition_drag_changed.emit(False)

    def is_nudging(self) -> bool:
        """True while an arrow-key draft is pending its single commit."""

        return self._nudge_active

    def set_preview_transform(self, transform: object) -> None:
        """Preview one Inspector slider candidate without writing a value.

        The overlay shows exactly what the accepted Project would look like with
        that transform; the draft belongs to the panel that produced it and is
        cleared on release, cancel or any target/revision change.
        """

        if transform == self._draft_transform:
            return
        self._draft_transform = transform
        self.update()

    def clear_preview_transform(self) -> None:
        self.set_preview_transform(None)

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802
        self._cancel_composition_drag()
        self._cancel_nudge()
        self._cancel_crop_drag()
        self._cancel_canvas_gesture()
        super().hideEvent(event)

    def _update_canvas_hover(self, event: QEvent) -> None:
        """Highlight the topmost object under a moving pointer."""

        selection = self._canvas_selection
        if selection is None:
            if self._hover_clip_id is not None:
                self._hover_clip_id = None
                self.update()
            return
        pos = event.position()
        display_x, display_y = self._widget_to_display(pos.x(), pos.y())
        hit = canvas_hit_test(selection, display_x, display_y)
        hovered = None if hit is None else hit.clip_id
        if hovered != self._hover_clip_id:
            self._hover_clip_id = hovered
            self.update()

    def _move_crop_drag(self, event: QEvent) -> None:
        """Publish one visual Crop candidate as the Clip's monitor draft."""

        projection = self._compositing_projection
        effect = self._crop_effect
        handle = self._crop_handle
        if projection is None or effect is None or handle is None:
            self._cancel_crop_drag()
            return
        pos = event.position()
        display_x, display_y = self._widget_to_display(pos.x(), pos.y())
        candidate = crop_insets_from_display_point(
            projection,
            effect.params,
            handle=handle,
            display_x=display_x,
            display_y=display_y,
        )
        if isinstance(candidate, str):
            # An illegal crop window is refused explicitly: the whole gesture
            # is dropped and nothing is previewed or committed.
            self._cancel_crop_drag()
            self.crop_drag_refused.emit(CROP_DRAG_INVALID)
            return
        if candidate == effect.params:
            if self._crop_draft is not None:
                self._crop_draft = None
                self.crop_params_previewed.emit(
                    projection.clip_id, effect.id, None
                )
            self.update()
            return
        if candidate != self._crop_draft:
            self._crop_draft = candidate
            self.crop_params_previewed.emit(
                projection.clip_id, effect.id, candidate
            )
        self.update()
        event.accept()

    def _release_crop_drag(self) -> None:
        """Commit one visual Crop gesture as a single history transaction."""

        projection = self._compositing_projection
        effect = self._crop_effect
        draft = self._crop_draft
        self._crop_handle = None
        self._crop_draft = None
        self.update()
        self.crop_drag_changed.emit(False)
        if projection is None or effect is None:
            return
        if draft is None or draft == effect.params:
            self.crop_params_previewed.emit(projection.clip_id, effect.id, None)
            return
        self.crop_params_committed.emit(
            projection.clip_id, effect.id, draft
        )

    def _cancel_composition_drag(self) -> None:
        was_dragging = self._drag_mode is not None
        self._drag_mode = None
        self._drag_corner = None
        self._draft_transform = None
        self._drag_origin_transform = None
        self._drag_pointer_display = None
        self._snap_edges = ()
        self.update()
        if was_dragging:
            self.composition_drag_changed.emit(False)


    # --- Canvas multi-selection (FXK-UC-003) ------------------------------

    def set_canvas_selection(
        self, selection: CanvasSelectionProjection | None
    ) -> None:
        """Bind the canvas view of the one selection owner, or clear it.

        ``selection`` is a read-only projection: which objects the current
        Program frame draws and which of them the accepted ``SelectionSummary``
        holds. Publishing a new one ends any in-flight gesture and reclaims its
        session-only draft, so a stale gesture can never commit to another
        Project revision or another object set.
        """

        if selection is not None and not isinstance(
            selection, CanvasSelectionProjection
        ):
            raise TypeError(
                "selection must be a CanvasSelectionProjection or None"
            )
        if selection == self._canvas_selection:
            return
        self._cancel_canvas_gesture()
        self._hover_clip_id = None
        self._canvas_selection = selection
        self.update()

    def canvas_selection(self) -> CanvasSelectionProjection | None:
        return self._canvas_selection

    def hover_clip_id(self) -> str | None:
        """Return the object the pointer currently highlights, if any."""

        return self._hover_clip_id

    def selected_canvas_objects(self) -> tuple[CanvasObject, ...]:
        selection = self._canvas_selection
        return () if selection is None else selection.selected_objects()

    def _canvas_group_active(self) -> bool:
        """True when the shared-boundary layer owns the pointer.

        Two or more selected video objects always use it. A selection of one
        video object also uses it when the single-Clip composition editor is
        not bound to that object - for example a video Clip plus an audio Clip,
        whose combined selection intentionally clears the single-Clip editor.
        """

        selected = self.selected_canvas_objects()
        if not selected:
            return False
        if len(selected) >= 2:
            return True
        projection = self._compositing_projection
        return projection is None or projection.clip_id != selected[0].clip_id

    def is_dragging_canvas_selection(self) -> bool:
        return self._canvas_drag is not None

    def canvas_marquee_active(self) -> bool:
        return self._canvas_drag == "marquee"

    def canvas_selection_draft(self) -> BatchTransformPlan | None:
        return self._canvas_plan

    def _drafted_canvas_object(
        self, canvas_object: CanvasObject
    ) -> CanvasObject:
        """Return one object with this gesture's candidate Transform applied."""

        plan = self._canvas_plan
        if plan is None:
            return canvas_object
        member = next(
            (
                item
                for item in plan.members
                if item.clip_id == canvas_object.clip_id
            ),
            None,
        )
        if member is None:
            return canvas_object
        return replace(
            canvas_object,
            projection=replace(
                canvas_object.projection, transform=member.preview
            ),
        )

    def _drafted_selection_objects(self) -> tuple[CanvasObject, ...]:
        return tuple(
            self._drafted_canvas_object(item)
            for item in self.selected_canvas_objects()
        )

    def _display_selection_bounds(
        self,
    ) -> tuple[float, float, float, float] | None:
        return canvas_selection_bounds(self._drafted_selection_objects())

    def _object_widget_points(
        self, canvas_object: CanvasObject
    ) -> tuple[tuple[float, float], ...]:
        return tuple(
            self._display_to_widget(x, y)
            for x, y in visible_quad_display(
                canvas_object.projection,
                local_time=canvas_object.local_time,
            )
        )

    def canvas_object_points(
        self, clip_id: object
    ) -> tuple[tuple[float, float], ...]:
        """Return one object's visible silhouette in widget pixels."""

        selection = self._canvas_selection
        if selection is None:
            return ()
        canvas_object = selection.object(str(clip_id))
        if canvas_object is None:
            return ()
        return self._object_widget_points(
            self._drafted_canvas_object(canvas_object)
        )

    def canvas_selection_frame_points(
        self,
    ) -> tuple[tuple[float, float], ...]:
        """Return the shared visible boundary corners in widget pixels."""

        bounds = self._display_selection_bounds()
        if bounds is None:
            return ()
        left, top, right, bottom = bounds
        return tuple(
            self._display_to_widget(x, y)
            for x, y in (
                (left, top),
                (right, top),
                (right, bottom),
                (left, bottom),
            )
        )

    def canvas_selection_handle_points(
        self,
    ) -> tuple[tuple[str, float, float], ...]:
        """Return the shared-boundary handles (four corners plus rotation)."""

        bounds = self._display_selection_bounds()
        if bounds is None:
            return ()
        left, top, right, bottom = bounds
        corners = {
            "top_left": (left, top),
            "top_right": (right, top),
            "bottom_right": (right, bottom),
            "bottom_left": (left, bottom),
        }
        points: list[tuple[str, float, float]] = []
        for name in self._GROUP_HANDLE_NAMES:
            if name == "rotate":
                x, y = self._display_to_widget((left + right) / 2.0, top)
                points.append((name, x, y - self._ROTATE_HANDLE_OFFSET))
                continue
            x, y = self._display_to_widget(*corners[name])
            points.append((name, x, y))
        return tuple(points)

    def canvas_marquee_points(self) -> tuple[tuple[float, float], ...]:
        """Return the in-flight marquee rectangle corners in widget pixels."""

        origin = self._marquee_origin_display
        current = self._marquee_current_display
        if origin is None or current is None:
            return ()
        left, right = sorted((origin[0], current[0]))
        top, bottom = sorted((origin[1], current[1]))
        return tuple(
            self._display_to_widget(x, y)
            for x, y in (
                (left, top),
                (right, top),
                (right, bottom),
                (left, bottom),
            )
        )

    def _group_handle_hit_test(self, x: float, y: float) -> str | None:
        for name, hx, hy in self.canvas_selection_handle_points():
            radius = self._GROUP_HANDLE_RADIUS + 3
            if (hx - x) ** 2 + (hy - y) ** 2 <= radius**2:
                return name
        return None

    def _group_body_hit(self, x: float, y: float) -> bool:
        bounds = self._display_selection_bounds()
        if bounds is None:
            return False
        display_x, display_y = self._widget_to_display(x, y)
        return (
            min(bounds[0], bounds[2]) <= display_x <= max(bounds[0], bounds[2])
            and min(bounds[1], bounds[3])
            <= display_y
            <= max(bounds[1], bounds[3])
        )

    def _press_canvas_selection(self, event: QEvent) -> bool:
        """Arbitrate one press between selection and a transform gesture.

        Priority is explicit and never order dependent:

        1. shared-boundary corner/rotation handles start one batch gesture;
        2. a press on a **different** object than the current selection always
           publishes the selection intent - the topmost object wins, so a
           selected object underneath never steals the click;
        3. a press on empty canvas starts a marquee;
        4. a press inside the current selection's transform surface (the single
           Clip's composition-frame body or the multi-object shared boundary)
           is resolved on release: a click still changes the selection, and only
           movement past the drag threshold starts the matching drag.

        Nothing here writes Project state.
        """

        selection = self._canvas_selection
        projection = self._compositing_projection
        if selection is None and projection is None:
            return False
        pos = event.position()
        display_x, display_y = self._widget_to_display(pos.x(), pos.y())
        additive = bool(
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        )
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if self._nudge_active:
            self._cancel_nudge()
        if self._drag_mode is not None:
            self._cancel_composition_drag()
        self._cancel_canvas_gesture()
        group_active = self._canvas_group_active()
        if group_active:
            bounds = self._display_selection_bounds()
            handle = self._group_handle_hit_test(pos.x(), pos.y())
            if handle is not None and bounds is not None:
                self._begin_canvas_gesture(
                    "rotate" if handle == "rotate" else "scale",
                    handle=handle,
                    pivot=(
                        (bounds[0] + bounds[2]) / 2.0,
                        (bounds[1] + bounds[3]) / 2.0,
                    ),
                    pressed=(display_x, display_y),
                )
                return True
        hit = (
            None
            if selection is None
            else canvas_hit_test(selection, display_x, display_y)
        )
        selected_ids = (
            () if selection is None else selection.selected_clip_ids
        )
        single_body = False
        if projection is not None:
            frame_hit = self._hit_test(pos.x(), pos.y())
            single_body = frame_hit is not None and frame_hit[0] == "body"
        group_body = group_active and self._group_body_hit(
            pos.x(), pos.y()
        )
        if not (single_body or group_body):
            if hit is not None:
                self.canvas_object_clicked.emit(hit.clip_id, additive)
                return True
            self._marquee_origin_display = (display_x, display_y)
            self._marquee_current_display = None
            self._marquee_additive = additive
            self._canvas_drag = "marquee"
            self.composition_drag_changed.emit(True)
            self.update()
            return True
        # Inside a transform surface: the topmost object still decides.
        if hit is not None and hit.clip_id not in selected_ids:
            self.canvas_object_clicked.emit(hit.clip_id, additive)
            return True
        pending_hit = None
        if hit is not None:
            pending_hit = hit.clip_id
        elif single_body and projection is not None:
            # No canvas object under the pointer yet: the selected Clip owns the
            # frame, so a click keeps toggling exactly that Clip.
            pending_hit = projection.clip_id
        self._canvas_pending = "translate" if group_active else "single"
        self._canvas_pending_hit = pending_hit
        self._canvas_pending_additive = additive
        self._canvas_pivot = (
            None
            if not group_active or bounds is None
            else ((bounds[0] + bounds[2]) / 2.0, (bounds[1] + bounds[3]) / 2.0)
        )
        self._canvas_press_display = (display_x, display_y)
        self._canvas_press_widget = (pos.x(), pos.y())
        return True

    def _pending_canvas_press_moved(self, event: QEvent) -> bool:
        """Turn a pending press into the matching drag once it moves."""

        pressed = self._canvas_press_widget
        if pressed is None:
            self._cancel_canvas_gesture()
            return False
        pos = event.position()
        if math.hypot(pos.x() - pressed[0], pos.y() - pressed[1]) < (
            self._MARQUEE_DRAG_PIXELS
        ):
            return True
        kind = self._canvas_pending
        pivot = self._canvas_pivot
        pressed_display = self._canvas_press_display or (0.0, 0.0)
        self._canvas_pending = None
        self._canvas_pending_hit = None
        self._canvas_pending_additive = False
        self._canvas_press_widget = None
        if kind == "single":
            projection = self._compositing_projection
            if projection is None:
                self._cancel_canvas_gesture()
                return True
            self._drag_mode = "body"
            self._drag_corner = None
            self._drag_origin_transform = projection.transform
            self._draft_transform = projection.transform
            self._snap_edges = ()
            self._drag_pointer_display = pressed_display
            self.composition_drag_changed.emit(True)
            self.update()
            self._move_composition_drag(event, projection)
            return True
        self._begin_canvas_gesture(
            "translate",
            handle=None,
            pivot=pivot or (0.0, 0.0),
            pressed=pressed_display,
        )
        self._move_canvas_gesture(event)
        return True

    def _finish_canvas_pending_click(self) -> None:
        """Resolve a press that never became a drag as one selection click.

        A click on empty space inside the selection's own surface clears the
        selection (Shift keeps it); a click on a member publishes the same
        toggle/replace intent as any other canvas click, so the one selection
        owner stays authoritative.
        """

        additive = self._canvas_pending_additive
        hit_clip_id = self._canvas_pending_hit
        self._clear_canvas_pending()
        if hit_clip_id is None:
            if not additive:
                self.canvas_marquee_selected.emit((), False)
            return
        self.canvas_object_clicked.emit(hit_clip_id, additive)

    def _clear_canvas_pending(self) -> None:
        self._canvas_pending = None
        self._canvas_pending_hit = None
        self._canvas_pending_additive = False
        self._canvas_press_widget = None
        self._canvas_press_display = None
        self._canvas_pivot = None

    def _begin_canvas_gesture(
        self,
        kind: str,
        *,
        handle: str | None,
        pivot: tuple[float, float],
        pressed: tuple[float, float],
    ) -> None:
        self._canvas_drag = kind
        self._canvas_handle = handle
        self._canvas_pivot = pivot
        self._canvas_press_display = pressed
        self._canvas_plan = None
        offset_x = pressed[0] - pivot[0]
        offset_y = pressed[1] - pivot[1]
        self._canvas_press_distance = math.hypot(offset_x, offset_y)
        self._canvas_press_angle = math.degrees(math.atan2(offset_y, offset_x))
        self.composition_drag_changed.emit(True)
        self.update()

    def _move_canvas_gesture(self, event: QEvent) -> None:
        selection = self._canvas_selection
        pivot = self._canvas_pivot
        pressed = self._canvas_press_display
        kind = self._canvas_drag
        if (
            selection is None
            or pivot is None
            or pressed is None
            or kind is None
        ):
            self._cancel_canvas_gesture()
            return
        pos = event.position()
        display_x, display_y = self._widget_to_display(pos.x(), pos.y())
        gesture = self._gesture_for_drag(display_x, display_y)
        if isinstance(gesture, str):
            self._cancel_canvas_gesture()
            self.batch_transform_refused.emit(gesture)
            return
        plan = plan_batch_transform(selection, gesture)
        if isinstance(plan, str):
            self._cancel_canvas_gesture()
            self.batch_transform_refused.emit(plan)
            return
        if plan.is_empty:
            if self._canvas_plan is not None:
                self._canvas_plan = None
                self.batch_transform_previewed.emit(None)
            self.update()
            return
        if plan == self._canvas_plan:
            return
        self._canvas_plan = plan
        self.batch_transform_previewed.emit(
            MonitorVideoTransformSetDraft(
                tuple(
                    MonitorClipTransformDraft(
                        member.clip_id, member.preview
                    )
                    for member in plan.members
                )
            )
        )
        self.update()

    def _gesture_for_drag(self, display_x: float, display_y: float) -> object:
        pivot = self._canvas_pivot
        pressed = self._canvas_press_display
        if pivot is None or pressed is None:
            return BATCH_TRANSFORM_DEGENERATE_GESTURE
        if self._canvas_drag == "translate":
            return BatchTranslateGesture(
                display_delta_to_fraction(display_x - pressed[0]),
                display_delta_to_fraction(display_y - pressed[1]),
            )
        offset_x = display_x - pivot[0]
        offset_y = display_y - pivot[1]
        if self._canvas_drag == "rotate":
            reference = self._canvas_press_angle
            if reference is None:
                return BATCH_TRANSFORM_DEGENERATE_GESTURE
            angle = math.degrees(math.atan2(offset_y, offset_x))
            return BatchRotateGesture(
                display_delta_to_fraction(angle - reference)
            )
        reference_distance = self._canvas_press_distance
        if reference_distance is None or reference_distance <= 0.0:
            return BATCH_TRANSFORM_DEGENERATE_GESTURE
        factor = math.hypot(offset_x, offset_y) / reference_distance
        if factor <= 0.0:
            return BATCH_TRANSFORM_DEGENERATE_GESTURE
        return BatchScaleGesture(display_delta_to_fraction(factor))

    def _release_canvas_gesture(self, event: QEvent) -> bool:
        kind = self._canvas_drag
        if kind is None:
            return False
        if kind == "marquee":
            self._finish_canvas_marquee()
            return True
        plan = self._canvas_plan
        self._canvas_drag = None
        self._canvas_handle = None
        self._canvas_plan = None
        self._canvas_pivot = None
        self._canvas_press_display = None
        self._canvas_press_distance = None
        self._canvas_press_angle = None
        self.composition_drag_changed.emit(False)
        self.update()
        self.batch_transform_previewed.emit(None)
        if plan is not None and not plan.is_empty:
            self.batch_transform_committed.emit(plan)
        event.accept()
        return True

    def _finish_canvas_marquee(self) -> None:
        selection = self._canvas_selection
        origin = self._marquee_origin_display
        current = self._marquee_current_display
        additive = self._marquee_additive
        self._canvas_drag = None
        self._marquee_origin_display = None
        self._marquee_current_display = None
        self._marquee_additive = False
        self.composition_drag_changed.emit(False)
        self.update()
        if selection is None or origin is None:
            return
        if current is None:
            if not additive:
                self.canvas_marquee_selected.emit((), False)
            return
        scale, _ = self._display_scale()
        if (
            math.hypot(current[0] - origin[0], current[1] - origin[1])
            * scale
            < self._MARQUEE_DRAG_PIXELS
        ):
            if not additive:
                self.canvas_marquee_selected.emit((), False)
            return
        left, right = sorted((origin[0], current[0]))
        top, bottom = sorted((origin[1], current[1]))
        matches = canvas_marquee_selection(
            selection, left=left, top=top, right=right, bottom=bottom
        )
        self.canvas_marquee_selected.emit(matches, additive)

    def _cancel_canvas_gesture(self) -> None:
        active = self._canvas_drag is not None
        had_draft = self._canvas_plan is not None
        self._clear_canvas_pending()
        self._canvas_drag = None
        self._canvas_handle = None
        self._canvas_plan = None
        self._canvas_pivot = None
        self._canvas_press_display = None
        self._canvas_press_distance = None
        self._canvas_press_angle = None
        self._marquee_origin_display = None
        self._marquee_current_display = None
        self._marquee_additive = False
        if had_draft:
            self.batch_transform_previewed.emit(None)
        if active:
            self.composition_drag_changed.emit(False)
            self.update()

    def _paint_canvas_selection(
        self, painter: QPainter, canvas_box: QRect
    ) -> None:
        selection = self._canvas_selection
        if selection is None or canvas_box.isEmpty():
            return
        scale, _ = self._display_scale(canvas_box)
        if scale <= 0.0:
            return
        selected = self._drafted_selection_objects()
        group_active = self._canvas_group_active()
        hovered = selection.object(self._hover_clip_id or "")
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if group_active:
            pen = painter.pen()
            pen.setColor(QColor(120, 190, 255))
            pen.setWidthF(1.2)
            pen.setStyle(Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for canvas_object in selected:
                points = self._object_widget_points(canvas_object)
                if points:
                    painter.drawPolygon(
                        QPolygonF([QPointF(x, y) for x, y in points])
                    )
        elif hovered is not None and hovered.clip_id not in (
            selection.selected_clip_ids
        ):
            pen = painter.pen()
            pen.setColor(QColor(190, 190, 190))
            pen.setWidthF(1.0)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            points = self._object_widget_points(hovered)
            if points:
                painter.drawPolygon(
                    QPolygonF([QPointF(x, y) for x, y in points])
                )
        if group_active:
            frame = self.canvas_selection_frame_points()
            if frame:
                pen = painter.pen()
                pen.setColor(QColor(120, 190, 255))
                pen.setWidthF(1.5)
                pen.setStyle(Qt.PenStyle.DashLine)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPolygon(
                    QPolygonF([QPointF(x, y) for x, y in frame])
                )
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(120, 190, 255))
                for name, x, y in self.canvas_selection_handle_points():
                    if name == "rotate":
                        painter.drawEllipse(
                            QPointF(x, y),
                            self._GROUP_HANDLE_RADIUS,
                            self._GROUP_HANDLE_RADIUS,
                        )
                        continue
                    painter.drawRect(
                        QRectF(
                            x - self._GROUP_HANDLE_RADIUS / 2.0,
                            y - self._GROUP_HANDLE_RADIUS / 2.0,
                            self._GROUP_HANDLE_RADIUS,
                            self._GROUP_HANDLE_RADIUS,
                        )
                    )
        painter.restore()

    def _paint_marquee(self, painter: QPainter) -> None:
        points = self.canvas_marquee_points()
        if not points:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        pen = painter.pen()
        pen.setColor(QColor(120, 190, 255))
        pen.setWidthF(1.0)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(QColor(120, 190, 255, 40))
        painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        painter.restore()


class _RecordRangeBar(QWidget):
    """Session-only visual band for the Program/Timeline record In/Out range.

    This is a projection of the record range session state, never Project
    truth; it paints the marked range against the current program duration.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-preview-record-bar")
        self.setAccessibleName(self.tr("Record range"))
        self.setFixedHeight(_PREVIEW_RECORD_BAR_HEIGHT)
        self._duration = Time.zero()
        self._in_time: Time | None = None
        self._out_time: Time | None = None
        self._grid_color: QColor | None = None
        self._range_color: QColor | None = None
        self._mark_color: QColor | None = None

    def set_semantic_tokens(
        self,
        tokens: _SemanticThemeTokens | None,
    ) -> None:
        """Consume the one theme owner projection; never hard-code colors."""

        if tokens is None:
            self._grid_color = None
            self._range_color = None
            self._mark_color = None
        else:
            self._grid_color = QColor(tokens.timeline_grid)
            self._range_color = QColor(tokens.selection)
            self._mark_color = QColor(tokens.text_secondary)
        self.update()

    def set_projection(
        self,
        *,
        duration: Time,
        in_time: Time | None,
        out_time: Time | None,
    ) -> None:
        self._duration = duration
        self._in_time = in_time
        self._out_time = out_time
        self.update()

    def _x_for(self, time: Time) -> int:
        total = self._duration.to_fraction()
        if total <= 0:
            return 0
        fraction = time.to_fraction() / total
        if fraction < 0:
            fraction = Fraction(0)
        if fraction > 1:
            fraction = Fraction(1)
        return int(self.width() * fraction)

    def paintEvent(self, event: QEvent) -> None:  # noqa: N802 - Qt override
        grid = self._grid_color
        if grid is None:
            return
        painter = QPainter(self)
        painter.fillRect(self.rect(), grid)
        if (
            self._in_time is not None
            and self._out_time is not None
            and self._range_color is not None
        ):
            left = self._x_for(self._in_time)
            right = self._x_for(self._out_time)
            painter.fillRect(
                left,
                0,
                max(1, right - left),
                self.height(),
                self._range_color,
            )
        if self._mark_color is not None:
            for mark in (self._in_time, self._out_time):
                if mark is not None:
                    painter.fillRect(
                        self._x_for(mark),
                        0,
                        2,
                        self.height(),
                        self._mark_color,
                    )
        painter.end()



class _KeyframeDot(QToolButton):
    """One animatable parameter's inline keyframe entry in the Inspector.

    The dot is a *view* of the Clip-owned keyframe state plus an intent source:
    what it renders comes from the same ``ClipKeyframeProjection`` the keyframe
    panel and the Timeline parameter lane consume, and every activation is
    routed by the Workspace to the existing keyframe commands. It never writes
    Project state, never samples the playhead itself and never creates a
    keyframe as a side effect of editing a value.

    Four states stay visually distinct: not animated (outline), animated with no
    point on this frame (half filled), animated with a point on this frame
    (filled), and not editable (disabled: no animation target or locked Track).
    """

    #: ``(parameter, keyframe_id | None)`` — a point id means delete, else add.
    toggle_requested = Signal(object, object)
    navigate_requested = Signal(object, bool)
    reset_requested = Signal(object)
    parameter_selected = Signal(object)

    STATE_NONE = "none"
    STATE_ANIMATED = "animated"
    STATE_ON_KEYFRAME = "on_keyframe"

    _GLYPHS = {
        STATE_NONE: "◇",
        STATE_ANIMATED: "◈",
        STATE_ON_KEYFRAME: "◆",
    }

    def __init__(
        self,
        parameter: object,
        label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._parameter = parameter
        self._label = label
        self._state = self.STATE_NONE
        self._editable = False
        self._track_editable = True
        self._keyframe_id: str | None = None
        self._has_previous = False
        self._has_next = False
        self._keyframe_menu: object | None = None
        self.setObjectName(f"movix-preview-keyframe-dot-{label_key(parameter)}")
        self.setText(self._GLYPHS[self.STATE_NONE])
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedWidth(16)
        self.setMinimumWidth(16)
        self.setMaximumWidth(16)
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self.setProperty("movixKeyframeState", self.STATE_NONE)
        self.clicked.connect(self._toggle)
        self._refresh_text()
        self.setEnabled(False)

    @property
    def parameter(self) -> object:
        return self._parameter

    @property
    def keyframe_state(self) -> str:
        return self._state

    @property
    def current_keyframe_id(self) -> str | None:
        return self._keyframe_id

    def set_parameter_state(
        self,
        state: KeyframeParameterProjection | None,
        *,
        editable: bool,
    ) -> None:
        """Adopt one parameter projection plus the current editability."""

        self._editable = bool(editable) and state is not None
        if state is None:
            self._state = self.STATE_NONE
            self._keyframe_id = None
            self._has_previous = False
            self._has_next = False
        else:
            self._keyframe_id = state.current_keyframe_id
            if state.is_on_keyframe:
                self._state = self.STATE_ON_KEYFRAME
            elif state.is_animated:
                self._state = self.STATE_ANIMATED
            else:
                self._state = self.STATE_NONE
            self._has_previous = state.has_previous
            self._has_next = state.has_next
        self.setProperty("movixKeyframeState", self._state)
        self.setEnabled(self._editable and self._track_editable)
        self._refresh_text()
        self.style().unpolish(self)
        self.style().polish(self)

    def set_track_editable(self, editable: bool) -> None:
        """Fold the Track lock / target availability into the entry state."""

        self._track_editable = bool(editable)
        self.setEnabled(self._editable and self._track_editable)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        """The entry is a fixed 20px glyph, not a text button."""

        return QSize(16, 22)

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return QSize(16, 22)

    def _refresh_text(self) -> None:
        self.setText(self._GLYPHS[self._state])
        self.setAccessibleName(self._accessible_text())
        self.setToolTip(self._tooltip_text())

    def _accessible_text(self) -> str:
        state_text = {
            self.STATE_NONE: self.tr("no keyframes"),
            self.STATE_ANIMATED: self.tr("animated, no keyframe on this frame"),
            self.STATE_ON_KEYFRAME: self.tr("keyframe on this frame"),
        }[self._state]
        return self.tr("Keyframe for {parameter}: {state}").format(
            parameter=self._label, state=state_text
        )

    def _tooltip_text(self) -> str:
        if not (self._editable and self._track_editable):
            return self.tr(
                "Keyframes are unavailable: select one video Clip on an "
                "unlocked track."
            )
        if self._state == self.STATE_ON_KEYFRAME:
            return self.tr(
                "This frame has a keyframe for {parameter}. Click to delete it; "
                "right-click for previous/next navigation and reset."
            ).format(parameter=self._label)
        if self._state == self.STATE_ANIMATED:
            return self.tr(
                "{parameter} is animated and this frame has no keyframe. Click "
                "to add one at the current time."
            ).format(parameter=self._label)
        return self.tr(
            "Click to add the first keyframe of {parameter} at the current "
            "time."
        ).format(parameter=self._label)

    def _toggle(self) -> None:
        if not self._editable:
            return
        self.parameter_selected.emit(self._parameter)
        # A point on this frame means the click removes it; otherwise the click
        # adds a point holding the current evaluated value.
        self.toggle_requested.emit(self._parameter, self._keyframe_id)

    def contextMenuEvent(self, event: QEvent) -> None:  # noqa: N802
        """Offer per-parameter keyframe navigation without a second owner.

        The menu is a non-blocking popup of the existing keyframe intents; it
        owns no state and closes with the entry, Escape or a click elsewhere.
        """

        if not (self._editable and self._track_editable):
            event.ignore()
            return
        self.parameter_selected.emit(self._parameter)
        menu = QMenu(self)
        menu.setObjectName(f"{self.objectName()}-menu")
        add_action = menu.addAction(
            self.tr("Delete keyframe")
            if self._state == self.STATE_ON_KEYFRAME
            else self.tr("Add keyframe")
        )
        menu.addSeparator()
        previous_action = menu.addAction(self.tr("Previous keyframe"))
        previous_action.setEnabled(self._has_previous)
        next_action = menu.addAction(self.tr("Next keyframe"))
        next_action.setEnabled(self._has_next)
        menu.addSeparator()
        reset_action = menu.addAction(self.tr("Reset animation…"))
        reset_action.setEnabled(self._state != self.STATE_NONE)

        def _on_triggered(chosen: object) -> None:
            if chosen is add_action:
                self.toggle_requested.emit(self._parameter, self._keyframe_id)
            elif chosen is previous_action:
                self.navigate_requested.emit(self._parameter, False)
            elif chosen is next_action:
                self.navigate_requested.emit(self._parameter, True)
            elif chosen is reset_action:
                self.reset_requested.emit(self._parameter)

        menu.triggered.connect(_on_triggered)
        menu.aboutToHide.connect(menu.deleteLater)
        self._keyframe_menu = menu
        menu.popup(event.globalPos())
        event.accept()


def label_key(parameter: object) -> str:
    """Return the stable object-name token of one animatable parameter."""

    value = getattr(parameter, "value", None)
    return str(value if isinstance(value, str) else parameter)


class _ClipCompositingPanel(QWidget):
    """Transform / Opacity / blend-mode editor bound to the current revision.

    Every numeric field is parsed to an exact :class:`~fractions.Fraction` and
    the blend selector offers only the four closed Core tokens; the panel only
    emits intent, it never writes Project state. A parse or range failure
    reverts the field to the current Project value and emits nothing. A locked
    Track disables every control and shows the stable lock reason instead of
    silently dropping the submission.
    """

    transform_committed = Signal(object, object)
    opacity_committed = Signal(object, object)
    mirror_committed = Signal(object, object)
    # Clip time map intent (Timeline TE-UC-001/TE-UC-002): one exact positive
    # speed, or one freeze insertion with the user's duration at the playhead.
    speed_committed = Signal(object, object)
    freeze_requested = Signal(object, object)
    blend_mode_committed = Signal(object, object)
    monitor_zoom_changed = Signal(float)
    # One slider gesture reports its candidate transform so the Program canvas
    # can preview it through the existing presentation-only draft channel. It
    # never writes a Project value.
    transform_previewed = Signal(object)
    # One slider gesture reports its candidate value as the session-only
    # monitor parameter draft of this Clip, so the Program monitor shows the
    # real pixels before the field's single commit.
    parameter_draft_previewed = Signal(object)
    # True while a Program-monitor gesture (frame drag or numeric slider) owns
    # Escape, so the window-level Escape shortcut yields to it.
    gesture_active = Signal(bool)
    # Inline keyframe entries reuse the existing keyframe commands: the Workspace
    # routes them to the same handlers the keyframe panel and lane use.
    keyframe_toggle_requested = Signal(object, object)
    keyframe_navigate_requested = Signal(object, bool)
    keyframe_reset_requested = Signal(object)
    keyframe_parameter_selected = Signal(object)
    # One of the six single-object canvas alignments.
    alignment_requested = Signal(object)
    # One explicit frame-size intent for the bound Clip: ``ClipFitMode``.
    frame_size_requested = Signal(object)

    _FIELD_OBJECT_NAMES = {
        "position_x": "movix-preview-transform-x",
        "position_y": "movix-preview-transform-y",
        "scale": "movix-preview-transform-scale",
        "rotation_degrees_cw": "movix-preview-transform-rotation",
    }
    # Slider ranges mirror the Core bounds of each parameter; the field still
    # validates, so an out-of-range draft is reverted by the owning control.
    _SLIDER_RANGES = {
        "position_x": (-2000.0, 2000.0, 400),
        "position_y": (-2000.0, 2000.0, 400),
        "scale": (0.01, 4.0, 399),
        "rotation_degrees_cw": (-180.0, 180.0, 360),
    }
    # The slider works in opacity units (0..1) so its position always matches
    # the field's own value; only the displayed text is a percentage.
    _OPACITY_SLIDER_RANGE = (0.0, 1.0, 100)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-preview-compositing")
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self._projection: ClipCompositingEditorProjection | None = None
        self._keyframe_projection: ClipKeyframeProjection | None = None
        self._blend_feedback_text = ""
        self._mirror_feedback_text = ""
        self._time_feedback_text = ""
        self._fields: dict[str, QLineEdit] = {}
        # Last (project_revision, projected text) published per numeric field,
        # plus the exact target identity those publishes belong to. A repeated
        # projection of the same target at the same revision is not allowed to
        # overwrite a value the user is still editing; another Clip/Sequence, a
        # revision change or an explicit discard always adopts the projected
        # value and drops the stale draft.
        self._published_fields: dict[str, tuple[int, str]] = {}
        self._published_target: tuple[str, str] | None = None
        # The exact (Clip, revision) the currently published monitor draft
        # belongs to. A republished accepted value clears the draft instead of
        # leaving a stale monitor value behind.
        self._draft_binding: tuple[str, int] | None = None
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        # A tight rhythm keeps the four columns (keyframe entry, caption,
        # numeric editor, slider) inside the 360px minimum Inspector.
        layout.setSpacing(2)
        layout.setSizeConstraint(QGridLayout.SizeConstraint.SetNoConstraint)
        # Column 0 carries the inline keyframe entry, 1 the caption, 2 the
        # numeric editor and 3 the slider that absorbs the remaining width.
        layout.setColumnStretch(3, 1)
        self._keyframe_dots: dict[str, _KeyframeDot] = {}
        self._sliders: dict[str, _InspectorSliderField] = {}
        position_dot = self._add_keyframe_dot(
            layout, 0, AnimatableParameter.POSITION, self.tr("Position")
        )
        position_caption = QLabel(self.tr("Position"), self)
        position_caption.setMinimumWidth(0)
        position_caption.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        layout.addWidget(position_caption, 0, 1)
        first_row = 1
        for offset, (field_name, label) in enumerate(
            (
                ("position_x", "X"),
                ("position_y", "Y"),
                ("scale", self.tr("Scale")),
                ("rotation_degrees_cw", self.tr("Rotation")),
            )
        ):
            row = first_row + offset
            if field_name not in ("position_x", "position_y"):
                parameter = (
                    AnimatableParameter.SCALE
                    if field_name == "scale"
                    else AnimatableParameter.ROTATION
                )
                self._add_keyframe_dot(layout, row, parameter, label)
            caption = QLabel(label, self)
            caption.setMinimumWidth(0)
            caption.setSizePolicy(
                QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )
            layout.addWidget(caption, row, 1)
            editor = QLineEdit(self)
            editor.setObjectName(self._FIELD_OBJECT_NAMES[field_name])
            editor.setAccessibleName(label)
            editor.setAlignment(Qt.AlignmentFlag.AlignRight)
            editor.setMinimumWidth(96)
            editor.setMaximumWidth(160)
            editor.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
            )
            editor.editingFinished.connect(
                lambda name=field_name: self._commit_transform_field(name)
            )
            layout.addWidget(editor, row, 2)
            self._fields[field_name] = editor
            minimum, maximum, steps = self._SLIDER_RANGES[field_name]
            slider = _InspectorSliderField(
                editor,
                minimum=minimum,
                maximum=maximum,
                steps=steps,
                parent=self,
            )
            slider.slider.setObjectName(f"{editor.objectName()}-slider")
            slider.slider.setAccessibleName(label)
            slider.slider.setToolTip(
                self.tr(
                    "Drag or step to preview this value; one operation applies "
                    "it once."
                )
            )
            slider.slider.valueChanged.connect(
                lambda _position, name=field_name: (
                    self._preview_transform_field(name)
                )
            )
            # Any operation end (release or a coalesced key/wheel step) drops
            # the overlay preview; the accepted projection takes over again.
            slider.gesture_changed.connect(
                lambda active: (
                    None if active else self._clear_transform_preview()
                )
            )
            slider.gesture_changed.connect(self.gesture_active.emit)
            # A cancelled operation (Escape or a pointer abort) also reclaims
            # the monitor draft, so the accepted value comes back with it.
            slider.gesture_cancelled.connect(self._clear_parameter_draft)
            layout.addWidget(slider, row, 3)
            self._sliders[field_name] = slider
        # The horizontal mirror is a closed Clip Transform geometry switch, not
        # a negative scale and not an animatable parameter, so it has one
        # checkbox and one transaction per toggle.
        mirror_row = first_row + 4
        mirror_caption = QLabel(self.tr("Mirror"), self)
        mirror_caption.setMinimumWidth(0)
        mirror_caption.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        layout.addWidget(mirror_caption, mirror_row, 1)
        self._mirror_check = QCheckBox(
            self.tr("Horizontal mirror"), self
        )
        self._mirror_check.setObjectName("movix-preview-mirror-horizontal")
        self._mirror_check.setAccessibleName(self.tr("Horizontal mirror"))
        self._mirror_check.setToolTip(self.tr(
            "Flip the picture horizontally. Position, scale and rotation are "
            "unchanged; toggling again restores the original picture."
        ))
        self._mirror_check.setMinimumWidth(96)
        self._mirror_check.setMaximumWidth(200)
        self._mirror_check.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self._mirror_check.toggled.connect(self._commit_mirror)
        layout.addWidget(self._mirror_check, mirror_row, 2, 1, 2)
        self._mirror_feedback = QLabel("", self)
        self._mirror_feedback.setObjectName("movix-preview-mirror-feedback")
        self._mirror_feedback.setAccessibleName(
            self.tr("Mirror status")
        )
        self._mirror_feedback.setWordWrap(True)
        self._mirror_feedback.setMinimumWidth(0)
        self._mirror_feedback.setVisible(False)
        layout.addWidget(self._mirror_feedback, mirror_row + 1, 0, 1, 4)
        opacity_row = mirror_row + 2
        self._add_keyframe_dot(
            layout, opacity_row, AnimatableParameter.OPACITY,
            self.tr("Opacity"),
        )
        opacity_caption = QLabel(self.tr("Opacity"), self)
        opacity_caption.setMinimumWidth(0)
        opacity_caption.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        layout.addWidget(opacity_caption, opacity_row, 1)
        self._opacity_field = QLineEdit(self)
        self._opacity_field.setObjectName("movix-preview-opacity")
        self._opacity_field.setAccessibleName(self.tr("Opacity"))
        self._opacity_field.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._opacity_field.setMinimumWidth(96)
        self._opacity_field.setMaximumWidth(160)
        self._opacity_field.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self._opacity_field.editingFinished.connect(self._commit_opacity_field)
        layout.addWidget(self._opacity_field, opacity_row, 2)
        minimum, maximum, steps = self._OPACITY_SLIDER_RANGE
        self._opacity_slider = _InspectorSliderField(
            self._opacity_field,
            minimum=minimum,
            maximum=maximum,
            steps=steps,
            formatter=lambda fraction: _percent_as_fraction_text(
                fraction * 100
            ),
            parent=self,
        )
        self._opacity_slider.slider.setObjectName(
            "movix-preview-opacity-slider"
        )
        self._opacity_slider.slider.setAccessibleName(self.tr("Opacity"))
        self._opacity_slider.slider.setToolTip(
            self.tr(
                "Drag or step to preview this value; one operation applies it "
                "once."
            )
        )
        self._opacity_slider.gesture_changed.connect(self.gesture_active.emit)
        self._opacity_slider.gesture_changed.connect(
            lambda active: None if active else self._sync_opacity_slider()
        )
        self._opacity_slider.gesture_cancelled.connect(
            self._clear_parameter_draft
        )
        self._opacity_slider.slider.valueChanged.connect(
            lambda _position: self._preview_opacity_field()
        )
        layout.addWidget(self._opacity_slider, opacity_row, 3)
        zoom_row = opacity_row + 1
        zoom_caption = QLabel(self.tr("Zoom"), self)
        zoom_caption.setMinimumWidth(0)
        zoom_caption.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        layout.addWidget(zoom_caption, zoom_row, 1)
        self._zoom_spin = QDoubleSpinBox(self)
        self._zoom_spin.setObjectName("movix-preview-monitor-zoom")
        self._zoom_spin.setAccessibleName(self.tr("Monitor zoom"))
        self._zoom_spin.setRange(0.1, 10.0)
        self._zoom_spin.setSingleStep(0.1)
        self._zoom_spin.setDecimals(2)
        self._zoom_spin.setValue(1.0)
        self._zoom_spin.setMinimumWidth(96)
        self._zoom_spin.setMaximumWidth(160)
        self._zoom_spin.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self._zoom_spin.valueChanged.connect(self.monitor_zoom_changed.emit)
        layout.addWidget(self._zoom_spin, zoom_row, 2, 1, 2)

        blend_row = zoom_row + 1
        blend_caption = QLabel(self.tr("Blend mode"), self)
        blend_caption.setMinimumWidth(0)
        blend_caption.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        layout.addWidget(blend_caption, blend_row, 1)
        self._blend_combo = QComboBox(self)
        self._blend_combo.setObjectName("movix-preview-blend-mode")
        self._blend_combo.setAccessibleName(self.tr("Blend mode"))
        self._blend_combo.setMinimumWidth(96)
        self._blend_combo.setMaximumWidth(160)
        self._blend_combo.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        # Qt serializes the Python str enum to a plain string in item data,
        # so store and compare the canonical token explicitly.
        for mode, label in (
            (ClipBlendMode.NORMAL, self.tr("Normal")),
            (ClipBlendMode.MULTIPLY, self.tr("Multiply")),
            (ClipBlendMode.SCREEN, self.tr("Screen")),
            (ClipBlendMode.OVERLAY, self.tr("Overlay")),
        ):
            self._blend_combo.addItem(label, mode.value)
        self._blend_combo.currentIndexChanged.connect(
            self._commit_blend_mode
        )
        layout.addWidget(self._blend_combo, blend_row, 2, 1, 2)
        self._blend_feedback = QLabel("", self)
        self._blend_feedback.setObjectName("movix-preview-blend-feedback")
        self._blend_feedback.setAccessibleName(
            self.tr("Blend mode status")
        )
        self._blend_feedback.setWordWrap(True)
        self._blend_feedback.setMinimumWidth(0)
        self._blend_feedback.setVisible(False)
        layout.addWidget(self._blend_feedback, blend_row + 1, 0, 1, 4)

        # Six single-object canvas alignments. They only propose a new
        # ``ClipTransform`` position; the Workspace resolves it against the
        # shared composition geometry and submits the existing Transform
        # command, so there is no second layout algorithm.
        self._alignment_buttons: dict[ClipAlignment, QPushButton] = {}
        align_row = blend_row + 2
        # The six entries form one uniform row: a nested box keeps them evenly
        # sized instead of inheriting the caption/field/slider column widths.
        align_row_layout = QHBoxLayout()
        align_row_layout.setContentsMargins(0, 0, 0, 0)
        align_row_layout.setSpacing(2)
        for index, (alignment, glyph, label, tooltip) in enumerate(
            (
                (
                    ClipAlignment.LEFT,
                    "\u2190",
                    self.tr("Align left"),
                    self.tr(
                        "Move the visible object box to the left canvas edge."
                    ),
                ),
                (
                    ClipAlignment.CENTER_HORIZONTAL,
                    "\u2194",
                    self.tr("Center horizontally"),
                    self.tr(
                        "Center the visible object box horizontally on the "
                        "canvas."
                    ),
                ),
                (
                    ClipAlignment.RIGHT,
                    "\u2192",
                    self.tr("Align right"),
                    self.tr(
                        "Move the visible object box to the right canvas edge."
                    ),
                ),
                (
                    ClipAlignment.TOP,
                    "\u2191",
                    self.tr("Align top"),
                    self.tr(
                        "Move the visible object box to the top canvas edge."
                    ),
                ),
                (
                    ClipAlignment.CENTER_VERTICAL,
                    "\u2195",
                    self.tr("Center vertically"),
                    self.tr(
                        "Center the visible object box vertically on the canvas."
                    ),
                ),
                (
                    ClipAlignment.BOTTOM,
                    "\u2193",
                    self.tr("Align bottom"),
                    self.tr(
                        "Move the visible object box to the bottom canvas edge."
                    ),
                ),
            )
        ):
            button = QPushButton(glyph, self)
            button.setObjectName(f"movix-preview-align-{alignment.value}")
            button.setAccessibleName(label)
            button.setToolTip(
                tooltip + " " + self.tr(
                    "Uses the visible bounds after Crop, scale and rotation."
                )
            )
            button.setMinimumWidth(24)
            button.setMaximumWidth(64)
            button.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            button.clicked.connect(
                lambda _checked=False, value=alignment: (
                    self.alignment_requested.emit(value)
                )
            )
            align_row_layout.addWidget(button, 0)
            self._alignment_buttons[alignment] = button
        align_row_layout.addStretch(1)
        layout.addLayout(align_row_layout, align_row, 0, 1, 4)

        # Explicit frame-size operations: one absolute scale/position
        # submission each, reusing the existing Transform command and its
        # keyframe policy. They are Clip composition, not monitor zoom.
        frame_size_row = align_row + 1
        frame_size_layout = QHBoxLayout()
        frame_size_layout.setContentsMargins(0, 0, 0, 0)
        frame_size_layout.setSpacing(2)
        self._frame_size_buttons: dict[ClipFitMode, QPushButton] = {}
        for mode, label, tooltip in (
            (
                ClipFitMode.FIT,
                self.tr("Fit to Frame"),
                self.tr(
                    "Scale the whole picture to fit inside the canvas, keeping "
                    "every visible part and centering it. Rotation, Crop, "
                    "effects and keyframes are preserved."
                ),
            ),
            (
                ClipFitMode.FILL,
                self.tr("Fill Frame"),
                self.tr(
                    "Scale the picture to cover the canvas; the overflow is "
                    "cropped. Rotation, Crop, effects and keyframes are "
                    "preserved."
                ),
            ),
        ):
            button = QPushButton(label, self)
            button.setObjectName(f"movix-preview-frame-size-{mode.value}")
            button.setAccessibleName(label)
            button.setToolTip(tooltip)
            button.setMinimumWidth(0)
            button.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            button.clicked.connect(
                lambda _checked=False, value=mode: (
                    self.frame_size_requested.emit(value)
                )
            )
            frame_size_layout.addWidget(button, 1)
            self._frame_size_buttons[mode] = button
        layout.addLayout(frame_size_layout, frame_size_row, 0, 1, 4)

        self._reset_transform_button = QPushButton(
            self.tr("Reset Transform"), self
        )
        self._reset_transform_button.setObjectName(
            "movix-preview-reset-transform"
        )
        self._reset_transform_button.setToolTip(self.tr(
            "Restore position, scale, rotation and mirror; keep opacity."
        ))
        self._reset_transform_button.clicked.connect(self._reset_transform)
        reset_layout = QVBoxLayout()
        reset_layout.addWidget(self._reset_transform_button, 1)
        self._reset_opacity_button = QPushButton(
            self.tr("Reset Clip Opacity"), self
        )
        self._reset_opacity_button.setObjectName("movix-preview-reset-opacity")
        self._reset_opacity_button.setToolTip(self.tr(
            "Restore opacity to 100%; keep the transform."
        ))
        self._reset_opacity_button.clicked.connect(self._reset_opacity)
        reset_layout.addWidget(self._reset_opacity_button, 1)
        self._reset_blend_button = QPushButton(
            self.tr("Reset Blend Mode"), self
        )
        self._reset_blend_button.setObjectName(
            "movix-preview-reset-blend-mode"
        )
        self._reset_blend_button.setToolTip(self.tr(
            "Restore blend mode to Normal; keep opacity and transform."
        ))
        self._reset_blend_button.clicked.connect(self._reset_blend_mode)
        reset_layout.addWidget(self._reset_blend_button, 1)
        layout.addLayout(reset_layout, frame_size_row + 1, 0, 1, 4)
        # The Clip time map stays collapsed until the user asks for it: the
        # narrow Inspector keeps its current minimum width, and the expanded
        # section is a normal row inside the page's existing scroll area.
        self._time_toggle = QPushButton(self.tr("Speed / Freeze"), self)
        self._time_toggle.setObjectName("movix-preview-time-toggle")
        self._time_toggle.setCheckable(True)
        self._time_toggle.setToolTip(self.tr(
            "Change the Clip's constant speed or insert a freeze frame at the "
            "playhead."
        ))
        self._time_toggle.toggled.connect(self._on_time_toggle)
        reset_layout.addWidget(self._time_toggle, 1)
        for button in (
            self._reset_transform_button,
            self._reset_opacity_button,
            self._reset_blend_button,
            self._time_toggle,
        ):
            button.setMinimumWidth(0)
            button.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
        self._time_section = QWidget(self)
        self._time_section.setObjectName("movix-preview-time-map")
        # A stacked layout keeps the expanded section inside the narrow
        # Inspector: no row needs the caption + field + buttons side by side.
        time_layout = QVBoxLayout(self._time_section)
        time_layout.setContentsMargins(0, 0, 0, 0)
        time_layout.setSpacing(2)
        speed_row = QHBoxLayout()
        speed_row.setContentsMargins(0, 0, 0, 0)
        speed_row.setSpacing(2)
        speed_caption = QLabel(self.tr("Speed"), self._time_section)
        speed_caption.setMinimumWidth(0)
        speed_row.addWidget(speed_caption)
        self._speed_field = QLineEdit(self._time_section)
        self._speed_field.setObjectName("movix-preview-clip-speed")
        self._speed_field.setAccessibleName(self.tr("Clip speed"))
        self._speed_field.setToolTip(self.tr(
            "Exact constant speed between 0.10x and 16.00x, as a number or a "
            "fraction. The program duration follows the speed; the retained "
            "source window is kept, so returning to 1x restores every frame."
        ))
        self._speed_field.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._speed_field.setMinimumWidth(64)
        self._speed_field.setMaximumWidth(120)
        self._speed_field.editingFinished.connect(self._commit_speed_field)
        self._speed_field.textEdited.connect(self._on_speed_text_edited)
        # Escape discards the uncommitted candidate. The window owns Escape for
        # fullscreen, so the field claims the shortcut override for itself and
        # then handles the key press: one owner, no ambiguous shortcut.
        self._speed_field.installEventFilter(self)
        speed_row.addWidget(self._speed_field, 1)
        self._speed_apply_button = QPushButton(self.tr("Apply"), self._time_section)
        self._speed_apply_button.setObjectName("movix-preview-clip-speed-apply")
        self._speed_apply_button.clicked.connect(self._commit_speed_field)
        speed_row.addWidget(self._speed_apply_button)
        self._speed_reset_button = QPushButton("1\u00d7", self._time_section)
        self._speed_reset_button.setObjectName("movix-preview-clip-speed-reset")
        self._speed_reset_button.setAccessibleName(self.tr("Restore 1x speed"))
        self._speed_reset_button.setToolTip(self.tr(
            "Restore the identity mapping and play the whole retained source "
            "window again."
        ))
        self._speed_reset_button.clicked.connect(self._reset_speed)
        speed_row.addWidget(self._speed_reset_button)
        time_layout.addLayout(speed_row)
        self._time_preview = QLabel("", self._time_section)
        self._time_preview.setObjectName("movix-preview-time-preview")
        self._time_preview.setAccessibleName(self.tr("Resulting Clip timing"))
        self._time_preview.setWordWrap(True)
        self._time_preview.setMinimumWidth(0)
        time_layout.addWidget(self._time_preview)
        freeze_row = QHBoxLayout()
        freeze_row.setContentsMargins(0, 0, 0, 0)
        freeze_row.setSpacing(2)
        freeze_caption = QLabel(self.tr("Freeze"), self._time_section)
        freeze_caption.setMinimumWidth(0)
        freeze_row.addWidget(freeze_caption)
        self._freeze_field = QLineEdit("2.00", self._time_section)
        self._freeze_field.setObjectName("movix-preview-freeze-duration")
        self._freeze_field.setAccessibleName(self.tr("Freeze duration"))
        self._freeze_field.setToolTip(self.tr(
            "Freeze duration in seconds. The source Clip is split at the "
            "playhead and later Clips on the same track move right."
        ))
        self._freeze_field.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._freeze_field.setMinimumWidth(64)
        self._freeze_field.setMaximumWidth(120)
        freeze_row.addWidget(self._freeze_field, 1)
        self._freeze_button = QPushButton(self.tr("Freeze"), self._time_section)
        self._freeze_button.setObjectName("movix-preview-freeze-insert")
        self._freeze_button.setAccessibleName(
            self.tr("Insert freeze frame at the playhead")
        )
        self._freeze_button.clicked.connect(self._commit_freeze_frame)
        freeze_row.addWidget(self._freeze_button)
        time_layout.addLayout(freeze_row)
        self._time_feedback = QLabel("", self._time_section)
        self._time_feedback.setObjectName("movix-preview-time-feedback")
        self._time_feedback.setAccessibleName(self.tr("Speed and freeze status"))
        self._time_feedback.setWordWrap(True)
        self._time_feedback.setMinimumWidth(0)
        self._time_feedback.setVisible(False)
        time_layout.addWidget(self._time_feedback)
        self._time_section.setVisible(False)
        layout.addWidget(self._time_section, align_row + 2, 0, 1, 4)
        self._set_fields_enabled(False)
        self.setVisible(False)

    def _add_keyframe_dot(
        self,
        layout: QGridLayout,
        row: int,
        parameter: AnimatableParameter,
        label: str,
    ) -> _KeyframeDot:
        """Create and register the inline keyframe entry of one parameter."""

        dot = _KeyframeDot(parameter, label, self)
        dot.toggle_requested.connect(self.keyframe_toggle_requested.emit)
        dot.navigate_requested.connect(self.keyframe_navigate_requested.emit)
        dot.reset_requested.connect(self.keyframe_reset_requested.emit)
        dot.parameter_selected.connect(self.keyframe_parameter_selected.emit)
        layout.addWidget(dot, row, 0)
        self._keyframe_dots[label_key(parameter)] = dot
        return dot

    def set_keyframe_projection(
        self, projection: ClipKeyframeProjection | None
    ) -> None:
        """Drive the inline keyframe entries from the existing projection.

        The projection is the same object the keyframe panel and the Timeline
        lane consume, so the dot cannot disagree with them. A ``None``
        projection disables every entry instead of showing a fake state.
        """

        if projection is not None and not isinstance(
            projection, ClipKeyframeProjection
        ):
            raise TypeError(
                "projection must be a ClipKeyframeProjection or None"
            )
        self._keyframe_projection = projection
        editable = (
            projection is not None
            and self._projection is not None
            and not self._projection.track_locked
        )
        for key, dot in self._keyframe_dots.items():
            state = None
            if projection is not None:
                parameter = dot.parameter
                state = next(
                    (
                        item
                        for item in projection.parameters
                        if item.parameter is parameter
                    ),
                    None,
                )
            dot.set_parameter_state(state, editable=editable)

    def projection(self) -> ClipCompositingEditorProjection | None:
        return self._projection

    def set_projection(
        self, projection: ClipCompositingEditorProjection | None
    ) -> None:
        if projection is not None and not isinstance(
            projection, ClipCompositingEditorProjection
        ):
            raise TypeError(
                "projection must be a ClipCompositingEditorProjection or None"
            )
        self._projection = projection
        if projection is None:
            self._set_fields_enabled(False)
            self._published_fields.clear()
            self._published_target = None
            if self._draft_binding is not None:
                self._clear_parameter_draft()
            for field in self._fields.values():
                field.clear()
            self._opacity_field.clear()
            self._blend_combo.blockSignals(True)
            self._blend_combo.setCurrentIndex(0)
            self._blend_combo.blockSignals(False)
            self._mirror_check.blockSignals(True)
            self._mirror_check.setChecked(False)
            self._mirror_check.blockSignals(False)
            self._mirror_feedback_text = ""
            self._show_mirror_feedback("")
            self._speed_field.clear()
            self._time_preview.clear()
            self._time_feedback_text = ""
            self._show_time_feedback("")
            self._blend_feedback_text = ""
            self._show_blend_feedback("")
            self.setVisible(False)
            self.set_keyframe_projection(self._keyframe_projection)
            return
        self.setVisible(True)
        self._set_fields_enabled(not projection.track_locked)
        self.set_keyframe_projection(self._keyframe_projection)
        self._mirror_check.blockSignals(True)
        self._mirror_check.setChecked(projection.transform.mirror_horizontal)
        self._mirror_check.blockSignals(False)
        if projection.track_locked:
            self._mirror_feedback_text = self.tr(
                "Track is locked. Unlock it to change the mirror."
            )
        else:
            self._mirror_feedback_text = ""
        self._show_mirror_feedback(self._mirror_feedback_text)
        self._publish_time_state(projection)
        self._blend_combo.blockSignals(True)
        self._blend_combo.setCurrentIndex(
            next(
                (
                    index
                    for index in range(self._blend_combo.count())
                    if self._blend_combo.itemData(index)
                    == projection.blend_mode.value
                ),
                0,
            )
        )
        self._blend_combo.blockSignals(False)
        if projection.track_locked:
            self._blend_feedback_text = self.tr(
                "Track is locked. Unlock it to change blend mode."
            )
        else:
            self._blend_feedback_text = ""
        self._show_blend_feedback(self._blend_feedback_text)
        # A draft belongs to one exact target: another Clip or Sequence never
        # inherits text that was typed for a different object, even when the
        # revision and the projected values happen to be identical.
        target = (projection.clip_id, projection.sequence_id)
        if target != self._published_target:
            self._published_fields.clear()
            self._published_target = target
        # A published monitor draft belongs to one (Clip, revision): another
        # target or an accepted value (this commit, Undo, Reset, another
        # surface) ends it, so the monitor can never keep showing a value the
        # Project no longer backs.
        binding = (projection.clip_id, projection.project_revision)
        if self._draft_binding is not None and self._draft_binding != binding:
            self._clear_parameter_draft()
        transform = projection.transform
        revision = projection.project_revision
        self._publish_field_text(
            "position_x",
            self._fields["position_x"],
            revision,
            _fraction_text(transform.position_x),
        )
        self._publish_field_text(
            "position_y",
            self._fields["position_y"],
            revision,
            _fraction_text(transform.position_y),
        )
        self._publish_field_text(
            "scale",
            self._fields["scale"],
            revision,
            _fraction_text(transform.scale),
        )
        self._publish_field_text(
            "rotation_degrees_cw",
            self._fields["rotation_degrees_cw"],
            revision,
            _fraction_text(transform.rotation_degrees_cw),
        )
        self._publish_field_text(
            "opacity",
            self._opacity_field,
            revision,
            _fraction_text(projection.opacity),
        )
        self._sync_transform_sliders()

    def _publish_field_text(
        self,
        key: str,
        editor: QLineEdit,
        revision: int,
        text: str,
    ) -> None:
        """Project one numeric value without discarding an in-progress draft.

        The same revision publishing the same value leaves a field the user is
        editing alone; any real revision change (this commit, Undo, Reset or a
        change from another surface) adopts the projected value and therefore
        drops the stale draft.
        """

        published = self._published_fields.get(key)
        if published == (revision, text) and editor.text() != text:
            return
        editor.setText(text)
        self._published_fields[key] = (revision, text)

    def _set_fields_enabled(self, enabled: bool) -> None:
        for field in self._fields.values():
            field.setEnabled(enabled)
        self._opacity_field.setEnabled(enabled)
        for slider in self._sliders.values():
            slider.set_enabled(enabled)
        self._opacity_slider.set_enabled(enabled)
        self._mirror_check.setEnabled(enabled)
        self._time_toggle.setEnabled(enabled)
        self._speed_field.setEnabled(enabled)
        self._speed_apply_button.setEnabled(enabled)
        self._speed_reset_button.setEnabled(enabled)
        self._freeze_field.setEnabled(enabled)
        self._freeze_button.setEnabled(enabled)
        self._blend_combo.setEnabled(enabled)
        self._reset_transform_button.setEnabled(enabled)
        for button in self._frame_size_buttons.values():
            button.setEnabled(enabled)
        self._reset_opacity_button.setEnabled(enabled)
        self._reset_blend_button.setEnabled(enabled)
        for button in self._alignment_buttons.values():
            button.setEnabled(enabled)
        for dot in self._keyframe_dots.values():
            dot.set_track_editable(enabled)

    def _sync_transform_sliders(self) -> None:
        """Keep every slider on the accepted value after a projection/commit."""

        for slider in self._sliders.values():
            slider.sync_from_editor()
        self._opacity_slider.sync_from_editor()

    def set_blend_feedback(self, text: str) -> None:
        """Show one bounded, static reason for the last blend submission.

        The text is never a raw error token; the caller supplies a translated
        sentence. It clears on the next Project projection so stale failures
        cannot look fresh.
        """

        self._blend_feedback_text = text
        self._show_blend_feedback(text)

    def blend_mode(self) -> ClipBlendMode | None:
        value = self._blend_combo.currentData()
        if not isinstance(value, str):
            return None
        try:
            return ClipBlendMode(value)
        except ValueError:
            return None

    def _show_blend_feedback(self, text: str) -> None:
        self._blend_feedback.setText(text)
        self._blend_feedback.setVisible(bool(text))

    def _reset_blend_mode(self) -> None:
        projection = self._projection
        if projection is None:
            return
        self._drop_numeric_drafts()
        self.set_projection(projection)
        if projection.blend_mode is not ClipBlendMode.NORMAL:
            self.blend_mode_committed.emit(
                projection.clip_id, ClipBlendMode.NORMAL
            )

    def _commit_blend_mode(self, index: int) -> None:
        projection = self._projection
        if projection is None or index < 0:
            return
        raw = self._blend_combo.itemData(index)
        if not isinstance(raw, str):
            return
        try:
            value = ClipBlendMode(raw)
        except ValueError:
            return
        if value is projection.blend_mode:
            return
        self.blend_mode_committed.emit(projection.clip_id, value)

    def _commit_mirror(self, checked: bool) -> None:
        projection = self._projection
        if projection is None or projection.track_locked:
            return
        if bool(checked) == projection.transform.mirror_horizontal:
            return
        self.mirror_committed.emit(projection.clip_id, bool(checked))

    def _on_time_toggle(self, expanded: bool) -> None:
        """Show or hide the Clip time-map section (session-only UI state)."""

        self._time_section.setVisible(bool(expanded))

    def _publish_time_state(
        self, projection: ClipCompositingEditorProjection
    ) -> None:
        """Publish the accepted speed and the exact predicted result."""

        # The shared exact-numeric owner renders the accepted Fraction; a
        # rounded float would be re-parsed into a different Project value the
        # moment the field lost focus (1/3 -> "0.33" -> 33/100).
        self._publish_field_text(
            "clip_speed",
            self._speed_field,
            projection.project_revision,
            _fraction_text(projection.speed),
        )
        self._freeze_button.setEnabled(
            not projection.track_locked and not projection.is_freeze
        )
        self._speed_field.setEnabled(
            not projection.track_locked and not projection.is_freeze
        )
        self._speed_apply_button.setEnabled(
            not projection.track_locked and not projection.is_freeze
        )
        self._speed_reset_button.setEnabled(
            not projection.track_locked and not projection.is_freeze
        )
        if projection.track_locked:
            self._time_feedback_text = self.tr(
                "Track is locked. Unlock it to change speed or insert a freeze."
            )
        elif projection.is_freeze:
            self._time_feedback_text = self.tr(
                "This Clip is a freeze frame and has no playback speed."
            )
        else:
            self._time_feedback_text = ""
        self._show_time_feedback(self._time_feedback_text)
        self._publish_time_preview(projection, projection.speed)

    def _publish_time_preview(
        self, projection: ClipCompositingEditorProjection, speed: Fraction
    ) -> None:
        """Show the program duration and retained source range of one speed."""

        source = projection.retained_source_span
        rate = projection.edit_rate
        if source is None or rate is None or projection.is_freeze:
            self._time_preview.clear()
            return
        try:
            program = floor_to_edit_frames(
                Time.seconds(source.duration.to_fraction() / speed), rate
            )
        except CoreError:
            self._time_preview.setText(
                self.tr("This speed would leave less than one edit frame.")
            )
            return
        frames = _duration_frame_count(program, rate)
        self._time_preview.setText(self.tr(
            "Program duration {program} ({frames}f), source {source_start} - "
            "{source_end}"
        ).format(
            program=format_milliseconds_time(program),
            frames=frames,
            source_start=format_milliseconds_time(source.start),
            source_end=format_milliseconds_time(source.end),
        ))

    def _speed_candidate_problem(
        self,
        projection: ClipCompositingEditorProjection,
        text: str,
    ) -> tuple[Fraction | None, str]:
        """Return the parsed candidate and one accurate problem description.

        The candidate is only ever previewed: it is never written to the
        Project, history, dirty flag or revision. The problem text is the same
        reason the commit would be refused, so the field cannot promise a value
        the domain would reject.
        """

        speed = _parse_fraction(text)
        if speed is None:
            return None, self.tr("Enter a speed as a number or a fraction.")
        if speed < MIN_CLIP_SPEED or speed > MAX_CLIP_SPEED:
            return None, self.tr("Speed must be between 0.10 and 16.00.")
        source = projection.retained_source_span
        rate = projection.edit_rate
        if source is not None and rate is not None:
            try:
                floor_to_edit_frames(
                    Time.seconds(source.duration.to_fraction() / speed), rate
                )
            except CoreError:
                return None, self.tr(
                    "This speed would leave less than one edit frame."
                )
        return speed, ""

    def _on_speed_text_edited(self, text: str) -> None:
        """Preview the typed candidate without touching any Project state."""

        projection = self._projection
        if projection is None or projection.track_locked or projection.is_freeze:
            return
        speed, problem = self._speed_candidate_problem(projection, text)
        if problem:
            self.set_time_map_feedback(problem)
            # Keep showing the accepted result: the candidate is not committable.
            self._publish_time_preview(projection, projection.speed)
            return
        self.set_time_map_feedback("")
        assert speed is not None
        self._publish_time_preview(projection, speed)

    def eventFilter(self, watched: object, event: object) -> bool:  # noqa: N802
        """Escape on the speed field discards the uncommitted candidate.

        The window owns an Escape shortcut for fullscreen, so the field claims
        the shortcut override first and then consumes the key press itself.
        """

        if watched is self._speed_field and event.type() in (
            QEvent.Type.ShortcutOverride,
            QEvent.Type.KeyPress,
        ):
            if event.key() == Qt.Key.Key_Escape:
                if event.type() == QEvent.Type.ShortcutOverride:
                    event.accept()
                else:
                    self._cancel_speed_candidate()
                return True
        return super().eventFilter(watched, event)

    def _cancel_speed_candidate(self) -> None:
        projection = self._projection
        if projection is None:
            return
        self._speed_field.setText(_fraction_text(projection.speed))
        self._published_fields["clip_speed"] = (
            projection.project_revision,
            _fraction_text(projection.speed),
        )
        self.set_time_map_feedback("")
        self._publish_time_preview(projection, projection.speed)

    def _commit_speed_field(self) -> None:
        """Submit the exact typed value, or restore the accepted one."""

        projection = self._projection
        if projection is None or projection.track_locked or projection.is_freeze:
            return
        speed, problem = self._speed_candidate_problem(
            projection, self._speed_field.text()
        )
        if speed is None:
            self._restore_speed_text(projection, problem)
            return
        if speed == projection.speed:
            # Repeated confirmation of the accepted value: republish the exact
            # text and never emit a transaction.
            self._speed_field.setText(_fraction_text(projection.speed))
            self._published_fields["clip_speed"] = (
                projection.project_revision,
                _fraction_text(projection.speed),
            )
            self._publish_time_preview(projection, speed)
            return
        self._publish_time_preview(projection, speed)
        self.speed_committed.emit(projection.clip_id, speed)

    def _restore_speed_text(
        self,
        projection: ClipCompositingEditorProjection,
        reason: str,
    ) -> None:
        self._speed_field.setText(_fraction_text(projection.speed))
        self._published_fields["clip_speed"] = (
            projection.project_revision,
            _fraction_text(projection.speed),
        )
        self._publish_time_preview(projection, projection.speed)
        self.set_time_map_feedback(
            reason
            or self.tr("Speed must be between 0.10 and 16.00.")
        )

    def _reset_speed(self) -> None:
        projection = self._projection
        if projection is None or projection.track_locked or projection.is_freeze:
            return
        if projection.speed == 1:
            return
        self._publish_time_preview(projection, Fraction(1))
        self.speed_committed.emit(projection.clip_id, Fraction(1))

    def _commit_freeze_frame(self) -> None:
        """Insert one freeze frame with the user's exact duration."""

        projection = self._projection
        if projection is None or projection.track_locked or projection.is_freeze:
            return
        try:
            seconds = Fraction(self._freeze_field.text().strip())
        except (ValueError, ZeroDivisionError):
            self.set_time_map_feedback(
                self.tr("Freeze duration must be a positive number of seconds.")
            )
            return
        if seconds <= 0:
            self.set_time_map_feedback(
                self.tr("Freeze duration must be a positive number of seconds.")
            )
            return
        self.freeze_requested.emit(projection.clip_id, Time.seconds(seconds))

    def set_speed(self, speed: Fraction) -> None:
        """Republish one accepted speed without emitting intent."""

        self._speed_field.setText(_fraction_text(speed))

    def set_time_map_feedback(self, text: str) -> None:
        """Show one bounded, static reason for the last time-map submission."""

        self._time_feedback_text = text
        self._show_time_feedback(text)

    def _show_time_feedback(self, text: str) -> None:
        self._time_feedback.setText(text)
        self._time_feedback.setVisible(bool(text))

    def mirror_horizontal(self) -> bool | None:
        projection = self._projection
        if projection is None:
            return None
        return projection.transform.mirror_horizontal

    def set_mirror_feedback(self, text: str) -> None:
        """Show one bounded, static reason for the last mirror submission."""

        self._mirror_feedback_text = text
        self._show_mirror_feedback(text)

    def _show_mirror_feedback(self, text: str) -> None:
        self._mirror_feedback.setText(text)
        self._mirror_feedback.setVisible(bool(text))

    def _reset_transform(self) -> None:
        projection = self._projection
        if projection is None:
            return
        self._drop_numeric_drafts()
        self.set_projection(projection)
        # The identity Clip Transform includes the mirror switch, so Reset
        # Transform restores the exact unmirrored, unrotated, unscaled frame
        # while leaving Opacity and blend mode untouched.
        transform = ClipTransform()
        if transform != projection.transform:
            self.transform_committed.emit(projection.clip_id, transform)

    def _reset_opacity(self) -> None:
        projection = self._projection
        if projection is None:
            return
        self._drop_numeric_drafts()
        self.set_projection(projection)
        if projection.opacity != Fraction(1):
            self.opacity_committed.emit(projection.clip_id, Fraction(1))

    def _drop_numeric_drafts(self) -> None:
        """A Reset always discards uncommitted numeric drafts."""

        self._published_fields.clear()

    def discard_numeric_drafts(self) -> None:
        """Restore every numeric field from the currently bound projection.

        The Workspace calls this when the domain rejects a submitted Transform or
        Opacity, so the control never shows a value the Project does not hold. It
        is explicit: the ordinary same-revision draft rule must not keep the
        rejected text visible.
        """

        projection = self._projection
        if projection is None:
            return
        self._drop_numeric_drafts()
        if self._draft_binding is not None:
            self._clear_parameter_draft()
        self.set_projection(projection)

    def _preview_transform_field(self, field_name: str) -> None:
        """Publish one slider candidate for the canvas and the monitor.

        Nothing here is committed: the numeric field keeps the value, the canvas
        previews it through the same presentation-only draft the frame drag
        uses, and the Program monitor receives the same candidate as the
        session-only monitor parameter draft. A rejected value never reaches
        this point because the field is validated by the commit that follows the
        release.
        """

        projection = self._projection
        if projection is None or projection.track_locked:
            return
        values: dict[str, Fraction] = {}
        for name, field in self._fields.items():
            parsed = _parse_fraction(field.text())
            if parsed is None:
                return
            values[name] = parsed
        try:
            transform = ClipTransform(
                position_x=values["position_x"],
                position_y=values["position_y"],
                scale=values["scale"],
                rotation_degrees_cw=values["rotation_degrees_cw"],
                mirror_horizontal=projection.transform.mirror_horizontal,
            )
        except (TypeError, ValueError, CoreError):
            return
        self.transform_previewed.emit(transform)
        self._publish_parameter_draft(
            MonitorVideoParameterDraft(
                projection.clip_id, transform=transform,
            ),
            projection,
        )

    def _preview_opacity_field(self) -> None:
        """Publish one opacity slider candidate as the monitor draft.

        The value stays a draft: the field's own ``editingFinished`` is the only
        commit boundary (Contract §5), so a drag shows real Program pixels but
        never writes Project, history or dirty state.
        """

        projection = self._projection
        if projection is None or projection.track_locked:
            return
        parsed = _parse_fraction(self._opacity_field.text())
        if parsed is None or parsed < 0 or parsed > 1:
            return
        self._publish_parameter_draft(
            MonitorVideoParameterDraft(
                projection.clip_id, opacity=parsed,
            ),
            projection,
        )

    def _publish_parameter_draft(
        self,
        draft: MonitorVideoParameterDraft,
        projection: ClipCompositingEditorProjection,
    ) -> None:
        """Remember the draft binding and publish it to the monitor echo."""

        self._draft_binding = (
            projection.clip_id, projection.project_revision,
        )
        self.parameter_draft_previewed.emit(draft)

    def _clear_parameter_draft(self) -> None:
        """Reclaim the monitor draft this panel published, if any.

        Publishing a clear when this panel holds no draft would flush whatever
        candidate another surface currently has pending, so a projection or a
        lifecycle notification that never started a gesture stays silent.
        """

        if self._draft_binding is None:
            return
        self._draft_binding = None
        self.parameter_draft_previewed.emit(None)

    def _clear_transform_preview(self) -> None:
        self.transform_previewed.emit(None)

    def _sync_opacity_slider(self) -> None:
        self._opacity_slider.sync_from_editor()

    def _commit_transform_field(self, field_name: str) -> None:
        self._sync_transform_sliders()
        # Any commit ends the slider preview; the accepted projection is the
        # only source of the drawn frame from here on.
        self._clear_transform_preview()
        if (self._reset_transform_button.hasFocus()
                or self._reset_opacity_button.hasFocus()
                or self._reset_blend_button.hasFocus()):
            return
        projection = self._projection
        if projection is None:
            return
        values: dict[str, Fraction] = {}
        for name, field in self._fields.items():
            parsed = _parse_fraction(field.text())
            if parsed is None:
                field.setText(_fraction_text(getattr(projection.transform, name)))
                self._clear_parameter_draft()
                return
            values[name] = parsed
        try:
            transform = ClipTransform(
                position_x=values["position_x"],
                position_y=values["position_y"],
                scale=values["scale"],
                rotation_degrees_cw=values["rotation_degrees_cw"],
                mirror_horizontal=projection.transform.mirror_horizontal,
            )
        except (TypeError, ValueError, CoreError):
            # The value parsed but the Core range rules reject it. Restore only
            # the field(s) that are actually invalid so the legal edits stay,
            # and bypass the ordinary draft rule: a rejected value must never
            # keep looking typed.
            self._restore_invalid_transform_fields(projection, values)
            self._clear_parameter_draft()
            return
        if transform == projection.transform:
            # A no-op submission ends the gesture and publishes no history; the
            # monitor draft that showed the same value is reclaimed too.
            self._clear_parameter_draft()
            return
        self.transform_committed.emit(projection.clip_id, transform)

    def _restore_invalid_transform_fields(
        self,
        projection: ClipCompositingEditorProjection,
        values: dict[str, Fraction],
    ) -> None:
        """Revert exactly the fields whose own value the domain rejects."""

        persisted = projection.transform
        baseline = {
            "position_x": persisted.position_x,
            "position_y": persisted.position_y,
            "scale": persisted.scale,
            "rotation_degrees_cw": persisted.rotation_degrees_cw,
            "mirror_horizontal": persisted.mirror_horizontal,
        }
        for name, field in self._fields.items():
            candidate = dict(baseline)
            candidate[name] = values[name]
            try:
                ClipTransform(**candidate)
            except (TypeError, ValueError, CoreError):
                field.setText(_fraction_text(baseline[name]))

    def _commit_opacity_field(self) -> None:
        self._opacity_slider.sync_from_editor()
        if (self._reset_transform_button.hasFocus()
                or self._reset_opacity_button.hasFocus()
                or self._reset_blend_button.hasFocus()):
            return
        projection = self._projection
        if projection is None:
            return
        parsed = _parse_fraction(self._opacity_field.text())
        if parsed is None or parsed < 0 or parsed > 1:
            self._opacity_field.setText(_fraction_text(projection.opacity))
            self._clear_parameter_draft()
            return
        if parsed == projection.opacity:
            self._clear_parameter_draft()
            return
        self.opacity_committed.emit(projection.clip_id, parsed)


class _ClipEffectsPanel(QWidget):
    """Ordered effect-stack and static-mask editor for one selected video Clip.

    The panel only emits intent; it never writes Project state. Every numeric
    field is parsed to an exact Fraction and reverted on a parse or range
    failure, so an illegal draft can never reach the command bus. Monitor-only
    bypass is a session comparison state and is emitted separately from the
    persistent enable/disable state.
    """

    effect_add_requested = Signal(object)
    effect_selection_changed = Signal(object, object)
    effect_remove_requested = Signal(object, object)
    effect_enabled_requested = Signal(object, object, bool)
    effect_move_requested = Signal(object, object, int)
    effect_reset_requested = Signal(object, object)
    effect_params_committed = Signal(object, object, object)
    effect_mask_committed = Signal(object, object, object)
    effect_mask_reset_requested = Signal(object, object)
    effect_mask_remove_requested = Signal(object, object)
    effect_bypass_toggled = Signal(object, object, bool)
    mask_overlay_changed = Signal(object)
    # True while one of this panel's slider operations owns Escape.
    gesture_active = Signal(bool)
    # One slider gesture reports the candidate entry (parameters and/or static
    # mask) as the session-only monitor parameter draft of this Clip. It never
    # writes a Project value and it never changes the composite Apply boundary
    # of the mask.
    parameter_draft_previewed = Signal(object)

    _CROP_FIELDS = (
        ("left", "movix-effect-crop-left"),
        ("top", "movix-effect-crop-top"),
        ("right", "movix-effect-crop-right"),
        ("bottom", "movix-effect-crop-bottom"),
    )
    # Exact chroma-key fields: the picked background color in normalized RGB
    # plus the two unit-less band widths. All five are Fractions in [0, 1].
    _KEY_FIELDS = (
        ("key_red", "movix-effect-key-red"),
        ("key_green", "movix-effect-key-green"),
        ("key_blue", "movix-effect-key-blue"),
        ("similarity", "movix-effect-key-similarity"),
        ("feather", "movix-effect-key-feather"),
    )
    _MASK_FIELDS = (
        ("center_x", "movix-effect-mask-center-x"),
        ("center_y", "movix-effect-mask-center-y"),
        ("width", "movix-effect-mask-width"),
        ("height", "movix-effect-mask-height"),
        ("feather", "movix-effect-mask-feather"),
    )

    def _param_editor(
        self, object_name: str, accessible: str, *, commit: bool = True
    ) -> QLineEdit:
        """Build one effect parameter field.

        ``commit`` selects whether finishing the field is that parameter's own
        commit boundary (crop/blur/sharpen) or the field belongs to the static
        mask composite draft that only ``Set Mask`` writes.
        """

        editor = QLineEdit(self)
        editor.setObjectName(object_name)
        editor.setAccessibleName(accessible)
        editor.setMinimumWidth(48)
        editor.setMaximumWidth(96)
        editor.setAlignment(Qt.AlignmentFlag.AlignRight)
        editor.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        if commit:
            editor.editingFinished.connect(self._commit_params)
        return editor

    def _param_slider(
        self,
        key: str,
        editor: QLineEdit,
        *,
        minimum: float,
        maximum: float,
        steps: int,
        store: dict[str, _InspectorSliderField] | None = None,
    ) -> _InspectorSliderField:
        """Bind one slider to a parameter field without a second commit path.

        Each parameter keeps its own row (label, field, slider), so the narrow
        Inspector stays reachable instead of dropping the slider.
        """

        slider = _InspectorSliderField(
            editor,
            minimum=minimum,
            maximum=maximum,
            steps=steps,
            parent=self,
        )
        slider.slider.setObjectName(f"{editor.objectName()}-slider")
        slider.slider.setAccessibleName(editor.accessibleName())
        slider.slider.setToolTip(
            self.tr(
                "Drag or step to set this value; one operation applies it once."
            )
        )
        slider.slider.valueChanged.connect(
            lambda _position, masked=store is not None: (
                self._preview_parameter_draft(mask_gesture=masked)
            )
        )
        slider.gesture_cancelled.connect(self._clear_parameter_draft)
        slider.gesture_changed.connect(self.gesture_active.emit)
        target = self._param_sliders if store is None else store
        target[key] = slider
        return slider

    def _sync_param_sliders(self) -> None:
        """Mirror each editor's enabled state and value into its own slider."""

        for slider in (
            *self._param_sliders.values(), *self._mask_sliders.values(),
        ):
            slider.set_enabled(slider.editor.isEnabled())
            slider.sync_from_editor()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-preview-effects")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._projection: ClipCompositingEditorProjection | None = None
        self._selected_id: str | None = None
        self._updating = False
        self._last_effect_count = 0
        # The exact (Clip, revision) the published monitor draft belongs to.
        self._draft_binding: tuple[str, int] | None = None
        self._effect_widgets: list[QWidget] = []
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.setSizeConstraint(QGridLayout.SizeConstraint.SetMinimumSize)

        add_row = QGridLayout()
        self._add_buttons: dict[ClipEffectKind, QPushButton] = {}
        for kind, label, name in (
            (ClipEffectKind.CROP, self.tr("Add Crop"), "movix-effect-add-crop"),
            (ClipEffectKind.BLUR, self.tr("Add Blur"), "movix-effect-add-blur"),
            (
                ClipEffectKind.SHARPEN,
                self.tr("Add Sharpen"),
                "movix-effect-add-sharpen",
            ),
            (
                ClipEffectKind.CHROMA_KEY,
                self.tr("Add Chroma Key"),
                "movix-effect-add-chroma_key",
            ),
        ):
            button = QPushButton(label, self)
            button.setObjectName(name)
            button.setMinimumWidth(0)
            button.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            button.clicked.connect(
                lambda _checked=False, value=kind: (
                    self.effect_add_requested.emit(value)
                )
            )
            index = len(self._add_buttons)
            add_row.addWidget(button, index // 2, index % 2)
            self._add_buttons[kind] = button
        layout.addLayout(add_row, 1, 0, 1, 4)

        self._list = QListWidget(self)
        self._list.setObjectName("movix-effects-list")
        self._list.setAccessibleName(self.tr("Clip effect stack"))
        self._list.setMinimumWidth(0)
        self._list.setMaximumHeight(84)
        self._list.currentRowChanged.connect(self._on_row_changed)
        layout.addWidget(self._list, 2, 0, 1, 4)

        controls = QGridLayout()
        self._move_up = QPushButton(self.tr("Up"), self)
        self._move_up.setObjectName("movix-effect-move-up")
        self._move_down = QPushButton(self.tr("Down"), self)
        self._move_down.setObjectName("movix-effect-move-down")
        self._reset_button = QPushButton(self.tr("Reset Effect"), self)
        self._reset_button.setObjectName("movix-effect-reset")
        self._delete_button = QPushButton(self.tr("Delete Effect"), self)
        self._delete_button.setObjectName("movix-effect-delete")
        self._reset_button.setToolTip(self.tr(
            "Restore this effect parameters; the associated mask is kept."
        ))
        self._delete_button.setToolTip(self.tr(
            "Delete this effect together with its associated mask."
        ))
        self._enabled_check = QCheckBox(self.tr("Enabled"), self)
        self._enabled_check.setObjectName("movix-effect-enabled")
        self._bypass_check = QCheckBox(self.tr("Bypass (monitor)"), self)
        self._bypass_check.setObjectName("movix-effect-bypass")
        self._bypass_check.setToolTip(self.tr(
            "Temporarily skip this effect in Program Preview. "
            "It does not change the project, Undo or Export."
        ))
        self._move_up.clicked.connect(lambda: self._move(-1))
        self._move_down.clicked.connect(lambda: self._move(1))
        self._reset_button.clicked.connect(self._reset_effect)
        self._delete_button.clicked.connect(self._delete_effect)
        self._enabled_check.toggled.connect(self._commit_enabled)
        self._bypass_check.toggled.connect(self._commit_bypass)
        for column, widget in enumerate(
            (
                self._enabled_check,
                self._move_up,
                self._move_down,
                self._reset_button,
                self._delete_button,
                self._bypass_check,
            )
        ):
            widget.setMinimumWidth(0)
            if column in (1, 2):
                controls.addWidget(widget, 1, column - 1)
            else:
                row = 0 if column == 0 else column - 1
                controls.addWidget(widget, row, 0, 1, 2)
            if isinstance(widget, QCheckBox):
                controls.setAlignment(widget, Qt.AlignmentFlag.AlignLeft)
            self._effect_widgets.append(widget)
        layout.addLayout(controls, 3, 0, 1, 4)

        params = QGridLayout()
        params.setContentsMargins(0, 0, 0, 0)
        params.setSpacing(4)
        params.setColumnStretch(2, 1)
        self._param_sliders: dict[str, _InspectorSliderField] = {}
        self._crop_label = QLabel(self.tr("Crop L/T/R/B"), self)
        params.addWidget(self._crop_label, 0, 0, 1, 3)
        self._crop_editors: dict[str, QLineEdit] = {}
        crop_titles = {
            "left": self.tr("Left"),
            "top": self.tr("Top"),
            "right": self.tr("Right"),
            "bottom": self.tr("Bottom"),
        }
        for row, (field_name, object_name) in enumerate(
            self._CROP_FIELDS, start=1
        ):
            editor = self._param_editor(
                object_name,
                self.tr("Crop {side}").format(side=crop_titles[field_name]),
            )
            caption = QLabel(crop_titles[field_name], self)
            caption.setBuddy(editor)
            params.addWidget(caption, row, 0)
            params.addWidget(editor, row, 1)
            params.addWidget(
                self._param_slider(
                    field_name, editor, minimum=0.0, maximum=1.0, steps=100
                ),
                row,
                2,
            )
            self._crop_editors[field_name] = editor
            self._effect_widgets.append(editor)
        self._blur_label = QLabel(self.tr("Blur radius"), self)
        params.addWidget(self._blur_label, 5, 0, 1, 3)
        self._blur_editor = self._param_editor(
            "movix-effect-blur-radius", self.tr("Blur radius")
        )
        params.addWidget(self._blur_editor, 6, 1)
        params.addWidget(
            self._param_slider(
                "blur_radius",
                self._blur_editor,
                minimum=0.0,
                maximum=float(CLIP_EFFECT_BLUR_RADIUS_MAX),
                steps=int(CLIP_EFFECT_BLUR_RADIUS_MAX),
            ),
            6,
            2,
        )
        self._effect_widgets.append(self._blur_editor)
        self._sharpen_label = QLabel(self.tr("Sharpen amount"), self)
        params.addWidget(self._sharpen_label, 7, 0, 1, 3)
        self._sharpen_editor = self._param_editor(
            "movix-effect-sharpen-amount", self.tr("Sharpen amount")
        )
        params.addWidget(self._sharpen_editor, 8, 1)
        params.addWidget(
            self._param_slider(
                "sharpen_amount",
                self._sharpen_editor,
                minimum=0.0,
                maximum=1.0,
                steps=100,
            ),
            8,
            2,
        )
        self._effect_widgets.append(self._sharpen_editor)
        self._key_label = QLabel(self.tr("Chroma key"), self)
        params.addWidget(self._key_label, 9, 0, 1, 3)
        self._key_editors: dict[str, QLineEdit] = {}
        key_labels = {
            "key_red": (self.tr("Key red"), self.tr("Key color red channel")),
            "key_green": (
                self.tr("Key green"), self.tr("Key color green channel")
            ),
            "key_blue": (
                self.tr("Key blue"), self.tr("Key color blue channel")
            ),
            "similarity": (
                self.tr("Similarity"), self.tr("Chroma key similarity")
            ),
            "feather": (self.tr("Feather"), self.tr("Chroma key feather")),
        }
        for index, (field_name, object_name) in enumerate(self._KEY_FIELDS):
            caption_text, accessible = key_labels[field_name]
            editor = self._param_editor(object_name, accessible)
            caption = QLabel(caption_text, self)
            caption.setBuddy(editor)
            row = 10 + index
            params.addWidget(caption, row, 0)
            params.addWidget(editor, row, 1)
            params.addWidget(
                self._param_slider(
                    field_name, editor, minimum=0.0, maximum=1.0, steps=100
                ),
                row,
                2,
            )
            self._key_editors[field_name] = editor
            self._effect_widgets.append(editor)
        layout.addLayout(params, 4, 0, 1, 4)

        mask = QGridLayout()
        mask.setContentsMargins(0, 0, 0, 0)
        mask.setSpacing(4)
        mask.setColumnStretch(2, 1)
        mask.addWidget(QLabel(self.tr("Mask"), self), 0, 0)
        self._mask_shape = QComboBox(self)
        self._mask_shape.setObjectName("movix-effect-mask-shape")
        self._mask_shape.setAccessibleName(self.tr("Mask shape"))
        for shape, label in (
            (EffectMaskShape.RECTANGLE, self.tr("Rectangle")),
            (EffectMaskShape.ELLIPSE, self.tr("Ellipse")),
        ):
            self._mask_shape.addItem(label, shape)
        mask.addWidget(self._mask_shape, 0, 1, 1, 2)
        self._mask_editors: dict[str, QLineEdit] = {}
        self._mask_sliders: dict[str, _InspectorSliderField] = {}
        mask_labels = (
            self.tr("Center X"), self.tr("Center Y"), self.tr("Width"),
            self.tr("Height"), self.tr("Feather"),
        )
        mask_ranges = {
            "center_x": (0.0, 1.0, 200),
            "center_y": (0.0, 1.0, 200),
            "width": (0.01, 1.0, 199),
            "height": (0.01, 1.0, 199),
            "feather": (0.0, 1.0, 100),
        }
        for index, (field_name, object_name) in enumerate(self._MASK_FIELDS):
            editor = self._param_editor(
                object_name,
                self.tr("Mask {parameter}").format(
                    parameter=mask_labels[index]
                ),
                commit=False,
            )
            label = QLabel(mask_labels[index], self)
            label.setBuddy(editor)
            mask.addWidget(label, index + 1, 0)
            mask.addWidget(editor, index + 1, 1)
            minimum, maximum, steps = mask_ranges[field_name]
            mask.addWidget(
                self._param_slider(
                    f"mask_{field_name}",
                    editor,
                    minimum=minimum,
                    maximum=maximum,
                    steps=steps,
                    store=self._mask_sliders,
                ),
                index + 1,
                2,
            )
            self._mask_editors[field_name] = editor
            self._effect_widgets.append(editor)
        self._mask_invert = QCheckBox(self.tr("Invert"), self)
        self._mask_invert.setObjectName("movix-effect-mask-invert")
        mask.addWidget(
            self._mask_invert, 6, 0, 1, 3, Qt.AlignmentFlag.AlignLeft
        )
        self._mask_invert.toggled.connect(
            lambda _checked: self._preview_parameter_draft(mask_gesture=True)
        )
        self._mask_shape.currentIndexChanged.connect(
            lambda _index: self._preview_parameter_draft(mask_gesture=True)
        )
        self._mask_set = QPushButton(self.tr("Set Mask"), self)
        self._mask_set.setObjectName("movix-effect-mask-set")
        self._mask_reset = QPushButton(self.tr("Reset Mask"), self)
        self._mask_reset.setObjectName("movix-effect-mask-reset")
        self._mask_delete = QPushButton(self.tr("Delete Mask"), self)
        self._mask_delete.setObjectName("movix-effect-mask-delete")
        self._mask_reset.setToolTip(self.tr(
            "Restore this mask parameters; keep its shape and the effect."
        ))
        self._mask_delete.setToolTip(self.tr(
            "Remove only this mask; keep the associated effect."
        ))
        self._mask_set.clicked.connect(self._commit_mask)
        self._mask_reset.clicked.connect(self._reset_mask)
        self._mask_delete.clicked.connect(self._delete_mask)
        mask.addWidget(self._mask_set, 7, 0, 1, 3)
        mask.addWidget(self._mask_reset, 8, 0, 1, 3)
        mask.addWidget(self._mask_delete, 9, 0, 1, 3)
        for widget in (
            self._mask_shape,
            self._mask_invert,
            self._mask_set,
            self._mask_reset,
            self._mask_delete,
        ):
            self._effect_widgets.append(widget)
        layout.addLayout(mask, 5, 0, 1, 4)

        self._bypass_label = QLabel("", self)
        self._bypass_label.setObjectName("movix-effect-bypass-range")
        self._bypass_label.setWordWrap(True)
        layout.addWidget(self._bypass_label, 6, 0, 1, 4)
        # Visual Crop mode feedback: says whether the selected Crop entry can be
        # dragged on the Program canvas at the current frame, and why not.
        self._crop_hint = QLabel("", self)
        self._crop_hint.setObjectName("movix-effect-crop-hint")
        self._crop_hint.setWordWrap(True)
        self._crop_hint.setVisible(False)
        layout.addWidget(self._crop_hint, 7, 0, 1, 4)
        self.setVisible(False)

    def projection(self) -> ClipCompositingEditorProjection | None:
        return self._projection

    def set_crop_feedback(self, text: str) -> None:
        """Project the visual Crop mode state as one localized sentence."""

        value = text if isinstance(text, str) else ""
        self._crop_hint.setText(value)
        self._crop_hint.setVisible(bool(value))

    def crop_feedback_text(self) -> str:
        return self._crop_hint.text()

    def _set_crop_field_text(self, params: CropEffectParams) -> None:
        """Mirror one visual Crop draft into the exact numeric fields."""

        self._updating = True
        try:
            for field_name, _object_name in self._CROP_FIELDS:
                editor = self._crop_editors[field_name]
                if editor.isVisible():
                    editor.setText(
                        _fraction_text(getattr(params, field_name))
                    )
        finally:
            self._updating = False
            self._sync_param_sliders()

    def preview_crop_params(
        self, clip_id: object, effect_id: object, params: object,
    ) -> None:
        """Publish one canvas Crop candidate as this Clip's monitor draft.

        The canvas is a second view of the same entry: the numeric fields show
        the candidate, Preview composites it through the shared monitor draft
        path, and nothing is written to the Project before the release commit.
        """

        projection = self._projection
        effect = self.selected_effect()
        if (
            projection is None
            or effect is None
            or projection.clip_id != clip_id
            or effect.id != effect_id
            or not isinstance(effect.params, CropEffectParams)
        ):
            return
        if params is None:
            # Cancelling the canvas gesture restores the accepted insets in the
            # exact fields, so the panel never shows a value the Project does
            # not hold (and a following typed commit parses accepted + user
            # input only).
            self._set_crop_field_text(effect.params)
            self._clear_parameter_draft()
            return
        if not isinstance(params, CropEffectParams) or not effect.enabled:
            return
        self._set_crop_field_text(params)
        if params == effect.params:
            self._clear_parameter_draft()
            return
        try:
            candidate = MonitorEffectDraft(
                effect_id=effect.id,
                kind=effect.kind,
                params=params,
                mask=effect.mask,
            )
        except (TypeError, ValueError):
            self._clear_parameter_draft()
            return
        self._draft_binding = (projection.clip_id, projection.project_revision)
        self.parameter_draft_previewed.emit(
            MonitorVideoParameterDraft(
                projection.clip_id, effects=(candidate,),
            )
        )

    def commit_crop_params(
        self, clip_id: object, effect_id: object, params: object,
    ) -> None:
        """Submit one visual Crop release as a single history transaction."""

        projection = self._projection
        effect = self.selected_effect()
        if (
            projection is None
            or effect is None
            or projection.clip_id != clip_id
            or effect.id != effect_id
            or not isinstance(params, CropEffectParams)
        ):
            return
        if params == effect.params:
            self._clear_parameter_draft()
            return
        self.effect_params_committed.emit(
            projection.clip_id, effect.id, params
        )

    def select_effect(self, effect_id: str) -> None:
        """Select the entry addressed by a Timeline overlay."""
        for row in range(self._list.count()):
            if self._list.item(row).data(Qt.ItemDataRole.UserRole) == effect_id:
                self._list.setCurrentRow(row)
                return

    def selected_effect(self) -> ClipEffect | None:
        projection = self._projection
        if projection is None or self._selected_id is None:
            return None
        return projection.effect(self._selected_id)

    def set_projection(
        self, projection: ClipCompositingEditorProjection | None
    ) -> None:
        if projection is not None and not isinstance(
            projection, ClipCompositingEditorProjection
        ):
            raise TypeError(
                "projection must be a ClipCompositingEditorProjection or None"
            )
        previous_selection = self._selected_id
        self._projection = projection
        if projection is None:
            if self._draft_binding is not None:
                self._clear_parameter_draft()
        else:
            binding = (projection.clip_id, projection.project_revision)
            if (
                self._draft_binding is not None
                and self._draft_binding != binding
            ):
                self._clear_parameter_draft()
        if projection is None:
            self._selected_id = None
            self._last_effect_count = 0
            self._list.clear()
            for editor in (
                *self._crop_editors.values(),
                self._blur_editor,
                self._sharpen_editor,
                *self._key_editors.values(),
                *self._mask_editors.values(),
            ):
                editor.clear()
            self._bypass_label.clear()
            self.setVisible(False)
            return
        self.setVisible(True)
        self._updating = True
        self._list.clear()
        for index, effect in enumerate(projection.effects):
            mask = self.tr("mask") if effect.mask is not None else ""
            state = self.tr("on") if effect.enabled else self.tr("off")
            kind = self.tr(_EFFECT_KIND_TEXT[effect.kind])
            item = QListWidgetItem(
                f"{index + 1}. {kind} ({state}) {mask}".strip()
            )
            item.setData(Qt.ItemDataRole.UserRole, effect.id)
            self._list.addItem(item)
        selection = previous_selection
        if (
            len(projection.effects) > self._last_effect_count
            and projection.effects
        ):
            # Add Effect selects the new entry (FXK-REQ-039).
            selection = projection.effects[-1].id
        if selection is not None and projection.effect(selection) is None:
            selection = None
        self._selected_id = selection
        if selection is not None:
            for row in range(self._list.count()):
                if (
                    self._list.item(row).data(Qt.ItemDataRole.UserRole)
                    == selection
                ):
                    self._list.setCurrentRow(row)
                    break
        elif projection.effects:
            self._list.setCurrentRow(0)
            self._selected_id = projection.effects[0].id
        self._last_effect_count = len(projection.effects)
        self._updating = False
        self._sync_fields()

    def _on_row_changed(self, row: int) -> None:
        if self._updating:
            return
        item = self._list.item(row) if row >= 0 else None
        self._selected_id = (
            None if item is None else item.data(Qt.ItemDataRole.UserRole)
        )
        # The edited entry changed: a draft published for the previous entry
        # belongs to that entry only.
        self._clear_parameter_draft()
        self._sync_fields()
        if self._projection is not None and self._selected_id is not None:
            self.effect_selection_changed.emit(
                self._projection.clip_id, self._selected_id
            )

    def _current_index(self) -> int | None:
        projection = self._projection
        if projection is None or self._selected_id is None:
            return None
        for index, effect in enumerate(projection.effects):
            if effect.id == self._selected_id:
                return index
        return None

    def _sync_fields(self) -> None:
        projection = self._projection
        effect = self.selected_effect()
        index = self._current_index()
        self._updating = True
        try:
            for widget in self._effect_widgets:
                widget.setEnabled(effect is not None)
            for label, kind in (
                (self._crop_label, ClipEffectKind.CROP),
                (self._blur_label, ClipEffectKind.BLUR),
                (self._sharpen_label, ClipEffectKind.SHARPEN),
                (self._key_label, ClipEffectKind.CHROMA_KEY),
            ):
                label.setVisible(effect is not None and effect.kind == kind)
            if projection is None or effect is None:
                self._bypass_label.clear()
                self.set_crop_feedback("")
                self._mask_set.setVisible(False)
                self._mask_reset.setVisible(False)
                self._mask_delete.setVisible(False)
                for editor in (
                    *self._crop_editors.values(),
                    self._blur_editor,
                    self._sharpen_editor,
                    *self._key_editors.values(),
                    *self._mask_editors.values(),
                ):
                    editor.clear()
                self.mask_overlay_changed.emit(None)
                return
            self.mask_overlay_changed.emit(
                effect.mask if effect.supports_mask else None
            )
            for widget in (
                self._mask_set,
                self._mask_reset,
                self._mask_delete,
            ):
                widget.setVisible(True)
            for editor in (
                *self._crop_editors.values(),
                self._blur_editor,
                self._sharpen_editor,
                *self._key_editors.values(),
            ):
                editor.setVisible(False)
            self._enabled_check.setChecked(effect.enabled)
            self._bypass_check.setChecked(
                projection.bypassed_effect_id == effect.id
            )
            if isinstance(effect.params, CropEffectParams):
                for field_name, _object_name in self._CROP_FIELDS:
                    editor = self._crop_editors[field_name]
                    editor.setVisible(True)
                    editor.setText(
                        _fraction_text(getattr(effect.params, field_name))
                    )
            elif isinstance(effect.params, BlurEffectParams):
                self._blur_editor.setVisible(True)
                self._blur_editor.setText(
                    _fraction_text(effect.params.radius)
                )
            elif isinstance(effect.params, SharpenEffectParams):
                self._sharpen_editor.setVisible(True)
                self._sharpen_editor.setText(
                    _fraction_text(effect.params.amount)
                )
            elif isinstance(effect.params, ChromaKeyEffectParams):
                for field_name, _object_name in self._KEY_FIELDS:
                    editor = self._key_editors[field_name]
                    editor.setVisible(True)
                    editor.setText(
                        _fraction_text(getattr(effect.params, field_name))
                    )
            self._move_up.setEnabled(index is not None and index > 0)
            self._move_down.setEnabled(
                index is not None and index < len(projection.effects) - 1
            )
            supports_mask = effect.supports_mask
            for widget in (
                self._mask_shape,
                self._mask_invert,
                *self._mask_editors.values(),
            ):
                widget.setEnabled(supports_mask)
            self._mask_set.setEnabled(supports_mask)
            self._mask_reset.setEnabled(
                supports_mask and effect.mask is not None
            )
            self._mask_delete.setEnabled(
                supports_mask and effect.mask is not None
            )
            mask = effect.mask or EffectMask()
            shape_index = self._mask_shape.findData(mask.shape)
            if shape_index < 0:
                shape_index = self._mask_shape.findData(mask.shape.value)
            if shape_index >= 0:
                self._mask_shape.setCurrentIndex(shape_index)
            for field_name, _object_name in self._MASK_FIELDS:
                self._mask_editors[field_name].setText(
                    _fraction_text(getattr(mask, field_name))
                )
            self._mask_invert.setChecked(mask.invert)
            if projection.bypassed_effect_id == effect.id:
                self._bypass_label.setText(self.tr(
                    "Bypassed for Program comparison: {kind} ({clip}). "
                    "Monitor only; Export uses the saved stack."
                ).format(kind=effect.kind.value, clip=projection.clip_id))
            else:
                self._bypass_label.setText(self.tr(
                    "Selected effect only. Bypass affects Program Preview "
                    "without changing the project."
                ))
            if not isinstance(effect.params, CropEffectParams):
                self.set_crop_feedback("")
        finally:
            self._updating = False
            self._sync_param_sliders()

    def _move(self, delta: int) -> None:
        projection = self._projection
        index = self._current_index()
        effect = self.selected_effect()
        if projection is None or index is None or effect is None:
            return
        target = index + delta
        if target < 0 or target >= len(projection.effects):
            return
        self.effect_move_requested.emit(projection.clip_id, effect.id, target)

    def _reset_effect(self) -> None:
        projection = self._projection
        effect = self.selected_effect()
        if projection is not None and effect is not None:
            self.effect_reset_requested.emit(projection.clip_id, effect.id)

    def _delete_effect(self) -> None:
        projection = self._projection
        effect = self.selected_effect()
        if projection is not None and effect is not None:
            self.effect_remove_requested.emit(projection.clip_id, effect.id)

    def _commit_enabled(self, enabled: bool) -> None:
        if self._updating:
            return
        projection = self._projection
        effect = self.selected_effect()
        if projection is None or effect is None or effect.enabled == enabled:
            return
        self.effect_enabled_requested.emit(
            projection.clip_id, effect.id, bool(enabled)
        )

    def _commit_bypass(self, bypassed: bool) -> None:
        if self._updating:
            return
        projection = self._projection
        effect = self.selected_effect()
        if projection is None or effect is None:
            return
        self.effect_bypass_toggled.emit(
            projection.clip_id, effect.id, bool(bypassed)
        )

    def _parsed_params(self, effect: ClipEffect) -> object:
        """Return the candidate parameters of one entry, or ``_INVALID``.

        One parser serves both the monitor draft and the single commit
        boundary, so the value the monitor previews is exactly the value the
        following commit submits.
        """

        try:
            if isinstance(effect.params, CropEffectParams):
                values = {}
                for field_name, _object_name in self._CROP_FIELDS:
                    parsed = _parse_fraction(
                        self._crop_editors[field_name].text()
                    )
                    if parsed is None:
                        return _INVALID
                    values[field_name] = parsed
                return CropEffectParams(**values)
            if isinstance(effect.params, BlurEffectParams):
                parsed = _parse_fraction(self._blur_editor.text())
                if parsed is None:
                    return _INVALID
                return BlurEffectParams(parsed)
            if isinstance(effect.params, SharpenEffectParams):
                parsed = _parse_fraction(self._sharpen_editor.text())
                if parsed is None:
                    return _INVALID
                return SharpenEffectParams(parsed)
            if isinstance(effect.params, ChromaKeyEffectParams):
                values = {}
                for field_name, _object_name in self._KEY_FIELDS:
                    parsed = _parse_fraction(
                        self._key_editors[field_name].text()
                    )
                    if parsed is None:
                        return _INVALID
                    values[field_name] = parsed
                return ChromaKeyEffectParams(**values)
        except (TypeError, ValueError, CoreError):
            return _INVALID
        return _INVALID

    def _parsed_mask(self, effect: ClipEffect) -> object:
        """Return the candidate static mask of one entry, or ``_INVALID``.

        An entry that does not support a mask keeps its persisted value, so a
        draft can never introduce a mask the Clip does not hold.
        """

        if not effect.supports_mask:
            return effect.mask
        values = {}
        for field_name, _object_name in self._MASK_FIELDS:
            parsed = _parse_fraction(self._mask_editors[field_name].text())
            if parsed is None:
                return _INVALID
            values[field_name] = parsed
        raw_shape = self._mask_shape.currentData()
        try:
            shape = (
                raw_shape
                if isinstance(raw_shape, EffectMaskShape)
                else EffectMaskShape(raw_shape)
            )
            return EffectMask(
                shape=shape,
                center_x=values["center_x"],
                center_y=values["center_y"],
                width=values["width"],
                height=values["height"],
                feather=values["feather"],
                invert=self._mask_invert.isChecked(),
            )
        except (TypeError, ValueError, CoreError):
            return _INVALID

    def _preview_parameter_draft(self, *, mask_gesture: bool) -> None:
        """Publish the current candidate entry as the monitor parameter draft.

        The draft is the exact value the following commit would submit: a
        parameter gesture only drafts parameters (and keeps the accepted mask),
        while a mask gesture only drafts the static mask (and keeps the accepted
        parameters). It therefore never introduces a mask the Project does not
        hold, never moves the mask's composite Apply boundary, and never adds,
        enables, re-orders or removes an entry.
        """

        if self._updating:
            return
        projection = self._projection
        effect = self.selected_effect()
        if projection is None or effect is None or not effect.enabled:
            return
        params: object = effect.params
        mask: object = effect.mask
        if mask_gesture:
            mask = self._parsed_mask(effect)
            if mask is _INVALID:
                return
        else:
            params = self._parsed_params(effect)
            if params is _INVALID:
                return
        if params == effect.params and mask == effect.mask:
            self._clear_parameter_draft()
            return
        try:
            candidate = MonitorEffectDraft(
                effect_id=effect.id,
                kind=effect.kind,
                params=params,
                mask=mask,
            )
        except (TypeError, ValueError):
            # The candidate is not a legal parameter draft of this entry kind;
            # the commit boundary reports the same rejection, so no preview is
            # published for a value the Project could not accept.
            self._clear_parameter_draft()
            return
        self._draft_binding = (projection.clip_id, projection.project_revision)
        self.parameter_draft_previewed.emit(
            MonitorVideoParameterDraft(
                projection.clip_id, effects=(candidate,),
            )
        )

    def _clear_parameter_draft(self) -> None:
        """Reclaim the monitor draft this panel published, if any.

        A clear is only published while this panel really owns the live draft;
        an ordinary projection or entry switch must not flush another surface's
        pending candidate.
        """

        if self._draft_binding is None:
            return
        self._draft_binding = None
        self.parameter_draft_previewed.emit(None)

    def _commit_params(self) -> None:
        if self._updating:
            return
        projection = self._projection
        effect = self.selected_effect()
        if projection is None or effect is None:
            return
        params = self._parsed_params(effect)
        if params is _INVALID:
            self._sync_fields()
            self._clear_parameter_draft()
            return
        if params == effect.params:
            # A no-op submission branches no history; the monitor draft that
            # showed the same value is reclaimed with it.
            self._clear_parameter_draft()
            return
        self.effect_params_committed.emit(
            projection.clip_id, effect.id, params
        )

    def _commit_mask(self) -> None:
        if self._updating:
            return
        projection = self._projection
        effect = self.selected_effect()
        if projection is None or effect is None or not effect.supports_mask:
            return
        mask = self._parsed_mask(effect)
        if mask is _INVALID:
            self._sync_fields()
            self._clear_parameter_draft()
            return
        if mask == effect.mask:
            self._clear_parameter_draft()
            return
        self.effect_mask_committed.emit(projection.clip_id, effect.id, mask)

    def _reset_mask(self) -> None:
        projection = self._projection
        effect = self.selected_effect()
        if projection is not None and effect is not None and effect.mask is not None:
            self.effect_mask_reset_requested.emit(projection.clip_id, effect.id)

    def _delete_mask(self) -> None:
        projection = self._projection
        effect = self.selected_effect()
        if projection is not None and effect is not None and effect.mask is not None:
            self.effect_mask_remove_requested.emit(projection.clip_id, effect.id)


_KEYFRAME_PARAMETER_LABELS = {
    AnimatableParameter.POSITION: QT_TRANSLATE_NOOP(
        "_ClipKeyframePanel", "Position"
    ),
    AnimatableParameter.SCALE: QT_TRANSLATE_NOOP(
        "_ClipKeyframePanel", "Scale"
    ),
    AnimatableParameter.ROTATION: QT_TRANSLATE_NOOP(
        "_ClipKeyframePanel", "Rotation"
    ),
    AnimatableParameter.OPACITY: QT_TRANSLATE_NOOP(
        "_ClipKeyframePanel", "Clip opacity"
    ),
}

_KEYFRAME_INTERPOLATION_LABELS = {
    KeyframeInterpolation.HOLD: QT_TRANSLATE_NOOP(
        "_ClipKeyframePanel", "Hold"
    ),
    KeyframeInterpolation.LINEAR: QT_TRANSLATE_NOOP(
        "_ClipKeyframePanel", "Linear"
    ),
    KeyframeInterpolation.EASE_IN: QT_TRANSLATE_NOOP(
        "_ClipKeyframePanel", "Ease In"
    ),
    KeyframeInterpolation.EASE_OUT: QT_TRANSLATE_NOOP(
        "_ClipKeyframePanel", "Ease Out"
    ),
    KeyframeInterpolation.EASE_IN_OUT: QT_TRANSLATE_NOOP(
        "_ClipKeyframePanel", "Ease In Out"
    ),
}


class _ClipKeyframePanel(QWidget):
    """Inspector keyframe editor for the four animatable Clip parameters.

    The panel only emits intent; it never writes Project state. It shows the
    current evaluated value, whether the parameter is animated, whether the
    current frame hits a keyframe, and the Add/Delete availability with the
    blocking reason. Previous/Next navigate the current parameter's visible
    points only, and the interpolation selector targets the outgoing segment of
    the point under the playhead.
    """

    parameter_selected = Signal(object)
    add_requested = Signal(object, object, object)
    delete_requested = Signal(object, object, object)
    value_committed = Signal(object, object, object)
    interpolation_committed = Signal(object, object, object, object)
    navigate_requested = Signal(object, object, bool)
    reset_requested = Signal(object, object)

    _PARAMETER_OBJECT_NAMES = {
        AnimatableParameter.POSITION: "movix-keyframe-parameter-position",
        AnimatableParameter.SCALE: "movix-keyframe-parameter-scale",
        AnimatableParameter.ROTATION: "movix-keyframe-parameter-rotation",
        AnimatableParameter.OPACITY: "movix-keyframe-parameter-opacity",
    }

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-preview-keyframes")
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self._projection: ClipKeyframeProjection | None = None
        self._selected: AnimatableParameter | None = None

        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.setSizeConstraint(QGridLayout.SizeConstraint.SetMinimumSize)

        self._parameter_combo = QComboBox(self)
        self._parameter_combo.setObjectName("movix-keyframe-parameter")
        self._parameter_combo.setAccessibleName(self.tr("Keyframe parameter"))
        self._parameter_combo.setMinimumWidth(0)
        self._parameter_combo.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        for parameter in ANIMATABLE_PARAMETERS:
            self._parameter_combo.addItem(
                self.tr(_KEYFRAME_PARAMETER_LABELS[parameter]), parameter
            )
        self._parameter_combo.currentIndexChanged.connect(
            self._on_parameter_changed
        )
        layout.addWidget(self._parameter_combo, 0, 0, 1, 2)

        self._state_label = QLabel(self)
        self._state_label.setObjectName("movix-keyframe-state")
        self._state_label.setAccessibleName(self.tr("Keyframe state"))
        self._state_label.setMinimumWidth(0)
        self._state_label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self._state_label.setWordWrap(True)
        layout.addWidget(self._state_label, 1, 0, 1, 2)

        value_caption = QLabel(self.tr("Value"), self)
        value_caption.setMinimumWidth(0)
        layout.addWidget(value_caption, 2, 0)
        self._value_field = QLineEdit(self)
        self._value_field.setObjectName("movix-keyframe-value")
        self._value_field.setAccessibleName(self.tr("Keyframe value"))
        self._value_field.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._value_field.setMinimumWidth(96)
        self._value_field.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self._value_field.editingFinished.connect(self._commit_value)
        layout.addWidget(self._value_field, 2, 1)

        self._interpolation_combo = QComboBox(self)
        self._interpolation_combo.setObjectName("movix-keyframe-interpolation")
        self._interpolation_combo.setAccessibleName(
            self.tr("Keyframe interpolation")
        )
        self._interpolation_combo.setMinimumWidth(0)
        self._interpolation_combo.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        for interpolation in KeyframeInterpolation:
            self._interpolation_combo.addItem(
                self.tr(_KEYFRAME_INTERPOLATION_LABELS[interpolation]),
                interpolation,
            )
        self._interpolation_combo.currentIndexChanged.connect(
            self._on_interpolation_changed
        )
        layout.addWidget(self._interpolation_combo, 3, 0, 1, 2)

        self._previous_button = QPushButton(self.tr("Previous"), self)
        self._previous_button.setObjectName("movix-keyframe-previous")
        self._previous_button.clicked.connect(lambda: self._navigate(False))
        self._next_button = QPushButton(self.tr("Next"), self)
        self._next_button.setObjectName("movix-keyframe-next")
        self._next_button.clicked.connect(lambda: self._navigate(True))
        self._add_button = QPushButton(self.tr("Add Keyframe"), self)
        self._add_button.setObjectName("movix-keyframe-add")
        self._add_button.clicked.connect(self._add)
        self._delete_button = QPushButton(self.tr("Delete Keyframe"), self)
        self._delete_button.setObjectName("movix-keyframe-delete")
        self._delete_button.clicked.connect(self._delete)
        self._reset_button = QPushButton(self.tr("Reset Animation"), self)
        self._reset_button.setObjectName("movix-keyframe-reset")
        self._reset_button.setToolTip(self.tr(
            "Delete every keyframe of this parameter and restore its default "
            "value."
        ))
        self._reset_button.clicked.connect(self._reset)
        self._feedback_label = QLabel("", self)
        self._feedback_label.setObjectName("movix-keyframe-feedback")
        self._feedback_label.setAccessibleName(self.tr("Keyframe feedback"))
        self._feedback_label.setWordWrap(True)
        self._feedback_label.setMinimumWidth(0)
        self._feedback_label.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
        )
        action_layout = QVBoxLayout()
        for button in (
            self._previous_button,
            self._next_button,
            self._add_button,
            self._delete_button,
            self._reset_button,
        ):
            button.setMinimumWidth(0)
            button.setSizePolicy(
                QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
            )
            action_layout.addWidget(button, 1)
        layout.addLayout(action_layout, 4, 0, 1, 2)
        layout.addWidget(self._feedback_label, 5, 0, 1, 2)

        self._set_enabled(False)
        self.setVisible(False)

    def set_feedback(self, text: str) -> None:
        """Show or clear the bounded refusal sentence for the last action."""

        self._feedback_label.setText(text)

    def projection(self) -> ClipKeyframeProjection | None:
        return self._projection

    def selected_parameter(self) -> AnimatableParameter | None:
        return self._selected

    def set_projection(
        self, projection: ClipKeyframeProjection | None
    ) -> None:
        if projection is not None and not isinstance(
            projection, ClipKeyframeProjection
        ):
            raise TypeError(
                "projection must be a ClipKeyframeProjection or None"
            )
        self._projection = projection
        if projection is None:
            self._set_enabled(False)
            self._state_label.clear()
            self._value_field.clear()
            self.setVisible(False)
            return
        self.setVisible(True)
        self._set_enabled(True)
        selected = projection.selected_parameter
        if selected is None:
            selected = ANIMATABLE_PARAMETERS[0]
        self._selected = selected
        blocked = self._parameter_combo.blockSignals(True)
        self._parameter_combo.setCurrentIndex(
            ANIMATABLE_PARAMETERS.index(selected)
        )
        self._parameter_combo.blockSignals(blocked)
        self._refresh()

    def _refresh(self) -> None:
        projection = self._projection
        selected = self._selected
        if projection is None or selected is None:
            return
        state = projection.parameter(selected)
        if not state.is_animated:
            status = self.tr("Static")
        elif state.is_on_keyframe:
            status = self.tr("On keyframe")
        else:
            status = self.tr("Animated")
        self._state_label.setText(
            self.tr("{state} - {count} keyframe(s)").format(
                state=status, count=state.keyframe_count
            )
        )
        self._value_field.setText(format_parameter_value(state.evaluated_value))
        self._value_field.setToolTip(
            ""
            if state.is_animated
            else self.tr(
                "Editing a static parameter; add a keyframe to animate it."
            )
        )
        self._add_button.setEnabled(state.can_add)
        self._add_button.setToolTip(
            ""
            if state.can_add
            else self.tr(
                "The current frame already carries a keyframe for this "
                "parameter; change its value or delete it instead."
            )
        )
        self._delete_button.setEnabled(state.can_delete)
        self._delete_button.setToolTip(
            ""
            if state.can_delete
            else self.tr("The current frame is not on a keyframe.")
        )
        self._previous_button.setEnabled(state.has_previous)
        self._next_button.setEnabled(state.has_next)
        self._reset_button.setEnabled(
            state.is_animated or self._is_non_default(state)
        )
        blocked = self._interpolation_combo.blockSignals(True)
        if state.interpolation is None:
            self._interpolation_combo.setCurrentIndex(-1)
            self._interpolation_combo.setEnabled(False)
            self._interpolation_combo.setToolTip(
                self.tr(
                    "Interpolation applies to the segment after a keyframe."
                )
            )
        else:
            values = tuple(KeyframeInterpolation)
            self._interpolation_combo.setCurrentIndex(
                values.index(state.interpolation)
            )
            self._interpolation_combo.setEnabled(True)
            self._interpolation_combo.setToolTip(
                self.tr("Interpolation of the segment after this keyframe.")
            )
        self._interpolation_combo.blockSignals(blocked)

    def _is_non_default(self, state: KeyframeParameterProjection) -> bool:
        if state.parameter is AnimatableParameter.POSITION:
            return state.evaluated_value != PositionValue()
        defaults = {
            AnimatableParameter.SCALE: Fraction(1),
            AnimatableParameter.ROTATION: Fraction(0),
            AnimatableParameter.OPACITY: Fraction(1),
        }
        return state.evaluated_value != defaults[state.parameter]

    def _set_enabled(self, enabled: bool) -> None:
        for widget in (
            self._parameter_combo,
            self._value_field,
            self._interpolation_combo,
            self._previous_button,
            self._next_button,
            self._add_button,
            self._delete_button,
            self._reset_button,
        ):
            widget.setEnabled(enabled)

    def _on_parameter_changed(self, _index: int) -> None:
        parameter = _coerce_animatable_parameter(
            self._parameter_combo.currentData()
        )
        if parameter is None:
            return
        self._selected = parameter
        self._refresh()
        self.parameter_selected.emit(parameter)

    def _navigate(self, forward: bool) -> None:
        projection = self._projection
        selected = self._selected
        if projection is None or selected is None:
            return
        self.navigate_requested.emit(projection.clip_id, selected, forward)

    def _add(self) -> None:
        projection = self._projection
        selected = self._selected
        if projection is None or selected is None:
            return
        state = projection.parameter(selected)
        self.add_requested.emit(projection.clip_id, selected, state.evaluated_value)

    def _delete(self) -> None:
        projection = self._projection
        selected = self._selected
        if projection is None or selected is None:
            return
        state = projection.parameter(selected)
        if state.current_keyframe_id is None:
            return
        self.delete_requested.emit(
            projection.clip_id, selected, state.current_keyframe_id
        )

    def _reset(self) -> None:
        projection = self._projection
        selected = self._selected
        if projection is None or selected is None:
            return
        self.reset_requested.emit(projection.clip_id, selected)

    def _commit_value(self) -> None:
        projection = self._projection
        selected = self._selected
        if projection is None or selected is None:
            return
        state = projection.parameter(selected)
        parsed = _parse_parameter_value(selected, self._value_field.text())
        if parsed is None:
            self._refresh()
            return
        if parsed == state.evaluated_value:
            return
        self.value_committed.emit(projection.clip_id, selected, parsed)

    def _on_interpolation_changed(self, _index: int) -> None:
        projection = self._projection
        selected = self._selected
        if projection is None or selected is None:
            return
        state = projection.parameter(selected)
        interpolation = _coerce_keyframe_interpolation(
            self._interpolation_combo.currentData()
        )
        if state.current_keyframe_id is None or interpolation is None:
            return
        if interpolation is state.interpolation:
            return
        self.interpolation_committed.emit(
            projection.clip_id,
            selected,
            state.current_keyframe_id,
            interpolation,
        )


def _coerce_animatable_parameter(
    value: object,
) -> AnimatableParameter | None:
    """Coerce Qt combo data back to the closed animatable parameter.

    Qt stores a ``str`` subclass enum as a plain string item value, so the
    panel must map it back explicitly rather than relying on ``isinstance``.
    """

    if isinstance(value, AnimatableParameter):
        return value
    if isinstance(value, str):
        try:
            return AnimatableParameter(value)
        except ValueError:
            return None
    return None


def _coerce_keyframe_interpolation(
    value: object,
) -> KeyframeInterpolation | None:
    """Coerce Qt combo data back to the closed keyframe interpolation."""

    if isinstance(value, KeyframeInterpolation):
        return value
    if isinstance(value, str):
        try:
            return KeyframeInterpolation(value)
        except ValueError:
            return None
    return None


def _parse_parameter_value(
    parameter: AnimatableParameter,
    text: str,
) -> Fraction | PositionValue | None:
    """Parse one Inspector draft into an exact value, or ``None`` on failure."""

    if parameter is AnimatableParameter.POSITION:
        parts = [part.strip() for part in text.split(",")]
        if len(parts) != 2:
            return None
        parsed = [_parse_fraction(part) for part in parts]
        if any(value is None for value in parsed):
            return None
        return PositionValue(parsed[0], parsed[1])  # type: ignore[arg-type]
    return _parse_fraction(text)


class _AnimationPresetPanel(QWidget):
    """Entrance/exit animation presets that expand into real keyframes.

    The panel only chooses a preset and a duration in whole Sequence edit
    frames; the app planner decides which parameter it animates and which exact
    Clip-local times and values it records, and the existing keyframe commands
    then own the single atomic transaction. There is no parallel animation model
    and no automatic keyframe on any value edit.
    """

    apply_requested = Signal(object, object, int)

    _LABELS = (
        (ClipAnimationPreset.FADE_IN, "Fade in"),
        (ClipAnimationPreset.FADE_OUT, "Fade out"),
        (ClipAnimationPreset.SLIDE_IN, "Slide in"),
        (ClipAnimationPreset.SLIDE_OUT, "Slide out"),
        (ClipAnimationPreset.ZOOM_IN, "Zoom in"),
        (ClipAnimationPreset.ZOOM_OUT, "Zoom out"),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-preview-animation-presets")
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        self._clip_id: str | None = None
        self._edit_rate: FrameRate | None = None
        self._available = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        # One compact row: the preset, its length in frames and the explicit
        # apply entry. The section is identified by the combo's accessible name
        # and tooltips so the entry never forces the Program monitor to grow a
        # whole extra label row at the minimum window size.
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        self._preset_combo = QComboBox(self)
        self._preset_combo.setObjectName("movix-preview-animation-preset")
        self._preset_combo.setAccessibleName(self.tr("Animation preset"))
        for preset, label in self._LABELS:
            self._preset_combo.addItem(self.tr(label), preset.value)
        self._preset_combo.setMinimumWidth(96)
        self._preset_combo.setMaximumWidth(160)
        self._preset_combo.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        row.addWidget(self._preset_combo, 0)
        self._duration_spin = QSpinBox(self)
        self._duration_spin.setObjectName("movix-preview-animation-duration")
        self._duration_spin.setAccessibleName(
            self.tr("Animation duration in Sequence frames")
        )
        self._duration_spin.setRange(1, 250)
        self._duration_spin.setValue(
            CLIP_ANIMATION_PRESET_DEFAULT_FRAMES
        )
        self._duration_spin.setMinimumWidth(72)
        self._duration_spin.setMaximumWidth(120)
        self._duration_spin.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        row.addWidget(self._duration_spin, 0)
        duration_caption = QLabel(self.tr("frames"), self)
        duration_caption.setMinimumWidth(0)
        row.addWidget(duration_caption, 0)
        self._apply_button = QPushButton(self.tr("Apply preset"), self)
        self._apply_button.setObjectName("movix-preview-animation-apply")
        self._apply_button.setAccessibleName(self.tr("Apply preset"))
        self._apply_button.setToolTip(self.tr(
            "Expand the chosen preset into Clip keyframes in one undoable step. "
            "A parameter that already has keyframes is refused; reset its "
            "animation first."
        ))
        self._apply_button.setMinimumWidth(0)
        self._apply_button.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self._apply_button.clicked.connect(self._apply)
        row.addWidget(self._apply_button, 0)
        layout.addLayout(row)
        self._feedback = QLabel("", self)
        self._feedback.setObjectName("movix-preview-animation-feedback")
        self._feedback.setAccessibleName(
            self.tr("Animation preset status")
        )
        self._feedback.setWordWrap(True)
        self._feedback.setMinimumWidth(0)
        self._feedback.setVisible(False)
        layout.addWidget(self._feedback)
        self._set_available(False)

    def set_state(
        self,
        *,
        clip_id: str | None,
        clip_frames: int | None,
        edit_rate: FrameRate | None,
        track_locked: bool,
    ) -> None:
        """Bind the preset entry to one Clip's exact frame budget.

        ``clip_frames`` is the whole number of edit frames the Clip occupies, so
        the duration control can never propose a preset longer than the Clip.
        """

        self._clip_id = clip_id
        self._edit_rate = edit_rate
        available = (
            clip_id is not None
            and clip_frames is not None
            and clip_frames > 0
            and edit_rate is not None
            and not track_locked
        )
        if available:
            self._duration_spin.setRange(1, max(1, clip_frames))
            if self._duration_spin.value() > clip_frames:
                self._duration_spin.setValue(clip_frames)
        self._set_available(available)

    def _set_available(self, available: bool) -> None:
        self._available = available
        self._preset_combo.setEnabled(available)
        self._duration_spin.setEnabled(available)
        self._apply_button.setEnabled(available)
        # A Clip-bound entry disappears when no single video Clip owns it, so
        # it never steals height from the Program monitor or fakes an entry.
        self.setVisible(available)
        if not available:
            self.set_feedback("")

    def set_feedback(self, text: str) -> None:
        self._feedback.setText(text)
        self._feedback.setVisible(bool(text))

    def _apply(self) -> None:
        if not self._available or self._clip_id is None:
            return
        token = self._preset_combo.currentData()
        if not isinstance(token, str):
            return
        try:
            preset = ClipAnimationPreset(token)
        except ValueError:
            return
        self.apply_requested.emit(
            self._clip_id, preset, int(self._duration_spin.value())
        )


class ReferencePreviewPanel(QWidget):
    """Display platform-independent preview state and emit transport requests."""

    play_requested = Signal()
    pause_requested = Signal()
    retry_requested = Signal()
    seek_requested = Signal(object)
    step_prev_requested = Signal()
    step_next_requested = Signal()
    scrub_started = Signal()
    scrub_updated = Signal(object)
    scrub_released = Signal()
    record_in_requested = Signal()
    record_out_requested = Signal()
    clear_record_range_requested = Signal()
    clip_transform_committed = Signal(object, object)
    clip_opacity_committed = Signal(object, object)
    clip_mirror_committed = Signal(object, object)
    clip_speed_committed = Signal(object, object)
    clip_freeze_requested = Signal(object, object)
    clip_blend_mode_committed = Signal(object, object)
    effect_add_requested = Signal(object)
    effect_selection_changed = Signal(object, object)
    effect_remove_requested = Signal(object, object)
    effect_enabled_requested = Signal(object, object, bool)
    effect_move_requested = Signal(object, object, int)
    effect_reset_requested = Signal(object, object)
    effect_params_committed = Signal(object, object, object)
    effect_mask_committed = Signal(object, object, object)
    effect_mask_reset_requested = Signal(object, object)
    effect_mask_remove_requested = Signal(object, object)
    effect_bypass_toggled = Signal(object, object, bool)
    # One uncommitted parameter candidate of the selected Clip (Transform,
    # Opacity, effect parameter or static mask) as the session-only monitor
    # parameter draft; ``None`` reclaims it.
    parameter_draft_previewed = Signal(object)
    monitor_zoom_changed = Signal(float)
    # One explicit Preview raster quality choice (``PreviewQualityChoice``).
    # Session-only monitor preference: it never enters Project/history/dirty.
    preview_quality_changed = Signal(object)
    # The physical pixels the Program canvas actually draws
    # (canvas rect x device pixel ratio). Session-only runtime feedback.
    monitor_display_pixels_changed = Signal(int, int)
    # What one accepted frame cost this monitor to become display pixels
    # (``PreviewDisplayCost``): source image -> pixmap -> smooth scale. It is
    # measured work of that one call, never the interval between two events,
    # and it never enters Project/history/dirty/revision.
    preview_display_cost_measured = Signal(object)
    # True while a monitor parameter gesture (composition drag or an Inspector
    # slider operation of this monitor) owns Escape, so the window-level Escape
    # shortcut yields to it.
    parameter_gesture_changed = Signal(bool)
    keyframe_parameter_selected = Signal(object)
    keyframe_add_requested = Signal(object, object, object)
    keyframe_delete_requested = Signal(object, object, object)
    keyframe_value_committed = Signal(object, object, object)
    keyframe_interpolation_committed = Signal(object, object, object, object)
    keyframe_navigate_requested = Signal(object, object, bool)
    keyframe_reset_requested = Signal(object, object)
    # Inline parameter keyframe entries reuse the same Workspace handlers.
    keyframe_toggle_requested = Signal(object, object)
    keyframe_navigate_from_dot_requested = Signal(object, bool)
    keyframe_reset_from_dot_requested = Signal(object)
    # One of the six single-object canvas alignments.
    alignment_requested = Signal(object)
    # One explicit frame-size intent for one Clip: ``ClipFitMode``.
    frame_size_requested = Signal(object)
    # ``(clip_id, preset, duration_frames)`` for one animation preset.
    animation_preset_requested = Signal(object, object, int)
    # One context-menu request from the Program canvas at a global position.
    canvas_context_menu_requested = Signal(object)
    # Canvas multi-selection: a click and a blank sweep only move the one
    # selection owner, and a gesture on the shared boundary commits exactly one
    # batch Transform transaction.
    canvas_object_clicked = Signal(object, bool)
    canvas_marquee_selected = Signal(object, bool)
    batch_transform_committed = Signal(object)
    batch_transform_refused = Signal(str)
    color_committed = Signal(object, object)
    color_reset_requested = Signal(object)
    color_bypass_toggled = Signal(bool)
    color_check_input_requested = Signal()
    color_confirm_input_requested = Signal()
    color_remove_interpretation_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._edit_rate: FrameRate | None = None
        self._duration = Time.zero()
        self._record_in_time: Time | None = None
        self._record_out_time: Time | None = None
        self._state: PreviewState | None = None
        self._av_state: AVPreviewState | None = None
        # Per-part gates of the A/V projection: each entry is the exact input
        # tuple the corresponding widget projection was last built from, so a
        # repeated owner state never re-renders a part whose inputs did not
        # change.
        self._av_state_projections: dict[str, object] = {}
        self._provisional_media_verification = False
        self._provisional_verification_paused = False
        # View-only candidate review marker: the Monitor is showing an isolated
        # candidate Project instead of the committed Program.
        self._candidate_preview_active = False
        self._candidate_preview_label = ""
        self._qt_frame: QtPreviewFrame | None = None
        self._qt_av_frame: QtAVPreviewFrame | None = None
        self._retain_stable_frame_during_scrub = False
        self._preview_source_frame: (
            QtPreviewFrame | QtAVPreviewFrame | None
        ) = None
        self._preview_source_pixmap: QPixmap | None = None
        self._preview_scaled_pixmap: QPixmap | None = None
        self._preview_scaled_key: tuple[int, int, float] | None = None
        self._semantic_theme_tokens: _SemanticThemeTokens | None = None
        self._transport_button_appearance: dict[
            QPushButton, tuple[_WorkspaceIcon, str, int]
        ] = {}
        # Exact Sequence edit rate resolved by the caller for the selected Clip;
        # it only informs the animation preset frame budget.
        self._keyframe_edit_rate: FrameRate | None = None
        self._seek_drag_active = False
        self._diagnostics_text_value = ""
        # Mirrors the session-only preview quality published by the coordinator
        # so a programmatic sync never re-emits a user intent.
        self._preview_quality_sync = False
        self._monitor_display_pixels: tuple[int, int] | None = None
        self._publishing_monitor_display_pixels = False
        self._monitor_display_republish = False

        self._preview_stage = QFrame(self)
        self._preview_stage.setObjectName("movix-preview-stage")
        self._preview_stage.setAccessibleName(self.tr("Program preview stage"))
        self._preview_stage.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        self._preview_label = _PreviewCanvasLabel(
            self.tr("Preview not initialized"),
            self._preview_stage,
        )
        self._preview_label.setObjectName(
            _REFERENCE_PREVIEW_PLACEHOLDER_OBJECT_NAME
        )
        self._preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_label.setMinimumSize(0, 0)
        self._preview_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Ignored,
        )
        self._preview_label.setWordWrap(True)
        self._preview_label.setAccessibleName(self.tr("Program preview stage"))
        self._preview_label.installEventFilter(self)

        self._preview_status_label = QLabel(self._preview_stage)
        self._preview_status_label.setObjectName("movix-preview-stage-status")
        self._preview_status_label.setAccessibleName(
            self.tr("Program preview status")
        )
        self._preview_status_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._preview_status_label.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Fixed,
        )
        self._preview_status_label.setVisible(False)

        stage_layout = QGridLayout(self._preview_stage)
        stage_layout.setContentsMargins(8, 8, 8, 8)
        stage_layout.setSpacing(0)
        stage_layout.addWidget(self._preview_label, 0, 0)
        stage_layout.addWidget(
            self._preview_status_label,
            0,
            0,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
        )

        self._diagnostics_label = _PreviewReadout("", self)
        self._diagnostics_label.setObjectName("movix-preview-diagnostics")
        self._diagnostics_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._diagnostics_label.setWordWrap(False)
        self._diagnostics_label.setFixedHeight(22)
        self._diagnostics_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )
        self._diagnostics_slot = _ReadoutSlot(self._diagnostics_label, self)

        # A restricted caption burn-in must stay visibly distinguishable from a
        # reliable Program frame until the accepted Program frame no longer
        # carries a restricted caption. It never blocks the monitor and never
        # changes Project state.
        self._caption_warning_label = QLabel("", self)
        self._caption_warning_label.setObjectName(
            "movix-preview-caption-warning"
        )
        self._caption_warning_label.setAccessibleName(
            self.tr("Program caption preview restriction")
        )
        self._caption_warning_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._caption_warning_label.setWordWrap(True)
        self._caption_warning_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )
        self._caption_warning_label.setVisible(False)

        # One monitor tools strip: the diagnostics text keeps the available
        # width and the session-only preview quality sits at its right end. It
        # adds no extra panel row, so the minimum supported window keeps the
        # same vertical budget as before.
        self._monitor_tools = QWidget(self)
        self._monitor_tools.setObjectName("movix-preview-monitor-tools")
        self._quality_combo = QComboBox(self._monitor_tools)
        self._quality_combo.setObjectName("movix-preview-quality")
        self._quality_combo.setAccessibleName(self.tr("Preview quality"))
        self._quality_combo.setMinimumContentsLength(3)
        self._quality_combo.setToolTip(
            self.tr(
                "Preview render resolution. Ratios are width and height ratios; "
                "the Project canvas and Export are never changed."
            )
        )
        for choice in PreviewQualityChoice:
            self._quality_combo.addItem(
                self._preview_quality_choice_label(choice),
                choice.value,
            )
        self._quality_status_label = QLabel("", self._monitor_tools)
        self._quality_status_label.setObjectName("movix-preview-quality-status")
        self._quality_status_label.setAccessibleName(
            self.tr("Current preview resolution")
        )
        self._quality_status_label.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Preferred,
        )
        self._quality_combo.currentIndexChanged.connect(
            self._on_quality_combo_changed
        )
        self.set_preview_quality_state(PreviewQualityChoice.AUTO, Fraction(1))

        self._prev_frame_button = QPushButton(self)
        self._prev_frame_button.setObjectName("movix-preview-prev-frame")
        self._next_frame_button = QPushButton(self)
        self._next_frame_button.setObjectName("movix-preview-next-frame")
        self._play_pause_button = QPushButton(self)
        self._play_pause_button.setObjectName("movix-preview-play-pause")

        self._retry_slot = QWidget(self)
        self._retry_slot.setObjectName("movix-preview-retry-slot")
        self._retry_slot.setFixedSize(
            _PREVIEW_TRANSPORT_BUTTON_SIZE,
            _PREVIEW_TRANSPORT_BUTTON_SIZE,
        )
        retry_slot_layout = QHBoxLayout(self._retry_slot)
        retry_slot_layout.setContentsMargins(0, 0, 0, 0)
        retry_slot_layout.setSpacing(0)
        self._retry_button = QPushButton(self._retry_slot)
        self._retry_button.setObjectName("movix-preview-retry")
        self._retry_button.setFixedSize(
            _PREVIEW_TRANSPORT_BUTTON_SIZE,
            _PREVIEW_TRANSPORT_BUTTON_SIZE,
        )
        retry_slot_layout.addWidget(self._retry_button)

        for button in (
            self._prev_frame_button,
            self._play_pause_button,
            self._next_frame_button,
        ):
            button.setFixedSize(
                _PREVIEW_TRANSPORT_BUTTON_SIZE,
                _PREVIEW_TRANSPORT_BUTTON_SIZE,
            )
        self._configure_transport_button(
            self._prev_frame_button,
            _WorkspaceIcon.PREV_FRAME,
            self.tr("Previous program frame"),
        )
        self._set_play_pause_button(False)
        self._configure_transport_button(
            self._next_frame_button,
            _WorkspaceIcon.NEXT_FRAME,
            self.tr("Next program frame"),
        )
        self._configure_transport_button(
            self._retry_button,
            _WorkspaceIcon.RETRY,
            self.tr("Retry preview"),
        )
        self._retry_button.setVisible(False)

        self._playhead_slider = QSlider(Qt.Orientation.Horizontal, self)
        self._playhead_slider.setObjectName("movix-preview-playhead")
        self._playhead_slider.setMinimumWidth(_PREVIEW_PLAYHEAD_MINIMUM_WIDTH)
        self._playhead_slider.setAccessibleName(self.tr("Program playhead"))
        self._playhead_slider.setToolTip(self.tr("Program playhead"))
        self._playhead_slider.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._playhead_label = _PreviewReadout(
            "--:--:--:-- / --:--:--:--", self
        )
        self._playhead_label.setObjectName("movix-preview-timecode")
        self._playhead_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._playhead_label.setFixedHeight(_PREVIEW_TRANSPORT_HEIGHT - 2)
        self._playhead_label.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        self._playhead_label.ensurePolished()
        self._playhead_label.setMinimumWidth(
            self._playhead_label.sizeHint().width()
        )
        self._playhead_slot = _ReadoutSlot(self._playhead_label, self)

        # The position input is a separate control from the readout above: the
        # readout follows every accepted position, while this field only ever
        # holds what the user is typing (PM-REQ-051/055/057).
        self._timecode_field = _TimecodeField(self)
        self._timecode_field.setFixedHeight(_PREVIEW_TRANSPORT_HEIGHT - 2)
        self._timecode_field.committed.connect(self._commit_position_timecode)
        self._timecode_field.rejected.connect(self._reject_position_timecode)
        self._timecode_feedback = QLabel("", self)
        self._timecode_feedback.setObjectName("movix-preview-timecode-feedback")
        self._timecode_feedback.setAccessibleName(
            self.tr("Program position input status")
        )
        self._timecode_feedback.setWordWrap(True)
        self._timecode_feedback.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )
        self._timecode_feedback.setVisible(False)

        self._transport = QWidget(self)
        self._transport.setObjectName("movix-preview-transport")
        self._transport.setAccessibleName(self.tr("Program transport"))
        self._transport.setFixedHeight(_PREVIEW_TRANSPORT_HEIGHT)
        controls = QGridLayout(self._transport)
        self._transport_grid = controls
        self._transport_compact: bool | None = None
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(_PREVIEW_TRANSPORT_GAP)
        controls.addWidget(self._prev_frame_button, 0, 0)
        controls.addWidget(self._play_pause_button, 0, 1)
        controls.addWidget(self._next_frame_button, 0, 2)
        controls.addWidget(self._retry_slot, 0, 3)
        controls.addWidget(self._playhead_slider, 0, 4)
        controls.addWidget(self._timecode_field, 0, 6)
        controls.setColumnStretch(4, 1)
        self._transport.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self._transport.installEventFilter(self)
        self._layout_transport()

        self._record_in_button = QPushButton(self)
        self._record_in_button.setObjectName("movix-preview-mark-in")
        self._record_in_button.setAccessibleName(self.tr("Record In"))
        self._record_in_button.setToolTip(self.tr("Set the record In point"))
        self._record_in_button.setIcon(
            workspace_icon(_WorkspaceIcon.MARK_IN, self.palette(), icon_size=18)
        )
        self._record_in_button.setIconSize(QSize(18, 18))
        self._record_in_button.setFixedSize(
            _PREVIEW_TRANSPORT_BUTTON_SIZE,
            _PREVIEW_TRANSPORT_BUTTON_SIZE,
        )
        self._record_out_button = QPushButton(self)
        self._record_out_button.setObjectName("movix-preview-mark-out")
        self._record_out_button.setAccessibleName(self.tr("Record Out"))
        self._record_out_button.setToolTip(self.tr("Set the record Out point"))
        self._record_out_button.setIcon(
            workspace_icon(_WorkspaceIcon.MARK_OUT, self.palette(), icon_size=18)
        )
        self._record_out_button.setIconSize(QSize(18, 18))
        self._record_out_button.setFixedSize(
            _PREVIEW_TRANSPORT_BUTTON_SIZE,
            _PREVIEW_TRANSPORT_BUTTON_SIZE,
        )
        self._clear_record_button = QPushButton(
            self.tr("Clear Record"), self
        )
        self._clear_record_button.setObjectName("movix-preview-clear-record")
        self._clear_record_button.setAccessibleName(
            self.tr("Clear Record Range")
        )
        self._clear_record_button.setToolTip(
            self.tr("Clear the record In/Out range")
        )
        self._clear_record_button.setEnabled(False)
        self._record_range_label = QLabel(self.tr("No record range"), self)
        self._record_range_label.setObjectName("movix-preview-record-range")
        self._record_range_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._record_range_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )
        self._record_bar = _RecordRangeBar(self)

        # Marks, their span bar and the exact range readout share one row: the
        # range is a single object, so it is laid out as one line instead of
        # two stacked strips that had to be read together.
        self._record_controls = QWidget(self)
        self._record_controls.setObjectName("movix-preview-record-controls")
        self._record_controls.setFixedHeight(_PREVIEW_TRANSPORT_HEIGHT)
        record_layout = QHBoxLayout(self._record_controls)
        record_layout.setContentsMargins(0, 0, 0, 0)
        record_layout.setSpacing(_PREVIEW_TRANSPORT_GAP)
        record_layout.addWidget(self._record_in_button)
        record_layout.addWidget(self._record_out_button)
        record_layout.addWidget(self._clear_record_button)
        record_layout.addWidget(self._record_bar, 1)
        record_layout.addWidget(self._record_range_label, 0)

        tools_layout = QHBoxLayout(self._monitor_tools)
        tools_layout.setContentsMargins(0, 0, 0, 0)
        tools_layout.setSpacing(_PREVIEW_TRANSPORT_GAP)
        tools_layout.addWidget(self._diagnostics_slot, 1)
        tools_layout.addWidget(self._quality_combo, 0)
        tools_layout.addWidget(self._quality_status_label, 0)
        self._monitor_tools.setFixedHeight(
            _PREVIEW_TRANSPORT_BUTTON_SIZE
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)
        layout.addWidget(self._preview_stage, 1)
        layout.addWidget(self._monitor_tools, 0)
        layout.addWidget(self._caption_warning_label, 0)
        layout.addWidget(self._transport, 0)
        layout.addWidget(self._timecode_feedback, 0)
        layout.addWidget(self._record_controls, 0)
        self._compositing_panel = _ClipCompositingPanel(self)
        layout.addWidget(self._compositing_panel, 0)
        self._keyframe_panel = _ClipKeyframePanel(self)
        layout.addWidget(self._keyframe_panel, 0)
        self._keyframe_panel.parameter_selected.connect(
            self.keyframe_parameter_selected.emit
        )
        self._keyframe_panel.add_requested.connect(
            self.keyframe_add_requested.emit
        )
        self._keyframe_panel.delete_requested.connect(
            self.keyframe_delete_requested.emit
        )
        self._keyframe_panel.value_committed.connect(
            self.keyframe_value_committed.emit
        )
        self._keyframe_panel.interpolation_committed.connect(
            self.keyframe_interpolation_committed.emit
        )
        self._keyframe_panel.navigate_requested.connect(
            self.keyframe_navigate_requested.emit
        )
        self._keyframe_panel.reset_requested.connect(
            self.keyframe_reset_requested.emit
        )
        self._compositing_panel.keyframe_toggle_requested.connect(
            self.keyframe_toggle_requested.emit
        )
        self._compositing_panel.keyframe_navigate_requested.connect(
            self.keyframe_navigate_from_dot_requested.emit
        )
        self._compositing_panel.keyframe_reset_requested.connect(
            self.keyframe_reset_from_dot_requested.emit
        )
        self._compositing_panel.keyframe_parameter_selected.connect(
            self.keyframe_parameter_selected.emit
        )
        self._compositing_panel.alignment_requested.connect(
            self.alignment_requested.emit
        )
        self._compositing_panel.frame_size_requested.connect(
            self.frame_size_requested.emit
        )
        self._compositing_panel.parameter_draft_previewed.connect(
            self.parameter_draft_previewed.emit
        )
        self._animation_preset_panel = _AnimationPresetPanel(self)
        layout.addWidget(self._animation_preset_panel, 0)
        self._animation_preset_panel.apply_requested.connect(
            self.animation_preset_requested.emit
        )
        self._effects_panel = _ClipEffectsPanel(self)
        layout.addWidget(self._effects_panel, 0)
        self._effects_panel.effect_selection_changed.connect(
            self.effect_selection_changed.emit
        )
        self._effects_panel.effect_selection_changed.connect(
            lambda _clip_id, _effect_id: self._refresh_crop_mode()
        )
        self._effects_panel.effect_add_requested.connect(
            self.effect_add_requested.emit
        )
        self._effects_panel.effect_remove_requested.connect(
            self.effect_remove_requested.emit
        )
        self._effects_panel.effect_enabled_requested.connect(
            self.effect_enabled_requested.emit
        )
        self._effects_panel.effect_move_requested.connect(
            self.effect_move_requested.emit
        )
        self._effects_panel.effect_reset_requested.connect(
            self.effect_reset_requested.emit
        )
        self._effects_panel.effect_params_committed.connect(
            self.effect_params_committed.emit
        )
        self._effects_panel.effect_mask_committed.connect(
            self.effect_mask_committed.emit
        )
        self._effects_panel.effect_mask_reset_requested.connect(
            self.effect_mask_reset_requested.emit
        )
        self._effects_panel.effect_mask_remove_requested.connect(
            self.effect_mask_remove_requested.emit
        )
        self._effects_panel.effect_bypass_toggled.connect(
            self.effect_bypass_toggled.emit
        )
        self._effects_panel.parameter_draft_previewed.connect(
            self.parameter_draft_previewed.emit
        )
        self._effects_panel.gesture_active.connect(
            self.parameter_gesture_changed.emit
        )
        self._effects_panel.mask_overlay_changed.connect(
            self._preview_label.set_mask_overlay
        )
        self._color_panel = ClipColorPanel(self)
        layout.addWidget(self._color_panel, 0)
        self._lut_panel = ClipLutPanel(self)
        layout.addWidget(self._lut_panel, 0)
        # The intensity slider is one more numeric parameter gesture: it owns
        # Escape and its monitor draft, so the window-level Escape shortcut is
        # released to the field while the operation is live.
        self._lut_panel.gesture_active.connect(
            self.parameter_gesture_changed.emit
        )
        self._color_panel.color_committed.connect(self.color_committed.emit)
        self._color_panel.reset_requested.connect(
            self.color_reset_requested.emit
        )
        self._color_panel.bypass_toggled.connect(
            self.color_bypass_toggled.emit
        )
        self._color_panel.check_input_requested.connect(
            self.color_check_input_requested.emit
        )
        self._color_panel.confirm_input_requested.connect(
            self.color_confirm_input_requested.emit
        )
        self._color_panel.remove_interpretation_requested.connect(
            self.color_remove_interpretation_requested.emit
        )
        # Scopes are opt-in so the default Program Monitor layout stays stable;
        # the toggle below reveals the measured Program frame on demand.
        self._scopes_toggle = QPushButton(self.tr("Scopes"), self)
        self._scopes_toggle.setObjectName("movix-preview-scopes-toggle")
        self._scopes_toggle.setCheckable(True)
        self._scopes_toggle.setToolTip(
            self.tr("Measure the fresh Program Monitor frame")
        )
        self._scopes_toggle.setMaximumWidth(96)
        self._scopes_panel = ProgramScopesPanel(self)
        self._scopes_panel.setVisible(False)
        self._scopes_toggle.toggled.connect(self._scopes_panel.setVisible)

        self._preview_label.composition_committed.connect(
            self.clip_transform_committed.emit
        )
        self._preview_label.composition_drag_changed.connect(
            self.parameter_gesture_changed.emit
        )
        # Visual Crop mode: the selected Crop entry's own rectangle is edited on
        # the canvas and previewed through the same session-only monitor draft.
        self._preview_label.crop_params_previewed.connect(
            self._effects_panel.preview_crop_params
        )
        self._preview_label.crop_params_committed.connect(
            self._effects_panel.commit_crop_params
        )
        self._preview_label.crop_drag_changed.connect(
            self.parameter_gesture_changed.emit
        )
        self._preview_label.crop_drag_refused.connect(
            self._on_crop_drag_refused
        )
        self._preview_label.canvas_object_clicked.connect(
            self.canvas_object_clicked.emit
        )
        self._preview_label.canvas_marquee_selected.connect(
            self.canvas_marquee_selected.emit
        )
        # A batch gesture previews through the very same session-only monitor
        # draft channel the Inspector sliders use.
        self._preview_label.batch_transform_previewed.connect(
            self.parameter_draft_previewed.emit
        )
        self._preview_label.batch_transform_committed.connect(
            self.batch_transform_committed.emit
        )
        self._preview_label.batch_transform_refused.connect(
            self.batch_transform_refused.emit
        )
        self._preview_label.context_menu_requested.connect(
            self.canvas_context_menu_requested.emit
        )
        self._compositing_panel.transform_committed.connect(
            self.clip_transform_committed.emit
        )
        self._compositing_panel.opacity_committed.connect(
            self.clip_opacity_committed.emit
        )
        self._compositing_panel.mirror_committed.connect(
            self.clip_mirror_committed.emit
        )
        self._compositing_panel.speed_committed.connect(
            self.clip_speed_committed.emit
        )
        self._compositing_panel.freeze_requested.connect(
            self.clip_freeze_requested.emit
        )
        self._compositing_panel.blend_mode_committed.connect(
            self.clip_blend_mode_committed.emit
        )
        self._compositing_panel.monitor_zoom_changed.connect(
            self._on_monitor_zoom_changed
        )
        self._preview_label.monitor_zoom_requested.connect(
            self.apply_monitor_zoom_step
        )
        # A slider gesture previews through the same presentation-only overlay
        # the composition frame drag uses; it never writes a Project value.
        self._compositing_panel.transform_previewed.connect(
            self._preview_label.set_preview_transform
        )
        self._compositing_panel.gesture_active.connect(
            self.parameter_gesture_changed.emit
        )

        self._prev_frame_button.clicked.connect(
            self.step_prev_requested.emit
        )
        self._next_frame_button.clicked.connect(
            self.step_next_requested.emit
        )
        self._play_pause_button.clicked.connect(self._toggle_play_pause)
        self._retry_button.clicked.connect(self.retry_requested.emit)
        self._record_in_button.clicked.connect(self.record_in_requested.emit)
        self._record_out_button.clicked.connect(self.record_out_requested.emit)
        self._clear_record_button.clicked.connect(
            self.clear_record_range_requested.emit
        )
        self._playhead_slider.sliderPressed.connect(self._begin_seek_drag)
        self._playhead_slider.sliderMoved.connect(self._project_seek_target)
        self._playhead_slider.sliderReleased.connect(self._finish_seek_drag)
        self._playhead_slider.valueChanged.connect(
            self._on_slider_value_changed
        )

        self.ensurePolished()
        self._transport.ensurePolished()
        self._playhead_label.ensurePolished()
        self._playhead_label.setMinimumWidth(
            self._playhead_label.sizeHint().width()
        )

    @property
    def state(self) -> PreviewState | None:
        return self._state

    @property
    def av_state(self) -> AVPreviewState | None:
        return self._av_state

    def set_clip_compositing_projection(
        self, projection: ClipCompositingEditorProjection | None
    ) -> None:
        """Bind or clear the selected Clip's Transform/Opacity editor.

        A None projection (no single video Clip selected) hides the overlay and
        disables the numeric fields without touching Project state.
        """

        if projection == self._preview_label.compositing_projection():
            return
        self._preview_label.set_compositing_projection(projection)
        self._compositing_panel.set_projection(projection)
        self._effects_panel.set_projection(projection)
        self._refresh_crop_mode()
        self._refresh_animation_preset_state()

    def clip_compositing_projection(
        self,
    ) -> ClipCompositingEditorProjection | None:
        return self._preview_label.compositing_projection()

    def set_clip_compositing_local_time(self, local_time: Time) -> None:
        """Advance the overlay's Clip-local instant without rebinding panels.

        A seek changes only the instant the overlay's Crop-aware geometry is
        resolved at. The numeric/effect/Keyframe Inspector state and any typed
        draft stay untouched, so no full Inspector re-projection happens on a
        seek.
        """

        self._preview_label.set_compositing_local_time(local_time)

    def set_canvas_selection_projection(
        self, selection: CanvasSelectionProjection | None
    ) -> None:
        """Bind the canvas view of the accepted selection, or clear it.

        This is a projection only: it carries which video objects the current
        Program frame draws and which of them are selected, and the canvas never
        writes either back. A new projection ends any in-flight gesture and
        reclaims its draft.
        """

        self._preview_label.set_canvas_selection(selection)

    def canvas_selection_projection(
        self,
    ) -> CanvasSelectionProjection | None:
        return self._preview_label.canvas_selection()

    def canvas_selection_frame_points(
        self,
    ) -> tuple[tuple[float, float], ...]:
        return self._preview_label.canvas_selection_frame_points()

    def canvas_selection_handle_points(
        self,
    ) -> tuple[tuple[str, float, float], ...]:
        return self._preview_label.canvas_selection_handle_points()

    def canvas_object_points(
        self, clip_id: object
    ) -> tuple[tuple[float, float], ...]:
        return self._preview_label.canvas_object_points(clip_id)

    def canvas_hover_clip_id(self) -> str | None:
        return self._preview_label.hover_clip_id()

    def canvas_marquee_points(self) -> tuple[tuple[float, float], ...]:
        return self._preview_label.canvas_marquee_points()

    def is_dragging_canvas_selection(self) -> bool:
        return self._preview_label.is_dragging_canvas_selection()

    def canvas_selection_draft(self) -> BatchTransformPlan | None:
        return self._preview_label.canvas_selection_draft()

    def set_clip_color_projection(
        self, projection: ClipColorProjection | None
    ) -> None:
        """Bind or clear the selected Clip's basic grading inspector."""

        self._color_panel.set_projection(projection)

    def clip_color_projection(self) -> ClipColorProjection | None:
        return self._color_panel.projection()

    def color_input_status(self) -> str:
        return self._color_panel.input_status_text()

    def color_confirm_enabled(self) -> bool:
        return self._color_panel.confirm_enabled()

    def color_field_enabled(self, object_name: str) -> bool:
        return self._color_panel.field_enabled(object_name)

    def set_color_input_status(
        self,
        text: str,
        *,
        can_confirm: bool,
        has_interpretation: bool,
        grading_ready: bool = False,
    ) -> None:
        self._color_panel.set_input_status(
            text,
            can_confirm=can_confirm,
            has_interpretation=has_interpretation,
            grading_ready=grading_ready,
        )

    def set_color_feedback(self, text: str) -> None:
        self._color_panel.set_feedback(text)

    def set_color_bypass(self, bypass: bool) -> None:
        self._color_panel.set_bypass(bypass)
        self._scopes_panel.set_bypass(bypass)

    def color_panel(self) -> ClipColorPanel:
        return self._color_panel

    def lut_panel(self) -> ClipLutPanel:
        return self._lut_panel

    def set_clip_lut_projection(
        self, projection: ClipLutProjection | None
    ) -> None:
        self._lut_panel.set_projection(projection)

    def clip_lut_projection(self) -> ClipLutProjection | None:
        return self._lut_panel.projection()

    def scopes_panel(self) -> ProgramScopesPanel:
        return self._scopes_panel

    def scopes_toggle(self) -> QPushButton:
        return self._scopes_toggle

    def show_scopes(self, visible: bool = True) -> None:
        """Reveal or hide the scope measurement section through its toggle."""

        self._scopes_toggle.setChecked(bool(visible))

    def scopes_visible(self) -> bool:
        return self._scopes_toggle.isChecked()

    def invalidate_scopes(self, status: str = "") -> None:
        self._scopes_panel.invalidate(status)

    def composition_frame_points(self) -> tuple[tuple[float, float], ...]:
        return self._preview_label.composition_frame_points()

    def composition_handle_points(self) -> tuple[tuple[float, float], ...]:
        return self._preview_label.composition_handle_points()

    def is_dragging_composition(self) -> bool:
        return self._preview_label.is_dragging_composition()

    def canvas_snap_edges(self) -> tuple[CanvasSnapEdge, ...]:
        """Return the canvas edges the live composition drag aligns with."""

        return self._preview_label.snap_edges()

    def canvas_snap_guide_lines(
        self,
    ) -> tuple[tuple[tuple[float, float], tuple[float, float]], ...]:
        """Return the live snap guides as widget-space line segments."""

        return self._preview_label.snap_guide_lines()

    def preview_canvas_label(self) -> _PreviewCanvasLabel:
        return self._preview_label

    def compositing_panel(self) -> _ClipCompositingPanel:
        return self._compositing_panel

    def show_blend_mode_feedback(self, text: str) -> None:
        """Show one bounded static reason on the blend control."""

        self._compositing_panel.set_blend_feedback(text)

    def show_mirror_feedback(self, text: str) -> None:
        """Show one bounded static reason on the mirror control."""

        self._compositing_panel.set_mirror_feedback(text)

    def show_time_map_feedback(self, text: str) -> None:
        """Show one bounded static reason on the speed/freeze controls."""

        self._compositing_panel.set_time_map_feedback(text)

    def discard_clip_numeric_drafts(self) -> None:
        """Restore the Transform/Opacity fields to the accepted projection.

        The Workspace calls this when the domain rejects a submitted Transform or
        Opacity value: the editor must never keep showing a value the Project
        does not hold. The call is delegated to the Inspector editor that owns
        the fields and never touches Project, history, dirty or revision.
        """

        self._compositing_panel.discard_numeric_drafts()

    def keyframe_panel(self) -> _ClipKeyframePanel:
        return self._keyframe_panel

    def show_keyframe_feedback(self, reason: str) -> None:
        """Report a refused keyframe action as bounded, localized text.

        The reason token is technical and never translated; the sentence is
        static UI text and goes through the existing Qt i18n path. Nothing here
        touches Project, history, dirty or revision.
        """

        messages = {
            "clip_keyframe_no_auto_key": self.tr(
                "This parameter is animated but the current frame has no "
                "keyframe. Add a keyframe first, or navigate to an existing one."
            ),
            "duplicate_id": self.tr(
                "The current frame already carries a keyframe for this "
                "parameter."
            ),
            "track_locked": self.tr(
                "The Clip is on a locked track; unlock it before editing "
                "keyframes."
            ),
            "clip_keyframe_time_outside_clip": self.tr(
                "The current time is outside the Clip's visible range."
            ),
            "clip_keyframe_target_invalid": self.tr(
                "The selected keyframe no longer exists."
            ),
            "clip_target_invalid": self.tr(
                "The selected Clip no longer exists."
            ),
            "clip_compositing_target_invalid": self.tr(
                "The selected Clip has no video content to animate."
            ),
        }
        text = messages.get(reason)
        if text is None:
            text = self.tr("The keyframe change was refused.")
        self._keyframe_panel.set_feedback(text)

    def set_clip_keyframe_projection(
        self,
        projection: ClipKeyframeProjection | None,
        *,
        edit_rate: FrameRate | None = None,
    ) -> None:
        """Bind or clear the selected Clip's keyframe Inspector.

        A ``None`` projection hides the panel and disables every field without
        touching Project state. ``edit_rate`` is the exact Sequence edit rate the
        caller resolved for this Project; the animation preset entry uses it to
        express the Clip length in whole frames, and it never overrides the
        Program configure rate the transport already owns.
        """

        if edit_rate is not None and not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate or None")
        if edit_rate is not None:
            self._keyframe_edit_rate = edit_rate
        self._keyframe_panel.set_projection(projection)
        self._compositing_panel.set_keyframe_projection(projection)
        self._refresh_crop_mode()
        self._refresh_animation_preset_state()

    def clip_keyframe_projection(self) -> ClipKeyframeProjection | None:
        return self._keyframe_panel.projection()

    def animation_preset_panel(self) -> _AnimationPresetPanel:
        return self._animation_preset_panel

    def show_animation_preset_feedback(self, reason: str) -> None:
        """Report a refused preset as bounded, localized text.

        The reason token stays technical; the sentence goes through the existing
        Qt i18n path. Nothing here touches Project, history, dirty or revision.
        """

        if not reason:
            self._animation_preset_panel.set_feedback("")
            return
        messages = {
            "clip_animation_preset_parameter_animated": self.tr(
                "This parameter already has keyframes. Reset its animation "
                "first if you want to replace it with a preset."
            ),
            "clip_animation_preset_duration_invalid": self.tr(
                "The preset duration must be a whole number of Sequence frames "
                "that fits inside the Clip."
            ),
            "clip_animation_preset_no_video": self.tr(
                "Animation presets need a Clip with video content."
            ),
            "keyframe_time_occupied": self.tr(
                "A keyframe already exists at the time this preset needs."
            ),
            "track_locked": self.tr(
                "The Clip is on a locked track; unlock it before applying an "
                "animation preset."
            ),
            "clip_target_invalid": self.tr(
                "The selected Clip no longer exists."
            ),
        }
        text = messages.get(reason)
        if text is None:
            text = self.tr("The animation preset was refused.")
        self._animation_preset_panel.set_feedback(text)

    def _refresh_crop_mode(self) -> None:
        """Bind the Program canvas Crop mode to the selected stack entry.

        The selected Crop entry is the only mode owner, and Core
        ``ClipEffect.active_at`` decides whether it participates at the current
        Clip-local instant. An inactive entry keeps its outline and a truthful
        explanation instead of silently editing a different effect or frame.
        """

        projection = self._preview_label.compositing_projection()
        selected = self._effects_panel.selected_effect()
        if (
            projection is None
            or selected is None
            or not isinstance(selected.params, CropEffectParams)
        ):
            self._preview_label.clear_crop_selection()
            self._effects_panel.set_crop_feedback("")
            return
        keyframes = self._keyframe_panel.projection()
        local_time = (
            keyframes.local_time
            if keyframes is not None
            and keyframes.clip_id == projection.clip_id
            else None
        )
        active = (
            local_time is not None
            and not projection.track_locked
            and selected.active_at(local_time)
        )
        self._preview_label.set_crop_selection(selected, active=active)
        self._effects_panel.set_crop_feedback(
            self._crop_mode_text(selected, active, projection.track_locked)
        )

    def _crop_mode_text(
        self, effect: ClipEffect, active: bool, track_locked: bool = False
    ) -> str:
        """Return the localized state sentence of the visual Crop mode."""

        if track_locked:
            return self.tr(
                "The Clip is on a locked track, so its Crop cannot be dragged. "
                "Unlock the track to edit it."
            )
        if active:
            return self.tr(
                "Crop mode: drag an edge or corner on the Program Monitor, or "
                "type exact inset values. Releasing applies once; Escape "
                "cancels."
            )
        if not effect.enabled:
            return self.tr(
                "This Crop is disabled. It stays in the effect stack but does "
                "not affect this frame, so it cannot be dragged."
            )
        if effect.active_range is not None:
            return self.tr(
                "This Crop is not active at the current frame. It stays in "
                "the effect stack; move the playhead into its range to drag "
                "it."
            )
        return self.tr(
            "This Crop cannot be dragged on the canvas right now. It stays in "
            "the effect stack."
        )

    def _on_crop_drag_refused(self, reason: str) -> None:
        """Report a refused Crop drag as static localized text."""

        if reason == CROP_DRAG_INACTIVE:
            self._effects_panel.set_crop_feedback(
                self.tr(
                    "This Crop does not affect the current frame, so it cannot "
                    "be dragged. It stays in the effect stack."
                )
            )
            return
        self._effects_panel.set_crop_feedback(
            self.tr(
                "This crop would remove the whole visible picture, so the "
                "drag was cancelled and nothing was changed."
            )
        )

    def crop_mode_active(self) -> bool:
        return self._preview_label.is_crop_mode()

    def crop_drag_enabled(self) -> bool:
        return self._preview_label.is_crop_active()

    def crop_frame_points(self) -> tuple[tuple[float, float], ...]:
        return self._preview_label.crop_frame_points()

    def crop_handle_points(self) -> tuple[tuple[str, float, float], ...]:
        return self._preview_label.crop_handle_points()

    def is_dragging_crop(self) -> bool:
        return self._preview_label.is_dragging_crop()

    def _refresh_animation_preset_state(self) -> None:
        """Bind the preset entry to the current single-Clip frame budget."""

        compositing = self._compositing_panel.projection()
        keyframes = self._keyframe_panel.projection()
        rate = self._keyframe_edit_rate or self._edit_rate
        clip_frames: int | None = None
        if keyframes is not None and rate is not None:
            ratio = keyframes.visible_range.duration.to_fraction() * Fraction(
                rate.numerator, rate.denominator
            )
            if ratio.denominator == 1:
                clip_frames = int(ratio)
        self._animation_preset_panel.set_state(
            clip_id=None if compositing is None else compositing.clip_id,
            clip_frames=clip_frames,
            edit_rate=rate,
            track_locked=(
                compositing is not None and compositing.track_locked
            ),
        )

    def effects_panel(self) -> _ClipEffectsPanel:
        return self._effects_panel

    def mask_overlay_points(self) -> tuple[tuple[float, float], ...]:
        return self._preview_label.mask_overlay_points()

    # ---- Session-only preview raster quality controls --------------------

    def _preview_quality_choice_label(
        self,
        choice: "PreviewQualityChoice",
    ) -> str:
        if choice is PreviewQualityChoice.AUTO:
            return self.tr("Auto")
        if choice is PreviewQualityChoice.FULL:
            return self.tr("Full")
        if choice is PreviewQualityChoice.HALF:
            return self.tr("1/2")
        return self.tr("1/4")

    def _preview_raster_ratio_label(self, raster_scale: Fraction) -> str:
        if raster_scale == Fraction(1):
            return self.tr("Full")
        if raster_scale == Fraction(1, 2):
            return self.tr("1/2")
        return self.tr("1/4")

    def preview_quality(self) -> "PreviewQualityChoice":
        """Return the choice the monitor currently shows."""

        value = self._quality_combo.currentData()
        return PreviewQualityChoice(str(value))

    def set_preview_quality_state(
        self,
        choice: "PreviewQualityChoice",
        raster_scale: Fraction,
    ) -> None:
        """Mirror the session owner's preview quality without emitting intent."""

        if not isinstance(choice, PreviewQualityChoice):
            raise TypeError("choice must be a PreviewQualityChoice")
        if not isinstance(raster_scale, Fraction):
            raise TypeError("raster_scale must be an exact Fraction")
        self._preview_quality_sync = True
        try:
            index = self._quality_combo.findData(choice.value)
            if index >= 0 and index != self._quality_combo.currentIndex():
                self._quality_combo.setCurrentIndex(index)
        finally:
            self._preview_quality_sync = False
        ratio = self._preview_raster_ratio_label(raster_scale)
        if choice is PreviewQualityChoice.AUTO:
            text = self.tr("Auto · %1").replace("%1", ratio)
        else:
            text = ratio
        if self._quality_status_label.text() != text:
            self._quality_status_label.setText(text)

    def _on_quality_combo_changed(self, _index: int) -> None:
        if self._preview_quality_sync:
            return
        self.preview_quality_changed.emit(self.preview_quality())

    def _publish_monitor_display_pixels(self) -> None:
        """Report the physical pixels this monitor draws for the auto tier.

        A hidden monitor keeps the last reported size: switching Source/Program
        visibility must not change the automatic ceiling and therefore must not
        issue a demand the user never asked for. An unchanged geometry is
        deduplicated, and one publication may itself relayout the monitor strip,
        so a nested report is deferred to at most one follow-up measurement
        instead of re-entering the owner chain.
        """

        if self._publishing_monitor_display_pixels:
            self._monitor_display_republish = True
            return
        self._publishing_monitor_display_pixels = True
        try:
            self._report_monitor_display_pixels()
            if self._monitor_display_republish:
                self._monitor_display_republish = False
                self._report_monitor_display_pixels()
        finally:
            self._monitor_display_republish = False
            self._publishing_monitor_display_pixels = False

    def _report_monitor_display_pixels(self) -> None:
        if not self._preview_label.isVisible():
            return
        pixels = self._physical_canvas_pixels()
        if pixels == self._monitor_display_pixels:
            return
        self._monitor_display_pixels = pixels
        self.monitor_display_pixels_changed.emit(pixels[0], pixels[1])

    def _physical_canvas_pixels(self) -> tuple[int, int]:
        """Return the physical pixels the canvas is drawn at.

        One derivation shared by the automatic ceiling report and the per-frame
        display-cost identity, so a measurement and the geometry it belongs to
        can never disagree.
        """

        rect = self._preview_label.canvas_rect()
        size = (
            self._preview_label.contentsRect().size()
            if rect.isEmpty()
            else rect.size()
        )
        ratio = self._preview_label.devicePixelRatioF()
        return (
            max(0, int(round(size.width() * ratio))),
            max(0, int(round(size.height() * ratio))),
        )

    def monitor_display_pixels(self) -> tuple[int, int] | None:
        """Return the last reported physical monitor pixel size."""

        return self._monitor_display_pixels

    def set_monitor_zoom(self, zoom: float) -> None:
        self._compositing_panel._zoom_spin.setValue(float(zoom))

    def monitor_zoom(self) -> float:
        return self._preview_label.monitor_zoom()

    def _on_monitor_zoom_changed(self, zoom: float) -> None:
        self._preview_label.set_monitor_zoom(zoom)
        # The zoom changes the rectangle the canvas is drawn in, so the physical
        # pixels the automatic ceiling must cover change with it.
        self._publish_monitor_display_pixels()
        self.monitor_zoom_changed.emit(zoom)

    def apply_monitor_zoom_step(self, factor: float) -> None:
        """Apply one relative zoom step from the canvas wheel."""

        self.set_monitor_zoom_value(
            self._preview_label.monitor_zoom() * float(factor)
        )

    def set_monitor_zoom_value(self, zoom: float) -> None:
        """Project one monitor zoom through the Inspector's own field."""

        spin = self._compositing_panel._zoom_spin
        clamped = max(spin.minimum(), min(spin.maximum(), float(zoom)))
        if abs(spin.value() - clamped) < 1e-9:
            return
        spin.setValue(clamped)
        self._on_monitor_zoom_changed(clamped)

    def reset_monitor_zoom(self) -> None:
        """Ctrl+0: back to one-to-one, the documented default."""

        self.set_monitor_zoom_value(1.0)

    @property
    def preview_text(self) -> str:
        return self._preview_label.text()

    @property
    def diagnostics_text(self) -> str:
        return self._diagnostics_text_value

    @property
    def playhead_slider(self) -> QSlider:
        return self._playhead_slider

    @property
    def playhead_text(self) -> str:
        return self._playhead_label.text()

    @property
    def play_enabled(self) -> bool:
        return self._play_pause_button.isEnabled() and not self._is_playing()

    @property
    def pause_enabled(self) -> bool:
        return self._play_pause_button.isEnabled() and self._is_playing()

    def _is_playing(self) -> bool:
        if self._av_state is not None:
            return self._av_state.requested_playing
        return self._state is not None and self._state.is_playing

    def _set_play_pause_button(self, playing: bool) -> None:
        self._configure_transport_button(
            self._play_pause_button,
            _WorkspaceIcon.PAUSE if playing else _WorkspaceIcon.PLAY,
            self.tr("Pause program" if playing else "Play program"),
        )

    def _toggle_play_pause(self) -> None:
        if self._is_playing():
            self.pause_requested.emit()
        else:
            self.play_requested.emit()

    @property
    def prev_frame_enabled(self) -> bool:
        return self._prev_frame_button.isEnabled()

    @property
    def next_frame_enabled(self) -> bool:
        return self._next_frame_button.isEnabled()

    @property
    def retry_enabled(self) -> bool:
        return self._retry_button.isEnabled()

    @property
    def seek_enabled(self) -> bool:
        return self._playhead_slider.isEnabled()

    @property
    def record_in_enabled(self) -> bool:
        return self._record_in_button.isEnabled()

    @property
    def record_out_enabled(self) -> bool:
        return self._record_out_button.isEnabled()

    @property
    def clear_record_enabled(self) -> bool:
        return self._clear_record_button.isEnabled()

    def record_range_text(self) -> str:
        return self._record_range_label.text()

    def record_range_marks(self) -> tuple[Time | None, Time | None]:
        return self._record_in_time, self._record_out_time

    def set_record_range_projection(
        self,
        *,
        in_time: Time | None,
        out_time: Time | None,
    ) -> None:
        """Project the session-only record In/Out marks (no Project truth)."""
        for mark in (in_time, out_time):
            if mark is not None and not isinstance(mark, Time):
                raise TypeError("record In/Out marks must be Time or None")
        self._record_in_time = in_time
        self._record_out_time = out_time
        self._record_range_label.setText(
            _format_record_range(in_time, out_time)
        )
        self._record_bar.set_projection(
            duration=self._duration,
            in_time=in_time,
            out_time=out_time,
        )
        self._sync_record_controls()

    def _sync_record_controls(self) -> None:
        """Keep the record controls inert while a candidate owns the picture.

        A review shows another Project's position, so none of these actions can
        speak about this tab's record range while it is active. The execution
        edge refuses them too; this only keeps the affordance honest.
        """

        reviewing = self._candidate_preview_active
        self._record_in_button.setEnabled(not reviewing)
        self._record_out_button.setEnabled(not reviewing)
        self._clear_record_button.setEnabled(
            not reviewing
            and (
                self._record_in_time is not None
                or self._record_out_time is not None
            )
        )

    @property
    def has_preview_image(self) -> bool:
        return (
            (self._qt_frame is not None or self._qt_av_frame is not None)
            and not self._preview_label.pixmap().isNull()
        )

    @property
    def qt_frame(self) -> QtPreviewFrame | None:
        return self._qt_frame

    @property
    def qt_av_frame(self) -> QtAVPreviewFrame | None:
        return self._qt_av_frame

    def configure_timeline(self, *, edit_rate: FrameRate, duration: Time) -> None:
        if not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        if not isinstance(duration, Time):
            raise TypeError("duration must be a Time")
        self._edit_rate = edit_rate
        self._duration = duration
        self._playhead_slider.setRange(0, _duration_frame_count(duration, edit_rate))
        if self._av_state is not None:
            playhead = self._av_state.position
        else:
            playhead = Time.zero() if self._state is None else self._state.playhead
        self._playhead_label.setText(
            _format_transport_time(playhead, duration, edit_rate)
        )
        # The position input parses against the same edit rate the readout is
        # formatted with, so a changed Sequence rate changes what a label means
        # without any 30/1 assumption left behind (PM-REQ-058).
        self._timecode_field.set_edit_rate(edit_rate)
        self._timecode_field.setEnabled(True)
        self._record_bar.set_projection(
            duration=duration,
            in_time=self._record_in_time,
            out_time=self._record_out_time,
        )

    def set_preview_state(self, state: PreviewState) -> None:
        if not isinstance(state, PreviewState):
            raise TypeError("state must be a PreviewState")
        self._state = state
        self._av_state = None
        self._av_state_projections.clear()
        self._qt_av_frame = None
        self._set_caption_warning(None)
        if state.request is not None and state.request.canvas is not None:
            self.configure_canvas(state.request.canvas)
        self._preview_label.set_gap(state.status is PreviewStatus.GAP)
        if not self._qt_frame_matches_state(state):
            self._clear_preview_image()
            self._set_preview_text(
                _preview_text(state),
                dynamic=state.status is PreviewStatus.FRAME,
            )
        self._set_stage_status(*_preview_stage_status(state))
        diagnostics = _diagnostics_text(state)
        self._set_diagnostics_text(diagnostics, _diagnostics_projection(state))
        self._project_transport_position(state.playhead)
        is_closed = state.status == PreviewStatus.CLOSED
        self._set_play_pause_button(state.is_playing)
        self._play_pause_button.setEnabled(not is_closed)
        self._prev_frame_button.setEnabled(not is_closed)
        self._next_frame_button.setEnabled(not is_closed)
        self._playhead_slider.setEnabled(not is_closed)
        self._timecode_field.setEnabled(
            not is_closed and self._edit_rate is not None
        )
        self._set_retry_visible(False)

    def set_av_preview_state(self, state: AVPreviewState) -> None:
        """Render the formal A/V transport state without deriving media time.

        Each published part is gated on the inputs it actually reads, so a
        repeated owner state does not re-render the stage badge, the diagnostics
        text, the transport clock or the button appearance.  The accepted state
        itself is always adopted: frame acceptance, scope invalidation and the
        next best-frame decision read ``self._av_state``, not the Qt widgets.
        """
        if not isinstance(state, AVPreviewState):
            raise TypeError("state must be an AVPreviewState")
        keep_stable_frame = self._retain_previous_picture(state)
        self._av_state = state
        self._state = None
        self._qt_frame = None
        request = state.video_request
        canvas = None if request is None else request.canvas
        projections = self._av_state_projections
        if projections.get("canvas") != canvas:
            projections["canvas"] = canvas
            if canvas is not None:
                self.configure_canvas(canvas)
        scopes_key = (state.generation, state.visual_status)
        if projections.get("scopes") != scopes_key:
            projections["scopes"] = scopes_key
            if state.visual_status is not VisualStatus.FRAME:
                self._scopes_panel.invalidate(
                    self.tr("No fresh Program frame.")
                )
        self._preview_label.set_gap(state.visual_status is VisualStatus.GAP)
        frame_key = (
            state.generation,
            state.playback_status,
            state.visual_status,
            state.error,
            keep_stable_frame,
            self._qt_av_frame,
            state.video_request,
            state.frame,
        )
        if (
            not self._qt_av_frame_matches_state(state)
            and not keep_stable_frame
            and projections.get("frame") != frame_key
        ):
            projections["frame"] = frame_key
            self._clear_preview_image()
            self._set_preview_text(
                _av_preview_text(state),
                dynamic=state.visual_status is VisualStatus.FRAME,
            )
        self._publish_stage_status()
        diagnostics_key = (
            state.generation,
            state.device_epoch,
            state.position,
            state.video_time,
            state.playback_status,
            state.requested_playing,
            state.visual_status,
            state.clock_kind,
            state.device_state,
            state.error,
            state.video_request,
            # The diagnostics text names the physical file each layer decoded
            # (original or proxy) and its typed fallback reason, so a new
            # accepted picture of the same demand is a different readout even
            # when every clock, transport and request field is unchanged.
            state.frame,
            state.dropped_video_frames,
            state.late_video_frames,
            state.skipped_video_demands,
            state.buffered_until,
            state.submitted_until,
            state.pending_audio_work,
            state.all_output_submitted,
            state.diagnostics,
        )
        if projections.get("diagnostics") != diagnostics_key:
            projections["diagnostics"] = diagnostics_key
            self._set_diagnostics_text(
                _av_diagnostics_text(state),
                _av_diagnostics_projection(state),
            )
        transport_key = (state.position, self._duration, self._edit_rate)
        if projections.get("transport") != transport_key:
            projections["transport"] = transport_key
            self._project_transport_position(state.position)
        is_closed = state.playback_status is PlaybackStatus.CLOSED
        is_error = state.playback_status is PlaybackStatus.ERROR
        buttons_key = (
            state.requested_playing,
            is_closed,
            is_error,
            _is_retryable_av_state(state),
        )
        if projections.get("buttons") != buttons_key:
            projections["buttons"] = buttons_key
            self._set_play_pause_button(state.requested_playing)
            self._prev_frame_button.setEnabled(not is_closed)
            self._next_frame_button.setEnabled(not is_closed)
            self._set_retry_visible(_is_retryable_av_state(state))
            self._playhead_slider.setEnabled(not is_closed)
            self._timecode_field.setEnabled(
                not is_closed and self._edit_rate is not None
            )
        self._play_pause_button.setEnabled(not is_closed and not is_error)
        quality_key = (state.preview_quality, state.preview_raster_scale)
        if projections.get("quality") != quality_key:
            projections["quality"] = quality_key
            self.set_preview_quality_state(
                state.preview_quality,
                state.preview_raster_scale,
            )

    def _retain_previous_picture(self, state: AVPreviewState) -> bool:
        """Whether the pixels already on screen may stand in for this state.

        The coordinator owns which frame is accepted and which demand is
        current; this is only the display rule for the interval in which that
        demand has no accepted frame yet. Pixels may keep the canvas only while
        they compose the *same picture* as the current demand
        (:func:`_same_composed_picture`: Timeline, Canvas, ordered layer stack
        with colour/effects/LUT/transition inputs, Titles/Graphics and the
        caption cue; only the exact samples may differ) and the transport is not
        asking to play:

        * a continuous drag, where every pointer sample is the target,
        * the current playback generation, whose successor demand is in flight,
        * a transport that is not playing: a paused seek, a paused refresh or a
          scrub release waiting for its exact frame.

        A composition edit (colour grade, effect, LUT, transition, caption,
        graphics, transform, blend, media revision…) is therefore never covered:
        those pixels no longer depict the current demand and are cleared exactly
        like before this rule existed.  The same holds when the composition is
        unchanged but this Program time now selects another *exact source
        sample* (a slip/speed/time-map edit): the old picture would be this very
        target's frame on the canvas, so only the existing loading state is
        honest. The retained picture is never presented as the target's exact
        frame either: the stage badge names what it is
        (:func:`_retained_picture_stage`).
        """
        if state.visual_status is not VisualStatus.LOADING:
            return False
        if self._qt_av_frame is None or state.video_request is None:
            return False
        shown = self._qt_av_frame.request
        if not _same_composed_picture(shown, state.video_request):
            return False
        if (
            shown.timeline_time == state.video_request.timeline_time
            and not _same_exact_sample(shown, state.video_request)
        ):
            # A different exact sample at the *same* Program time is not the
            # "another Program time" case: keeping it would badge a stale
            # source sample as this target's own picture.
            return False
        if self._retain_stable_frame_during_scrub:
            return True
        previous_state = self._av_state
        if state.playback_status is PlaybackStatus.PLAYING:
            return (
                previous_state is not None
                and previous_state.generation == state.generation
            )
        # No playback intent (paused seek/refresh/release): the last accepted
        # picture of this composition stays until the exact frame replaces it.
        return not state.requested_playing

    def set_scrub_active(self, active: bool) -> None:
        """Retain the last accepted pixels while a Program scrub seeks."""

        if not isinstance(active, bool):
            raise TypeError("active must be a bool")
        self._retain_stable_frame_during_scrub = active

    def set_preview_frame(self, frame: QtPreviewFrame) -> bool:
        """Display a Qt image only when it matches the current accepted request."""
        if not isinstance(frame, QtPreviewFrame):
            raise TypeError("frame must be a QtPreviewFrame")
        state = self._state
        if state is None or state.status != PreviewStatus.FRAME:
            return False
        request = state.request
        accepted_frame = state.frame
        if (
            request is None
            or accepted_frame is None
            or frame.generation != state.generation
            or frame.generation != request.generation
            or frame.generation != accepted_frame.generation
            or frame.clip_id != request.clip_id
            or frame.clip_id != accepted_frame.clip_id
        ):
            return False
        self._qt_frame = frame
        self._reset_preview_pixmap_cache()
        self._render_preview_image()
        return True

    def set_av_preview_frame(self, frame: QtAVPreviewFrame) -> bool:
        """Display an image only for the frame the coordinator just accepted."""
        if not isinstance(frame, QtAVPreviewFrame):
            raise TypeError("frame must be a QtAVPreviewFrame")
        state = self._av_state
        if state is None or state.visual_status is not VisualStatus.FRAME:
            return False
        if not _qt_av_frame_is_accepted(frame, state):
            return False
        self._qt_av_frame = frame
        self._reset_preview_pixmap_cache()
        self._render_preview_image()
        self._set_caption_warning(frame.caption)
        return True

    def caption_warning_text(self) -> str:
        """Return the visible caption restriction, or "" when reliable."""

        if not self._caption_warning_label.isVisible():
            return ""
        return self._caption_warning_label.text()

    def _set_caption_warning(
        self,
        caption: QtPreviewCaptionPaint | None,
    ) -> None:
        """Publish or clear the displayed frame's caption restriction.

        A reliable caption result and a frame without any caption both clear the
        warning; a restricted result keeps a specific, non-blocking explanation
        for as long as those pixels are displayed, so they can never be read as
        a reliable Program result.
        """

        text = ""
        if caption is not None and caption.restricted:
            text = _caption_restriction_text(self, caption)
        if self._caption_warning_label.text() != text:
            self._caption_warning_label.setText(text)
        self._caption_warning_label.setVisible(bool(text))
        if self._caption_warning_label.toolTip() != text:
            self._caption_warning_label.setToolTip(text)

    def configure_canvas(self, canvas: ProgramCanvas | None) -> None:
        """Update the target canvas aspect ratio from sequence settings."""
        if (
            canvas is not None
            and canvas.width_pixels > 0
            and canvas.height_pixels > 0
        ):
            par = (
                getattr(canvas, "pixel_aspect_ratio", Fraction(1, 1))
                or Fraction(1, 1)
            )
            display_w = canvas.width_pixels * par.numerator
            display_h = canvas.height_pixels * par.denominator
            self._preview_label.set_aspect_ratio(
                Fraction(display_w, display_h)
            )
        else:
            self._preview_label.set_aspect_ratio(Fraction(16, 9))

    def clear_preview_image(self) -> None:
        self._clear_preview_image()
        if self._av_state is not None:
            self._set_preview_text(
                _av_preview_text(self._av_state),
                dynamic=self._av_state.visual_status is VisualStatus.FRAME,
            )
        elif self._state is not None:
            self._set_preview_text(
                _preview_text(self._state),
                dynamic=self._state.status is PreviewStatus.FRAME,
            )

    def _configure_transport_button(
        self,
        button: QPushButton,
        icon_kind: _WorkspaceIcon,
        tooltip: str,
    ) -> None:
        """Apply one transport button appearance, once per distinct one.

        The Program Monitor pushes a new accepted transport state for every
        audio observation and every delivered frame, so this runs tens of
        times per second while the icon, tooltip and enabled state change a
        handful of times per session. Re-applying an identical appearance is
        skipped; a palette or style change clears the memo so a theme switch
        still repaints every glyph.
        """

        desired = (icon_kind, tooltip, 18)
        if self._transport_button_appearance.get(button) == desired:
            return
        self._transport_button_appearance[button] = desired
        button.setText("")
        button.setIcon(workspace_icon(icon_kind, self.palette(), icon_size=18))
        button.setIconSize(QSize(18, 18))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setStatusTip(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def _set_preview_text(self, text: str, *, dynamic: bool) -> None:
        visible_text = text if dynamic else _translate_visible_text(text)
        if self._preview_label.text() != visible_text:
            self._preview_label.setText(visible_text)

    def set_candidate_preview(self, active: bool, label: str = "") -> None:
        """Publish or clear the candidate-review stage notice.

        This is a view-only badge: the panel keeps showing whatever accepted
        frame the owner publishes, and no Project, admission or transport state
        is touched here.
        """

        if not isinstance(active, bool):
            raise TypeError("active must be a bool")
        if not isinstance(label, str):
            raise TypeError("label must be a string")
        resolved = label.strip()
        if (
            self._candidate_preview_active == active
            and self._candidate_preview_label == resolved
        ):
            return
        self._candidate_preview_active = active
        self._candidate_preview_label = resolved
        self._sync_record_controls()
        self._publish_stage_status()

    def set_provisional_media_verification(self, active: bool) -> None:
        """Publish or clear the non-blocking provisional-media notice.

        This is a view-only stage badge: it never changes media evidence,
        Project state or an admission decision, and the next stage refresh
        re-applies it so a still-provisional Program keeps showing it.
        """

        if not isinstance(active, bool):
            raise TypeError("active must be a bool")
        if self._provisional_media_verification == active:
            return
        self._provisional_media_verification = active
        if not active:
            self._provisional_verification_paused = False
        self._publish_stage_status()

    def set_provisional_verification_paused(self, active: bool) -> None:
        """Show or clear the non-blocking "verification paused" stage notice.

        Only the badge label changes: the current frame stays on screen, no
        demand is re-submitted and no media evidence or Project state moves.
        """

        if not isinstance(active, bool):
            raise TypeError("active must be a bool")
        if self._provisional_verification_paused == active:
            return
        self._provisional_verification_paused = active
        self._publish_stage_status()

    def _publish_stage_status(self) -> None:
        """Publish the one stage badge of the picture the panel really shows.

        ``set_av_preview_state`` and both provisional-verification setters go
        through this entry, so a notice flip reads the same evidence as a state
        publication: the displayed frame, the current video demand and the
        retained/temporary nature they imply. A verification notice therefore
        never drops the "seeking"/"temporary" nature of the pixels on screen,
        and a finished verification never degrades into a generic loading
        badge while no exact frame has arrived yet.
        """

        if self._av_state is not None:
            state = self._av_state
            retained = (
                _retained_picture_stage(self._qt_av_frame, state)
                if self._retain_previous_picture(state)
                else None
            )
            stage_state = _preview_stage_status(
                state,
                provisional_media_verification=(
                    self._provisional_media_verification
                ),
                provisional_verification_paused=(
                    self._provisional_verification_paused
                ),
                retained_picture=retained,
            )
            stage_key = (
                stage_state,
                state.playback_status,
                state.visual_status,
                state.error,
                self._candidate_preview_active,
            )
        elif self._state is not None:
            stage_state = _preview_stage_status(self._state)
            stage_key = (stage_state, self._candidate_preview_active)
        else:
            return
        if self._av_state_projections.get("stage") == stage_key:
            return
        self._av_state_projections["stage"] = stage_key
        if self._candidate_preview_active:
            # The review marker is the strongest fact of this badge: while it
            # shows, these pixels are never the committed Program.
            stage_state = (
                stage_state[0] + "-candidate",
                stage_state[1],
                self._candidate_preview_label or "Candidate preview",
            )
        self._set_stage_status(*stage_state)

    def _set_stage_status(
        self,
        state_key: str,
        source_text: str,
        notice: str | None = None,
    ) -> None:
        translated_text = QCoreApplication.translate(
            _PREVIEW_CONTEXT,
            source_text,
        )
        if notice is not None:
            translated_text = (
                translated_text
                + _PREVIEW_STAGE_NOTICE_SEPARATOR
                + QCoreApplication.translate(_PREVIEW_CONTEXT, notice)
            )
        state_changed = (
            self._preview_status_label.property("movixPreviewState")
            != state_key
        )
        if state_changed:
            self._preview_status_label.setProperty(
                "movixPreviewState",
                state_key,
            )
        if self._preview_status_label.text() != translated_text:
            self._preview_status_label.setText(translated_text)
        self._preview_status_label.setVisible(True)
        if state_changed:
            self._refresh_style(self._preview_status_label)

    def _set_diagnostics_text(self, full_text: str, projection: str) -> None:
        self._diagnostics_text_value = full_text
        if self._diagnostics_label.text() != projection:
            self._diagnostics_label.setText(projection)
        if self._diagnostics_label.toolTip() != full_text:
            self._diagnostics_label.setToolTip(full_text)
        if self._diagnostics_label.accessibleDescription() != full_text:
            self._diagnostics_label.setAccessibleDescription(full_text)

    def _set_retry_visible(self, visible: bool) -> None:
        self._retry_button.setVisible(visible)
        self._retry_button.setEnabled(visible)

    @staticmethod
    def _refresh_style(widget: QWidget) -> None:
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)
        widget.update()

    def _semantic_theme_sink_available(self) -> bool:
        return isValid(self)

    def _capture_semantic_theme_snapshot(self) -> object:
        return self._semantic_theme_tokens

    def _apply_semantic_theme_tokens(self, tokens: _SemanticThemeTokens) -> None:
        if not isinstance(tokens, _SemanticThemeTokens):
            raise TypeError("tokens must be _SemanticThemeTokens")
        # The palette-independent placeholder QSS belongs exclusively to the
        # application owner. This marker only records reversible sink delivery;
        # it never chooses or owns a Light/Dark mode.
        self._semantic_theme_tokens = tokens
        self._record_bar.set_semantic_tokens(tokens)
        self._preview_label.update()
        self.update()

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None:
        if snapshot is not None and not isinstance(snapshot, _SemanticThemeTokens):
            raise TypeError("preview theme snapshot is invalid")
        self._semantic_theme_tokens = snapshot
        self._record_bar.set_semantic_tokens(snapshot)
        self._preview_label.update()
        self.update()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange):
            self._playhead_label.setMinimumWidth(
                self._playhead_label.sizeHint().width()
            )
        if event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.StyleChange,
        ):
            # A transport glyph is rasterized in palette colours, so a theme
            # or style change must repaint the buttons the memo skipped.
            appearance = getattr(self, "_transport_button_appearance", None)
            if appearance is not None:
                appearance.clear()
                self._set_play_pause_button(self._is_playing())
        if event.type() == QEvent.Type.DevicePixelRatioChange:
            self._render_current_preview_image()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self._transport and event.type() in (
            QEvent.Type.Resize, QEvent.Type.LayoutRequest,
        ):
            self._layout_transport()
        if watched is self._preview_label and event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.DevicePixelRatioChange,
        ):
            self._render_current_preview_image()
            self._publish_monitor_display_pixels()
        return super().eventFilter(watched, event)

    def _layout_transport(self) -> None:
        widths = tuple(
            max(widget.minimumWidth(), widget.minimumSizeHint().width())
            for widget in (
                self._prev_frame_button, self._next_frame_button,
                self._play_pause_button, self._retry_slot,
                self._playhead_slider, self._playhead_slot,
                self._timecode_field,
            )
        )
        required = sum(widths) + 6 * _PREVIEW_TRANSPORT_GAP
        compact = self._transport.width() < required
        if compact == self._transport_compact:
            return
        self._transport_compact = compact
        self._transport_grid.removeWidget(self._playhead_slot)
        self._transport_grid.removeWidget(self._timecode_field)
        if compact:
            self._transport_grid.addWidget(
                self._playhead_slot, 1, 0, 1, 6,
                Qt.AlignmentFlag.AlignRight,
            )
            self._transport_grid.addWidget(self._timecode_field, 1, 6)
        else:
            self._transport_grid.addWidget(self._playhead_slot, 0, 5)
            self._transport_grid.addWidget(self._timecode_field, 0, 6)
        self._transport.setFixedHeight(
            2 * _PREVIEW_TRANSPORT_HEIGHT + _PREVIEW_TRANSPORT_GAP
            if compact else _PREVIEW_TRANSPORT_HEIGHT
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._render_current_preview_image()
        self._publish_monitor_display_pixels()

    def _render_current_preview_image(self) -> None:
        if self._qt_frame is not None or self._qt_av_frame is not None:
            self._render_preview_image()

    def _begin_seek_drag(self) -> None:
        self._seek_drag_active = True
        self.scrub_started.emit()

    def _project_seek_target(self, frame_count: int) -> None:
        if self._edit_rate is None:
            return
        target_time = Time.frames(frame_count, self._edit_rate)
        self._playhead_label.setText(
            _format_transport_time(
                target_time,
                self._duration,
                self._edit_rate,
            )
        )
        self.scrub_updated.emit(target_time)

    def _finish_seek_drag(self) -> None:
        if not self._seek_drag_active:
            return
        self._seek_drag_active = False
        self._emit_seek(self._playhead_slider.value())
        self.scrub_released.emit()

    def seek_to_start(self) -> None:
        """Request the first Program frame; presentation only."""

        self.seek_requested.emit(Time.zero())

    def seek_to_end(self) -> None:
        """Request the last Program frame, clamped to real content."""

        if self._edit_rate is None:
            return
        one_frame = Time.frames(1, self._edit_rate)
        target = max(Time.zero(), self._duration - one_frame)
        self.seek_requested.emit(target)

    def _on_slider_value_changed(self, frame_count: int) -> None:
        if not self._seek_drag_active and self._edit_rate is not None:
            target_time = Time.frames(frame_count, self._edit_rate)
            self.seek_requested.emit(target_time)

    def _emit_seek(self, frame_count: int) -> None:
        if self._edit_rate is None:
            return
        self.seek_requested.emit(Time.frames(frame_count, self._edit_rate))

    def _project_transport_position(self, position: Time) -> None:
        if self._seek_drag_active:
            return
        label = _format_transport_time(
            position, self._duration, self._edit_rate
        )
        if self._playhead_label.text() != label:
            self._playhead_label.setText(label)
        if self._edit_rate is not None:
            value = _time_frame_count(position, self._edit_rate)
            if self._playhead_slider.value() != value:
                self._playhead_slider.blockSignals(True)
                self._playhead_slider.setValue(value)
                self._playhead_slider.blockSignals(False)

    def _commit_position_timecode(
        self,
        at: object,
        normalized_from_negative: bool,
    ) -> None:
        """Seek to one accepted position label (``PM-REQ-054``/``055``).

        The label was already parsed by the single timecode owner at the current
        edit rate, so this panel only turns the accepted exact ``Time`` into the
        transport seek intent it already had: one intent per commit, never per
        keystroke, and never a Project/history mutation.
        """

        if not isinstance(at, Time):
            raise TypeError("at must be a Time")
        self._set_timecode_feedback(
            self.tr("Negative positions are normalized to the program start.")
            if normalized_from_negative
            else ""
        )
        self.seek_requested.emit(at)

    def _reject_position_timecode(self, problem: str) -> None:
        """Report one rejected label and keep the accepted position."""

        self._set_timecode_feedback(self._timecode_problem_text(problem))

    def _timecode_problem_text(self, problem: str) -> str:
        """One closed rejection token as the user-facing reason."""

        if problem == TIMECODE_PROBLEM_INVALID_TEXT:
            return self.tr(
                "Enter a timecode as HH:MM:SS:FF, MM:SS:FF or SS:FF."
            )
        if problem == TIMECODE_PROBLEM_FRAME_OUT_OF_RANGE:
            rate = self._edit_rate
            if rate is None:
                return self.tr(
                    "The frame field is outside the current edit rate."
                )
            return self.tr(
                "The frame field must be between 0 and {0} at the current "
                "edit rate."
            ).format(_timecode_label_rate(rate) - 1)
        if problem == TIMECODE_PROBLEM_FIELD_OUT_OF_RANGE:
            return self.tr("Minutes and seconds must be less than 60.")
        if problem == TIMECODE_PROBLEM_OUT_OF_RANGE:
            return self.tr("That timecode is outside the addressable range.")
        if problem == TIMECODE_PROBLEM_NOT_EXACT:
            return self.tr(
                "That timecode does not land exactly on the current frame grid."
            )
        if problem == TIMECODE_PROBLEM_DROP_FRAME_UNSUPPORTED:
            return self.tr("Drop-frame timecode is not supported yet.")
        return self.tr("That position label cannot be used.")

    def _set_timecode_feedback(self, text: str) -> None:
        self._timecode_feedback.setText(text)
        self._timecode_feedback.setVisible(bool(text))

    def _qt_frame_matches_state(self, state: PreviewState) -> bool:
        frame = self._qt_frame
        request = state.request
        accepted_frame = state.frame
        return (
            frame is not None
            and state.status == PreviewStatus.FRAME
            and request is not None
            and accepted_frame is not None
            and frame.generation == state.generation
            and frame.generation == request.generation
            and frame.generation == accepted_frame.generation
            and frame.clip_id == request.clip_id
            and frame.clip_id == accepted_frame.clip_id
        )

    def _qt_av_frame_matches_state(self, state: AVPreviewState) -> bool:
        frame = self._qt_av_frame
        return frame is not None and _qt_av_frame_matches_state(frame, state)

    def _clear_preview_image(self) -> None:
        if (
            self._qt_frame is None
            and self._qt_av_frame is None
            and self._preview_source_pixmap is None
            and self._preview_scaled_pixmap is None
        ):
            return
        self._qt_frame = None
        self._qt_av_frame = None
        self._reset_preview_pixmap_cache()
        self._preview_label.clear()
        # The restricted caption belonged to the pixels that were just dropped;
        # a placeholder or gap must not keep a stale report about them.
        self._set_caption_warning(None)

    def _reset_preview_pixmap_cache(self) -> None:
        self._preview_source_frame = None
        self._preview_source_pixmap = None
        self._preview_scaled_pixmap = None
        self._preview_scaled_key = None
        ledger = preview_frame_ledger()
        if ledger.enabled:
            # Releasing the pixmap caches is the product's own release point:
            # neither monitor storage is retained after this line.
            ledger.record_retention("panel_source_pixmap", 0)
            ledger.record_retention("panel_scaled_pixmap", 0)

    def _create_preview_source_pixmap(
        self,
        frame: QtPreviewFrame | QtAVPreviewFrame,
    ) -> QPixmap:
        ledger = preview_frame_ledger()
        if not ledger.enabled:
            # The ledger is off: this monitor path does exactly the work it did
            # before the ledger existed, including the conversion itself.
            return QPixmap.fromImage(frame.image)
        started = ledger.start()
        pixmap = QPixmap.fromImage(frame.image)
        ledger.record_copy(
            stage=PreviewFrameStage.QPIXMAP_CONVERSION,
            identity=_panel_frame_identity(frame),
            byte_count=frame.image.sizeInBytes(),
            nanos=ledger.elapsed(started),
            storage_key=int(pixmap.cacheKey()),
        )
        ledger.record_retention(
            "panel_source_pixmap",
            _pixmap_byte_count(pixmap),
        )
        return pixmap

    def _scale_preview_pixmap(
        self,
        source_pixmap: QPixmap,
        target_size: QSize,
        device_pixel_ratio: float,
    ) -> QPixmap:
        physical_size = QSize(
            max(1, round(target_size.width() * device_pixel_ratio)),
            max(1, round(target_size.height() * device_pixel_ratio)),
        )
        ledger = preview_frame_ledger()
        started = ledger.start()
        pixmap = source_pixmap.scaled(
            physical_size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        pixmap.setDevicePixelRatio(device_pixel_ratio)
        if started is not None:
            ledger.record_copy(
                stage=PreviewFrameStage.DISPLAY_SCALE,
                identity=self._panel_display_identity(),
                byte_count=_pixmap_byte_count(pixmap),
                nanos=ledger.elapsed(started),
                storage_key=int(pixmap.cacheKey()),
            )
            ledger.record_retention(
                "panel_scaled_pixmap",
                _pixmap_byte_count(pixmap),
            )
        return pixmap

    def _panel_display_identity(self) -> PreviewFrameIdentity | None:
        """Identity of the frame the monitor is currently scaling."""

        frame = (
            self._qt_av_frame
            if self._qt_av_frame is not None
            else self._qt_frame
        )
        return None if frame is None else _panel_frame_identity(frame)

    def _render_preview_image(self) -> None:
        frame = (
            self._qt_av_frame
            if self._qt_av_frame is not None
            else self._qt_frame
        )
        if frame is None:
            return
        new_frame = self._preview_source_frame is not frame
        started = time.perf_counter() if new_frame else 0.0
        if new_frame or self._preview_source_pixmap is None:
            self._preview_source_frame = frame
            self._preview_source_pixmap = self._create_preview_source_pixmap(
                frame
            )
            self._preview_scaled_pixmap = None
            self._preview_scaled_key = None

        source_pixmap = self._preview_source_pixmap
        if source_pixmap is None:
            return
        target_rect = self._preview_label.canvas_rect()
        target_size = (
            target_rect.size()
            if not target_rect.isEmpty()
            else self._preview_label.contentsRect().size()
        )
        device_pixel_ratio = self._preview_label.devicePixelRatioF()
        scaled_key = (
            target_size.width(),
            target_size.height(),
            round(device_pixel_ratio, 4),
        )
        if (
            self._preview_scaled_pixmap is None
            or self._preview_scaled_key != scaled_key
        ):
            pixmap = source_pixmap
            if target_size.width() > 0 and target_size.height() > 0:
                pixmap = self._scale_preview_pixmap(
                    source_pixmap,
                    target_size,
                    device_pixel_ratio,
                )
            self._preview_scaled_pixmap = pixmap
            self._preview_scaled_key = scaled_key
        self._preview_label.setText("")
        self._preview_label.set_canvas_pixmap(
            self._preview_scaled_pixmap,
            identity=_panel_frame_identity(frame),
        )
        program_time = Time.zero()
        generation = 0
        if isinstance(frame, QtAVPreviewFrame):
            program_time = frame.request.timeline_time
            generation = frame.request.generation
        elif isinstance(frame, QtPreviewFrame):
            program_time = frame.presentation_time
            generation = frame.generation
        self._scopes_panel.consider_frame(
            frame.image,
            format_milliseconds_time(program_time),
            generation=generation,
        )
        if new_frame:
            self._publish_display_cost(frame, started)

    def _publish_display_cost(self, frame: object, started: float) -> None:
        """Report what one accepted frame cost this monitor.

        The measured work is exactly what this panel performs for a new
        accepted frame before anything is painted: the source ``QPixmap`` and
        the smooth scale to the canvas physical size. The paint that follows
        is a separate event and is not included, and this is never the
        wall-clock interval between two events.

        Only a Program Preview frame carries a raster tier, so only it can say
        anything about the automatic policy. The report names the exact frame
        that was measured — generation, clip, Program time and raster tier —
        so a late report for an older frame, another tier or another window
        size can neither be added to another frame's request sample nor
        rewrite the current tier's evidence.
        """

        if not isinstance(frame, QtAVPreviewFrame):
            return
        elapsed = time.perf_counter() - started
        if elapsed < 0.0:  # pragma: no cover - defensive
            return
        measured = frame.frame
        self.preview_display_cost_measured.emit(
            PreviewDisplayCost(
                generation=measured.generation,
                clip_id=measured.clip_id,
                presentation_time=measured.presentation_time,
                raster_scale=measured.raster_scale,
                canvas_pixels=self._physical_canvas_pixels(),
                cost=Time(int(round(elapsed * 1_000_000.0)), 1_000_000),
            )
        )


_PLAYBACK_ERROR_LABELS = {
    "color_confirmation_required": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Preview needs input color confirmation. Select the Clip, open Color, "
        "then use Check Input Color and Confirm BT.709 (limited).",
    ),
    "invalid_project": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview project is invalid."
    ),
    "invalid_time": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview time is invalid."
    ),
    "frame_misaligned": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview frame is misaligned."
    ),
    "unsupported_conform": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview conform is unsupported."
    ),
    "unsupported_operation": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview operation is unsupported."
    ),
    "media_binding_missing": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview media binding is missing."
    ),
    "audio_output_device_missing": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The audio output device is unavailable."
    ),
    "audio_output_fatal": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "The audio output device stopped unexpectedly.",
    ),
    "playback_audio_decoder_missing": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview audio decoder is unavailable."
    ),
    "playback_audio_result_mismatch": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview audio result is out of date."
    ),
    "playback_buffer_discontinuity": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Preview audio buffering was interrupted.",
    ),
    "playback_buffer_identity_mismatch": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Preview audio buffering is out of date.",
    ),
    "playback_buffer_payload_invalid": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Preview audio buffering returned invalid data.",
    ),
    "playback_clock_invalid": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview playback clock is invalid."
    ),
    "playback_plan_invalid": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview playback plan is invalid."
    ),
    "playback_plan_no_progress": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "The preview playback plan made no progress.",
    ),
    "media_access_denied": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview media access was denied."
    ),
    "media_audio_layout_unsupported": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview audio layout is unsupported."
    ),
    "media_audio_pts_discontinuity": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview audio timing was interrupted."
    ),
    "media_audio_sample_mapping_invalid": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Preview audio sample mapping is invalid.",
    ),
    "media_audio_sample_rate_mismatch": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Preview audio sample rate does not match.",
    ),
    "media_audio_sample_unavailable": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview audio samples are unavailable."
    ),
    "media_audio_timing_unavailable": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview audio timing is unavailable."
    ),
    "media_binding_id_mismatch": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Preview media binding identity does not match.",
    ),
    "media_binding_index_missing": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview media binding index is missing."
    ),
    "media_binding_kind_mismatch": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview media binding kind does not match."
    ),
    "media_decode_failed": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview media decoding failed."
    ),
    "media_dependency_missing": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "A preview media dependency is unavailable.",
    ),
    "media_file_missing": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview media file is unavailable."
    ),
    "media_not_file": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview media target is not a file."
    ),
    "media_open_failed": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview media could not be opened."
    ),
    "media_resample_failed": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview audio resampling failed."
    ),
    "media_resample_output_short": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Preview audio resampling returned short data.",
    ),
    "media_resample_phase_unrepresentable": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "Preview audio resampling timing is invalid.",
    ),
    "media_seek_failed": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview media seeking failed."
    ),
    "media_frame_unavailable": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview video frame is unavailable."
    ),
    "media_image_conversion_failed": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "The preview video image could not be converted.",
    ),
    "media_target_not_addressable": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview media target is unavailable."
    ),
    "media_time_out_of_range": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview media time is out of range."
    ),
    "media_timing_unavailable": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Preview media timing is unavailable."
    ),
    "unsupported_media_target": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The preview media target is unsupported."
    ),
    "audio_output_format_unsupported": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "The audio output format is unsupported."
    ),
    "audio_output_io_failed": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel", "Audio output I/O failed."
    ),
    "audio_output_open_failed": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "The audio output device could not be opened.",
    ),
    "playback_device_epoch_mismatch": QT_TRANSLATE_NOOP(
        "ReferencePreviewPanel",
        "The preview audio device state is out of date.",
    ),
}


def _translate_visible_text(text: str) -> str:
    if text.startswith("ERROR ["):
        _, detail = text.split("\n", 1)
        return "\n".join(
            (
                text.split("\n", 1)[0],
                QCoreApplication.translate(_PREVIEW_CONTEXT, detail),
            )
        )
    return QCoreApplication.translate(_PREVIEW_CONTEXT, text)


def _playback_failure_label(kind: object, code: object) -> str:
    """Translated failure sentence for the primary monitor text."""

    kind_value = getattr(kind, "value", None)
    if not isinstance(kind_value, str) or not isinstance(code, str):
        return _PREVIEW_FAILURE_TEXT
    label = _PLAYBACK_ERROR_LABELS.get(code)
    if label is None or not _playback_kind_matches_code(kind_value, code):
        return _PREVIEW_FAILURE_TEXT
    return label


def _stable_playback_error_text(kind: object, code: object) -> str:
    """Keep the typed failure identity for the diagnostics surface only."""

    kind_value = getattr(kind, "value", None)
    if not isinstance(kind_value, str) or not isinstance(code, str):
        return _PREVIEW_FAILURE_TEXT
    label = _playback_failure_label(kind, code)
    if label == _PREVIEW_FAILURE_TEXT:
        return label
    return f"ERROR [{kind_value}/{code}]\n{label}"


def _caption_restriction_text(
    panel: "ReferencePreviewPanel",
    caption: QtPreviewCaptionPaint,
) -> str:
    """One specific, translated explanation of a restricted caption frame.

    The requested font family, the temporary family that was actually painted
    and the affected Caption Track are always named, so a restricted monitor
    frame can never be read as a reliable caption result.
    """

    reason = caption.reason
    if reason == CAPTION_REASON_FONT_UNAVAILABLE:
        return panel.tr(
            "Restricted caption preview: the font {requested} is unavailable, "
            "so {temporary} is shown for caption track {track}. This frame is "
            "not a reliable caption result."
        ).format(
            requested=caption.requested_family,
            temporary=caption.painted_family,
            track=caption.track_id,
        )
    if reason == CAPTION_REASON_MISSING_GLYPHS:
        return panel.tr(
            "Restricted caption preview: the font {requested} has no glyphs "
            "for {code_points} on caption track {track}. This frame is not a "
            "reliable caption result."
        ).format(
            requested=caption.requested_family,
            code_points=", ".join(
                str(value) for value in caption.missing_glyphs
            ),
            track=caption.track_id,
        )
    if reason == CAPTION_REASON_FALLBACK_REFUSED:
        return panel.tr(
            "Restricted caption preview: no caption was painted for caption "
            "track {track} because this preview may not substitute a missing "
            "font. This frame is not a reliable caption result."
        ).format(track=caption.track_id)
    if reason == CAPTION_REASON_CANVAS_MISMATCH:
        return panel.tr(
            "Restricted caption preview: the Program frame size does not match "
            "the caption canvas of caption track {track}, so no caption was "
            "painted. This frame is not a reliable caption result."
        ).format(track=caption.track_id)
    if reason == CAPTION_REASON_PAINT_FAILED:
        return panel.tr(
            "Restricted caption preview: the caption of caption track {track} "
            "could not be painted. This frame is not a reliable caption result."
        ).format(track=caption.track_id)
    return panel.tr(
        "Restricted caption preview for caption track {track}. This frame is "
        "not a reliable caption result."
    ).format(track=caption.track_id)


def _playback_kind_matches_code(kind: str, code: str) -> bool:
    if code in {
        "invalid_project",
        "invalid_time",
        "frame_misaligned",
        "unsupported_conform",
        "unsupported_operation",
    }:
        return kind == "core"
    if code.startswith("audio_output_"):
        return kind == "audio_device"
    if code.startswith("playback_"):
        return kind == "playback"
    return kind == "media"


def _is_pending_admission_code(code: str | None) -> bool:
    """True for the Workspace runtime's transient fresh-admission wait.

    That wait shares the blocked/error shape so a seek keeps its target, but it
    is not a playback failure: it resolves into a frame once the media
    observation lands. The code is owned by the Workspace Preview runtime, so
    it is imported lazily and this lower-level panel stays importable alone.
    """

    if code is None:
        return False
    from ._workspace_preview import _PREVIEW_PENDING_CODE

    return code == _PREVIEW_PENDING_CODE


def _preview_text(state: PreviewState) -> str:
    if state.status == PreviewStatus.LOADING:
        return _PREVIEW_LOADING_TEXT
    if state.status == PreviewStatus.FRAME and state.frame is not None:
        return state.frame.label
    if state.status == PreviewStatus.GAP:
        return _PREVIEW_GAP_TEXT
    if state.status == PreviewStatus.OUTSIDE:
        return _PREVIEW_OUTSIDE_TEXT
    if state.status == PreviewStatus.ERROR and state.error is not None:
        if _is_pending_admission_code(state.error.code):
            return _PREVIEW_LOADING_TEXT
        return _playback_failure_label(state.error.kind, state.error.code)
    if state.status == PreviewStatus.CLOSED:
        return _PREVIEW_CLOSED_TEXT
    return state.status.value.upper()


def _same_composed_picture(
    left: PreviewRequest,
    right: PreviewRequest,
) -> bool:
    """True when two demands would compose the same complete picture.

    This is the identity of the *pixels* of one Program composition: the
    Timeline, the Canvas, the ordered layer stack with all its compositing
    inputs, and the Title/Graphics objects and main Caption cue painted over it.
    Only the exact samples may differ, so a composition edit (colour, effect,
    LUT, transition, caption or graphics) never matches, while a sample-only
    seek of an unchanged composition always does.

    The sampled source is *not* part of this identity: which exact sample a
    Program time selects is a separate fact (:func:`_same_exact_sample`), because
    a slip/speed/time-map edit changes it without touching any compositing input.

    The raster tier is deliberately not part of it either: it is the scale the
    same picture is rendered at, which ``_qt_av_frame_matches_state`` already
    owns.
    """

    return (
        left.timeline_id == right.timeline_id
        and left.canvas == right.canvas
        and left.caption == right.caption
        and left.graphics == right.graphics
        and same_preview_compositing_inputs(left, right)
    )


def _same_exact_sample(
    left: PreviewRequest,
    right: PreviewRequest,
) -> bool:
    """True when every video layer demands the same exact source sample.

    ``sample_time`` is the exact source sample the executor decodes for a layer
    (the same identity its frame cache is keyed by), so this asks "is this
    picture the very sample this demand selects", not "is it near in time".
    """

    if len(left.layers) != len(right.layers):
        return False
    return all(
        a.sample_time == b.sample_time
        for a, b in zip(left.layers, right.layers)
    )


def _same_video_contribution(
    left: PreviewRequest,
    right: PreviewRequest,
) -> bool:
    """True when two demands still address the same layered contribution.

    The coordinator keeps the displayed stable frame while the *next* demand of
    the same layer stack is in flight; the demand differs by sample only.  A
    different generation, ordered layer stack, timeline or canvas is a
    different (or invalidated) contribution and must never reuse the old
    pixels.
    """

    return (
        left.generation == right.generation
        and left.timeline_id == right.timeline_id
        and left.canvas == right.canvas
        and same_preview_compositing_inputs(left, right)
    )


def _panel_frame_identity(
    frame: QtPreviewFrame | QtAVPreviewFrame,
) -> PreviewFrameIdentity | None:
    """The ownership identity of one monitor frame, or ``None`` when unknown.

    A Program frame carries its own generation, contribution and raster tier; a
    Source Monitor frame has no tier, so its full raster is recorded as the
    identity the ledger joins its copies by.
    """

    image = frame.image
    if image.isNull():
        return None
    if isinstance(frame, QtAVPreviewFrame):
        return PreviewFrameIdentity(
            generation=frame.frame.generation,
            clip_id=frame.frame.clip_id,
            presentation_seconds=frame.frame.presentation_time.to_fraction(),
            raster_scale=frame.frame.raster_scale,
            raster_width=image.width(),
            raster_height=image.height(),
        )
    return PreviewFrameIdentity(
        generation=frame.generation,
        clip_id=frame.clip_id,
        presentation_seconds=frame.presentation_time.to_fraction(),
        raster_scale=Fraction(1),
        raster_width=image.width(),
        raster_height=image.height(),
    )


def _pixmap_byte_count(pixmap: QPixmap) -> int:
    """Pixel bytes one pixmap storage holds in the raster backend."""

    if pixmap.isNull():
        return 0
    return (
        pixmap.width() * pixmap.height() * max(1, int(pixmap.depth())) // 8
    )


def _qt_av_frame_is_accepted(
    frame: QtAVPreviewFrame,
    state: AVPreviewState,
) -> bool:
    """True only for the frame the coordinator accepted for this demand.

    ``raster_scale`` is part of the composed frame identity, so a frame of
    another tier is *not* an answer even at the very same Program time and
    contribution: a late low-tier delivery may keep an already displayed
    picture alive but must never replace the accepted clear frame.
    """

    if (
        state.visual_status is not VisualStatus.FRAME
        or state.video_request is None
        or state.frame is None
    ):
        return False
    if frame.frame.generation != state.generation:
        return False
    if frame.frame != state.frame:
        return False
    if frame.request == state.video_request:
        return True
    # The coordinator owns one accepted stable frame across the same
    # contribution; the panel may keep its exact pixels until a new
    # authoritative frame replaces them, but never across a different or
    # invalidated contribution.
    return _same_video_contribution(frame.request, state.video_request)


def _qt_av_frame_matches_state(
    frame: QtAVPreviewFrame,
    state: AVPreviewState,
) -> bool:
    """True while the displayed pixels still depict the accepted picture.

    Besides an exact acceptance this allows the one retention case a derived
    raster creates: the same Program time and contribution rendered at another
    tier is the same picture, so the pixels already on screen stay until the
    current tier is delivered. No other time, generation or contribution may
    reuse them.
    """

    if _qt_av_frame_is_accepted(frame, state):
        return True
    if (
        state.visual_status is not VisualStatus.FRAME
        or state.video_request is None
        or state.frame is None
    ):
        return False
    if frame.frame.generation != state.generation:
        return False
    return (
        frame.frame.presentation_time == state.frame.presentation_time
        and frame.frame.clip_id == state.frame.clip_id
        and _same_video_contribution(frame.request, state.video_request)
    )


def _av_preview_text(state: AVPreviewState) -> str:
    if state.playback_status is PlaybackStatus.ERROR and state.error is not None:
        if _is_pending_admission_code(state.error.code):
            return _PREVIEW_LOADING_TEXT
        return _playback_failure_label(state.error.kind, state.error.code)
    if state.playback_status is PlaybackStatus.CLOSED:
        return _PREVIEW_CLOSED_TEXT
    if state.visual_status is VisualStatus.LOADING:
        return _PREVIEW_LOADING_TEXT
    if state.visual_status is VisualStatus.FRAME and state.frame is not None:
        return state.frame.label
    if state.visual_status is VisualStatus.GAP:
        return _PREVIEW_AV_GAP_TEXT
    if state.visual_status is VisualStatus.OUTSIDE:
        return (
            _PREVIEW_END_TEXT
            if state.playback_status is PlaybackStatus.ENDED
            else _PREVIEW_OUTSIDE_TEXT
        )
    return state.visual_status.value.upper()


def _av_diagnostics_text(state: AVPreviewState) -> str:
    frame_exact = (
        "none" if state.frame is None else str(state.frame.exact).lower()
    )
    lines = [
        f"generation={state.generation}",
        f"device_epoch={state.device_epoch}",
        f"timeline_time={format_milliseconds_time(state.position)}",
        f"video_time={format_milliseconds_time(state.video_time)}",
        f"transport={state.playback_status.value}",
        f"requested_playing={str(state.requested_playing).lower()}",
        f"visual={state.visual_status.value}",
        f"frame_exact={frame_exact}",
        f"clock={state.clock_kind.value}",
        f"device={state.device_state.value}",
    ]
    if state.error is not None:
        error_text = _stable_playback_error_text(
            state.error.kind,
            state.error.code,
        )
        lines.append("failure=" + error_text.split("\n", 1)[0])
    request = state.video_request
    if request is not None:
        if request.has_video_layers:
            layer = request.top_layer
            lines.extend(
                (
                    f"clip={layer.clip_id}",
                    f"asset={layer.asset_id}",
                    f"stream={layer.stream_id}",
                    f"source_time="
                    f"{format_milliseconds_time(layer.source_time)}",
                    f"sample_time="
                    f"{format_milliseconds_time(layer.sample_time)}",
                    "source_frame="
                    + (
                        "unknown"
                        if layer.source_frame is None
                        else str(layer.source_frame)
                    ),
                    f"target={layer.media_target.normalized_absolute_path}",
                )
            )
        else:
            # A Program canvas frame has no media source; name the caption cue
            # the shared stage paints on the canonical black canvas.
            caption = request.caption
            lines.extend(
                (
                    "source=program_canvas",
                    "caption_track="
                    + ("none" if caption is None else caption.track_id),
                    "caption_cue="
                    + ("none" if caption is None else caption.cue_id),
                )
            )
    return "  |  ".join(lines + list(_decode_source_lines(state)))


def _decode_source_lines(state: AVPreviewState) -> tuple[str, ...]:
    """Typed decode provenance of the picture the state carries.

    A fallback to the original media is never silent: the accepted frame names
    the physical file it decoded (``original``/``proxy``), the resolver's typed
    decision for that demand, and why the proxy was not used
    (``fallback_reason``). These are internal diagnostic tokens, so they stay
    untranslated like every other diagnostics field.
    """

    frame = state.frame
    if frame is None:
        return ()
    lines: list[str] = []
    for source in frame.decode_sources:
        decision = "none" if source.decision is None else source.decision.value
        fallback = (
            "none"
            if source.fallback_reason is None
            else source.fallback_reason.value
        )
        lines.append(
            f"decode_source={source.asset_id}:{source.kind.value}"
            f" decision={decision} fallback={fallback}"
        )
        if source.decode_source_identity:
            lines.append(
                f"decode_source_identity={source.decode_source_identity}"
            )
    return tuple(lines)


def _decode_source_projection(state: AVPreviewState) -> str:
    """One-line decode provenance for the diagnostics readout."""

    frame = state.frame
    if frame is None or not frame.decode_sources:
        return ""
    parts = []
    for source in frame.decode_sources:
        part = f"{source.asset_id}:{source.kind.value}"
        if source.fallback_reason is not None:
            part += f"({source.fallback_reason.value})"
        parts.append(part)
    return "source=" + ",".join(parts)


def _diagnostics_text(state: PreviewState) -> str:
    lines = [
        f"generation={state.generation}",
        f"timeline_time={format_milliseconds_time(state.playhead)}",
        f"transport={'playing' if state.is_playing else 'paused'}",
        f"status={state.status.value}",
    ]
    request = state.request
    if request is not None and request.has_video_layers:
        layer = request.top_layer
        lines.extend(
            (
                f"clip={layer.clip_id}",
                f"asset={layer.asset_id}",
                f"stream={layer.stream_id}",
                f"source_time={format_milliseconds_time(layer.source_time)}",
                f"sample_time={format_milliseconds_time(layer.sample_time)}",
                "source_frame="
                + (
                    "unknown"
                    if layer.source_frame is None
                    else str(layer.source_frame)
                ),
                f"target={layer.media_target.normalized_absolute_path}",
            )
        )
    return "  |  ".join(lines)


def _retained_picture_stage(
    frame: QtAVPreviewFrame | None,
    state: AVPreviewState,
) -> str:
    """Name what the retained pixels really are.

    A temporary scrub picture stays temporary even after the exact re-request,
    because its own ``exact`` fact does not change when the demand does. A
    picture only counts as the target's own picture when it composes exactly the
    current demand *and* shows that demand's own exact source sample at the same
    Program time; a picture of another Program time, another composition or
    another source sample says so instead of claiming the target.
    """
    if frame is not None and not frame.frame.exact:
        return "temporary"
    if state.requested_playing:
        return "frame"
    request = state.video_request
    if (
        frame is not None
        and request is not None
        and frame.frame.presentation_time == request.timeline_time
        and _same_composed_picture(frame.request, request)
        and _same_exact_sample(frame.request, request)
    ):
        return "frame"
    return "seeking"


def _preview_stage_status(
    state: PreviewState | AVPreviewState,
    *,
    provisional_media_verification: bool = False,
    provisional_verification_paused: bool = False,
    retained_picture: str | None = None,
) -> tuple[str, str, str | None]:
    """Project the stage badge as (state key, label source, notice source).

    The state key selects the badge style; the label names the nature of the
    pixels that are really on screen (exact frame, temporary picture, or a
    retained picture of another Program time); the notice is the orthogonal,
    non-blocking provisional-verification statement. The two are composed into
    one text by ``_set_stage_status`` so a notice flip can never replace the
    picture's own nature.
    """

    notice = None
    if provisional_media_verification:
        notice = (
            _PREVIEW_PROVISIONAL_PAUSED_STAGE
            if provisional_verification_paused
            else _PREVIEW_PROVISIONAL_STAGE
        )
    if isinstance(state, PreviewState):
        status_map = {
            PreviewStatus.FRAME: "frame",
            PreviewStatus.LOADING: "loading",
            PreviewStatus.GAP: "gap",
            PreviewStatus.OUTSIDE: "outside",
            PreviewStatus.ERROR: "error",
            PreviewStatus.CLOSED: "closed",
        }
        state_key = status_map[state.status]
        if (
            state_key == "error"
            and state.error is not None
            and _is_pending_admission_code(state.error.code)
        ):
            # A pending-admission wait is a loading stage, not a failure stage.
            state_key = "loading"
        if notice is not None and state_key in ("frame", "loading"):
            return "loading", notice, None
        return state_key, _PREVIEW_STAGE_LABELS[state_key], None

    if state.playback_status is PlaybackStatus.CLOSED:
        state_key = "closed"
    elif (
        state.error is not None
        and _is_pending_admission_code(state.error.code)
    ):
        # The pending-admission wait is a loading stage, not a failure stage:
        # the panel would otherwise badge a normal refresh as an error.
        state_key = "loading"
    elif (
        state.playback_status is PlaybackStatus.ERROR
        or state.visual_status is VisualStatus.ERROR
    ):
        state_key = "error"
    elif (
        state.playback_status is PlaybackStatus.ENDED
        and state.visual_status is VisualStatus.OUTSIDE
    ):
        state_key = "ended"
    else:
        state_key = {
            VisualStatus.FRAME: "frame",
            VisualStatus.LOADING: "loading",
            VisualStatus.GAP: "gap",
            VisualStatus.OUTSIDE: "outside",
            VisualStatus.ERROR: "error",
        }[state.visual_status]
        if (
            state_key == "frame"
            and state.frame is not None
            and not state.frame.exact
        ):
            # A temporary picture is a real Program composition of a borrowed
            # source frame; it is not this target's exact frame.
            state_key = "temporary"
    if retained_picture is not None and state_key in ("frame", "loading"):
        state_key = retained_picture
    if notice is not None and state_key in (
        "frame",
        "loading",
        "seeking",
        "temporary",
    ):
        # Provisional media keeps showing its real frames under an explicit
        # verification notice instead of a "Frame" badge that implies verified
        # evidence. A parked verification is stated instead of the plain
        # running notice. The notice never replaces the picture's own nature:
        # a temporary or retained picture keeps saying what it is.
        if state_key == "frame":
            # The frame badge is invisible by design, so the notice is the only
            # thing the user may read there, exactly as before.
            return "loading", notice, None
        return state_key, _PREVIEW_STAGE_LABELS[state_key], notice
    return state_key, _PREVIEW_STAGE_LABELS[state_key], None


def _is_retryable_av_state(state: AVPreviewState) -> bool:
    return (
        state.playback_status is PlaybackStatus.ERROR
        and state.device_state is not AudioDeviceRunState.ERROR
    )


def _diagnostics_projection(state: PreviewState) -> str:
    return (
        f"transport={'playing' if state.is_playing else 'paused'}"
        f" | visual={state.status.value}"
        f" | timeline_time={format_milliseconds_time(state.playhead)}"
    )


def _av_diagnostics_projection(state: AVPreviewState) -> str:
    source = _decode_source_projection(state)
    if state.error is not None:
        base = (
            f"failure={state.error.kind.value}/{state.error.code}"
            f" | timeline_time={format_milliseconds_time(state.position)}"
        )
    else:
        base = (
            f"transport={state.playback_status.value}"
            f" | visual={state.visual_status.value}"
            f" | timeline_time={format_milliseconds_time(state.position)}"
        )
    return base if not source else base + " | " + source


def _duration_frame_count(duration: Time, edit_rate: FrameRate) -> int:
    position = duration.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    return max(0, position.numerator // position.denominator)


def _time_frame_count(time: Time, edit_rate: FrameRate) -> int:
    position = time.to_fraction() * Fraction(
        edit_rate.numerator,
        edit_rate.denominator,
    )
    return max(0, position.numerator // position.denominator)


def _format_transport_time(
    playhead: Time,
    duration: Time,
    edit_rate: FrameRate | None,
) -> str:
    """Render the Program position/duration as ``HH:MM:SS:FF`` labels.

    The frame field is owned by the current Sequence edit rate, so a different
    rate (or a future drop-frame mode) changes the label instead of being
    formatted as if it were ``30/1`` (``PM-REQ-051``/``058``). Without a
    configured rate the readout stays an explicit placeholder rather than
    inventing a frame grid.
    """

    if edit_rate is None:
        return "--:--:--:-- / --:--:--:--"
    return (
        f"{_format_timecode(playhead, edit_rate)}"
        f" / {_format_timecode(duration, edit_rate)}"
    )


def _format_record_range(in_time: Time | None, out_time: Time | None) -> str:
    if in_time is None and out_time is None:
        return QCoreApplication.translate(
            _PREVIEW_CONTEXT, "No record range"
        )
    in_text = (
        "--:--.--" if in_time is None else format_milliseconds_time(in_time)
    )
    out_text = (
        "--:--.--" if out_time is None else format_milliseconds_time(out_time)
    )
    if in_time is not None and out_time is not None:
        duration = out_time - in_time
        return QCoreApplication.translate(
            _PREVIEW_CONTEXT, "Record In {0}  Out {1}  Duration {2}"
        ).format(in_text, out_text, format_milliseconds_time(duration))
    return QCoreApplication.translate(
        _PREVIEW_CONTEXT, "Record In {0}  Out {1}"
    ).format(in_text, out_text)


__all__ = ["ReferencePreviewPanel"]
