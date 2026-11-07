from __future__ import annotations

try:
    from PySide6.QtCore import QObject, QTimer, Signal, Slot
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    AVPreviewCoordinator,
    AVPreviewFrame,
    AVPreviewState,
    PCMBuffered,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    PlaybackWorkerFinished,
    VisualStatus,
)
from movix.core import Time
from movix.media import MediaError
from movix.ui.preview import PreviewRequest

from .audio_playback import PyAVAudioDecoderAdapter, QtAudioDeviceAdapter
from .preview_panel import ReferencePreviewPanel
from .real_media import (
    PyAVVideoDecoderAdapter,
    QtAVPreviewFrame,
    build_program_canvas_frame,
)


def _canvas_frame_identity_matches(
    frame: AVPreviewFrame,
    request: PreviewRequest,
) -> bool:
    """Compare a composed Program frame identity with one demand.

    ``raster_scale`` is part of the composed frame identity, so another tier of
    the same Program time is a different derived picture: it may keep the
    monitor from flashing, but it never answers the current demand.
    """

    return (
        frame.generation == request.generation
        and frame.clip_id == request.presentation_id
        and frame.presentation_time == request.timeline_time
        and frame.raster_scale == request.raster_scale
    )


class QtAVPreviewController(QObject):
    """Qt composition glue; AVPreviewCoordinator remains the only state owner."""

    _error_observed = Signal()
    # Emitted after every coordinator state display so the per-tab Preview
    # runtime can forward the owner's accepted position onward. The signal
    # never advances state itself; the QTimer above stays the only scheduler.
    state_observed = Signal(object)

    def __init__(
        self,
        *,
        coordinator: AVPreviewCoordinator,
        panel: ReferencePreviewPanel,
        audio_decoder: PyAVAudioDecoderAdapter | None,
        video_decoder: PyAVVideoDecoderAdapter | None,
        audio_device: QtAudioDeviceAdapter | None,
        parent: QObject | None = None,
        pump_interval_ms: int = 5,
    ) -> None:
        super().__init__(parent)
        if not isinstance(coordinator, AVPreviewCoordinator):
            raise TypeError("coordinator must be an AVPreviewCoordinator")
        if not isinstance(panel, ReferencePreviewPanel):
            raise TypeError("panel must be a ReferencePreviewPanel")
        if audio_decoder is not None and not isinstance(
            audio_decoder, PyAVAudioDecoderAdapter
        ):
            raise TypeError("audio_decoder must be PyAVAudioDecoderAdapter or None")
        if video_decoder is not None and not isinstance(
            video_decoder, PyAVVideoDecoderAdapter
        ):
            raise TypeError("video_decoder must be PyAVVideoDecoderAdapter or None")
        if audio_device is not None and not isinstance(
            audio_device, QtAudioDeviceAdapter
        ):
            raise TypeError("audio_device must be QtAudioDeviceAdapter or None")
        if isinstance(pump_interval_ms, bool) or not isinstance(pump_interval_ms, int):
            raise TypeError("pump_interval_ms must be an integer")
        if pump_interval_ms <= 0:
            raise ValueError("pump_interval_ms must be positive")

        self._coordinator = coordinator
        self._panel = panel
        self._audio_decoder = audio_decoder
        self._video_decoder = video_decoder
        self._audio_device = audio_device
        self._closed = False
        self._panel_transport_connected = True
        # Guards the Program-canvas frame delivery against re-entering itself
        # through the coordinator's synchronous frame acceptance.
        self._delivering_canvas_frame = False
        self._timer = QTimer(self)
        self._timer.setInterval(pump_interval_ms)
        self._timer.timeout.connect(self.pump)

        panel.play_requested.connect(self.play)
        panel.pause_requested.connect(self.pause)
        panel.retry_requested.connect(self.retry)
        panel.seek_requested.connect(self.seek)
        if audio_decoder is not None:
            audio_decoder.pcm_buffered.connect(self.accept_pcm_buffered)
            audio_decoder.error_ready.connect(self._accept_audio_error)
            audio_decoder.worker_finished.connect(self.accept_worker_finished)
        if video_decoder is not None:
            video_decoder.qt_frame_ready.connect(self.accept_qt_video_frame)
            video_decoder.error_ready.connect(self._accept_video_error)
            video_decoder.worker_finished.connect(self.accept_worker_finished)
        self.display_state(coordinator.state)
        # AVPreviewCoordinator resolves its initial visual request during
        # construction. Re-issuing is idempotent while a task is live and
        # recovers a result that finished before Qt signal wiring existed.
        if video_decoder is not None and coordinator.state.video_request is not None:
            initial_req = coordinator.state.video_request
            video_decoder.request(initial_req)

    @property
    def coordinator(self) -> AVPreviewCoordinator:
        return self._coordinator

    @property
    def timer_active(self) -> bool:
        return self._timer.isActive()

    @property
    def is_closed(self) -> bool:
        return self._closed

    @Slot()
    def play(self) -> None:
        if not self._closed:
            self.display_state(self._coordinator.play())

    @Slot()
    def pause(self) -> None:
        if not self._closed:
            self.display_state(self._coordinator.pause())

    @Slot(object)
    def seek(self, at: Time) -> None:
        if not self._closed:
            self.display_state(self._coordinator.seek(at))

    @Slot()
    def retry(self) -> None:
        if not self._closed:
            self.display_state(self._coordinator.retry())

    @Slot()
    def pump(self) -> None:
        """One scheduler wakeup; QTimer never advances Timeline state itself."""
        if not self._closed:
            self.display_state(self._coordinator.pump())

    @Slot(object)
    def accept_pcm_buffered(self, result: PCMBuffered) -> None:
        if not self._closed:
            self.display_state(self._coordinator.accept_pcm_buffered(result))

    @Slot(object)
    def accept_qt_video_frame(self, result: QtAVPreviewFrame) -> None:
        if self._closed:
            return
        if self._coordinator.state.playback_status is PlaybackStatus.ERROR:
            return
        state = self._coordinator.accept_video_frame(result.frame)
        self.display_state(state)
        self._panel.set_av_preview_frame(result)

    @Slot(object)
    def accept_error(self, error: PlaybackError) -> None:
        if not self._closed:
            self.display_state(self._coordinator.accept_error(error))
            self._error_observed.emit()

    @Slot(object)
    def _accept_audio_error(self, error: PlaybackError) -> None:
        if not self._closed:
            self.display_state(
                self._coordinator._accept_error_from_source(error, "audio_worker")
            )
            self._error_observed.emit()

    @Slot(object)
    def _accept_video_error(self, error: PlaybackError) -> None:
        if not self._closed:
            self.display_state(
                self._coordinator._accept_error_from_source(error, "video_worker")
            )
            self._error_observed.emit()

    @Slot(object)
    def accept_worker_finished(self, event: PlaybackWorkerFinished) -> None:
        if not self._closed:
            self.display_state(self._coordinator.accept_worker_finished(event))

    def display_state(self, state: AVPreviewState) -> None:
        if not isinstance(state, AVPreviewState):
            raise TypeError("state must be an AVPreviewState")
        self._panel.set_av_preview_state(state)
        self._deliver_program_canvas_frame(state)
        should_pump = (
            state.requested_playing
            and state.playback_status
            in (
                PlaybackStatus.SEEKING,
                PlaybackStatus.BUFFERING,
                PlaybackStatus.PLAYING,
            )
        ) or self._coordinator.quality_pump_pending
        if should_pump:
            if not self._timer.isActive():
                self._timer.start()
        else:
            if self._timer.isActive():
                self._timer.stop()
        self.state_observed.emit(state)

    def _deliver_program_canvas_frame(self, state: AVPreviewState) -> None:
        """Compose the canonical black Program frame of a layer-less demand.

        A demand without video layers decodes nothing, so the frame is produced
        synchronously from the shared compositor plus the shared caption and
        graphics stages and then enters the ordinary acceptance path: the
        coordinator matches its generation and presentation identity, rejects it
        when it is stale, and the panel/scopes see exactly the pixels the shared
        stages produced.

        The accepted frame answers the current demand only when its complete
        identity matches and those pixels are the ones the panel shows. A tier
        change keeps the old picture on screen (no black flash) while the
        request already carries the new derived raster, so the frame must be
        composed again for that request instead of waiting for a decode that
        will never happen; the same holds when an older tier's canvas frame is
        still the accepted one in the bounded buffer.
        """

        if self._closed or self._delivering_canvas_frame:
            return
        request = state.video_request
        if request is None or request.has_video_layers:
            return
        if (
            state.visual_status is not VisualStatus.LOADING
            and self._program_canvas_frame_is_current(state, request)
            and self._panel_shows_canvas_frame(state)
        ):
            return
        self._delivering_canvas_frame = True
        try:
            result = build_program_canvas_frame(request)
        except MediaError as error:
            self._delivering_canvas_frame = False
            self._observe_canvas_frame_failure(state, error)
            return
        except Exception as error:  # pragma: no cover - defensive boundary
            self._delivering_canvas_frame = False
            self._observe_canvas_frame_failure(state, error)
            return
        try:
            self.accept_qt_video_frame(result)
        finally:
            self._delivering_canvas_frame = False

    @staticmethod
    def _program_canvas_frame_is_current(
        state: AVPreviewState,
        request: PreviewRequest,
    ) -> bool:
        """True when the accepted frame is the answer to this exact demand."""

        frame = state.frame
        return frame is not None and _canvas_frame_identity_matches(
            frame,
            request,
        )

    def _panel_shows_canvas_frame(self, state: AVPreviewState) -> bool:
        """True when the monitor already displays the accepted canvas frame."""

        displayed = self._panel.qt_av_frame
        return (
            displayed is not None
            and state.frame is not None
            and displayed.frame == state.frame
        )

    def _observe_canvas_frame_failure(
        self,
        state: AVPreviewState,
        error: BaseException,
    ) -> None:
        """Report a Program canvas frame that the shared stages could not make."""

        code = getattr(error, "code", None)
        message = getattr(error, "message", None)
        failure = PlaybackError(
            generation=state.generation,
            device_epoch=state.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code=(
                code
                if isinstance(code, str) and code
                else "program_canvas_frame_failed"
            ),
            message=(
                str(message)
                if isinstance(message, str) and message
                else "The Program canvas frame could not be composed."
            ),
        )
        self.display_state(
            self._coordinator._accept_error_from_source(failure, "video_worker")
        )
        self._error_observed.emit()

    def _disconnect_panel_transport(self) -> None:
        """Let a product composition route discrete transport through its Router."""
        if not self._panel_transport_connected:
            return
        for signal, slot in (
            (self._panel.play_requested, self.play),
            (self._panel.pause_requested, self.pause),
            (self._panel.retry_requested, self.retry),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._panel_transport_connected = False

    def _attach_audio_ports(
        self,
        *,
        audio_decoder: PyAVAudioDecoderAdapter,
        audio_device: QtAudioDeviceAdapter | None,
    ) -> None:
        """Wire the audio ports a Program gained after this controller opened.

        The controller, its timer and the panel transport stay the same owner;
        only the audio decoder signals that were missing are connected once. A
        later close therefore disconnects and releases exactly the ports the
        coordinator also owns, with no duplicate connections.
        """

        if self._closed:
            raise RuntimeError("AV preview controller is closed")
        if self._audio_decoder is not None or self._audio_device is not None:
            raise RuntimeError("AV preview controller already owns audio ports")
        if audio_decoder is None:
            raise ValueError("audio_decoder must be provided")
        if not isinstance(audio_decoder, PyAVAudioDecoderAdapter):
            raise TypeError("audio_decoder must be PyAVAudioDecoderAdapter")
        if audio_device is not None and not isinstance(
            audio_device, QtAudioDeviceAdapter
        ):
            raise TypeError("audio_device must be QtAudioDeviceAdapter or None")
        self._audio_decoder = audio_decoder
        self._audio_device = audio_device
        audio_decoder.pcm_buffered.connect(self.accept_pcm_buffered)
        audio_decoder.error_ready.connect(self._accept_audio_error)
        audio_decoder.worker_finished.connect(self.accept_worker_finished)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._timer.stop()
        self._disconnect_signals()
        self._panel.set_av_preview_state(self._coordinator.close())

    def _disconnect_signals(self) -> None:
        connections = [(self._panel.seek_requested, self.seek)]
        if self._video_decoder is not None:
            connections.extend(
                (
                    (
                        self._video_decoder.qt_frame_ready,
                        self.accept_qt_video_frame,
                    ),
                    (self._video_decoder.error_ready, self._accept_video_error),
                    (
                        self._video_decoder.worker_finished,
                        self.accept_worker_finished,
                    ),
                )
            )
        if self._panel_transport_connected:
            connections[:0] = [
                (self._panel.play_requested, self.play),
                (self._panel.pause_requested, self.pause),
                (self._panel.retry_requested, self.retry),
            ]
        if self._audio_decoder is not None:
            connections.extend(
                (
                    (self._audio_decoder.pcm_buffered, self.accept_pcm_buffered),
                    (self._audio_decoder.error_ready, self._accept_audio_error),
                    (
                        self._audio_decoder.worker_finished,
                        self.accept_worker_finished,
                    ),
                )
            )
        for signal, slot in connections:
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass


__all__ = ["QtAVPreviewController"]
