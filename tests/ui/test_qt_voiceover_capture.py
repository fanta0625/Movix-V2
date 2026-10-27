"""Qt voiceover device adapters (``AUD-UC-002``).

The real microphone and speaker cannot be asserted from a headless test, so
these tests exercise the adapters through **real Qt interface shapes**:

* capture deliveries are checked for the app-owned capture identity, and the
  captured bytes come from a real ``QBuffer`` (a real ``QIODevice``);
* the audition sink double exposes only methods a ``QAudioSink`` really has
  (``setBufferSize``/``bufferSize``/``bytesFree``/``start``/``stop``/
  ``deleteLater``) and hands back a real ``QIODevice`` subclass whose
  ``writeData`` decides partial, zero or rejected writes. No method that does
  not exist on the production Qt types is invented anywhere.

Physical device and sound evidence is still out of scope here.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from threading import Thread

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import Time
from PySide6.QtMultimedia import QAudio

from movix.app.voiceover import (
    VoiceoverDevice,
    VoiceoverFormat,
    VoiceoverOwner,
    VoiceoverPhase,
    VoiceoverRecorder,
    VoiceoverRecordingError,
)
from movix.ui.qt.recording_capture import (
    QtVoiceoverAudition,
    QtVoiceoverCapturePort,
    select_qt_audio_input_format,
)

_RATE = 48_000
_OWNER = VoiceoverOwner("tab-device", "session-device")


def _qt_format():
    from PySide6.QtMultimedia import QAudioFormat

    audio_format = QAudioFormat()
    audio_format.setSampleRate(48_000)
    audio_format.setChannelCount(2)
    audio_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    return audio_format


class _FakeAudioDevice:
    def __init__(self, key: str, name: str, fmt: object, *, supported: bool = True):
        self._key = key
        self._name = name
        self._format = fmt
        self._supported = supported

    def isNull(self) -> bool:
        return False

    def id(self) -> bytes:
        return self._key.encode("utf-8")

    def description(self) -> str:
        return self._name

    def preferredFormat(self) -> object:
        return self._format

    def isFormatSupported(self, _format: object) -> bool:
        return self._supported


class _NullAudioDevice:
    def isNull(self) -> bool:
        return True


class _FakeSource:
    """QAudioSource stand-in whose ``start`` returns a real ``QIODevice``."""

    def __init__(
        self,
        payload: bytes = b"",
        *,
        fail_start: bool = False,
        raise_start: bool = False,
    ) -> None:
        from PySide6.QtCore import QBuffer, QObject, Signal

        class _Source(QObject):
            stateChanged = Signal(object)

        self._node = _Source()
        self.stateChanged = self._node.stateChanged
        self.buffer = QBuffer()
        self.buffer.setData(payload)
        self.buffer.open(QBuffer.OpenModeFlag.ReadOnly)
        self.fail_start = fail_start
        self.raise_start = raise_start
        self.buffer_size = 0
        self.stopped = 0
        self.deleted = 0

    def setBufferSize(self, size: int) -> None:
        self.buffer_size = size

    def start(self):
        if self.raise_start:
            raise RuntimeError("device vanished during start")
        return None if self.fail_start else self.buffer

    def stop(self) -> None:
        self.stopped += 1

    def deleteLater(self) -> None:
        self.deleted += 1


class _OutputDevice:
    """Real ``QIODevice`` whose ``write`` decides how much is accepted.

    ``QIODevice.write`` is the real interface the audition uses
    (``qint64 write(const QByteArray &)``). Overriding ``writeData`` instead is
    not binary safe under PySide6: the ``const char *`` arrives as a NUL
    truncated ``str``, so PCM containing ``0x00`` would look empty. The double
    therefore implements the same ``write`` call the production code makes and
    returns the accepted byte count (partial, zero or -1).
    """

    def __new__(cls, sink: object):
        from PySide6.QtCore import QIODevice

        class _Device(QIODevice):
            def __init__(self, owner: object) -> None:
                super().__init__()
                self._owner = owner

            def isSequential(self) -> bool:
                return True

            def write(self, data: object) -> int:
                return self._owner._accept(bytes(data))

        return _Device(sink)


class _SinkDouble:
    """``QAudioSink``-shaped double: only the real methods exist."""

    def __init__(
        self,
        *,
        capacity: int = 4_096,
        accept_limit: int | None = None,
        reject: bool = False,
    ) -> None:
        self.capacity = capacity
        self.accept_limit = accept_limit
        self.reject = reject
        self.queued = 0
        self.accepted = bytearray()
        self.stopped = 0
        self.deleted = 0
        self.buffer = capacity
        self.io = _OutputDevice(self)

    # -- QAudioSink interface --------------------------------------------
    def setBufferSize(self, size: int) -> None:
        self.buffer = size
        self.capacity = max(size, 1)

    def bufferSize(self) -> int:
        return self.buffer

    def bytesFree(self) -> int:
        return max(0, self.capacity - self.queued)

    def start(self):
        from PySide6.QtCore import QIODevice

        self.io.open(QIODevice.OpenModeFlag.WriteOnly)
        return self.io

    def stop(self) -> None:
        self.stopped += 1

    def deleteLater(self) -> None:
        self.deleted += 1

    # -- test controls (not part of the production interface) ------------
    def _accept(self, data: bytes) -> int:
        if self.reject:
            return -1
        take = min(self.bytesFree(), len(data))
        if self.accept_limit is not None:
            take = min(take, self.accept_limit)
        self.accepted.extend(data[:take])
        self.queued += take
        return take

    def drain(self) -> None:
        """Simulate the device playing out everything it accepted."""

        self.queued = 0


def _candidate_pcm(tmp_path: Path, frames: int = 2_048) -> tuple[object, bytes]:
    """Record one real candidate with injected PCM and return its audio bytes."""

    class _Port:
        def devices(self):
            return (VoiceoverDevice("mic-1", "Test Microphone"),)

        def open(self, device_key: str, capture_id: int):
            return VoiceoverFormat(_RATE, 1)

        def close(self) -> None:
            return None

    recorder = VoiceoverRecorder(tmp_path / "recordings", _Port())
    started = recorder.begin(_OWNER, "mic-1")
    assert started.capture_id is not None
    pcm = bytes(
        (index * 37) % 256 for index in range(frames * 2)
    )
    recorder.append_pcm(started.capture_id, pcm)
    candidate = recorder.stop(_OWNER)
    assert candidate is not None
    reader = recorder.open_audio(candidate)
    return recorder, reader, pcm


# ---------------------------------------------------------------------------
# Capture port: identity-carrying deliveries
# ---------------------------------------------------------------------------


def test_capture_deliveries_carry_the_take_identity(qt_application) -> None:
    fmt = _qt_format()
    payload = b"\x00\x01" * 480
    source = _FakeSource(payload)
    port = QtVoiceoverCapturePort(
        devices_provider=lambda: [_FakeAudioDevice("mic-1", "Mic", fmt)],
        source_factory=lambda *_args: source,
    )
    deliveries: list[tuple[int, bytes]] = []
    failures: list[tuple[int, str, str]] = []
    port.pcm_available.connect(
        lambda capture_id, chunk: deliveries.append((capture_id, chunk))
    )
    port.capture_failed.connect(
        lambda capture_id, code, message: failures.append(
            (capture_id, code, message)
        )
    )
    assert port.devices() == (VoiceoverDevice("mic-1", "Mic"),)
    observed = port.open("mic-1", 7)
    assert observed == VoiceoverFormat(48_000, 2)
    port._poll()
    assert deliveries == [(7, payload)]

    from PySide6.QtMultimedia import QAudio

    source.stateChanged.emit(QAudio.State.StoppedState)
    assert failures and failures[0][0] == 7
    assert failures[0][1] == "voiceover_device_lost"

    # After closing the take, the adapter must not deliver anything more.
    port.close()
    deliveries.clear()
    port._poll()
    source.stateChanged.emit(QAudio.State.StoppedState)
    assert deliveries == []
    assert len(failures) == 1


def test_missing_device_and_unsupported_format_are_typed(qt_application) -> None:
    fmt = _qt_format()
    port = QtVoiceoverCapturePort(
        devices_provider=lambda: [
            _FakeAudioDevice("mic-1", "Unsupported", fmt, supported=False)
        ],
        source_factory=lambda *_args: _FakeSource(),
    )
    with pytest.raises(VoiceoverRecordingError) as missing:
        port.open("absent", 1)
    assert missing.value.code == "voiceover_device_missing"
    with pytest.raises(VoiceoverRecordingError) as unsupported:
        port.open("mic-1", 2)
    assert unsupported.value.code == "voiceover_format_unsupported"
    assert port._source is None
    with pytest.raises(ValueError):
        port.open("mic-1", 0)


@pytest.mark.parametrize("mode", ("returns_none", "raises"))
def test_start_failure_releases_the_partially_opened_source(
    qt_application, mode: str,
) -> None:
    fmt = _qt_format()
    source = _FakeSource(
        fail_start=mode == "returns_none",
        raise_start=mode == "raises",
    )
    port = QtVoiceoverCapturePort(
        devices_provider=lambda: [_FakeAudioDevice("mic-1", "Mic", fmt)],
        source_factory=lambda *_args: source,
    )
    with pytest.raises(VoiceoverRecordingError) as error:
        port.open("mic-1", 5)
    assert error.value.code == "voiceover_capture_unavailable"
    # The half-open capture leaves no handler, no source and no session behind.
    assert port._state_handler is None
    assert port._source is None
    assert port._capture_id is None
    assert source.stopped == 1
    assert source.deleted == 1


def test_failed_start_is_reported_as_capture_unavailable(qt_application) -> None:
    fmt = _qt_format()
    source = _FakeSource(fail_start=True)
    port = QtVoiceoverCapturePort(
        devices_provider=lambda: [_FakeAudioDevice("mic-1", "Mic", fmt)],
        source_factory=lambda *_args: source,
    )
    with pytest.raises(VoiceoverRecordingError) as error:
        port.open("mic-1", 3)
    assert error.value.code == "voiceover_capture_unavailable"
    assert source.deleted == 1


def test_queued_old_source_state_is_not_relabelled_as_the_new_take(
    qt_application,
) -> None:
    """A device event queued before close must keep its original identity.

    The event is emitted from another thread so it is delivered through the Qt
    queue: take A is closed and take B opened before the event is processed. The
    stale event belongs to A, so it can neither be reported as B nor terminate
    B.
    """

    fmt = _qt_format()
    sources: list[_FakeSource] = []

    def factory(*_args: object) -> _FakeSource:
        sources.append(_FakeSource())
        return sources[-1]

    port = QtVoiceoverCapturePort(
        devices_provider=lambda: [_FakeAudioDevice("mic", "Mic", fmt)],
        source_factory=factory,
    )
    reports: list[tuple[int, str, str]] = []
    port.capture_failed.connect(lambda *args: reports.append(args))
    try:
        port.open("mic", 1)
        assert port._capture_id == 1
        thread = Thread(
            target=lambda: sources[0].stateChanged.emit(
                QAudio.StoppedState
            )
        )
        thread.start()
        thread.join()

        port.close()
        port.open("mic", 2)
        qt_application.processEvents()
        assert reports == []
        # The new take is untouched and still owns the device session.
        assert port._capture_id == 2
        assert port._source is sources[1]
        assert port._timer.isActive()
    finally:
        port.close()


def test_queued_old_source_state_cannot_end_the_wired_recording(
    qt_application, tmp_path: Path,
) -> None:
    """The same guarantee through the real port -> recorder wiring."""

    fmt = _qt_format()
    sources: list[_FakeSource] = []

    def factory(*_args: object) -> _FakeSource:
        sources.append(_FakeSource())
        return sources[-1]

    port = QtVoiceoverCapturePort(
        devices_provider=lambda: [_FakeAudioDevice("mic", "Mic", fmt)],
        source_factory=factory,
    )
    recorder = VoiceoverRecorder(tmp_path / "recordings", port)
    port.pcm_available.connect(
        lambda capture_id, chunk: recorder.append_pcm(capture_id, chunk)
    )
    port.capture_failed.connect(
        lambda capture_id, code, message: recorder.report_failure(
            capture_id, code, message,
        )
    )
    owner = VoiceoverOwner("tab-queued", "session-queued")
    try:
        first = recorder.begin(owner, "mic")
        first_id = first.capture_id
        assert first_id is not None

        # A's failure is queued on another thread, then A ends and B starts
        # before the queue is drained.
        thread = Thread(
            target=lambda: sources[0].stateChanged.emit(
                QAudio.StoppedState
            )
        )
        thread.start()
        thread.join()
        recorder.append_pcm(first_id, b"\x01\x02" * 480)
        assert recorder.stop(owner) is not None

        second = recorder.begin(owner, "mic")
        second_id = second.capture_id
        assert second_id is not None and second_id != first_id
        qt_application.processEvents()

        running = recorder.observe(owner)
        assert running.phase is VoiceoverPhase.RECORDING
        assert running.capture_id == second_id
        assert running.error_code is None
        assert recorder.active_capture_id() == second_id

        # B still accepts its own audio and produces the expected candidate.
        assert recorder.append_pcm(second_id, b"\x01\x02" * 240) is True
        candidate = recorder.stop(owner)
        assert candidate is not None
        # Stereo 16-bit: 480 bytes are 120 frames at the capture rate.
        assert candidate.duration == Time(120, _RATE)
        assert recorder.observe(owner).error_code is None
        # The first take's queued failure never published an error for B.
        assert recorder.candidate_for(owner) == candidate
    finally:
        recorder.close()
        port.close()


# ---------------------------------------------------------------------------
# Audition: real free-space query, no lost PCM, bounded resources
# ---------------------------------------------------------------------------


def test_audition_writes_every_byte_and_finishes_when_drained(
    qt_application, tmp_path: Path,
) -> None:
    _, reader, pcm = _candidate_pcm(tmp_path)
    sink = _SinkDouble(capacity=4_096)
    audition = QtVoiceoverAudition(
        device=_FakeAudioDevice("out", "Output", _qt_format()),
        sink_factory=lambda *_args: sink,
    )
    finished: list[int] = []
    failures: list[tuple[str, str]] = []
    audition.finished.connect(lambda: finished.append(1))
    audition.failed.connect(lambda code, message: failures.append((code, message)))
    audition.start(VoiceoverFormat(_RATE, 1), reader)
    assert audition.playing is True
    # ``bytesFree`` lives on the sink; the QIODevice handed out by ``start``
    # must never be asked for it.
    assert not hasattr(sink.io, "bytesFree")

    for _ in range(200):
        audition._pump()
        sink.drain()
        if finished:
            break
    assert failures == []
    assert bytes(sink.accepted) == pcm
    assert finished == [1]
    assert audition.playing is False
    assert sink.stopped == 1
    assert sink.deleted == 1
    assert reader.frames_remaining() == 0


def test_audition_retains_unwritten_pcm_on_partial_writes(
    qt_application, tmp_path: Path,
) -> None:
    _, reader, pcm = _candidate_pcm(tmp_path)
    sink = _SinkDouble(capacity=4_096, accept_limit=7)
    audition = QtVoiceoverAudition(
        device=_FakeAudioDevice("out", "Output", _qt_format()),
        sink_factory=lambda *_args: sink,
    )
    finished: list[int] = []
    audition.finished.connect(lambda: finished.append(1))
    audition.start(VoiceoverFormat(_RATE, 1), reader)
    for _ in range(2_000):
        audition._pump()
        sink.drain()
        if finished:
            break
    # Partial writes defer the remainder; the accepted stream is still exactly
    # the candidate audio, in order, with nothing dropped or duplicated.
    assert bytes(sink.accepted) == pcm
    assert finished == [1]
    assert sink.stopped == 1 and sink.deleted == 1


def test_audition_retains_pcm_when_the_queue_refuses_writes(
    qt_application, tmp_path: Path,
) -> None:
    _, reader, pcm = _candidate_pcm(tmp_path)
    sink = _SinkDouble(capacity=4_096)
    audition = QtVoiceoverAudition(
        device=_FakeAudioDevice("out", "Output", _qt_format()),
        sink_factory=lambda *_args: sink,
    )
    finished: list[int] = []
    audition.finished.connect(lambda: finished.append(1))
    audition.start(VoiceoverFormat(_RATE, 1), reader)

    # A full queue accepts zero bytes: nothing may be read past that point and
    # nothing may be discarded, and the audition must not end early.
    sink.queued = sink.capacity
    for _ in range(20):
        audition._pump()
    assert sink.accepted == b""
    assert finished == []
    assert audition.playing is True

    for _ in range(2_000):
        audition._pump()
        sink.drain()
        if finished:
            break
    assert bytes(sink.accepted) == pcm
    assert finished == [1]


def test_audition_failure_releases_sink_and_reader(
    qt_application, tmp_path: Path,
) -> None:
    _, reader, _ = _candidate_pcm(tmp_path)
    sink = _SinkDouble(capacity=4_096, reject=True)
    audition = QtVoiceoverAudition(
        device=_FakeAudioDevice("out", "Output", _qt_format()),
        sink_factory=lambda *_args: sink,
    )
    finished: list[int] = []
    failures: list[tuple[str, str]] = []
    audition.finished.connect(lambda: finished.append(1))
    audition.failed.connect(lambda code, message: failures.append((code, message)))
    audition.start(VoiceoverFormat(_RATE, 1), reader)
    audition._pump()
    assert failures and failures[0][0] == "voiceover_audio_unavailable"
    assert finished == []
    assert audition.playing is False
    assert sink.stopped == 1 and sink.deleted == 1
    assert reader.frames_remaining() >= 0
    # The reader is closed: a further read closes over a released handle.
    assert reader._reader is None


@pytest.mark.parametrize(
    "case",
    ("no_device", "unsupported_format", "start_failed"),
)
def test_audition_start_failures_release_the_reader(
    qt_application, tmp_path: Path, case: str,
) -> None:
    _, reader, _ = _candidate_pcm(tmp_path)
    sink = _SinkDouble()
    device = _NullAudioDevice() if case == "no_device" else _FakeAudioDevice(
        "out", "Output", _qt_format(), supported=case != "unsupported_format",
    )
    if case == "start_failed":
        sink.start = lambda: None
    audition = QtVoiceoverAudition(
        device=device,
        sink_factory=lambda *_args: sink,
    )
    failures: list[tuple[str, str]] = []
    audition.failed.connect(lambda code, message: failures.append((code, message)))
    audition.start(VoiceoverFormat(_RATE, 1), reader)
    assert failures and failures[0][0] == "voiceover_audio_unavailable"
    assert audition.playing is False
    assert reader._reader is None
    if case == "start_failed":
        assert sink.deleted == 1


def test_audition_without_output_device_reports_a_failure(qt_application) -> None:
    class _Reader:
        def __init__(self) -> None:
            self.closed = 0

        def close(self) -> None:
            self.closed += 1

    reader = _Reader()
    audition = QtVoiceoverAudition(device=_NullAudioDevice())
    failures: list[tuple[str, str]] = []
    audition.failed.connect(lambda code, message: failures.append((code, message)))
    audition.start(VoiceoverFormat(_RATE, 1), reader)
    assert failures and failures[0][0] == "voiceover_audio_unavailable"
    assert reader.closed == 1

    selector_device = _FakeAudioDevice(
        "mic", "Mic", _qt_format(), supported=False,
    )
    with pytest.raises(VoiceoverRecordingError):
        select_qt_audio_input_format(selector_device)
