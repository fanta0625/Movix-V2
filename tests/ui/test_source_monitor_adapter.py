"""Tests for SourceMonitorAdapter and SourceMonitorProjection."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from movix.app.playback import PlaybackStatus
from movix.app.playback_exclusion import PlaybackExclusionArbiter
from movix.app.playback_fakes import FakePlaybackClock
from movix.app.source_playback import SourcePlaybackCoordinator
from movix.app.source_range import SourceRange, SourceRangeSession
from movix.app.target_patch import (
    PatchComponent,
    SourceAvailability,
    SourceComponent,
    TargetTrackView,
)
from movix.core import (
    AudioStream,
    FrameRate,
    Time,
    TimeRange,
    TrackKind,
    VideoDisplayTransform,
    VideoFrameRateMode,
    VideoStream,
)
from movix.media.source_pts import SourcePtsNavigator
from movix.ui.qt.source_monitor_adapter import (
    SourceMediaStatus,
    SourceMonitorAdapter,
    SourceMonitorProjection,
)


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _sample_video_navigator(
    *,
    offset: Time = Time.zero(),
    duration: Time = Time(2, 1),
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


def _sample_audio_navigator(
    *,
    offset: Time = Time.zero(),
    duration: Time = Time(2, 1),
) -> SourcePtsNavigator:
    stream = AudioStream(
        id="stream-a1",
        duration=duration,
        presentation_offset=offset,
        sample_rate=48_000,
    )
    return SourcePtsNavigator.from_audio_stream(stream)


def test_source_monitor_adapter_default_empty(qapp: QApplication) -> None:
    adapter = SourceMonitorAdapter()
    proj = adapter.projection
    assert proj.is_empty is True
    assert proj.asset_id is None
    assert proj.stream_id is None
    assert proj.media_status == SourceMediaStatus.EMPTY
    assert proj.position == Time.zero()
    assert proj.duration == Time.zero()
    assert proj.is_playing is False
    assert proj.can_step is False
    assert proj.source_range is None
    adapter.close()


def test_source_monitor_adapter_load_and_unload(qapp: QApplication) -> None:
    clock = FakePlaybackClock(Time.zero())
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=clock,
    )
    session = SourceRangeSession()
    adapter = SourceMonitorAdapter(range_session=session)

    events: list[SourceMonitorProjection] = []
    adapter.projection_changed.connect(events.append)

    # Load source
    proj = adapter.load_source(coord, media_status=SourceMediaStatus.MATCH)
    assert proj.is_empty is False
    assert proj.asset_id == "asset-1"
    assert proj.stream_id == "stream-v1"
    assert proj.media_status == SourceMediaStatus.MATCH
    assert proj.media_status_text == "Match"
    assert proj.position == Time.zero()
    assert proj.duration == Time(2, 1)
    assert proj.can_step is True
    assert proj.is_audio_only is False
    assert proj.source_range is not None
    assert proj.source_range.is_set is False

    assert len(events) == 1

    # Unload source
    unloaded = adapter.unload_source()
    assert unloaded.is_empty is True
    assert unloaded.asset_id is None
    assert len(events) == 2

    adapter.close()


def test_source_monitor_adapter_play_pause_toggle_pump(qapp: QApplication) -> None:
    clock = FakePlaybackClock(Time.zero())
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=clock,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    # Play
    proj = adapter.play()
    assert proj.is_playing is True
    assert coord.state.is_playing is True

    # Pump advance clock
    clock.advance(Time(1, 2))  # 0.5s
    proj = adapter.pump()
    assert proj.position == Time(1, 2)
    assert proj.is_playing is True

    # Pause
    proj = adapter.pause()
    assert proj.is_playing is False
    assert proj.position == Time(1, 2)

    # Toggle to play
    proj = adapter.toggle()
    assert proj.is_playing is True

    # Toggle to pause
    proj = adapter.toggle()
    assert proj.is_playing is False

    adapter.close()


def test_source_monitor_adapter_seek_remains_paused(qapp: QApplication) -> None:
    clock = FakePlaybackClock(Time.zero())
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=clock,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    adapter.play()
    assert adapter.projection.is_playing is True

    # Seek to 1s: per OPEN-005, Source discrete seek MUST remain PAUSED
    proj = adapter.seek(Time(1, 1))
    assert proj.is_playing is False
    assert proj.position == Time(1, 1)

    adapter.close()


def test_source_monitor_adapter_scrub_latest_wins_and_pauses(qapp: QApplication) -> None:
    clock = FakePlaybackClock(Time.zero())
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=clock,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    adapter.play()
    assert adapter.projection.is_playing is True

    # Start scrub
    proj = adapter.start_scrub()
    assert proj.is_scrubbing is True
    assert proj.is_playing is False

    # Update scrub to 0.4s
    gen_before = coord.generation
    proj = adapter.update_scrub(Time(4, 10))
    assert proj.position == Time(4, 10)
    assert coord.generation > gen_before

    # Release scrub: per OPEN-005, strictly remains PAUSED
    proj = adapter.release_scrub()
    assert proj.is_scrubbing is False
    assert proj.is_playing is False
    assert proj.position == Time(4, 10)

    adapter.close()


def test_source_monitor_adapter_step_frames_and_source_end(qapp: QApplication) -> None:
    nav = _sample_video_navigator(fps=10, duration=Time(3, 10))  # 3 frames: 0, 0.1, 0.2, end at 0.3
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    assert adapter.projection.position == Time.zero()
    assert not adapter.projection.is_source_end

    # Step next frame (to 0.1s)
    proj = adapter.step_next()
    assert proj.position == Time(1, 10)
    assert not proj.is_source_end

    # Step next frame (to 0.2s)
    proj = adapter.step_next()
    assert proj.position == Time(2, 10)
    assert not proj.is_source_end

    # Step next from last frame: enters explicit source end state
    proj = adapter.step_next()
    assert proj.position == Time(3, 10)
    assert proj.is_source_end is True

    # Step previous from source end: returns to last actual frame (0.2s)
    proj = adapter.step_previous()
    assert proj.position == Time(2, 10)
    assert proj.is_source_end is False

    # Step previous back to 0.1s
    proj = adapter.step_previous()
    assert proj.position == Time(1, 10)

    adapter.close()


def test_source_monitor_adapter_audio_only_stepping_disabled(qapp: QApplication) -> None:
    nav = _sample_audio_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-audio",
        stream_id="stream-a1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    assert adapter.projection.is_audio_only is True
    assert adapter.projection.can_step is False

    # Stepping next is rejected
    proj = adapter.step_next()
    assert proj.position == Time.zero()
    assert "audio-only" in proj.status_hint.lower()

    # Stepping previous is rejected
    proj = adapter.step_previous()
    assert proj.position == Time.zero()
    assert "audio-only" in proj.status_hint.lower()

    adapter.close()


def test_source_monitor_adapter_mark_in_out_clear_range(qapp: QApplication) -> None:
    nav = _sample_video_navigator(duration=Time(5, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    session = SourceRangeSession()
    adapter = SourceMonitorAdapter(coordinator=coord, range_session=session)

    assert adapter.projection.source_range.is_set is False

    # Seek to 1s and Mark In
    adapter.seek(Time(1, 1))
    proj = adapter.mark_in()
    assert proj.source_range is not None
    assert proj.source_range.in_time == Time(1, 1)
    assert proj.source_range.out_time == Time(5, 1)  # Default out is source_end

    # Seek to 3s and Mark Out
    adapter.seek(Time(3, 1))
    proj = adapter.mark_out()
    assert proj.source_range.in_time == Time(1, 1)
    assert proj.source_range.out_time == Time(3, 1)
    assert proj.source_range.duration == Time(2, 1)

    # In/Out must be in session cache (OPEN-058)
    cached = session.get_range("asset-1", "stream-v1")
    assert cached == proj.source_range

    # Rejection: Attempting to Mark In at 4s (where out is 3s) violates In < Out
    adapter.seek(Time(4, 1))
    proj = adapter.mark_in()
    # Range is preserved per PM-REQ-044
    assert proj.source_range.in_time == Time(1, 1)
    assert proj.source_range.out_time == Time(3, 1)
    assert proj.status_hint is not None

    # Clear range
    proj = adapter.clear_range()
    assert proj.source_range.is_set is False
    assert session.get_range("asset-1", "stream-v1") is None

    adapter.close()


def test_source_monitor_adapter_tab_switch_lifecycle(qapp: QApplication) -> None:
    clock = FakePlaybackClock(Time.zero())
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=clock,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    adapter.play()
    assert adapter.projection.is_playing is True

    # User switches to another tab: pauses immediately per PM-REQ-085
    proj = adapter.handle_tab_switch_away()
    assert proj.is_playing is False
    assert coord.state.is_playing is False

    # User switches back: strictly remains PAUSED per PM-REQ-085
    proj = adapter.handle_tab_switch_back()
    assert proj.is_playing is False

    adapter.close()


def test_source_monitor_adapter_stale_frame_protection(qapp: QApplication) -> None:
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    gen1 = coord.generation
    image1 = QImage(64, 64, QImage.Format.Format_RGB32)
    assert adapter.accept_video_frame(
        gen1,
        image1,
        asset_id="asset-1",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    ) is True
    assert adapter.current_frame == image1

    # Coordinator seeks: advances generation
    adapter.seek(Time(1, 1))
    gen2 = coord.generation
    assert gen2 > gen1

    # Stale delivery from gen1 is rejected
    stale_image = QImage(64, 64, QImage.Format.Format_RGB32)
    assert adapter.accept_video_frame(
        gen1,
        stale_image,
        asset_id="asset-1",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    ) is False
    # Current frame remains unchanged
    assert adapter.current_frame == image1

    # Fresh delivery from gen2 is accepted
    fresh_image = QImage(64, 64, QImage.Format.Format_RGB32)
    assert adapter.accept_video_frame(
        gen2,
        fresh_image,
        asset_id="asset-1",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    ) is True
    assert adapter.current_frame == fresh_image

    adapter.close()


def test_source_monitor_adapter_cross_source_late_delivery_rejected(
    qapp: QApplication,
) -> None:
    nav_a = _sample_video_navigator(duration=Time(2, 1))
    coord_a = SourcePlaybackCoordinator(
        asset_id="asset-A",
        stream_id="stream-v1",
        navigator=nav_a,
    )
    adapter = SourceMonitorAdapter(coordinator=coord_a)

    # Initial generation for Source A
    assert coord_a.generation == 1
    epoch_a = adapter.source_epoch

    # Now user loads Source B (which also has initial generation 1)
    nav_b = _sample_video_navigator(duration=Time(3, 1))
    coord_b = SourcePlaybackCoordinator(
        asset_id="asset-B",
        stream_id="stream-v1",
        navigator=nav_b,
    )
    assert coord_b.generation == 1
    adapter.load_source(coord_b)
    assert adapter.source_epoch > epoch_a

    # Late delivery from Source A (generation=1, but asset_id="asset-A" or old source_epoch)
    late_frame = QImage(32, 32, QImage.Format.Format_RGB32)

    # 1. Missing / invalid mandatory identity arguments are rejected
    assert not adapter.accept_video_frame(
        1, late_frame, asset_id="", stream_id="stream-v1", source_epoch=adapter.source_epoch
    )
    assert not adapter.accept_video_frame(
        1, late_frame, asset_id="asset-B", stream_id="", source_epoch=adapter.source_epoch
    )

    # 2. Rejection via mismatched asset_id
    assert not adapter.accept_video_frame(
        1,
        late_frame,
        asset_id="asset-A",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    )
    assert adapter.current_frame is None

    # 3. Rejection via mismatched source_epoch
    assert not adapter.accept_video_frame(
        1,
        late_frame,
        asset_id="asset-B",
        stream_id="stream-v1",
        source_epoch=epoch_a,
    )
    assert adapter.current_frame is None

    # 4. Same Asset/Stream reloaded: old epoch from previous load must be rejected
    epoch_b_first = adapter.source_epoch
    adapter.load_source(coord_b)  # Reload same asset-B and stream-v1
    assert adapter.source_epoch > epoch_b_first
    # Stale frame carrying old epoch_b_first is rejected even with matching asset/stream IDs
    assert not adapter.accept_video_frame(
        1,
        late_frame,
        asset_id="asset-B",
        stream_id="stream-v1",
        source_epoch=epoch_b_first,
    )
    assert adapter.current_frame is None

    # Legitimate delivery for current Source B and current epoch is accepted
    b_frame = QImage(32, 32, QImage.Format.Format_RGB32)
    assert adapter.accept_video_frame(
        1,
        b_frame,
        asset_id="asset-B",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    )
    assert adapter.current_frame == b_frame

    adapter.close()


def test_source_monitor_adapter_clears_frame_on_source_change_and_invalidate(
    qapp: QApplication,
) -> None:
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    frame = QImage(32, 32, QImage.Format.Format_RGB32)
    adapter.accept_video_frame(
        coord.generation,
        frame,
        asset_id="asset-1",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    )
    assert adapter.current_frame == frame

    cleared_events: list[Any] = []
    adapter.frame_ready.connect(cleared_events.append)

    # Invalidate media clears frame and emits None
    adapter.invalidate_media()
    assert adapter.current_frame is None
    assert None in cleared_events

    # Set frame again
    adapter.accept_video_frame(
        coord.generation,
        frame,
        asset_id="asset-1",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    )
    assert adapter.current_frame == frame

    # Load new source clears frame and emits None
    coord2 = SourcePlaybackCoordinator(
        asset_id="asset-2",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter.load_source(coord2)
    assert adapter.current_frame is None
    assert cleared_events[-1] is None

    adapter.close()


@pytest.mark.parametrize(
    "blocked_status",
    [
        SourceMediaStatus.OFFLINE,
        SourceMediaStatus.CHANGED,
        SourceMediaStatus.UNBOUND,
        SourceMediaStatus.UNSUPPORTED,
        SourceMediaStatus.BINDING_MISMATCH,
        SourceMediaStatus.DECODE_FAILURE,
    ],
)
def test_source_monitor_adapter_blocks_playback_for_invalid_media(
    qapp: QApplication,
    blocked_status: str,
) -> None:
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord, media_status=blocked_status)

    # Attempting to play on blocked media status must be intercepted
    proj = adapter.play()
    assert proj.is_playing is False
    assert coord.state.is_playing is False
    assert "blocked" in proj.status_hint.lower()

    # Toggle to play must also be intercepted
    proj = adapter.toggle()
    assert proj.is_playing is False
    assert coord.state.is_playing is False

    adapter.close()


def test_source_monitor_adapter_pauses_when_media_becomes_invalid_during_playback(
    qapp: QApplication,
) -> None:
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord, media_status=SourceMediaStatus.MATCH)

    adapter.play()
    assert adapter.projection.is_playing is True

    # Media status becomes OFFLINE while playing: adapter must immediately pause
    proj = adapter.set_media_status(SourceMediaStatus.OFFLINE)
    assert proj.is_playing is False
    assert coord.state.is_playing is False
    assert "blocked" in proj.status_hint.lower()

    adapter.close()


def test_source_monitor_adapter_non_zero_source_start(qapp: QApplication) -> None:
    nav = _sample_video_navigator(offset=Time(5, 1), duration=Time(10, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    proj = adapter.projection
    assert proj.source_start == Time(5, 1)
    assert proj.duration == Time(10, 1)
    assert proj.position == Time(5, 1)

    adapter.close()


def test_source_monitor_adapter_blocked_status_hint_clears_on_recovery(
    qapp: QApplication,
) -> None:
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord, media_status=SourceMediaStatus.OFFLINE)

    # In blocked state, hint is set upon attempting to play
    proj = adapter.play()
    assert proj.status_hint == "Playback blocked for offline media"

    # When media recovers to MATCH, blocked hint must be automatically cleared
    proj = adapter.set_media_status(SourceMediaStatus.MATCH)
    assert proj.status_hint is None

    # Again go to CHANGED
    proj = adapter.set_media_status(SourceMediaStatus.CHANGED)
    assert proj.status_hint == "Playback blocked for changed media"

    # Recover to UNVERIFIED (which is valid for playback with persistent label)
    proj = adapter.set_media_status(SourceMediaStatus.UNVERIFIED)
    assert proj.status_hint is None

    adapter.close()


def _patch_availability() -> "SourceAvailability":
    return SourceAvailability(
        asset_id="asset-1",
        components=(
            SourceComponent(PatchComponent.VIDEO, ("sv1",), None, True),
            SourceComponent(PatchComponent.AUDIO, ("sa1", "sa2"), None, True),
        ),
        common_range=TimeRange(Time.zero(), Time.seconds(10)),
        stream_ranges=(
            ("sv1", TimeRange(Time.zero(), Time.seconds(10))),
            ("sa1", TimeRange(Time.zero(), Time.seconds(10))),
            ("sa2", TimeRange(Time.zero(), Time.seconds(10))),
        ),
    )


def test_source_patch_projection_exposes_ordered_audio_selection(
    qapp: QApplication,
) -> None:
    """Q1-A: the patch projection carries the ordered audio multi-selection."""

    adapter = SourceMonitorAdapter()
    tracks = (
        TargetTrackView("v1", TrackKind.MEDIA, 0, False),
        TargetTrackView("a1", TrackKind.MEDIA, 1, False),
    )
    adapter.set_target_patch_context(_patch_availability(), tracks)
    adapter.set_source_patch("video", True, target_track_id="v1", stream_id="sv1")
    adapter.set_source_patch("audio", True, target_track_id="a1", stream_id="sa1")

    projection = adapter.target_patch_projection
    assert projection is not None
    # Default single-stream behaviour is visible to the control.
    assert projection.audio_selected_stream_ids == ("sa1",)
    assert projection.audio_viewed_stream_id is None

    # The adapter forwards the ordered multi-select check states.
    adapter.set_audio_stream_selected("sa2", True)
    adapter.set_audio_stream_selected("sa1", True)
    projection = adapter.target_patch_projection
    # Stable candidate order, never click order.
    assert projection.audio_selected_stream_ids == ("sa1", "sa2")

    # Switching the viewed stream never drops the placement selection.
    adapter.set_patch_stream("audio", "sa2")
    projection = adapter.target_patch_projection
    assert projection.audio_viewed_stream_id == "sa2"
    assert projection.audio_selected_stream_ids == ("sa1", "sa2")

    adapter.set_audio_stream_selected("sa1", False)
    projection = adapter.target_patch_projection
    assert projection.audio_selected_stream_ids == ("sa2",)

    adapter.set_source_patch("audio", False)
    projection = adapter.target_patch_projection
    assert projection.audio_patch_enabled is False
    assert projection.audio_selected_stream_ids == ()


def test_source_monitor_adapter_projects_asset_name_and_clears_on_unload(
    qapp: QApplication,
) -> None:
    nav = _sample_video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    loaded = adapter.load_source(
        coord,
        media_status=SourceMediaStatus.MATCH,
        asset_name="Beach panorama.mp4",
    )
    assert loaded.asset_name == "Beach panorama.mp4"
    assert adapter.projection.asset_name == "Beach panorama.mp4"

    # A media-metadata rename updates the presented name without reloading the
    # coordinator, so the position and range stay exactly where they are.
    adapter.seek(Time(1, 2))
    position = adapter.projection.position
    adapter.set_asset_name("Beach panorama (renamed)")
    assert adapter.projection.asset_name == "Beach panorama (renamed)"
    assert adapter.projection.position == position

    unloaded = adapter.unload_source()
    assert unloaded.asset_name is None
    adapter.close()


def test_source_monitor_adapter_stop_returns_to_source_start(
    qapp: QApplication,
) -> None:
    clock = FakePlaybackClock(Time.zero())
    nav = _sample_video_navigator(offset=Time(1, 1), duration=Time(4, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=clock,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)

    adapter.seek(Time(3, 1))
    adapter.play()
    assert adapter.projection.is_playing is True

    stopped = adapter.stop()
    assert stopped.is_playing is False
    assert stopped.position == nav.source_start
    assert adapter.projection.position == nav.source_start
    # The pump timer must not keep running after a stop.
    assert adapter._timer.isActive() is False
    adapter.close()


def test_source_monitor_adapter_clears_in_and_out_separately(
    qapp: QApplication,
) -> None:
    nav = _sample_video_navigator(offset=Time(1, 1), duration=Time(8, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    session = SourceRangeSession()
    adapter = SourceMonitorAdapter(coordinator=coord, range_session=session)

    adapter.seek(Time(3, 1))
    adapter.mark_in()
    adapter.seek(Time(6, 1))
    adapter.mark_out()
    marked = adapter.projection.source_range
    assert marked is not None
    assert marked.in_time == Time(3, 1)
    assert marked.out_time == Time(6, 1)

    position_before = adapter.projection.position
    cleared_in = adapter.clear_in()
    assert cleared_in.source_range is not None
    assert cleared_in.source_range.in_time == nav.source_start
    assert cleared_in.source_range.out_time == Time(6, 1)
    # Clearing a mark never moves the Source position (PM-REQ-046).
    assert cleared_in.position == position_before

    cleared_out = adapter.clear_out()
    assert cleared_out.source_range is not None
    assert cleared_out.source_range.in_time == nav.source_start
    assert cleared_out.source_range.out_time == nav.source_end
    assert cleared_out.position == position_before
    # The session cache follows the same endpoint edits.
    stored = session.get_range("asset-1", "stream-v1")
    assert stored is not None and stored.out_time == nav.source_end

    # Clearing both is still the explicit unset state.
    unset = adapter.clear_range()
    assert unset.source_range is not None
    assert unset.source_range.is_set is False
    assert session.get_range("asset-1", "stream-v1") is None

    # Clearing an endpoint without a set range is a no-op.
    assert adapter.clear_in().source_range is not None
    adapter.close()
