"""Qt microphone capture and candidate audition adapters (``AUD-UC-002``).

Owner: ``movix.ui.qt``. These two adapters are the only place that touches a
Qt Multimedia **input** device:

* :class:`QtVoiceoverCapturePort` implements the Qt-free
  ``movix.app.voiceover.VoiceoverCapturePort`` boundary: it lists real input
  devices, opens exactly the device the user selected with 16-bit PCM, and
  pushes the captured bytes back through Qt signals. It owns no recording
  state, no candidate file and no Project state; the app owner decides when a
  capture starts, which chunks are still current, and what happens to the
  bytes.
* :class:`QtVoiceoverAudition` plays one already-recorded candidate through
  ``QAudioSink`` so the user can audition it before adding it. PCM comes from
  the app owner's own WAV reader, so audition never becomes a second decode
  path for Project media and never writes Project state.

Neither adapter knows about Assets, Timeline, history or dirty state, and
neither may be imported from ``movix.app``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

try:
    from PySide6.QtCore import QObject, QTimer, Signal
    from PySide6.QtMultimedia import (
        QAudio,
        QAudioDevice,
        QAudioFormat,
        QAudioSink,
        QAudioSource,
        QMediaDevices,
    )
except ModuleNotFoundError as error:  # pragma: no cover - import guard
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install the desktop preview extra with "
            'python -m pip install -e ".[desktop-preview]".'
        ) from error
    raise

from movix.app.voiceover import (
    VoiceoverDevice,
    VoiceoverFormat,
    VoiceoverRecordingError,
)

#: Codes reported through ``capture_failed`` so the app owner can keep a typed
#: failure instead of parsing an adapter message.
VOICEOVER_DEVICE_MISSING = "voiceover_device_missing"
VOICEOVER_DEVICE_LOST = "voiceover_device_lost"
VOICEOVER_FORMAT_UNSUPPORTED = "voiceover_format_unsupported"
VOICEOVER_CAPTURE_UNAVAILABLE = "voiceover_capture_unavailable"
VOICEOVER_AUDIO_UNAVAILABLE = "voiceover_audio_unavailable"

_CAPTURE_POLL_MS = 40
_AUDITION_POLL_MS = 20
_AUDITION_CHUNK_BYTES = 16_384


class _AudioReader(Protocol):
    def read(self, max_bytes: int) -> bytes: ...

    def frames_remaining(self) -> int: ...

    def close(self) -> None: ...


def _device_key(device: QAudioDevice) -> str:
    """Stable string key for one Qt input device."""

    raw = bytes(device.id())
    if raw:
        return raw.decode("utf-8", "replace")
    return device.description()


def _make_qt_format(
    sample_rate: int,
    channel_count: int,
    sample_format: QAudioFormat.SampleFormat,
) -> QAudioFormat:
    audio_format = QAudioFormat()
    audio_format.setSampleRate(sample_rate)
    audio_format.setChannelCount(channel_count)
    audio_format.setSampleFormat(sample_format)
    return audio_format


def select_qt_audio_input_format(device: QAudioDevice) -> QAudioFormat:
    """Select the PCM format this recorder writes: 16-bit at the device rate.

    Movix records 16-bit PCM because that is what the candidate WAV stores, so a
    device that cannot accept it at its own preferred rate/channel count is a
    typed failure instead of a silent conversion layer.
    """

    preferred = device.preferredFormat()
    candidates = [
        _make_qt_format(
            preferred.sampleRate() or 48_000,
            preferred.channelCount() or 1,
            QAudioFormat.SampleFormat.Int16,
        ),
        _make_qt_format(48_000, 1, QAudioFormat.SampleFormat.Int16),
        _make_qt_format(48_000, 2, QAudioFormat.SampleFormat.Int16),
    ]
    for candidate in candidates:
        if device.isFormatSupported(candidate):
            return candidate
    raise VoiceoverRecordingError(
        VOICEOVER_FORMAT_UNSUPPORTED,
        "The recording device does not accept 16-bit PCM",
    )


class QtVoiceoverCapturePort(QObject):
    """Real microphone adapter behind the app's capture port boundary.

    Every delivery carries the capture identity the app owner minted for the
    take it opened, so a chunk or failure that arrives after the take was
    stopped, discarded or superseded is identifiable and rejected by the
    recorder instead of being attributed to the next take.
    """

    pcm_available = Signal(int, bytes)
    capture_failed = Signal(int, str, str)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        source_factory: Callable[[QAudioDevice, QAudioFormat], QAudioSource]
        | None = None,
        devices_provider: Callable[[], list[QAudioDevice]] | None = None,
    ) -> None:
        super().__init__(parent)
        self._source_factory = source_factory or (
            lambda device, audio_format: QAudioSource(
                device, audio_format, self
            )
        )
        self._devices_provider = devices_provider or QMediaDevices.audioInputs
        self._source: QAudioSource | None = None
        self._io_device = None
        self._device: QAudioDevice | None = None
        self._capture_id: int | None = None
        # The signal connection of the running capture, bound to that source
        # and that capture identity. Queued deliveries are verified against
        # these, never against whatever the adapter happens to be running now.
        self._state_handler: Callable[..., None] | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(_CAPTURE_POLL_MS)
        self._timer.timeout.connect(self._poll)

    # -- app port ---------------------------------------------------------

    def devices(self) -> tuple[VoiceoverDevice, ...]:
        devices: list[VoiceoverDevice] = []
        seen: set[str] = set()
        for index, device in enumerate(self._devices_provider()):
            if device.isNull():
                continue
            key = _device_key(device)
            if not key or key in seen:
                key = f"{key or 'input'}-{index}"
            seen.add(key)
            description = device.description() or key
            devices.append(VoiceoverDevice(key=key, name=description))
        return tuple(devices)

    def open(self, device_key: str, capture_id: int) -> VoiceoverFormat:
        if isinstance(capture_id, bool) or not isinstance(capture_id, int):
            raise TypeError("capture_id must be an integer")
        if capture_id <= 0:
            raise ValueError("capture_id must be positive")
        self.close()
        device = next(
            (
                item
                for item in self._devices_provider()
                if not item.isNull() and _device_key(item) == device_key
            ),
            None,
        )
        if device is None:
            raise VoiceoverRecordingError(
                VOICEOVER_DEVICE_MISSING,
                "The selected recording device is no longer available",
            )
        audio_format = select_qt_audio_input_format(device)
        try:
            source = self._source_factory(device, audio_format)
        except Exception as error:  # pragma: no cover - driver specific
            raise VoiceoverRecordingError(
                VOICEOVER_CAPTURE_UNAVAILABLE,
                f"Unable to create the audio input: {error}",
            ) from error
        source.setBufferSize(
            audio_format.bytesForDuration(200_000)
        )

        def on_source_state(
            state: object,
            *,
            owned_source: QAudioSource = source,
            owned_capture_id: int = capture_id,
        ) -> None:
            self._on_source_state(owned_source, owned_capture_id, state)

        source.stateChanged.connect(on_source_state)
        self._state_handler = on_source_state
        try:
            io_device = source.start()
        except Exception as error:  # pragma: no cover - driver specific
            self._detach_source(source)
            raise VoiceoverRecordingError(
                VOICEOVER_CAPTURE_UNAVAILABLE,
                f"Unable to start the audio input: {error}",
            ) from error
        if io_device is None:
            self._detach_source(source)
            raise VoiceoverRecordingError(
                VOICEOVER_CAPTURE_UNAVAILABLE,
                "The audio input could not be started",
            )
        self._source = source
        self._io_device = io_device
        self._device = device
        self._capture_id = capture_id
        self._timer.start()
        return VoiceoverFormat(
            sample_rate=audio_format.sampleRate(),
            channel_count=audio_format.channelCount(),
        )

    def close(self) -> None:
        """Stop delivery. Idempotent: the app owner closes on every ending."""

        self._timer.stop()
        source = self._source
        self._source = None
        self._io_device = None
        self._device = None
        self._capture_id = None
        if source is None:
            self._state_handler = None
            return
        self._detach_source(source)

    # -- capture pump -----------------------------------------------------

    def _poll(self) -> None:
        io_device = self._io_device
        source = self._source
        capture_id = self._capture_id
        if io_device is None or source is None or capture_id is None:
            return
        try:
            chunk = bytes(io_device.readAll())
        except RuntimeError as error:  # pragma: no cover - device teardown
            self._fail(
                capture_id,
                VOICEOVER_DEVICE_LOST,
                f"Audio input read failed: {error}",
            )
            return
        if chunk and self._source is source and self._capture_id == capture_id:
            self.pcm_available.emit(capture_id, chunk)

    def _on_source_state(
        self,
        source: QAudioSource,
        capture_id: int,
        state: object,
    ) -> None:
        """Handle one state event **of the capture that produced it**.

        A device event can be queued before the take is closed and delivered
        afterwards. Disconnecting on close is cleanup, not a cancellation
        guarantee, so the original ``(source, capture_id)`` pair is verified
        here: an event from a finished or superseded capture is dropped instead
        of being relabelled with whatever take is running now.
        """

        if self._source is not source or self._capture_id != capture_id:
            return
        if state in (QAudio.State.StoppedState, QAudio.State.SuspendedState):
            self._fail(
                capture_id,
                VOICEOVER_DEVICE_LOST,
                "The recording device stopped delivering audio",
            )

    def _detach_source(self, source: QAudioSource) -> None:
        """Stop and release one source; safe for a partially started capture."""

        handler = self._state_handler
        self._state_handler = None
        try:
            if handler is not None:
                source.stateChanged.disconnect(handler)
        except (RuntimeError, TypeError):  # pragma: no cover - already detached
            pass
        try:
            source.stop()
        finally:
            source.deleteLater()

    def _fail(self, capture_id: int, code: str, message: str) -> None:
        self._timer.stop()
        if self._capture_id != capture_id:
            # The take changed between the event and its delivery.
            return
        self.capture_failed.emit(capture_id, code, message)


class QtVoiceoverAudition(QObject):
    """Play one finished candidate through the default audio output."""

    finished = Signal()
    failed = Signal(str, str)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        device: QAudioDevice | None = None,
        sink_factory: Callable[
            [QAudioDevice, QAudioFormat, QObject], QAudioSink
        ]
        | None = None,
    ) -> None:
        super().__init__(parent)
        self._device = (
            device
            if device is not None
            else QMediaDevices.defaultAudioOutput()
        )
        self._sink_factory = sink_factory or (
            lambda output_device, audio_format, owner: QAudioSink(
                output_device, audio_format, owner
            )
        )
        self._sink: QAudioSink | None = None
        self._io_device = None
        self._reader: _AudioReader | None = None
        # PCM the sink accepted a partial write of, plus the whole frames the
        # reader produced but the sink has not taken yet. Nothing here is ever
        # dropped: a short or zero ``write`` only defers the remainder.
        self._pending = b""
        self._draining = False
        self._drain_target_bytes = 1
        self._bytes_per_frame = 1
        self._chunk_bytes = _AUDITION_CHUNK_BYTES
        self._timer = QTimer(self)
        self._timer.setInterval(_AUDITION_POLL_MS)
        self._timer.timeout.connect(self._pump)

    @property
    def playing(self) -> bool:
        return self._sink is not None

    def start(
        self, audio_format: VoiceoverFormat, reader: _AudioReader,
    ) -> None:
        """Play ``reader`` on the output device; ``stop`` ends it early.

        Every failure path releases the reader it was handed (and any sink it
        created) before reporting, so a rejected audition cannot leak an open
        candidate file or an output device.
        """

        self.stop()
        if not isinstance(audio_format, VoiceoverFormat):
            self._release_reader(reader)
            raise TypeError("audio_format must be a VoiceoverFormat")
        if self._device is None or self._device.isNull():
            self._reject(
                reader,
                VOICEOVER_AUDIO_UNAVAILABLE,
                "No audio output device is available",
            )
            return
        qt_format = _make_qt_format(
            audio_format.sample_rate,
            audio_format.channel_count,
            QAudioFormat.SampleFormat.Int16,
        )
        if not self._device.isFormatSupported(qt_format):
            self._reject(
                reader,
                VOICEOVER_AUDIO_UNAVAILABLE,
                "The audio output device does not accept this recording format",
            )
            return
        requested_buffer_bytes = qt_format.bytesForDuration(200_000)
        try:
            sink = self._sink_factory(self._device, qt_format, self)
            sink.setBufferSize(requested_buffer_bytes)
        except Exception as error:  # pragma: no cover - driver specific
            self._reject(
                reader,
                VOICEOVER_AUDIO_UNAVAILABLE,
                f"Unable to open the audio output: {error}",
            )
            return
        io_device = sink.start()
        if io_device is None:
            sink.deleteLater()
            self._reject(
                reader,
                VOICEOVER_AUDIO_UNAVAILABLE,
                "The audio output could not be started",
            )
            return
        self._sink = sink
        self._io_device = io_device
        self._reader = reader
        self._pending = b""
        self._draining = False
        self._bytes_per_frame = audio_format.bytes_per_frame
        self._chunk_bytes = max(
            self._bytes_per_frame * 512, _AUDITION_CHUNK_BYTES
        )
        # Qt may round the requested buffer; the drain test compares against the
        # real buffer the sink reports. A platform that reports no buffer size
        # falls back to the requested one instead of declaring the audition
        # drained while the device is still playing its last block.
        self._drain_target_bytes = max(
            1, sink.bufferSize() or requested_buffer_bytes
        )
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        sink = self._sink
        self._sink = None
        self._io_device = None
        reader = self._reader
        self._reader = None
        self._pending = b""
        self._draining = False
        if reader is not None:
            self._release_reader(reader)
        if sink is not None:
            try:
                sink.stop()
            finally:
                sink.deleteLater()

    def _pump(self) -> None:
        sink = self._sink
        io_device = self._io_device
        reader = self._reader
        if sink is None or io_device is None or reader is None:
            return
        try:
            while True:
                if not self._pending:
                    # Free space belongs to the sink, not to the QIODevice it
                    # handed out, and a device is only asked for audio while it
                    # can accept at least one whole frame.
                    free = sink.bytesFree()
                    if free < self._bytes_per_frame:
                        break
                    chunk = reader.read(max(free, self._chunk_bytes))
                    if not chunk:
                        self._draining = True
                        break
                    self._pending = chunk
                written = io_device.write(self._pending)
                if isinstance(written, bool) or not isinstance(written, int):
                    self._fail(
                        VOICEOVER_AUDIO_UNAVAILABLE,
                        "The audio output returned an invalid write result",
                    )
                    return
                if written < 0:
                    self._fail(
                        VOICEOVER_AUDIO_UNAVAILABLE,
                        "The audio output rejected the audition data",
                    )
                    return
                if written == 0:
                    # Queue full right now: keep every unwritten byte for the
                    # next poll instead of dropping the remainder.
                    break
                self._pending = self._pending[written:]
                if self._pending:
                    # A partial write means the queue filled up; the rest is
                    # written once the sink drains.
                    break
        except RuntimeError as error:  # pragma: no cover - device teardown
            self._fail(
                VOICEOVER_AUDIO_UNAVAILABLE,
                f"Audio audition failed: {error}",
            )
            return
        if (
            self._draining
            and not self._pending
            and sink.bytesFree() >= self._drain_target_bytes
        ):
            self._finish()

    def _finish(self) -> None:
        self.stop()
        self.finished.emit()

    def _fail(self, code: str, message: str) -> None:
        self.stop()
        self.failed.emit(code, message)

    def _reject(self, reader: object, code: str, message: str) -> None:
        """Refuse one audition before it started and release its resources."""

        self._release_reader(reader)
        self.failed.emit(code, message)

    @staticmethod
    def _release_reader(reader: object) -> None:
        close = getattr(reader, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # pragma: no cover - reader teardown is bounded
                pass


__all__ = [
    "QtVoiceoverAudition",
    "QtVoiceoverCapturePort",
    "VOICEOVER_AUDIO_UNAVAILABLE",
    "VOICEOVER_CAPTURE_UNAVAILABLE",
    "VOICEOVER_DEVICE_LOST",
    "VOICEOVER_DEVICE_MISSING",
    "VOICEOVER_FORMAT_UNSUPPORTED",
    "select_qt_audio_input_format",
]
