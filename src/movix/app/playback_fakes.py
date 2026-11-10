from __future__ import annotations

from movix.core import Time
from movix.media import (
    AudioOutputSpec,
    AudioSampleFormat,
    audio_sample_index_at_or_after,
)
from movix.program import ProgramExecutionWindowVideoSample
from movix.ui import PreviewRequest

from .playback import (
    AVPreviewFrame,
    AudioDecodeRequest,
    AudioDeviceObservation,
    AudioDeviceRunState,
    PCMBlock,
    PCMBuffered,
    PlaybackErrorKind,
    PlaybackPortFailure,
)


class FakePlaybackClock:
    def __init__(self, now: Time = Time.zero()) -> None:
        if not isinstance(now, Time) or now < Time.zero():
            raise ValueError("Fake playback clock must start at a non-negative Time")
        self._now = now

    @property
    def now(self) -> Time:
        return self._now

    def advance(self, duration: Time) -> Time:
        if not isinstance(duration, Time) or duration < Time.zero():
            raise ValueError("Fake clock advance must be a non-negative Time")
        self._now = self._now + duration
        return self._now


class FakeAudioDevice:
    """Deterministic frame-backed device exposing only duration observations."""

    def __init__(
        self,
        output_spec: AudioOutputSpec = AudioOutputSpec(
            48_000,
            2,
            AudioSampleFormat.INT16,
        ),
    ) -> None:
        if not isinstance(output_spec, AudioOutputSpec):
            raise TypeError("output_spec must be an AudioOutputSpec")
        self._output_spec = output_spec
        self._current_epoch = 0
        self._output_start_frame = 0
        self._next_output_frame = 0
        self._processed_frames = 0
        self._state = AudioDeviceRunState.STOPPED
        self._raw_processed_duration: Time | None = None
        self._discontinuity = False
        self._queued_blocks: list[PCMBlock] = []
        self._accepted_blocks: list[PCMBlock] = []
        self._discarded_epochs: list[int] = []
        self._effects: list[tuple[str, int]] = []
        self._failures: dict[str, PlaybackPortFailure] = {}
        self._closed = False

    @property
    def output_spec(self) -> AudioOutputSpec:
        return self._output_spec

    @property
    def current_epoch(self) -> int:
        return self._current_epoch

    @property
    def accepts_worker_pcm(self) -> bool:
        """This deterministic device is written by the caller, not a worker."""

        return False

    def supplied_frames(self, *, device_epoch: int) -> int | None:
        """The deterministic device is fed by the caller; no worker cursor."""

        return None

    @property
    def queued_blocks(self) -> tuple[PCMBlock, ...]:
        return tuple(self._queued_blocks)

    @property
    def accepted_blocks(self) -> tuple[PCMBlock, ...]:
        return tuple(self._accepted_blocks)

    @property
    def discarded_epochs(self) -> tuple[int, ...]:
        return tuple(self._discarded_epochs)

    @property
    def effects(self) -> tuple[tuple[str, int], ...]:
        return tuple(self._effects)

    @property
    def submitted_frame_count(self) -> int:
        return self._next_output_frame - self._output_start_frame

    @property
    def processed_duration(self) -> Time:
        return Time(self._processed_frames, self._output_spec.sample_rate)

    def fail_next(
        self,
        operation: str,
        *,
        code: str,
        message: str,
    ) -> None:
        self._failures[operation] = PlaybackPortFailure(
            PlaybackErrorKind.AUDIO_DEVICE,
            code,
            message,
        )

    def reset(self, *, device_epoch: int, output_start_frame: int) -> None:
        self._ensure_open()
        self._raise_failure("reset")
        if self._current_epoch > 0:
            self._discarded_epochs.append(self._current_epoch)
        self._current_epoch = device_epoch
        self._output_start_frame = output_start_frame
        self._next_output_frame = output_start_frame
        self._processed_frames = 0
        self._state = AudioDeviceRunState.STOPPED
        self._raw_processed_duration = None
        self._discontinuity = False
        self._queued_blocks.clear()
        self._effects.append(("reset", device_epoch))

    def write(self, block: PCMBlock) -> None:
        self._ensure_open()
        self._raise_failure("write")
        if block.device_epoch != self._current_epoch:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_stale_pcm",
                "Fake device rejected PCM from a stale epoch",
            )
        if block.output_start_frame != self._next_output_frame:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_discontinuity",
                "Fake device requires continuous absolute PCM indexes",
            )
        self._queued_blocks.append(block)
        self._accepted_blocks.append(block)
        self._next_output_frame = block.output_end_frame
        self._effects.append(("write", block.device_epoch))

    def start(self, *, device_epoch: int) -> None:
        self._transition("start", device_epoch, AudioDeviceRunState.ACTIVE)

    def suspend(self, *, device_epoch: int) -> None:
        self._transition("suspend", device_epoch, AudioDeviceRunState.SUSPENDED)

    def resume(self, *, device_epoch: int) -> None:
        self._transition("resume", device_epoch, AudioDeviceRunState.ACTIVE)

    def stop(self, *, device_epoch: int) -> None:
        self._transition("stop", device_epoch, AudioDeviceRunState.STOPPED)

    def observation(self, *, device_epoch: int) -> AudioDeviceObservation:
        self._ensure_open()
        self._raise_failure("observation")
        self._require_epoch(device_epoch)
        duration = self._raw_processed_duration
        if duration is None:
            duration = Time(self._processed_frames, self._output_spec.sample_rate)
        observation = AudioDeviceObservation(
            device_epoch=device_epoch,
            processed_duration=duration,
            state=self._state,
            discontinuity=self._discontinuity,
        )
        self._discontinuity = False
        return observation

    def advance_frames(self, frame_count: int) -> AudioDeviceObservation:
        self._ensure_open()
        if isinstance(frame_count, bool) or not isinstance(frame_count, int) or frame_count < 0:
            raise ValueError("frame_count must be a non-negative integer")
        if self._state is not AudioDeviceRunState.ACTIVE:
            raise RuntimeError("Fake device can advance only while active")
        self._processed_frames = min(
            self._processed_frames + frame_count,
            self.submitted_frame_count,
        )
        self._drop_fully_processed_blocks()
        self._raw_processed_duration = None
        return self.observation(device_epoch=self._current_epoch)

    def set_processed_frames(self, frame_count: int) -> AudioDeviceObservation:
        if isinstance(frame_count, bool) or not isinstance(frame_count, int) or frame_count < 0:
            raise ValueError("frame_count must be a non-negative integer")
        self._processed_frames = min(frame_count, self.submitted_frame_count)
        self._drop_fully_processed_blocks()
        self._raw_processed_duration = None
        return self.observation(device_epoch=self._current_epoch)

    def set_raw_observation(
        self,
        processed_duration: Time,
        *,
        state: AudioDeviceRunState | None = None,
    ) -> AudioDeviceObservation:
        if not isinstance(processed_duration, Time):
            raise TypeError("processed_duration must be a Time")
        self._raw_processed_duration = processed_duration
        if state is not None:
            self._state = state
        return self.observation(device_epoch=self._current_epoch)

    def idle(self) -> AudioDeviceObservation:
        self._state = AudioDeviceRunState.IDLE
        return self.observation(device_epoch=self._current_epoch)

    def drain(self) -> AudioDeviceObservation:
        self._processed_frames = self.submitted_frame_count
        self._drop_fully_processed_blocks()
        self._raw_processed_duration = None
        self._state = AudioDeviceRunState.IDLE
        return self.observation(device_epoch=self._current_epoch)

    def discontinue(self) -> AudioDeviceObservation:
        self._discontinuity = True
        return self.observation(device_epoch=self._current_epoch)

    def fatal(self) -> AudioDeviceObservation:
        self._state = AudioDeviceRunState.ERROR
        return self.observation(device_epoch=self._current_epoch)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._queued_blocks.clear()
        self._effects.append(("close", self._current_epoch))

    def _transition(
        self,
        operation: str,
        device_epoch: int,
        state: AudioDeviceRunState,
    ) -> None:
        self._ensure_open()
        self._raise_failure(operation)
        self._require_epoch(device_epoch)
        self._state = state
        self._effects.append((operation, device_epoch))

    def _require_epoch(self, device_epoch: int) -> None:
        if device_epoch != self._current_epoch:
            raise PlaybackPortFailure(
                PlaybackErrorKind.PLAYBACK,
                "playback_device_epoch_mismatch",
                "Fake device operation used a stale epoch",
            )

    def _raise_failure(self, operation: str) -> None:
        failure = self._failures.pop(operation, None)
        if failure is not None:
            raise failure

    def _drop_fully_processed_blocks(self) -> None:
        processed_end = self._output_start_frame + self._processed_frames
        self._queued_blocks = [
            block
            for block in self._queued_blocks
            if block.output_end_frame > processed_end
        ]

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Fake audio device is closed")


class FakeAudioDecoder:
    def __init__(self, *, block_target: Time = Time(1, 50)) -> None:
        if not isinstance(block_target, Time) or block_target <= Time.zero():
            raise ValueError("block_target must be a positive Time")
        self._block_target = block_target
        self._requests: list[AudioDecodeRequest] = []
        self._pending: list[AudioDecodeRequest] = []
        self._cancelled: list[AudioDecodeRequest] = []
        self._failure: PlaybackPortFailure | None = None
        self._closed = False

    @property
    def requests(self) -> tuple[AudioDecodeRequest, ...]:
        return tuple(self._requests)

    @property
    def pending_requests(self) -> tuple[AudioDecodeRequest, ...]:
        return tuple(self._pending)

    @property
    def cancelled_requests(self) -> tuple[AudioDecodeRequest, ...]:
        return tuple(self._cancelled)

    @property
    def retained_tasks(self) -> int:
        return len(self._pending)

    def fail_next_request(self, *, code: str, message: str) -> None:
        self._failure = PlaybackPortFailure(
            PlaybackErrorKind.MEDIA,
            code,
            message,
        )

    def request(self, request: AudioDecodeRequest) -> None:
        self._ensure_open()
        if self._failure is not None:
            failure = self._failure
            self._failure = None
            raise failure
        self._requests.append(request)
        self._pending.append(request)

    def complete_next(self, *, marker_byte: int = 0) -> PCMBuffered:
        self._ensure_open()
        if not self._pending:
            raise RuntimeError("Fake audio decoder has no pending request")
        if isinstance(marker_byte, bool) or not 0 <= marker_byte <= 255:
            raise ValueError("marker_byte must be between 0 and 255")
        request = self._pending.pop(0)
        rate = request.output_spec.sample_rate
        output_start = audio_sample_index_at_or_after(
            request.timeline_range.start,
            rate,
        )
        output_end = audio_sample_index_at_or_after(
            request.timeline_range.end,
            rate,
        )
        block_frames = max(
            1,
            audio_sample_index_at_or_after(self._block_target, rate),
        )
        bytes_per_frame = _bytes_per_output_frame(request.output_spec)
        blocks = []
        start = output_start
        while start < output_end:
            end = min(start + block_frames, output_end)
            blocks.append(
                PCMBlock(
                    generation=request.generation,
                    device_epoch=request.device_epoch,
                    output_start_frame=start,
                    output_end_frame=end,
                    payload=bytes([marker_byte]) * ((end - start) * bytes_per_frame),
                )
            )
            start = end
        return PCMBuffered(
            generation=request.generation,
            device_epoch=request.device_epoch,
            request_id=request.request_id,
            timeline_range=request.timeline_range,
            blocks=tuple(blocks),
        )

    def cancel(self, *, generation: int) -> None:
        remaining = []
        for request in self._pending:
            if request.generation == generation:
                self._cancelled.append(request)
            else:
                remaining.append(request)
        self._pending = remaining

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._cancelled.extend(self._pending)
        self._pending.clear()

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Fake audio decoder is closed")


class FakeVideoDecoder:
    def __init__(self) -> None:
        self._requests: list[PreviewRequest] = []
        self._pending: PreviewRequest | None = None
        self._prefetched: list[PreviewRequest] = []
        self._pending_prefetch: tuple[PreviewRequest, ...] = ()
        self._prewarmed: list[PreviewRequest] = []
        self._pending_prewarm: PreviewRequest | None = None
        self._cancelled: list[PreviewRequest] = []
        self._refreshed: list[PreviewRequest] = []
        # Speculative cancellation is tracked apart from authoritative
        # replacement: a replaced lookahead window is not a user-visible
        # request being taken away, and a later authoritative demand for the
        # same Program frame must not look like a cancelled one.
        self._cancelled_speculative: list[PreviewRequest] = []
        self._failure: PlaybackPortFailure | None = None
        self._closed = False

    @property
    def requests(self) -> tuple[PreviewRequest, ...]:
        return tuple(self._requests)

    @property
    def pending_request(self) -> PreviewRequest | None:
        return self._pending

    @property
    def prefetched_requests(self) -> tuple[PreviewRequest, ...]:
        return tuple(self._prefetched)

    @property
    def pending_prefetch(self) -> tuple[PreviewRequest, ...]:
        return self._pending_prefetch

    @property
    def prewarmed_requests(self) -> tuple[PreviewRequest, ...]:
        return tuple(self._prewarmed)

    @property
    def refreshed_requests(self) -> tuple[PreviewRequest, ...]:
        """Demands re-submitted for a decode-source change (never de-duplicated)."""

        return tuple(self._refreshed)

    @property
    def pending_prewarm(self) -> PreviewRequest | None:
        return self._pending_prewarm

    @property
    def cancelled_requests(self) -> tuple[PreviewRequest, ...]:
        return tuple(self._cancelled)

    @property
    def cancelled_speculative_requests(self) -> tuple[PreviewRequest, ...]:
        return tuple(self._cancelled_speculative)

    @property
    def retained_tasks(self) -> int:
        return 0 if self._pending is None else 1

    def fail_next_request(self, *, code: str, message: str) -> None:
        self._failure = PlaybackPortFailure(
            PlaybackErrorKind.MEDIA,
            code,
            message,
        )

    def request(
        self,
        request: PreviewRequest,
    ) -> None:
        self._ensure_open()
        if self._failure is not None:
            failure = self._failure
            self._failure = None
            raise failure
        if self._pending is not None:
            self._cancelled.append(self._pending)
        self._pending = request
        self._requests.append(request)

    def request_prepared(
        self,
        request: PreviewRequest,
    ) -> None:
        self.request(request)

    def request_refreshed(
        self,
        request: PreviewRequest,
    ) -> None:
        """Re-submit the same demand value because its decode source changed.

        Recorded separately because this is the one entry that may never be
        swallowed as a value-identical duplicate: the fake keeps no decode
        source of its own, so it only proves the owner asked for the refresh.
        """

        self.request(request)
        self._refreshed.append(request)

    def prefetch(
        self,
        requests: tuple[PreviewRequest, ...],
    ) -> None:
        requests = tuple(requests)
        if any(not isinstance(request, PreviewRequest) for request in requests):
            raise TypeError("prefetch requests must be PreviewRequest values")
        self._ensure_open()
        # A replaced window is invalidated as a whole: the decoder may not keep
        # a speculative target the Program no longer asks for.
        self._cancelled_speculative.extend(self._pending_prefetch)
        self._pending_prefetch = requests
        self._prefetched.extend(requests)

    def prewarm(
        self,
        request: PreviewRequest | None,
    ) -> None:
        self._ensure_open()
        if self._pending_prewarm is not None:
            self._cancelled_speculative.append(self._pending_prewarm)
        self._pending_prewarm = request
        if request is not None:
            self._prewarmed.append(request)

    def complete_next(self, *, label: str = "fake video frame") -> AVPreviewFrame:
        self._ensure_open()
        if self._pending is None:
            raise RuntimeError("Fake video decoder has no pending request")
        request = self._pending
        self._pending = None
        return AVPreviewFrame(
            generation=request.generation,
            clip_id=request.clip_id,
            presentation_time=request.timeline_time,
            label=label,
            raster_scale=request.raster_scale,
        )

    def frame_for(
        self,
        request: PreviewRequest,
        *,
        presentation_time: Time,
        label: str = "fake video frame",
    ) -> AVPreviewFrame:
        return AVPreviewFrame(
            generation=request.generation,
            clip_id=request.clip_id,
            presentation_time=presentation_time,
            label=label,
            raster_scale=request.raster_scale,
        )

    def cancel(self, *, generation: int) -> None:
        if self._pending is not None and self._pending.generation == generation:
            self._cancelled.append(self._pending)
            self._pending = None
        stale = tuple(
            request
            for request in self._pending_prefetch
            if request.generation == generation
        )
        if stale:
            self._cancelled_speculative.extend(stale)
            self._pending_prefetch = tuple(
                request
                for request in self._pending_prefetch
                if request.generation != generation
            )
        if (
            self._pending_prewarm is not None
            and self._pending_prewarm.generation == generation
        ):
            self._cancelled_speculative.append(self._pending_prewarm)
            self._pending_prewarm = None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._pending is not None:
            self._cancelled.append(self._pending)
            self._pending = None
        self._cancelled_speculative.extend(self._pending_prefetch)
        self._pending_prefetch = ()
        if self._pending_prewarm is not None:
            self._cancelled_speculative.append(self._pending_prewarm)
            self._pending_prewarm = None

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Fake video decoder is closed")


def _bytes_per_output_frame(output_spec: AudioOutputSpec) -> int:
    bytes_per_sample = {
        AudioSampleFormat.UINT8: 1,
        AudioSampleFormat.INT16: 2,
        AudioSampleFormat.INT32: 4,
        AudioSampleFormat.FLOAT32: 4,
    }[output_spec.sample_format]
    return output_spec.channel_count * bytes_per_sample


__all__ = [
    "FakeAudioDecoder",
    "FakeAudioDevice",
    "FakePlaybackClock",
    "FakeVideoDecoder",
]
