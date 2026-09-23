from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
from threading import Condition
import os

try:
    from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot
    from PySide6.QtGui import QImage, QTransform
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install the desktop preview extra with "
            "python -m pip install -e \".[desktop-preview]\"."
        ) from error
    raise

from movix.core import (
    EntityId,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    StreamKind,
    Time,
    VideoDisplayTransform,
)
from movix.app import (
    AVPreviewFrame,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackWorkerFinished,
    PlaybackWorkerKind,
)
from movix.media import (
    DecodedVideoFrame,
    MediaError,
    PreviewVideoDecodeCancelled,
    PreviewVideoSession,
    PreviewVideoSource,
    open_preview_video_session,
)
from movix.ui import PreviewFrame, PreviewRequest


_CLOSE_TIMEOUT_MS = 5_000
_DEFAULT_FORWARD_WINDOW = Time(1, 1)
"""Largest forward PTS gap decoded sequentially before an explicit seek."""

# A worker that does not stop within the bounded join is detached here so the
# Qt runtime never destroys a running QThread.  It removes itself once it
# finally returns; this is recovery bookkeeping, not a second decode route.
_DETACHED_VIDEO_THREADS: set[QThread] = set()


@dataclass(frozen=True, slots=True)
class QtPreviewFrame:
    """Qt-private decoded image payload for one exact preview request."""

    generation: int
    clip_id: EntityId
    image: QImage
    presentation_time: Time
    source_frame: int | None
    media_path: Path

    def to_preview_frame(self) -> PreviewFrame:
        source_frame = "unknown" if self.source_frame is None else str(self.source_frame)
        return PreviewFrame(
            generation=self.generation,
            clip_id=self.clip_id,
            label=_preview_frame_label(
                self.clip_id,
                self.source_frame,
                self.presentation_time,
            ),
        )


class _MediaDecodeError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class QtAVPreviewFrame:
    """One decoded Qt image paired with its app Timeline presentation value."""

    request: PreviewRequest
    frame: AVPreviewFrame
    image: QImage
    source_presentation_time: Time
    source_frame: int | None
    media_path: Path


@dataclass(frozen=True, slots=True)
class _VideoFrameDelivery:
    """Internal frame delivery carrying the request serial for acceptance."""

    frame: QtAVPreviewFrame
    serial: int


@dataclass(frozen=True, slots=True)
class _PlaybackVideoFailure:
    request: PreviewRequest
    serial: int
    error: PlaybackError


@dataclass(frozen=True, slots=True)
class _FinishedVideoRequest:
    request: PreviewRequest
    serial: int
    cancelled: bool


class _VideoDecodeSignals(QObject):
    frame_ready = Signal(object)
    error_ready = Signal(object)
    finished = Signal(object)


class _PreviewVideoDecodeThread(QThread):
    """One thread that owns the persistent session and decodes latest-wins."""

    def __init__(
        self,
        signals: _VideoDecodeSignals,
        forward_window: Time,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._signals = signals
        self._forward_window = forward_window
        self._condition = Condition()
        self._pending: tuple[PreviewRequest, int] | None = None
        self._closing = False
        self._cancel_below = 0
        self._latest_serial = 0
        self._session: PreviewVideoSession | None = None
        self._session_revision: int | None = None

    def submit(self, request: PreviewRequest, serial: int) -> None:
        with self._condition:
            if self._closing:
                return
            self._pending = (request, serial)
            # Publishing the newest serial here is what makes an in-flight
            # older request cooperative-cancel immediately, independent of
            # its generation.
            self._latest_serial = serial
            self._condition.notify()

    def cancel(self, generation: int) -> None:
        with self._condition:
            if generation > self._cancel_below:
                self._cancel_below = generation
            self._condition.notify()

    def request_close(self) -> None:
        with self._condition:
            self._closing = True
            self._pending = None
            self._condition.notify()

    def run(self) -> None:
        try:
            while True:
                with self._condition:
                    while self._pending is None and not self._closing:
                        self._condition.wait()
                    if self._closing:
                        break
                    pending = self._pending
                    self._pending = None
                request, serial = pending
                self._process(request, serial)
        finally:
            self._close_session()

    def _process(self, request: PreviewRequest, serial: int) -> None:
        completed = False
        try:
            if self._is_superseded(serial, request.generation):
                return
            frame = self._decode(request, serial)
        except PreviewVideoDecodeCancelled:
            return
        except (_MediaDecodeError, MediaError) as error:
            if isinstance(error, MediaError):
                self._close_session()
            self._signals.error_ready.emit(
                _PlaybackVideoFailure(
                    request=request,
                    serial=serial,
                    error=PlaybackError(
                        generation=request.generation,
                        device_epoch=0,
                        kind=PlaybackErrorKind.MEDIA,
                        code=error.code,
                        message=error.message,
                    ),
                )
            )
        except Exception as error:  # decoder/library failures are media failures
            self._close_session()
            self._signals.error_ready.emit(
                _PlaybackVideoFailure(
                    request=request,
                    serial=serial,
                    error=PlaybackError(
                        generation=request.generation,
                        device_epoch=0,
                        kind=PlaybackErrorKind.MEDIA,
                        code="media_decode_failed",
                        message=f"Unexpected video worker failure: {error}",
                    ),
                )
            )
        else:
            completed = True
            self._signals.frame_ready.emit(
                _VideoFrameDelivery(frame=frame, serial=serial)
            )
        finally:
            self._signals.finished.emit(
                _FinishedVideoRequest(
                    request=request,
                    serial=serial,
                    cancelled=not completed
                    or self._is_superseded(serial, request.generation),
                )
            )

    def _decode(self, request: PreviewRequest, serial: int) -> QtAVPreviewFrame:
        if request.binding is None:
            raise _MediaDecodeError(
                "media_binding_missing",
                "Core video stream has no physical container binding",
            )
        if request.binding.kind is not StreamKind.VIDEO:
            raise _MediaDecodeError(
                "media_binding_kind_mismatch",
                "Preview binding kind is not video",
            )
        if not media_dependency_available():
            raise _MediaDecodeError(
                "media_dependency_missing",
                "PyAV is not installed. Install the desktop preview extra with "
                "python -m pip install -e \".[desktop-preview]\".",
            )
        media_path = local_media_path_from_target(request.media_target)
        source = PreviewVideoSource(media_path, request.binding)
        if (
            self._session is None
            or self._session.source != source
            or self._session_revision != request.source_revision
        ):
            self._close_session()
            self._session = open_preview_video_session(
                source,
                forward_window=self._forward_window,
            )
            self._session_revision = request.source_revision
        decoded = self._session.decode_at(
            request.sample_time,
            generation=request.generation,
            cancelled=self._cancellation_probe(serial, request.generation),
        )
        image = _apply_display_transform(
            _video_frame_to_qimage(decoded),
            request.display_transform,
        )
        return QtAVPreviewFrame(
            request=request,
            frame=AVPreviewFrame(
                generation=request.generation,
                clip_id=request.clip_id,
                presentation_time=request.timeline_time,
                label=_preview_frame_label(
                    request.clip_id,
                    request.source_frame,
                    decoded.presentation_time,
                ),
            ),
            image=image,
            source_presentation_time=decoded.presentation_time,
            source_frame=request.source_frame,
            media_path=media_path,
        )

    def _cancellation_probe(
        self,
        serial: int,
        generation: int,
    ) -> Callable[[], bool]:
        def probe() -> bool:
            return self._is_superseded(serial, generation)

        return probe

    def _is_superseded(self, serial: int, generation: int) -> bool:
        with self._condition:
            return (
                self._closing
                or serial != self._latest_serial
                or generation <= self._cancel_below
            )

    def _close_session(self) -> None:
        session = self._session
        self._session = None
        self._session_revision = None
        if session is not None:
            session.close()


class PyAVVideoDecoderAdapter(QObject):
    """Bounded one-worker bridge from PreviewRequest to app AVPreviewFrame."""

    frame_ready = Signal(object)
    qt_frame_ready = Signal(object)
    error_ready = Signal(object)
    worker_finished = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        forward_window: Time = _DEFAULT_FORWARD_WINDOW,
    ) -> None:
        super().__init__(parent)
        if not isinstance(forward_window, Time) or forward_window <= Time.zero():
            raise ValueError("forward_window must be a positive Time")
        self._latest_request: PreviewRequest | None = None
        self._latest_serial = 0
        self._has_live_request = False
        self._closed = False
        self._signals = _VideoDecodeSignals()
        self._thread = _PreviewVideoDecodeThread(self._signals, forward_window)
        self._signals.frame_ready.connect(self._forward_frame)
        self._signals.error_ready.connect(self._forward_error)
        self._signals.finished.connect(self._task_finished)
        self._thread.start()

    @property
    def retained_tasks(self) -> int:
        return 1 if self._has_live_request else 0

    def request(self, request: PreviewRequest) -> None:
        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if self._closed:
            raise RuntimeError("PyAV video decoder adapter is closed")
        if request == self._latest_request and self._has_live_request:
            return
        self._latest_serial += 1
        self._latest_request = request
        self._has_live_request = True
        self._thread.submit(request, self._latest_serial)

    def cancel(self, *, generation: int) -> None:
        if self._closed:
            return
        self._thread.cancel(generation)
        if (
            self._latest_request is not None
            and self._latest_request.generation == generation
        ):
            self._latest_request = None
            self._has_live_request = False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._latest_request = None
        self._has_live_request = False
        for signal, slot in (
            (self._signals.frame_ready, self._forward_frame),
            (self._signals.error_ready, self._forward_error),
            (self._signals.finished, self._task_finished),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._thread.request_close()
        if not self._thread.wait(_CLOSE_TIMEOUT_MS):
            _retain_detached_thread(self._thread)

    @Slot(object)
    def _forward_frame(self, delivery: _VideoFrameDelivery) -> None:
        if self._accepts(delivery.serial):
            self.qt_frame_ready.emit(delivery.frame)
            self.frame_ready.emit(delivery.frame.frame)

    @Slot(object)
    def _forward_error(self, failure: _PlaybackVideoFailure) -> None:
        if self._accepts(failure.serial):
            self.error_ready.emit(failure.error)

    @Slot(object)
    def _task_finished(self, completion: _FinishedVideoRequest) -> None:
        if self._closed:
            return
        if completion.serial != self._latest_serial:
            return
        self._has_live_request = False
        if not completion.cancelled:
            self.worker_finished.emit(
                PlaybackWorkerFinished(
                    generation=completion.request.generation,
                    device_epoch=0,
                    kind=PlaybackWorkerKind.VIDEO,
                )
            )

    def _accepts(self, serial: int) -> bool:
        """A frame/error is accepted only for the current live request serial.

        Comparing the serial (not the request value) rejects a delayed
        A -> B -> A delivery whose value again equals the latest request.
        """

        return (
            not self._closed
            and self._has_live_request
            and serial == self._latest_serial
        )


def _retain_detached_thread(thread: QThread) -> None:
    """Keep a timed-out worker alive until it returns, without a connect race.

    The set is populated first, the ``finished`` signal is connected second,
    and ``isFinished()`` is re-checked third.  A thread that already returned
    before the connection is still discarded here; a thread that returns after
    the connection is discarded by the signal; a thread that returns between
    the two is caught by the re-check.  No interleaving can retain it forever.
    """

    _DETACHED_VIDEO_THREADS.add(thread)
    thread.finished.connect(lambda: _DETACHED_VIDEO_THREADS.discard(thread))
    if thread.isFinished():
        _DETACHED_VIDEO_THREADS.discard(thread)


def media_dependency_available() -> bool:
    return find_spec("av") is not None


def local_media_path_from_target(target: LocalSemanticMediaTarget) -> Path:
    if not isinstance(target, LocalSemanticMediaTarget):
        raise _MediaDecodeError(
            "unsupported_media_target",
            "Media decoding requires a Core-issued local target",
        )
    host_flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    if target.path_flavor is not host_flavor:
        raise _MediaDecodeError(
            "media_target_not_addressable",
            "The local media target belongs to another host path flavor",
        )
    return Path(target.normalized_absolute_path)


def _video_frame_to_qimage(frame: DecodedVideoFrame) -> QImage:
    if not isinstance(frame, DecodedVideoFrame):
        raise TypeError("frame must be a DecodedVideoFrame")
    image = QImage(
        frame.payload,
        frame.width,
        frame.height,
        frame.line_size,
        QImage.Format.Format_RGB888,
    ).copy()
    if image.isNull():
        raise _MediaDecodeError(
            "media_image_conversion_failed",
            "Decoded video frame could not be converted to QImage",
        )
    return image


def _apply_display_transform(
    image: QImage,
    transform: VideoDisplayTransform,
) -> QImage:
    if not isinstance(transform, VideoDisplayTransform):
        raise TypeError("transform must be a VideoDisplayTransform")
    transformed = image
    if transform.mirrored_horizontally:
        if hasattr(transformed, "flipped"):
            transformed = transformed.flipped(Qt.Orientation.Horizontal)
        else:  # Qt 6.8 compatibility; mirrored() was deprecated in Qt 6.9.
            transformed = transformed.mirrored(True, False)
    if transform.rotation_degrees_cw:
        transformed = transformed.transformed(
            QTransform().rotate(transform.rotation_degrees_cw)
        )
    if transformed.isNull():
        raise _MediaDecodeError(
            "media_image_conversion_failed",
            "Display transform produced an invalid QImage",
        )
    return transformed


def _preview_frame_label(
    clip_id: EntityId,
    source_frame: int | None,
    presentation_time: Time,
) -> str:
    frame_text = "unknown" if source_frame is None else str(source_frame)
    return (
        f"REAL FRAME  clip={clip_id}  source_frame={frame_text}  "
        f"pts={_format_fraction(presentation_time.to_fraction())}s"
    )


def _format_fraction(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


__all__ = [
    "PyAVVideoDecoderAdapter",
    "QtAVPreviewFrame",
    "QtPreviewFrame",
    "media_dependency_available",
    "local_media_path_from_target",
]
