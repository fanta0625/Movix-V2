from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from importlib.util import find_spec
from os import PathLike
from pathlib import Path
from threading import Event
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

try:
    from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal, Slot
    from PySide6.QtGui import QImage, QTransform
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install the desktop preview extra with "
            "python -m pip install -e \".[desktop-preview]\"."
        ) from error
    raise

from movix.core import EntityId, StreamKind, Time, VideoDisplayTransform
from movix.app import (
    AVPreviewFrame,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackWorkerFinished,
    PlaybackWorkerKind,
)
from movix.ui import PreviewError, PreviewErrorKind, PreviewFrame, PreviewRequest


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
            label=(
                f"REAL FRAME  clip={self.clip_id}  source_frame={source_frame}  "
                f"pts={_format_fraction(self.presentation_time.to_fraction())}s"
            ),
        )


@dataclass(frozen=True, slots=True)
class _DecodeFailure:
    generation: int
    clip_id: EntityId
    code: str
    message: str

    def to_preview_error(self) -> PreviewError:
        return PreviewError(
            generation=self.generation,
            kind=PreviewErrorKind.MEDIA,
            code=self.code,
            message=self.message,
        )


class _MediaDecodeError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class _DecodeSignals(QObject):
    frame_ready = Signal(object)
    error_ready = Signal(object)
    finished = Signal(object)


class _DecodeTask(QRunnable):
    def __init__(self, request: PreviewRequest, project_directory: Path | None) -> None:
        super().__init__()
        # RealMediaAdapter owns every task until it is either taken from the
        # queue or reports completion. Non-auto-delete is required for safe
        # QThreadPool.tryTake() use and avoids the documented ABA hazard.
        self.setAutoDelete(False)
        self.request = request
        self.project_directory = project_directory
        self.signals = _DecodeSignals()

    @Slot()
    def run(self) -> None:
        try:
            frame = decode_preview_frame(
                self.request,
                project_directory=self.project_directory,
            )
        except _MediaDecodeError as error:
            self.signals.error_ready.emit(
                _DecodeFailure(
                    generation=self.request.generation,
                    clip_id=self.request.clip_id,
                    code=error.code,
                    message=error.message,
                )
            )
        except Exception as error:  # decoder/library failures are media failures
            self.signals.error_ready.emit(
                _DecodeFailure(
                    generation=self.request.generation,
                    clip_id=self.request.clip_id,
                    code="media_decode_failed",
                    message=f"Media decode failed: {error}",
                )
            )
        else:
            self.signals.frame_ready.emit(frame)
        finally:
            self.signals.finished.emit(self)


class RealMediaAdapter(QObject):
    """Asynchronously decode local video frames behind the private Qt boundary."""

    request_started = Signal(object)
    frame_ready = Signal(object)
    error_ready = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        project_directory: str | PathLike[str] | None,
    ) -> None:
        super().__init__(parent)
        self._project_directory = (
            None if project_directory is None else Path(project_directory)
        )
        self._latest_request: PreviewRequest | None = None
        self._tasks: set[_DecodeTask] = set()
        self._closed = False
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)

    @property
    def latest_request(self) -> PreviewRequest | None:
        return self._latest_request

    @property
    def project_directory(self) -> Path | None:
        return self._project_directory

    def request(self, request: PreviewRequest) -> None:
        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if self._closed:
            raise RuntimeError("real media adapter is closed")
        if self._latest_request == request:
            return
        self._latest_request = request
        self.request_started.emit(request)
        task = _DecodeTask(request, self._project_directory)
        task.signals.frame_ready.connect(self._forward_frame)
        task.signals.error_ready.connect(self._forward_error)
        task.signals.finished.connect(self._task_finished)
        self._tasks.add(task)
        self._thread_pool.start(task)

    def clear(self) -> None:
        self._latest_request = None
        self._cancel_queued_tasks()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.clear()
        # Local single-frame decoding has no safe forced-cancellation point.
        # Do not destroy the adapter or its signal receivers while a worker
        # may still emit; wait until the sole running task has returned.
        self._thread_pool.waitForDone(-1)
        for task in tuple(self._tasks):
            self._release_task(task)

    @Slot(object)
    def _forward_frame(self, frame: QtPreviewFrame) -> None:
        if self._matches_latest(frame.generation, frame.clip_id):
            self.frame_ready.emit(frame)

    @Slot(object)
    def _forward_error(self, failure: _DecodeFailure) -> None:
        if self._matches_latest(failure.generation, failure.clip_id):
            self.error_ready.emit(failure.to_preview_error())

    @Slot(object)
    def _task_finished(self, task: _DecodeTask) -> None:
        self._release_task(task)

    def _cancel_queued_tasks(self) -> None:
        for task in tuple(self._tasks):
            if self._thread_pool.tryTake(task):
                self._release_task(task)

    def _release_task(self, task: _DecodeTask) -> None:
        if task not in self._tasks:
            return
        task.signals.frame_ready.disconnect(self._forward_frame)
        task.signals.error_ready.disconnect(self._forward_error)
        task.signals.finished.disconnect(self._task_finished)
        self._tasks.remove(task)

    def _matches_latest(self, generation: int, clip_id: EntityId) -> bool:
        request = self._latest_request
        return (
            not self._closed
            and request is not None
            and request.generation == generation
            and request.clip_id == clip_id
        )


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
class _PlaybackVideoFailure:
    request: PreviewRequest
    error: PlaybackError


class _PlaybackVideoDecodeTask(QRunnable):
    def __init__(self, request: PreviewRequest, project_directory: Path | None) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.request = request
        self.project_directory = project_directory
        self.cancelled = Event()
        self.signals = _DecodeSignals()

    @Slot()
    def run(self) -> None:
        try:
            decoded = decode_preview_frame(
                self.request,
                project_directory=self.project_directory,
            )
            if self.cancelled.is_set():
                return
            frame = AVPreviewFrame(
                generation=self.request.generation,
                clip_id=self.request.clip_id,
                presentation_time=self.request.timeline_time,
                label=decoded.to_preview_frame().label,
            )
            self.signals.frame_ready.emit(
                QtAVPreviewFrame(
                    request=self.request,
                    frame=frame,
                    image=decoded.image,
                    source_presentation_time=decoded.presentation_time,
                    source_frame=decoded.source_frame,
                    media_path=decoded.media_path,
                )
            )
        except _MediaDecodeError as error:
            if not self.cancelled.is_set():
                self.signals.error_ready.emit(
                    _PlaybackVideoFailure(
                        request=self.request,
                        error=PlaybackError(
                            generation=self.request.generation,
                            device_epoch=0,
                            kind=PlaybackErrorKind.MEDIA,
                            code=error.code,
                            message=error.message,
                        ),
                    )
                )
        except Exception as error:
            if not self.cancelled.is_set():
                self.signals.error_ready.emit(
                    _PlaybackVideoFailure(
                        request=self.request,
                        error=PlaybackError(
                            generation=self.request.generation,
                            device_epoch=0,
                            kind=PlaybackErrorKind.MEDIA,
                            code="media_decode_failed",
                            message=f"Unexpected video worker failure: {error}",
                        ),
                    )
                )
        finally:
            self.signals.finished.emit(self)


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
        project_directory: str | PathLike[str] | None,
    ) -> None:
        super().__init__(parent)
        self._project_directory = (
            None if project_directory is None else Path(project_directory)
        )
        self._latest_request: PreviewRequest | None = None
        self._tasks: set[_PlaybackVideoDecodeTask] = set()
        self._closed = False
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)

    @property
    def retained_tasks(self) -> int:
        return len(self._tasks)

    def _refresh_project_directory(
        self,
        project_directory: str | PathLike[str] | None,
    ) -> None:
        """Invalidate old-path work before rebinding the exact runtime."""
        if self._closed:
            raise RuntimeError("PyAV video decoder adapter is closed")
        fresh = None if project_directory is None else Path(project_directory)
        if fresh == self._project_directory:
            return
        self._cancel_all_tasks()
        self._latest_request = None
        self._project_directory = fresh

    def request(self, request: PreviewRequest) -> None:
        if not isinstance(request, PreviewRequest):
            raise TypeError("request must be a PreviewRequest")
        if self._closed:
            raise RuntimeError("PyAV video decoder adapter is closed")
        if request == self._latest_request and self._tasks:
            return
        self._cancel_all_tasks()
        self._latest_request = request
        task = _PlaybackVideoDecodeTask(request, self._project_directory)
        task.signals.frame_ready.connect(self._forward_frame)
        task.signals.error_ready.connect(self._forward_error)
        task.signals.finished.connect(self._task_finished)
        self._tasks.add(task)
        self._thread_pool.start(task)

    def cancel(self, *, generation: int) -> None:
        if self._closed:
            return
        for task in tuple(self._tasks):
            if task.request.generation != generation:
                continue
            task.cancelled.set()
            if self._thread_pool.tryTake(task):
                self._release_task(task)
        if (
            self._latest_request is not None
            and self._latest_request.generation == generation
        ):
            self._latest_request = None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._latest_request = None
        self._cancel_all_tasks()
        self._thread_pool.waitForDone(-1)
        for task in tuple(self._tasks):
            self._release_task(task)

    @Slot(object)
    def _forward_frame(self, result: QtAVPreviewFrame) -> None:
        if self._matches(result.request):
            self.qt_frame_ready.emit(result)
            self.frame_ready.emit(result.frame)

    @Slot(object)
    def _forward_error(self, failure: _PlaybackVideoFailure) -> None:
        if self._matches(failure.request):
            self.error_ready.emit(failure.error)

    @Slot(object)
    def _task_finished(self, task: _PlaybackVideoDecodeTask) -> None:
        if (
            not task.cancelled.is_set()
            and self._latest_request == task.request
            and not self._closed
        ):
            self.worker_finished.emit(
                PlaybackWorkerFinished(
                    generation=task.request.generation,
                    device_epoch=0,
                    kind=PlaybackWorkerKind.VIDEO,
                )
            )
        self._release_task(task)

    def _cancel_all_tasks(self) -> None:
        for task in tuple(self._tasks):
            task.cancelled.set()
            if self._thread_pool.tryTake(task):
                self._release_task(task)

    def _release_task(self, task: _PlaybackVideoDecodeTask) -> None:
        if task not in self._tasks:
            return
        task.signals.frame_ready.disconnect(self._forward_frame)
        task.signals.error_ready.disconnect(self._forward_error)
        task.signals.finished.disconnect(self._task_finished)
        self._tasks.remove(task)

    def _matches(self, request: PreviewRequest) -> bool:
        return not self._closed and self._latest_request == request


def media_dependency_available() -> bool:
    return find_spec("av") is not None


def resolve_local_media_path(
    uri: str,
    *,
    project_directory: str | PathLike[str] | None,
) -> Path:
    if not isinstance(uri, str) or not uri:
        raise _MediaDecodeError("invalid_media_uri", "Media URI must be non-empty")

    direct_path = Path(uri)
    if direct_path.is_absolute():
        return direct_path

    parsed = urlsplit(uri)
    if parsed.scheme:
        if parsed.scheme.lower() != "file":
            raise _MediaDecodeError(
                "unsupported_media_scheme",
                f"Unsupported media URI scheme: {parsed.scheme}",
            )
        if parsed.netloc not in ("", "localhost"):
            raise _MediaDecodeError(
                "unsupported_media_scheme",
                "Remote file URI authorities are not supported",
            )
        local_path = Path(url2pathname(unquote(parsed.path)))
        if not local_path.is_absolute():
            raise _MediaDecodeError(
                "invalid_media_uri",
                f"File URI is not an absolute local path: {uri}",
            )
        return local_path

    if project_directory is None:
        raise _MediaDecodeError(
            "relative_media_uri_without_project",
            "Relative media URI requires the Project JSON directory",
        )
    return Path(project_directory) / direct_path


def decode_preview_frame(
    request: PreviewRequest,
    *,
    project_directory: str | PathLike[str] | None,
) -> QtPreviewFrame:
    """Synchronously decode one frame; callers normally use RealMediaAdapter."""
    if not isinstance(request, PreviewRequest):
        raise TypeError("request must be a PreviewRequest")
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

    media_path = resolve_local_media_path(
        request.uri,
        project_directory=project_directory,
    )
    if not media_path.exists():
        raise _MediaDecodeError(
            "media_file_missing",
            f"Media file does not exist: {media_path}",
        )
    if not media_path.is_file():
        raise _MediaDecodeError(
            "media_not_file",
            f"Media path is not a file: {media_path}",
        )

    try:
        import av
    except ModuleNotFoundError as error:
        raise _MediaDecodeError(
            "media_dependency_missing",
            "PyAV is not installed. Install the desktop preview extra with "
            "python -m pip install -e \".[desktop-preview]\".",
        ) from error

    try:
        container = av.open(str(media_path), mode="r")
    except PermissionError as error:
        raise _MediaDecodeError(
            "media_access_denied",
            f"Permission denied while opening media: {media_path}",
        ) from error
    except (OSError, av.error.FFmpegError) as error:
        raise _MediaDecodeError(
            "media_open_failed",
            f"Unable to open media file {media_path}: {error}",
        ) from error

    try:
        stream = _select_bound_video_stream(container, request)
        if stream.time_base is None:
            raise _MediaDecodeError(
                "media_timing_unavailable",
                f"Video stream has no time base: {media_path}",
            )

        target_time = request.sample_time.to_fraction()
        if target_time < 0:
            raise _MediaDecodeError(
                "media_time_out_of_range",
                f"Negative sample time is not supported: {target_time}",
            )
        stream_time_base = Fraction(stream.time_base)
        start_timestamp = stream.start_time or 0
        seek_timestamp = start_timestamp + _floor_fraction(target_time / stream_time_base)
        try:
            container.seek(
                seek_timestamp,
                backward=True,
                any_frame=False,
                stream=stream,
            )
        except (OSError, av.error.FFmpegError) as error:
            raise _MediaDecodeError(
                "media_seek_failed",
                f"Unable to seek media file {media_path}: {error}",
            ) from error

        selected = None
        selected_time: Fraction | None = None
        previous = None
        previous_time: Fraction | None = None
        try:
            for frame in container.decode(stream):
                if frame.pts is None or frame.time_base is None:
                    continue
                presentation_time = (
                    Fraction(frame.pts) * Fraction(frame.time_base)
                    - Fraction(start_timestamp) * stream_time_base
                )
                if presentation_time <= target_time:
                    previous = frame
                    previous_time = presentation_time
                if presentation_time >= target_time:
                    if presentation_time == target_time or previous is None:
                        selected = frame
                        selected_time = presentation_time
                    else:
                        selected = previous
                        selected_time = previous_time
                    break
        except (OSError, av.error.FFmpegError) as error:
            raise _MediaDecodeError(
                "media_decode_failed",
                f"Unable to decode media file {media_path}: {error}",
            ) from error

        if selected is None and previous is not None:
            selected = previous
            selected_time = previous_time
        if selected is None or selected_time is None:
            raise _MediaDecodeError(
                "media_frame_unavailable",
                f"No video frame is available at sample time {target_time}: {media_path}",
            )

        image = _apply_display_transform(
            _video_frame_to_qimage(selected),
            request.display_transform,
        )
        return QtPreviewFrame(
            generation=request.generation,
            clip_id=request.clip_id,
            image=image,
            presentation_time=Time.seconds(selected_time),
            source_frame=request.source_frame,
            media_path=media_path,
        )
    finally:
        container.close()


def _video_frame_to_qimage(frame: object) -> QImage:
    rgb_frame = frame.reformat(format="rgb24")
    plane = rgb_frame.planes[0]
    image = QImage(
        bytes(plane),
        rgb_frame.width,
        rgb_frame.height,
        plane.line_size,
        QImage.Format.Format_RGB888,
    ).copy()
    if image.isNull():
        raise _MediaDecodeError(
            "media_image_conversion_failed",
            "Decoded video frame could not be converted to QImage",
        )
    return image


def _select_bound_video_stream(container: object, request: PreviewRequest) -> object:
    binding = request.binding
    if binding is None:
        raise _MediaDecodeError(
            "media_binding_missing",
            "Core video stream has no physical container binding",
        )
    stream = next(
        (
            candidate
            for candidate in container.streams
            if candidate.index == binding.container_stream_index
        ),
        None,
    )
    if stream is None:
        raise _MediaDecodeError(
            "media_binding_index_missing",
            "Bound global container stream index is absent",
        )
    if stream.type != binding.kind.value or stream.type != StreamKind.VIDEO.value:
        raise _MediaDecodeError(
            "media_binding_kind_mismatch",
            "Physical stream kind does not match the saved video binding",
        )
    if (
        binding.format_stream_id is not None
        and stream.id != binding.format_stream_id
    ):
        raise _MediaDecodeError(
            "media_binding_id_mismatch",
            "Physical format-specific stream ID does not match the saved binding",
        )
    return stream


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


def _floor_fraction(value: Fraction) -> int:
    return value.numerator // value.denominator


def _format_fraction(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


__all__ = [
    "QtPreviewFrame",
    "RealMediaAdapter",
    "decode_preview_frame",
    "media_dependency_available",
    "resolve_local_media_path",
]
