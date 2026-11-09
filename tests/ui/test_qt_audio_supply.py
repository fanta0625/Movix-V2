"""Qt regressions for the decoupled Preview PCM supply.

Owner: ``movix.ui.qt.audio_playback``.  These pin the properties the old
GUI-thread pump could not provide:

* audio keeps flowing while the GUI thunderously blocks (the writer thread owns
  the device feed),
* a seek/reset drops the previous epoch's PCM instead of leaking it,
* pause/close stop the writer and keep the retained bytes bounded.
"""

from __future__ import annotations

import threading
import time

import pytest

from movix.app import PCMBlock, PlaybackErrorKind, PlaybackPortFailure
from movix.core import Time
from movix.media import AudioSampleFormat

pytest.importorskip("PySide6")

from PySide6.QtCore import QBuffer, QIODevice, QObject, Signal  # noqa: E402
from PySide6.QtMultimedia import QAudio  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from movix.ui.qt.audio_playback import QtAudioDeviceAdapter  # noqa: E402

WRITER_THREAD_NAME = "movix-preview-pcm-writer"


class _FakeSink(QObject):
    """QAudioSink-shaped sink with an explicit, observable consumption cursor."""

    stateChanged = Signal(object)

    def __init__(self, _device, _audio_format, parent) -> None:
        super().__init__(parent)
        self._requested_buffer = 0
        self._actual_buffer = 0
        self._state = QAudio.State.StoppedState
        self._error = QAudio.Error.NoError
        self.processed_microseconds = 0
        self.buffer = QBuffer(self)
        self.writes: list[int] = []

    def setBufferSize(self, value: int) -> None:
        self._requested_buffer = value

    def bufferSize(self) -> int:
        return self._actual_buffer

    def bytesFree(self) -> int:
        return max(0, self._actual_buffer - self.buffer.size())

    def start(self):
        self._actual_buffer = self._requested_buffer
        self.buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self._state = QAudio.State.ActiveState
        self.stateChanged.emit(self._state)
        return self.buffer

    def processedUSecs(self) -> int:
        return self.processed_microseconds

    def state(self):
        return self._state

    def error(self):
        return self._error

    def consume(self, bytes_consumed: int) -> None:
        """Simulate the audio thread draining and playing the ring."""

        data = bytes(self.buffer.data())
        remaining = data[bytes_consumed:]
        self.buffer.close()
        self.buffer.setData(remaining)
        self.buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self.processed_microseconds += (
            bytes_consumed // 4
        ) * 1_000_000 // 48_000
        self.stateChanged.emit(self._state)

    def suspend(self) -> None:
        self._state = QAudio.State.SuspendedState

    def resume(self) -> None:
        self._state = QAudio.State.ActiveState

    def stop(self) -> None:
        self._state = QAudio.State.StoppedState

    def reset(self) -> None:
        self.buffer.close()
        self.buffer.setData(b"")


def _pcm(*, epoch: int, start: int, frames: int, marker: int = 0) -> PCMBlock:
    return PCMBlock(
        generation=1,
        device_epoch=epoch,
        output_start_frame=start,
        output_end_frame=start + frames,
        payload=bytes([marker]) * (frames * 4),
    )


def _adapter(sinks: list[_FakeSink]) -> QtAudioDeviceAdapter:
    def factory(device, audio_format, parent):
        sink = _FakeSink(device, audio_format, parent)
        sinks.append(sink)
        return sink

    return QtAudioDeviceAdapter(sink_factory=factory)


def _wait_for(predicate, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    application = QApplication.instance()
    while time.monotonic() < deadline:
        application.processEvents()
        if predicate():
            return
        time.sleep(0.002)
    raise AssertionError("condition not met")


def _active_writers() -> int:
    return sum(
        1 for thread in threading.enumerate() if thread.name == WRITER_THREAD_NAME
    )


def test_writer_thread_feeds_the_sink_without_the_gui_thread() -> None:
    sinks: list[_FakeSink] = []
    adapter = _adapter(sinks)
    try:
        adapter.reset(device_epoch=1, output_start_frame=0)
        adapter.write(_pcm(epoch=1, start=0, frames=9_600))  # 200 ms
        assert adapter.pending_bytes == 9_600 * 4

        # write() only enqueues: nothing reaches the sink before start().
        assert sinks[0].buffer.size() == 0
        adapter.start(device_epoch=1)
        _wait_for(lambda: adapter.pending_bytes == 0)
        assert sinks[0].buffer.size() == 9_600 * 4
        assert adapter.accepts_worker_pcm is True
        assert adapter.supplied_frames(device_epoch=1) == 9_600
    finally:
        adapter.close()
    assert _active_writers() == 0


def test_reset_drops_the_previous_epoch_pcm_instead_of_leaking_it() -> None:
    sinks: list[_FakeSink] = []
    adapter = _adapter(sinks)
    try:
        adapter.reset(device_epoch=1, output_start_frame=0)
        adapter.write(_pcm(epoch=1, start=0, frames=9_600, marker=0x5A))
        adapter.start(device_epoch=1)
        _wait_for(lambda: adapter.pending_bytes == 0)
        assert b"\x5a" in bytes(sinks[0].buffer.data())

        # A seek starts a new epoch: queued and unplayed bytes are gone.
        adapter.reset(device_epoch=2, output_start_frame=48_000)
        assert adapter.pending_bytes == 0
        assert adapter.supplied_frames(device_epoch=2) == 48_000
        adapter.start(device_epoch=2)
        with pytest.raises(PlaybackPortFailure) as stale:
            adapter.write(_pcm(epoch=1, start=0, frames=960))
        assert stale.value.code == "playback_device_epoch_mismatch"
        assert stale.value.kind is PlaybackErrorKind.PLAYBACK
        assert sink_has_no_old_pcm(sinks[1])
    finally:
        adapter.close()


def sink_has_no_old_pcm(sink: _FakeSink) -> bool:
    return b"\x5a" not in bytes(sink.buffer.data())


def test_pause_and_close_stop_the_writer_and_keep_bytes_bounded() -> None:
    sinks: list[_FakeSink] = []
    adapter = _adapter(sinks)
    try:
        for epoch in (1, 2, 3):
            adapter.reset(device_epoch=epoch, output_start_frame=0)
            adapter.write(_pcm(epoch=epoch, start=0, frames=9_600))
            adapter.start(device_epoch=epoch)
            _wait_for(lambda: adapter.pending_bytes == 0)
            adapter.suspend(device_epoch=epoch)
            assert _active_writers() == 0
            adapter.resume(device_epoch=epoch)
            assert _active_writers() == 1
            adapter.stop(device_epoch=epoch)
            assert _active_writers() == 0
            assert adapter.pending_bytes == 0
    finally:
        adapter.close()
    assert _active_writers() == 0
    assert adapter.pending_bytes == 0


def test_real_device_keeps_consuming_while_the_gui_blocks() -> None:
    """The regression the old GUI pump failed: a blocked GUI must not silence.

    The queued window must still be unplayed when the block starts, so this
    test only pumps the first 100 ms; the assertion is structural (the device
    advanced roughly as long as it was blocked and the writer thread drained
    the supply without any event processing).
    """

    from PySide6.QtMultimedia import QMediaDevices

    if QMediaDevices.defaultAudioOutput().isNull():
        pytest.skip("No real default audio output device is available")
    application = QApplication.instance() or QApplication([])
    adapter = QtAudioDeviceAdapter()
    frames = adapter.output_spec.sample_rate * 3 // 5  # 600 ms queued
    try:
        adapter.reset(device_epoch=1, output_start_frame=0)
        for index in range(0, frames, 960):
            adapter.write(
                _pcm(
                    epoch=1,
                    start=index,
                    frames=min(960, frames - index),
                )
            )
        adapter.start(device_epoch=1)
        _wait_for(lambda: adapter.observation(device_epoch=1).state is not None)

        # Let the device play for a moment, then block the GUI thread fully.
        pump_until = time.monotonic() + 0.1
        while time.monotonic() < pump_until:
            application.processEvents()
            time.sleep(0.002)
        before = adapter.observation(device_epoch=1).processed_duration
        queued_before = adapter.pending_bytes

        blocked_until = time.monotonic() + 0.25
        while time.monotonic() < blocked_until:
            pass

        after = adapter.observation(device_epoch=1).processed_duration
        played = after - before
        assert played.to_fraction() >= Time(150, 1_000).to_fraction(), (
            "the audio device stalled while the GUI thread was blocked"
        )
        assert adapter.pending_bytes < queued_before, (
            "the writer thread did not drain the supply during the GUI block"
        )
        application.processEvents()
    finally:
        adapter.close()
