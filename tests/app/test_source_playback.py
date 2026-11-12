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
from movix.app.playback import PlaybackStatus, VisualStatus
from movix.app.playback_fakes import FakeAudioDevice, FakePlaybackClock
from movix.app.playback_exclusion import (
    PlaybackExclusionArbiter,
    PlaybackTargetKind,
)
from movix.app.source_playback import (
    SourcePlaybackCoordinator,
    SourcePlaybackState,
)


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
        audio_device=audio_device,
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
    audio_device = FakeAudioDevice()
    clock = FakePlaybackClock(Time.zero())

    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-audio",
        stream_id="stream-a1",
        navigator=navigator,
        audio_device=audio_device,
        clock=clock,
    )

    assert coordinator.state.visual_status is VisualStatus.GAP
    assert coordinator.state.frame_index is None

    # Play audio-only stream
    coordinator.play()
    assert coordinator.state.is_playing is True
    assert audio_device.current_epoch == 1

    # Attempting to step frames on audio-only raises ValueError
    with pytest.raises(ValueError, match="unavailable for audio-only"):
        coordinator.step_next()

    with pytest.raises(ValueError, match="unavailable for audio-only"):
        coordinator.step_previous()

    # Seek advances position and resets audio device
    coordinator.seek(Time(4, 1))
    assert coordinator.state.position == Time(4, 1)
    assert coordinator.state.playback_status is PlaybackStatus.PAUSED
    assert audio_device.current_epoch == 2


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
        audio_device=audio,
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
