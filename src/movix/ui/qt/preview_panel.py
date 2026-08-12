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

from shiboken6 import isValid

from movix.core import FrameRate, Time
from movix.app import AVPreviewState, PlaybackStatus, VisualStatus
from movix.ui import PreviewState, PreviewStatus

from .real_media import QtAVPreviewFrame, QtPreviewFrame
from .semantic_theme import (
    _REFERENCE_PREVIEW_PLACEHOLDER_OBJECT_NAME,
    _SemanticThemeTokens,
)


class ReferencePreviewPanel(QWidget):
    """Display platform-independent preview state and emit transport requests."""

    play_requested = Signal()
    pause_requested = Signal()
    retry_requested = Signal()
    seek_requested = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._edit_rate: FrameRate | None = None
        self._duration = Time.zero()
        self._state: PreviewState | None = None
        self._av_state: AVPreviewState | None = None
        self._qt_frame: QtPreviewFrame | None = None
        self._qt_av_frame: QtAVPreviewFrame | None = None
        self._semantic_theme_tokens: _SemanticThemeTokens | None = None
        self._seek_drag_active = False

        self._preview_label = QLabel("Preview not initialized", self)
        self._preview_label.setObjectName(
            _REFERENCE_PREVIEW_PLACEHOLDER_OBJECT_NAME
        )
        self._preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview_label.setMinimumHeight(180)
        self._preview_label.setWordWrap(True)
        self._diagnostics_label = QLabel("", self)
        self._diagnostics_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._diagnostics_label.setWordWrap(True)

        self._play_button = QPushButton("Play", self)
        self._pause_button = QPushButton("Pause", self)
        self._retry_button = QPushButton("Retry", self)
        self._playhead_slider = QSlider(Qt.Orientation.Horizontal, self)
        self._playhead_label = QLabel("00:00.000 / 00:00.000", self)

        controls = QHBoxLayout()
        controls.addWidget(self._play_button)
        controls.addWidget(self._pause_button)
        controls.addWidget(self._retry_button)
        controls.addWidget(self._playhead_slider, 1)
        controls.addWidget(self._playhead_label)

        layout = QVBoxLayout(self)
        layout.addWidget(self._preview_label)
        layout.addWidget(self._diagnostics_label)
        layout.addLayout(controls)

        self._play_button.clicked.connect(self.play_requested.emit)
        self._pause_button.clicked.connect(self.pause_requested.emit)
        self._retry_button.clicked.connect(self.retry_requested.emit)
        self._playhead_slider.sliderPressed.connect(self._begin_seek_drag)
        self._playhead_slider.sliderMoved.connect(self._project_seek_target)
        self._playhead_slider.sliderReleased.connect(self._finish_seek_drag)

    @property
    def state(self) -> PreviewState | None:
        return self._state

    @property
    def av_state(self) -> AVPreviewState | None:
        return self._av_state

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
    def pause_enabled(self) -> bool:
        return self._pause_button.isEnabled()

    @property
    def retry_enabled(self) -> bool:
        return self._retry_button.isEnabled()

    @property
    def seek_enabled(self) -> bool:
        return self._playhead_slider.isEnabled()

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
        self._playhead_label.setText(_format_transport_time(playhead, duration))

    def set_preview_state(self, state: PreviewState) -> None:
        if not isinstance(state, PreviewState):
            raise TypeError("state must be a PreviewState")
        self._state = state
        self._av_state = None
        self._qt_av_frame = None
        if not self._qt_frame_matches_state(state):
            self._clear_preview_image()
            self._preview_label.setText(_preview_text(state))
        else:
            self._render_preview_image()
        self._diagnostics_label.setText(_diagnostics_text(state))
        self._project_transport_position(state.playhead)
        is_closed = state.status == PreviewStatus.CLOSED
        self._play_button.setEnabled(not state.is_playing and not is_closed)
        self._pause_button.setEnabled(state.is_playing and not is_closed)
        self._playhead_slider.setEnabled(not is_closed)
        self._retry_button.setEnabled(False)

    def set_av_preview_state(self, state: AVPreviewState) -> None:
        """Render the sole formal A/V transport state without deriving media time."""
        if not isinstance(state, AVPreviewState):
            raise TypeError("state must be an AVPreviewState")
        self._av_state = state
        self._state = None
        self._qt_frame = None
        if not self._qt_av_frame_matches_state(state):
            self._clear_preview_image()
            self._preview_label.setText(_av_preview_text(state))
        else:
            self._render_preview_image()
        self._diagnostics_label.setText(_av_diagnostics_text(state))
        self._project_transport_position(state.position)
        is_closed = state.playback_status is PlaybackStatus.CLOSED
        is_error = state.playback_status is PlaybackStatus.ERROR
        self._play_button.setEnabled(
            not state.requested_playing and not is_closed and not is_error
        )
        self._pause_button.setEnabled(
            state.requested_playing and not is_closed and not is_error
        )
        self._retry_button.setEnabled(is_error)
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

    def set_av_preview_frame(self, frame: QtAVPreviewFrame) -> bool:
        """Display an image only for the exact current app video request."""
        if not isinstance(frame, QtAVPreviewFrame):
            raise TypeError("frame must be a QtAVPreviewFrame")
        state = self._av_state
        if state is None or state.visual_status is not VisualStatus.FRAME:
            return False
        if not _qt_av_frame_matches_state(frame, state):
            return False
        self._qt_av_frame = frame
        self._render_preview_image()
        return True

    def clear_preview_image(self) -> None:
        self._clear_preview_image()
        if self._av_state is not None:
            self._preview_label.setText(_av_preview_text(self._av_state))
        elif self._state is not None:
            self._preview_label.setText(_preview_text(self._state))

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
        self._preview_label.update()
        self.update()

    def _restore_semantic_theme_snapshot(self, snapshot: object) -> None:
        if snapshot is not None and not isinstance(snapshot, _SemanticThemeTokens):
            raise TypeError("preview theme snapshot is invalid")
        self._semantic_theme_tokens = snapshot
        self._preview_label.update()
        self.update()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._qt_frame is not None or self._qt_av_frame is not None:
            self._render_preview_image()

    def _begin_seek_drag(self) -> None:
        self._seek_drag_active = True

    def _project_seek_target(self, frame_count: int) -> None:
        if self._edit_rate is None:
            return
        self._playhead_label.setText(
            _format_transport_time(
                Time.frames(frame_count, self._edit_rate),
                self._duration,
            )
        )

    def _finish_seek_drag(self) -> None:
        if not self._seek_drag_active:
            return
        self._seek_drag_active = False
        self._emit_seek(self._playhead_slider.value())

    def _emit_seek(self, frame_count: int) -> None:
        if self._edit_rate is None:
            return
        self.seek_requested.emit(Time.frames(frame_count, self._edit_rate))

    def _project_transport_position(self, position: Time) -> None:
        if self._seek_drag_active:
            return
        self._playhead_label.setText(
            _format_transport_time(position, self._duration)
        )
        if self._edit_rate is not None:
            self._playhead_slider.blockSignals(True)
            self._playhead_slider.setValue(
                _time_frame_count(position, self._edit_rate)
            )
            self._playhead_slider.blockSignals(False)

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
        self._qt_frame = None
        self._qt_av_frame = None
        self._preview_label.clear()

    def _render_preview_image(self) -> None:
        image = (
            self._qt_av_frame.image
            if self._qt_av_frame is not None
            else None if self._qt_frame is None else self._qt_frame.image
        )
        if image is None:
            return
        target_size = self._preview_label.contentsRect().size()
        pixmap = QPixmap.fromImage(image)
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


def _qt_av_frame_matches_state(
    frame: QtAVPreviewFrame,
    state: AVPreviewState,
) -> bool:
    return (
        state.visual_status is VisualStatus.FRAME
        and state.video_request is not None
        and state.frame is not None
        and frame.request == state.video_request
        and frame.frame == state.frame
        and frame.frame.generation == state.generation
    )


def _av_preview_text(state: AVPreviewState) -> str:
    if state.playback_status is PlaybackStatus.ERROR and state.error is not None:
        return (
            f"ERROR [{state.error.kind.value}/{state.error.code}]\n"
            f"{state.error.message}"
        )
    if state.playback_status is PlaybackStatus.CLOSED:
        return "PREVIEW CLOSED"
    if state.visual_status is VisualStatus.LOADING:
        return "LOADING\nMedia request in flight"
    if state.visual_status is VisualStatus.FRAME and state.frame is not None:
        return state.frame.label
    if state.visual_status is VisualStatus.GAP:
        return "GAP\nNo visible video; canonical silence"
    if state.visual_status is VisualStatus.OUTSIDE:
        return (
            "END OF TIMELINE"
            if state.playback_status is PlaybackStatus.ENDED
            else "OUTSIDE TIMELINE"
        )
    return state.visual_status.value.upper()


def _av_diagnostics_text(state: AVPreviewState) -> str:
    lines = [
        f"generation={state.generation}",
        f"device_epoch={state.device_epoch}",
        f"timeline_time={_format_time(state.position)}",
        f"video_time={_format_time(state.video_time)}",
        f"transport={state.playback_status.value}",
        f"requested_playing={str(state.requested_playing).lower()}",
        f"visual={state.visual_status.value}",
        f"clock={state.clock_kind.value}",
        f"device={state.device_state.value}",
    ]
    request = state.video_request
    if request is not None:
        lines.extend(
            (
                f"clip={request.clip_id}",
                f"asset={request.asset_id}",
                f"stream={request.stream_id}",
                f"source_time={_format_time(request.source_time)}",
                f"sample_time={_format_time(request.sample_time)}",
                "source_frame="
                + (
                    "unknown"
                    if request.source_frame is None
                    else str(request.source_frame)
                ),
                f"target={request.media_target.normalized_absolute_path}",
            )
        )
    if state.diagnostics:
        lines.append("events=" + ",".join(state.diagnostics))
    return "  |  ".join(lines)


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
                f"target={request.media_target.normalized_absolute_path}",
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
