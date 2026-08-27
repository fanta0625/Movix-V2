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
        self._preview_label.setMinimumHeight(128)
        self._preview_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )
        self._preview_label.setWordWrap(True)
        self._diagnostics_label = QLabel("", self)
        self._diagnostics_label.setObjectName("movix-preview-diagnostics")
        self._diagnostics_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._diagnostics_label.setWordWrap(True)
        self._diagnostics_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Maximum,
        )

        self._play_button = QPushButton("Play", self)
        self._play_button.setObjectName("movix-preview-play")
        self._pause_button = QPushButton("Pause", self)
        self._pause_button.setObjectName("movix-preview-pause")
        self._retry_button = QPushButton("Retry", self)
        self._retry_button.setObjectName("movix-preview-retry")
        self._playhead_slider = QSlider(Qt.Orientation.Horizontal, self)
        self._playhead_slider.setObjectName("movix-preview-playhead")
        self._playhead_label = QLabel("00:00.000 / 00:00.000", self)
        self._playhead_label.setObjectName("movix-preview-timecode")
        self._playhead_label.setFixedHeight(32)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(6)
        controls.addWidget(self._play_button)
        controls.addWidget(self._pause_button)
        controls.addWidget(self._retry_button)
        controls.addWidget(self._playhead_slider, 1)
        controls.addWidget(self._playhead_label)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        layout.addWidget(self._preview_label, 1)
        layout.addWidget(self._diagnostics_label, 0)
        layout.addLayout(controls, 0)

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


_PLAYBACK_ERROR_LABELS = {
    "invalid_project": "The preview project is invalid.",
    "invalid_time": "The preview time is invalid.",
    "frame_misaligned": "The preview frame is misaligned.",
    "unsupported_conform": "The preview conform is unsupported.",
    "unsupported_operation": "The preview operation is unsupported.",
    "media_binding_missing": "Preview media binding is missing.",
    "audio_output_device_missing": "The audio output device is unavailable.",
    "audio_output_fatal": "The audio output device stopped unexpectedly.",
    "playback_audio_decoder_missing": "The preview audio decoder is unavailable.",
    "playback_audio_result_mismatch": "The preview audio result is out of date.",
    "playback_buffer_discontinuity": "Preview audio buffering was interrupted.",
    "playback_buffer_identity_mismatch": "Preview audio buffering is out of date.",
    "playback_buffer_payload_invalid": "Preview audio buffering returned invalid data.",
    "playback_clock_invalid": "The preview playback clock is invalid.",
    "playback_plan_invalid": "The preview playback plan is invalid.",
    "playback_plan_no_progress": "The preview playback plan made no progress.",
    "media_access_denied": "Preview media access was denied.",
    "media_audio_layout_unsupported": "The preview audio layout is unsupported.",
    "media_audio_pts_discontinuity": "Preview audio timing was interrupted.",
    "media_audio_sample_mapping_invalid": "Preview audio sample mapping is invalid.",
    "media_audio_sample_rate_mismatch": "Preview audio sample rate does not match.",
    "media_audio_sample_unavailable": "Preview audio samples are unavailable.",
    "media_audio_timing_unavailable": "Preview audio timing is unavailable.",
    "media_binding_id_mismatch": "Preview media binding identity does not match.",
    "media_binding_index_missing": "Preview media binding index is missing.",
    "media_binding_kind_mismatch": "Preview media binding kind does not match.",
    "media_decode_failed": "Preview media decoding failed.",
    "media_dependency_missing": "A preview media dependency is unavailable.",
    "media_file_missing": "The preview media file is unavailable.",
    "media_not_file": "The preview media target is not a file.",
    "media_open_failed": "The preview media could not be opened.",
    "media_resample_failed": "Preview audio resampling failed.",
    "media_resample_output_short": "Preview audio resampling returned short data.",
    "media_resample_phase_unrepresentable": "Preview audio resampling timing is invalid.",
    "media_seek_failed": "Preview media seeking failed.",
    "media_frame_unavailable": "The preview video frame is unavailable.",
    "media_image_conversion_failed": "The preview video image could not be converted.",
    "media_target_not_addressable": "The preview media target is unavailable.",
    "media_time_out_of_range": "The preview media time is out of range.",
    "media_timing_unavailable": "Preview media timing is unavailable.",
    "unsupported_media_target": "The preview media target is unsupported.",
    "audio_output_format_unsupported": "The audio output format is unsupported.",
    "audio_output_io_failed": "Audio output I/O failed.",
    "audio_output_open_failed": "The audio output device could not be opened.",
    "playback_device_epoch_mismatch": "The preview audio device state is out of date.",
}


def _stable_playback_error_text(kind: object, code: object) -> str:
    kind_value = getattr(kind, "value", None)
    if not isinstance(kind_value, str) or not isinstance(code, str):
        return "PLAYBACK FAILURE\nThe preview playback failure is unavailable."
    label = _PLAYBACK_ERROR_LABELS.get(code)
    if label is None or not _playback_kind_matches_code(kind_value, code):
        return "PLAYBACK FAILURE\nThe preview playback failure is unavailable."
    return f"ERROR [{kind_value}/{code}]\n{label}"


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
        return _stable_playback_error_text(state.error.kind, state.error.code)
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
        return _stable_playback_error_text(state.error.kind, state.error.code)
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
    if state.error is not None:
        error_text = _stable_playback_error_text(
            state.error.kind,
            state.error.code,
        )
        lines.append("failure=" + error_text.split("\n", 1)[0])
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
