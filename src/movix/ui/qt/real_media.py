from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
from threading import Condition
import os

try:
    from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot
    from PySide6.QtGui import QImage
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install the desktop preview extra with "
            "python -m pip install -e \".[desktop-preview]\"."
        ) from error
    raise

from movix.core import (
    ConformPolicy,
    EntityId,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    StreamKind,
    Time,
    TimeRange,
)
from movix.program import (
    ProgramExecutionWindowVideo,
    ProgramExecutionWindowVideoSample,
    ProgramSourceKey,
)
from movix.app import (
    AVPreviewFrame,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackWorkerFinished,
    PlaybackWorkerKind,
)
from movix.media import DecodedVideoFrame, MediaError
from movix.media._native import load_native_module
from movix.ui import PreviewFrame, PreviewRequest


_CLOSE_TIMEOUT_MS = 5_000
_DEFAULT_FORWARD_WINDOW = Time(1, 1)
"""Largest forward PTS gap decoded sequentially before an explicit seek."""

_MAX_RETAINED_REQUESTS = 8
"""Bound on the bridge's delivery-identity map (one authoritative + lookahead)."""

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
    """Thin bridge from Program window demands to the Rust video executor.

    The executor owns source-session reuse, the latest-wins authoritative task,
    the bounded speculative slot and promotion, and cancellation.  This thread
    only forwards demands, maps completed deliveries back to their request
    identity, converts RGB24 to QImage, and emits the existing signals.
    """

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
        self._executor = None
        self._module = None
        self._executor_error: Exception | None = None
        self._requests: dict[int, PreviewRequest] = {}
        self._latest_serial = 0
        self._promotions = 0
        self._closed = False

    def submit(
        self,
        request: PreviewRequest,
        serial: int,
        *,
        window_sample: ProgramExecutionWindowVideoSample,
    ) -> None:
        with self._condition:
            if self._closed:
                return
            self._latest_serial = serial
            self._requests[serial] = request
            while len(self._requests) > _MAX_RETAINED_REQUESTS:
                oldest = min(self._requests)
                if oldest == serial:
                    break
                del self._requests[oldest]
        failure = _window_sample_failure(request, window_sample)
        if failure is not None:
            self._defer_failure(request, serial, failure)
            return
        try:
            demand = self._demand(request, window_sample=window_sample)
            executor = self._ensure_executor()
        except MediaError as error:
            self._defer_failure(
                request,
                serial,
                _MediaDecodeError(error.code, error.message),
            )
            return
        except Exception as error:  # decoder/library failures are media failures
            self._defer_failure(
                request,
                serial,
                _decode_error(error),
            )
            return
        executor.submit(demand, serial)

    def prefetch(
        self,
        request: PreviewRequest,
        serial: int,
        *,
        window_sample: ProgramExecutionWindowVideoSample,
    ) -> None:
        """Best-effort same-source future demand for the live serial."""

        with self._condition:
            if self._closed or serial != self._latest_serial:
                return
        if _window_sample_failure(request, window_sample) is not None:
            return
        try:
            demand = self._demand(request, window_sample=window_sample)
            executor = self._ensure_executor()
        except Exception:
            return
        executor.prefetch(demand, serial)

    def prewarm(
        self,
        request: PreviewRequest | None,
        *,
        window_sample: ProgramExecutionWindowVideoSample | None,
    ) -> None:
        """Set or clear the bounded cross-source cut prewarm target.

        Unlike :meth:`prefetch` this is not tied to the latest authoritative
        serial: the cut prewarm must survive the steady authoritative frames
        until its exact demand arrives, it is replaced or it is cancelled.  The
        executor owns the bounded cache and the promotion rule.
        """

        with self._condition:
            if self._closed:
                return
        if request is None:
            try:
                executor = self._ensure_executor()
            except Exception:
                return
            executor.prewarm(None)
            return
        if _window_sample_failure(request, window_sample) is not None:
            return
        try:
            demand = self._demand(request, window_sample=window_sample)
            executor = self._ensure_executor()
        except Exception:
            return
        executor.prewarm(demand)

    def cancel(self, generation: int) -> None:
        with self._condition:
            executor = self._executor
            if self._closed or executor is None:
                return
        executor.cancel(generation)

    def request_close(self) -> None:
        with self._condition:
            self._closed = True
            executor = self._executor
        if executor is not None:
            # Non-blocking: the bounded join and timeout detach stay in the
            # Qt thread so close never blocks the UI thread.
            executor.signal_close()

    def run(self) -> None:
        with self._condition:
            if self._closed:
                return
        try:
            executor = self._ensure_executor()
        except Exception:
            return
        try:
            while True:
                delivery = executor.run_next()
                if delivery is None:
                    break
                self._handle_delivery(delivery)
        finally:
            self._close_executor()

    @property
    def retained_prefetch_frames(self) -> int:
        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return int(executor.retained_speculative_frames)

    @property
    def sessions_opened(self) -> int:
        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return int(executor.sessions_opened)

    def _executor_factory(self):
        module = load_native_module()
        fraction = self._forward_window.to_fraction()
        self._module = module
        return module.NativeVideoExecutor(
            fraction.numerator,
            fraction.denominator,
        )

    def _ensure_executor(self):
        with self._condition:
            if self._executor is not None:
                return self._executor
            if self._executor_error is not None:
                raise self._executor_error
            try:
                self._executor = self._executor_factory()
            except Exception as error:
                self._executor_error = error
                raise
            if self._closed:
                # `request_close` ran before this thread created the executor;
                # close it now so the worker never waits forever.
                self._executor.signal_close()
            return self._executor

    def _demand(
        self,
        request: PreviewRequest,
        *,
        window_sample: ProgramExecutionWindowVideoSample,
    ):
        module = self._module
        if module is None:
            module = load_native_module()
            self._module = module
        return encode_native_video_demand(
            module,
            window_sample,
            generation=request.generation,
            timeline_id=request.timeline_id,
            canvas=request.canvas,
            source_pixel_aspect_ratio=request.source_pixel_aspect_ratio,
        )

    @property
    def promoted_frames(self) -> int:
        """Diagnostic count of authoritative frames promoted from a prewarm."""

        return self._promotions

    @property
    def promoted_prewarms(self) -> int:
        """Diagnostic count of cut-prewarm promotions (executor-owned)."""

        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return int(executor.promoted_prewarms)

    @property
    def yielded_speculatives(self) -> int:
        """Diagnostic count of speculative decodes yielded to an authoritative frame."""

        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return int(executor.yielded_speculatives)

    def _handle_delivery(self, delivery: object) -> None:
        kind = delivery.kind
        if kind == "frame":
            request = self._lookup_request(delivery.serial)
            if request is None:
                return
            if bool(getattr(delivery, "promoted", False)):
                self._promotions += 1
            frame = _build_qt_frame(request, delivery)
            self._signals.frame_ready.emit(
                _VideoFrameDelivery(frame=frame, serial=delivery.serial)
            )
        elif kind == "error":
            request = self._lookup_request(delivery.serial)
            if request is None:
                return
            self._signals.error_ready.emit(
                _PlaybackVideoFailure(
                    request=request,
                    serial=delivery.serial,
                    error=PlaybackError(
                        generation=request.generation,
                        device_epoch=0,
                        kind=PlaybackErrorKind.MEDIA,
                        code=delivery.code,
                        message=delivery.message,
                    ),
                )
            )
        elif kind == "finished":
            request = self._take_request(delivery.serial)
            if request is None:
                return
            self._signals.finished.emit(
                _FinishedVideoRequest(
                    request=request,
                    serial=delivery.serial,
                    cancelled=bool(delivery.cancelled),
                )
            )

    def _lookup_request(self, serial: int) -> PreviewRequest | None:
        with self._condition:
            return self._requests.get(serial)

    def _take_request(self, serial: int) -> PreviewRequest | None:
        with self._condition:
            return self._requests.pop(serial, None)

    def _defer_failure(
        self,
        request: PreviewRequest,
        serial: int,
        error: _MediaDecodeError,
    ) -> None:
        """Deliver a setup failure off the caller's stack.

        The demand never reached the executor, so the bridge fails this serial
        asynchronously on the next event-loop turn instead of re-entering the
        coordinator from inside its own request call.
        """

        def deliver() -> None:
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
            self._signals.finished.emit(
                _FinishedVideoRequest(
                    request=request,
                    serial=serial,
                    cancelled=True,
                )
            )

        QTimer.singleShot(0, deliver)

    def _close_executor(self) -> None:
        with self._condition:
            executor = self._executor
        if executor is not None:
            executor.close()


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
        """Completed lookahead frames retained by the Rust executor (bounded)."""

        return self._thread.retained_prefetch_frames

    @property
    def sessions_opened(self) -> int:
        """Diagnostic count of physical source sessions opened by the executor."""

        return self._thread.sessions_opened

    @property
    def promoted_frames(self) -> int:
        """Diagnostic count of authoritative frames promoted from a prewarm."""

        return self._thread.promoted_frames

    @property
    def promoted_prewarms(self) -> int:
        """Diagnostic count of cut-prewarm promotions."""

        return self._thread.promoted_prewarms

    @property
    def yielded_speculatives(self) -> int:
        """Diagnostic count of speculative decodes yielded to an authoritative frame."""

        return self._thread.yielded_speculatives

    def request(
        self,
        request: PreviewRequest,
        *,
        window_sample: ProgramExecutionWindowVideoSample,
    ) -> None:
        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if self._closed:
            raise RuntimeError("PyAV video decoder adapter is closed")
        duplicate = (
            request == self._latest_request and self._has_live_request
        )
        if duplicate:
            # Only a value-identical demand that also passes sample validation
            # is the same authoritative work. An explicit invalid or
            # conflicting sample must still be rejected by the worker with a
            # fresh serial instead of being swallowed as a repeat request.
            if _window_sample_failure(request, window_sample) is None:
                return
        self._latest_serial += 1
        self._latest_request = request
        self._has_live_request = True
        self._thread.submit(
            request,
            self._latest_serial,
            window_sample=window_sample,
        )

    def prefetch(
        self,
        request: PreviewRequest,
        *,
        window_sample: ProgramExecutionWindowVideoSample,
    ) -> None:
        """Best-effort decode of one same-source future Program demand.

        Unlike :meth:`request`, a lookahead does not establish or extend the
        authoritative request lifecycle: it is queued for the most recent
        serial and dropped as soon as a newer authoritative request arrives.
        """

        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if self._closed:
            return
        self._thread.prefetch(
            request,
            self._latest_serial,
            window_sample=window_sample,
        )

    def prewarm(
        self,
        request: PreviewRequest | None,
        *,
        window_sample: ProgramExecutionWindowVideoSample | None,
    ) -> None:
        """Set or clear the cross-source cut prewarm target.

        A prewarm is a bounded, best-effort future decode for the next Program
        contribution's cut point.  It never becomes the displayed frame without
        a matching authoritative request, and it is dropped on a new
        generation, close or explicit clear.
        """

        if request is not None and not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest or None")
        if self._closed:
            return
        self._thread.prewarm(request, window_sample=window_sample)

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


def _window_sample_failure(
    request: PreviewRequest,
    window_sample: object,
) -> _MediaDecodeError | None:
    """Return the typed setup failure for one explicit window sample demand.

    This is the single validation order shared by the adapter and the worker.
    A non-video binding, a missing/invalid sample, or a sample that conflicts
    with the request is always rejected before any de-duplication decision, so
    an explicit invalid sample can never be swallowed as a repeat demand.
    """

    if request.binding is not None and request.binding.kind is not StreamKind.VIDEO:
        return _MediaDecodeError(
            "media_binding_kind_mismatch",
            "Preview binding kind is not video",
        )
    if not isinstance(window_sample, ProgramExecutionWindowVideoSample):
        return _MediaDecodeError(
            "media_window_sample_missing",
            "Video decode demand requires an exact ProgramExecutionWindowVideoSample",
        )
    mismatch = _check_request_sample_consistency(request, window_sample)
    if mismatch is not None:
        return _MediaDecodeError(
            "request_window_sample_mismatch",
            f"PreviewRequest conflicts with window sample: {mismatch}",
        )
    if request.source_pixel_aspect_ratio is None:
        return _MediaDecodeError(
            "video_pixel_aspect_ratio_missing",
            "Video decode demand requires an admitted source pixel aspect ratio",
        )
    return None


def _check_request_sample_consistency(
    request: PreviewRequest,
    sample: ProgramExecutionWindowVideoSample,
) -> str | None:
    video = sample.video
    if request.clip_id != video.clip_id:
        return f"clip_id mismatch: request={request.clip_id!r}, sample={video.clip_id!r}"
    if request.asset_id != video.source.asset_id:
        return f"asset_id mismatch: request={request.asset_id!r}, sample={video.source.asset_id!r}"
    if request.stream_id != video.source.stream_id:
        return f"stream_id mismatch: request={request.stream_id!r}, sample={video.source.stream_id!r}"
    if request.binding != video.binding:
        return f"binding mismatch: request={request.binding!r}, sample={video.binding!r}"
    if request.source_revision != video.media_revision:
        return f"source_revision mismatch: request={request.source_revision!r}, sample={video.media_revision!r}"
    if request.media_target != video.media_target:
        return f"media_target mismatch: request={request.media_target!r}, sample={video.media_target!r}"
    if request.timeline_time != sample.program_time:
        return f"timeline_time mismatch: request={request.timeline_time!r}, sample={sample.program_time!r}"
    if request.source_time != sample.source_time:
        return f"source_time mismatch: request={request.source_time!r}, sample={sample.source_time!r}"
    if request.sample_time != sample.sample_time:
        return f"sample_time mismatch: request={request.sample_time!r}, sample={sample.sample_time!r}"
    if request.source_frame != sample.source_frame:
        return f"source_frame mismatch: request={request.source_frame!r}, sample={sample.source_frame!r}"
    if request.display_transform != video.display_transform:
        return f"display_transform mismatch: request={request.display_transform!r}, sample={video.display_transform!r}"
    return None


def encode_native_video_contribution(
    module: object,
    video: ProgramExecutionWindowVideo,
    *,
    canvas: ProgramCanvas,
) -> object:
    """Encode one immutable ProgramExecutionWindowVideo as a pure native value.

    The Core-issued canvas intent is carried with the contribution so the native
    executor can produce the final canvas-composed Program frame; the source
    pixel aspect travels on the demand because it is an admitted resource fact,
    not part of the Program contribution.
    """

    if not isinstance(video, ProgramExecutionWindowVideo):
        raise TypeError("video must be a ProgramExecutionWindowVideo")
    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    if video.media_revision is None:
        raise _MediaDecodeError(
            "media_revision_missing",
            "Program video contribution has no media observation revision",
        )
    media_path = local_media_path_from_target(video.media_target)
    binding = video.binding
    if binding is None:
        binding_kind = ""
        container_stream_index = -1
        format_stream_id = None
    else:
        if binding.kind is not StreamKind.VIDEO:
            raise _MediaDecodeError(
                "media_binding_kind_mismatch",
                "Preview binding kind is not video",
            )
        binding_kind = binding.kind.value
        container_stream_index = binding.container_stream_index
        format_stream_id = binding.format_stream_id

    tl_start = video.timeline_range.start.to_fraction()
    tl_dur = video.timeline_range.duration.to_fraction()
    display_transform = video.display_transform
    canvas_par = canvas.pixel_aspect_ratio

    return module.NativeExecutionWindowVideo(
        clip_id=video.clip_id,
        asset_id=video.source.asset_id,
        stream_id=video.source.stream_id,
        timeline_start_num=tl_start.numerator,
        timeline_start_den=tl_start.denominator,
        timeline_duration_num=tl_dur.numerator,
        timeline_duration_den=tl_dur.denominator,
        media_path=str(media_path),
        container_stream_index=container_stream_index,
        binding_kind=binding_kind,
        media_revision=video.media_revision,
        format_stream_id=format_stream_id,
        mirrored_horizontally=display_transform.mirrored_horizontally,
        rotation_degrees_cw=display_transform.rotation_degrees_cw,
        canvas_width_pixels=canvas.width_pixels,
        canvas_height_pixels=canvas.height_pixels,
        canvas_pixel_aspect_num=canvas_par.numerator,
        canvas_pixel_aspect_den=canvas_par.denominator,
    )


def encode_native_video_demand(
    module: object,
    sample: ProgramExecutionWindowVideoSample,
    *,
    generation: int,
    timeline_id: str,
    canvas: ProgramCanvas,
    source_pixel_aspect_ratio: Fraction | None,
) -> object:
    """Encode one exact window sample demand as a pure cross-language value."""

    if not isinstance(sample, ProgramExecutionWindowVideoSample):
        raise TypeError("sample must be a ProgramExecutionWindowVideoSample")
    if not isinstance(canvas, ProgramCanvas):
        raise TypeError("canvas must be a ProgramCanvas")
    if source_pixel_aspect_ratio is None:
        raise _MediaDecodeError(
            "video_pixel_aspect_ratio_missing",
            "Video decode demand requires an admitted source pixel aspect ratio",
        )
    native_video = encode_native_video_contribution(
        module,
        sample.video,
        canvas=canvas,
    )
    program = sample.program_time.to_fraction()
    source = sample.source_time.to_fraction()
    exact_sample = sample.sample_time.to_fraction()
    return module.NativeVideoDemand(
        native_video,
        generation=generation,
        timeline_id=timeline_id,
        program_num=program.numerator,
        program_den=program.denominator,
        source_num=source.numerator,
        source_den=source.denominator,
        sample_num=exact_sample.numerator,
        sample_den=exact_sample.denominator,
        source_frame=sample.source_frame,
        source_pixel_aspect_num=source_pixel_aspect_ratio.numerator,
        source_pixel_aspect_den=source_pixel_aspect_ratio.denominator,
    )


def _build_qt_frame(request: PreviewRequest, delivery: object) -> QtAVPreviewFrame:
    # The Rust executor already applied the Core video display transform and
    # owns the final Program frame; this bridge only performs the Qt image
    # format conversion and pairing it with the accepted request identity.
    image = QImage(
        bytes(delivery.payload),
        delivery.width,
        delivery.height,
        delivery.line_size,
        QImage.Format.Format_RGB888,
    ).copy()
    if image.isNull():
        raise _MediaDecodeError(
            "media_image_conversion_failed",
            "Decoded video frame could not be converted to QImage",
        )
    presentation = Time.seconds(
        Fraction(delivery.presentation_num, delivery.presentation_den)
    )
    media_path = local_media_path_from_target(request.media_target)
    return QtAVPreviewFrame(
        request=request,
        frame=AVPreviewFrame(
            generation=request.generation,
            clip_id=request.clip_id,
            presentation_time=request.timeline_time,
            label=_preview_frame_label(
                request.clip_id,
                request.source_frame,
                presentation,
            ),
        ),
        image=image,
        source_presentation_time=presentation,
        source_frame=request.source_frame,
        media_path=media_path,
    )


def _decode_error(error: BaseException) -> _MediaDecodeError:
    code = getattr(error, "code", None)
    message = getattr(error, "message", None)
    if isinstance(code, str) and code:
        return _MediaDecodeError(code, str(message or error))
    return _MediaDecodeError("media_decode_failed", str(error))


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
    "encode_native_video_contribution",
    "encode_native_video_demand",
    "media_dependency_available",
    "local_media_path_from_target",
]
