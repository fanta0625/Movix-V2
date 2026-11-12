"""Tests for SourcePlaybackCoordinator and SourcePlaybackState."""

import pytest

from movix.core import (
    AudioStream,
    FrameRate,
    Time,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.media.source_pts import SourcePtsNavigator
from movix.app.playback import (
    AudioDeviceObservation,
    PCMBlock,
    PlaybackErrorKind,
    PlaybackStatus,
    VisualStatus,
)
from movix.app.playback_fakes import FakeAudioDevice, FakePlaybackClock
from movix.app.playback_exclusion import (
    PlaybackExclusionArbiter,
    PlaybackTargetKind,
)
from movix.app.source_playback import (
    SourceAudioSegment,
    SourceAudioWindow,
    SourcePlaybackCoordinator,
    SourcePlaybackState,
)
from movix.media import bytes_per_output_frame


def _sample_navigator(
    *,
    offset: Time = Time.zero(),
    duration: Time = Time(1, 1),
    fps: int = 10,
) -> SourcePtsNavigator:
    stream = VideoStream(
        id="stream-v1",
        duration=duration,
        presentation_offset=offset,
        frame_rate_mode=VideoFrameRateMode.CONSTANT,
        frame_rate=FrameRate(fps, 1),
        display_transform=VideoDisplayTransform(),
    )
    return SourcePtsNavigator.from_video_stream(stream)


def test_source_playback_coordinator_initial_state() -> None:
    navigator = _sample_navigator()
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
    )

    state = coordinator.state
    assert state.asset_id == "asset-1"
    assert state.stream_id == "stream-1"
    assert state.generation == 1
    assert state.device_epoch == 1
    assert state.position == Time.zero()
    assert not state.is_source_end
    assert not state.requested_playing
    assert state.playback_status is PlaybackStatus.PAUSED
    assert state.visual_status is VisualStatus.FRAME
    assert not state.is_scrubbing
    assert state.frame_index == 0
    assert state.error is None


def test_source_playback_coordinator_play_pause_resume_toggle() -> None:
    clock = FakePlaybackClock(Time.zero())
    navigator = _sample_navigator()
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
        clock=clock,
    )

    # Play
    coordinator.play()
    assert coordinator.state.requested_playing is True
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING
    assert coordinator.state.is_playing is True

    # Pause
    coordinator.pause()
    assert coordinator.state.requested_playing is False
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.state.is_playing is False

    # Resume
    coordinator.resume()
    assert coordinator.state.requested_playing is True
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING

    # Toggle when playing -> pauses
    coordinator.toggle()
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED

    # Toggle when paused -> plays
    coordinator.toggle()
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING


def test_source_playback_coordinator_seek_stays_paused() -> None:
    # ENFORCES OPEN-005: Source discrete seek establishes target and remains strictly PAUSED.
    clock = FakePlaybackClock(Time.zero())
    navigator = _sample_navigator(duration=Time(5, 1))
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
        clock=clock,
    )

    # 1. Seek from paused state
    gen0 = coordinator.generation
    epoch0 = coordinator.device_epoch
    coordinator.seek(Time(2, 1))

    assert coordinator.state.position == Time(2, 1)
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.state.requested_playing is False
    assert not coordinator.state.is_source_end
    assert coordinator.state.generation == gen0 + 1
    assert coordinator.state.device_epoch == epoch0 + 1
    assert coordinator.state.frame_index == 20

    # 2. Seek while playing -> must transition to PAUSED
    coordinator.play()
    assert coordinator.state.is_playing is True

    coordinator.seek(Time(3, 1))
    assert coordinator.state.position == Time(3, 1)
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.state.requested_playing is False

    # 3. Seek to or past source end -> clamps and enters source_end
    coordinator.seek(Time(10, 1))
    assert coordinator.state.position == Time(5, 1)
    assert coordinator.state.is_source_end is True
    assert coordinator.state.frame_index is None

    # 4. Seek before source start -> clamps to start
    coordinator.seek(Time(-1, 1))  # clamps to 0
    assert coordinator.state.position == Time.zero()
    assert not coordinator.state.is_source_end
    assert coordinator.state.frame_index == 0


def test_source_playback_coordinator_scrub_latest_wins_and_stays_paused() -> None:
    # ENFORCES OPEN-005: Scrub is completely silent, applies latest-wins, remains PAUSED upon release.
    navigator = _sample_navigator(duration=Time(5, 1))
    audio_device = FakeAudioDevice()
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
        audio_device_factory=lambda: audio_device,
    )

    # Start scrub
    coordinator.start_scrub()
    assert coordinator.state.is_scrubbing is True
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.state.requested_playing is False

    # Intermediate scrub updates increment generation (latest-wins)
    gen_before = coordinator.generation
    coordinator.update_scrub(Time(1, 1))
    assert coordinator.state.position == Time(1, 1)
    assert coordinator.state.generation == gen_before + 1

    coordinator.update_scrub(Time(2, 1))
    assert coordinator.state.position == Time(2, 1)
    assert coordinator.state.generation == gen_before + 2

    # Release scrub -> remains PAUSED
    coordinator.release_scrub()
    assert coordinator.state.is_scrubbing is False
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.state.requested_playing is False
    assert coordinator.state.position == Time(2, 1)


def test_source_playback_coordinator_frame_stepping() -> None:
    # 10 fps CFR video: 0.0s, 0.1s, 0.2s, ..., 0.9s, source_end=1.0s
    navigator = _sample_navigator(duration=Time(1, 1), fps=10)
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
    )

    # Step next from frame 0
    coordinator.step_next()
    assert coordinator.state.position == Time(1, 10)
    assert coordinator.state.frame_index == 1
    assert not coordinator.state.is_source_end
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED

    # Step previous back to frame 0
    coordinator.step_previous()
    assert coordinator.state.position == Time.zero()
    assert coordinator.state.frame_index == 0

    # Step previous at frame 0 stays at frame 0
    coordinator.step_previous()
    assert coordinator.state.position == Time.zero()
    assert coordinator.state.frame_index == 0

    # Seek to last actual frame (0.9s, frame 9)
    coordinator.seek(Time(9, 10))
    assert coordinator.state.frame_index == 9
    assert not coordinator.state.is_source_end

    # Step next from last actual frame enters source end!
    coordinator.step_next()
    assert coordinator.state.position == Time(1, 1)
    assert coordinator.state.is_source_end is True
    assert coordinator.state.frame_index is None

    # Step previous from source end returns to last actual frame (0.9s)!
    coordinator.step_previous()
    assert coordinator.state.position == Time(9, 10)
    assert coordinator.state.is_source_end is False
    assert coordinator.state.frame_index == 9


def test_source_playback_coordinator_mutual_exclusion_protocol() -> None:
    arbiter = PlaybackExclusionArbiter()
    program_paused_calls = 0

    def on_program_pause() -> None:
        nonlocal program_paused_calls
        program_paused_calls += 1

    arbiter.register_program(on_program_pause)

    navigator = _sample_navigator()
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
        exclusion_port=arbiter,
    )

    # Register coordinator's pause callback with arbiter
    arbiter.register_source(coordinator.pause)

    # 1. Source plays -> Program is paused via arbiter
    coordinator.play()
    assert program_paused_calls == 1
    assert coordinator.state.is_playing is True
    assert arbiter.active_target is PlaybackTargetKind.SOURCE

    # 2. Program plays -> Source is paused via arbiter
    arbiter.notify_playing(PlaybackTargetKind.PROGRAM)
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.state.requested_playing is False
    assert arbiter.active_target is PlaybackTargetKind.PROGRAM


def test_source_playback_coordinator_pump_and_eos() -> None:
    clock = FakePlaybackClock(Time.zero())
    navigator = _sample_navigator(duration=Time(1, 1))
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
        clock=clock,
    )

    coordinator.play()
    assert coordinator.state.is_playing is True

    # Advance clock by 500ms
    clock.advance(Time(1, 2))
    coordinator.pump()
    assert coordinator.state.position == Time(1, 2)
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING

    # Advance clock past duration (another 600ms -> total 1100ms >= 1000ms)
    clock.advance(Time(3, 5))
    coordinator.pump()

    # Transitions to ENDED at source_end
    assert coordinator.state.position == Time(1, 1)
    assert coordinator.state.is_source_end is True
    assert coordinator.state.playback_status is PlaybackStatus.ENDED
    assert coordinator.state.requested_playing is False

    # Playing from ENDED rewinds to start and plays
    coordinator.play()
    assert coordinator.state.position == Time.zero()
    assert coordinator.state.is_source_end is False
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING


def test_source_playback_coordinator_tab_switch_and_stale() -> None:
    clock = FakePlaybackClock(Time.zero())
    navigator = _sample_navigator(duration=Time(5, 1))
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
        clock=clock,
    )

    coordinator.play()
    assert coordinator.state.is_playing is True

    # Tab switch away immediately pauses
    coordinator.handle_tab_switch_away()
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.state.requested_playing is False

    # Stale generation check
    gen = coordinator.generation
    assert not coordinator.is_stale_generation(gen)
    assert coordinator.is_stale_generation(gen - 1)
    assert coordinator.is_stale_generation(gen + 1)

    # Invalidate media increments generation
    coordinator.invalidate_media()
    assert coordinator.generation == gen + 1
    assert coordinator.is_stale_generation(gen)

    # Close coordinator
    coordinator.close()
    assert coordinator.state.playback_status is PlaybackStatus.CLOSED

    # Any action on closed coordinator raises RuntimeError
    with pytest.raises(RuntimeError, match="closed"):
        coordinator.play()

    with pytest.raises(RuntimeError, match="closed"):
        coordinator.seek(Time(1, 1))

    with pytest.raises(RuntimeError, match="closed"):
        coordinator.step_next()


def test_source_playback_coordinator_audio_only_stream() -> None:
    audio_stream = AudioStream(
        id="stream-a1",
        duration=Time(10, 1),
        presentation_offset=Time.zero(),
        sample_rate=48000,
    )
    navigator = SourcePtsNavigator.from_audio_stream(audio_stream)
    devices: list[FakeAudioDevice] = []
    clock = FakePlaybackClock(Time.zero())

    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-audio",
        stream_id="stream-a1",
        navigator=navigator,
        audio_device_factory=lambda: devices.append(FakeAudioDevice())
        or devices[-1],
        audio_stream=audio_stream,
        clock=clock,
    )

    assert coordinator.state.visual_status is VisualStatus.GAP
    assert coordinator.state.frame_index is None

    # Play audio-only stream: the session opens on its own device epoch and the
    # bounded first window is offered for decoding.
    coordinator.play()
    assert coordinator.state.is_playing is True
    assert len(devices) == 1
    assert devices[0].current_epoch == coordinator.device_epoch
    assert coordinator.take_audio_window() is not None

    # Attempting to step frames on audio-only raises ValueError
    with pytest.raises(ValueError, match="unavailable for audio-only"):
        coordinator.step_next()

    with pytest.raises(ValueError, match="unavailable for audio-only"):
        coordinator.step_previous()

    # Seek advances position, stops the old sound and releases the device
    coordinator.seek(Time(4, 1))
    assert coordinator.state.position == Time(4, 1)
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.audio_device is None
    assert coordinator.take_audio_window() is None


def test_source_playback_coordinator_input_validation() -> None:
    navigator = _sample_navigator()

    # Empty asset_id
    with pytest.raises(ValueError, match="asset_id"):
        SourcePlaybackCoordinator(
            asset_id="",
            stream_id="stream-1",
            navigator=navigator,
        )

    # Empty stream_id
    with pytest.raises(ValueError, match="stream_id"):
        SourcePlaybackCoordinator(
            asset_id="asset-1",
            stream_id="",
            navigator=navigator,
        )

    # Invalid navigator type
    with pytest.raises(TypeError, match="navigator"):
        SourcePlaybackCoordinator(
            asset_id="asset-1",
            stream_id="stream-1",
            navigator="not-a-navigator",  # type: ignore
        )

    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
    )

    # Seek non-Time
    with pytest.raises(TypeError, match="target must be a Time"):
        coordinator.seek(1.5)  # type: ignore

    # Update scrub non-Time
    coordinator.start_scrub()
    with pytest.raises(TypeError, match="target must be a Time"):
        coordinator.update_scrub("not-time")  # type: ignore
    coordinator.release_scrub()



def test_source_playback_coordinator_stop_returns_to_source_start() -> None:
    clock = FakePlaybackClock(Time.zero())
    audio = FakeAudioDevice()
    navigator = _sample_navigator(offset=Time(2, 1), duration=Time(5, 1))
    arbiter = PlaybackExclusionArbiter()
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-1",
        navigator=navigator,
        clock=clock,
        audio_device_factory=lambda: audio,
        exclusion_port=arbiter,
    )

    coordinator.seek(Time(4, 1))
    generation_before = coordinator.generation
    coordinator.play()
    clock.advance(Time(1, 2))
    coordinator.pump()
    assert coordinator.state.position > Time.zero()

    # Stop is PM-REQ-003 "Go to Source Start": playback halts, the position
    # returns to the source presentation start and the state stays PAUSED.
    stopped = coordinator.stop()
    assert stopped.playback_status is PlaybackStatus.PAUSED
    assert stopped.requested_playing is False
    assert stopped.is_playing is False
    assert stopped.position == navigator.source_start
    assert stopped.is_source_end is False
    assert stopped.frame_index == 0
    assert coordinator.generation > generation_before
    assert arbiter.active_target is None

    # A stop while already stopped is idempotent and never starts playback.
    again = coordinator.stop()
    assert again.position == navigator.source_start
    assert again.playback_status is PlaybackStatus.PAUSED

    coordinator.close()
    with pytest.raises(RuntimeError, match="closed"):
        coordinator.stop()


# ---------------------------------------------------------------------------
# Monitored Source audio (video track + audio-only audition)
# ---------------------------------------------------------------------------
_RATE = 48_000


def _audio_stream(
    duration: Time = Time(5, 1),
    *,
    offset: Time = Time.zero(),
    stream_id: str = "stream-audio",
) -> AudioStream:
    return AudioStream(
        id=stream_id,
        duration=duration,
        presentation_offset=offset,
        sample_rate=_RATE,
    )


def _audio_coordinator(
    *,
    duration: Time = Time(5, 1),
    audio_duration: Time | None = None,
    offset: Time = Time.zero(),
    audio_offset: Time = Time.zero(),
    serial: int = 0,
) -> tuple[SourcePlaybackCoordinator, list[FakeAudioDevice], FakePlaybackClock]:
    """Coordinator whose monitored audio content may differ from its picture."""

    navigator = _sample_navigator(offset=offset, duration=duration)
    devices: list[FakeAudioDevice] = []

    def factory() -> FakeAudioDevice:
        devices.append(FakeAudioDevice())
        return devices[-1]

    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=navigator,
        clock=FakePlaybackClock(Time.zero()),
        audio_device_factory=factory,
        audio_stream=_audio_stream(
            duration if audio_duration is None else audio_duration,
            offset=audio_offset,
            stream_id=f"stream-audio-{serial}",
        ),
    )
    clock = coordinator._clock  # type: ignore[attr-defined]
    return coordinator, devices, clock


def _deliver(
    coordinator: SourcePlaybackCoordinator,
    device: FakeAudioDevice,
    *,
    marker: int = 7,
) -> SourceAudioWindow:
    """Decode-and-deliver exactly the window the transport asked for."""

    window = coordinator.take_audio_window()
    assert window is not None
    _deliver_window(coordinator, device, window, marker=marker)
    return window


def _deliver_window(
    coordinator: SourcePlaybackCoordinator,
    device: FakeAudioDevice,
    window: SourceAudioWindow,
    *,
    marker: int = 7,
) -> None:
    """Deliver one already-taken window as audible, non-silent PCM."""

    frame_bytes = bytes_per_output_frame(device.output_spec)
    frames = window.output_end_frame - window.output_start_frame
    block = PCMBlock(
        generation=window.generation,
        device_epoch=window.device_epoch,
        output_start_frame=window.output_start_frame,
        output_end_frame=window.output_end_frame,
        payload=marker.to_bytes(2, "little") * (frames * frame_bytes // 2),
    )
    coordinator.accept_audio_segment(
        SourceAudioSegment(window=window, blocks=(block,))
    )


def _play_until_end(
    coordinator: SourcePlaybackCoordinator,
    device: FakeAudioDevice,
    clock: FakePlaybackClock,
    *,
    step_frames: int,
    steps: int,
) -> None:
    """Consume like a device would, serving every requested window."""

    for _ in range(steps):
        if coordinator.state.playback_status is not PlaybackStatus.PLAYING:
            return
        clock.advance(Time(step_frames, _RATE))
        device.advance_frames(step_frames)
        coordinator.pump()
        while True:
            pending = coordinator.take_audio_window()
            if pending is None:
                break
            _deliver_window(coordinator, device, pending)
        if coordinator.state.playback_status is PlaybackStatus.ENDED:
            return


def test_source_playback_writes_audio_pcm_and_follows_device_clock() -> None:
    """The regression: playing a Source with audio must emit real PCM.

    Before this wiring the coordinator reported an ``AUDIO_DEVICE`` clock but
    wrote zero blocks and advanced the position on the monotonic clock, which is
    exactly "Source 播放没有声音".
    """

    coordinator, devices, _clock = _audio_coordinator()
    coordinator.play()

    assert coordinator.state.clock_kind.value == "audio_device"
    assert len(devices) == 1
    device = devices[0]
    assert device.accepted_blocks == ()
    window = _deliver(coordinator, device)

    # The first window is audible content starting at the source start.
    assert window.source_range.start == Time.zero()
    assert window.timeline_range.start == Time.zero()
    assert len(device.accepted_blocks) == 1
    block = device.accepted_blocks[0]
    assert block.output_start_frame == 0
    assert block.payload != bytes(len(block.payload))
    assert device.effects[-1][0] == "start"

    # Refill is bounded and only starts once the accepted window runs low.
    assert coordinator.take_audio_window() is None

    # Position now comes from the audio the device actually processed.
    clock = coordinator._clock
    clock.advance(Time(2, 1))  # type: ignore[attr-defined]
    device.advance_frames(_RATE // 5)
    coordinator.pump()
    assert coordinator.state.position == Time(1, 5)
    assert coordinator.state.is_playing is True
    # 300 ms of the accepted window is still queued: still above the threshold.
    assert coordinator.take_audio_window() is None

    # Once the accepted window runs low the next bounded window is requested.
    clock.advance(Time(2, 1))  # type: ignore[attr-defined]
    device.advance_frames(_RATE // 5)
    coordinator.pump()
    assert coordinator.state.position == Time(2, 5)
    next_window = coordinator.take_audio_window()
    assert next_window is not None
    assert next_window.timeline_range.start == Time(1, 2)
    assert next_window.generation == coordinator.generation


def test_source_playback_pause_releases_device_and_stops_consumption() -> None:
    coordinator, devices, _clock = _audio_coordinator()
    coordinator.play()
    device = devices[0]
    _deliver(coordinator, device)

    paused = coordinator.pause()
    assert paused.playback_status is PlaybackStatus.PAUSED
    assert paused.requested_playing is False
    assert coordinator.audio_device is None
    assert coordinator.take_audio_window() is None
    # Pausing stops and closes the owned device session.
    assert ("stop", device.current_epoch) in device.effects
    assert device.effects[-1] == ("close", device.current_epoch)

    position = coordinator.state.position
    coordinator.pump()
    assert coordinator.state.position == position

    # Resuming opens a fresh session and plays from the paused position.
    resumed = coordinator.play()
    assert resumed.is_playing is True
    assert len(devices) == 2
    resumed_device = devices[1]
    window = _deliver(coordinator, resumed_device)
    assert window.timeline_range.start == position
    assert window.source_range.start == position


def test_source_playback_seek_drops_old_audio_and_uses_new_position() -> None:
    coordinator, devices, clock = _audio_coordinator(duration=Time(10, 1))
    coordinator.play()
    device = devices[0]
    _deliver(coordinator, device)
    clock.advance(Time(1, 1))  # type: ignore[attr-defined]
    device.advance_frames(_RATE // 2)
    coordinator.pump()
    in_flight = coordinator.take_audio_window()
    assert in_flight is not None
    first_block_count = len(device.accepted_blocks)

    # A discrete seek abandons the old position's sound and the in-flight work.
    coordinator.seek(Time(4, 1))
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert coordinator.audio_device is None
    coordinator.accept_audio_segment(
        SourceAudioSegment(
            window=in_flight,
            blocks=_silence_blocks(in_flight, device.output_spec),
        )
    )
    assert len(device.accepted_blocks) == first_block_count
    assert coordinator.audio_device is None

    # Playing from the new position decodes exactly the new source window.
    coordinator.play()
    new_device = devices[-1]
    window = _deliver(coordinator, new_device)
    assert window.timeline_range.start == Time(4, 1)
    assert window.source_range.start == Time(4, 1)
    assert new_device.accepted_blocks[0].output_start_frame == 4 * _RATE


def _silence_blocks(
    window: SourceAudioWindow,
    output_spec: object,
) -> tuple[PCMBlock, ...]:
    frame_bytes = bytes_per_output_frame(output_spec)  # type: ignore[arg-type]
    return (
        PCMBlock(
            generation=window.generation,
            device_epoch=window.device_epoch,
            output_start_frame=window.output_start_frame,
            output_end_frame=window.output_end_frame,
            payload=bytes(
                (window.output_end_frame - window.output_start_frame)
                * frame_bytes
            ),
        ),
    )


def test_source_playback_rejects_stale_audio_segments() -> None:
    coordinator, devices, _clock = _audio_coordinator(duration=Time(10, 1))
    coordinator.play()
    device = devices[0]
    window = coordinator.take_audio_window()
    assert window is not None

    # A newer generation (seek/step) supersedes the decoded window.
    coordinator.seek(Time(2, 1))
    coordinator.play()
    new_device = devices[-1]
    coordinator.accept_audio_segment(
        SourceAudioSegment(
            window=window,
            blocks=_silence_blocks(window, new_device.output_spec),
        )
    )
    assert new_device.accepted_blocks == ()

    current = coordinator.take_audio_window()
    assert current is not None
    # A superseded device epoch can never write into the current run.
    stale_epoch = SourceAudioWindow(
        asset_id=current.asset_id,
        stream_id=current.stream_id,
        generation=current.generation,
        device_epoch=current.device_epoch - 1,
        request_id=current.request_id,
        timeline_range=current.timeline_range,
        source_range=current.source_range,
        output_start_frame=current.output_start_frame,
        output_end_frame=current.output_end_frame,
    )
    coordinator.accept_audio_segment(
        SourceAudioSegment(
            window=stale_epoch,
            blocks=_silence_blocks(stale_epoch, new_device.output_spec),
        )
    )
    assert new_device.accepted_blocks == ()

    # A duplicated request id is not accepted twice either.
    _deliver_window(coordinator, new_device, current)
    coordinator.accept_audio_segment(
        SourceAudioSegment(
            window=current,
            blocks=_silence_blocks(current, new_device.output_spec),
        )
    )
    assert len(new_device.accepted_blocks) == 1


def test_source_playback_stop_returns_to_source_start_without_sound() -> None:
    arbiter = PlaybackExclusionArbiter()
    coordinator, devices, _clock = _audio_coordinator(
        duration=Time(5, 1), offset=Time(2, 1), audio_offset=Time(2, 1)
    )
    coordinator._exclusion_port = arbiter  # type: ignore[attr-defined]
    arbiter.register_source(coordinator.pause)
    coordinator.seek(Time(4, 1))
    coordinator.play()
    device = devices[-1]
    _deliver(coordinator, device)
    assert arbiter.active_target is PlaybackTargetKind.SOURCE

    stopped = coordinator.stop()
    assert stopped.playback_status is PlaybackStatus.PAUSED
    assert stopped.position == Time(2, 1)
    assert stopped.is_source_end is False
    assert coordinator.audio_device is None
    assert coordinator.take_audio_window() is None
    assert arbiter.active_target is None
    assert ("close", device.current_epoch) in device.effects


def test_source_playback_end_releases_device_and_ends_at_source_end() -> None:
    coordinator, devices, clock = _audio_coordinator(duration=Time(1, 1))
    coordinator.play()
    device = devices[0]
    _deliver(coordinator, device)
    _play_until_end(
        coordinator, device, clock, step_frames=_RATE // 4, steps=8
    )

    assert coordinator.state.playback_status is PlaybackStatus.ENDED
    assert coordinator.state.position == Time(1, 1)
    assert coordinator.state.is_source_end is True
    assert coordinator.audio_device is None
    assert ("close", device.current_epoch) in device.effects


def test_source_playback_device_failure_is_typed_and_retryable() -> None:
    arbiter = PlaybackExclusionArbiter()
    created: list[FakeAudioDevice] = []

    def factory() -> FakeAudioDevice:
        device = FakeAudioDevice()
        if not created:
            device.fail_next(
                "start",
                code="audio_output_fatal",
                message="device lost",
            )
        created.append(device)
        return device

    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=_sample_navigator(duration=Time(5, 1)),
        clock=FakePlaybackClock(Time.zero()),
        audio_device_factory=factory,
        audio_stream=_audio_stream(),
        exclusion_port=arbiter,
    )
    arbiter.register_source(coordinator.pause)
    coordinator.play()
    device = created[0]
    window = coordinator.take_audio_window()
    assert window is not None
    state = coordinator.accept_audio_segment(
        SourceAudioSegment(
            window=window,
            blocks=_silence_blocks(window, device.output_spec),
        )
    )

    assert state.playback_status is PlaybackStatus.ERROR
    assert state.requested_playing is False
    assert state.error is not None
    assert state.error.kind is PlaybackErrorKind.AUDIO_DEVICE
    assert state.error.code == "audio_output_fatal"
    assert coordinator.audio_device is None
    assert arbiter.active_target is None

    retried = coordinator.retry()
    assert retried.playback_status is PlaybackStatus.PAUSED
    assert retried.error is None
    assert coordinator.play().is_playing is True


def test_source_playback_decode_failure_is_reported_and_retryable() -> None:
    coordinator, devices, _clock = _audio_coordinator()
    coordinator.play()
    window = coordinator.take_audio_window()
    assert window is not None
    assert coordinator.is_current_audio_window(window) is True

    failed = coordinator.report_audio_failure(
        window,
        PlaybackErrorKind.MEDIA,
        "media_audio_decode_failed",
        "decoder failed",
    )
    assert failed.playback_status is PlaybackStatus.ERROR
    assert failed.error is not None
    assert failed.error.kind is PlaybackErrorKind.MEDIA
    assert failed.error.code == "media_audio_decode_failed"
    assert coordinator.audio_device is None
    assert devices[0].accepted_blocks == ()
    assert coordinator.retry().playback_status is PlaybackStatus.PAUSED


def test_source_playback_ignores_failure_of_an_abandoned_window() -> None:
    """A failure of a superseded window cannot fail the current run."""

    coordinator, devices, _clock = _audio_coordinator(duration=Time(10, 1))
    coordinator.play()
    abandoned = coordinator.take_audio_window()
    assert abandoned is not None

    # Pause abandons the window without decoding it.
    coordinator.pause()
    assert coordinator.is_current_audio_window(abandoned) is False
    late = coordinator.report_audio_failure(
        abandoned,
        PlaybackErrorKind.MEDIA,
        "media_audio_decode_failed",
        "decoder failed after the user paused",
    )
    assert late.playback_status is PlaybackStatus.PAUSED
    assert late.error is None

    # The next run is unaffected by the abandoned window's failure.
    coordinator.play()
    resumed = coordinator.take_audio_window()
    assert resumed is not None
    assert resumed != abandoned
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING
    assert coordinator.state.error is None
    assert coordinator.is_current_audio_window(abandoned) is False
    assert coordinator.is_current_audio_window(resumed) is True

    # A seek abandons the live window as well.
    coordinator.seek(Time(2, 1))
    assert coordinator.is_current_audio_window(resumed) is False
    stale = coordinator.report_audio_failure(
        resumed,
        PlaybackErrorKind.MEDIA,
        "media_audio_decode_failed",
        "decoder failed after the user seeks",
    )
    assert stale.playback_status is PlaybackStatus.PAUSED
    assert stale.error is None


def test_source_playback_short_content_continues_with_silence() -> None:
    """A shorter audio stream must not stall the observed picture."""

    coordinator, devices, _clock = _audio_coordinator(
        duration=Time(3, 1), audio_duration=Time(1, 1)
    )
    coordinator.play()
    device = devices[0]
    window = _deliver(coordinator, device)
    assert window.source_range.start == Time.zero()

    clock = coordinator._clock  # type: ignore[attr-defined]
    _play_until_end(
        coordinator, device, clock, step_frames=_RATE // 4, steps=12
    )

    assert coordinator.state.playback_status is not PlaybackStatus.ERROR
    # Everything past the 1 s of content is explicit silence, and the transport
    # still reached the picture's own end.
    silence = [
        block
        for block in device.accepted_blocks
        if block.payload == bytes(len(block.payload))
    ]
    assert silence
    assert device.accepted_blocks[-1].output_end_frame >= _RATE
    assert coordinator.state.position > Time(1, 1)


def test_source_playback_audio_clock_regression_is_clamped() -> None:
    coordinator, devices, clock = _audio_coordinator(duration=Time(5, 1))
    coordinator.play()
    device = devices[0]
    _deliver(coordinator, device)
    clock.advance(Time(1, 1))  # type: ignore[attr-defined]
    device.advance_frames(_RATE // 5)
    coordinator.pump()
    position = coordinator.state.position
    assert position == Time(1, 5)

    device.set_raw_observation(Time(1, 10))
    clock.advance(Time(1, 1))  # type: ignore[attr-defined]
    assert coordinator.pump().position == position
    assert (
        "source_audio_clock_regression_clamped"
        in coordinator.state.diagnostics
    )


def test_source_playback_stall_guard_fails_instead_of_pretending() -> None:
    coordinator, devices, clock = _audio_coordinator(duration=Time(5, 1))
    coordinator.play()
    device = devices[0]
    _deliver(coordinator, device)
    for _ in range(6):
        clock.advance(Time(1, 1))  # type: ignore[attr-defined]
        coordinator.pump()

    state = coordinator.state
    assert state.playback_status is PlaybackStatus.ERROR
    assert state.error is not None
    assert state.error.code == "audio_output_stalled"
    assert coordinator.audio_device is None


# ---------------------------------------------------------------------------
# Repair: failed device open must release its own device (review 1)
# ---------------------------------------------------------------------------
class _ClosingDevice(FakeAudioDevice):
    """Fake device that records teardown and can fail before it is published."""

    def __init__(
        self,
        *,
        fail_reset: bool = False,
        fail_spec: bool = False,
    ) -> None:
        super().__init__()
        self.close_calls = 0
        self.fail_spec = fail_spec
        if fail_reset:
            self.fail_next(
                "reset",
                code="audio_output_open_failed",
                message="no audio sink",
            )

    @property
    def output_spec(self):  # type: ignore[override]
        if self.fail_spec:
            raise RuntimeError("the device exposes no output format")
        return super().output_spec

    def close(self) -> None:
        self.close_calls += 1
        super().close()


class _DiscontinuityDevice(FakeAudioDevice):
    """Fake device that reports one explicit clock discontinuity on demand."""

    def __init__(self) -> None:
        super().__init__()
        self.discontinuity_pending = False

    def observation(self, *, device_epoch: int):  # type: ignore[override]
        result = super().observation(device_epoch=device_epoch)
        if not self.discontinuity_pending:
            return result
        self.discontinuity_pending = False
        return AudioDeviceObservation(
            device_epoch=result.device_epoch,
            processed_duration=result.processed_duration,
            state=result.state,
            discontinuity=True,
        )


def _coordinator_with_device_factory(
    factory,
    *,
    duration: Time = Time(5, 1),
) -> SourcePlaybackCoordinator:
    return SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=_sample_navigator(duration=duration),
        clock=FakePlaybackClock(Time.zero()),
        audio_device_factory=factory,
        audio_stream=_audio_stream(),
    )


def test_source_playback_closes_device_whose_output_spec_fails() -> None:
    created: list[_ClosingDevice] = []

    def factory() -> _ClosingDevice:
        device = _ClosingDevice(fail_spec=True)
        created.append(device)
        return device

    coordinator = _coordinator_with_device_factory(factory)
    state = coordinator.play()

    assert state.playback_status is PlaybackStatus.ERROR
    assert state.error is not None
    assert state.error.kind is PlaybackErrorKind.AUDIO_DEVICE
    assert state.error.code == "audio_output_open_failed"
    assert coordinator.audio_device is None
    # The port never became the session device, but it is still closed.
    assert created[0].close_calls == 1


def test_source_playback_retry_does_not_accumulate_failed_devices() -> None:
    created: list[_ClosingDevice] = []

    def factory() -> _ClosingDevice:
        # The first three opens fail before they are published; the fourth is
        # healthy, so the same coordinator must end with one live session only.
        device = _ClosingDevice(fail_reset=len(created) < 3)
        created.append(device)
        return device

    coordinator = _coordinator_with_device_factory(factory)
    for attempt in range(1, 4):
        state = coordinator.play()
        assert state.playback_status is PlaybackStatus.ERROR
        assert state.error is not None
        assert state.error.code == "audio_output_open_failed"
        assert coordinator.audio_device is None
        # Exactly one port per attempt, each closed exactly once: nothing
        # accumulates across repeated Retry.
        assert len(created) == attempt
        assert [device.close_calls for device in created] == [1] * attempt
        assert coordinator.retry().playback_status is PlaybackStatus.PAUSED

    # A device that opens normally still becomes the one live session.
    assert coordinator.play().playback_status is PlaybackStatus.PLAYING
    assert len(created) == 4
    assert coordinator.audio_device is created[-1]
    assert created[-1].close_calls == 0


# ---------------------------------------------------------------------------
# Repair: a segment must cover its whole window before any device write
# ---------------------------------------------------------------------------
def _broken_blocks(
    case: str,
    window: SourceAudioWindow,
    device: FakeAudioDevice,
) -> tuple[PCMBlock, ...]:
    """Build the reviewed incomplete/oversized PCM runs for one window."""

    frame_bytes = bytes_per_output_frame(device.output_spec)
    start = window.output_start_frame
    end = window.output_end_frame
    middle = start + (end - start) // 2

    def block(
        first: int,
        last: int,
        *,
        payload_frames: int | None = None,
        generation: int | None = None,
        device_epoch: int | None = None,
    ) -> PCMBlock:
        frames = last - first if payload_frames is None else payload_frames
        return PCMBlock(
            generation=(
                window.generation if generation is None else generation
            ),
            device_epoch=(
                window.device_epoch if device_epoch is None else device_epoch
            ),
            output_start_frame=first,
            output_end_frame=last,
            payload=bytes(frames * frame_bytes),
        )

    if case == "short":
        return (block(start, middle),)
    if case == "over_long":
        return (block(start, end + 1_000),)
    if case == "offset":
        return (block(start + 100, end),)
    if case == "gap":
        return (
            block(start, middle),
            block(middle + 100, end),
        )
    if case == "payload":
        return (block(start, end, payload_frames=end - start - 1),)
    if case == "identity":
        return (block(start, end, generation=window.generation - 1),)
    raise AssertionError(f"unknown case {case!r}")


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("short", "playback_buffer_discontinuity"),
        ("over_long", "playback_buffer_discontinuity"),
        ("offset", "playback_buffer_discontinuity"),
        ("gap", "playback_buffer_discontinuity"),
        ("payload", "playback_buffer_payload_invalid"),
        ("identity", "playback_buffer_identity_mismatch"),
    ],
)
def test_source_playback_rejects_incomplete_windows_before_any_write(
    case: str,
    code: str,
) -> None:
    coordinator, devices, _clock = _audio_coordinator(duration=Time(10, 1))
    coordinator.play()
    device = devices[0]
    window = coordinator.take_audio_window()
    assert window is not None

    state = coordinator.accept_audio_segment(
        SourceAudioSegment(
            window=window,
            blocks=_broken_blocks(case, window, device),
        )
    )

    assert state.playback_status is PlaybackStatus.ERROR
    assert state.error is not None
    assert state.error.kind is PlaybackErrorKind.PLAYBACK
    assert state.error.code == code
    # Nothing of the rejected run became audible: not even a valid prefix.
    assert device.accepted_blocks == ()
    assert ("write", window.device_epoch) not in device.effects
    # No half-accepted window survives the failure.
    assert coordinator.audio_device is None
    assert coordinator.take_audio_window() is None

    # Retry starts a clean session that accepts a complete window.
    assert coordinator.retry().playback_status is PlaybackStatus.PAUSED
    coordinator.play()
    retried = coordinator.take_audio_window()
    assert retried is not None
    _deliver_window(coordinator, devices[-1], retried)
    assert devices[-1].accepted_blocks != ()
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING


def test_source_playback_accepts_only_complete_windows() -> None:
    coordinator, devices, _clock = _audio_coordinator(duration=Time(10, 1))
    coordinator.play()
    device = devices[0]
    window = coordinator.take_audio_window()
    assert window is not None

    state = coordinator.accept_audio_segment(
        SourceAudioSegment(
            window=window,
            blocks=_complete_blocks(window, device),
        )
    )

    assert state.playback_status is PlaybackStatus.PLAYING
    assert state.error is None
    # Both contiguous blocks of the complete window reached the device.
    assert len(device.accepted_blocks) == 2
    assert device.accepted_blocks[0].output_start_frame == 0
    assert (
        device.accepted_blocks[-1].output_end_frame
        == window.output_end_frame
    )
    assert (
        device.accepted_blocks[0].output_end_frame
        == device.accepted_blocks[1].output_start_frame
    )


def _complete_blocks(
    window: SourceAudioWindow,
    device: FakeAudioDevice,
) -> tuple[PCMBlock, ...]:
    frame_bytes = bytes_per_output_frame(device.output_spec)
    middle = window.output_start_frame + (
        window.output_end_frame - window.output_start_frame
    ) // 2
    return tuple(
        PCMBlock(
            generation=window.generation,
            device_epoch=window.device_epoch,
            output_start_frame=first,
            output_end_frame=last,
            payload=bytes((last - first) * frame_bytes),
        )
        for first, last in (
            (window.output_start_frame, middle),
            (middle, window.output_end_frame),
        )
    )


# ---------------------------------------------------------------------------
# Repair: clock regression then recovery must not re-count consumed time
# ---------------------------------------------------------------------------
def test_source_playback_regression_recovery_does_not_double_count() -> None:
    coordinator, devices, clock = _audio_coordinator(duration=Time(5, 1))
    coordinator.play()
    device = devices[0]
    _deliver(coordinator, device)
    clock.advance(Time(1, 1))  # type: ignore[attr-defined]

    positions = []
    for frames in (9_600, 4_800, 9_600, 12_000):
        device.set_processed_frames(frames)
        positions.append(coordinator.pump().position)

    assert positions == [Time(1, 5), Time(1, 5), Time(1, 5), Time(1, 4)]
    assert (
        "source_audio_clock_regression_clamped"
        in coordinator.state.diagnostics
    )
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING


def test_source_playback_explicit_discontinuity_reanchors_clock() -> None:
    device = _DiscontinuityDevice()
    coordinator = _coordinator_with_device_factory(lambda: device)
    coordinator.play()
    _deliver(coordinator, device)
    device.set_processed_frames(9_600)
    assert coordinator.pump().position == Time(1, 5)

    # An explicit discontinuity is a new device-clock origin: the position is
    # frozen, not rewound and not advanced by the drop.
    device.set_processed_frames(4_800)
    device.discontinuity_pending = True
    frozen = coordinator.pump()
    assert frozen.position == Time(1, 5)
    assert "source_audio_clock_discontinuity" in frozen.diagnostics
    assert "source_audio_clock_regression_clamped" not in frozen.diagnostics
    assert frozen.playback_status is PlaybackStatus.PLAYING

    # Consumption after the new origin is measured from it, and the run keeps
    # exactly one device clock.
    device.set_processed_frames(7_200)
    resumed = coordinator.pump()
    assert resumed.position == Time(1, 4)
    assert coordinator.state.playback_status is PlaybackStatus.PLAYING
    # Still exactly one device clock for the run.
    assert resumed.clock_kind.value == "audio_device"
