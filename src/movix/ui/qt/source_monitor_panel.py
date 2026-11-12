"""Source Monitor Qt presentation panel component.

Final production consumer: movix.ui.qt.WorkspaceWindow tab transport and upper splitter.
Next wiring gate: WorkspaceWindow composition and upper splitter layout integration.
Deletion condition: Only deleted or replaced if the Source Monitor architecture
and panel presentation is superseded by an accepted ADR/Contract.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any

try:
    from PySide6.QtCore import (
        QCoreApplication,
        QEvent,
        QObject,
        QSignalBlocker,
        QSize,
        QT_TRANSLATE_NOOP,
        Qt,
        Signal,
        Slot,
    )
    from PySide6.QtGui import QImage, QPixmap
    from PySide6.QtWidgets import (
        QComboBox,
        QFrame,
        QGridLayout,
        QHBoxLayout,
        QLayout,
        QLabel,
        QPushButton,
        QSlider,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app.source_playback import SourcePlaybackCoordinator
from movix.app.source_range import SourceRange
from movix.core import FrameRate, Time
from movix.ui._timecode import _format_timecode

from ._media_panel_grid import _ElidedTextLabel
from ._source_audio_selection import SourceAudioSelectionControl
from ._source_control_strip import _SourceControlStrip
from ._workspace_icons import _WorkspaceIcon, workspace_icon
from .source_monitor_adapter import (
    BLOCKED_MEDIA_STATUSES,
    SourceMediaStatus,
    SourceMonitorAdapter,
    SourceMonitorProjection,
    SourcePatchProjection,
    SourceTransportFailure,
)


_CONTEXT = "SourceMonitorPanel"


def _format_time(time: Time) -> str:
    """Format exact source presentation time as HH:MM:SS.mmm."""
    value = time.to_fraction()
    sign = "-" if value < 0 else ""
    value = abs(value)
    scaled = value * 1000
    milliseconds, remainder = divmod(scaled.numerator, scaled.denominator)
    if remainder * 2 >= scaled.denominator:
        milliseconds += 1
    hours, remainder_ms = divmod(milliseconds, 3_600_000)
    minutes, remainder_ms = divmod(remainder_ms, 60_000)
    seconds, milliseconds = divmod(remainder_ms, 1000)
    hour_prefix = f"{hours:02d}:" if hours else ""
    return f"{sign}{hour_prefix}{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


class SourceMonitorPanel(QWidget):
    """Qt presentation widget for Source Monitor.

    Enforces PM-REQ-001 - PM-REQ-004, PM-REQ-039 - PM-REQ-046:
    - Empty state when no media is loaded.
    - Media status badge with stable projections for match, unverified, offline,
      changed, unbound, unsupported, binding mismatch, and decode failure.
    - Video stage surface with placeholders for audio-only, source end, and errors.
    - Media name, presentation timecode readouts and In/Out range duration display,
      including where the current source position sits relative to the range.
    - The Program record time a controlled Source -> Timeline transfer consumes.
    - Transport buttons: Play, Pause, Stop (Go to Source Start), Previous Frame,
      Next Frame, Mark In, Mark Out, Clear In, Clear Out, Clear Range.
    - Frame-step buttons are strictly disabled for audio-only media and for a
      source with no presentable frames, each with a clear reason.
    - Play button is strictly disabled for blocked media states (offline, changed, etc.).
    - A visible Retry entry for failed media/decode states only.
    - Scrub slider for continuous silent scrubbing (the In/Out range itself is
      reported by the range readout, not painted on the slider).
    - Discrete seek via slider key steps or direct jumps.
    - Uses existing Qt i18n without second translator owners.
    - Adheres to repository Theme boundary; no inline setStyleSheet.
    - Stable objectNames and accessibleNames without leaking internal IDs or session pointers.
    """

    play_requested = Signal()
    pause_requested = Signal()
    stop_requested = Signal()
    seek_requested = Signal(object)
    scrub_started = Signal()
    scrub_updated = Signal(object)
    scrub_released = Signal()
    step_next_requested = Signal()
    step_prev_requested = Signal()
    mark_in_requested = Signal()
    mark_out_requested = Signal()
    clear_in_requested = Signal()
    clear_out_requested = Signal()
    clear_range_requested = Signal()
    append_requested = Signal()
    insert_requested = Signal()
    overwrite_requested = Signal()
    retry_requested = Signal()
    patch_toggled = Signal(str, bool)
    patch_target_changed = Signal(str, str)
    patch_stream_changed = Signal(str, str)
    track_target_toggled = Signal(str, str)

    _SLIDER_STEPS = 10_000

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("movix-source-monitor")
        self.setAccessibleName(self.tr("Source Monitor"))

        self._current_projection: SourceMonitorProjection | None = None
        self._current_frame: Any | None = None
        self._is_scrubbing = False
        self._record_time: Time | None = None
        self._program_edit_rate: FrameRate | None = None
        self._adapter: SourceMonitorAdapter | None = None
        self._target_buttons: dict[str, QPushButton] = {}
        self._target_option_signature: tuple[object, ...] = ()

        self._setup_ui()
        self.display_projection(self._create_empty_projection())

    @property
    def current_projection(self) -> SourceMonitorProjection | None:
        return self._current_projection

    @property
    def current_frame(self) -> Any | None:
        return self._current_frame

    def set_record_time(self, at: Time | None) -> None:
        """Show the Program record time a controlled transfer would consume.

        The value is owned by the Program transport; this panel only presents
        the accepted position that the composition root already routed, so it
        never becomes a second position truth and never changes Project,
        history or the Source session range.
        """

        if at is not None and not isinstance(at, Time):
            raise TypeError("at must be a Time instance or None")
        if self._record_time == at:
            return
        self._record_time = at
        self._render_record_time()

    def set_program_edit_rate(self, edit_rate: FrameRate | None) -> None:
        """Configure the rate the Program record time is labelled with.

        A Program position is a Sequence time, so its professional readout is
        ``HH:MM:SS:FF`` at the *current* Sequence edit rate (``PM-REQ-051``/
        ``058``). Without a configured rate the record readout stays hidden
        instead of borrowing the source presentation format or assuming 30/1.
        """

        if edit_rate is not None and not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate or None")
        if self._program_edit_rate == edit_rate:
            return
        self._program_edit_rate = edit_rate
        self._render_record_time()

    def _render_record_time(self) -> None:
        projection = self._current_projection
        if (
            self._record_time is None
            or self._program_edit_rate is None
            or projection is None
            or projection.is_empty
        ):
            self._record_time_label.setVisible(False)
            return
        text = self.tr("Record at {0}").format(
            _format_timecode(self._record_time, self._program_edit_rate)
        )
        if self._record_time_label.text() != text:
            self._record_time_label.setText(text)
        self._record_time_label.setVisible(True)

    def _setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(6, 6, 6, 6)
        root_layout.setSpacing(4)

        # 1. Header row: Media name, Media Badge, Range display, Feedback Hint
        header_layout = QGridLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)

        self._media_name_label = _ElidedTextLabel(self)
        self._media_name_label.setObjectName("movix-source-media-name")
        self._media_name_label.setAccessibleName(self.tr("Source media name"))
        self._media_name_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._media_name_label.setFullText(
            self.tr("No media loaded in Source Monitor")
        )
        header_layout.addWidget(self._media_name_label, 0, 0)

        self._media_badge = QLabel(self)
        self._media_badge.setObjectName("movix-source-media-badge")
        self._media_badge.setAccessibleName(self.tr("Media status"))
        header_layout.addWidget(self._media_badge, 0, 1)

        self._range_label = QLabel(self)
        self._range_label.setObjectName("movix-source-range-display")
        self._range_label.setAccessibleName(self.tr("Source range duration and bounds"))
        self._range_label.setWordWrap(True)
        self._range_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        header_layout.addWidget(self._range_label, 0, 2)
        header_layout.setColumnStretch(2, 1)

        # A visible recovery entry for a failed source media/decode state. It is
        # hidden for healthy media so it never suggests a problem that is not
        # there; the chosen recovery (re-observe, then decode again) stays with
        # the Source runtime owner.
        self._retry_button = QPushButton(self)
        self._retry_button.setObjectName("movix-source-retry")
        self._retry_button.setAccessibleName(self.tr("Retry source media"))
        self._retry_button.setToolTip(self.tr("Retry source media"))
        self._retry_button.setFixedWidth(32)
        self._configure_source_icon_button(
            self._retry_button, _WorkspaceIcon.RETRY
        )
        self._retry_button.clicked.connect(self.retry_requested)
        self._retry_button.setVisible(False)
        header_layout.addWidget(self._retry_button, 0, 3)

        self._hint_label = QLabel(self)
        self._hint_label.setObjectName("movix-source-hint")
        self._hint_label.setAccessibleName(self.tr("Hint"))
        self._hint_label.setWordWrap(True)
        self._hint_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._hint_label.setVisible(False)
        header_layout.addWidget(self._hint_label, 1, 0, 1, 4)

        self._audio_hint_label = QLabel(self)
        self._audio_hint_label.setObjectName("movix-source-audio-hint")
        self._audio_hint_label.setWordWrap(True)
        self._audio_hint_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._audio_hint_label.setVisible(False)
        header_layout.addWidget(self._audio_hint_label, 2, 0, 1, 4)

        # The Program record time a controlled Source -> Timeline transfer
        # consumes (PM-REQ-050). It is a readout of the Program owner's
        # accepted position, never a second transport truth: the composition
        # root pushes it from the same accepted observation that advances the
        # Timeline playhead, and no Source action changes it.
        self._record_time_label = QLabel(self)
        self._record_time_label.setObjectName("movix-source-record-time")
        self._record_time_label.setAccessibleName(
            self.tr("Program record time")
        )
        self._record_time_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._record_time_label.setVisible(False)
        header_layout.addWidget(self._record_time_label, 3, 0, 1, 4)

        root_layout.addLayout(header_layout)

        # 2. Central stage area
        self._stage = QFrame(self)
        self._stage.setObjectName("movix-source-stage")
        self._stage.setAccessibleName(self.tr("Source monitor stage"))
        self._stage.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        # Reserve transport space when the Workspace shrinks vertically.
        self._stage.setMinimumSize(240, 48)

        stage_layout = QVBoxLayout(self._stage)
        stage_layout.setContentsMargins(4, 4, 4, 4)

        self._video_label = QLabel(self._stage)
        self._video_label.setObjectName("movix-source-video-surface")
        self._video_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # The fitted frame must never dictate the layout minimum: a stale
        # pixmap left over from a larger stage would over-constrain the panel
        # and push the scrub row on top of the frame.
        self._video_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored
        )
        self._video_label.setMinimumSize(0, 0)
        self._video_label.installEventFilter(self)
        stage_layout.addWidget(self._video_label)

        self._stage_info_label = QLabel(self._stage)
        self._stage_info_label.setObjectName("movix-source-stage-info")
        self._stage_info_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._stage_info_label.setWordWrap(True)
        stage_layout.addWidget(self._stage_info_label)

        self._empty_label = QLabel(self._stage)
        self._empty_label.setObjectName("movix-source-empty-state")
        self._empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_label.setText(self.tr("No media loaded in Source Monitor"))
        stage_layout.addWidget(self._empty_label)

        root_layout.addWidget(self._stage, stretch=1)

        # 3. Scrub and timecode row
        scrub_layout = QHBoxLayout()
        scrub_layout.setContentsMargins(0, 0, 0, 0)
        scrub_layout.setSpacing(6)

        self._timecode_label = QLabel(self)
        self._timecode_label.setObjectName("movix-source-timecode")
        self._timecode_label.setAccessibleName(self.tr("Source presentation timecode"))
        self._timecode_label.setMinimumWidth(160)
        scrub_layout.addWidget(self._timecode_label)

        self._scrub_slider = QSlider(Qt.Orientation.Horizontal, self)
        self._scrub_slider.setObjectName("movix-source-scrub-bar")
        self._scrub_slider.setAccessibleName(self.tr("Source scrub bar"))
        self._scrub_slider.setRange(0, self._SLIDER_STEPS)
        self._scrub_slider.sliderPressed.connect(self._on_slider_pressed)
        self._scrub_slider.valueChanged.connect(self._on_slider_value_changed)
        self._scrub_slider.sliderReleased.connect(self._on_slider_released)
        scrub_layout.addWidget(self._scrub_slider, stretch=1)

        root_layout.addLayout(scrub_layout)

        # 4. Common actions stay outside any scroll viewport.
        self._transport = QWidget(self)
        self._transport.setObjectName("movix-source-transport")
        transport_layout = QGridLayout(self._transport)
        self._transport_layout = transport_layout
        self._transport_compact: bool | None = None
        transport_layout.setContentsMargins(0, 0, 0, 0)
        transport_layout.setSpacing(4)
        transport_layout.setSizeConstraint(
            QLayout.SizeConstraint.SetMinimumSize
        )

        # Range mark buttons
        self._mark_in_button = QPushButton(self)
        self._mark_in_button.setObjectName("movix-source-mark-in")
        self._mark_in_button.setAccessibleName(self.tr("Mark In"))
        self._mark_in_button.setToolTip(self.tr("Mark In"))
        self._mark_in_button.setFixedWidth(32)
        self._configure_source_icon_button(
            self._mark_in_button, _WorkspaceIcon.MARK_IN
        )
        self._mark_in_button.clicked.connect(self.mark_in_requested)
        transport_layout.addWidget(self._mark_in_button, 0, 0)

        self._mark_out_button = QPushButton(self)
        self._mark_out_button.setObjectName("movix-source-mark-out")
        self._mark_out_button.setAccessibleName(self.tr("Mark Out"))
        self._mark_out_button.setToolTip(self.tr("Mark Out"))
        self._mark_out_button.setFixedWidth(32)
        self._configure_source_icon_button(
            self._mark_out_button, _WorkspaceIcon.MARK_OUT
        )
        self._mark_out_button.clicked.connect(self.mark_out_requested)
        transport_layout.addWidget(self._mark_out_button, 0, 1)

        self._clear_in_button = QPushButton(self)
        self._clear_in_button.setObjectName("movix-source-clear-in")
        self._clear_in_button.setAccessibleName(self.tr("Clear In point"))
        self._clear_in_button.setToolTip(self.tr("Clear In point"))
        self._clear_in_button.setFixedWidth(32)
        self._configure_source_icon_button(
            self._clear_in_button, _WorkspaceIcon.CLEAR_IN
        )
        self._clear_in_button.clicked.connect(self.clear_in_requested)
        transport_layout.addWidget(self._clear_in_button, 0, 2)

        self._clear_out_button = QPushButton(self)
        self._clear_out_button.setObjectName("movix-source-clear-out")
        self._clear_out_button.setAccessibleName(self.tr("Clear Out point"))
        self._clear_out_button.setToolTip(self.tr("Clear Out point"))
        self._clear_out_button.setFixedWidth(32)
        self._configure_source_icon_button(
            self._clear_out_button, _WorkspaceIcon.CLEAR_OUT
        )
        self._clear_out_button.clicked.connect(self.clear_out_requested)
        transport_layout.addWidget(self._clear_out_button, 0, 3)

        self._clear_range_button = QPushButton(self.tr("Clear Range"), self)
        self._clear_range_button.setObjectName("movix-source-clear-range")
        self._clear_range_button.setAccessibleName(self.tr("Clear In and Out range"))
        self._clear_range_button.setToolTip(self.tr("Clear In and Out range"))
        self._clear_range_button.clicked.connect(self.clear_range_requested)
        transport_layout.addWidget(self._clear_range_button, 0, 4)

        self._append_button = QPushButton(self.tr("Append"), self)
        self._append_button.setObjectName("movix-source-append")
        self._append_button.setAccessibleName(self.tr("Append to Timeline"))
        self._append_button.setToolTip(self.tr("Append to Timeline"))
        self._append_button.clicked.connect(self.append_requested)
        self._append_button.setEnabled(False)
        transport_layout.addWidget(self._append_button, 1, 0, 1, 2)
        self._append_pending = False
        self._append_ready = False

        self._insert_button = QPushButton(self.tr("Insert"), self)
        self._insert_button.setObjectName("movix-source-insert")
        self._insert_button.setAccessibleName(self.tr("Insert into Timeline"))
        self._insert_button.setToolTip(self.tr("Insert into Timeline"))
        self._insert_button.clicked.connect(self.insert_requested)
        self._insert_button.setEnabled(False)
        transport_layout.addWidget(self._insert_button, 1, 2)
        self._insert_pending = False
        self._insert_ready = False

        self._overwrite_button = QPushButton(self.tr("Overwrite"), self)
        self._overwrite_button.setObjectName("movix-source-overwrite")
        self._overwrite_button.setAccessibleName(self.tr("Overwrite into Timeline"))
        self._overwrite_button.setToolTip(self.tr("Overwrite into Timeline"))
        self._overwrite_button.clicked.connect(self.overwrite_requested)
        self._overwrite_button.setEnabled(False)
        transport_layout.addWidget(self._overwrite_button, 1, 3)
        self._overwrite_pending = False
        self._overwrite_ready = False


        # Frame step and play buttons
        self._prev_frame_button = QPushButton(self)
        self._prev_frame_button.setObjectName("movix-source-prev-frame")
        self._prev_frame_button.setAccessibleName(self.tr("Previous presentation frame"))
        self._prev_frame_button.setToolTip(self.tr("Previous presentation frame"))
        self._prev_frame_button.setFixedWidth(36)
        self._configure_source_icon_button(
            self._prev_frame_button, _WorkspaceIcon.PREV_FRAME
        )
        self._prev_frame_button.clicked.connect(self.step_prev_requested)
        transport_layout.addWidget(self._prev_frame_button, 2, 0)

        self._play_button = QPushButton(self)
        self._play_button.setObjectName("movix-source-play")
        self._play_button.setAccessibleName(self.tr("Play source media"))
        self._play_button.setToolTip(self.tr("Play source media"))
        self._play_button.setFixedWidth(36)
        self._configure_source_icon_button(
            self._play_button, _WorkspaceIcon.PLAY
        )
        self._play_button.clicked.connect(self.play_requested)
        transport_layout.addWidget(self._play_button, 2, 1)

        self._pause_button = QPushButton(self)
        self._pause_button.setObjectName("movix-source-pause")
        self._pause_button.setAccessibleName(self.tr("Pause source media"))
        self._pause_button.setToolTip(self.tr("Pause source media"))
        self._pause_button.setFixedWidth(36)
        self._configure_source_icon_button(
            self._pause_button, _WorkspaceIcon.PAUSE
        )
        self._pause_button.clicked.connect(self.pause_requested)
        transport_layout.addWidget(self._pause_button, 2, 2)

        self._stop_button = QPushButton(self)
        self._stop_button.setObjectName("movix-source-stop")
        self._stop_button.setAccessibleName(
            self.tr("Stop and go to source start")
        )
        self._stop_button.setToolTip(self.tr("Stop and go to source start"))
        self._stop_button.setFixedWidth(36)
        self._configure_source_icon_button(
            self._stop_button, _WorkspaceIcon.STOP
        )
        self._stop_button.clicked.connect(self.stop_requested)
        transport_layout.addWidget(self._stop_button, 2, 3)

        self._next_frame_button = QPushButton(self)
        self._next_frame_button.setObjectName("movix-source-next-frame")
        self._next_frame_button.setAccessibleName(self.tr("Next presentation frame"))
        self._next_frame_button.setToolTip(self.tr("Next presentation frame"))
        self._next_frame_button.setFixedWidth(36)
        self._configure_source_icon_button(
            self._next_frame_button, _WorkspaceIcon.NEXT_FRAME
        )
        self._next_frame_button.clicked.connect(self.step_next_requested)
        transport_layout.addWidget(self._next_frame_button, 2, 4)

        root_layout.addWidget(self._transport)

        # 5. Track target toggles (Timeline-local command destinations)
        self._target_row = QWidget(self)
        self._target_row.setObjectName("movix-source-track-target-row")
        self._target_row.setAccessibleName(self.tr("Track targets"))
        self._target_row_layout = QHBoxLayout(self._target_row)
        self._target_row_layout.setContentsMargins(0, 0, 0, 0)
        self._target_row_layout.setSpacing(4)
        self._target_row_layout.addStretch(1)
        self._target_strip = _SourceControlStrip(self._target_row, self)
        self._target_strip.setObjectName("movix-source-track-target-list")
        root_layout.addWidget(self._target_strip)

        # 6. Source patch mapping (component -> target track)
        self._patch_controls = QWidget(self)
        self._patch_controls.setObjectName("movix-source-patch-controls")
        patch_layout = QGridLayout(self._patch_controls)
        self._patch_layout = patch_layout
        self._patch_compact: bool | None = None
        patch_layout.setContentsMargins(0, 0, 0, 0)
        patch_layout.setSpacing(6)
        patch_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

        self._video_patch_button = QPushButton(self)
        self._video_patch_button.setObjectName("movix-source-patch-video-toggle")
        self._video_patch_button.setAccessibleName(self.tr("Video source patch"))
        self._video_patch_button.setToolTip(self.tr("Video source patch"))
        self._video_patch_button.setCheckable(True)
        self._video_patch_button.setFixedWidth(32)
        self._configure_source_icon_button(
            self._video_patch_button, _WorkspaceIcon.MEDIA_VIDEO
        )
        self._video_patch_button.toggled.connect(
            lambda checked: self.patch_toggled.emit("video", checked)
        )
        patch_layout.addWidget(self._video_patch_button, 0, 0)

        self._video_stream_combo = QComboBox(self)
        self._video_stream_combo.setObjectName("movix-source-patch-video-stream")
        self._video_stream_combo.setAccessibleName(self.tr("Video source stream"))
        self._video_stream_combo.setMinimumWidth(80)
        self._video_stream_combo.setVisible(False)
        self._video_stream_combo.currentIndexChanged.connect(
            lambda index: self._on_stream_combo_changed("video", index)
        )
        patch_layout.addWidget(self._video_stream_combo, 0, 1)

        self._video_target_combo = QComboBox(self)
        self._video_target_combo.setObjectName("movix-source-patch-video-target")
        self._video_target_combo.setAccessibleName(self.tr("Video patch target track"))
        self._video_target_combo.setMinimumWidth(96)
        self._video_target_combo.currentIndexChanged.connect(
            lambda index: self._on_target_combo_changed("video", index)
        )
        patch_layout.addWidget(self._video_target_combo, 0, 2)

        self._audio_patch_button = QPushButton(self)
        self._audio_patch_button.setObjectName("movix-source-patch-audio-toggle")
        self._audio_patch_button.setAccessibleName(self.tr("Audio source patch"))
        self._audio_patch_button.setToolTip(self.tr("Audio source patch"))
        self._audio_patch_button.setCheckable(True)
        self._audio_patch_button.setFixedWidth(32)
        self._configure_source_icon_button(
            self._audio_patch_button, _WorkspaceIcon.MEDIA_AUDIO
        )
        self._audio_patch_button.toggled.connect(
            lambda checked: self.patch_toggled.emit("audio", checked)
        )
        patch_layout.addWidget(self._audio_patch_button, 1, 0)

        self._audio_selection_control = SourceAudioSelectionControl(self)
        self._audio_selection_control.setObjectName("movix-source-audio-selection")
        patch_layout.addWidget(self._audio_selection_control, 2, 0, 1, 3)

        self._audio_target_combo = QComboBox(self)
        self._audio_target_combo.setObjectName("movix-source-patch-audio-target")
        self._audio_target_combo.setAccessibleName(self.tr("Audio patch target track"))
        self._audio_target_combo.setMinimumWidth(96)
        self._audio_target_combo.currentIndexChanged.connect(
            lambda index: self._on_target_combo_changed("audio", index)
        )
        patch_layout.addWidget(self._audio_target_combo, 1, 1, 1, 2)

        self._patch_hint_label = QLabel(self)
        self._patch_hint_label.setObjectName("movix-source-patch-hint")
        self._patch_hint_label.setAccessibleName(self.tr("Source patch feedback"))
        self._patch_hint_label.setWordWrap(True)
        self._patch_hint_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._patch_hint_label.setVisible(False)
        patch_layout.addWidget(self._patch_hint_label, 3, 0, 1, 3)

        root_layout.addWidget(self._patch_controls)
        self._transport.installEventFilter(self)
        self._patch_controls.installEventFilter(self)
        self._layout_actions()
        self._layout_patch_controls()

    def _configure_source_icon_button(
        self,
        button: QPushButton,
        icon_kind: _WorkspaceIcon,
    ) -> None:
        """Project one shared linear workspace glyph onto a button."""

        button.setText("")
        button.setIcon(workspace_icon(icon_kind, self.palette(), icon_size=18))
        button.setIconSize(QSize(18, 18))

    @staticmethod
    def _control_minimum_width(widget: QWidget) -> int:
        return max(
            widget.minimumWidth(),
            min(widget.maximumWidth(), widget.minimumSizeHint().width()),
        )

    def _layout_actions(self) -> None:
        range_buttons = (
            self._mark_in_button, self._mark_out_button,
            self._clear_in_button, self._clear_out_button,
            self._clear_range_button,
        )
        placement_buttons = (
            self._append_button, self._insert_button, self._overwrite_button,
        )
        play_buttons = (
            self._prev_frame_button, self._play_button,
            self._pause_button, self._stop_button, self._next_frame_button,
        )
        buttons = (*range_buttons, *placement_buttons, *play_buttons)
        layout = self._transport_layout
        required = sum(self._control_minimum_width(b) for b in buttons)
        required += len(buttons) * layout.spacing()
        compact = self._transport.width() < required
        if compact == self._transport_compact:
            return
        self._transport_compact = compact
        for button in buttons:
            layout.removeWidget(button)
        for column in range(12):
            layout.setColumnStretch(column, 0)
        if compact:
            # Three narrow rows keep every control reachable at the documented
            # Source pane minimum width instead of clipping a single long row.
            for column, button in enumerate(range_buttons):
                layout.addWidget(button, 0, column)
            for column, button in enumerate(play_buttons):
                layout.addWidget(button, 1, column)
            layout.setColumnStretch(5, 1)
            layout.addWidget(self._append_button, 2, 0, 1, 1)
            layout.addWidget(self._insert_button, 2, 1, 1, 1)
            layout.addWidget(self._overwrite_button, 2, 2, 1, 2)
            order = (*range_buttons, *play_buttons, *placement_buttons)
        else:
            order = buttons
            grouped_buttons = (*range_buttons, *placement_buttons)
            for column, button in enumerate(grouped_buttons):
                layout.addWidget(button, 0, column)
            layout.setColumnStretch(8, 1)
            for column, button in enumerate(play_buttons, start=9):
                layout.addWidget(button, 0, column)
        for first, second in zip(order, order[1:]):
            QWidget.setTabOrder(first, second)

    def _layout_patch_controls(self) -> None:
        controls = (
            self._video_patch_button, self._video_stream_combo,
            self._video_target_combo, self._audio_patch_button,
            self._audio_target_combo,
        )
        layout = self._patch_layout
        required = sum(
            self._control_minimum_width(widget)
            for widget in controls if not widget.isHidden()
        ) + 4 * layout.spacing()
        compact = self._patch_controls.width() < required
        if compact == self._patch_compact:
            return
        self._patch_compact = compact
        for widget in (
            *controls, self._audio_selection_control, self._patch_hint_label,
        ):
            layout.removeWidget(widget)
        if compact:
            for column, widget in enumerate(controls[:3]):
                layout.addWidget(widget, 0, column)
            layout.addWidget(self._audio_patch_button, 1, 0)
            layout.addWidget(self._audio_target_combo, 1, 1, 1, 2)
            columns = 3
            audio_row = 2
        else:
            for column, widget in enumerate(controls):
                layout.addWidget(widget, 0, column)
            columns = 5
            audio_row = 1
        layout.addWidget(
            self._audio_selection_control, audio_row, 0, 1, columns
        )
        layout.addWidget(self._patch_hint_label, audio_row + 1, 0, 1, columns)

    def attach_adapter(self, adapter: SourceMonitorAdapter) -> None:
        """Bind this panel to an adapter, synchronizing signals and projections."""
        if self._adapter is not None:
            self.detach_adapter()

        self._adapter = adapter
        self.play_requested.connect(adapter.play)
        self.pause_requested.connect(adapter.pause)
        self.seek_requested.connect(adapter.seek)
        self.scrub_started.connect(adapter.start_scrub)
        self.scrub_updated.connect(adapter.update_scrub)
        self.scrub_released.connect(adapter.release_scrub)
        self.step_next_requested.connect(adapter.step_next)
        self.step_prev_requested.connect(adapter.step_previous)
        self.mark_in_requested.connect(adapter.mark_in)
        self.mark_out_requested.connect(adapter.mark_out)
        self.clear_in_requested.connect(adapter.clear_in)
        self.clear_out_requested.connect(adapter.clear_out)
        self.clear_range_requested.connect(adapter.clear_range)
        self.stop_requested.connect(adapter.stop)
        self.retry_requested.connect(adapter.retry)
        self.patch_toggled.connect(adapter.set_source_patch)
        self.patch_target_changed.connect(adapter.set_patch_target)
        self.patch_stream_changed.connect(adapter.set_patch_stream)
        self.track_target_toggled.connect(adapter.toggle_track_target)
        self._audio_selection_control.viewed_stream_changed.connect(
            adapter.set_viewed_audio_stream
        )
        self._audio_selection_control.selection_toggled.connect(
            adapter.set_audio_stream_selected
        )

        adapter.projection_changed.connect(self.display_projection)
        adapter.frame_ready.connect(self.set_frame)
        self.display_projection(adapter.projection)

    def detach_adapter(self) -> None:
        """Disconnect this panel from its attached adapter."""
        if self._adapter is None:
            return

        adapter = self._adapter
        self._adapter = None

        try:
            self.play_requested.disconnect(adapter.play)
            self.pause_requested.disconnect(adapter.pause)
            self.seek_requested.disconnect(adapter.seek)
            self.scrub_started.disconnect(adapter.start_scrub)
            self.scrub_updated.disconnect(adapter.update_scrub)
            self.scrub_released.disconnect(adapter.release_scrub)
            self.step_next_requested.disconnect(adapter.step_next)
            self.step_prev_requested.disconnect(adapter.step_previous)
            self.mark_in_requested.disconnect(adapter.mark_in)
            self.mark_out_requested.disconnect(adapter.mark_out)
            self.clear_in_requested.disconnect(adapter.clear_in)
            self.clear_out_requested.disconnect(adapter.clear_out)
            self.clear_range_requested.disconnect(adapter.clear_range)
            self.stop_requested.disconnect(adapter.stop)
            self.retry_requested.disconnect(adapter.retry)
            self.patch_toggled.disconnect(adapter.set_source_patch)
            self.patch_target_changed.disconnect(adapter.set_patch_target)
            self.patch_stream_changed.disconnect(adapter.set_patch_stream)
            self.track_target_toggled.disconnect(adapter.toggle_track_target)
            self._audio_selection_control.viewed_stream_changed.disconnect(
                adapter.set_viewed_audio_stream
            )
            self._audio_selection_control.selection_toggled.disconnect(
                adapter.set_audio_stream_selected
            )

            adapter.projection_changed.disconnect(self.display_projection)
            adapter.frame_ready.disconnect(self.set_frame)
        except Exception:
            pass

    @Slot(object)
    def display_projection(self, projection: SourceMonitorProjection) -> None:
        """Update visible UI state from an immutable SourceMonitorProjection."""
        if not isinstance(projection, SourceMonitorProjection):
            raise TypeError("projection must be a SourceMonitorProjection")

        self._current_projection = projection

        if projection.is_empty:
            self._display_empty_state()
            return

        self._empty_label.setVisible(False)
        self._scrub_slider.setEnabled(True)

        self._media_name_label.setFullText(
            projection.asset_name
            if projection.asset_name
            else self.tr("Untitled media")
        )

        # Media status badge
        self._update_media_badge(projection.media_status)
        self._retry_button.setVisible(
            projection.media_status in BLOCKED_MEDIA_STATUSES
            or projection.transport_failure is not None
        )
        self._retry_button.setToolTip(
            self.tr("Retry source media")
            if projection.transport_failure is None
            else "{0}\n{1}".format(
                self.tr("Retry source media"),
                projection.transport_failure.code,
            )
        )

        # Audio-only and frame-stepping restrictions. ``can_step`` is the
        # coordinator's own verdict (a video Stream with resolved presentation
        # frames), so a source without presentable frames disables the same two
        # controls instead of offering a step that would be refused.
        if projection.is_audio_only:
            self._audio_hint_label.setText(
                self.tr("Audio-only media; frame stepping is disabled.")
            )
            self._audio_hint_label.setVisible(True)
            self._prev_frame_button.setEnabled(False)
            self._next_frame_button.setEnabled(False)
            self._prev_frame_button.setToolTip(
                self.tr("Frame stepping unavailable for audio-only media")
            )
            self._next_frame_button.setToolTip(
                self.tr("Frame stepping unavailable for audio-only media")
            )
        else:
            self._audio_hint_label.setVisible(False)
            self._prev_frame_button.setEnabled(projection.can_step)
            self._next_frame_button.setEnabled(projection.can_step)
            if projection.can_step:
                previous_tip = self.tr("Previous presentation frame")
                next_tip = self.tr("Next presentation frame")
            else:
                no_frames = self.tr(
                    "This source has no presentable frames to step through"
                )
                previous_tip = no_frames
                next_tip = no_frames
            self._prev_frame_button.setToolTip(previous_tip)
            self._next_frame_button.setToolTip(next_tip)

        # Status feedback / Range rejection hint plus the persistent
        # restricted-source color warning.
        warning_parts: list[str] = []
        if projection.color_warning is not None:
            warning_parts.append(self._color_warning_text(projection.color_warning))
        if projection.transport_failure is not None:
            warning_parts.append(
                self._transport_failure_text(projection.transport_failure)
            )
        if projection.status_hint:
            warning_parts.append(self._translate_hint(projection.status_hint))
        if warning_parts:
            self._hint_label.setText("\n".join(warning_parts))
            self._hint_label.setVisible(True)
        else:
            self._hint_label.setVisible(False)

        # Transport buttons: Play is disabled if playing, empty, blocked by the
        # media facts or stopped by a typed transport failure that must be
        # retried explicitly (PM-REQ-079). Stop stays available: it only pauses
        # and returns to the source start.
        media_blocked = projection.media_status in BLOCKED_MEDIA_STATUSES
        is_blocked = media_blocked or projection.transport_failure is not None
        self._play_button.setEnabled(
            not projection.is_playing and not is_blocked and not projection.is_empty
        )
        self._pause_button.setEnabled(projection.is_playing)
        self._stop_button.setEnabled(
            not media_blocked and not projection.is_empty
        )
        self._mark_in_button.setEnabled(True)
        self._mark_out_button.setEnabled(True)
        has_active_range = (
            projection.source_range is not None and projection.source_range.is_set
        )
        self._clear_in_button.setEnabled(has_active_range)
        self._clear_out_button.setEnabled(has_active_range)
        self._clear_range_button.setEnabled(has_active_range)

        can_append = bool(
            projection.target_patch is not None
            and projection.target_patch.is_ready
            and projection.media_status not in BLOCKED_MEDIA_STATUSES
            and not projection.is_empty
        )
        self._append_ready = can_append
        self._apply_append_enabled()
        self._insert_ready = can_append
        self._apply_insert_enabled()
        self._overwrite_ready = can_append
        self._apply_overwrite_enabled()

        # Timecode readouts
        tc_text = f"{_format_time(projection.position)} / {_format_time(projection.duration)}"
        self._timecode_label.setText(tc_text)

        # Range In/Out readouts, including where the current source position
        # sits relative to the marked range (PM-REQ-042).
        if has_active_range and projection.source_range is not None:
            rng = projection.source_range
            in_str = _format_time(rng.in_time) if rng.in_time is not None else "--"
            out_str = _format_time(rng.out_time) if rng.out_time is not None else "--"
            dur_str = _format_time(rng.duration) if rng.duration is not None else "--"
            in_lbl = self.tr("In")
            out_lbl = self.tr("Out")
            relation = (
                self.tr("Position in range")
                if rng.contains(projection.position)
                else self.tr("Position outside range")
            )
            bounds = (
                f"{in_lbl}: {in_str}  {out_lbl}: {out_str}  ({dur_str})"
            )
            self._range_label.setText(f"{bounds} · {relation}")
        else:
            self._range_label.setText(self.tr("Range: Unset"))

        # Scrub slider (accounting for non-zero presentation_offset/source_start)
        if not self._is_scrubbing:
            fraction = 0.0
            if projection.duration > Time.zero():
                elapsed = max(Time.zero(), projection.position - projection.source_start)
                dur_frac = projection.duration.to_fraction()
                elapsed_frac = elapsed.to_fraction()
                fraction = float(elapsed_frac / dur_frac)
                fraction = max(0.0, min(1.0, fraction))
            with QSignalBlocker(self._scrub_slider):
                self._scrub_slider.setValue(round(fraction * self._SLIDER_STEPS))

        # Central stage content
        self._update_stage_content(projection)

        # Program record time readout and Source patch / track target section
        self._render_record_time()
        self._update_patch_section(projection.target_patch)

    def _on_target_combo_changed(self, component: str, index: int) -> None:
        combo = (
            self._video_target_combo if component == "video" else self._audio_target_combo
        )
        if index < 0:
            return
        track_id = combo.itemData(index)
        if isinstance(track_id, str) and track_id:
            self.patch_target_changed.emit(component, track_id)

    def _on_stream_combo_changed(self, component: str, index: int) -> None:
        if component != "video":
            return
        combo = self._video_stream_combo
        if index < 0:
            return
        stream_id = combo.itemData(index)
        if isinstance(stream_id, str) and stream_id:
            self.patch_stream_changed.emit(component, stream_id)

    def _update_patch_section(
        self, projection: SourcePatchProjection | None
    ) -> None:
        if projection is None:
            self._target_strip.hide()
            self._target_option_signature = ()
            self._clear_target_row()
            self._populate_target_combo(self._video_target_combo, (), None)
            self._populate_target_combo(self._audio_target_combo, (), None)
            self._populate_stream_combo(self._video_stream_combo, (), None, False)
            self._audio_selection_control.set_streams((), (), None, False)
            with QSignalBlocker(self._video_patch_button):
                self._video_patch_button.setChecked(False)
            with QSignalBlocker(self._audio_patch_button):
                self._audio_patch_button.setChecked(False)
            self._video_patch_button.setEnabled(False)
            self._audio_patch_button.setEnabled(False)
            self._video_target_combo.setEnabled(False)
            self._audio_target_combo.setEnabled(False)
            self._patch_hint_label.setVisible(False)
            return

        self._rebuild_target_row(projection)
        self._target_strip.setVisible(bool(projection.track_options))
        with QSignalBlocker(self._video_patch_button):
            self._video_patch_button.setChecked(projection.video_patch_enabled)
        with QSignalBlocker(self._audio_patch_button):
            self._audio_patch_button.setChecked(projection.audio_patch_enabled)

        video_options = tuple(
            option
            for option in projection.track_options
            if option.kind in ("video", "media")
        )
        audio_options = tuple(
            option
            for option in projection.track_options
            if option.kind in ("audio", "media")
        )
        self._populate_target_combo(
            self._video_target_combo, video_options, projection.video_target_track_id
        )
        self._populate_target_combo(
            self._audio_target_combo, audio_options, projection.audio_target_track_id
        )
        self._populate_stream_combo(
            self._video_stream_combo,
            projection.video_stream_options,
            projection.video_stream_id,
            enabled=projection.video_patch_enabled,
        )
        self._audio_selection_control.set_streams(
            projection.audio_stream_options,
            projection.audio_selected_stream_ids,
            projection.audio_viewed_stream_id,
            projection.audio_patch_enabled,
        )
        self._video_target_combo.setEnabled(projection.video_patch_enabled)
        self._audio_target_combo.setEnabled(projection.audio_patch_enabled)
        self._video_patch_button.setEnabled(bool(video_options))
        self._audio_patch_button.setEnabled(bool(audio_options))

        first_blocker = projection.blockers[0] if projection.blockers else None
        if first_blocker is not None:
            message, recovery = self._translate_patch_blocker(first_blocker)
            text = f"{message} — {recovery}" if recovery else message
            self._patch_hint_label.setText(text)
            self._patch_hint_label.setVisible(True)
        else:
            self._patch_hint_label.setVisible(False)

    def _color_warning_text(self, code: str) -> str:
        """Localize the persistent restricted-source color warning."""

        base = self.tr(
            "Source Monitor restricted view — not a color-admitted Program "
            "output."
        )
        details = {
            "ready": self.tr(
                "Input color is confirmed; this view does not apply Program "
                "scopes or grading."
            ),
            "confirmation_required": self.tr(
                "Input color is not confirmed; Program playback and Export are "
                "blocked."
            ),
            "conflict": self.tr(
                "The source reports conflicting color metadata; Program and "
                "Export are blocked."
            ),
            "unsupported": self.tr(
                "The source is outside the supported SDR BT.709 limited "
                "envelope; Program and Export are blocked."
            ),
            "unknown": self.tr(
                "Fresh source color evidence is unavailable; Program and Export "
                "are blocked."
            ),
            "stale": self.tr(
                "The saved input color decision is stale for this media; "
                "Program and Export are blocked."
            ),
            "binding_mismatch": self.tr(
                "Source color evidence no longer matches the bound stream; "
                "Program and Export are blocked."
            ),
        }
        detail = details.get(code)
        return base if detail is None else f"{base} {detail}"

    def show_blocker(self, blocker: Any) -> None:
        """Display a structured blocker in the patch hint label."""
        self._patch_hint_label.setText(self.blocker_message(blocker))
        self._patch_hint_label.setVisible(True)

    def blocker_message(self, blocker: Any) -> str:
        """Return the localized message and recovery for one structured blocker."""
        message, recovery = self._translate_patch_blocker(blocker)
        return f"{message} — {recovery}" if recovery else message

    def _translate_patch_blocker(self, blocker: Any) -> tuple[str, str]:
        """Map a structured blocker to localized, non-color feedback (TE-REQ-019)."""
        translations = {
            "stale_revision": (
                self.tr("The project changed since this target/patch action started"),
                self.tr("Re-read the current project and try again"),
            ),
            "source_not_ready": (
                self.tr("The source component is not ready for placement"),
                self.tr("Resolve the media observation or relink the asset first"),
            ),
            "component_unavailable": (
                self.tr("The source has no confirmed component of this kind"),
                self.tr("Confirm or reselect the asset streams first"),
            ),
            "stream_ambiguous": (
                self.tr("Several source streams match this component"),
                self.tr("Choose the stream explicitly in the Source Monitor"),
            ),
            "source_range_unavailable": (
                self.tr("No unique common source range for the patched components"),
                self.tr("Set an explicit range in the Source Monitor first"),
            ),
            "patch_disabled": (
                self.tr("No source component is patched for placement"),
                self.tr("Enable the video or audio source patch"),
            ),
            "patch_target_missing": (
                self.tr("The enabled patch has no target track"),
                self.tr("Choose a compatible target track for the patch"),
            ),
            "no_compatible_target": (
                self.tr("There is no compatible target track"),
                self.tr("Create or select a compatible video/audio track"),
            ),
            "target_not_found": (
                self.tr("The patched target track no longer exists"),
                self.tr("Choose an existing compatible target track"),
            ),
            "target_locked": (
                self.tr("The patched target track is locked"),
                self.tr("Unlock the target track or choose another target"),
            ),
            "target_collision": (
                self.tr("The placement would overlap existing content"),
                self.tr("Drop the asset on a blank part of the track"),
            ),
            "drop_target_incompatible": (
                self.tr("The dropped asset has no component for this track type"),
                self.tr("Drop the asset on a compatible video or audio track"),
            ),
            "record_range_not_aligned": (
                self.tr("The record range does not align to the Sequence edit rate"),
                self.tr("Move the record In/Out to a whole frame of the current edit rate"),
            ),
            "record_range_out_of_bounds": (
                self.tr("The derived record In would be earlier than the Sequence start"),
                self.tr("Set a later record Out or a shorter source range"),
            ),
            "record_range_duration_mismatch": (
                self.tr("The source and record ranges have different durations"),
                self.tr("Make both ranges the same length or clear one record In/Out"),
            ),
        }
        return translations.get(blocker.code, (blocker.message, blocker.recovery))

    def _rebuild_target_row(self, projection: SourcePatchProjection) -> None:
        signature = tuple(
            (option.track_id, option.name, option.kind, option.locked, option.ordinal)
            for option in projection.track_options
        )
        if signature != self._target_option_signature:
            self._clear_target_row()
            self._target_option_signature = signature
            for option in projection.track_options:
                button = QPushButton(option.name or option.track_id, self._target_row)
                button.setObjectName(f"movix-source-track-target-{option.track_id}")
                button.setAccessibleName(
                    self.tr("Track target: {name}").format(
                        name=option.name or option.track_id
                    )
                )
                button.setToolTip(
                    self.tr("Track target: {name}").format(
                        name=option.name or option.track_id
                    )
                )
                button.setCheckable(True)
                button.setEnabled(not option.locked)
                button.toggled.connect(
                    lambda checked, kind=option.kind, track_id=option.track_id: (
                        self.track_target_toggled.emit(kind, track_id)
                    )
                )
                self._target_buttons[option.track_id] = button
                self._target_row_layout.insertWidget(
                    self._target_row_layout.count() - 1, button
                )

        for option in projection.track_options:
            button = self._target_buttons.get(option.track_id)
            if button is None:
                continue
            with QSignalBlocker(button):
                button.setChecked(option.is_target)
            button.setEnabled(not option.locked)
            button.setProperty("target", option.is_target)
            button.style().unpolish(button)
            button.style().polish(button)

    def _populate_target_combo(
        self,
        combo: QComboBox,
        options: tuple[Any, ...],
        current_track_id: str | None,
    ) -> None:
        with QSignalBlocker(combo):
            combo.clear()
            if not options:
                combo.addItem(self.tr("No compatible track"), None)
                combo.setCurrentIndex(0)
                return
            combo.addItem(self.tr("Choose target..."), None)
            selected_index = 0
            for option in options:
                label = option.name or option.track_id
                if option.locked:
                    label = self.tr("{name} (locked)").format(name=label)
                combo.addItem(label, option.track_id)
                if option.track_id == current_track_id:
                    selected_index = combo.count() - 1
            combo.setCurrentIndex(selected_index)

    def _populate_stream_combo(
        self,
        combo: QComboBox,
        options: tuple[Any, ...],
        current_stream_id: str | None,
        enabled: bool,
    ) -> None:
        with QSignalBlocker(combo):
            combo.clear()
            if len(options) <= 1:
                combo.setVisible(False)
                return
            combo.setVisible(True)
            combo.setEnabled(enabled)
            combo.addItem(self.tr("Select stream..."), None)
            selected_index = 0
            for option in options:
                label = option.name or option.stream_id
                combo.addItem(label, option.stream_id)
                if option.stream_id == current_stream_id:
                    selected_index = combo.count() - 1
            combo.setCurrentIndex(selected_index)

    def _clear_target_row(self) -> None:
        for button in self._target_buttons.values():
            self._target_row_layout.removeWidget(button)
            button.deleteLater()
        self._target_buttons.clear()

    def _transport_failure_text(
        self, failure: SourceTransportFailure
    ) -> str:
        """Localized user copy of the typed failure that stopped playback."""

        labels = {
            "audio_device": self.tr(
                "Audio playback unavailable: the audio device failed"
            ),
            "media": self.tr(
                "Audio playback unavailable: the audio source could "
                "not be decoded"
            ),
            "playback": self.tr("Audio playback unavailable"),
            "core": self.tr("Playback unavailable"),
        }
        return labels.get(failure.kind, self.tr("Playback unavailable"))

    def _translate_hint(self, hint: str) -> str:
        hints = {
            "In point must be before out point": self.tr(
                "In point must be before out point"
            ),
            "Out point must be after in point": self.tr(
                "Out point must be after in point"
            ),
            "Frame stepping unavailable for audio-only media": self.tr(
                "Frame stepping unavailable for audio-only media"
            ),
            "Playback blocked for offline media": self.tr(
                "Playback blocked for offline media"
            ),
            "Playback blocked for changed media": self.tr(
                "Playback blocked for changed media"
            ),
            "Playback blocked for unbound stream": self.tr(
                "Playback blocked for unbound stream"
            ),
            "Playback blocked for unsupported media": self.tr(
                "Playback blocked for unsupported media"
            ),
            "Playback blocked for binding mismatch": self.tr(
                "Playback blocked for binding mismatch"
            ),
            "Playback blocked for decode failure": self.tr(
                "Playback blocked for decode failure"
            ),
            "Playback blocked: no media loaded": self.tr(
                "Playback blocked: no media loaded"
            ),
            "Playback blocked for current media status": self.tr(
                "Playback blocked for current media status"
            ),
        }
        translated = hints.get(hint)
        if translated is not None:
            return translated
        # A blocked hint may carry a dynamic diagnostic reason after the base
        # text; translate the base and keep the reason verbatim.
        for known, text in hints.items():
            if hint.startswith(f"{known}:"):
                return f"{text}{hint[len(known):]}"
        return hint

    def _display_empty_state(self) -> None:
        self._empty_label.setVisible(True)
        self._video_label.setVisible(False)
        self._video_label.clear()
        self._stage_info_label.setText(self.tr("No media loaded in Source Monitor"))
        self._stage_info_label.setVisible(True)

        self._media_name_label.setFullText(
            self.tr("No media loaded in Source Monitor")
        )
        self._retry_button.setVisible(False)

        self._media_badge.setText(self.tr("No Media"))
        self._media_badge.setProperty("status", "empty")
        self._media_badge.style().unpolish(self._media_badge)
        self._media_badge.style().polish(self._media_badge)

        self._hint_label.setVisible(False)
        self._audio_hint_label.setVisible(False)
        self._record_time_label.setVisible(False)
        self._timecode_label.setText("--:--:--.--- / --:--:--.---")
        self._range_label.setText(self.tr("Range: Unset"))

        self._scrub_slider.setEnabled(False)
        with QSignalBlocker(self._scrub_slider):
            self._scrub_slider.setValue(0)

        self._play_button.setEnabled(False)
        self._pause_button.setEnabled(False)
        self._stop_button.setEnabled(False)
        self._prev_frame_button.setEnabled(False)
        self._next_frame_button.setEnabled(False)
        self._mark_in_button.setEnabled(False)
        self._mark_out_button.setEnabled(False)
        self._clear_in_button.setEnabled(False)
        self._clear_out_button.setEnabled(False)
        self._clear_range_button.setEnabled(False)
        self._append_ready = False
        self._append_button.setEnabled(False)
        self._insert_ready = False
        self._insert_button.setEnabled(False)
        self._overwrite_ready = False
        self._overwrite_button.setEnabled(False)

        self._update_patch_section(None)

    def append_pending(self) -> bool:
        """True while an owner-issued Append admission is outstanding."""
        return self._append_pending

    def set_append_pending(self, pending: bool) -> None:
        """Mark one Append admission as in flight and disable the control."""
        self._append_pending = bool(pending)
        self._apply_append_enabled()

    def _apply_append_enabled(self) -> None:
        self._append_button.setEnabled(
            self._append_ready and not self._append_pending
        )

    def insert_pending(self) -> bool:
        """True while an owner-issued Insert admission is outstanding."""
        return self._insert_pending

    def set_insert_pending(self, pending: bool) -> None:
        """Mark one Insert admission as in flight and disable the control."""
        self._insert_pending = bool(pending)
        self._apply_insert_enabled()

    def _apply_insert_enabled(self) -> None:
        self._insert_button.setEnabled(
            self._insert_ready and not self._insert_pending
        )

    def overwrite_pending(self) -> bool:
        """True while an owner-issued Overwrite admission is outstanding."""
        return self._overwrite_pending

    def set_overwrite_pending(self, pending: bool) -> None:
        """Mark one Overwrite admission as in flight and disable the control."""
        self._overwrite_pending = bool(pending)
        self._apply_overwrite_enabled()

    def _apply_overwrite_enabled(self) -> None:
        self._overwrite_button.setEnabled(
            self._overwrite_ready and not self._overwrite_pending
        )

    def _update_media_badge(self, status: str) -> None:
        status_labels = {
            SourceMediaStatus.MATCH: self.tr("Match"),
            SourceMediaStatus.UNVERIFIED: self.tr("Unverified"),
            SourceMediaStatus.OFFLINE: self.tr("Offline"),
            SourceMediaStatus.CHANGED: self.tr("Changed"),
            SourceMediaStatus.UNBOUND: self.tr("Unbound"),
            SourceMediaStatus.UNSUPPORTED: self.tr("Unsupported"),
            SourceMediaStatus.BINDING_MISMATCH: self.tr("Binding Mismatch"),
            SourceMediaStatus.DECODE_FAILURE: self.tr("Decode Failure"),
            SourceMediaStatus.EMPTY: self.tr("No Media"),
        }
        text = status_labels.get(status, status.title())
        self._media_badge.setText(text)
        self._media_badge.setProperty("status", status)
        self._media_badge.style().unpolish(self._media_badge)
        self._media_badge.style().polish(self._media_badge)

    def _update_stage_content(self, projection: SourceMonitorProjection) -> None:
        # 1. Media error placeholders
        error_placeholders = {
            SourceMediaStatus.OFFLINE: self.tr("Media Offline"),
            SourceMediaStatus.CHANGED: self.tr("Media Changed"),
            SourceMediaStatus.UNBOUND: self.tr("Stream Unbound"),
            SourceMediaStatus.UNSUPPORTED: self.tr("Media Unsupported"),
            SourceMediaStatus.BINDING_MISMATCH: self.tr("Binding Mismatch"),
            SourceMediaStatus.DECODE_FAILURE: self.tr("Media Decode Failure"),
        }
        if projection.media_status in error_placeholders:
            self._video_label.setVisible(False)
            self._stage_info_label.setText(
                error_placeholders[projection.media_status]
            )
            self._stage_info_label.setVisible(True)
            return

        # 2. Audio-only placeholder
        if projection.is_audio_only:
            self._video_label.setVisible(False)
            self._stage_info_label.setText(self.tr("Audio Only"))
            self._stage_info_label.setVisible(True)
            return

        # 3. Source end boundary state
        if projection.is_source_end:
            self._video_label.setVisible(False)
            self._stage_info_label.setText(self.tr("Source End"))
            self._stage_info_label.setVisible(True)
            return

        # 4. Normal video frame display
        if self._current_frame is not None:
            self._render_current_frame()
            self._video_label.setVisible(True)
            self._stage_info_label.setVisible(False)
        else:
            self._video_label.setVisible(False)
            self._stage_info_label.setText(self.tr("Loading Frame"))
            self._stage_info_label.setVisible(True)

    def _render_current_frame(self) -> None:
        frame = self._current_frame
        if frame is None:
            self._video_label.clear()
            return

        pixmap: QPixmap | None = None
        if isinstance(frame, QPixmap):
            pixmap = frame
        elif isinstance(frame, QImage):
            pixmap = QPixmap.fromImage(frame)

        if pixmap is not None and not pixmap.isNull():
            surface_size = self._video_label.contentsRect().size()
            if surface_size.isEmpty():
                self._video_label.clear()
                return
            scaled = pixmap.scaled(
                surface_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._video_label.setPixmap(scaled)
        else:
            self._video_label.clear()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest):
            if watched is self._transport:
                self._layout_actions()
            elif watched is self._patch_controls:
                self._layout_patch_controls()
        if (
            watched is self._video_label
            and event.type() is QEvent.Type.Resize
            and self._current_frame is not None
        ):
            # Fit only after the layout has assigned the actual video surface.
            self._render_current_frame()
        return super().eventFilter(watched, event)

    def event(self, event: QEvent) -> bool:
        handled = super().event(event)
        if (
            event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest)
            and self.layout() is not None
        ):
            # Publish the real control budget to the enclosing splitters.
            # A fixed workspace minimum must not compress the action rows.
            minimum = max(
                self.layout().minimumSize().height(),
                self.layout().totalMinimumHeightForWidth(self.width()),
            )
            if self.minimumHeight() != minimum:
                self.setMinimumHeight(minimum)
        return handled

    @Slot(object)
    def set_frame(self, frame: Any) -> None:
        """Accept a decoded presentation video frame from the adapter, or None to clear."""
        self._current_frame = frame
        if frame is None:
            self._video_label.clear()
            self._video_label.setVisible(False)
        if self._current_projection is not None:
            self._update_stage_content(self._current_projection)

    def _on_slider_pressed(self) -> None:
        self._is_scrubbing = True
        self.scrub_started.emit()

    def _on_slider_value_changed(self, value: int) -> None:
        if self._current_projection is None:
            return
        duration = self._current_projection.duration
        source_start = self._current_projection.source_start
        if duration <= Time.zero():
            return
        target_fraction = source_start.to_fraction() + duration.to_fraction() * Fraction(
            value, self._SLIDER_STEPS
        )
        target_time = Time(target_fraction.numerator, target_fraction.denominator)

        if self._is_scrubbing:
            self.scrub_updated.emit(target_time)
        else:
            # Discrete slider step (keyboard keys or direct click): emit seek_requested
            self.seek_requested.emit(target_time)

    def _on_slider_released(self) -> None:
        self._is_scrubbing = False
        self.scrub_released.emit()

    @staticmethod
    def _create_empty_projection() -> SourceMonitorProjection:
        return SourceMonitorProjection(
            is_empty=True,
            asset_id=None,
            stream_id=None,
            media_status=SourceMediaStatus.EMPTY,
            media_status_text="No Media",
            position=Time.zero(),
            duration=Time.zero(),
            source_start=Time.zero(),
            is_playing=False,
            is_scrubbing=False,
            is_source_end=False,
            can_step=False,
            is_audio_only=False,
            source_range=None,
            status_hint=None,
            diagnostics=(),
            asset_name=None,
        )
