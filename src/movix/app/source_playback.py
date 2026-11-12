"""Platform-independent Source playback coordination and transport state machine.

The coordinator is the single Source transport owner. It owns the position, the
generation/device-epoch identity, the refill decision of the monitored audio
stream and the mutual-exclusion notification. It never opens a media file: the
Qt composition root decodes one bounded window through the shared
``movix.media`` entry and returns the PCM blocks, so ``movix.app`` stays free of
Qt and PyAV.

A run with a monitored audio stream uses the audio device as its only time
basis (``PlaybackClockKind.AUDIO_DEVICE``): the position advances by the device
processed duration it observes, so picture, position and timecode observe the
same source time the listener hears. A run without monitored audio keeps the
monotonic clock. The wall clock is never a second position truth; it is only the
liveness bound of the stall guard.

Final production consumer: movix.ui.qt _WorkspaceSourceRuntime, SourceMonitorPanel,
and WorkspaceWindow tab transport controls.
Deletion condition: Only deleted or replaced if the Source Monitor architecture
and playback coordinator is superseded by an accepted ADR/Contract.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from movix.core import AudioStream, Time, TimeRange
from movix.media import audio_sample_index_at_or_after, bytes_per_output_frame
from movix.media.source_pts import SourceFrameStep, SourcePtsNavigator

from .playback import (
    AVPlaybackTuning,
    AudioDevicePort,
    AudioDeviceRunState,
    MonotonicPlaybackClock,
    PCMBlock,
    PlaybackClockKind,
    PlaybackClockPort,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackPortFailure,
    PlaybackStatus,
    VisualStatus,
)
from .playback_exclusion import PlaybackNotificationPort, PlaybackTargetKind

_AUDIO_WINDOW = Time(1, 2)
"""Bounded window of one Source audio decode request (500 ms)."""

_AUDIO_REFILL_THRESHOLD = Time(1, 5)
"""Refill once less than 200 ms of already accepted PCM is still unconsumed."""

_AUDIO_SILENCE_BLOCK = Time(1, 10)
"""Block size of explicit silence outside the monitored audio content."""

_AUDIO_STALL_TIMEOUT = Time(5, 1)
"""Wall-clock bound without any device progress while playback is requested."""

_MAX_DIAGNOSTICS = 8


@dataclass(frozen=True, slots=True)
class SourceAudioWindow:
    """One bounded audio window the Source transport needs decoded.

    ``timeline_range`` is the Source presentation range the window answers, so
    its output frames tile the absolute device grid; ``source_range`` is the
    same window in media-local time, which is what the shared decoder consumes.
    The generation/device epoch/request identity make a late decode result from
    a superseded transport state unplayable.
    """

    asset_id: str
    stream_id: str
    generation: int
    device_epoch: int
    request_id: int
    timeline_range: TimeRange
    source_range: TimeRange
    output_start_frame: int
    output_end_frame: int

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.stream_id, str) or not self.stream_id:
            raise ValueError("stream_id must be a non-empty string")
        for name in ("generation", "device_epoch", "request_id"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 1
            ):
                raise ValueError(f"{name} must be a positive integer")
        for name in ("timeline_range", "source_range"):
            if not isinstance(getattr(self, name), TimeRange):
                raise TypeError(f"{name} must be a TimeRange")
        if self.timeline_range.duration != self.source_range.duration:
            raise ValueError("window ranges must have the same duration")
        for name in ("output_start_frame", "output_end_frame"):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < 0
            ):
                raise ValueError(f"{name} must be a non-negative integer")
        if self.output_end_frame <= self.output_start_frame:
            raise ValueError("output_end_frame must exceed output_start_frame")


@dataclass(frozen=True, slots=True)
class SourceAudioSegment:
    """One decoded PCM result for exactly one :class:`SourceAudioWindow`."""

    window: SourceAudioWindow
    blocks: tuple[PCMBlock, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.window, SourceAudioWindow):
            raise TypeError("window must be a SourceAudioWindow")
        blocks = tuple(self.blocks)
        if not blocks:
            raise ValueError("blocks must not be empty")
        if any(not isinstance(block, PCMBlock) for block in blocks):
            raise TypeError("blocks must contain PCMBlock values")
        object.__setattr__(self, "blocks", blocks)


@dataclass(frozen=True, slots=True)
class SourcePlaybackState:
    """Immutable snapshot of Source Monitor playback and transport state."""

    asset_id: str
    stream_id: str
    generation: int
    device_epoch: int
    position: Time
    is_source_end: bool
    requested_playing: bool
    playback_status: PlaybackStatus
    visual_status: VisualStatus
    clock_kind: PlaybackClockKind
    is_scrubbing: bool
    frame_index: int | None
    error: PlaybackError | None
    diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.stream_id, str) or not self.stream_id:
            raise ValueError("stream_id must be a non-empty string")
        if isinstance(self.generation, bool) or not isinstance(self.generation, int) or self.generation < 1:
            raise ValueError("generation must be a positive integer")
        if isinstance(self.device_epoch, bool) or not isinstance(self.device_epoch, int) or self.device_epoch < 1:
            raise ValueError("device_epoch must be a positive integer")
        if not isinstance(self.position, Time) or self.position < Time.zero():
            raise ValueError("position must be a non-negative Time")
        if not isinstance(self.is_source_end, bool):
            raise TypeError("is_source_end must be a bool")
        if not isinstance(self.requested_playing, bool):
            raise TypeError("requested_playing must be a bool")
        if not isinstance(self.playback_status, PlaybackStatus):
            raise TypeError("playback_status must be a PlaybackStatus")
        if not isinstance(self.visual_status, VisualStatus):
            raise TypeError("visual_status must be a VisualStatus")
        if not isinstance(self.clock_kind, PlaybackClockKind):
            raise TypeError("clock_kind must be a PlaybackClockKind")
        if not isinstance(self.is_scrubbing, bool):
            raise TypeError("is_scrubbing must be a bool")

    @property
    def is_playing(self) -> bool:
        return self.playback_status is PlaybackStatus.PLAYING


class SourcePlaybackCoordinator:
    """Coordinates platform-independent Source playback transport state.

    Enforces OPEN-005, OPEN-006, OPEN-057:
    - Operates purely in source presentation time (PTS), decoupled from Sequence Program.
    - Discrete seek moves to the target position and remains strictly PAUSED.
    - Continuous scrub is completely silent, applies latest-wins, and remains PAUSED upon release.
    - Next/Previous frame steps via SourcePtsNavigator without synthesizing Program edit rate.
    - Mutually exclusive playback: playing notifies the exclusion arbiter to pause Program.
    - Manages generation and device_epoch counters to safely discard stale/late deliveries.
    - Does not touch ProjectSession, history, dirty, or project revision.
    """

    def __init__(
        self,
        *,
        asset_id: str,
        stream_id: str,
        navigator: SourcePtsNavigator,
        clock: PlaybackClockPort | None = None,
        audio_device_factory: Callable[[], AudioDevicePort] | None = None,
        audio_stream: AudioStream | None = None,
        audio_decoder: Any | None = None,
        video_decoder: Any | None = None,
        tuning: AVPlaybackTuning = AVPlaybackTuning(),
        exclusion_port: PlaybackNotificationPort | None = None,
    ) -> None:
        if not isinstance(asset_id, str) or not asset_id:
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(stream_id, str) or not stream_id:
            raise ValueError("stream_id must be a non-empty string")
        if not isinstance(navigator, SourcePtsNavigator):
            raise TypeError("navigator must be a SourcePtsNavigator instance")
        if audio_stream is not None and not isinstance(
            audio_stream, AudioStream
        ):
            raise TypeError("audio_stream must be an AudioStream or None")
        if audio_device_factory is not None and not callable(
            audio_device_factory
        ):
            raise TypeError("audio_device_factory must be callable or None")

        self._asset_id = asset_id
        self._stream_id = stream_id
        self._navigator = navigator
        self._clock = clock if clock is not None else MonotonicPlaybackClock()
        self._audio_device_factory = audio_device_factory
        self._audio_decoder = audio_decoder
        self._video_decoder = video_decoder
        self._tuning = tuning
        self._exclusion_port = exclusion_port

        # The monitored audio stream of the same Asset: its declared
        # presentation facts bound the content whose PCM may be played, and its
        # presence is what makes the audio device the run's only clock.
        self._audio_stream = audio_stream
        self._audio_clock_kind = (
            PlaybackClockKind.AUDIO_DEVICE
            if audio_stream is not None and audio_device_factory is not None
            else PlaybackClockKind.MONOTONIC
        )
        self._audio_device: AudioDevicePort | None = None
        self._audio_session_epoch = 0
        self._audio_starts_at = (
            Time.zero()
            if audio_stream is None
            else audio_stream.presentation_offset
        )
        self._audio_ends_at = (
            None
            if audio_stream is None or audio_stream.duration is None
            else self._audio_starts_at + audio_stream.duration
        )
        self._audio_anchor_frame = 0
        self._audio_written_frame = 0
        self._audio_next_time: Time | None = None
        self._audio_outstanding: SourceAudioWindow | None = None
        self._audio_outstanding_dispatched = False
        self._audio_request_id = 0
        self._audio_started = False
        self._audio_observed_idle = False
        self._audio_last_elapsed: Time | None = None
        self._audio_last_progress: Time | None = None

        self._generation = 1
        self._device_epoch = 1
        self._position = navigator.source_start
        self._is_source_end = False
        self._requested_playing = False
        self._playback_status = PlaybackStatus.PAUSED
        self._visual_status = (
            VisualStatus.FRAME if navigator.can_step else VisualStatus.GAP
        )
        self._clock_kind = self._audio_clock_kind
        self._is_scrubbing = False
        self._frame_index = 0 if navigator.can_step else None
        self._error: PlaybackError | None = None
        self._diagnostics: list[str] = []

        self._last_clock_time: Time | None = None

    @property
    def asset_id(self) -> str:
        return self._asset_id

    @property
    def stream_id(self) -> str:
        return self._stream_id

    @property
    def generation(self) -> int:
        return self._generation

    @property
    def device_epoch(self) -> int:
        return self._device_epoch

    @property
    def audio_device(self) -> AudioDevicePort | None:
        """The device port of the current audio session, or ``None``.

        The coordinator owns the session (open/reset/stop/close); the
        composition root that created the port may use this to release its
        process-local resources once the session is gone.
        """

        return self._audio_device

    @property
    def audio_stream_id(self) -> str | None:
        """The monitored audio stream of this run, or ``None`` for silence."""

        return None if self._audio_stream is None else self._audio_stream.id

    @property
    def state(self) -> SourcePlaybackState:
        return SourcePlaybackState(
            asset_id=self._asset_id,
            stream_id=self._stream_id,
            generation=self._generation,
            device_epoch=self._device_epoch,
            position=self._position,
            is_source_end=self._is_source_end,
            requested_playing=self._requested_playing,
            playback_status=self._playback_status,
            visual_status=self._visual_status,
            clock_kind=self._clock_kind,
            is_scrubbing=self._is_scrubbing,
            frame_index=self._frame_index,
            error=self._error,
            diagnostics=tuple(self._diagnostics),
        )

    def is_stale_generation(self, generation: int) -> bool:
        """True if the generation does not match current coordinator generation."""
        return generation != self._generation

    def is_stale_device_epoch(self, epoch: int) -> bool:
        """True if the epoch does not match current coordinator device epoch."""
        return epoch != self._device_epoch

    def play(self) -> SourcePlaybackState:
        """Start or resume playback from the current position."""
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot play a closed SourcePlaybackCoordinator")
        if self._playback_status is PlaybackStatus.ERROR:
            return self.state

        # If at source end or ended, rewind to source start per PM-REQ-015
        if self._is_source_end or self._playback_status is PlaybackStatus.ENDED:
            self._position = self._navigator.source_start
            self._is_source_end = False
            self._frame_index = 0 if self._navigator.can_step else None
            self._generation += 1
            self._device_epoch += 1

        if self._audio_is_device_driven() and not self._open_audio_session():
            return self.state

        self._requested_playing = True
        self._playback_status = PlaybackStatus.PLAYING
        self._last_clock_time = self._clock.now
        self._audio_last_progress = self._clock.now

        # Notify mutual exclusion arbiter to pause Program Monitor (OPEN-057)
        if self._exclusion_port is not None:
            self._exclusion_port.notify_playing(PlaybackTargetKind.SOURCE)

        self._plan_audio()

        return self.state

    def _audio_is_device_driven(self) -> bool:
        return (
            self._audio_clock_kind is PlaybackClockKind.AUDIO_DEVICE
            and self._audio_stream is not None
            and self._audio_device_factory is not None
        )

    # -- audio session and refill ---------------------------------------
    def take_audio_window(self) -> SourceAudioWindow | None:
        """Take the one outstanding bounded decode window, or ``None``.

        The window is returned exactly once so the composition root cannot
        decode the same window twice; ``accept_audio_segment`` still validates
        the full request identity, so a late or duplicated result is dropped.
        """
        if self._playback_status is not PlaybackStatus.PLAYING:
            return None
        window = self._audio_outstanding
        if window is None or self._audio_outstanding_dispatched:
            return None
        self._audio_outstanding_dispatched = True
        return window

    def accept_audio_segment(
        self, segment: SourceAudioSegment
    ) -> SourcePlaybackState:
        """Accept one decoded window for exactly the current request.

        The complete window is validated before any device write and before the
        request slot changes: the PCM must start at ``output_start_frame``,
        continue without a gap and end exactly at ``output_end_frame``. A short,
        over-long, offset or broken run is one typed playback failure with zero
        device writes, never a half-played window.

        A result from a superseded generation, device epoch or request id is
        dropped without touching the device, so abandoning a position can
        never resume its sound.
        """
        if not isinstance(segment, SourceAudioSegment):
            raise TypeError("segment must be a SourceAudioSegment")
        if self._playback_status is not PlaybackStatus.PLAYING:
            return self.state
        window = segment.window
        outstanding = self._audio_outstanding
        if outstanding is None or outstanding != window:
            return self.state
        if self._audio_device is None:
            return self.state
        if window.device_epoch != self._audio_session_epoch:
            return self.state
        if window.output_start_frame != self._audio_written_frame:
            # The buffered device grid is not where this window is supposed to
            # start; playing it would silently shift every later window.
            self._fail(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_discontinuity",
                "The window does not start at the buffered output frame",
            )
            return self.state
        if not self._validate_audio_blocks(
            segment.blocks,
            expected_start=window.output_start_frame,
            expected_end=window.output_end_frame,
        ):
            return self.state

        self._audio_outstanding = None
        self._audio_outstanding_dispatched = False
        if not self._write_audio_blocks(segment.blocks):
            return self.state
        self._audio_next_time = window.timeline_range.end
        self._plan_audio()
        return self.state

    def is_current_audio_window(self, window: SourceAudioWindow) -> bool:
        """Whether this window is the one request of the live playback run."""

        if not isinstance(window, SourceAudioWindow):
            raise TypeError("window must be a SourceAudioWindow")
        return (
            self._playback_status is PlaybackStatus.PLAYING
            and self._audio_outstanding is not None
            and self._audio_outstanding == window
        )

    def report_audio_failure(
        self,
        window: SourceAudioWindow,
        kind: PlaybackErrorKind,
        code: str,
        message: str,
    ) -> SourcePlaybackState:
        """Record one typed failure of a decoded window and stop the sound.

        A failure of a window the run already abandoned (pause, seek, Stop, tab
        switch, replaced media) is dropped: it can neither fail the current run
        nor override the current request.
        """
        if not isinstance(window, SourceAudioWindow):
            raise TypeError("window must be a SourceAudioWindow")
        if not isinstance(kind, PlaybackErrorKind):
            raise TypeError("kind must be a PlaybackErrorKind")
        if not isinstance(code, str) or not code:
            raise ValueError("code must be a non-empty string")
        if not isinstance(message, str):
            raise TypeError("message must be a string")
        if self._playback_status is PlaybackStatus.CLOSED:
            return self.state
        if not self.is_current_audio_window(window):
            return self.state
        self._fail(kind, code, message)
        return self.state

    def _open_audio_session(self) -> bool:
        factory = self._audio_device_factory
        stream = self._audio_stream
        if factory is None or stream is None:
            return False
        self._release_audio_session()
        try:
            device = factory()
        except Exception as error:
            self._fail(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_open_failed",
                str(error),
            )
            return False
        if device is None:
            self._fail(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_device_missing",
                "No audio output device is available",
            )
            return False
        try:
            rate = int(device.output_spec.sample_rate)
            self._device_epoch += 1
            self._audio_session_epoch = self._device_epoch
            anchor = self._frames_at(self._position, rate)
            device.reset(
                device_epoch=self._audio_session_epoch,
                output_start_frame=anchor,
            )
        except PlaybackPortFailure as failure:
            # The port may have opened real device resources before it failed.
            # It never became this session's device, so it is closed and dropped
            # here instead of waiting for a later release path that cannot see
            # it. A repeated Retry therefore cannot accumulate ports.
            self._discard_audio_device(device)
            self._fail(failure.kind, failure.code, str(failure))
            return False
        except Exception as error:
            self._discard_audio_device(device)
            self._fail(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_open_failed",
                str(error),
            )
            return False

        self._audio_device = device
        self._audio_anchor_frame = anchor
        self._audio_written_frame = anchor
        self._audio_next_time = self._position
        self._audio_outstanding = None
        self._audio_outstanding_dispatched = False
        self._audio_started = False
        self._audio_observed_idle = False
        self._audio_last_elapsed = self._session_elapsed(device)
        return True

    def _session_elapsed(self, device: AudioDevicePort) -> Time:
        """The processed duration the fresh session starts from (normally 0)."""

        try:
            observation = device.observation(
                device_epoch=self._audio_session_epoch
            )
        except Exception:
            return Time.zero()
        elapsed = getattr(observation, "processed_duration", None)
        if not isinstance(elapsed, Time) or elapsed < Time.zero():
            return Time.zero()
        return elapsed

    @staticmethod
    def _discard_audio_device(device: AudioDevicePort) -> None:
        """Close a port that never became the live device session."""

        try:
            device.close()
        except Exception:
            pass

    def _release_audio_session(self) -> None:
        """Stop and close the device session; drop every pending byte."""
        device = self._audio_device
        epoch = self._audio_session_epoch
        self._audio_device = None
        self._audio_outstanding = None
        self._audio_outstanding_dispatched = False
        self._audio_next_time = None
        self._audio_started = False
        self._audio_observed_idle = False
        self._audio_last_elapsed = None
        self._audio_anchor_frame = 0
        self._audio_written_frame = 0
        if device is None:
            return
        try:
            device.stop(device_epoch=epoch)
        except Exception:
            pass
        try:
            device.close()
        except Exception:
            pass

    def _plan_audio(self) -> None:
        """Decide the next bounded audio work for the current run.

        Windows fully inside the monitored audio content become one decode
        request; windows outside it become explicit silence blocks so a stream
        that is shorter than the observed picture still advances the transport
        instead of stalling it. Content is never zero-filled to hide a decode
        failure.
        """
        device = self._audio_device
        stream = self._audio_stream
        if device is None or stream is None:
            return
        if self._audio_outstanding is not None:
            return
        try:
            rate = int(device.output_spec.sample_rate)
        except Exception:
            return
        threshold = self._frames_at(_AUDIO_REFILL_THRESHOLD, rate)

        for _ in range(16):
            start = self._audio_next_time
            if start is None:
                return
            source_end = self._navigator.source_end
            if start >= source_end:
                return
            if self._queued_audio_frames(rate) >= threshold:
                return
            end = start + _AUDIO_WINDOW
            if end > source_end:
                end = source_end

            content_end = self._audio_ends_at
            if content_end is not None and start >= content_end:
                self._write_silence(start, end)
                continue
            if start < self._audio_starts_at:
                self._write_silence(start, min(end, self._audio_starts_at))
                continue
            if content_end is not None and end > content_end:
                end = content_end

            output_start = self._frames_at(start, rate)
            output_end = self._frames_at(end, rate)
            if output_end <= output_start:
                self._write_silence(start, end)
                continue

            self._audio_request_id += 1
            self._audio_outstanding = SourceAudioWindow(
                asset_id=self._asset_id,
                stream_id=stream.id,
                generation=self._generation,
                device_epoch=self._audio_session_epoch,
                request_id=self._audio_request_id,
                timeline_range=TimeRange(start, end - start),
                source_range=TimeRange(
                    start - self._audio_starts_at,
                    end - start,
                ),
                output_start_frame=output_start,
                output_end_frame=output_end,
            )
            self._audio_outstanding_dispatched = False
            return

    def _write_silence(self, start: Time, end: Time) -> None:
        device = self._audio_device
        if device is None or end <= start:
            return
        spec = device.output_spec
        rate = int(spec.sample_rate)
        frame_bytes = bytes_per_output_frame(spec)
        cursor = start
        for _ in range(64):
            if cursor >= end:
                return
            piece_end = cursor + _AUDIO_SILENCE_BLOCK
            if piece_end > end:
                piece_end = end
            output_start = self._frames_at(cursor, rate)
            output_end = self._frames_at(piece_end, rate)
            if output_end > output_start:
                block = PCMBlock(
                    generation=self._generation,
                    device_epoch=self._audio_session_epoch,
                    output_start_frame=output_start,
                    output_end_frame=output_end,
                    payload=bytes((output_end - output_start) * frame_bytes),
                )
                if not self._validate_audio_blocks(
                    (block,),
                    expected_start=self._audio_written_frame,
                    expected_end=output_end,
                ):
                    return
                if not self._write_audio_blocks((block,)):
                    return
            cursor = piece_end
            self._audio_next_time = piece_end

    def _validate_audio_blocks(
        self,
        blocks: tuple[PCMBlock, ...],
        *,
        expected_start: int,
        expected_end: int | None = None,
    ) -> bool:
        """Validate one contiguous PCM run before any byte reaches the device.

        The run must continue the absolute output grid from ``expected_start``,
        keep every payload exactly as long as its frame range and, when given,
        end exactly at ``expected_end``. Each rejection is one typed playback
        failure raised before the caller writes anything, so a rejected run can
        never leave partially played audio behind.
        """
        device = self._audio_device
        if device is None:
            return False
        frame_bytes = bytes_per_output_frame(device.output_spec)
        expected = expected_start
        for block in blocks:
            if (
                block.generation != self._generation
                or block.device_epoch != self._audio_session_epoch
            ):
                self._fail(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_buffer_identity_mismatch",
                    "PCM block identity does not match the current playback",
                )
                return False
            if block.output_start_frame != expected:
                self._fail(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_buffer_discontinuity",
                    "PCM blocks must continue the absolute device grid",
                )
                return False
            if len(block.payload) != block.output_frame_count * frame_bytes:
                self._fail(
                    PlaybackErrorKind.PLAYBACK,
                    "playback_buffer_payload_invalid",
                    "PCM payload length does not match its frame count",
                )
                return False
            expected = block.output_end_frame
        if expected_end is not None and expected != expected_end:
            self._fail(
                PlaybackErrorKind.PLAYBACK,
                "playback_buffer_discontinuity",
                "PCM must cover the whole requested output window",
            )
            return False
        return True

    def _write_audio_blocks(self, blocks: tuple[PCMBlock, ...]) -> bool:
        """Write one already validated contiguous run to the device."""
        device = self._audio_device
        if device is None:
            return False
        try:
            for block in blocks:
                device.write(block)
        except PlaybackPortFailure as failure:
            self._fail(failure.kind, failure.code, str(failure))
            return False
        except Exception as error:
            self._fail(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_write_failed",
                str(error),
            )
            return False
        self._audio_written_frame = blocks[-1].output_end_frame
        return self._start_audio_device()

    def _start_audio_device(self) -> bool:
        device = self._audio_device
        if device is None:
            return False
        if self._audio_started and not self._audio_observed_idle:
            return True
        try:
            device.start(device_epoch=self._audio_session_epoch)
        except PlaybackPortFailure as failure:
            self._fail(failure.kind, failure.code, str(failure))
            return False
        except Exception as error:
            self._fail(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_start_failed",
                str(error),
            )
            return False
        self._audio_started = True
        self._audio_observed_idle = False
        self._audio_last_progress = self._clock.now
        return True

    def _queued_audio_frames(self, rate: int) -> int:
        """Already accepted PCM frames the device has not consumed yet."""
        submitted = self._audio_written_frame
        if not self._audio_started or self._audio_last_elapsed is None:
            return max(0, submitted - self._audio_anchor_frame)
        consumed = self._audio_anchor_frame + self._frames_at(
            self._audio_last_elapsed, rate
        )
        return max(0, submitted - consumed)

    @staticmethod
    def _frames_at(at: Time, rate: int) -> int:
        return audio_sample_index_at_or_after(at, rate)

    def _fail(
        self,
        kind: PlaybackErrorKind,
        code: str,
        message: str,
    ) -> None:
        """Enter the observable, retryable failure state and stop all sound."""
        self._error = PlaybackError(
            self._generation,
            self._device_epoch,
            kind,
            code,
            message,
        )
        self._requested_playing = False
        self._playback_status = PlaybackStatus.ERROR
        self._last_clock_time = None
        self._release_audio_session()
        if self._exclusion_port is not None:
            self._exclusion_port.notify_paused(PlaybackTargetKind.SOURCE)

    def _note_diagnostic(self, code: str) -> None:
        if code in self._diagnostics:
            return
        if len(self._diagnostics) >= _MAX_DIAGNOSTICS:
            return
        self._diagnostics.append(code)

    def pause(self) -> SourcePlaybackState:
        """Freeze current stable position and pause playback."""
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot pause a closed SourcePlaybackCoordinator")

        self._requested_playing = False
        self._playback_status = PlaybackStatus.PAUSED
        self._last_clock_time = None

        # Pausing releases the device session: no byte of the paused run may be
        # left queued and no late decode may reach the output (PM-REQ-085).
        self._release_audio_session()

        if self._exclusion_port is not None:
            self._exclusion_port.notify_paused(PlaybackTargetKind.SOURCE)

        return self.state

    def resume(self) -> SourcePlaybackState:
        """Alias for play() from current position."""
        return self.play()

    def toggle(self) -> SourcePlaybackState:
        """Toggle between play and pause based on requested_playing."""
        if self._requested_playing:
            return self.pause()
        return self.play()

    def stop(self) -> SourcePlaybackState:
        """Stop playback and return to the source presentation start.

        Enforces PM-REQ-003 ``Go to Source Start``:
        - Halts playback and releases the audio device and Program exclusion.
        - Relocates the Source position to ``navigator.source_start`` and
          strictly remains PAUSED; it never starts playback.
        - Never moves the Program playhead or touches the Sequence.
        """
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot stop a closed SourcePlaybackCoordinator")
        if self._playback_status is PlaybackStatus.ERROR:
            return self.state

        self.pause()
        return self.seek(self._navigator.source_start)

    def seek(self, target: Time) -> SourcePlaybackState:
        """Perform discrete seek to target presentation time.

        Enforces OPEN-005:
        - Source discrete seek establishes new target and remains PAUSED.
        - Clamps target to [source_start, source_end].
        - Increments generation and device_epoch (supersedes pending decode requests).
        """
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot seek a closed SourcePlaybackCoordinator")
        if not isinstance(target, Time):
            raise TypeError("target must be a Time instance")

        clamped = self._navigator.clamp(target)
        self._position = clamped
        self._generation += 1
        self._device_epoch += 1

        # Enforces OPEN-005: Source discrete seek remains PAUSED
        was_playing = self._requested_playing
        self._requested_playing = False
        self._playback_status = PlaybackStatus.PAUSED
        self._last_clock_time = None

        if clamped >= self._navigator.source_end:
            self._is_source_end = True
            self._frame_index = None
        else:
            self._is_source_end = False
            self._frame_index = self._navigator.frame_index_for_time(clamped)

        if self._audio_device is not None:
            # A discrete seek stops the old position's sound immediately: the
            # queued PCM of the abandoned position can never be played again.
            self._release_audio_session()

        if was_playing and self._exclusion_port is not None:
            self._exclusion_port.notify_paused(PlaybackTargetKind.SOURCE)

        return self.state

    def start_scrub(self) -> SourcePlaybackState:
        """Enter continuous scrub mode.

        Enforces OPEN-005:
        - Scrub is completely silent.
        - Pauses normal playback if active.
        """
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot scrub a closed SourcePlaybackCoordinator")

        was_playing = self._requested_playing
        self._is_scrubbing = True
        self._requested_playing = False
        self._playback_status = PlaybackStatus.PAUSED
        self._last_clock_time = None

        # Scrub is completely silent (OPEN-005/PM-REQ-027).
        self._release_audio_session()

        if was_playing and self._exclusion_port is not None:
            self._exclusion_port.notify_paused(PlaybackTargetKind.SOURCE)

        return self.state

    def update_scrub(self, target: Time) -> SourcePlaybackState:
        """Update position during scrub using latest-wins.

        Enforces OPEN-005 & PM-REQ-029:
        - Increments generation so earlier in-flight frame decodes become stale.
        """
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot scrub a closed SourcePlaybackCoordinator")
        if not isinstance(target, Time):
            raise TypeError("target must be a Time instance")

        clamped = self._navigator.clamp(target)
        self._position = clamped
        self._generation += 1  # latest-wins: supersedes pending intermediate requests

        if clamped >= self._navigator.source_end:
            self._is_source_end = True
            self._frame_index = None
        else:
            self._is_source_end = False
            self._frame_index = self._navigator.frame_index_for_time(clamped)

        return self.state

    def release_scrub(self) -> SourcePlaybackState:
        """Release continuous scrub.

        Enforces OPEN-005:
        - Source release after scrub strictly remains PAUSED.
        """
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot release scrub on a closed SourcePlaybackCoordinator")

        self._is_scrubbing = False
        self._requested_playing = False
        self._playback_status = PlaybackStatus.PAUSED
        return self.state

    def step_next(self) -> SourcePlaybackState:
        """Step to the next discrete video presentation frame.

        Enforces PM-REQ-039 & OPEN-006:
        - Steps in PTS order.
        - At the last frame, steps to explicit source end.
        - Keeps coordinator PAUSED.
        """
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot step a closed SourcePlaybackCoordinator")

        if self._requested_playing:
            self.pause()

        step = self._navigator.step_next(self._position, at_end=self._is_source_end)
        self._position = step.position
        self._is_source_end = step.is_source_end
        self._frame_index = step.frame_index
        self._generation += 1
        return self.state

    def step_previous(self) -> SourcePlaybackState:
        """Step to the previous discrete video presentation frame.

        Enforces PM-REQ-039 & OPEN-006:
        - Steps in PTS order.
        - From source end, returns to the last actual frame.
        - Keeps coordinator PAUSED.
        """
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot step a closed SourcePlaybackCoordinator")

        if self._requested_playing:
            self.pause()

        step = self._navigator.step_previous(self._position, at_end=self._is_source_end)
        self._position = step.position
        self._is_source_end = step.is_source_end
        self._frame_index = step.frame_index
        self._generation += 1
        return self.state

    def pump(self) -> SourcePlaybackState:
        """Advance playback time while in PLAYING state.

        Exactly one clock advances the Source position per run: the monitored
        audio device when this run has one, otherwise the monotonic clock. The
        refill decision runs on the same tick, so there is no second timer and
        no second position truth.
        """
        if self._playback_status is not PlaybackStatus.PLAYING:
            return self.state

        if self._audio_is_device_driven():
            self._advance_with_audio_device()
            if self._playback_status is PlaybackStatus.PLAYING:
                self._plan_audio()
            return self.state

        self._advance_with_monotonic_clock()
        return self.state

    def _advance_with_monotonic_clock(self) -> None:
        current_clock = self._clock.now
        if self._last_clock_time is None:
            self._last_clock_time = current_clock
            return

        delta = current_clock - self._last_clock_time
        self._last_clock_time = current_clock

        if delta <= Time.zero():
            return

        self._advance_position(delta)

    def _advance_with_audio_device(self) -> None:
        """Advance by the audio the device has actually processed."""
        device = self._audio_device
        if device is None:
            return
        try:
            observation = device.observation(
                device_epoch=self._audio_session_epoch
            )
        except PlaybackPortFailure as failure:
            self._fail(failure.kind, failure.code, str(failure))
            return
        except Exception as error:
            self._fail(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_observation_failed",
                str(error),
            )
            return

        run_state = getattr(observation, "state", None)
        if run_state is AudioDeviceRunState.ERROR:
            self._fail(
                PlaybackErrorKind.AUDIO_DEVICE,
                "audio_output_fatal",
                "The audio device reported an error",
            )
            return
        self._audio_observed_idle = run_state is AudioDeviceRunState.IDLE

        elapsed = getattr(observation, "processed_duration", None)
        if not isinstance(elapsed, Time) or elapsed < Time.zero():
            self._fail(
                PlaybackErrorKind.PLAYBACK,
                "playback_clock_invalid",
                "The audio device reported an invalid clock",
            )
            return

        if getattr(observation, "discontinuity", False):
            # An explicit discontinuity is a new device-clock origin, not a
            # regression: freeze the position and re-anchor the baseline on the
            # reported value so the next tick measures real consumption again.
            # No delta is turned into progress here, and the run keeps exactly
            # one device clock.
            self._note_diagnostic("source_audio_clock_discontinuity")
            self._audio_last_elapsed = elapsed
            self._audio_last_progress = self._clock.now
            return

        previous = self._audio_last_elapsed
        if previous is None:
            self._audio_last_elapsed = elapsed
            return

        if elapsed < previous:
            # A plain regression is not progress and is not a new time origin:
            # keep the consumed high-water mark so the later recovery cannot
            # count the same device time twice (200 -> 100 -> 200 -> 250 ms
            # advances by 200 then 250 ms, never by 300 ms).
            self._note_diagnostic("source_audio_clock_regression_clamped")
            self._check_audio_stall()
            return

        self._audio_last_elapsed = elapsed
        if elapsed == previous:
            self._check_audio_stall()
            return

        self._audio_last_progress = self._clock.now
        self._advance_position(elapsed - previous)

    def _advance_position(self, delta: Time) -> None:
        new_position = self._position + delta
        if new_position >= self._navigator.source_end:
            self._position = self._navigator.source_end
            self._is_source_end = True
            self._playback_status = PlaybackStatus.ENDED
            self._requested_playing = False
            self._frame_index = None
            self._last_clock_time = None
            self._release_audio_session()

            if self._exclusion_port is not None:
                self._exclusion_port.notify_paused(PlaybackTargetKind.SOURCE)
            return

        self._position = new_position
        self._is_source_end = False
        self._frame_index = self._navigator.frame_index_for_time(new_position)

    def _check_audio_stall(self) -> None:
        """Fail an audibly silent run instead of pretending it still plays."""
        last = self._audio_last_progress
        if last is None:
            self._audio_last_progress = self._clock.now
            return
        if self._clock.now - last <= _AUDIO_STALL_TIMEOUT:
            return
        self._fail(
            PlaybackErrorKind.PLAYBACK,
            "audio_output_stalled",
            "Audio playback made no progress",
        )

    def retry(self) -> SourcePlaybackState:
        """Retry playback after an error state."""
        if self._playback_status is PlaybackStatus.ERROR:
            self._release_audio_session()
            self._error = None
            self._generation += 1
            self._device_epoch += 1
            self._playback_status = PlaybackStatus.PAUSED
        return self.state

    def handle_tab_switch_away(self) -> SourcePlaybackState:
        """Handle foreground loss when user switches to another project tab.

        Enforces PM-REQ-085: immediately pauses and stops audio.
        """
        return self.pause()

    def invalidate_media(self) -> SourcePlaybackState:
        """Invalidate decoder and buffer after media revision change or replace."""
        if self._playback_status is PlaybackStatus.CLOSED:
            return self.state
        self.pause()
        self._generation += 1
        self._device_epoch += 1
        return self.state

    def close(self) -> SourcePlaybackState:
        """Teardown and close coordinator, ports, and workers."""
        if self._playback_status is PlaybackStatus.CLOSED:
            return self.state

        self.pause()
        self._playback_status = PlaybackStatus.CLOSED
        self._visual_status = VisualStatus.ERROR
        self._generation += 1
        self._device_epoch += 1

        self._release_audio_session()

        if self._audio_decoder is not None and hasattr(self._audio_decoder, "close"):
            try:
                self._audio_decoder.close()
            except Exception:
                pass

        if self._video_decoder is not None and hasattr(self._video_decoder, "close"):
            try:
                self._video_decoder.close()
            except Exception:
                pass

        return self.state


__all__ = [
    "SourceAudioSegment",
    "SourceAudioWindow",
    "SourcePlaybackCoordinator",
    "SourcePlaybackState",
]
