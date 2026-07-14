from __future__ import annotations

from fractions import Fraction

try:
    from PySide6.QtCore import Qt, Signal
    from PySide6.QtGui import QPixmap, QResizeEvent
    from PySide6.QtWidgets import (
        QHBoxLayout,
        QLabel,
        QPushButton,
        QSlider,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.core import FrameRate, Time
from movix.ui import PreviewState, PreviewStatus

from .real_media import QtPreviewFrame


class ReferencePreviewPanel(QWidget):
    """Display platform-independent preview state and emit transport requests."""

    play_requested = Signal()
    pause_requested = Signal()
    seek_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._edit_rate: FrameRate | None = None
        self._duration = Time.zero()
        self._state: PreviewState | None = None
        self._qt_frame: QtPreviewFrame | None = None

        self._preview_label = QLabel("Preview not initialized", self)
        self._preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_label.setMinimumHeight(180)
        self._preview_label.setWordWrap(True)
        self._preview_label.setStyleSheet(
            "background: #111827; color: #f8fafc; border: 1px solid #334155; "
            "font-size: 16px; font-weight: 600; padding: 12px;"
        )
        self._diagnostics_label = QLabel("", self)
        self._diagnostics_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._diagnostics_label.setWordWrap(True)

        self._play_button = QPushButton("Play", self)
        self._pause_button = QPushButton("Pause", self)
        self._playhead_slider = QSlider(Qt.Orientation.Horizontal, self)
        self._playhead_label = QLabel("00:00.000 / 00:00.000", self)

        controls = QHBoxLayout()
        controls.addWidget(self._play_button)
        controls.addWidget(self._pause_button)
        controls.addWidget(self._playhead_slider, 1)
        controls.addWidget(self._playhead_label)

        layout = QVBoxLayout(self)
        layout.addWidget(self._preview_label)
        layout.addWidget(self._diagnostics_label)
        layout.addLayout(controls)

        self._play_button.clicked.connect(self.play_requested.emit)
        self._pause_button.clicked.connect(self.pause_requested.emit)
        self._playhead_slider.sliderMoved.connect(self._emit_seek)
        self._playhead_slider.sliderReleased.connect(
            lambda: self._emit_seek(self._playhead_slider.value())
        )

    @property
    def state(self) -> PreviewState | None:
        return self._state

    @property
    def preview_text(self) -> str:
        return self._preview_label.text()

    @property
    def diagnostics_text(self) -> str:
        return self._diagnostics_label.text()

    @property
    def playhead_slider(self) -> QSlider:
        return self._playhead_slider

    @property
    def playhead_text(self) -> str:
        return self._playhead_label.text()

    @property
    def play_enabled(self) -> bool:
        return self._play_button.isEnabled()

    @property
    def has_preview_image(self) -> bool:
        return self._qt_frame is not None and not self._preview_label.pixmap().isNull()

    @property
    def qt_frame(self) -> QtPreviewFrame | None:
        return self._qt_frame

    def configure_timeline(self, *, edit_rate: FrameRate, duration: Time) -> None:
        if not isinstance(edit_rate, FrameRate):
            raise TypeError("edit_rate must be a FrameRate")
        if not isinstance(duration, Time):
            raise TypeError("duration must be a Time")
        self._edit_rate = edit_rate
        self._duration = duration
        self._playhead_slider.setRange(0, _duration_frame_count(duration, edit_rate))
        playhead = Time.zero() if self._state is None else self._state.playhead
        self._playhead_label.setText(_format_transport_time(playhead, duration))

    def set_preview_state(self, state: PreviewState) -> None:
        if not isinstance(state, PreviewState):
            raise TypeError("state must be a PreviewState")
        self._state = state
        if not self._qt_frame_matches_state(state):
            self._clear_preview_image()
            self._preview_label.setText(_preview_text(state))
        else:
            self._render_preview_image()
        self._diagnostics_label.setText(_diagnostics_text(state))
        self._playhead_label.setText(
            _format_transport_time(state.playhead, self._duration)
        )
        if self._edit_rate is not None:
            self._playhead_slider.blockSignals(True)
            self._playhead_slider.setValue(
                _time_frame_count(state.playhead, self._edit_rate)
            )
            self._playhead_slider.blockSignals(False)
        is_closed = state.status == PreviewStatus.CLOSED
        self._play_button.setEnabled(not state.is_playing and not is_closed)
        self._pause_button.setEnabled(state.is_playing and not is_closed)
        self._playhead_slider.setEnabled(not is_closed)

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
        self._render_preview_image()
        return True

    def clear_preview_image(self) -> None:
        self._clear_preview_image()
        if self._state is not None:
            self._preview_label.setText(_preview_text(self._state))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._qt_frame is not None:
            self._render_preview_image()

    def _emit_seek(self, frame_count: int) -> None:
        if self._edit_rate is None:
            return
        self.seek_requested.emit(Time.frames(frame_count, self._edit_rate))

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

    def _clear_preview_image(self) -> None:
        self._qt_frame = None
        self._preview_label.clear()

    def _render_preview_image(self) -> None:
        frame = self._qt_frame
        if frame is None:
            return
        target_size = self._preview_label.contentsRect().size()
        pixmap = QPixmap.fromImage(frame.image)
        if target_size.width() > 0 and target_size.height() > 0:
            pixmap = pixmap.scaled(
                target_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self._preview_label.setText("")
        self._preview_label.setPixmap(pixmap)


def _preview_text(state: PreviewState) -> str:
    if state.status == PreviewStatus.LOADING:
        return "LOADING\nMedia request in flight"
    if state.status == PreviewStatus.FRAME and state.frame is not None:
        return state.frame.label
    if state.status == PreviewStatus.GAP:
        return "GAP\nNo visible video at the playhead"
    if state.status == PreviewStatus.OUTSIDE:
        return "OUTSIDE TIMELINE"
    if state.status == PreviewStatus.ERROR and state.error is not None:
        return f"ERROR [{state.error.kind.value}/{state.error.code}]\n{state.error.message}"
    if state.status == PreviewStatus.CLOSED:
        return "PREVIEW CLOSED"
    return state.status.value.upper()


def _diagnostics_text(state: PreviewState) -> str:
    lines = [
        f"generation={state.generation}",
        f"timeline_time={_format_time(state.playhead)}",
        f"transport={'playing' if state.is_playing else 'paused'}",
        f"status={state.status.value}",
    ]
    request = state.request
    if request is not None:
        lines.extend(
            (
                f"clip={request.clip_id}",
                f"asset={request.asset_id}",
                f"stream={request.stream_id}",
                f"source_time={_format_time(request.source_time)}",
                f"sample_time={_format_time(request.sample_time)}",
                "source_frame="
                + ("unknown" if request.source_frame is None else str(request.source_frame)),
                f"uri={request.uri}",
            )
        )
    return "  |  ".join(lines)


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


def _format_time(time: Time) -> str:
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


def _format_transport_time(playhead: Time, duration: Time) -> str:
    return f"{_format_time(playhead)} / {_format_time(duration)}"


__all__ = ["ReferencePreviewPanel"]
