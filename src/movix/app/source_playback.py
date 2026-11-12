"""Platform-independent Source playback coordination and transport state machine.

Final production consumer: movix.ui.qt _WorkspaceSourceRuntime, SourceMonitorPanel,
and WorkspaceWindow tab transport controls.
Next wiring gate: Source Monitor Qt controller adapter wiring and Upper Splitter integration.
Deletion condition: Only deleted or replaced if the Source Monitor architecture
and playback coordinator is superseded by an accepted ADR/Contract.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from movix.core import Time
from movix.media.source_pts import SourceFrameStep, SourcePtsNavigator

from .playback import (
    AVPlaybackTuning,
    AudioDevicePort,
    AudioDeviceRunState,
    MonotonicPlaybackClock,
    PlaybackClockKind,
    PlaybackClockPort,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    VisualStatus,
)
from .playback_exclusion import PlaybackNotificationPort, PlaybackTargetKind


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
        audio_device: AudioDevicePort | None = None,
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

        self._asset_id = asset_id
        self._stream_id = stream_id
        self._navigator = navigator
        self._clock = clock if clock is not None else MonotonicPlaybackClock()
        self._audio_device = audio_device
        self._audio_decoder = audio_decoder
        self._video_decoder = video_decoder
        self._tuning = tuning
        self._exclusion_port = exclusion_port

        self._generation = 1
        self._device_epoch = 1
        self._position = navigator.source_start
        self._is_source_end = False
        self._requested_playing = False
        self._playback_status = PlaybackStatus.PAUSED
        self._visual_status = (
            VisualStatus.FRAME if navigator.can_step else VisualStatus.GAP
        )
        self._clock_kind = (
            PlaybackClockKind.AUDIO_DEVICE
            if audio_device is not None
            else PlaybackClockKind.MONOTONIC
        )
        self._is_scrubbing = False
        self._frame_index = 0 if navigator.can_step else None
        self._error: PlaybackError | None = None
        self._diagnostics: list[str] = []

        self._last_clock_time: Time | None = None

        if self._audio_device is not None:
            try:
                self._audio_device.reset(
                    device_epoch=self._device_epoch,
                    output_start_frame=0,
                )
            except Exception:
                pass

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

        self._requested_playing = True
        self._playback_status = PlaybackStatus.PLAYING
        self._last_clock_time = self._clock.now

        # Notify mutual exclusion arbiter to pause Program Monitor (OPEN-057)
        if self._exclusion_port is not None:
            self._exclusion_port.notify_playing(PlaybackTargetKind.SOURCE)

        if self._audio_device is not None:
            self._audio_device.start(device_epoch=self._device_epoch)

        return self.state

    def pause(self) -> SourcePlaybackState:
        """Freeze current stable position and pause playback."""
        if self._playback_status is PlaybackStatus.CLOSED:
            raise RuntimeError("Cannot pause a closed SourcePlaybackCoordinator")

        self._requested_playing = False
        self._playback_status = PlaybackStatus.PAUSED
        self._last_clock_time = None

        if self._audio_device is not None:
            try:
                self._audio_device.suspend(device_epoch=self._device_epoch)
            except Exception:
                pass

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
            try:
                self._audio_device.reset(
                    device_epoch=self._device_epoch,
                    output_start_frame=0,
                )
            except Exception:
                pass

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

        if self._audio_device is not None:
            try:
                self._audio_device.suspend(device_epoch=self._device_epoch)
            except Exception:
                pass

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
        """Advance playback time while in PLAYING state."""
        if self._playback_status is not PlaybackStatus.PLAYING:
            return self.state

        current_clock = self._clock.now
        if self._last_clock_time is None:
            self._last_clock_time = current_clock
            return self.state

        delta = current_clock - self._last_clock_time
        self._last_clock_time = current_clock

        if delta <= Time.zero():
            return self.state

        new_position = self._position + delta
        if new_position >= self._navigator.source_end:
            # Reached end of source presentation
            self._position = self._navigator.source_end
            self._is_source_end = True
            self._playback_status = PlaybackStatus.ENDED
            self._requested_playing = False
            self._frame_index = None
            self._last_clock_time = None

            if self._audio_device is not None:
                try:
                    self._audio_device.stop(device_epoch=self._device_epoch)
                except Exception:
                    pass

            if self._exclusion_port is not None:
                self._exclusion_port.notify_paused(PlaybackTargetKind.SOURCE)
        else:
            self._position = new_position
            self._is_source_end = False
            self._frame_index = self._navigator.frame_index_for_time(new_position)

        return self.state

    def retry(self) -> SourcePlaybackState:
        """Retry playback after an error state."""
        if self._playback_status is PlaybackStatus.ERROR:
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

        if self._audio_device is not None:
            try:
                self._audio_device.close()
            except Exception:
                pass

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
    "SourcePlaybackCoordinator",
    "SourcePlaybackState",
]
