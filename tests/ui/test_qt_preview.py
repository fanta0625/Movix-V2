from __future__ import annotations

from dataclasses import replace
import importlib.util
import re
from pathlib import Path

import pytest

from movix.app import (
    AVPreviewFrame,
    AVPreviewState,
    AudioDeviceRunState,
    PlaybackClockKind,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    PreviewCoordinator,
    VisualStatus,
)
from movix.core import Time, TimeRange, create_project_semantic_snapshot
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from movix.ui import PreviewError, PreviewErrorKind, PreviewStatus

from tests.core.support import make_composite_scenario


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


def test_qt_preview_boundary_does_not_resolve_or_map_source_time() -> None:
    qt_root = Path(__file__).resolve().parents[2] / "src" / "movix" / "ui" / "qt"
    # The v0.10.3 audio adapter consumes an already-resolved app request; the
    # private command-action projection consumes command snapshots rather than
    # preview truth. The legacy v0.9 preview UI must still not resolve Timeline
    # truth itself.
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in qt_root.glob("*.py")
        if path.name
        not in {
            "audio_playback.py",
            "command_actions.py",
            "_workspace_timeline_resource.py",
            "_workspace_source.py",
            "source_monitor_adapter.py",
            "source_monitor_panel.py",
        }
    )

    assert "resolve_video_at" not in source
    # ``product_shell`` forwards the app-resolved ``MediaDropPlan``'s own
    # ``source_range`` into the Insert command payload on the magnetic drop
    # path; that is payload forwarding, not source-time resolution.
    assert "source_range" not in source.replace(
        "source_range=plan.source_range,", ""
    )
    visible_reads = {
        line.strip()
        for line in source.splitlines()
        if re.search(r"\.visible(?![A-Za-z0-9_])", line)
    }
    assert visible_reads == {
        "action.setVisible(state.visible)",
        "presentations.append((state.enabled, state.visible, reason))",
    }
    assert "get_asset(" not in source
    assert "TimelineEditor" not in source
    assert "TimelineEditSession" not in source


def test_fake_adapter_request_success_and_error_chain() -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    first = coordinator.state
    assert first.request is not None

    from movix.ui.qt import FakeMediaAdapter

    adapter = FakeMediaAdapter(auto_complete=False)
    frames = []
    errors = []
    adapter.frame_ready.connect(frames.append)
    adapter.error_ready.connect(errors.append)

    adapter.request(first.request, window_sample=first.request.window_sample)
    adapter.succeed(first.request)
    frame_state = coordinator.accept_frame(frames[-1])

    assert adapter.requests == (first.request,)
    assert frame_state.status == PreviewStatus.FRAME
    assert frame_state.frame is not None
    assert "clip=clip-video" in frame_state.frame.label

    second = coordinator.seek(Time.frames(1, coordinator.edit_rate))
    assert second.request is not None
    adapter.request(second.request, window_sample=second.request.window_sample)
    adapter.fail(request=second.request, code="offline", message="offline fixture")
    error_state = coordinator.accept_error(errors[-1])

    assert error_state.status == PreviewStatus.ERROR
    assert error_state.error is not None
    assert error_state.error.kind == PreviewErrorKind.MEDIA
    assert error_state.error.code == "offline"
    adapter.close()
    assert adapter.requests == ()


def test_reference_panel_displays_states_and_emits_exact_seek_time() -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()

    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate, duration=coordinator.duration
    )
    panel.set_preview_state(coordinator.state)
    emitted = []
    panel.seek_requested.connect(emitted.append)

    panel.playhead_slider.sliderPressed.emit()
    panel.playhead_slider.setValue(7)
    panel.playhead_slider.sliderMoved.emit(7)

    assert "LOADING" in panel.preview_text
    assert "clip=clip-video" in panel.diagnostics_text
    assert "source_time=" in panel.diagnostics_text
    assert "sample_time=" in panel.diagnostics_text
    assert emitted == []
    assert panel.playhead_slider.value() == 7

    panel.set_preview_state(coordinator.state)
    assert panel.playhead_slider.value() == 7

    panel.playhead_slider.setValue(9)
    panel.playhead_slider.sliderMoved.emit(9)
    panel.playhead_slider.sliderReleased.emit()
    assert emitted == [Time.frames(9, coordinator.edit_rate)]

    one_frame = coordinator.seek(Time.frames(1, coordinator.edit_rate))
    panel.set_preview_state(one_frame)
    assert panel.playhead_text == "00:00.040 / 00:02.000"
    assert "1/25s" not in panel.playhead_text

    outside = coordinator.seek(coordinator.duration)
    panel.set_preview_state(outside)
    assert panel.preview_text == "OUTSIDE TIMELINE"
    panel.close()


def test_reference_panel_visual_frame_and_transport_use_compact_roles() -> None:
    application = _ensure_app()

    from PySide6.QtGui import QColor
    from movix.ui.qt import ReferencePreviewPanel
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    owner = _QtSemanticThemeOwner(application=application)
    panel = ReferencePreviewPanel()
    panel.resize(480, 280)
    panel.show()
    application.processEvents()

    margins = panel.layout().contentsMargins()
    actual_margins = (
        margins.left(),
        margins.top(),
        margins.right(),
        margins.bottom(),
    )
    assert actual_margins == (
        8,
        8,
        8,
        8,
    )
    assert panel._preview_label.minimumHeight() == 128
    assert panel._playhead_label.minimumHeight() == 28
    assert panel._playhead_label.maximumHeight() == 28
    assert not panel._preview_label.geometry().intersects(
        panel._diagnostics_label.geometry()
    )
    assert not panel._diagnostics_label.geometry().intersects(
        panel._playhead_label.geometry()
    )
    assert panel._diagnostics_label.objectName() == "movix-preview-diagnostics"
    assert panel._play_button.objectName() == "movix-preview-play"
    assert panel._pause_button.objectName() == "movix-preview-pause"
    assert panel._retry_button.objectName() == "movix-preview-retry"
    assert panel._playhead_slider.objectName() == "movix-preview-playhead"
    assert panel._playhead_label.objectName() == "movix-preview-timecode"

    image = panel._preview_label.grab().toImage()
    colors = {
        image.pixelColor(x, y).name().upper()
        for y in range(image.height())
        for x in range(image.width())
    }
    assert QColor(owner.tokens.thumbnail_placeholder).name().upper() in colors
    assert QColor(owner.tokens.border).name().upper() in colors
    assert panel._preview_stage.objectName() == "movix-preview-stage"
    assert panel._preview_status_label.objectName() == (
        "movix-preview-stage-status"
    )
    panel.close()


def test_reference_panel_projects_av_states_and_retry_visibility() -> None:
    _ensure_app()

    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.show()
    _ensure_app().processEvents()
    base = _make_av_preview_state()
    error = PlaybackError(
        generation=base.generation,
        device_epoch=base.device_epoch,
        kind=PlaybackErrorKind.MEDIA,
        code="media_open_failed",
        message="media fixture failed",
    )
    states = (
        (
            replace(
                base,
                playback_status=PlaybackStatus.PAUSED,
                visual_status=VisualStatus.LOADING,
                frame=None,
            ),
            "loading",
            "Loading",
            False,
        ),
        (
            replace(base, playback_status=PlaybackStatus.PAUSED),
            "frame",
            "Frame",
            False,
        ),
        (
            replace(
                base,
                playback_status=PlaybackStatus.PAUSED,
                visual_status=VisualStatus.GAP,
                frame=None,
            ),
            "gap",
            "Gap",
            False,
        ),
        (
            replace(
                base,
                playback_status=PlaybackStatus.PAUSED,
                visual_status=VisualStatus.OUTSIDE,
                frame=None,
            ),
            "outside",
            "Outside timeline",
            False,
        ),
        (
            replace(
                base,
                playback_status=PlaybackStatus.ENDED,
                visual_status=VisualStatus.OUTSIDE,
                frame=None,
            ),
            "ended",
            "Ended",
            False,
        ),
        (
            replace(
                base,
                playback_status=PlaybackStatus.ERROR,
                visual_status=VisualStatus.ERROR,
                frame=None,
                error=error,
                device_state=AudioDeviceRunState.STOPPED,
            ),
            "error",
            "Error",
            True,
        ),
        (
            replace(
                base,
                playback_status=PlaybackStatus.ERROR,
                visual_status=VisualStatus.ERROR,
                frame=None,
                error=error,
                device_state=AudioDeviceRunState.ERROR,
            ),
            "error",
            "Error",
            False,
        ),
        (
            replace(
                base,
                playback_status=PlaybackStatus.CLOSED,
                visual_status=VisualStatus.OUTSIDE,
                frame=None,
            ),
            "closed",
            "Closed",
            False,
        ),
    )

    for state, state_key, status_text, retry_visible in states:
        panel.set_av_preview_state(state)
        assert panel._preview_status_label.text() == status_text
        assert panel._preview_status_label.property("movixPreviewState") == (
            state_key
        )
        assert panel._retry_button.isVisible() is retry_visible
        assert panel.retry_enabled is retry_visible

    transport_events = []
    panel.play_requested.connect(lambda: transport_events.append("play"))
    panel.pause_requested.connect(lambda: transport_events.append("pause"))
    panel.set_av_preview_state(states[1][0])
    panel._play_button.click()
    panel.set_av_preview_state(
        replace(
            states[1][0],
            playback_status=PlaybackStatus.PLAYING,
            requested_playing=True,
        )
    )
    panel._pause_button.click()
    assert transport_events == ["play", "pause"]

    retry_events = []
    panel.retry_requested.connect(lambda: retry_events.append("retry"))
    retry_state = states[5][0]
    panel.set_av_preview_state(retry_state)
    panel._retry_button.click()
    assert retry_events == ["retry"]
    panel.close()


@pytest.mark.parametrize("width", (480, 640))
def test_reference_panel_transport_geometry_is_stable_across_states(
    width: int,
) -> None:
    application = _ensure_app()

    from movix.ui.qt import ReferencePreviewPanel
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    owner = _QtSemanticThemeOwner(application=application)
    panel = ReferencePreviewPanel()
    panel.resize(width, 320)
    panel.show()
    application.processEvents()
    base = _make_av_preview_state()

    def geometries() -> tuple[tuple[int, int, int, int], ...]:
        widgets = (
            panel._play_button,
            panel._pause_button,
            panel._retry_slot,
            panel._retry_button,
            panel._playhead_slider,
            panel._playhead_label,
            panel._transport,
        )
        return tuple(widget.geometry().getRect() for widget in widgets)

    panel.set_av_preview_state(
        replace(base, playback_status=PlaybackStatus.PAUSED)
    )
    application.processEvents()
    paused_geometry = geometries()
    assert panel.width() == width
    assert panel._playhead_slider.width() >= 120
    assert panel._playhead_slider.width() > panel._playhead_slider.height() * 4
    if width >= 640:
        assert panel._playhead_slider.width() > 120
    assert panel._playhead_label.fontMetrics().horizontalAdvance(
        panel.playhead_text
    ) <= panel._playhead_label.contentsRect().width()
    transport_widgets = (
        panel._play_button,
        panel._pause_button,
        panel._retry_slot,
        panel._playhead_slider,
        panel._playhead_label,
    )
    assert all(
        widget.parentWidget() is panel._transport for widget in transport_widgets
    )
    for index, widget in enumerate(transport_widgets):
        for next_widget in transport_widgets[index + 1 :]:
            assert not widget.geometry().intersects(next_widget.geometry())

    panel.set_av_preview_state(
        replace(
            base,
            playback_status=PlaybackStatus.PLAYING,
            requested_playing=True,
        )
    )
    application.processEvents()
    assert geometries() == paused_geometry
    assert panel._retry_button.isVisible() is False
    assert panel.play_enabled is False
    assert panel.pause_enabled is True

    panel.set_av_preview_state(
        replace(
            base,
            playback_status=PlaybackStatus.ERROR,
            visual_status=VisualStatus.ERROR,
            frame=None,
            error=PlaybackError(
                generation=base.generation,
                device_epoch=base.device_epoch,
                kind=PlaybackErrorKind.MEDIA,
                code="media_open_failed",
                message="media fixture failed",
            ),
            device_state=AudioDeviceRunState.STOPPED,
        )
    )
    application.processEvents()
    assert geometries() == paused_geometry
    assert panel._retry_button.isVisible() is True
    assert panel.retry_enabled is True

    panel.set_av_preview_state(base)
    application.processEvents()
    assert geometries() == paused_geometry
    assert panel._retry_button.isVisible() is False
    panel.close()


def test_reference_panel_reuses_av_frame_pixmaps_across_state_updates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    application = _ensure_app()

    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QColor, QImage

    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    coordinator = _make_preview_coordinator()
    request = coordinator.state.request
    assert request is not None
    accepted_frame = AVPreviewFrame(
        generation=request.generation,
        clip_id=request.clip_id,
        presentation_time=request.timeline_time,
        label="cached AV frame",
    )
    state = replace(
        _make_av_preview_state(),
        generation=request.generation,
        position=request.timeline_time,
        video_time=request.timeline_time,
        video_request=request,
        frame=accepted_frame,
    )

    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    panel.set_av_preview_state(state)

    source_conversions = []
    scaled_projections = []
    create_source_pixmap = panel._create_preview_source_pixmap
    scale_preview_pixmap = panel._scale_preview_pixmap

    def _count_source_conversion(frame):
        source_conversions.append(frame)
        return create_source_pixmap(frame)

    def _count_scaled_projection(source_pixmap, target_size, dpr):
        scaled_projections.append((target_size, dpr))
        return scale_preview_pixmap(source_pixmap, target_size, dpr)

    monkeypatch.setattr(
        panel,
        "_create_preview_source_pixmap",
        _count_source_conversion,
    )
    monkeypatch.setattr(
        panel,
        "_scale_preview_pixmap",
        _count_scaled_projection,
    )

    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    qt_frame = QtAVPreviewFrame(
        request=request,
        frame=accepted_frame,
        image=image,
        source_presentation_time=request.source_time,
        source_frame=request.source_frame,
        media_path=Path("cached-frame.mp4"),
    )
    assert panel.set_av_preview_frame(qt_frame) is True
    application.processEvents()
    assert source_conversions == [qt_frame]
    assert len(scaled_projections) == 1

    source_pixmap = panel._preview_source_pixmap
    scaled_pixmap = panel._preview_scaled_pixmap
    assert source_pixmap is not None
    assert scaled_pixmap is not None
    source_cache_key = source_pixmap.cacheKey()
    scaled_cache_key = scaled_pixmap.cacheKey()
    scaled_projection_key = panel._preview_scaled_key

    style_refreshes = []
    panel._refresh_style = style_refreshes.append
    for frame_count in range(1, 9):
        position = Time.frames(frame_count, coordinator.edit_rate)
        panel.set_av_preview_state(
            replace(
                state,
                position=position,
                playback_status=PlaybackStatus.PLAYING,
                requested_playing=True,
            )
        )

    assert panel._preview_source_pixmap is not None
    assert panel._preview_scaled_pixmap is not None
    assert panel._preview_source_pixmap.cacheKey() == source_cache_key
    assert panel._preview_scaled_pixmap.cacheKey() == scaled_cache_key
    assert panel._preview_scaled_key == scaled_projection_key
    assert panel.playhead_slider.value() == 8
    assert panel.pause_enabled is True
    assert style_refreshes == []
    assert source_conversions == [qt_frame]
    assert len(scaled_projections) == 1

    panel.resize(800, 450)
    application.processEvents()
    assert panel._preview_source_pixmap is not None
    assert panel._preview_scaled_pixmap is not None
    assert panel._preview_source_pixmap.cacheKey() == source_cache_key
    assert panel._preview_scaled_key != scaled_projection_key
    resized_cache_key = panel._preview_scaled_pixmap.cacheKey()
    assert source_conversions == [qt_frame]
    assert len(scaled_projections) == 2

    panel.set_av_preview_state(
        replace(
            state,
            position=Time.frames(9, coordinator.edit_rate),
        )
    )
    assert panel._preview_scaled_pixmap is not None
    assert panel._preview_scaled_pixmap.cacheKey() == resized_cache_key
    assert source_conversions == [qt_frame]
    assert len(scaled_projections) == 2

    monkeypatch.setattr(
        panel._preview_label,
        "devicePixelRatioF",
        lambda: 2.0,
    )
    application.sendEvent(
        panel._preview_label,
        QEvent(QEvent.Type.DevicePixelRatioChange),
    )
    assert panel._preview_scaled_pixmap is not None
    assert panel._preview_scaled_pixmap.devicePixelRatio() == 2.0
    assert panel._preview_scaled_key is not None
    assert panel._preview_scaled_key[2] == 2.0
    assert source_conversions == [qt_frame]
    assert len(scaled_projections) == 3

    next_position = Time.frames(10, coordinator.edit_rate)
    next_request = replace(
        request,
        generation=request.generation + 1,
        timeline_time=next_position,
        source_time=next_position,
        sample_time=next_position,
    )
    next_frame = replace(
        accepted_frame,
        generation=next_request.generation,
        presentation_time=next_position,
        label="next AV frame",
    )
    next_state = replace(
        state,
        generation=next_request.generation,
        position=next_position,
        video_time=next_position,
        video_request=next_request,
        frame=next_frame,
    )
    panel.set_av_preview_state(next_state)
    next_image = QImage(160, 90, QImage.Format.Format_RGB32)
    next_image.fill(QColor("blue"))
    assert panel.set_av_preview_frame(
        replace(
            qt_frame,
            request=next_request,
            frame=next_frame,
            image=next_image,
            source_presentation_time=next_position,
        )
    )
    assert panel._preview_source_pixmap is not None
    assert panel._preview_source_pixmap.cacheKey() != source_cache_key
    assert len(source_conversions) == 2
    assert len(scaled_projections) == 4

    panel.set_av_preview_state(
        replace(
            next_state,
            visual_status=VisualStatus.GAP,
            frame=None,
        )
    )
    assert panel.has_preview_image is False
    assert panel._preview_source_pixmap is None
    assert panel._preview_scaled_pixmap is None
    assert len(source_conversions) == 2
    assert len(scaled_projections) == 4
    assert panel.set_av_preview_frame(qt_frame) is False
    assert panel._preview_source_pixmap is None
    assert panel._preview_scaled_pixmap is None
    assert len(style_refreshes) == 1
    panel.close()


def test_reference_panel_reuses_legacy_frame_pixmap_on_state_update() -> None:
    application = _ensure_app()

    from PySide6.QtGui import QColor, QImage

    from movix.ui.qt import QtPreviewFrame, ReferencePreviewPanel

    coordinator = _make_preview_coordinator()
    request = coordinator.state.request
    assert request is not None
    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("green"))
    qt_frame = QtPreviewFrame(
        generation=request.generation,
        clip_id=request.clip_id,
        image=image,
        presentation_time=request.sample_time,
        source_frame=request.source_frame,
        media_path=Path("legacy-cached-frame.mp4"),
    )
    frame_state = coordinator.accept_frame(qt_frame.to_preview_frame())

    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    panel.set_preview_state(frame_state)
    assert panel.set_preview_frame(qt_frame) is True
    application.processEvents()

    assert panel._preview_source_pixmap is not None
    assert panel._preview_scaled_pixmap is not None
    source_cache_key = panel._preview_source_pixmap.cacheKey()
    scaled_cache_key = panel._preview_scaled_pixmap.cacheKey()
    panel.set_preview_state(
        replace(
            frame_state,
            playhead=Time.frames(1, coordinator.edit_rate),
            is_playing=True,
        )
    )

    assert panel._preview_source_pixmap is not None
    assert panel._preview_scaled_pixmap is not None
    assert panel._preview_source_pixmap.cacheKey() == source_cache_key
    assert panel._preview_scaled_pixmap.cacheKey() == scaled_cache_key
    panel.close()


@pytest.mark.parametrize(
    ("playback_status", "visual_status", "with_error"),
    (
        (PlaybackStatus.PAUSED, VisualStatus.LOADING, False),
        (PlaybackStatus.PAUSED, VisualStatus.GAP, False),
        (PlaybackStatus.PAUSED, VisualStatus.OUTSIDE, False),
        (PlaybackStatus.ERROR, VisualStatus.ERROR, True),
        (PlaybackStatus.CLOSED, VisualStatus.OUTSIDE, False),
    ),
)
def test_reference_panel_non_frame_state_clears_cache_and_rejects_stale_frame(
    playback_status: PlaybackStatus,
    visual_status: VisualStatus,
    with_error: bool,
) -> None:
    application = _ensure_app()

    from PySide6.QtGui import QColor, QImage

    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    coordinator = _make_preview_coordinator()
    request = coordinator.state.request
    assert request is not None
    accepted_frame = AVPreviewFrame(
        generation=request.generation,
        clip_id=request.clip_id,
        presentation_time=request.timeline_time,
        label="cache invalidation frame",
    )
    state = replace(
        _make_av_preview_state(),
        generation=request.generation,
        position=request.timeline_time,
        video_time=request.timeline_time,
        video_request=request,
        frame=accepted_frame,
    )
    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("magenta"))
    qt_frame = QtAVPreviewFrame(
        request=request,
        frame=accepted_frame,
        image=image,
        source_presentation_time=request.source_time,
        source_frame=request.source_frame,
        media_path=Path("stale-frame.mp4"),
    )
    error = None
    if with_error:
        error = PlaybackError(
            generation=state.generation,
            device_epoch=state.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code="media_open_failed",
            message="media fixture failed",
        )

    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.show()
    application.processEvents()
    panel.set_av_preview_state(state)
    assert panel.set_av_preview_frame(qt_frame) is True
    assert panel.has_preview_image is True

    panel.set_av_preview_state(
        replace(
            state,
            playback_status=playback_status,
            visual_status=visual_status,
            frame=None,
            error=error,
        )
    )

    assert panel.has_preview_image is False
    assert panel._preview_source_pixmap is None
    assert panel._preview_scaled_pixmap is None
    assert panel.set_av_preview_frame(qt_frame) is False
    assert panel._preview_source_pixmap is None
    assert panel._preview_scaled_pixmap is None
    panel.close()


def test_reference_panel_uses_distinct_native_icons_and_accessibility() -> None:
    _ensure_app()

    from PySide6.QtCore import Qt
    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    buttons = (
        (panel._play_button, "Play program"),
        (panel._pause_button, "Pause program"),
        (panel._retry_button, "Retry preview"),
    )
    assert all(not button.icon().isNull() for button, _ in buttons)
    assert len({button.icon().cacheKey() for button, _ in buttons}) == 3
    for button, tooltip in buttons:
        assert button.toolTip() == tooltip
        assert button.accessibleName() == tooltip
        assert button.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert panel._playhead_slider.accessibleName() == "Program playhead"
    assert panel._playhead_label.fontMetrics().horizontalAdvance(
        panel.playhead_text
    ) <= panel._playhead_label.contentsRect().width()
    assert panel._diagnostics_label.maximumHeight() == 22
    panel.close()


def test_reference_panel_transport_buttons_keep_flat_state_contrast() -> None:
    application = _ensure_app()
    from movix.ui.qt import ReferencePreviewPanel
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    owner = _QtSemanticThemeOwner(application=application)
    panel = ReferencePreviewPanel()
    panel.show()
    application.processEvents()
    button_geometries = tuple(
        (
            button,
            button.geometry(),
        )
        for button in (
            panel._play_button,
            panel._pause_button,
            panel._retry_button,
        )
    )
    qss = application.styleSheet()
    preview_button_qss = qss[
        qss.index("QPushButton#movix-preview-play") : qss.index(
            "QSlider#movix-preview-playhead"
        )
    ]

    assert "border: 1px solid transparent;" in preview_button_qss
    assert "QPushButton#movix-preview-play:enabled:hover" in (
        preview_button_qss
    )
    assert "QPushButton#movix-preview-play:enabled:pressed" in (
        preview_button_qss
    )
    assert "QPushButton#movix-preview-play:focus" in preview_button_qss
    assert "QPushButton#movix-preview-play:disabled" in preview_button_qss
    assert owner.tokens.hover_overlay in preview_button_qss
    assert owner.tokens.pressed_overlay in preview_button_qss
    assert owner.tokens.elevated_surface in preview_button_qss
    assert owner.tokens.focus_ring in preview_button_qss
    assert owner.tokens.text_disabled in preview_button_qss
    assert "border: 2px solid" not in preview_button_qss

    for button, geometry in button_geometries:
        button.setFocus()
        application.processEvents()
        assert button.geometry() == geometry
        button.setEnabled(False)
        application.processEvents()
        assert button.geometry() == geometry
        button.setEnabled(True)
    panel.close()


def test_reference_panel_qss_keeps_slider_and_diagnostics_hierarchy() -> None:
    qss_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "ui"
        / "qt"
        / "resources"
        / "theme"
        / "movix.qss"
    )
    qss = qss_path.read_text(encoding="utf-8")
    assert "QFrame#movix-preview-stage" in qss
    assert "QWidget#movix-preview-transport" in qss
    assert "QSlider#movix-preview-playhead::sub-page:horizontal" in qss
    assert "QSlider#movix-preview-playhead::add-page:horizontal" in qss
    assert "QSlider#movix-preview-playhead::handle:horizontal" in qss
    assert "border-radius: 7px" in qss
    assert not re.search(r"#[0-9A-Fa-f]{6}", qss)

    _ensure_app()
    coordinator = _make_preview_coordinator()
    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate, duration=coordinator.duration
    )
    panel.set_preview_state(coordinator.state)
    assert panel.diagnostics_text != panel._diagnostics_label.text()
    assert "clip=clip-video" in panel.diagnostics_text
    assert "clip=clip-video" not in panel._diagnostics_label.text()
    assert panel._diagnostics_label.toolTip() == panel.diagnostics_text
    panel.close()


@pytest.mark.parametrize("size", ((1024, 680), (1280, 720), (1920, 1080)))
def test_reference_panel_keeps_desktop_geometry_inside_each_region(
    size: tuple[int, int],
) -> None:
    application = _ensure_app()

    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.resize(*size)
    panel.show()
    application.processEvents()
    panel.set_av_preview_state(_make_av_preview_state())
    application.processEvents()

    stage = panel._preview_stage.geometry()
    diagnostics = panel._diagnostics_label.geometry()
    transport = panel._transport.geometry()
    assert stage.bottom() < diagnostics.top()
    assert diagnostics.bottom() < transport.top()
    assert panel._playhead_slider.width() > 0
    assert panel._playhead_label.geometry().right() <= transport.width()
    assert panel._preview_status_label.width() <= stage.width()
    panel.close()


def test_reference_panel_keeps_play_enabled_at_end_for_restart() -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()

    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate, duration=coordinator.duration
    )
    panel.set_preview_state(coordinator.seek(coordinator.duration))

    assert panel.play_enabled
    assert panel.playhead_text == "00:02.000 / 00:02.000"
    panel.close()


def test_reference_panel_distinguishes_gap_outside_and_error() -> None:
    _ensure_app()
    scenario = make_composite_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-video",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
    )
    scenario.editor.insert_media_clip(
        clip_id="clip-video-tail",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(3),
        source_range=TimeRange(Time.seconds(2), Time.seconds(1)),
    )
    program = _program(scenario)
    coordinator = PreviewCoordinator(
        program=program,
        source_revisions=_source_revisions(program),
    )

    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.configure_timeline(
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
        duration=scenario.timeline.duration,
    )

    gap = coordinator.seek(Time.seconds(2))
    panel.set_preview_state(gap)
    assert panel.preview_text.startswith("GAP")

    outside = coordinator.seek(Time.seconds(4))
    panel.set_preview_state(outside)
    assert panel.preview_text == "OUTSIDE TIMELINE"

    loading = coordinator.seek(Time.zero())
    error = coordinator.accept_error(
        PreviewError(
            generation=loading.generation,
            kind=PreviewErrorKind.MEDIA,
            code="offline",
            message="offline fixture",
        )
    )
    panel.set_preview_state(error)
    assert panel.preview_text == (
        "PLAYBACK FAILURE\nThe preview playback failure is unavailable."
    )
    panel.close()


def test_rebuild_and_close_clear_qt_fake_adapter_transient_requests() -> None:
    _ensure_app()
    coordinator = _make_preview_coordinator()
    initial = coordinator.state
    assert initial.request is not None

    from movix.ui.qt import FakeMediaAdapter

    adapter = FakeMediaAdapter(auto_complete=False)
    adapter.request(initial.request, window_sample=initial.request.window_sample)
    refreshed = coordinator.refresh()
    adapter.clear()

    assert refreshed.generation > initial.generation
    assert refreshed.status == PreviewStatus.LOADING
    assert refreshed.frame is None
    assert refreshed.error is None
    assert adapter.requests == ()

    adapter.close()
    closed = coordinator.close()
    assert closed.status == PreviewStatus.CLOSED
    assert closed.request is None


def _ensure_app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _source_revisions(program) -> dict[str, int]:
    return {
        dependency.source.asset_id: 1
        for dependency in program.source_dependencies
    }


def _make_preview_coordinator() -> PreviewCoordinator:
    scenario = make_composite_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-video",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
    )
    program = _program(scenario)
    return PreviewCoordinator(
        program=program,
        source_revisions=_source_revisions(program),
    )


def _make_av_preview_state() -> AVPreviewState:
    return AVPreviewState(
        generation=1,
        device_epoch=1,
        position=Time.zero(),
        video_time=Time.zero(),
        requested_playing=False,
        playback_status=PlaybackStatus.PAUSED,
        visual_status=VisualStatus.FRAME,
        clock_kind=PlaybackClockKind.MONOTONIC,
        buffered_until=None,
        submitted_until=None,
        segment=None,
        video_request=None,
        audio_request=None,
        frame=AVPreviewFrame(
            generation=1,
            clip_id="clip-video",
            presentation_time=Time.zero(),
            label="AV frame fixture",
        ),
        error=None,
        device_state=AudioDeviceRunState.STOPPED,
        pending_audio_work=False,
        all_output_submitted=False,
    )


def _program(scenario):
    result = evaluate_full_program(
        scenario.project,
        correlation=ProgramInputCorrelation(
            "qt-preview-test",
            scenario.project.id,
            scenario.project.sequence.id,
            scenario.timeline.id,
            0,
            create_project_semantic_snapshot(scenario.project),
        ),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result
