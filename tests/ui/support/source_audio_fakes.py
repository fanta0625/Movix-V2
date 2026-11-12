"""Test-only fakes at the Source Monitor audio decode/device boundaries.

Not production owners. ``SourceAudioSinkDevice`` is the observable sink the real
``_WorkspaceSourceRuntime`` writes into, and ``MarkerSourceAudioDecoder`` answers
a requested window with PCM whose sample value encodes the media-local start it
decoded from, so a test can prove *which* position actually became audible.
"""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import QObject, Signal

from movix.app.playback import (
    AudioDeviceRunState,
    PlaybackErrorKind,
    PlaybackPortFailure,
)
from movix.core import Time
from movix.media import (
    AudioOutputSpec,
    AudioSampleFormat,
    bytes_per_output_frame,
)

__all__ = [
    "MarkerSourceAudioDecoder",
    "SourceAudioSinkDevice",
    "marker_at",
]

_SPEC = AudioOutputSpec(48_000, 2, AudioSampleFormat.INT16)


class SourceAudioSinkDevice(QObject):
    """Structural fake of one ``QtAudioDeviceAdapter`` audio session."""

    state_changed = Signal(object)

    def __init__(self, *, fail_stage: str = "") -> None:
        super().__init__()
        self.output_spec = _SPEC
        self.fail_stage = fail_stage
        self.reset_calls: list[tuple[int, int]] = []
        self.blocks: list[object] = []
        self.start_calls: list[int] = []
        self.stop_calls: list[int] = []
        self.close_calls = 0
        self.closed = False
        self.epoch = 0
        self.next_frame = 0
        self.processed = Time.zero()
        self.state = AudioDeviceRunState.IDLE
        self.deleted = False

    # -- AudioDevicePort -------------------------------------------------
    def reset(self, *, device_epoch: int, output_start_frame: int) -> None:
        if self.fail_stage == "reset":
            raise PlaybackPortFailure(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_open_failed",
                "no audio output device",
            )
        self.epoch = device_epoch
        self.next_frame = output_start_frame
        self.processed = Time.zero()
        self.blocks.clear()
        self.reset_calls.append((device_epoch, output_start_frame))

    def write(self, block: object) -> None:
        if self.fail_stage == "write":
            raise RuntimeError("write failed")
        if block.device_epoch != self.epoch:  # type: ignore[attr-defined]
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_stale_pcm",
                "stale epoch",
            )
        if block.output_start_frame != self.next_frame:  # type: ignore[attr-defined]
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_discontinuity",
                "non-continuous PCM",
            )
        self.next_frame = block.output_end_frame  # type: ignore[attr-defined]
        self.blocks.append(block)

    def start(self, *, device_epoch: int) -> None:
        if self.fail_stage == "start":
            raise RuntimeError("start failed")
        self.start_calls.append(device_epoch)
        self.state = AudioDeviceRunState.ACTIVE

    def suspend(self, *, device_epoch: int) -> None:
        self.state = AudioDeviceRunState.SUSPENDED

    def resume(self, *, device_epoch: int) -> None:
        self.state = AudioDeviceRunState.ACTIVE

    def stop(self, *, device_epoch: int) -> None:
        self.stop_calls.append(device_epoch)
        self.state = AudioDeviceRunState.STOPPED

    def close(self) -> None:
        # Kept for inspection: the test proves no further block is written
        # after the session closed.
        self.close_calls += 1
        self.closed = True

    def observation(self, *, device_epoch: int) -> object:
        if self.fail_stage == "observe":
            raise PlaybackPortFailure(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_fatal",
                "device lost",
            )
        return SimpleNamespace(
            device_epoch=device_epoch,
            processed_duration=self.processed,
            state=self.state,
            discontinuity=False,
        )

    # -- test helpers ----------------------------------------------------
    @property
    def pending_bytes(self) -> int:
        frames = _frames(self.processed, self.output_spec.sample_rate)
        return sum(
            len(block.payload)  # type: ignore[attr-defined]
            for block in self.blocks
            if block.output_end_frame > frames  # type: ignore[attr-defined]
        )

    def advance(self, duration: Time) -> None:
        self.processed = self.processed + duration

    def deleteLater(self) -> None:  # noqa: N802 - Qt name
        self.deleted = True


class MarkerSourceAudioDecoder:
    """Exact-window decoder fake whose PCM encodes the decoded source start."""

    def __init__(self, *, fail_on_call: int | None = None) -> None:
        self.requests: list[object] = []
        self.fail_on_call = fail_on_call

    def __call__(self, request: object) -> object:
        self.requests.append(request)
        if self.fail_on_call is not None and len(self.requests) == self.fail_on_call:
            error = RuntimeError("audio decode failed")
            error.code = "media_audio_decode_failed"  # type: ignore[attr-defined]
            raise error
        timeline = request.timeline_range  # type: ignore[attr-defined]
        source = request.source_range  # type: ignore[attr-defined]
        rate = request.output_spec.sample_rate  # type: ignore[attr-defined]
        frame_bytes = bytes_per_output_frame(  # type: ignore[attr-defined]
            request.output_spec  # type: ignore[attr-defined]
        )
        start = _frames(timeline.start, rate)
        end = _frames(timeline.end, rate)
        payload = marker_at(source.start).to_bytes(
            2, "little", signed=True
        ) * ((end - start) * frame_bytes // 2)
        return SimpleNamespace(
            blocks=(
                SimpleNamespace(
                    output_start_frame=start,
                    output_end_frame=end,
                    payload=payload,
                ),
            )
        )


def marker_at(position: Time) -> int:
    """The sample value the decoder fake writes for one media-local start."""

    frame = _frames(position, 48_000)
    return (frame % 20_000) + 1


def _frames(at: Time, rate: int) -> int:
    value = at.to_fraction() * rate
    return -(-value.numerator // value.denominator)
