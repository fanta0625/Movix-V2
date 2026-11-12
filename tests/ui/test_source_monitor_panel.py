"""Tests for SourceMonitorPanel and SourceMonitorDriver."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from movix.app.playback import PlaybackStatus
from movix.app.playback_fakes import FakePlaybackClock
from movix.app.source_playback import SourcePlaybackCoordinator
from movix.app.source_range import SourceRange, SourceRangeSession
from movix.core import (
    AudioStream,
    FrameRate,
    Time,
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
from movix.ui.qt.source_monitor_panel import SourceMonitorPanel
from tests.ui.support.semantic import SourceMonitorDriver


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _video_navigator(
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


def _audio_navigator(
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


def test_source_monitor_shows_persistent_restricted_color_warning(
    qapp: QApplication,
) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    projection = SourceMonitorProjection(
        is_empty=False,
        asset_id="asset-a",
        stream_id="video-a",
        media_status=SourceMediaStatus.MATCH,
        media_status_text="Match",
        position=Time.zero(),
        duration=Time.seconds(1),
        source_start=Time.zero(),
        is_playing=False,
        is_scrubbing=False,
        is_source_end=False,
        can_step=True,
        is_audio_only=False,
        source_range=None,
        color_warning="confirmation_required",
    )
    panel.display_projection(projection)
    hint = panel.findChild(QLabel, "movix-source-hint")
    assert hint is not None and hint.isVisible()
    text = hint.text().lower()
    assert "restricted view" in text
    assert "not confirmed" in text
    qapp.processEvents()
    panel.close()


def test_source_monitor_controls_use_shared_linear_icons(
    qapp: QApplication,
) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()

    icon_buttons = (
        "movix-source-mark-in",
        "movix-source-mark-out",
        "movix-source-prev-frame",
        "movix-source-play",
        "movix-source-pause",
        "movix-source-next-frame",
        "movix-source-patch-video-toggle",
        "movix-source-patch-audio-toggle",
    )
    for object_name in icon_buttons:
        button = panel.findChild(QPushButton, object_name)
        assert button is not None, object_name
        assert button.text() == "", object_name
        assert not button.icon().isNull(), object_name

    panel.close()


def test_source_monitor_panel_empty_state(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()

    driver = SourceMonitorDriver(panel, application=qapp)
    driver.process_events()

    assert driver.is_empty() is True
    assert driver.media_status() == SourceMediaStatus.EMPTY
    assert "No Media" in driver.media_badge_text()
    assert "No media loaded" in driver.stage_text()
    assert "--:--:--.---" in driver.timecode_text()
    assert "Range: Unset" in driver.range_display_text()

    # Buttons must be disabled when empty
    play_btn = panel.findChild(object, "movix-source-play")
    assert not play_btn.isEnabled()
    assert not panel.findChild(object, "movix-source-pause").isEnabled()
    assert not panel.findChild(object, "movix-source-prev-frame").isEnabled()
    assert not panel.findChild(object, "movix-source-next-frame").isEnabled()
    assert not panel.findChild(object, "movix-source-mark-in").isEnabled()
    assert not panel.findChild(object, "movix-source-mark-out").isEnabled()
    assert not panel.findChild(object, "movix-source-clear-range").isEnabled()

    panel.close()


def test_source_monitor_panel_match_and_unverified_badges(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord, media_status=SourceMediaStatus.MATCH)
    panel.attach_adapter(adapter)
    driver.process_events()

    assert driver.is_empty() is False
    assert driver.media_status() == SourceMediaStatus.MATCH
    assert "Match" in driver.media_badge_text()
    assert panel.findChild(object, "movix-source-play").isEnabled()

    # Update to unverified
    adapter.set_media_status(SourceMediaStatus.UNVERIFIED)
    driver.process_events()
    assert driver.media_status() == SourceMediaStatus.UNVERIFIED
    assert "Unverified" in driver.media_badge_text()
    assert panel.findChild(object, "movix-source-play").isEnabled()

    panel.detach_adapter()
    adapter.close()
    panel.close()


@pytest.mark.parametrize(
    ("status_token", "expected_badge", "expected_stage"),
    [
        (SourceMediaStatus.OFFLINE, "Offline", "Offline"),
        (SourceMediaStatus.CHANGED, "Changed", "Changed"),
        (SourceMediaStatus.UNBOUND, "Unbound", "Unbound"),
        (SourceMediaStatus.UNSUPPORTED, "Unsupported", "Unsupported"),
        (SourceMediaStatus.BINDING_MISMATCH, "Binding Mismatch", "Binding Mismatch"),
        (SourceMediaStatus.DECODE_FAILURE, "Decode Failure", "Decode Failure"),
    ],
)
def test_source_monitor_panel_error_status_projections_and_play_disabled(
    qapp: QApplication,
    status_token: str,
    expected_badge: str,
    expected_stage: str,
) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord, media_status=status_token)
    panel.attach_adapter(adapter)
    driver.process_events()

    assert driver.media_status() == status_token
    assert expected_badge in driver.media_badge_text()
    assert expected_stage in driver.stage_text()

    # Play button MUST be strictly disabled for blocked media states
    play_btn = panel.findChild(object, "movix-source-play")
    assert not play_btn.isEnabled()

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_play_pause_intent(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    clock = FakePlaybackClock(Time.zero())
    nav = _video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=clock,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    assert driver.is_playing() is False

    # Click Play via semantic driver
    driver.click_play()
    driver.wait_for_playing(True)
    assert driver.is_playing() is True

    # Advance fake clock and pump adapter
    clock.advance(Time(1, 2))  # 0.5s
    adapter.pump()
    driver.process_events()
    assert driver.position() == Time(1, 2)

    # Click Pause via semantic driver
    driver.click_pause()
    driver.wait_for_playing(False)
    assert driver.is_playing() is False
    assert driver.position() == Time(1, 2)

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_discrete_seek_via_slider_key(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator(duration=Time(5, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    # Start playback first
    driver.click_play()
    driver.wait_for_playing(True)

    # Real widget interaction: Send discrete key right on slider to seek
    initial_pos = driver.position()
    driver.seek_via_slider_key(Qt.Key.Key_Right)
    driver.process_events()

    # Per OPEN-005: discrete seek advances position and strictly remains PAUSED
    assert driver.position() > initial_pos
    assert driver.is_playing() is False

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_scrub_latest_wins_and_pauses(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator(duration=Time(10, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    driver.click_play()
    driver.wait_for_playing(True)

    # Drag scrub to 50% (fraction 0.5 -> 5s)
    driver.drag_scrub_fraction(0.5)
    driver.process_events()

    # Per OPEN-005: Scrub pauses, applies latest-wins, and remains PAUSED upon release
    assert driver.is_playing() is False
    diff = abs((driver.position() - Time(5, 1)).to_fraction())
    assert diff < 1  # Dragged to approximately 5s within pixel rounding error

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_scrub_with_non_zero_offset(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    # Start at 5s, duration 10s -> valid range is [5s, 15s]
    nav = _video_navigator(offset=Time(5, 1), duration=Time(10, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    # Initial position is at source start (5s) -> slider must be at 0, not 50%!
    slider = panel.findChild(object, "movix-source-scrub-bar")
    assert slider.value() == 0

    # Drag scrub to 90%: target must be approx 5 + 10 * 0.9 = 14s, not 9s!
    driver.drag_scrub_fraction(0.9)
    driver.process_events()

    pos_seconds = float(driver.position().to_fraction())
    assert 13.0 <= pos_seconds <= 15.0  # Approx 14s

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_step_frames_and_source_end(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    # 3 frames at 10 fps: 0, 0.1, 0.2; end at 0.3s
    nav = _video_navigator(duration=Time(3, 10), fps=10)
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    assert driver.position() == Time.zero()
    assert not driver.is_source_end()

    # Step next frame to 0.1s
    driver.step_next_frame()
    driver.wait_for_position(Time(1, 10))

    # Step next frame to 0.2s
    driver.step_next_frame()
    driver.wait_for_position(Time(2, 10))

    # Step next from last frame: enters explicit source end state
    driver.step_next_frame()
    driver.wait_for_source_end()
    assert driver.is_source_end() is True
    assert "Source End" in driver.stage_text()

    # Step previous from source end: returns to last actual frame (0.2s)
    driver.step_previous_frame()
    driver.wait_for_position(Time(2, 10))
    assert driver.is_source_end() is False

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_audio_only_disables_stepping(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _audio_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-audio",
        stream_id="stream-a1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    assert driver.is_audio_only() is True
    assert driver.can_step() is False

    # Check that prev/next buttons are disabled
    prev_btn = panel.findChild(object, "movix-source-prev-frame")
    next_btn = panel.findChild(object, "movix-source-next-frame")
    assert not prev_btn.isEnabled()
    assert not next_btn.isEnabled()

    # Audio hint must be clearly displayed
    assert "audio-only" in driver.audio_hint_text().lower()
    assert "Audio Only" in driver.stage_text()

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_mark_in_out_clear_and_rejection_feedback(
    qapp: QApplication,
) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator(duration=Time(10, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    session = SourceRangeSession()
    adapter = SourceMonitorAdapter(coordinator=coord, range_session=session)
    panel.attach_adapter(adapter)
    driver.process_events()

    assert "Range: Unset" in driver.range_display_text()

    # Seek to 4s and Mark Out
    adapter.seek(Time(4, 1))
    driver.process_events()
    driver.mark_out()
    driver.process_events()

    assert driver.source_range().out_time == Time(4, 1)

    # Now seek to 6s and attempt to Mark In (violates In < Out because out is 4s)
    adapter.seek(Time(6, 1))
    driver.process_events()
    driver.mark_in()
    driver.process_events()

    # Rejection feedback must be visibly displayed per PM-REQ-044/045
    assert "In point must be before out point" in driver.hint_text()
    # Out point remains intact
    assert driver.source_range().out_time == Time(4, 1)

    # Seek to 2s and valid Mark In
    adapter.seek(Time(2, 1))
    driver.process_events()
    driver.mark_in()
    driver.process_events()

    # Feedback cleared after valid operation
    assert driver.hint_text() == ""
    assert driver.source_range().in_time == Time(2, 1)
    assert driver.source_range().out_time == Time(4, 1)

    # Click Clear Range
    driver.clear_range()
    driver.process_events()
    assert "Range: Unset" in driver.range_display_text()
    assert not driver.source_range().is_set

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_video_frame_rendering(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    # Create dummy video frame
    img = QImage(320, 240, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))

    # Deliver frame through adapter
    adapter.accept_video_frame(
        coord.generation,
        img,
        asset_id="asset-1",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    )
    driver.process_events()

    surface = panel.findChild(object, "movix-source-video-surface")
    assert surface.isVisible()
    assert surface.pixmap() is not None

    panel.detach_adapter()
    adapter.close()
    panel.close()


@pytest.mark.parametrize("frame_size", [(1920, 1080), (1080, 1920)])
def test_source_frame_and_scrub_remain_separate_when_shrinking(
    qapp: QApplication,
    frame_size: tuple[int, int],
) -> None:
    from movix.ui.qt.semantic_theme import _load_theme_resources

    _, style_sheet = _load_theme_resources()
    qapp.setStyleSheet(style_sheet)
    panel = SourceMonitorPanel()
    # Match the explicit minimum used by the Workspace composition.
    panel.setMinimumHeight(220)
    panel.resize(1280, 600)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)
    coordinator = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=_video_navigator(duration=Time(10, 1)),
    )
    adapter = SourceMonitorAdapter(coordinator=coordinator)
    panel.attach_adapter(adapter)
    image = QImage(*frame_size, QImage.Format.Format_RGB32)
    image.fill(QColor("blue"))
    adapter.accept_video_frame(
        coordinator.generation,
        image,
        asset_id="asset-1",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    )
    driver.process_events()
    stage = panel.findChild(object, "movix-source-stage")
    surface = panel.findChild(object, "movix-source-video-surface")
    slider = panel.findChild(object, "movix-source-scrub-bar")
    for width, height in [(1280, 400), (640, 280), (640, 220), (1280, 600)]:
        panel.resize(width, height)
        driver.process_events()
        assert stage.geometry().bottom() < slider.geometry().top()
        assert stage.contentsRect().contains(surface.geometry())
        pixmap = surface.pixmap()
        assert pixmap is not None and not pixmap.isNull()
        assert pixmap.width() <= surface.contentsRect().width()
        assert pixmap.height() <= surface.contentsRect().height()
        driver.drag_scrub_fraction(0.5)
        assert driver.is_playing() is False
        assert abs((driver.position() - Time(5, 1)).to_fraction()) < 1

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_cross_source_and_invalidation_clears_frame(
    qapp: QApplication,
) -> None:
    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav_a = _video_navigator()
    coord_a = SourcePlaybackCoordinator(
        asset_id="asset-A",
        stream_id="stream-v1",
        navigator=nav_a,
    )
    adapter = SourceMonitorAdapter(coordinator=coord_a)
    panel.attach_adapter(adapter)
    driver.process_events()

    img = QImage(320, 240, QImage.Format.Format_RGB32)
    img.fill(QColor("blue"))
    adapter.accept_video_frame(
        coord_a.generation,
        img,
        asset_id="asset-A",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    )
    driver.process_events()

    surface = panel.findChild(object, "movix-source-video-surface")
    assert surface.isVisible()

    # 1. Invalidate media: surface must clear and become hidden
    adapter.invalidate_media()
    driver.process_events()
    assert not surface.isVisible()
    assert surface.pixmap() is None or surface.pixmap().isNull()

    # Re-deliver frame
    adapter.accept_video_frame(
        coord_a.generation,
        img,
        asset_id="asset-A",
        stream_id="stream-v1",
        source_epoch=adapter.source_epoch,
    )
    driver.process_events()
    assert surface.isVisible()

    # 2. Loading new source B: surface must immediately clear and not show source A
    nav_b = _video_navigator()
    coord_b = SourcePlaybackCoordinator(
        asset_id="asset-B",
        stream_id="stream-v1",
        navigator=nav_b,
    )
    adapter.load_source(coord_b)
    driver.process_events()
    assert not surface.isVisible()
    assert surface.pixmap() is None or surface.pixmap().isNull()

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_no_inline_stylesheet(qapp: QApplication) -> None:
    panel = SourceMonitorPanel()
    # Adheres to Theme boundary: no inline setStyleSheet
    assert panel.styleSheet() == ""
    panel.close()


def test_source_monitor_panel_zh_cn_translation(qapp: QApplication) -> None:
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(application=qapp, _locale_name="zh_CN")
    try:
        panel = SourceMonitorPanel()
        panel.resize(400, 300)
        panel.show()
        driver = SourceMonitorDriver(panel, application=qapp)
        driver.process_events()

        assert "无媒体" in driver.media_badge_text()
        assert "源监视器未加载素材" in driver.stage_text()
        assert "范围：未设置" in driver.range_display_text()

        nav = _video_navigator(duration=Time(10, 1))
        coord = SourcePlaybackCoordinator(
            asset_id="asset-1",
            stream_id="stream-v1",
            navigator=nav,
        )
        adapter = SourceMonitorAdapter(
            coordinator=coord, media_status=SourceMediaStatus.MATCH
        )
        panel.attach_adapter(adapter)
        driver.process_events()

        # Mark In at 2s and Mark Out at 6s
        adapter.seek(Time(2, 1))
        driver.mark_in()
        adapter.seek(Time(6, 1))
        driver.mark_out()
        driver.process_events()

        # Range label must use translated Chinese tokens
        assert "入点" in driver.range_display_text()
        assert "出点" in driver.range_display_text()
        # Marking Out leaves the position on the exclusive bound, so the readout
        # says the position is outside the range; an inner position says inside.
        assert "当前位置在范围外" in driver.range_display_text()
        adapter.seek(Time(4, 1))
        driver.process_events()
        assert "当前位置在范围内" in driver.range_display_text()

        # The Program record readout is presented through the same catalogue,
        # as a professional timecode of the current Sequence edit rate.
        panel.set_program_edit_rate(FrameRate(25, 1))
        panel.set_record_time(Time(1, 1))
        driver.process_events()
        assert "记录点 00:00:01:00" in panel.findChild(
            QLabel, "movix-source-record-time"
        ).text()

        # Attempt invalid Mark In at 8s (rejection feedback)
        adapter.seek(Time(8, 1))
        driver.mark_in()
        driver.process_events()
        assert "入点必须早于出点" in driver.hint_text()

        # Offline status translation and blocked hint
        adapter.set_media_status(SourceMediaStatus.OFFLINE)
        driver.process_events()
        assert "离线" in driver.media_badge_text()
        assert "媒体离线" in driver.stage_text()
        assert "离线媒体已阻止播放" in driver.hint_text()

        # When media recovers to MATCH: hint must be cleared without residual text
        adapter.set_media_status(SourceMediaStatus.MATCH)
        driver.process_events()
        assert "匹配" in driver.media_badge_text()
        assert driver.hint_text() == ""

        panel.detach_adapter()
        adapter.close()
        panel.close()
    finally:
        owner.close()


def test_source_monitor_panel_media_name_stop_and_endpoint_clears(
    qapp: QApplication,
) -> None:
    panel = SourceMonitorPanel()
    panel.resize(420, 320)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator(offset=Time(1, 1), duration=Time(9, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=FakePlaybackClock(Time.zero()),
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    adapter.load_source(
        coord,
        media_status=SourceMediaStatus.MATCH,
        asset_name="Harbour take 3.mp4",
    )
    driver.process_events()

    # The media name is presented next to the source timecode/status.
    assert driver.media_name_text() == "Harbour take 3.mp4"

    # Stop returns to the source start and never plays on its own.
    adapter.seek(Time(4, 1))
    adapter.play()
    driver.process_events()
    assert driver.is_playing() is True
    driver.click_stop()
    driver.process_events()
    assert driver.is_playing() is False
    assert driver.position() == nav.source_start

    # Endpoint clears are only offered when a range exists.
    assert driver._button("movix-source-clear-in").isEnabled() is False
    assert driver._button("movix-source-clear-out").isEnabled() is False
    driver.mark_in()
    adapter.seek(Time(6, 1))
    driver.mark_out()
    driver.process_events()
    assert driver._button("movix-source-clear-in").isEnabled() is True
    assert driver._button("movix-source-clear-out").isEnabled() is True

    driver.clear_in()
    driver.process_events()
    assert driver.source_range().in_time == nav.source_start
    assert driver.source_range().out_time == Time(6, 1)

    driver.clear_out()
    driver.process_events()
    assert driver.source_range().out_time == nav.source_end

    driver.clear_range()
    driver.process_events()
    assert driver.source_range().is_set is False
    assert "Range: Unset" in driver.range_display_text()

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_offers_retry_only_for_failed_media(
    qapp: QApplication,
) -> None:
    panel = SourceMonitorPanel()
    panel.resize(420, 320)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    # Healthy media never offers a retry entry.
    assert driver.retry_button().isVisible() is False

    requested: list[int] = []
    panel.retry_requested.connect(lambda: requested.append(1))

    adapter.set_media_status(SourceMediaStatus.OFFLINE)
    driver.process_events()
    assert driver.retry_button().isVisible() is True
    driver.click_retry()
    driver.process_events()
    assert requested == [1]

    adapter.set_media_status(SourceMediaStatus.DECODE_FAILURE)
    driver.process_events()
    assert driver.retry_button().isVisible() is True

    adapter.set_media_status(SourceMediaStatus.MATCH)
    driver.process_events()
    assert driver.retry_button().isVisible() is False

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_empty_state_resets_new_controls(
    qapp: QApplication,
) -> None:
    panel = SourceMonitorPanel()
    panel.resize(420, 320)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)
    driver.process_events()

    assert driver.media_name_text() == "No media loaded in Source Monitor"
    assert driver.retry_button().isVisible() is False
    assert driver._button("movix-source-stop").isEnabled() is False
    assert driver._button("movix-source-clear-in").isEnabled() is False
    assert driver._button("movix-source-clear-out").isEnabled() is False

    panel.close()


def test_source_monitor_panel_survives_the_documented_minimum_width(
    qapp: QApplication,
) -> None:
    """Every transport control stays reachable at the Source pane minimum."""

    from movix.ui.qt._workspace_layout import _WorkspaceLayout

    panel = SourceMonitorPanel()
    panel.resize(_WorkspaceLayout._SOURCE_MINIMUM_WIDTH, 320)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)
    nav = _video_navigator()
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    for object_name in (
        "movix-source-mark-in",
        "movix-source-mark-out",
        "movix-source-clear-in",
        "movix-source-clear-out",
        "movix-source-clear-range",
        "movix-source-append",
        "movix-source-insert",
        "movix-source-overwrite",
        "movix-source-prev-frame",
        "movix-source-play",
        "movix-source-pause",
        "movix-source-stop",
        "movix-source-next-frame",
    ):
        button = driver._button(object_name)
        assert button.isVisible() is True, object_name
        assert button.width() > 0, object_name
    # The action rows must fit inside the monitor cell rather than being
    # clipped by the enclosing splitter. The single-player composition shows
    # the Source Monitor at the full Program cell width, whose minimum is the
    # layout's Program minimum.
    transport = panel.findChild(QWidget, "movix-source-transport")
    assert (
        transport.minimumSizeHint().width()
        <= _WorkspaceLayout._PROGRAM_MINIMUM_WIDTH
    )
    assert panel.minimumSizeHint().width() <= _WorkspaceLayout._PROGRAM_MINIMUM_WIDTH

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_keeps_the_position_range_relation_visible(
    qapp: QApplication,
) -> None:
    """PM-REQ-042: the range readout names where the position sits."""

    panel = SourceMonitorPanel()
    panel.resize(420, 320)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator(duration=Time(10, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=FakePlaybackClock(Time.zero()),
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    adapter.seek(Time(2, 1))
    driver.mark_in()
    adapter.seek(Time(4, 1))
    driver.mark_out()
    driver.process_events()

    # Marking Out leaves the position exactly on the exclusive Out bound.
    assert "Position outside range" in driver.range_display_text()
    assert driver.source_range().is_set is True

    # An inner position reports itself as inside without changing the range.
    adapter.seek(Time(3, 1))
    driver.process_events()
    assert "Position in range" in driver.range_display_text()
    assert driver.source_range().in_time == Time(2, 1)
    assert driver.source_range().out_time == Time(4, 1)

    # Stepping past the Out bound keeps the range and reports the relation.
    adapter.seek(Time(9, 1))
    driver.process_events()
    assert "Position outside range" in driver.range_display_text()

    # Clearing the range removes the relation entirely.
    driver.clear_range()
    driver.process_events()
    assert "Range: Unset" in driver.range_display_text()
    assert "Position" not in driver.range_display_text()

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_step_buttons_follow_the_frames_verdict(
    qapp: QApplication,
) -> None:
    """A video source without presentable frames offers no frame stepping."""

    panel = SourceMonitorPanel()
    panel.resize(400, 300)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = SourcePtsNavigator(
        presentation_offset=Time.zero(),
        duration=Time(2, 1),
        frame_times=(),
        is_audio_only=False,
    )
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    assert driver.is_audio_only() is False
    assert driver.can_step() is False
    assert driver._button("movix-source-prev-frame").isEnabled() is False
    assert driver._button("movix-source-next-frame").isEnabled() is False
    assert "no presentable frames" in driver._button(
        "movix-source-next-frame"
    ).toolTip()

    panel.detach_adapter()
    adapter.close()
    panel.close()


def test_source_monitor_panel_presents_the_program_record_time(
    qapp: QApplication,
) -> None:
    """PM-REQ-050: the transfer summary names the Program record time."""

    panel = SourceMonitorPanel()
    panel.resize(420, 320)
    panel.show()
    driver = SourceMonitorDriver(panel, application=qapp)

    nav = _video_navigator(duration=Time(10, 1))
    coord = SourcePlaybackCoordinator(
        asset_id="asset-1",
        stream_id="stream-v1",
        navigator=nav,
        clock=FakePlaybackClock(Time.zero()),
    )
    adapter = SourceMonitorAdapter(coordinator=coord)
    panel.attach_adapter(adapter)
    driver.process_events()

    label = panel.findChild(QLabel, "movix-source-record-time")
    # Nothing to transfer yet: the readout stays out of the way.
    assert label.isVisible() is False

    # Without a Sequence edit rate the Program position has no legal
    # professional label, so the readout stays hidden instead of borrowing the
    # source presentation format (PM-REQ-051/058).
    panel.set_record_time(Time(3, 1))
    driver.process_events()
    assert label.isVisible() is False

    panel.set_program_edit_rate(FrameRate(25, 1))
    driver.process_events()
    assert label.isVisible() is True
    assert label.text() == "Record at 00:00:03:00"

    panel.set_record_time(Time(7, 1))
    driver.process_events()
    assert label.text() == "Record at 00:00:07:00"

    # The frame field follows the current Sequence edit rate, not 30/1.
    panel.set_program_edit_rate(FrameRate(30, 1))
    driver.process_events()
    assert label.text() == "Record at 00:00:07:00"
    panel.set_program_edit_rate(FrameRate(24, 1))
    driver.process_events()
    assert label.text() == "Record at 00:00:07:00"
    panel.set_record_time(Time(169, 24))
    driver.process_events()
    assert label.text() == "Record at 00:00:07:01"
    panel.set_program_edit_rate(FrameRate(25, 1))
    driver.process_events()
    assert label.text() == "Record at 00:00:07:01"
    # A whole second is a whole second at every rate.
    panel.set_record_time(Time(7, 1))
    driver.process_events()
    assert label.text() == "Record at 00:00:07:00"

    # Unloading the source hides the readout again.
    adapter.unload_source()
    driver.process_events()
    assert label.isVisible() is False

    panel.detach_adapter()
    adapter.close()
    panel.close()
