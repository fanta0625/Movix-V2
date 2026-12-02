from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from threading import Condition, Event, Lock, Thread
from typing import Callable

try:
    from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot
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
from movix.core import (
    AudioFadeEnvelope,
    ClipAudioFade,
    ContainerStreamBinding,
    StreamKind,
    Time,
    TimeRange,
)
from movix.media import (
    AudioDecodeCancelled,
    AudioMixContribution,
    AudioMixRequest,
    AudioOutputSpec,
    AudioSampleFormat,
    MediaError,
    audio_sample_index_at_or_after,
    bytes_per_output_frame,
    decode_and_mix_audio,
    decode_audio_effects,
    decode_audio_limiter,
    encode_audio_effects,
    encode_audio_limiter,
)
from movix.media._native import load_native_module

from movix.app.audio_supply import PcmSupply, PcmSupplyLimits

from .real_media import _MediaDecodeError, local_media_path_from_target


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


_AUDIO_CLOSE_TIMEOUT_MS = 5_000

# A worker that does not stop within the bounded join is detached here so the
# Qt runtime never destroys a running QThread.  It removes itself once it
# finally returns; this is recovery bookkeeping, not a second scheduling route.
_DETACHED_AUDIO_THREADS: set[QThread] = set()


class _AudioDecodeSignals(QObject):
    pcm_buffered = Signal(object)
    error_ready = Signal(object)
    worker_finished = Signal(object)


@dataclass(frozen=True, slots=True)
class _QueuedAudioDelivery:
    """One worker result queued for the UI with its scheduling identity.

    The scheduling serial travels with the payload so the bridge can
    re-verify it with the native executor at the true delivery boundary,
    after the owning worker already called ``finish``.  Without it a queued
    PCM/error/finished result whose request was cancelled or superseded
    while it waited on the Qt event loop would still be forwarded.
    """

    serial: int
    local_failure: bool
    payload: object


class _PreviewAudioDecodeThread(QThread):
    """Thin bridge that executes the work the native scheduler selected.

    ``NativeAudioExecutor`` owns the bounded Preview audio work queue, the
    latest-wins authoritative task, generation cancellation and result
    acceptance.  This thread only waits for one work item, runs the shared
    Preview/Export DSP (``decode_and_mix_audio``) on it, and forwards the
    result the executor accepted.  It has no queue, no latest-wins rule and no
    acceptance decision of its own, so it is not a second scheduler.
    """

    def __init__(
        self,
        signals: _AudioDecodeSignals,
        block_target: Time,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._signals = signals
        self._block_target = block_target
        self._condition = Condition()
        self._executor = None
        self._module = None
        self._mixer = None
        self._device: object | None = None
        self._executor_error: Exception | None = None
        self._closed = False
        # Request-serial bookkeeping for the delivery boundary.  The native
        # executor owns scheduling and valid-task identity; these fields only
        # let the bridge reject a queued delivery whose request was cancelled,
        # replaced or closed before the UI consumed it, and give a typed
        # pre-native failure (encode/init) a cancellation/replacement/close
        # meaning without inventing a second work queue.
        self._latest_serial = 0
        self._latest_generation: int | None = None
        self._cancelled_serial: int | None = None

    def bind_device(self, device: object | None) -> None:
        """Let the decode worker supply the device from its own thread.

        The supply append is the only device call the worker makes; device I/O
        stays with the device port's writer thread and the GUI event loop is
        not involved anywhere between decode completion and consumption.
        """

        with self._condition:
            self._device = device

    @property
    def retained_tasks(self) -> int:
        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return 1 if executor.in_flight else 0

    @property
    def pending_work(self) -> int:
        with self._condition:
            executor = self._executor
        if executor is None:
            return 0
        return int(executor.pending_work)

    def submit(self, request: AudioDecodeRequest, serial: int) -> None:
        with self._condition:
            if self._closed:
                return
            previous_generation = self._latest_generation
            self._latest_serial = serial
            self._latest_generation = request.generation
            self._cancelled_serial = None
        try:
            demand = self._demand(request)
            executor = self._ensure_executor()
        except Exception as error:
            # The request never became a native work item, so no Rust task
            # identity exists for it.  Revoke any older native work (the
            # executor's current generation is the previously submitted one)
            # and deliver the typed failure through the bridge's own
            # request-serial boundary.
            with self._condition:
                executor = self._executor
            if executor is not None and previous_generation is not None:
                executor.cancel(previous_generation)
            self._defer_failure(request, serial, error)
            return
        executor.submit(demand, serial)

    def cancel(self, generation: int) -> None:
        with self._condition:
            if self._closed:
                return
            if self._latest_generation == generation:
                self._cancelled_serial = self._latest_serial
            executor = self._executor
        if executor is not None:
            executor.cancel(generation)

    def is_request_current(self, serial: int) -> bool:
        """Whether a request that never reached the executor is still live.

        Used for the typed encode/init failure path, where no native task
        identity exists and the bridge's own request serial is the only
        acceptance authority.
        """
        with self._condition:
            return (
                not self._closed
                and serial == self._latest_serial
                and serial != self._cancelled_serial
            )

    def is_delivery_accepted(self, serial: int) -> bool:
        """Re-verify a native result with the scheduling owner at delivery.

        ``NativeAudioExecutor`` owns the valid task identity; this asks it
        again at the boundary where the UI actually consumes the queued
        result.  The bridge serial is checked first so a delivery whose
        request was cancelled or replaced (including by a later request that
        failed to encode) can never be accepted merely because the native
        executor had not yet observed it.
        """
        with self._condition:
            if self._closed or serial != self._latest_serial:
                return False
            if serial == self._cancelled_serial:
                return False
            executor = self._executor
        if executor is None:
            return False
        return bool(executor.is_current(serial))

    def request_close(self) -> None:
        with self._condition:
            self._closed = True
            executor = self._executor
        if executor is not None:
            executor.close()

    def run(self) -> None:
        try:
            executor = self._ensure_executor()
            self._ensure_mixer()
        except Exception:
            return
        try:
            while True:
                work = executor.acquire_work()
                if work is None:
                    break
                self._execute(executor, work)
        finally:
            self._close_mixer()

    def _execute(self, executor, work) -> None:
        demand = work.demand
        serial = work.serial
        try:
            mix_request = _mix_request_from_demand(demand)
            mixed = decode_and_mix_audio(
                mix_request,
                cancelled=lambda: not executor.is_current(serial),
                mixer=self._mixer,
            )
        except AudioDecodeCancelled:
            executor.finish(serial)
            return
        except MediaError as error:
            if executor.finish(serial):
                self._signals.error_ready.emit(
                    _QueuedAudioDelivery(
                        serial,
                        False,
                        _playback_media_error(
                            demand.generation,
                            demand.device_epoch,
                            error,
                        ),
                    )
                )
                self._emit_finished(demand, serial)
            return
        except Exception as error:
            if executor.finish(serial):
                self._signals.error_ready.emit(
                    _QueuedAudioDelivery(
                        serial,
                        False,
                        PlaybackError(
                            generation=demand.generation,
                            device_epoch=demand.device_epoch,
                            kind=PlaybackErrorKind.MEDIA,
                            code="media_decode_failed",
                            message=f"Unexpected audio worker failure: {error}",
                        ),
                    )
                )
                self._emit_finished(demand, serial)
            return
        if not executor.finish(serial):
            return
        try:
            self._supply_device(demand, mixed.blocks)
        except Exception as error:
            if isinstance(error, PlaybackPortFailure):
                kind, code, message = error.kind, error.code, error.message
            else:
                kind = PlaybackErrorKind.PLAYBACK
                code = "preview_playback_audio_worker_exception"
                message = "Unexpected audio output failure"
            self._signals.error_ready.emit(
                _QueuedAudioDelivery(
                    serial,
                    False,
                    PlaybackError(
                        generation=demand.generation,
                        device_epoch=demand.device_epoch,
                        kind=kind,
                        code=code,
                        message=message,
                    ),
                )
            )
            self._emit_finished(demand, serial)
            return
        blocks = tuple(
            PCMBlock(
                generation=demand.generation,
                device_epoch=demand.device_epoch,
                output_start_frame=block.output_start_frame,
                output_end_frame=block.output_end_frame,
                payload=block.payload,
                meter_peaks=block.meter_peaks,
            )
            for block in mixed.blocks
        )
        self._signals.pcm_buffered.emit(
            _QueuedAudioDelivery(
                serial,
                False,
                PCMBuffered(
                    generation=demand.generation,
                    device_epoch=demand.device_epoch,
                    request_id=demand.request_id,
                    timeline_range=mixed.timeline_range,
                    blocks=blocks,
                ),
            )
        )
        self._emit_finished(demand, serial)

    def _supply_device(self, demand: object, mixed_blocks: object) -> None:
        with self._condition:
            device = self._device
        if device is None:
            return
        for block in mixed_blocks:
            try:
                device.write(
                    PCMBlock(
                        generation=demand.generation,
                        device_epoch=demand.device_epoch,
                        output_start_frame=block.output_start_frame,
                        output_end_frame=block.output_end_frame,
                        payload=block.payload,
                        meter_peaks=block.meter_peaks,
                    )
                )
            except PlaybackPortFailure as error:
                # A seek/reset that landed while this window was decoding makes
                # the write stale, not failed: the new epoch already dropped the
                # queue and the result is discarded without sound.
                if error.code in (
                    "playback_device_epoch_mismatch",
                    "playback_buffer_identity_mismatch",
                    "playback_buffer_supply_closed",
                ):
                    return
                raise

    def _emit_finished(self, demand, serial: int) -> None:
        self._signals.worker_finished.emit(
            _QueuedAudioDelivery(
                serial,
                False,
                PlaybackWorkerFinished(
                    generation=demand.generation,
                    device_epoch=demand.device_epoch,
                    kind=PlaybackWorkerKind.AUDIO,
                ),
            )
        )

    def _demand(self, request: AudioDecodeRequest) -> object:
        module = self._module
        if module is None:
            module = load_native_module()
            self._module = module
        return _encode_native_audio_demand(module, request, self._block_target)

    def _ensure_mixer(self):
        """Create the worker-thread-owned decode session owner.

        The mixer lives for the whole worker lifetime so consecutive chunks of
        the same source reuse one open container; it is released on the same
        thread when the worker exits.  ``run`` is the only caller.
        """
        if self._mixer is None:
            self._mixer = load_native_module().NativeAudioMixer()
        return self._mixer

    def _close_mixer(self) -> None:
        mixer = self._mixer
        self._mixer = None
        if mixer is not None:
            try:
                mixer.close()
            except Exception:
                pass

    def _ensure_executor(self):
        with self._condition:
            if self._executor is not None:
                return self._executor
            if self._executor_error is not None:
                raise self._executor_error
            try:
                self._executor = load_native_module().NativeAudioExecutor()
            except Exception as error:
                self._executor_error = error
                raise
            if self._closed:
                # `request_close` ran before the executor existed; close it now
                # so a worker that starts later never waits forever.
                self._executor.close()
            return self._executor

    def _defer_failure(
        self,
        request: AudioDecodeRequest,
        serial: int,
        error: Exception,
    ) -> None:
        code = getattr(error, "code", "media_decode_failed")
        message = getattr(error, "message", str(error))

        def deliver() -> None:
            if not self.is_request_current(serial):
                return
            self._signals.error_ready.emit(
                _QueuedAudioDelivery(
                    serial,
                    True,
                    PlaybackError(
                        generation=request.generation,
                        device_epoch=request.device_epoch,
                        kind=PlaybackErrorKind.MEDIA,
                        code=code,
                        message=message,
                    ),
                )
            )
            self._signals.worker_finished.emit(
                _QueuedAudioDelivery(
                    serial,
                    True,
                    PlaybackWorkerFinished(
                        generation=request.generation,
                        device_epoch=request.device_epoch,
                        kind=PlaybackWorkerKind.AUDIO,
                    ),
                )
            )

        QTimer.singleShot(0, deliver)


class PyAVAudioDecoderAdapter(QObject):
    """Bridge from ``AudioDecoderPort`` to the native audio scheduler.

    The class name is historical: the shared DSP it executes is the Rust
    ``movix._native.NativeAudioMixer`` (decode/resample/mix), while the Preview
    work queue, latest-wins selection, cancellation and result acceptance live
    in ``movix._native.NativeAudioExecutor``.
    """

    pcm_buffered = Signal(object)
    error_ready = Signal(object)
    worker_finished = Signal(object)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        block_target: Time = Time(1, 50),
    ) -> None:
        super().__init__(parent)
        if not isinstance(block_target, Time) or block_target <= Time.zero():
            raise ValueError("block_target must be a positive Time")
        self._block_target = block_target
        self._latest_serial = 0
        self._closed = False
        self._signals = _AudioDecodeSignals()
        self._thread = _PreviewAudioDecodeThread(self._signals, block_target)
        self._signals.pcm_buffered.connect(self._forward_pcm_buffered)
        self._signals.error_ready.connect(self._forward_error_ready)
        self._signals.worker_finished.connect(self._forward_worker_finished)
        self._thread.start()

    @property
    def retained_tasks(self) -> int:
        return self._thread.retained_tasks

    @property
    def pending_work(self) -> int:
        return self._thread.pending_work

    def bind_device(self, device: object | None) -> None:
        """Let this worker supply the audio device from its own thread."""

        self._thread.bind_device(device)
        if not self._closed:
            self._thread.start()

    def request(self, request: AudioDecodeRequest) -> None:
        if not isinstance(request, AudioDecodeRequest):
            raise TypeError("request must be an AudioDecodeRequest")
        self._ensure_open()
        self._latest_serial += 1
        self._thread.submit(request, self._latest_serial)

    def cancel(self, *, generation: int) -> None:
        if self._closed:
            return
        self._thread.cancel(generation)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for signal, slot in (
            (self._signals.pcm_buffered, self._forward_pcm_buffered),
            (self._signals.error_ready, self._forward_error_ready),
            (self._signals.worker_finished, self._forward_worker_finished),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self._thread.request_close()
        if not self._thread.wait(_AUDIO_CLOSE_TIMEOUT_MS):
            _retain_detached_thread(self._thread)

    @Slot(object)
    def _forward_pcm_buffered(self, delivery: _QueuedAudioDelivery) -> None:
        if not self._delivery_is_current(delivery):
            return
        self.pcm_buffered.emit(delivery.payload)

    @Slot(object)
    def _forward_error_ready(self, delivery: _QueuedAudioDelivery) -> None:
        if not self._delivery_is_current(delivery):
            return
        self.error_ready.emit(delivery.payload)

    @Slot(object)
    def _forward_worker_finished(
        self,
        delivery: _QueuedAudioDelivery,
    ) -> None:
        if not self._delivery_is_current(delivery):
            return
        self.worker_finished.emit(delivery.payload)

    def _delivery_is_current(self, delivery: _QueuedAudioDelivery) -> bool:
        """Accept a queued result only while its identity is still valid.

        Native results are re-checked with ``NativeAudioExecutor`` (the
        scheduling owner); a typed failure that never reached the executor is
        checked against the bridge's request serial instead.  This runs at
        the point the UI consumes the result, not when the worker produced
        it, so a cancel/supersede/close that lands in between is honored.
        """
        if self._closed:
            return False
        if delivery.local_failure:
            return self._thread.is_request_current(delivery.serial)
        return self._thread.is_delivery_accepted(delivery.serial)

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("PyAV audio decoder adapter is closed")


def _retain_detached_thread(thread: QThread) -> None:
    _DETACHED_AUDIO_THREADS.add(thread)
    thread.finished.connect(lambda: _DETACHED_AUDIO_THREADS.discard(thread))


class _PcmWriterThread(Thread):
    """Pushes supplied PCM into the platform ring buffer off the GUI thread.

    The Qt push-mode device returned by ``QAudioSink.start()`` is a wait-free
    single-producer ring buffer (Qt 6.11 ``QIODeviceRingBufferWriter``): the
    audio thread consumes it and the producer only appends bytes, so the feed
    is safe from a dedicated thread and no longer depends on the GUI event
    loop.  The writer stops being the only owner the moment ``stop``/``reset``
    is requested; the adapter joins it before it touches the sink again.
    """

    def __init__(
        self,
        *,
        supply: PcmSupply,
        sink: QAudioSink,
        io_device: object,
        on_failure: Callable[[PlaybackPortFailure], None],
    ) -> None:
        super().__init__(name="movix-preview-pcm-writer", daemon=True)
        self._supply = supply
        self._sink = sink
        self._io_device = io_device
        self._on_failure = on_failure
        self._stop_event = Event()
        self.written_bytes = 0

    def stop(self) -> None:
        self._stop_event.set()
        if self.is_alive():
            self.join(timeout=1.0)

    def run(self) -> None:
        while not self._stop_event.is_set():
            if not self._supply.wait_for_data(0.005):
                continue
            if self._stop_event.is_set():
                return
            try:
                free = int(self._sink.bytesFree())
            except Exception as error:  # noqa: BLE001 - typed below
                self._fail(
                    f"Unable to query audio device free space: {error}"
                )
                return
            if free <= 0:
                self._stop_event.wait(0.002)
                continue
            try:
                written = self._supply.write_into(
                    lambda view: int(self._io_device.write(bytes(view)))
                )
            except PlaybackPortFailure as error:
                self._on_failure(error)
                return
            except Exception as error:  # noqa: BLE001 - typed below
                self._fail(f"QAudioSink PCM pump failed: {error}")
                return
            self.written_bytes += written

    def _fail(self, message: str) -> None:
        self._on_failure(
            PlaybackPortFailure(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_io_failed",
                message,
            )
        )


class QtAudioDeviceAdapter(QObject):
    """QAudioSink adapter fed by a dedicated writer thread.

    ``write`` only appends to a bounded, thread-safe :class:`PcmSupply`; the
    actual device I/O happens in ``_PcmWriterThread``, so a blocked GUI event
    loop (frame present, modal work) cannot starve the audio device.  Epoch,
    continuity and stale-block rules are enforced by the supply before a byte
    reaches the sink.
    """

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
        self._supply: PcmSupply | None = None
        self._writer: _PcmWriterThread | None = None
        # Bounded queue: the one high-watermark window plus the device ring,
        # with headroom so a larger sink buffer can be measured without the
        # producer tripping the bound.  Still a fixed byte cap per epoch.
        self._supply_bytes = max(
            _duration_bytes(Time(3, 4), self._selection.output_spec),
            6 * self._requested_buffer_bytes,
        )
        self._failure_lock = Lock()
        self._fatal_failure: PlaybackPortFailure | None = None
        self._closed = False

    @property
    def output_spec(self) -> AudioOutputSpec:
        return self._selection.output_spec

    @property
    def accepts_worker_pcm(self) -> bool:
        """The decode worker supplies this port from its own thread."""

        return True

    def supplied_frames(self, *, device_epoch: int) -> int | None:
        """Absolute frame the worker has appended for this device epoch.

        A query, not a device operation: a stale epoch simply has no cursor.
        """

        if device_epoch != self._current_epoch:
            return None
        supply = self._supply
        if supply is None:
            return None
        return supply.next_frame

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
        supply = self._supply
        return 0 if supply is None else supply.queued_bytes

    def reset(self, *, device_epoch: int, output_start_frame: int) -> None:
        self._ensure_open()
        _validate_epoch(device_epoch)
        _validate_frame_index(output_start_frame, field="output_start_frame")
        self._stop_writer()
        self._discard_sink()
        self._current_epoch = device_epoch
        self._fatal_failure = None
        self._actual_buffer_bytes = None
        self._supply = PcmSupply(
            output_spec=self.output_spec,
            limits=PcmSupplyLimits(self._supply_bytes),
        )
        self._supply.reset(
            device_epoch=device_epoch,
            output_start_frame=output_start_frame,
        )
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
        """Append one decoded block; safe to call from the decode worker."""

        self._ensure_open()
        self._raise_fatal()
        if not isinstance(block, PCMBlock):
            raise TypeError("block must be a PCMBlock")
        self._require_epoch(block.device_epoch)
        supply = self._supply
        if supply is None:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_supply_missing",
                "PCM supply is not prepared for the current device epoch",
            )
        supply.enqueue((block,))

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
        # Prime the ring before the transport observes the device: starting a
        # push-mode sink with an empty ring reports Idle, which the master
        # clock would read as an underrun before the writer thread's first
        # wakeup.  One synchronous fill removes that window.
        self._prime_ring()
        self._start_writer()
        self._raise_sink_error(allow_underrun=True)

    def suspend(self, *, device_epoch: int) -> None:
        self._require_device_operation(device_epoch)
        self._stop_writer()
        self._sink.suspend()  # type: ignore[union-attr]

    def resume(self, *, device_epoch: int) -> None:
        self._require_device_operation(device_epoch)
        self._sink.resume()  # type: ignore[union-attr]
        self._prime_ring()
        self._start_writer()

    def stop(self, *, device_epoch: int) -> None:
        self._require_device_operation(device_epoch)
        self._stop_writer()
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
        self._stop_writer()
        self._discard_sink()
        supply = self._supply
        if supply is not None:
            supply.close()
        self._supply = None

    def _prime_ring(self) -> None:
        supply = self._supply
        sink = self._sink
        io_device = self._io_device
        if supply is None or sink is None or io_device is None:
            return
        try:
            if int(sink.bytesFree()) <= 0:
                return
            supply.write_into(lambda view: int(io_device.write(bytes(view))))
        except PlaybackPortFailure as error:
            self._record_failure(error)
        except Exception as error:  # noqa: BLE001 - typed below
            self._record_failure(
                PlaybackPortFailure(
                    PlaybackErrorKind.AUDIO_DEVICE,
                    "audio_output_io_failed",
                    f"QAudioSink priming failed: {error}",
                )
            )

    def _start_writer(self) -> None:
        if self._writer is not None:
            return
        supply = self._supply
        sink = self._sink
        if supply is None or sink is None or self._io_device is None:
            return
        writer = _PcmWriterThread(
            supply=supply,
            sink=sink,
            io_device=self._io_device,
            on_failure=self._record_failure,
        )
        self._writer = writer
        writer.start()

    def _stop_writer(self) -> None:
        writer = self._writer
        self._writer = None
        if writer is not None:
            writer.stop()

    def _record_failure(self, failure: PlaybackPortFailure) -> None:
        with self._failure_lock:
            if self._fatal_failure is None:
                self._fatal_failure = failure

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
        with self._failure_lock:
            failure = self._fatal_failure
        if failure is not None:
            raise failure

    def _discard_sink(self) -> None:
        self._stop_writer()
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


def _encode_native_audio_demand(
    module: object,
    request: AudioDecodeRequest,
    block_target: Time,
) -> object:
    """Encode one AudioDecodeRequest as a pure native audio demand value."""

    contributions = []
    for contribution in request.contributions:
        binding = contribution.binding
        if binding is None or binding.kind is not StreamKind.AUDIO:
            raise _MediaDecodeError(
                "media_binding_kind_mismatch",
                "Preview audio binding is not an exact audio stream",
            )
        media_path = local_media_path_from_target(contribution.media_target)
        source_start = contribution.source_range.start.to_fraction()
        source_duration = contribution.source_range.duration.to_fraction()
        first_pts = contribution.physical_first_presentation_time.to_fraction()
        fade = contribution.fade
        fade_values = (
            None
            if fade is None
            else (
                fade.fade.fade_in.value,
                fade.fade.fade_in.timescale,
                fade.fade.fade_out.value,
                fade.fade.fade_out.timescale,
                fade.clip_range.start.value,
                fade.clip_range.start.timescale,
                fade.clip_range.duration.value,
                fade.clip_range.duration.timescale,
            )
        )
        contributions.append(
            module.NativeAudioContribution(
                track_id=contribution.track_id,
                level_db_num=contribution.level_db.numerator,
                level_db_den=contribution.level_db.denominator,
                channels=contribution.channels,
                fade=fade_values,
                element_id=contribution.element_id,
                effects=encode_audio_effects(contribution.effects),
                clip_id=contribution.clip_id,
                asset_id=contribution.asset_id,
                stream_id=contribution.stream_id,
                media_path=str(media_path),
                source_start_num=source_start.numerator,
                source_start_den=source_start.denominator,
                source_duration_num=source_duration.numerator,
                source_duration_den=source_duration.denominator,
                physical_first_presentation_time_num=first_pts.numerator,
                physical_first_presentation_time_den=first_pts.denominator,
                source_sample_rate=contribution.source_sample_rate,
                binding_kind=binding.kind.value,
                container_stream_index=binding.container_stream_index,
                format_stream_id=binding.format_stream_id,
                speed=(
                    contribution.speed.numerator,
                    contribution.speed.denominator,
                ),
            )
        )
    timeline_start = request.timeline_range.start.to_fraction()
    timeline_duration = request.timeline_range.duration.to_fraction()
    block = block_target.to_fraction()
    return module.NativeAudioDemand(
        generation=request.generation,
        device_epoch=request.device_epoch,
        request_id=request.request_id,
        timeline_id=request.timeline_id,
        timeline_start_num=timeline_start.numerator,
        timeline_start_den=timeline_start.denominator,
        timeline_duration_num=timeline_duration.numerator,
        timeline_duration_den=timeline_duration.denominator,
        output_sample_rate=request.output_spec.sample_rate,
        output_channel_count=request.output_spec.channel_count,
        output_sample_format=request.output_spec.sample_format.value,
        block_target_num=block.numerator,
        block_target_den=block.denominator,
        contributions=contributions,
        limiter=encode_audio_limiter(request.limiter),
    )


def _mix_request_from_demand(demand: object) -> AudioMixRequest:
    """Rebuild the shared DSP request from a native audio work demand."""

    return AudioMixRequest(
        timeline_range=TimeRange(
            _time_from_rational(
                demand.timeline_start_num,
                demand.timeline_start_den,
            ),
            _time_from_rational(
                demand.timeline_duration_num,
                demand.timeline_duration_den,
            ),
        ),
        output_spec=AudioOutputSpec(
            demand.output_sample_rate,
            demand.output_channel_count,
            AudioSampleFormat(demand.output_sample_format),
        ),
        contributions=tuple(
            AudioMixContribution(
                track_id=contribution.track_id,
                level_db=Fraction(
                    contribution.level_db_num, contribution.level_db_den,
                ),
                channels=contribution.channels,
                clip_id=contribution.clip_id,
                element_id=contribution.element_id,
                effects=decode_audio_effects(contribution.effects),
                fade=(
                    None
                    if contribution.fade is None
                    else AudioFadeEnvelope(
                        fade=ClipAudioFade(
                            Time(contribution.fade[0], contribution.fade[1]),
                            Time(contribution.fade[2], contribution.fade[3]),
                        ),
                        clip_range=TimeRange(
                            Time(contribution.fade[4], contribution.fade[5]),
                            Time(contribution.fade[6], contribution.fade[7]),
                        ),
                    )
                ),
                media_path=Path(contribution.media_path),
                speed=Fraction(contribution.speed[0], contribution.speed[1]),
                source_range=TimeRange(
                    _time_from_rational(
                        contribution.source_start_num,
                        contribution.source_start_den,
                    ),
                    _time_from_rational(
                        contribution.source_duration_num,
                        contribution.source_duration_den,
                    ),
                ),
                binding=ContainerStreamBinding(
                    contribution.container_stream_index,
                    StreamKind(contribution.binding_kind),
                    contribution.format_stream_id,
                ),
                physical_first_presentation_time=_time_from_rational(
                    contribution.physical_first_presentation_time_num,
                    contribution.physical_first_presentation_time_den,
                ),
                source_sample_rate=contribution.source_sample_rate,
            )
            for contribution in demand.contributions
        ),
        block_target=_time_from_rational(
            demand.block_target_num,
            demand.block_target_den,
        ),
        limiter=decode_audio_limiter(demand.limiter),
    )


def _time_from_rational(num: int, den: int) -> Time:
    return Time(num, den)


def _playback_media_error(
    generation: int,
    device_epoch: int,
    error: MediaError,
) -> PlaybackError:
    details = error.details
    if error.container_stream_index is not None:
        details = (
            *details,
            ("container_stream_index", str(error.container_stream_index)),
        )
    return PlaybackError(
        generation=generation,
        device_epoch=device_epoch,
        kind=PlaybackErrorKind.MEDIA,
        code=error.code,
        message=error.message,
        details=details,
    )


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
    return frames * bytes_per_output_frame(output_spec)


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
