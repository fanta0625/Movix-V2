"""Test-only fakes at the audition device/decoder port boundaries.

These are not production owners. They let the real ``QtMediaAuditionRuntime``
success path run without a physical audio device or a decode of the fixture,
while preserving the same operations, continuity and observation shape the
production adapters expose.
"""

from __future__ import annotations

from fractions import Fraction
from types import SimpleNamespace

from PySide6.QtCore import QObject, Signal

from movix.app.playback import AudioDeviceRunState
from movix.core import AudioStream, ContainerStreamBinding, StreamKind, Time
from movix.media import AudioOutputSpec, AudioSampleFormat

__all__ = [
    "FakeAuditionDevice",
    "FakeAuditionDecoder",
    "fake_audio_stream",
]

RATE = 48_000
SPEC = AudioOutputSpec(RATE, 2, AudioSampleFormat.INT16)


def _frames(duration: Time) -> int:
    return int(duration.to_fraction() * RATE)


class FakeAuditionDevice(QObject):
    """Structural fake of ``QtAudioDeviceAdapter``'s audition operations."""

    state_changed = Signal(object)

    def __init__(self, *, fail_stage: str = "") -> None:
        super().__init__()
        self.output_spec = SPEC
        self.fail_stage = fail_stage
        self.reset_calls: list[tuple[int, int]] = []
        self.write_calls: list[object] = []
        self.start_calls: list[int] = []
        self.stop_calls: list[int] = []
        self.closed = False
        self.epoch = 0
        self.next_frame = 0
        self.processed = Time.zero()
        self.state = AudioDeviceRunState.IDLE
        self._queue: list[object] = []

    def reset(self, *, device_epoch: int, output_start_frame: int) -> None:
        if self.fail_stage == "reset":
            raise RuntimeError("reset failed")
        self.epoch = device_epoch
        self.next_frame = output_start_frame
        self.processed = Time.zero()
        self._queue.clear()
        self.reset_calls.append((device_epoch, output_start_frame))

    def write(self, block: object) -> None:
        if self.fail_stage == "write":
            raise RuntimeError("write failed")
        assert block.device_epoch == self.epoch  # type: ignore[attr-defined]
        assert block.output_start_frame == self.next_frame  # type: ignore[attr-defined]
        self.next_frame = block.output_end_frame  # type: ignore[attr-defined]
        self.write_calls.append(block)
        self._queue.append(block)

    def start(self, *, device_epoch: int) -> None:
        if self.fail_stage == "start":
            raise RuntimeError("start failed")
        assert device_epoch == self.epoch
        self.start_calls.append(device_epoch)

    def stop(self, *, device_epoch: int) -> None:
        self.stop_calls.append(device_epoch)
        self.state = AudioDeviceRunState.STOPPED

    def close(self) -> None:
        self.closed = True

    def observation(self, *, device_epoch: int) -> object:
        if self.fail_stage == "observe":
            error = RuntimeError("device lost")
            error.code = "audio_output_fatal"  # type: ignore[attr-defined]
            raise error
        assert device_epoch == self.epoch
        return SimpleNamespace(
            processed_duration=self.processed,
            state=self.state,
        )

    @property
    def pending_bytes(self) -> int:
        frames = _frames(self.processed)
        return sum(
            len(block.payload)  # type: ignore[attr-defined]
            for block in self._queue
            if block.output_end_frame > frames  # type: ignore[attr-defined]
        )

    def advance(self, seconds: int | Fraction) -> None:
        self.processed = Time.seconds(seconds)


class FakeAuditionDecoder:
    """Deterministic decoder fake that honors the requested exact window."""

    def __init__(self, *, fail_on_call: int | None = None) -> None:
        self.calls: list[tuple[Time, Time]] = []
        self.fail_on_call = fail_on_call

    def __call__(self, request: object) -> object:
        start_time = request.timeline_range.start  # type: ignore[attr-defined]
        duration = request.timeline_range.duration  # type: ignore[attr-defined]
        self.calls.append((start_time, duration))
        if self.fail_on_call is not None and len(self.calls) == self.fail_on_call:
            error = RuntimeError("media became unavailable")
            error.code = "media_offline"  # type: ignore[attr-defined]
            raise error
        start = _frames(start_time)
        end = start + _frames(duration)
        block = SimpleNamespace(
            output_start_frame=start,
            output_end_frame=end,
            payload=b"\x00\x00\x00\x00" * (end - start),
        )
        return SimpleNamespace(blocks=(block,))


def fake_audio_stream(duration: Time) -> AudioStream:
    return AudioStream(
        "stream-audio",
        duration,
        RATE,
        binding=ContainerStreamBinding(1, StreamKind.AUDIO, 2),
    )
