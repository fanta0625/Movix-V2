from __future__ import annotations

from dataclasses import dataclass
from os import PathLike
from pathlib import Path
from threading import Event
from typing import Callable

try:
    from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot
    from PySide6.QtMultimedia import (
        QAudioDevice,
        QAudioFormat,
        QAudioSink,
        QMediaDevices,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install the desktop preview extra with "
            'python -m pip install -e ".[desktop-preview]".'
        ) from error
    raise

from movix.app import (
    AudioDecodeRequest,
    AudioDeviceObservation,
    AudioDeviceRunState,
    PCMBlock,
    PCMBuffered,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackPortFailure,
    PlaybackWorkerFinished,
    PlaybackWorkerKind,
)
from movix.core import Time
from movix.media import (
    AudioDecodeCancelled,
    AudioOutputSpec,
    AudioSampleFormat,
    MediaError,
    PyAVAudioDecodeRequest,
    audio_sample_index_at_or_after,
    decode_audio_with_pyav,
)

from .real_media import resolve_local_media_path


@dataclass(frozen=True, slots=True)
class QtAudioFormatAttempt:
    sample_rate: int
    channel_count: int
    sample_format: str
    supported: bool


@dataclass(frozen=True, slots=True)
class QtAudioFormatSelection:
    output_spec: AudioOutputSpec
    qt_format: QAudioFormat
    attempts: tuple[QtAudioFormatAttempt, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.output_spec, AudioOutputSpec):
            raise TypeError("output_spec must be an AudioOutputSpec")
        if not isinstance(self.qt_format, QAudioFormat):
            raise TypeError("qt_format must be a QAudioFormat")
        attempts = tuple(self.attempts)
        if any(not isinstance(value, QtAudioFormatAttempt) for value in attempts):
            raise TypeError("attempts must contain QtAudioFormatAttempt values")
        object.__setattr__(self, "attempts", attempts)


def select_qt_audio_output_format(
    device: QAudioDevice | None = None,
) -> QtAudioFormatSelection:
    """Select 48k stereo Int16, then the restricted preferred format."""
    selected_device = device if device is not None else QMediaDevices.defaultAudioOutput()
    if selected_device.isNull():
        raise PlaybackPortFailure(
            PlaybackErrorKind.AUDIO_DEVICE,
            "audio_output_device_missing",
            "No default audio output device is available",
        )

    attempts: list[QtAudioFormatAttempt] = []
    preferred = _preferred_candidate(selected_device.preferredFormat())
    candidates = [_make_qt_format(48_000, 2, QAudioFormat.SampleFormat.Int16)]
    if preferred is not None and _format_key(preferred) != _format_key(candidates[0]):
        candidates.append(preferred)

    for candidate in candidates:
        supported = bool(selected_device.isFormatSupported(candidate))
        attempts.append(_format_attempt(candidate, supported=supported))
        if not supported:
            continue
        output_spec = _output_spec_from_qt(candidate)
        return QtAudioFormatSelection(output_spec, candidate, tuple(attempts))

    raise PlaybackPortFailure(
        PlaybackErrorKind.AUDIO_DEVICE,
        "audio_output_format_unsupported",
        "Neither 48 kHz stereo Int16 nor the restricted preferred format is supported",
    )


class _DecodeSignals(QObject):
    decoded = Signal(object)
    error = Signal(object)
    finished = Signal(object)


class _AudioDecodeTask(QRunnable):
    def __init__(
        self,
        request: AudioDecodeRequest,
        *,
        media_path: Path,
        block_target: Time,
    ) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.request = request
        self.media_path = media_path
        self.block_target = block_target
        self.cancelled = Event()
        self.signals = _DecodeSignals()

    @Slot()
    def run(self) -> None:
        try:
            decoded = decode_audio_with_pyav(
                _media_decode_request(
                    self.request,
                    media_path=self.media_path,
                    block_target=self.block_target,
                ),
                cancelled=self.cancelled.is_set,
            )
        except AudioDecodeCancelled:
            pass
        except MediaError as error:
            self.signals.error.emit(_playback_media_error(self.request, error))
        except Exception as error:
            self.signals.error.emit(
                PlaybackError(
                    generation=self.request.generation,
                    device_epoch=self.request.device_epoch,
                    kind=PlaybackErrorKind.MEDIA,
                    code="media_decode_failed",
                    message=f"Unexpected audio worker failure: {error}",
                )
            )
        else:
            blocks = tuple(
                PCMBlock(
                    generation=self.request.generation,
                    device_epoch=self.request.device_epoch,
                    output_start_frame=block.output_start_frame,
                    output_end_frame=block.output_end_frame,
                    payload=block.payload,
                )
                for block in decoded.blocks
            )
            self.signals.decoded.emit(
                PCMBuffered(
                    generation=self.request.generation,
                    device_epoch=self.request.device_epoch,
                    request_id=self.request.request_id,
                    timeline_range=self.request.timeline_range,
                    blocks=blocks,
                )
            )
        finally:
            self.signals.finished.emit(self)


class PyAVAudioDecoderAdapter(QObject):
    """One-worker Qt adapter implementing the app AudioDecoderPort."""

    pcm_buffered = Signal(object)
    error_ready = Signal(object)
    worker_finished = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        project_directory: str | PathLike[str] | None,
        block_target: Time = Time(1, 50),
    ) -> None:
        super().__init__(parent)
        if not isinstance(block_target, Time) or block_target <= Time.zero():
            raise ValueError("block_target must be a positive Time")
        self._project_directory = (
            None if project_directory is None else Path(project_directory)
        )
        self._block_target = block_target
        self._latest_identity: tuple[int, int, int] | None = None
        self._tasks: set[_AudioDecodeTask] = set()
        self._closed = False
        self._thread_pool = QThreadPool(self)
        self._thread_pool.setMaxThreadCount(1)

    @property
    def retained_tasks(self) -> int:
        return len(self._tasks)

    @property
    def latest_identity(self) -> tuple[int, int, int] | None:
        return self._latest_identity

    def _refresh_project_directory(
        self,
        project_directory: str | PathLike[str] | None,
    ) -> None:
        """Invalidate old-path work before rebinding the exact runtime."""
        if self._closed:
            raise RuntimeError("PyAV audio decoder adapter is closed")
        fresh = None if project_directory is None else Path(project_directory)
        if fresh == self._project_directory:
            return
        self._cancel_all_tasks()
        self._latest_identity = None
        self._project_directory = fresh

    def request(self, request: AudioDecodeRequest) -> None:
        if not isinstance(request, AudioDecodeRequest):
            raise TypeError("request must be an AudioDecodeRequest")
        self._ensure_open()
        identity = _request_identity(request)
        if identity == self._latest_identity:
            return
        self._cancel_all_tasks()
        self._latest_identity = identity
        try:
            media_path = resolve_local_media_path(
                request.uri,
                project_directory=self._project_directory,
            )
        except Exception as error:
            code = getattr(error, "code", "invalid_media_uri")
            message = getattr(error, "message", str(error))
            raise PlaybackPortFailure(
                PlaybackErrorKind.MEDIA,
                code,
                message,
            ) from error
        task = _AudioDecodeTask(
            request,
            media_path=media_path,
            block_target=self._block_target,
        )
        task.signals.decoded.connect(self._forward_decoded)
        task.signals.error.connect(self._forward_error)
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
        identity = self._latest_identity
        if identity is not None and identity[0] == generation:
            self._latest_identity = None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._latest_identity = None
        self._cancel_all_tasks()
        self._thread_pool.waitForDone(-1)
        for task in tuple(self._tasks):
            self._release_task(task)

    @Slot(object)
    def _forward_decoded(self, buffered: PCMBuffered) -> None:
        if self._matches(buffered.generation, buffered.device_epoch, buffered.request_id):
            self.pcm_buffered.emit(buffered)

    @Slot(object)
    def _forward_error(self, error: PlaybackError) -> None:
        identity = self._latest_identity
        if (
            not self._closed
            and identity is not None
            and error.generation == identity[0]
            and error.device_epoch == identity[1]
        ):
            self.error_ready.emit(error)

    @Slot(object)
    def _task_finished(self, task: _AudioDecodeTask) -> None:
        if (
            not task.cancelled.is_set()
            and self._matches(*_request_identity(task.request))
        ):
            self.worker_finished.emit(
                PlaybackWorkerFinished(
                    generation=task.request.generation,
                    device_epoch=task.request.device_epoch,
                    kind=PlaybackWorkerKind.AUDIO,
                )
            )
        self._release_task(task)

    def _cancel_all_tasks(self) -> None:
        for task in tuple(self._tasks):
            task.cancelled.set()
            if self._thread_pool.tryTake(task):
                self._release_task(task)

    def _release_task(self, task: _AudioDecodeTask) -> None:
        if task not in self._tasks:
            return
        task.signals.decoded.disconnect(self._forward_decoded)
        task.signals.error.disconnect(self._forward_error)
        task.signals.finished.disconnect(self._task_finished)
        self._tasks.remove(task)

    def _matches(self, generation: int, epoch: int, request_id: int) -> bool:
        return (
            not self._closed
            and self._latest_identity == (generation, epoch, request_id)
        )

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("PyAV audio decoder adapter is closed")


class QtAudioDeviceAdapter(QObject):
    """QAudioSink writable-QIODevice adapter exposing duration observations."""

    state_changed = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        device: QAudioDevice | None = None,
        requested_buffer_duration: Time = Time(1, 10),
        sink_factory: Callable[[QAudioDevice, QAudioFormat, QObject], QAudioSink]
        | None = None,
    ) -> None:
        super().__init__(parent)
        if (
            not isinstance(requested_buffer_duration, Time)
            or requested_buffer_duration <= Time.zero()
        ):
            raise ValueError("requested_buffer_duration must be a positive Time")
        self._device = device if device is not None else QMediaDevices.defaultAudioOutput()
        self._selection = select_qt_audio_output_format(self._device)
        self._sink_factory = sink_factory or _create_audio_sink
        self._requested_buffer_duration = requested_buffer_duration
        self._requested_buffer_bytes = _duration_bytes(
            requested_buffer_duration,
            self._selection.output_spec,
        )
        self._actual_buffer_bytes: int | None = None
        self._sink: QAudioSink | None = None
        self._io_device = None
        self._current_epoch = 0
        self._next_output_frame = 0
        self._pending: list[tuple[PCMBlock, int]] = []
        self._fatal_failure: PlaybackPortFailure | None = None
        self._closed = False
        self._pump_timer = QTimer(self)
        self._pump_timer.setInterval(5)
        self._pump_timer.timeout.connect(self._pump_pending)

    @property
    def output_spec(self) -> AudioOutputSpec:
        return self._selection.output_spec

    @property
    def format_attempts(self) -> tuple[QtAudioFormatAttempt, ...]:
        return self._selection.attempts

    @property
    def requested_buffer_bytes(self) -> int:
        return self._requested_buffer_bytes

    @property
    def actual_buffer_bytes(self) -> int | None:
        return self._actual_buffer_bytes

    @property
    def pending_bytes(self) -> int:
        return sum(len(block.payload) - offset for block, offset in self._pending)

    def reset(self, *, device_epoch: int, output_start_frame: int) -> None:
        self._ensure_open()
        _validate_epoch(device_epoch)
        _validate_frame_index(output_start_frame, field="output_start_frame")
        self._discard_sink()
        self._current_epoch = device_epoch
        self._next_output_frame = output_start_frame
        self._pending.clear()
        self._fatal_failure = None
        self._actual_buffer_bytes = None
        try:
            sink = self._sink_factory(
                self._device,
                self._selection.qt_format,
                self,
            )
            sink.setBufferSize(self._requested_buffer_bytes)
            sink.stateChanged.connect(self._on_sink_state_changed)
        except Exception as error:
            raise PlaybackPortFailure(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_open_failed",
                f"Unable to create QAudioSink: {error}",
            ) from error
        self._sink = sink

    def write(self, block: PCMBlock) -> None:
        self._ensure_open()
        self._raise_fatal()
        if not isinstance(block, PCMBlock):
            raise TypeError("block must be a PCMBlock")
        self._require_epoch(block.device_epoch)
        if block.output_start_frame != self._next_output_frame:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_discontinuity",
                "QAudioSink adapter requires continuous absolute PCM indexes",
            )
        expected_bytes = block.output_frame_count * _bytes_per_output_frame(
            self.output_spec
        )
        if len(block.payload) != expected_bytes:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_payload_invalid",
                "PCM payload length does not match its absolute frame range",
            )
        self._pending.append((block, 0))
        self._next_output_frame = block.output_end_frame
        if self._io_device is not None:
            self._pump_pending()

    def start(self, *, device_epoch: int) -> None:
        self._ensure_open()
        self._require_epoch(device_epoch)
        self._raise_fatal()
        if self._sink is None:
            raise PlaybackPortFailure(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_open_failed",
                "QAudioSink epoch has not been prepared",
            )
        if self._io_device is None:
            try:
                self._io_device = self._sink.start()
            except Exception as error:
                raise PlaybackPortFailure(
                    PlaybackErrorKind.AUDIO_DEVICE,
                    "audio_output_open_failed",
                    f"Unable to start QAudioSink: {error}",
                ) from error
            if self._io_device is None:
                raise PlaybackPortFailure(
                    PlaybackErrorKind.AUDIO_DEVICE,
                    "audio_output_open_failed",
                    "QAudioSink did not return a writable QIODevice",
                )
            self._actual_buffer_bytes = int(self._sink.bufferSize())
        self._pump_pending()
        self._pump_timer.start()
        self._raise_sink_error(allow_underrun=True)

    def suspend(self, *, device_epoch: int) -> None:
        self._require_device_operation(device_epoch)
        self._pump_timer.stop()
        self._sink.suspend()  # type: ignore[union-attr]

    def resume(self, *, device_epoch: int) -> None:
        self._require_device_operation(device_epoch)
        self._sink.resume()  # type: ignore[union-attr]
        self._pump_pending()
        self._pump_timer.start()

    def stop(self, *, device_epoch: int) -> None:
        self._require_device_operation(device_epoch)
        self._pump_timer.stop()
        self._sink.stop()  # type: ignore[union-attr]
        self._io_device = None

    def observation(self, *, device_epoch: int) -> AudioDeviceObservation:
        self._ensure_open()
        self._require_epoch(device_epoch)
        self._raise_fatal()
        if self._sink is None:
            return AudioDeviceObservation(
                device_epoch=device_epoch,
                processed_duration=Time.zero(),
                state=AudioDeviceRunState.STOPPED,
            )
        self._raise_sink_error(allow_underrun=True)
        processed_microseconds = int(self._sink.processedUSecs())
        if processed_microseconds < 0:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_clock_invalid",
                "QAudioSink returned a negative processed duration",
            )
        return AudioDeviceObservation(
            device_epoch=device_epoch,
            processed_duration=Time(processed_microseconds, 1_000_000),
            state=_audio_run_state(self._sink),
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._pump_timer.stop()
        self._discard_sink()
        self._pending.clear()

    @Slot()
    def _pump_pending(self) -> None:
        if self._closed or self._sink is None or self._io_device is None:
            return
        try:
            while self._pending:
                available = int(self._sink.bytesFree())
                if available <= 0:
                    return
                block, offset = self._pending[0]
                chunk = block.payload[offset : offset + available]
                if not chunk:
                    self._pending.pop(0)
                    continue
                written = int(self._io_device.write(chunk))
                if written < 0:
                    raise PlaybackPortFailure(
                        PlaybackErrorKind.AUDIO_DEVICE,
                        "audio_output_io_failed",
                        "QAudioSink QIODevice rejected PCM data",
                    )
                if written == 0:
                    return
                offset += written
                if offset == len(block.payload):
                    self._pending.pop(0)
                else:
                    self._pending[0] = (block, offset)
                    return
        except PlaybackPortFailure as error:
            self._fatal_failure = error
            self._pump_timer.stop()
        except Exception as error:
            self._fatal_failure = PlaybackPortFailure(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_io_failed",
                f"QAudioSink PCM pump failed: {error}",
            )
            self._pump_timer.stop()

    def _on_sink_state_changed(self) -> None:
        if self._sink is not None:
            self.state_changed.emit(_audio_run_state(self._sink))

    def _require_device_operation(self, device_epoch: int) -> None:
        self._ensure_open()
        self._require_epoch(device_epoch)
        self._raise_fatal()
        if self._sink is None:
            raise PlaybackPortFailure(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_open_failed",
                "QAudioSink epoch has not been prepared",
            )

    def _require_epoch(self, device_epoch: int) -> None:
        if device_epoch != self._current_epoch:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_device_epoch_mismatch",
                "Audio device operation used a stale epoch",
            )

    def _raise_sink_error(self, *, allow_underrun: bool) -> None:
        if self._sink is None:
            return
        name = getattr(self._sink.error(), "name", str(self._sink.error()))
        if name == "NoError" or (allow_underrun and name == "UnderrunError"):
            return
        code = {
            "OpenError": "audio_output_open_failed",
            "IOError": "audio_output_io_failed",
            "FatalError": "audio_output_fatal",
        }.get(name, "audio_output_fatal")
        raise PlaybackPortFailure(
            PlaybackErrorKind.AUDIO_DEVICE,
            code,
            f"QAudioSink reported {name}",
        )

    def _raise_fatal(self) -> None:
        if self._fatal_failure is not None:
            raise self._fatal_failure

    def _discard_sink(self) -> None:
        self._pump_timer.stop()
        if self._sink is not None:
            try:
                self._sink.reset()
            finally:
                try:
                    self._sink.stateChanged.disconnect(self._on_sink_state_changed)
                except (RuntimeError, TypeError):
                    pass
                self._sink.deleteLater()
        self._sink = None
        self._io_device = None

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Qt audio device adapter is closed")


def _media_decode_request(
    request: AudioDecodeRequest,
    *,
    media_path: Path,
    block_target: Time,
) -> PyAVAudioDecodeRequest:
    return PyAVAudioDecodeRequest(
        media_path=media_path,
        timeline_range=request.timeline_range,
        source_range=request.source_range,
        presentation_offset=request.presentation_offset,
        linked_video_presentation_offset=request.linked_video_presentation_offset,
        declared_sample_rate=request.declared_sample_rate,
        binding=request.binding,
        linked_video_binding=request.linked_video_binding,
        output_spec=request.output_spec,
        block_target=block_target,
    )


def _playback_media_error(
    request: AudioDecodeRequest,
    error: MediaError,
) -> PlaybackError:
    details = error.details
    if error.container_stream_index is not None:
        details = (*details, ("container_stream_index", str(error.container_stream_index)))
    return PlaybackError(
        generation=request.generation,
        device_epoch=request.device_epoch,
        kind=PlaybackErrorKind.MEDIA,
        code=error.code,
        message=error.message,
        details=details,
    )


def _request_identity(request: AudioDecodeRequest) -> tuple[int, int, int]:
    return request.generation, request.device_epoch, request.request_id


def _preferred_candidate(preferred: QAudioFormat) -> QAudioFormat | None:
    if preferred.sampleRate() <= 0 or preferred.channelCount() not in (1, 2):
        return None
    if preferred.sampleFormat() not in (
        QAudioFormat.SampleFormat.UInt8,
        QAudioFormat.SampleFormat.Int16,
        QAudioFormat.SampleFormat.Int32,
        QAudioFormat.SampleFormat.Float,
    ):
        return None
    return _make_qt_format(
        preferred.sampleRate(),
        preferred.channelCount(),
        preferred.sampleFormat(),
    )


def _make_qt_format(
    sample_rate: int,
    channel_count: int,
    sample_format: QAudioFormat.SampleFormat,
) -> QAudioFormat:
    value = QAudioFormat()
    value.setSampleRate(sample_rate)
    value.setChannelCount(channel_count)
    value.setSampleFormat(sample_format)
    return value


def _format_key(value: QAudioFormat) -> tuple[int, int, object]:
    return value.sampleRate(), value.channelCount(), value.sampleFormat()


def _format_attempt(
    value: QAudioFormat,
    *,
    supported: bool,
) -> QtAudioFormatAttempt:
    return QtAudioFormatAttempt(
        value.sampleRate(),
        value.channelCount(),
        getattr(value.sampleFormat(), "name", str(value.sampleFormat())),
        supported,
    )


def _output_spec_from_qt(value: QAudioFormat) -> AudioOutputSpec:
    sample_format = {
        QAudioFormat.SampleFormat.UInt8: AudioSampleFormat.UINT8,
        QAudioFormat.SampleFormat.Int16: AudioSampleFormat.INT16,
        QAudioFormat.SampleFormat.Int32: AudioSampleFormat.INT32,
        QAudioFormat.SampleFormat.Float: AudioSampleFormat.FLOAT32,
    }.get(value.sampleFormat())
    if sample_format is None:
        raise PlaybackPortFailure(
            PlaybackErrorKind.AUDIO_DEVICE,
            "audio_output_format_unsupported",
            "QAudioFormat sample format cannot be mapped to AudioOutputSpec",
        )
    return AudioOutputSpec(
        value.sampleRate(),
        value.channelCount(),
        sample_format,
    )


def _audio_run_state(sink: QAudioSink) -> AudioDeviceRunState:
    state_name = getattr(sink.state(), "name", str(sink.state()))
    return {
        "ActiveState": AudioDeviceRunState.ACTIVE,
        "SuspendedState": AudioDeviceRunState.SUSPENDED,
        "IdleState": AudioDeviceRunState.IDLE,
        "StoppedState": AudioDeviceRunState.STOPPED,
    }.get(state_name, AudioDeviceRunState.ERROR)


def _duration_bytes(duration: Time, output_spec: AudioOutputSpec) -> int:
    frames = audio_sample_index_at_or_after(duration, output_spec.sample_rate)
    return frames * _bytes_per_output_frame(output_spec)


def _bytes_per_output_frame(output_spec: AudioOutputSpec) -> int:
    bytes_per_sample = {
        AudioSampleFormat.UINT8: 1,
        AudioSampleFormat.INT16: 2,
        AudioSampleFormat.INT32: 4,
        AudioSampleFormat.FLOAT32: 4,
    }[output_spec.sample_format]
    return output_spec.channel_count * bytes_per_sample


def _validate_epoch(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("device_epoch must be a non-negative integer")


def _validate_frame_index(value: int, *, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")


def _create_audio_sink(
    device: QAudioDevice,
    audio_format: QAudioFormat,
    parent: QObject,
) -> QAudioSink:
    return QAudioSink(device, audio_format, parent)


__all__ = [
    "PyAVAudioDecoderAdapter",
    "QtAudioDeviceAdapter",
    "QtAudioFormatAttempt",
    "QtAudioFormatSelection",
    "select_qt_audio_output_format",
]
