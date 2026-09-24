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
    PreviewVideoCancelToken,
    PreviewVideoDecodeCancelled,
    PreviewVideoSession,
    PreviewVideoSource,
    open_preview_video_session,
)
from movix.ui import PreviewFrame, PreviewRequest


_CLOSE_TIMEOUT_MS = 5_000
_DEFAULT_FORWARD_WINDOW = Time(1, 1)
"""Largest forward PTS gap decoded sequentially before an explicit seek."""

_MAX_PREFETCH_BYTES = 96 * 1024 * 1024
"""Byte ceiling for the single retained lookahead frame; larger frames drop.

The worker keeps exactly one completed lookahead frame (frame count bound 1)
for reuse by the next authoritative request, so queue memory cannot grow with
playback length or request count.
"""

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


@dataclass(frozen=True, slots=True)
class _SpeculativeFrame:
    """One completed speculative frame awaiting exact-demand promotion.

    The slot carries the demand identity it was decoded for together with the
    prefetch token that was current when the work started, so a superseded,
    replaced, cancelled, or closed prefetch can never be promoted later.
    """

    request: PreviewRequest
    frame: QtAVPreviewFrame
    prefetch_token: int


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
        self._cancel_token: PreviewVideoCancelToken | None = None
        self._active_generation: int | None = None
        self._prefetch: tuple[PreviewRequest, int, int] | None = None
        self._prefetched: _SpeculativeFrame | None = None
        self._prefetch_token = 0
        self._latest_prefetch_request: PreviewRequest | None = None

    def submit(self, request: PreviewRequest, serial: int) -> None:
        with self._condition:
            if self._closing:
                return
            self._pending = (request, serial)
            # A new authoritative request invalidates any queued lookahead; the
            # adapter re-submits a fresh same-source lookahead right after.  A
            # completed speculative slot remains only as a promotion candidate
            # for a later exactly matching demand, never for this one unless
            # the demand identity is equal.
            self._prefetch = None
            self._prefetch_token += 1
            # Publishing the newest serial here is what makes an in-flight
            # older request cooperative-cancel immediately, independent of
            # its generation.
            self._latest_serial = serial
            # A new authoritative request supersedes whatever the worker is
            # decoding, including a blocking native read or seek.
            self._interrupt_native()
            self._condition.notify()

    def prefetch(self, request: PreviewRequest, serial: int) -> None:
        """Queue one bounded, best-effort future demand for the live serial."""

        with self._condition:
            if self._closing or serial != self._latest_serial:
                return
            self._prefetch_token += 1
            self._prefetch = (request, serial, self._prefetch_token)
            self._latest_prefetch_request = request
            if (
                self._prefetched is not None
                and self._prefetched.request != request
            ):
                # A replacement lookahead invalidates the previous speculative
                # result before it could be promoted under a stale demand.
                self._prefetched = None
            self._condition.notify()

    def cancel(self, generation: int) -> None:
        with self._condition:
            if generation > self._cancel_below:
                self._cancel_below = generation
            if (
                self._prefetch is not None
                and self._prefetch[0].generation <= self._cancel_below
            ):
                self._prefetch = None
                self._prefetch_token += 1
            if (
                self._prefetched is not None
                and self._prefetched.request.generation <= self._cancel_below
            ):
                self._prefetched = None
            # Only interrupt native work the cancel actually supersedes; a
            # cancel for an older generation must not abort a newer in-flight
            # request.
            if (
                self._active_generation is not None
                and self._active_generation <= self._cancel_below
            ):
                self._interrupt_native()
            self._condition.notify()

    def request_close(self) -> None:
        with self._condition:
            self._closing = True
            self._pending = None
            self._prefetch = None
            self._prefetch_token += 1
            self._prefetched = None
            self._latest_prefetch_request = None
            self._interrupt_native()
            self._condition.notify()

    def run(self) -> None:
        try:
            while True:
                with self._condition:
                    while (
                        self._pending is None
                        and self._prefetch is None
                        and not self._closing
                    ):
                        self._condition.wait()
                    if self._closing:
                        break
                    if self._pending is not None:
                        pending = self._pending
                        self._pending = None
                        prefetch = None
                    else:
                        pending = None
                        prefetch = self._prefetch
                        self._prefetch = None
                if pending is not None:
                    request, serial = pending
                    self._process(request, serial)
                elif prefetch is not None:
                    request, serial, token = prefetch
                    self._process_prefetch(request, serial, token)
        finally:
            self._close_session()

    def _process(self, request: PreviewRequest, serial: int) -> None:
        completed = False
        try:
            if not self._begin_decode(serial, request.generation):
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
        cached = self._take_prefetched(request)
        if cached is not None:
            return cached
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
                "The native Program Preview video session is not built. Run "
                "python tools/native/build_native.py with the FFmpeg provider "
                "configured.",
            )
        media_path = local_media_path_from_target(request.media_target)
        source = PreviewVideoSource(media_path, request.binding)
        if (
            self._session is None
            or self._session.source != source
            or self._session_revision != request.source_revision
        ):
            self._close_session()
            cancel_token = self._ensure_cancel_token()
            self._session = open_preview_video_session(
                source,
                forward_window=self._forward_window,
                cancel_token=cancel_token,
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

    def _process_prefetch(
        self,
        request: PreviewRequest,
        serial: int,
        token: int,
    ) -> None:
        """Best-effort decode of one lookahead demand; never authoritative.

        A lookahead failure is dropped without an error delivery: the current
        accepted request already succeeded, and the next authoritative request
        will surface a genuine media failure through the normal path.
        """

        if not self._begin_decode(serial, request.generation):
            return
        try:
            frame = self._decode(request, serial)
        except PreviewVideoDecodeCancelled:
            return
        except (_MediaDecodeError, MediaError):
            return
        except Exception:
            return
        # A speculative result stays in the bounded private slot.  It is not
        # delivered to the coordinator or panel: only a later authoritative
        # request that matches this demand exactly promotes it.
        self._store_prefetched(token, request, frame)

    def _store_prefetched(
        self,
        token: int,
        request: PreviewRequest,
        frame: QtAVPreviewFrame,
    ) -> None:
        with self._condition:
            if (
                self._closing
                or token != self._prefetch_token
                or request.generation <= self._cancel_below
            ):
                # The prefetch was superseded, replaced, or cancelled while it
                # was in flight; a late completion never becomes promotable.
                return
            if frame.image.sizeInBytes() > _MAX_PREFETCH_BYTES:
                self._prefetched = None
                return
            self._prefetched = _SpeculativeFrame(request, frame, token)

    def _take_prefetched(
        self,
        request: PreviewRequest,
    ) -> QtAVPreviewFrame | None:
        with self._condition:
            slot = self._prefetched
            if slot is None:
                return None
            if (
                slot.request == request
                and slot.request == self._latest_prefetch_request
                and not self._closing
                and slot.request.generation > self._cancel_below
            ):
                self._prefetched = None
                return slot.frame
            if (
                slot.request != self._latest_prefetch_request
                or self._closing
                or slot.request.generation <= self._cancel_below
            ):
                # The speculative demand was replaced, cancelled, or closed;
                # it can never be promoted again.
                self._prefetched = None
            return None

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

    def _begin_decode(self, serial: int, generation: int) -> bool:
        """Reset the native interrupt flag for a request that is still current.

        The reset happens under the same condition lock the owning thread uses
        to set the flag, so a supersede/cancel arriving before this point is
        observed by the cooperative predicate and one arriving afterwards is
        observed by FFmpeg's interrupt callback.
        """

        with self._condition:
            if (
                self._closing
                or serial != self._latest_serial
                or generation <= self._cancel_below
            ):
                self._active_generation = None
                return False
            self._active_generation = generation
            if self._cancel_token is not None:
                self._cancel_token.reset()
            return True

    def _ensure_cancel_token(self) -> PreviewVideoCancelToken:
        with self._condition:
            if self._cancel_token is None:
                self._cancel_token = PreviewVideoCancelToken()
            return self._cancel_token

    def _interrupt_native(self) -> None:
        """Flip the shared native flag; must be called under the condition."""

        token = self._cancel_token
        if token is not None:
            token.cancel()

    @property
    def retained_prefetch_frames(self) -> int:
        with self._condition:
            return 1 if self._prefetched is not None else 0

    def _close_session(self) -> None:
        session = self._session
        self._session = None
        self._session_revision = None
        with self._condition:
            self._prefetched = None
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

    @property
    def retained_prefetch_frames(self) -> int:
        """Completed lookahead frames retained by the worker (bounded to 1)."""

        return self._thread.retained_prefetch_frames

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

    def prefetch(self, request: PreviewRequest) -> None:
        """Best-effort decode of one same-source future Program demand.

        Unlike :meth:`request`, a lookahead does not establish or extend the
        authoritative request lifecycle: it is queued for the most recent
        serial and dropped as soon as a newer authoritative request arrives.
        It is therefore allowed while no request is in flight (for example
        when Play is pressed after the paused frame already settled).
        """

        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if self._closed:
            return
        self._thread.prefetch(request, self._latest_serial)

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
    return find_spec("movix._native") is not None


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
