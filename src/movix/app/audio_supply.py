"""Bounded, thread-safe PCM supply between audio decode and device feeding.

Owner: ``movix.app`` (Qt-free).  Two threads meet here and nowhere else:

* the Preview audio decode worker appends validated :class:`PCMBlock` values
  the moment a window is decoded, and
* the Qt device adapter's writer thread is the only consumer and pushes bytes
  into the platform audio ring buffer.

Neither side runs on the GUI event loop, so device consumption cannot be
starved by frame present work.  The supply is bounded in bytes, validates the
``generation`` / ``device_epoch`` identity plus absolute frame continuity, and
drops everything on ``reset``/``close``; stale audio after a seek or epoch
rebuild can therefore never reach the device.

Re-submitting a window that was already supplied is a no-op instead of an
error: the same PCM result reaches this owner twice by construction (once from
the decode worker, once through the UI accounting path), and only the first
submission may produce sound.
"""

from __future__ import annotations

from dataclasses import dataclass
from threading import Condition
from typing import Callable, Iterable

from movix.app.playback import PCMBlock, PlaybackErrorKind, PlaybackPortFailure
from movix.media import AudioOutputSpec


def _bytes_per_frame(output_spec: AudioOutputSpec) -> int:
    bytes_per_sample = {
        "uint8": 1,
        "int16": 2,
        "int32": 4,
        "float32": 4,
    }[output_spec.sample_format.value]
    return output_spec.channel_count * bytes_per_sample


@dataclass(frozen=True, slots=True)
class PcmSupplyLimits:
    """Bound of the supply queue in bytes (never frames-in-flight guessed)."""

    max_bytes: int

    def __post_init__(self) -> None:
        if isinstance(self.max_bytes, bool) or not isinstance(self.max_bytes, int):
            raise TypeError("max_bytes must be an integer")
        if self.max_bytes <= 0:
            raise ValueError("max_bytes must be positive")


class PcmSupply:
    """One epoch's bounded PCM queue shared by decode and device writer."""

    def __init__(
        self,
        *,
        output_spec: AudioOutputSpec,
        limits: PcmSupplyLimits,
    ) -> None:
        if not isinstance(output_spec, AudioOutputSpec):
            raise TypeError("output_spec must be an AudioOutputSpec")
        if not isinstance(limits, PcmSupplyLimits):
            raise TypeError("limits must be PcmSupplyLimits")
        self._output_spec = output_spec
        self._limits = limits
        self._frame_bytes = _bytes_per_frame(output_spec)
        self._condition = Condition()
        self._blocks: list[PCMBlock] = []
        self._offset = 0
        self._queued_bytes = 0
        self._generation: int | None = None
        self._device_epoch = 0
        self._next_frame = 0
        self._closed = False

    # -- identity / lifecycle ------------------------------------------------

    @property
    def output_spec(self) -> AudioOutputSpec:
        return self._output_spec

    @property
    def device_epoch(self) -> int:
        with self._condition:
            return self._device_epoch

    @property
    def next_frame(self) -> int:
        with self._condition:
            return self._next_frame

    @property
    def queued_bytes(self) -> int:
        with self._condition:
            return self._queued_bytes

    @property
    def queued_frames(self) -> int:
        return self.queued_bytes // self._frame_bytes

    @property
    def closed(self) -> bool:
        with self._condition:
            return self._closed

    def reset(self, *, device_epoch: int, output_start_frame: int) -> None:
        """Bind a fresh epoch and drop every byte of the previous one."""

        if isinstance(device_epoch, bool) or not isinstance(device_epoch, int):
            raise TypeError("device_epoch must be an integer")
        if device_epoch <= 0:
            raise ValueError("device_epoch must be positive")
        if (
            isinstance(output_start_frame, bool)
            or not isinstance(output_start_frame, int)
            or output_start_frame < 0
        ):
            raise ValueError("output_start_frame must be a non-negative integer")
        with self._condition:
            self._blocks.clear()
            self._offset = 0
            self._queued_bytes = 0
            self._generation = None
            self._device_epoch = device_epoch
            self._next_frame = output_start_frame
            self._closed = False
            self._condition.notify_all()

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._blocks.clear()
            self._offset = 0
            self._queued_bytes = 0
            self._condition.notify_all()

    # -- producer ------------------------------------------------------------

    def enqueue(self, blocks: Iterable[PCMBlock]) -> None:
        """Append decoded blocks for this epoch.

        Idempotent for a window that is already fully supplied (its range ends
        at or before ``next_frame``).  A gap, an overlap in the middle, a stale
        ``device_epoch``/``generation`` or exceeding the byte bound is a typed
        playback failure: audio is never silently dropped or zero-filled.
        """

        with self._condition:
            if self._closed:
                raise PlaybackPortFailure(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_buffer_supply_closed",
                    "PCM supply is closed",
                )
            for block in blocks:
                self._enqueue_locked(block)
            if self._queued_bytes:
                self._condition.notify_all()

    def _enqueue_locked(self, block: PCMBlock) -> None:
        if block.device_epoch != self._device_epoch:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_device_epoch_mismatch",
                "PCM block identity does not match the current device epoch",
            )
        if self._generation is not None and block.generation < self._generation:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_identity_mismatch",
                "PCM block generation is older than the supplied generation",
            )
        expected = block.output_frame_count * self._frame_bytes
        if len(block.payload) != expected:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_payload_invalid",
                "PCM payload length does not match its output frame range",
            )
        if block.output_end_frame <= self._next_frame:
            # Already supplied by the other caller (worker vs UI accounting).
            return
        if block.output_start_frame != self._next_frame:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_discontinuity",
                "PCM block does not continue the supplied absolute grid",
            )
        if self._queued_bytes + len(block.payload) > self._limits.max_bytes:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_capacity_exceeded",
                "PCM supply byte bound would be exceeded",
            )
        self._generation = block.generation
        self._blocks.append(block)
        self._queued_bytes += len(block.payload)
        self._next_frame = block.output_end_frame

    # -- consumer ------------------------------------------------------------

    def wait_for_data(self, timeout: float) -> bool:
        """Wait until data is queued; returns False on timeout or close."""

        with self._condition:
            if self._queued_bytes or self._closed:
                return not self._closed
            self._condition.wait_for(
                lambda: self._queued_bytes > 0 or self._closed,
                timeout=timeout,
            )
            return bool(self._queued_bytes) and not self._closed

    def write_into(self, write: Callable[[memoryview], int]) -> int:
        """Hand queued bytes to ``write``; returns the bytes accepted.

        ``write`` returns how many bytes it accepted (0..len).  Only consumed
        bytes leave the queue, so a partial device write keeps the remainder
        for the next call and keeps the absolute grid intact.
        """

        with self._condition:
            if self._closed or not self._blocks:
                return 0
            written = 0
            while self._blocks:
                block = self._blocks[0]
                view = memoryview(block.payload)[self._offset :]
                accepted = int(write(view))
                if accepted < 0:
                    raise PlaybackPortFailure(
                        PlaybackErrorKind.AUDIO_DEVICE,
                        "audio_output_io_failed",
                        "Audio device rejected PCM data",
                    )
                if accepted == 0:
                    break
                if accepted > len(view):
                    raise PlaybackPortFailure(
                        PlaybackErrorKind.AUDIO_DEVICE,
                        "audio_output_io_failed",
                        "Audio device accepted more bytes than offered",
                    )
                written += accepted
                self._queued_bytes -= accepted
                self._offset += accepted
                if self._offset < len(block.payload):
                    break
                self._blocks.pop(0)
                self._offset = 0
            return written
