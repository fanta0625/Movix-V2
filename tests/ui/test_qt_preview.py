from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
import importlib.util
import re
from pathlib import Path

import pytest

from movix.app import (
    AVPreviewCoordinator,
    AVPreviewFrame,
    AVPreviewState,
    AudioDeviceRunState,
    FakePlaybackClock,
    FakeVideoDecoder,
    PlaybackClockKind,
    PlaybackError,
    PlaybackErrorKind,
    PlaybackStatus,
    PreviewCoordinator,
    VisualStatus,
)
from movix.core import (
    ClipColorAdjustments,
    ClipEffect,
    ClipEffectKind,
    BlurEffectParams,
    FrameRate,
    Time,
    TimeRange,
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from movix.ui import PreviewError, PreviewErrorKind, PreviewStatus

from tests.core.support import make_composite_scenario


def _replace_top_layer(request, **changes):
    """Return a frame request with its top layer's sample/identity replaced."""

    return replace(
        request,
        layers=(replace(request.top_layer, **changes),),
    )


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
            # Card audition decodes its own bounded window through the shared
            # media entry; it never resolves Program Preview source time.
            "media_audition.py",
            "command_actions.py",
            "_workspace_timeline_resource.py",
            "_workspace_source.py",
            "source_monitor_adapter.py",
            "source_monitor_panel.py",
            # The representative-frame analysis surface renders one frozen
            # analysis value: the model's per-frame `visible` text and the
            # exact source-time strings the app owner already formatted. It
            # reads no Preview frame, no command visibility and resolves no
            # source time, so it is not a second visibility owner.
            "_workspace_assistant_analysis.py",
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
    # Only the published command state may decide visibility: the shared QAction
    # projection, the two Timeline edit entries that own their command context,
    # and the Program canvas context menu, which projects the same published
    # state (entry enablement and its own activation guard). Any other `.visible`
    # read would be a second visibility owner.
    assert visible_reads == {
        "action.setVisible(state.visible)",
        "presentations.append((state.enabled, state.visible, reason))",
        "return enabled and state.visible, _command_feedback_text(",
        "entry.setEnabled(enabled and state.visible)",
        "if state.visible and state.reason_code in (",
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

    adapter.request(first.request)
    adapter.succeed(first.request)
    frame_state = coordinator.accept_frame(frames[-1])

    assert adapter.requests == (first.request,)
    assert frame_state.status == PreviewStatus.FRAME
    assert frame_state.frame is not None
    assert "clip=clip-video" in frame_state.frame.label

    second = coordinator.seek(Time.frames(1, coordinator.edit_rate))
    assert second.request is not None
    adapter.request(second.request)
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
    assert panel.playhead_text == "00:00:00:01 / 00:00:02:00"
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
        6,
        6,
        6,
        6,
    )
    assert panel._preview_label.minimumHeight() == 0
    assert panel._playhead_label.minimumHeight() == 28
    assert panel._playhead_label.maximumHeight() == 28
    # The diagnostics text lives in the one monitor tools strip below the stage,
    # next to the session-only preview quality controls. Both volatile readouts
    # sit in a layout-free slot so a per-state text change cannot re-activate
    # the workspace layout chain (see ``_ReadoutSlot``).
    assert panel._monitor_tools.objectName() == "movix-preview-monitor-tools"
    assert panel._monitor_tools.parentWidget() is panel
    assert panel._diagnostics_slot.parentWidget() is panel._monitor_tools
    assert panel._diagnostics_label.parentWidget() is panel._diagnostics_slot
    assert panel._quality_combo.objectName() == "movix-preview-quality"
    assert panel._quality_combo.parentWidget() is panel._monitor_tools
    assert not panel._preview_label.geometry().intersects(
        panel._monitor_tools.geometry()
    )
    assert not panel._monitor_tools.geometry().intersects(
        panel._playhead_slot.parentWidget().geometry()
    )
    assert panel._diagnostics_label.objectName() == "movix-preview-diagnostics"
    assert panel._play_pause_button.objectName() == "movix-preview-play-pause"
    assert panel._retry_button.objectName() == "movix-preview-retry"
    assert panel._playhead_slider.objectName() == "movix-preview-playhead"
    assert panel._playhead_label.objectName() == "movix-preview-timecode"

    for button in (panel._record_in_button, panel._record_out_button):
        assert button.text() == ""
        assert not button.icon().isNull()
        assert button.size().width() == 28
        assert button.size().height() == 28

    image = panel._preview_label.grab().toImage()
    colors = {
        image.pixelColor(x, y).name().upper()
        for y in range(image.height())
        for x in range(image.width())
    }
    # The canvas box renders a pure black frame (#000000) inside the panel
    # grey background (#232323).
    assert "#000000" in colors
    assert QColor(owner.tokens.panel).name().upper() in colors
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
    panel._play_pause_button.click()
    panel.set_av_preview_state(
        replace(
            states[1][0],
            playback_status=PlaybackStatus.PLAYING,
            requested_playing=True,
        )
    )
    panel._play_pause_button.click()
    assert transport_events == ["play", "pause"]

    retry_events = []
    panel.retry_requested.connect(lambda: retry_events.append("retry"))
    retry_state = states[5][0]
    panel.set_av_preview_state(retry_state)
    panel._retry_button.click()
    assert retry_events == ["retry"]
    panel.close()


def test_reference_panel_pending_media_admission_is_a_loading_state() -> None:
    """A transient admission wait is a loading stage, never a failure banner."""

    application = _ensure_app()

    from movix.ui.qt import ReferencePreviewPanel
    from movix.ui.qt._workspace_preview import _PREVIEW_PENDING_CODE

    panel = ReferencePreviewPanel()
    panel.show()
    application.processEvents()
    base = _make_av_preview_state()
    pending = replace(
        base,
        playback_status=PlaybackStatus.ERROR,
        visual_status=VisualStatus.ERROR,
        frame=None,
        error=PlaybackError(
            generation=base.generation,
            device_epoch=base.device_epoch,
            kind=PlaybackErrorKind.MEDIA,
            code=_PREVIEW_PENDING_CODE,
            message="Waiting for media observation",
        ),
        device_state=AudioDeviceRunState.ERROR,
    )
    panel.set_av_preview_state(pending)
    assert panel.preview_text.startswith("LOADING")
    assert (
        panel._preview_status_label.property("movixPreviewState") == "loading"
    )
    assert panel._retry_button.isVisible() is False

    # A real admission/decode failure keeps its failure feedback.
    failed = replace(
        pending,
        error=replace(pending.error, code="media_open_failed"),
    )
    panel.set_av_preview_state(failed)
    # The stage explains the failure; the typed identity stays in diagnostics.
    assert panel.preview_text == "The preview media could not be opened."
    assert "media_open_failed" not in panel.preview_text
    assert "media/media_open_failed" in panel._diagnostics_label.toolTip()
    assert panel._preview_status_label.property("movixPreviewState") == "error"
    panel.close()


@pytest.mark.parametrize("width", (560, 640))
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
            panel._play_pause_button,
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
        panel._play_pause_button,
        panel._retry_slot,
        panel._playhead_slider,
        panel._playhead_slot,
    )
    assert all(
        widget.parentWidget() is panel._transport for widget in transport_widgets
    )
    assert panel._playhead_label.parentWidget() is panel._playhead_slot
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


def test_reference_panel_skips_unchanged_text_during_playback_pumps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    application = _ensure_app()

    from movix.ui.qt import ReferencePreviewPanel

    coordinator = _make_preview_coordinator()
    panel = ReferencePreviewPanel()
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    state = replace(
        _make_av_preview_state(),
        requested_playing=True,
        playback_status=PlaybackStatus.PLAYING,
    )
    panel.set_av_preview_state(state)
    application.processEvents()

    text_updates = []
    for label in (
        panel._preview_label,
        panel._diagnostics_label,
        panel._playhead_label,
    ):
        original = label.setText

        def record(text, *, original=original):
            text_updates.append(text)
            original(text)

        monkeypatch.setattr(label, "setText", record)

    for _ in range(7):
        panel.set_av_preview_state(state)
    assert text_updates == []

    panel.set_av_preview_state(
        replace(state, position=Time.frames(1, coordinator.edit_rate))
    )
    assert panel._preview_label.text() not in text_updates
    assert panel._playhead_label.text() in text_updates
    assert panel.playhead_slider.value() == 1
    panel.close()


def test_reference_panel_readout_text_updates_keep_the_layout_stable() -> None:
    """A volatile monitor readout must not re-activate the panel layout.

    The Program Monitor pushes one accepted transport state per audio
    observation and per delivered frame. ``QLabel`` reports every text change
    as a size-hint change, which re-activates the enclosing layout chain, and in
    the Workspace composition that ends in a whole-window repaint - which made
    the monitor readouts, not the picture itself, decide the Preview cadence.
    Both readouts therefore sit in a layout-free slot and a per-state text change
    must not reach the panel or the row that hosts them.
    """

    application = _ensure_app()

    from PySide6.QtCore import QEvent, QObject

    from movix.ui.qt import ReferencePreviewPanel
    from movix.ui.qt.preview_panel import _PreviewReadout

    coordinator = _make_preview_coordinator()
    panel = ReferencePreviewPanel()
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.resize(760, 520)
    panel.show()
    state = replace(
        _make_av_preview_state(),
        requested_playing=True,
        playback_status=PlaybackStatus.PLAYING,
    )
    panel.set_av_preview_state(state)
    application.processEvents()
    readouts = (panel._diagnostics_label, panel._playhead_label)
    for label in readouts:
        assert isinstance(label, _PreviewReadout)

    requests: list[str] = []

    class _LayoutRequests(QObject):
        def eventFilter(self, watched, event):  # noqa: N802 - Qt override
            if event.type() is QEvent.Type.LayoutRequest:
                requests.append(type(watched).__name__)
            return False

    # The isolation also means the readout reports nothing per pushed state: a
    # repeated state must not even ask the slot to reconsider the width.
    size_reports: list[str] = []
    for label in readouts:
        label.text_grew.connect(lambda name="text_grew": size_reports.append(name))
        label.metrics_changed.connect(
            lambda name="metrics_changed": size_reports.append(name)
        )

    watcher = _LayoutRequests()
    application.installEventFilter(watcher)
    try:
        panel._set_diagnostics_text("diagnostics", "position")
        panel._playhead_label.setText("00:00:00")
        application.processEvents()
        requests.clear()
        size_reports.clear()
        for _repeat in range(6):
            panel.set_av_preview_state(state)
            application.processEvents()
        assert size_reports == []
        for index in range(6):
            panel._set_diagnostics_text(
                f"diagnostics {index}", f"position {index}"
            )
            # A text that already fits this readout's slot must stay local. Qt
            # delivers the label's own LayoutRequest to the slot, which owns no
            # layout; nothing above it may be re-activated.
            panel._playhead_label.setText(f"00:00:0{index}")
            application.processEvents()
        assert set(requests) <= {"_ReadoutSlot"}
        assert "ReferencePreviewPanel" not in requests
        # A text that genuinely needs more room still reaches the row: the
        # slot forwards growth instead of clipping the transport clock.
        requests.clear()
        panel._playhead_label.setText("99:59:59.999 / 99:59:59.999")
        application.processEvents()
        assert "_ReadoutSlot" in requests
        assert any(name != "_ReadoutSlot" for name in requests)
    finally:
        application.removeEventFilter(watcher)
        panel.close()
    # The accepted text is still the observable projection of the monitor.
    assert panel._diagnostics_label.text() == "position 5"
    assert panel._diagnostics_label.toolTip() == "diagnostics 5"
    assert panel._playhead_label.text() == "99:59:59.999 / 99:59:59.999"


def test_reference_panel_readout_metrics_change_reaches_the_layout() -> None:
    """A readout font/style change must still resize the row.

    The slot keeps per-state text changes local, so a size change that arrives
    without a ``setText`` call - a larger readout font or its QSS padding - has
    to be reported by the readout itself. Otherwise the transport clock keeps a
    width computed for the old style and clips its own text.
    """

    application = _ensure_app()

    from PySide6.QtCore import QEvent, QObject

    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.resize(1000, 560)
    panel.show()
    application.processEvents()
    label = panel._playhead_label
    slot = panel._playhead_slot
    before_hint = label.sizeHint().width()
    assert label.width() >= before_hint

    requests: list[str] = []

    class _LayoutWatcher(QObject):
        def eventFilter(self, watched, event):  # noqa: N802 - Qt override
            if event.type() is QEvent.Type.LayoutRequest:
                requests.append(type(watched).__name__)
            return False

    watcher = _LayoutWatcher()
    application.installEventFilter(watcher)
    try:
        # The reported review case: 14pt glyphs plus 8px QSS padding on each
        # side, applied to the readout itself.
        label.setStyleSheet(
            "font-size: 14pt; padding-left: 8px; padding-right: 8px;"
        )
        application.processEvents()
    finally:
        application.removeEventFilter(watcher)
    grown_hint = label.sizeHint().width()
    assert grown_hint > before_hint
    # The row must have been asked for the new width, and the readout must own
    # enough space for its own text instead of clipping it.
    assert any(name != "_ReadoutSlot" for name in requests)
    assert label.width() >= grown_hint
    assert slot.minimumWidth() >= grown_hint
    assert slot.width() >= grown_hint

    # Removing the style gives the room back down to the readout's own floor.
    label.setStyleSheet("")
    application.processEvents()
    assert slot.minimumWidth() == max(
        label.minimumWidth(), label.sizeHint().width()
    )
    assert label.width() >= label.sizeHint().width()
    panel.close()


def test_reference_panel_canvas_publish_keeps_the_layout_stable() -> None:
    """Publishing canvas pixels must not re-activate the panel layout.

    The stage paints the accepted frame itself, so ``QLabel``'s pixmap storage
    is never what is displayed. Keeping it in sync through the parent setter
    ran ``updateGeometry()`` on every accepted frame, which re-activated the
    same layout chain. The label owns the pixels and the placeholder, and the
    public readers the monitor contract needs still answer with them.
    """

    application = _ensure_app()

    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtGui import QColor, QPixmap

    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.resize(760, 520)
    panel.show()
    application.processEvents()
    canvas = panel._preview_label

    requests: list[str] = []

    class _LayoutRequests(QObject):
        def eventFilter(self, watched, event):  # noqa: N802 - Qt override
            if event.type() is QEvent.Type.LayoutRequest:
                requests.append(type(watched).__name__)
            return False

    watcher = _LayoutRequests()
    application.installEventFilter(watcher)
    try:
        # The first content publish after the panel is shown establishes the
        # layout item's size cache; every later one must stay local.
        priming = QPixmap(160, 90)
        priming.fill(QColor(0, 0, 0))
        canvas.set_canvas_pixmap(priming)
        canvas.setText("Preview not initialized")
        application.processEvents()
        requests.clear()
        published = []
        for index in range(6):
            pixmap = QPixmap(160, 90)
            pixmap.fill(QColor(index * 10, 40, 60))
            published.append(pixmap)
            canvas.set_canvas_pixmap(pixmap)
            application.processEvents()
        assert canvas.pixmap() is published[-1]
        canvas.setText("Preview not initialized")
        assert canvas.text() == "Preview not initialized"
        application.processEvents()
    finally:
        application.removeEventFilter(watcher)
        panel.close()
    assert requests == []


def test_reference_panel_rebuilds_transport_icon_only_on_a_real_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unchanged play state must not re-rasterize the transport glyph.

    The Program Monitor pushes one accepted transport state per audio
    observation and per delivered frame. Re-applying the same play/pause
    appearance rebuilds a QIcon with three rasterized pixmaps, which made a
    transport refresh one of the most expensive per-frame GUI calls. A palette
    or style change is the one case that must still repaint it.
    """

    application = _ensure_app()

    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QPalette

    from movix.ui.qt import ReferencePreviewPanel
    from movix.ui.qt._workspace_icons import workspace_icon

    coordinator = _make_preview_coordinator()
    panel = ReferencePreviewPanel()
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    state = replace(
        _make_av_preview_state(),
        requested_playing=True,
        playback_status=PlaybackStatus.PLAYING,
    )
    panel.set_av_preview_state(state)
    application.processEvents()

    rebuilt: list[object] = []
    import movix.ui.qt.preview_panel as panel_module

    original = panel_module.workspace_icon

    def record(kind, palette, **kwargs):
        rebuilt.append(kind)
        return original(kind, palette, **kwargs)

    monkeypatch.setattr(panel_module, "workspace_icon", record)
    for step in range(1, 6):
        panel.set_av_preview_state(
            replace(
                state,
                position=Time.frames(step, coordinator.edit_rate),
            )
        )
    assert rebuilt == []
    # A real transport change still repaints exactly once.
    panel.set_av_preview_state(
        replace(
            state,
            requested_playing=False,
            playback_status=PlaybackStatus.PAUSED,
        )
    )
    assert len(rebuilt) == 1
    rebuilt.clear()
    # A palette change invalidates the memo so a theme switch repaints.
    panel.changeEvent(QEvent(QEvent.Type.PaletteChange))
    assert len(rebuilt) == 1
    assert not workspace_icon(
        rebuilt[0], QPalette(), icon_size=18
    ).isNull()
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
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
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
    # A resize also decides whether the transport row wraps, so the stage can be
    # re-projected once more for its final geometry. The accepted frame itself
    # is still converted exactly once and no state update re-scaled it.
    assert len(scaled_projections) >= 2

    panel.set_av_preview_state(
        replace(
            state,
            position=Time.frames(9, coordinator.edit_rate),
        )
    )
    assert panel._preview_scaled_pixmap is not None
    assert panel._preview_scaled_pixmap.cacheKey() == resized_cache_key
    assert source_conversions == [qt_frame]
    rescaled_projections = len(scaled_projections)
    assert rescaled_projections >= 2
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
    assert len(scaled_projections) == rescaled_projections + 1

    next_position = Time.frames(10, coordinator.edit_rate)
    next_request = _replace_top_layer(
        replace(
            request,
            generation=request.generation + 1,
            timeline_time=next_position,
        ),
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
    assert len(scaled_projections) == rescaled_projections + 2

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
    assert len(scaled_projections) == rescaled_projections + 2
    assert panel.set_av_preview_frame(qt_frame) is False
    assert panel._preview_source_pixmap is None
    assert panel._preview_scaled_pixmap is None
    assert len(style_refreshes) == 1
    panel.close()


def _scaled_center_color(panel) -> str:
    pixmap = panel._preview_scaled_pixmap
    assert pixmap is not None
    image = pixmap.toImage()
    return image.pixelColor(
        image.width() // 2, image.height() // 2
    ).name().upper()


def _make_stable_av_frame_state():
    """One accepted same-contribution frame plus its successor demand."""

    coordinator = _make_preview_coordinator()
    request = coordinator.state.request
    assert request is not None
    displayed = AVPreviewFrame(
        generation=request.generation,
        clip_id=request.clip_id,
        presentation_time=request.timeline_time,
        label="stable frame",
    )
    stable_state = replace(
        _make_av_preview_state(),
        generation=request.generation,
        position=request.timeline_time,
        video_time=request.timeline_time,
        playback_status=PlaybackStatus.PLAYING,
        requested_playing=True,
        video_request=request,
        frame=displayed,
    )
    frame_duration = coordinator.edit_rate.frame_duration
    next_time = request.timeline_time + frame_duration
    next_request = _replace_top_layer(
        replace(request, timeline_time=next_time),
        source_time=request.top_layer.source_time + frame_duration,
        sample_time=request.top_layer.sample_time + frame_duration,
        source_frame=None,
    )
    retained_state = replace(
        stable_state,
        position=next_time,
        video_time=next_time,
        video_request=next_request,
    )
    return coordinator, stable_state, retained_state, request, displayed


def test_reference_panel_keeps_stable_frame_across_same_contribution_demand() -> None:
    """The coordinator retains the displayed frame while the next demand for
    the same contribution is in flight; the real panel must keep rendering that
    exact image instead of clearing it on every demand change."""

    application = _ensure_app()

    from PySide6.QtGui import QColor, QImage

    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    (
        coordinator,
        stable_state,
        retained_state,
        request,
        displayed,
    ) = _make_stable_av_frame_state()

    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    panel.set_av_preview_state(stable_state)

    red = QImage(160, 90, QImage.Format.Format_RGB32)
    red.fill(QColor("red"))
    stable_qt_frame = QtAVPreviewFrame(
        request=request,
        frame=displayed,
        image=red,
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
        media_path=Path("stable-frame.mp4"),
    )
    assert panel.set_av_preview_frame(stable_qt_frame) is True
    application.processEvents()
    assert panel.has_preview_image is True
    source_key = panel._preview_source_pixmap.cacheKey()
    scaled_key = panel._preview_scaled_pixmap.cacheKey()
    assert _scaled_center_color(panel) == QColor("red").name().upper()

    panel.set_av_preview_state(retained_state)
    application.processEvents()
    assert panel.qt_av_frame is stable_qt_frame
    assert panel.has_preview_image is True
    assert panel._preview_source_pixmap is not None
    assert panel._preview_source_pixmap.cacheKey() == source_key
    assert panel._preview_scaled_pixmap is not None
    assert panel._preview_scaled_pixmap.cacheKey() == scaled_key
    assert _scaled_center_color(panel) == QColor("red").name().upper()

    next_request = retained_state.video_request
    assert next_request is not None
    next_frame = replace(
        displayed,
        presentation_time=next_request.timeline_time,
        label="next frame",
    )
    blue = QImage(160, 90, QImage.Format.Format_RGB32)
    blue.fill(QColor("blue"))
    next_qt_frame = replace(
        stable_qt_frame,
        request=next_request,
        frame=next_frame,
        image=blue,
        source_presentation_time=next_request.top_layer.source_time,
    )
    panel.set_av_preview_state(replace(retained_state, frame=next_frame))
    assert panel.set_av_preview_frame(next_qt_frame) is True
    application.processEvents()
    assert panel.qt_av_frame is next_qt_frame
    assert panel._preview_source_pixmap is not None
    assert panel._preview_source_pixmap.cacheKey() != source_key
    assert _scaled_center_color(panel) == QColor("blue").name().upper()


def test_reference_panel_keeps_pixels_during_active_scrub_loading() -> None:
    """Continuous scrub keeps the last frame visible until its seek completes."""

    application = _ensure_app()
    from PySide6.QtGui import QColor, QImage
    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    coordinator, stable_state, retained_state, request, displayed = (
        _make_stable_av_frame_state()
    )
    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    panel.set_av_preview_state(stable_state)
    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    frame = QtAVPreviewFrame(
        request=request,
        frame=displayed,
        image=image,
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
        media_path=Path("scrub-frame.mp4"),
    )
    assert panel.set_av_preview_frame(frame) is True
    panel.set_scrub_active(True)
    loading = replace(retained_state, visual_status=VisualStatus.LOADING, frame=None)
    panel.set_av_preview_state(loading)
    application.processEvents()
    assert panel.has_preview_image is True
    assert panel.qt_av_frame is frame
    assert panel._preview_status_label.property("movixPreviewState") == "frame"
    panel.close()


def test_reference_panel_keeps_the_last_picture_for_a_paused_seek() -> None:
    """A paused seek states that the picture on screen is not its target.

    The reported case: a long-GOP source still has no exact frame for the seek
    target, so the monitor used to blank the canvas and read "LOADING" for the
    whole decode. The last accepted picture of the same contribution now stays,
    and the stage badge says it is not this target's exact frame.
    """

    application = _ensure_app()
    from PySide6.QtGui import QColor, QImage
    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    coordinator, stable_state, retained_state, request, displayed = (
        _make_stable_av_frame_state()
    )
    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    paused = replace(
        stable_state,
        playback_status=PlaybackStatus.PAUSED,
        requested_playing=False,
    )
    panel.set_av_preview_state(paused)
    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    frame = QtAVPreviewFrame(
        request=request,
        frame=displayed,
        image=image,
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
        media_path=Path("retained-frame.mp4"),
    )
    assert panel.set_av_preview_frame(frame) is True

    # A paused discrete seek to another Program time: new generation, no
    # accepted frame yet, no playback intent.
    seeking = replace(
        retained_state,
        generation=retained_state.generation + 1,
        playback_status=PlaybackStatus.PAUSED,
        requested_playing=False,
        visual_status=VisualStatus.LOADING,
        frame=None,
    )
    panel.set_av_preview_state(seeking)
    application.processEvents()
    assert panel.has_preview_image is True
    assert panel.qt_av_frame is frame
    assert panel.qt_av_frame.frame.presentation_time != seeking.position
    assert panel._preview_status_label.property("movixPreviewState") == (
        "seeking"
    )
    assert "Seeking" in panel._preview_status_label.text()

    # A picture of another contribution may never stand in for this one.
    other_request = replace(request, timeline_id="other-timeline")
    panel.set_av_preview_state(
        replace(seeking, video_request=other_request)
    )
    application.processEvents()
    assert panel.has_preview_image is False
    assert panel.preview_text.startswith("LOADING")
    panel.close()


def test_reference_panel_names_a_retained_temporary_picture() -> None:
    """A temporary scrub picture stays labelled after its exact re-request."""

    application = _ensure_app()
    from PySide6.QtGui import QColor, QImage
    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    coordinator, stable_state, retained_state, request, displayed = (
        _make_stable_av_frame_state()
    )
    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    paused = replace(
        stable_state,
        playback_status=PlaybackStatus.PAUSED,
        requested_playing=False,
    )
    # A temporary picture: real Program time of its demand, borrowed source
    # sample, never exact.
    temporary = replace(
        displayed,
        presentation_time=request.timeline_time,
        exact=False,
    )
    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    frame = QtAVPreviewFrame(
        request=request,
        frame=temporary,
        image=image,
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
        media_path=Path("temporary-frame.mp4"),
    )
    panel.set_av_preview_state(replace(paused, frame=temporary))
    assert panel.set_av_preview_frame(frame) is True
    application.processEvents()
    assert panel._preview_status_label.property("movixPreviewState") == (
        "temporary"
    )
    assert panel._preview_status_label.text() == "Temporary picture"

    # The exact re-request of the same target is in flight: the temporary
    # picture stays visible and stays named as temporary.
    exact_wait = replace(
        paused,
        generation=paused.generation + 1,
        visual_status=VisualStatus.LOADING,
        frame=None,
    )
    panel.set_av_preview_state(exact_wait)
    application.processEvents()
    assert panel.has_preview_image is True
    assert panel.qt_av_frame is frame
    assert panel._preview_status_label.property("movixPreviewState") == (
        "temporary"
    )

    # The exact frame of that target replaces it and clears the notice.
    exact_request = replace(request, generation=exact_wait.generation)
    exact = replace(
        temporary,
        generation=exact_wait.generation,
        exact=True,
        label="exact frame",
    )
    panel.set_av_preview_state(
        replace(
            exact_wait,
            visual_status=VisualStatus.FRAME,
            video_request=exact_request,
            frame=exact,
        )
    )
    assert panel.set_av_preview_frame(
        replace(frame, request=exact_request, frame=exact)
    ) is True
    application.processEvents()
    assert panel._preview_status_label.property("movixPreviewState") == "frame"
    assert panel.qt_av_frame.frame.exact is True
    panel.close()


def _edited_caption(
    request: object,
    text: str = "edited cue",
) -> object:
    """The same Program frame carrying a different caption cue."""

    from movix.core import (
        CaptionAlignment,
        CaptionBackground,
        CaptionColor,
        CaptionFont,
        CaptionLanguage,
        CaptionOutline,
        CaptionPosition,
        CaptionShadow,
        CaptionStyle,
        TimeRange,
    )
    from movix.ui.preview import PreviewCaptionRequest

    style = CaptionStyle(
        font=CaptionFont("Sans"),
        size_fraction=Fraction(1, 10),
        color=CaptionColor(255, 255, 255, 255),
        alignment=CaptionAlignment.CENTER,
        outline=CaptionOutline(enabled=True),
        shadow=CaptionShadow(),
        background=CaptionBackground(),
        position=CaptionPosition(Fraction(1, 2), Fraction(1, 2)),
        max_width_fraction=Fraction(9, 10),
    )
    frame_time = request.timeline_time
    return replace(
        request,
        caption=PreviewCaptionRequest(
            track_id="track-caption",
            cue_id="cue-edited",
            language=CaptionLanguage("en-US"),
            text=text,
            style=style,
            timeline_range=TimeRange(frame_time, Time.seconds(1)),
            frame_time=frame_time,
        ),
    )


def _with_top_layer(request: object, **changes: object) -> object:
    """The same Program frame with one compositing input of its top layer."""

    return replace(
        request,
        layers=(replace(request.top_layer, **changes),),
    )


_COMPOSITION_EDITS = {
    "colour-grade": lambda request: _with_top_layer(
        request,
        color=ClipColorAdjustments(exposure_stops=Fraction(1)),
    ),
    "effect-stack": lambda request: _with_top_layer(
        request,
        effects=(
            ClipEffect(
                "effect-blur",
                ClipEffectKind.BLUR,
                BlurEffectParams(Fraction(4)),
            ),
        ),
    ),
    "transition-weight": lambda request: _with_top_layer(
        request,
        transition_group=0,
        mix_weight=Fraction(1, 4),
    ),
    "caption-cue": _edited_caption,
}


@pytest.mark.parametrize(
    "edit",
    list(_COMPOSITION_EDITS.values()),
    ids=list(_COMPOSITION_EDITS),
)
def test_reference_panel_clears_an_edited_composition_instead_of_the_target(
    edit,
) -> None:
    """An edited composition never reuses the pre-edit pixels.

    Retaining pixels is only legal for the *same composed picture* at another
    sample. A colour grade, effect stack, transition weight or caption cue that
    changes at the same Program time composes different pixels, so the panel
    clears them and keeps the honest loading placeholder instead of presenting
    them as the target's own frame.
    """

    application = _ensure_app()
    from PySide6.QtGui import QColor, QImage
    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    coordinator, stable_state, retained_state, request, displayed = (
        _make_stable_av_frame_state()
    )
    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    paused = replace(
        stable_state,
        playback_status=PlaybackStatus.PAUSED,
        requested_playing=False,
    )
    panel.set_av_preview_state(paused)
    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    frame = QtAVPreviewFrame(
        request=request,
        frame=displayed,
        image=image,
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
        media_path=Path("shown.mp4"),
    )
    assert panel.set_av_preview_frame(frame) is True

    # Control: an unchanged composition at another sample keeps the pixels.
    sample_only = replace(
        retained_state,
        playback_status=PlaybackStatus.PAUSED,
        requested_playing=False,
        visual_status=VisualStatus.LOADING,
        frame=None,
    )
    panel.set_av_preview_state(sample_only)
    application.processEvents()
    assert panel.has_preview_image is True
    assert panel._preview_status_label.property("movixPreviewState") == (
        "seeking"
    )

    # The edit itself: same Program time, different composed pixels.
    edited_request = edit(request)
    assert edited_request != request
    edited_wait = replace(
        sample_only,
        generation=sample_only.generation + 1,
        video_request=edited_request,
    )
    panel.set_av_preview_state(edited_wait)
    application.processEvents()
    assert panel.has_preview_image is False
    assert panel.qt_av_frame is None
    assert panel._preview_status_label.property("movixPreviewState") == (
        "loading"
    )
    assert panel.preview_text.startswith("LOADING")

    # The edited composition's own exact frame then takes the canvas.
    edited_frame = replace(
        displayed,
        generation=edited_wait.generation,
        presentation_time=edited_request.timeline_time,
        label="edited frame",
    )
    panel.set_av_preview_state(
        replace(
            edited_wait,
            visual_status=VisualStatus.FRAME,
            frame=edited_frame,
        )
    )
    assert panel.set_av_preview_frame(
        replace(
            frame,
            request=edited_request,
            frame=edited_frame,
        )
    ) is True
    application.processEvents()
    assert panel.has_preview_image is True
    assert panel._preview_status_label.property("movixPreviewState") == "frame"
    panel.close()


def _preview_request_of(scenario) -> object:
    """The real Program-demand value of one composite scenario."""

    program = _program(scenario)
    coordinator = PreviewCoordinator(
        program=program,
        source_revisions=_source_revisions(program),
    )
    request = coordinator.state.request
    assert request is not None
    return request


def test_reference_panel_clears_a_new_exact_sample_at_the_same_program_time() -> None:
    """A slip keeps the Program time but selects another exact source sample.

    The demand keeps its Clip, asset, binding, revision and every compositing
    input, so the pre-slip pixels would be presented as *this* target's own
    frame (the frame badge is invisible). They are cleared instead and the
    existing loading state is shown until the new exact sample arrives, while a
    seek to another Program time still keeps its compatible picture and says it
    is seeking.
    """

    application = _ensure_app()
    from PySide6.QtGui import QColor, QImage

    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    scenario = make_composite_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-video",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
    )
    before_request = _preview_request_of(scenario)
    # One real slip through the Timeline editor: same Program time, later
    # source window.
    scenario.editor.slip_clip("clip-video", Time(1, 5))
    after_request = _preview_request_of(scenario)

    assert after_request.timeline_time == before_request.timeline_time
    before_layer = before_request.layers[0]
    after_layer = after_request.layers[0]
    assert after_layer.sample_time != before_layer.sample_time
    # Only the sampled source changed: every compositing input is identical.
    # ``window_sample`` carries those same sampled values (and the Clip's source
    # window), which is exactly what a slip moves.
    assert (
        replace(
            after_layer,
            source_time=before_layer.source_time,
            sample_time=before_layer.sample_time,
            source_frame=before_layer.source_frame,
            window_sample=before_layer.window_sample,
        )
        == before_layer
    )

    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=FrameRate(25, 1),
        duration=Time.seconds(2),
    )
    panel.show()
    application.processEvents()
    displayed = AVPreviewFrame(
        generation=before_request.generation,
        clip_id=before_request.clip_id,
        presentation_time=before_request.timeline_time,
        label="pre-slip frame",
    )
    paused = replace(
        _make_av_preview_state(),
        generation=before_request.generation,
        position=before_request.timeline_time,
        video_time=before_request.timeline_time,
        playback_status=PlaybackStatus.PAUSED,
        requested_playing=False,
        video_request=before_request,
        frame=displayed,
    )
    panel.set_av_preview_state(paused)
    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    shown = QtAVPreviewFrame(
        request=before_request,
        frame=displayed,
        image=image,
        source_presentation_time=before_layer.source_time,
        source_frame=before_layer.source_frame,
        media_path=Path("pre-slip.mp4"),
    )
    assert panel.set_av_preview_frame(shown) is True

    # The slipped demand: same Program time, another exact source sample.
    slipped_wait = replace(
        paused,
        generation=paused.generation + 1,
        video_request=after_request,
        visual_status=VisualStatus.LOADING,
        frame=None,
    )
    panel.set_av_preview_state(slipped_wait)
    application.processEvents()
    assert panel.has_preview_image is False
    assert panel.qt_av_frame is None
    assert panel._preview_status_label.property("movixPreviewState") == (
        "loading"
    )
    assert panel.preview_text.startswith("LOADING")

    # The new exact sample takes the canvas and clears the notice.
    exact = replace(
        displayed,
        generation=slipped_wait.generation,
        label="slipped frame",
    )
    panel.set_av_preview_state(
        replace(
            slipped_wait,
            visual_status=VisualStatus.FRAME,
            frame=exact,
        )
    )
    assert panel.set_av_preview_frame(
        QtAVPreviewFrame(
            request=after_request,
            frame=exact,
            image=image,
            source_presentation_time=after_layer.source_time,
            source_frame=after_layer.source_frame,
            media_path=Path("slipped.mp4"),
        )
    ) is True
    application.processEvents()
    assert panel.has_preview_image is True
    assert panel._preview_status_label.property("movixPreviewState") == "frame"

    # Control: a *different* Program time still keeps the compatible picture.
    frame_duration = Time(1, 25)
    next_time = after_request.timeline_time + frame_duration
    next_request = replace(
        after_request,
        timeline_time=next_time,
        layers=(
            replace(
                after_layer,
                source_time=after_layer.source_time + frame_duration,
                sample_time=after_layer.sample_time + frame_duration,
                source_frame=None,
            ),
        ),
    )
    panel.set_av_preview_state(
        replace(
            slipped_wait,
            generation=slipped_wait.generation + 1,
            position=next_time,
            video_time=next_time,
            video_request=next_request,
        )
    )
    application.processEvents()
    assert panel.has_preview_image is True
    assert panel.qt_av_frame is not None
    assert panel.qt_av_frame.request == after_request
    assert panel._preview_status_label.property("movixPreviewState") == (
        "seeking"
    )
    assert panel._preview_status_label.text() == "Seeking exact frame"
    panel.close()


def test_provisional_verification_keeps_the_picture_nature() -> None:
    """A verification notice is orthogonal to what the pixels are.

    Provisional media must keep saying that the verification is running without
    erasing "temporary picture"/"seeking exact frame", and the end of that
    verification must not degrade the badge into a generic loading state while
    the exact frame has not arrived yet.
    """

    application = _ensure_app()
    from PySide6.QtGui import QColor, QImage
    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    coordinator, stable_state, retained_state, request, displayed = (
        _make_stable_av_frame_state()
    )
    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    paused = replace(
        stable_state,
        playback_status=PlaybackStatus.PAUSED,
        requested_playing=False,
    )
    panel.set_av_preview_state(paused)
    image = QImage(160, 90, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    temporary = replace(displayed, exact=False)
    panel.set_av_preview_state(replace(paused, frame=temporary))
    assert panel.set_av_preview_frame(
        QtAVPreviewFrame(
            request=request,
            frame=temporary,
            image=image,
            source_presentation_time=request.top_layer.source_time,
            source_frame=request.top_layer.source_frame,
            media_path=Path("temporary.mp4"),
        )
    ) is True
    assert panel._preview_status_label.text() == "Temporary picture"

    panel.set_provisional_media_verification(True)
    application.processEvents()
    assert panel._preview_status_label.property("movixPreviewState") == (
        "temporary"
    )
    assert panel._preview_status_label.text() == (
        "Temporary picture / Verifying media"
    )
    panel.set_provisional_verification_paused(True)
    application.processEvents()
    assert panel._preview_status_label.text().startswith(
        "Temporary picture / "
    )
    assert "verification paused" in panel._preview_status_label.text()

    # The verification ends while the exact frame is still missing: the nature
    # of the pixels stays, instead of degrading into "Loading".
    exact_wait = replace(
        paused,
        generation=paused.generation + 1,
        visual_status=VisualStatus.LOADING,
        frame=None,
    )
    panel.set_av_preview_state(exact_wait)
    panel.set_provisional_media_verification(False)
    application.processEvents()
    assert panel._preview_status_label.property("movixPreviewState") == (
        "temporary"
    )
    assert panel._preview_status_label.text() == "Temporary picture"
    assert panel.has_preview_image is True

    # A retained picture of another Program time states its own nature too.
    panel.set_av_preview_state(
        replace(exact_wait, video_request=retained_state.video_request)
    )
    application.processEvents()
    assert panel._preview_status_label.property("movixPreviewState") == (
        "temporary"
    )
    panel.set_provisional_media_verification(True)
    application.processEvents()
    assert panel._preview_status_label.text() == (
        "Temporary picture / Verifying media"
    )
    panel.set_provisional_media_verification(False)
    assert panel._preview_status_label.text() == "Temporary picture"

    # An exact frame clears the nature label and keeps the notice orthogonal.
    exact = replace(
        temporary,
        generation=exact_wait.generation,
        presentation_time=retained_state.video_request.timeline_time,
        exact=True,
        label="exact frame",
    )
    panel.set_av_preview_state(
        replace(
            exact_wait,
            visual_status=VisualStatus.FRAME,
            frame=exact,
        )
    )
    assert panel.set_av_preview_frame(
        QtAVPreviewFrame(
            request=retained_state.video_request,
            frame=exact,
            image=image,
            source_presentation_time=retained_state.video_request.top_layer.source_time,
            source_frame=retained_state.video_request.top_layer.source_frame,
            media_path=Path("exact.mp4"),
        )
    ) is True
    application.processEvents()
    assert panel._preview_status_label.property("movixPreviewState") == "frame"
    panel.set_provisional_media_verification(True)
    application.processEvents()
    assert panel._preview_status_label.text() == "Verifying media"
    assert panel._preview_status_label.property("movixPreviewState") == (
        "loading"
    )
    panel.set_provisional_media_verification(False)
    assert panel._preview_status_label.property("movixPreviewState") == "frame"
    panel.close()


def test_reference_panel_clears_stable_frame_on_invalidation() -> None:
    """A different contribution, a new generation or a non-frame status must
    clear the retained image; only the exact same contribution may keep it."""

    application = _ensure_app()

    from PySide6.QtGui import QColor, QImage

    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    (
        coordinator,
        stable_state,
        retained_state,
        request,
        displayed,
    ) = _make_stable_av_frame_state()
    next_request = retained_state.video_request
    assert next_request is not None

    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    red = QImage(160, 90, QImage.Format.Format_RGB32)
    red.fill(QColor("red"))
    stable_qt_frame = QtAVPreviewFrame(
        request=request,
        frame=displayed,
        image=red,
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
        media_path=Path("stable-frame.mp4"),
    )

    def show_stable() -> None:
        panel.set_av_preview_state(stable_state)
        assert panel.set_av_preview_frame(stable_qt_frame) is True
        application.processEvents()
        assert panel.has_preview_image is True

    invalidating_states = (
        # Different Clip on the same track.
        replace(
            retained_state,
            video_request=_replace_top_layer(next_request, clip_id="clip-other"),
        ),
        # Different physical source but same Clip identity.
        replace(
            retained_state,
            video_request=_replace_top_layer(next_request, asset_id="asset-other"),
        ),
        # Same path but a different media observation revision.
        replace(
            retained_state,
            video_request=_replace_top_layer(
                next_request,
                source_revision=next_request.top_layer.source_revision + 1,
            ),
        ),
        # A new generation with a new accepted frame (seek/refresh/edit).
        replace(
            retained_state,
            generation=next_request.generation + 1,
            video_request=replace(
                next_request, generation=next_request.generation + 1
            ),
            frame=replace(
                displayed,
                generation=displayed.generation + 1,
                presentation_time=next_request.timeline_time,
            ),
        ),
        # Gap clears the frame and the image.
        replace(
            retained_state,
            visual_status=VisualStatus.GAP,
            video_request=None,
            frame=None,
        ),
        # Loading means no accepted frame.
        replace(
            retained_state,
            playback_status=PlaybackStatus.BUFFERING,
            visual_status=VisualStatus.LOADING,
            frame=None,
        ),
        # Error must not keep any pixel of the old contribution.
        replace(
            retained_state,
            visual_status=VisualStatus.ERROR,
            playback_status=PlaybackStatus.ERROR,
            requested_playing=False,
            frame=None,
            error=PlaybackError(
                generation=next_request.generation,
                device_epoch=retained_state.device_epoch,
                kind=PlaybackErrorKind.MEDIA,
                code="media_open_failed",
                message="preview failed",
            ),
        ),
        # Closed transport clears the surface.
        replace(
            retained_state,
            visual_status=VisualStatus.OUTSIDE,
            playback_status=PlaybackStatus.CLOSED,
            requested_playing=False,
            video_request=None,
            frame=None,
        ),
    )

    for invalidated in invalidating_states:
        show_stable()
        panel.set_av_preview_state(invalidated)
        application.processEvents()
        assert panel.has_preview_image is False
        assert panel._preview_source_pixmap is None
        assert panel._preview_scaled_pixmap is None
        assert panel.set_av_preview_frame(stable_qt_frame) is False

    panel.close()


def _make_video_only_av_coordinator():
    scenario = make_composite_scenario(source_rate=None)
    scenario.editor.insert_media_clip(
        clip_id="clip-video",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(5)),
    )
    program = _program(scenario)
    clock = FakePlaybackClock()
    decoder = FakeVideoDecoder()
    coordinator = AVPreviewCoordinator(
        program=program,
        clock=clock,
        video_decoder=decoder,
        source_revisions=_source_revisions(program),
    )
    return coordinator, clock, decoder


def test_reference_panel_clears_stable_frame_after_sustained_video_only_stall() -> None:
    """A real coordinator drives the real panel: a normal inter-pump wait keeps
    the accepted pixels, while a sustained video-only stall enters the explicit
    waiting state and the panel drops the stale image."""

    application = _ensure_app()

    from PySide6.QtGui import QColor, QImage

    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    coordinator, clock, decoder = _make_video_only_av_coordinator()
    request = coordinator.state.video_request
    assert request is not None
    displayed = decoder.complete_next(label="n")
    state = coordinator.accept_video_frame(displayed)
    state = coordinator.play()
    assert state.playback_status is PlaybackStatus.PLAYING
    assert state.clock_kind is PlaybackClockKind.MONOTONIC

    panel = ReferencePreviewPanel()
    panel.resize(640, 360)
    panel.configure_timeline(
        edit_rate=coordinator.edit_rate,
        duration=coordinator.duration,
    )
    panel.show()
    application.processEvents()
    panel.set_av_preview_state(state)

    red = QImage(160, 90, QImage.Format.Format_RGB32)
    red.fill(QColor("red"))
    qt_frame = QtAVPreviewFrame(
        request=request,
        frame=displayed,
        image=red,
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
        media_path=Path("video-only-stall.mp4"),
    )
    assert panel.set_av_preview_frame(qt_frame) is True
    application.processEvents()
    assert panel.has_preview_image is True
    assert panel._preview_source_pixmap is not None
    stable_key = panel._preview_source_pixmap.cacheKey()

    # A normal 5-20 ms inter-pump wait with the successor demand in flight must
    # not clear the stable pixels.
    clock.advance(Time(1, 100))  # 10 ms
    brief = coordinator.pump()
    panel.set_av_preview_state(brief)
    application.processEvents()
    assert brief.playback_status is PlaybackStatus.PLAYING
    assert brief.visual_status is VisualStatus.FRAME
    assert brief.frame == displayed
    assert panel.has_preview_image is True
    assert panel._preview_source_pixmap.cacheKey() == stable_key

    # The successor demand never returns: past hard + hold the coordinator owns
    # an explicit waiting state and the stale pixels are gone.
    frame = coordinator.edit_rate.frame_duration
    stalled = brief
    for _ in range(60):
        clock.advance(frame)
        stalled = coordinator.pump()
        panel.set_av_preview_state(stalled)
        if stalled.playback_status is PlaybackStatus.BUFFERING:
            break
    application.processEvents()
    assert stalled.playback_status is PlaybackStatus.BUFFERING
    assert stalled.visual_status is VisualStatus.LOADING
    assert stalled.frame is None
    assert panel.has_preview_image is False
    assert panel._preview_source_pixmap is None
    assert panel._preview_scaled_pixmap is None
    assert panel.set_av_preview_frame(qt_frame) is False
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
        presentation_time=request.top_layer.sample_time,
        source_frame=request.top_layer.source_frame,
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
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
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
        (panel._play_pause_button, "Play program"),
        (panel._retry_button, "Retry preview"),
    )
    assert all(not button.icon().isNull() for button, _ in buttons)
    assert len({button.icon().cacheKey() for button, _ in buttons}) == 2
    for button, tooltip in buttons:
        assert button.toolTip() == tooltip
        assert button.accessibleName() == tooltip
        assert button.focusPolicy() == Qt.FocusPolicy.StrongFocus
    panel.set_av_preview_state(
        replace(_make_av_preview_state(), requested_playing=True,
                playback_status=PlaybackStatus.PLAYING)
    )
    assert panel._play_pause_button.toolTip() == "Pause program"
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
            panel._play_pause_button,
            panel._retry_button,
        )
    )
    qss = application.styleSheet()
    preview_button_qss = qss[
        qss.index("QPushButton#movix-preview-play-pause") : qss.index(
            "QSlider#movix-preview-playhead"
        )
    ]

    assert "border: 1px solid transparent;" in preview_button_qss
    assert "QPushButton#movix-preview-play-pause:enabled:hover" in (
        preview_button_qss
    )
    assert "QPushButton#movix-preview-play-pause:enabled:pressed" in (
        preview_button_qss
    )
    assert "QPushButton#movix-preview-play-pause:focus" in preview_button_qss
    assert "QPushButton#movix-preview-play-pause:disabled" in preview_button_qss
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
    slider_focus_qss = qss[
        qss.index("QSlider#movix-preview-playhead:focus") :
    ]
    assert "border: none;" in slider_focus_qss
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
    tools = panel._monitor_tools.geometry()
    transport = panel._transport.geometry()
    assert stage.bottom() < tools.top()
    assert tools.bottom() < transport.top()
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
    assert panel.playhead_text == "00:00:02:00 / 00:00:02:00"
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
    adapter.request(initial.request)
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


def test_scopes_are_invalidated_again_after_a_fresh_frame(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A repeated loading state must invalidate scopes refreshed in between."""
    _ensure_app()
    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    invalidations: list[str] = []
    monkeypatch.setattr(
        panel._scopes_panel, "invalidate", invalidations.append
    )
    frame_state = _make_av_preview_state()
    loading = replace(
        frame_state, visual_status=VisualStatus.LOADING, frame=None
    )
    try:
        panel.set_av_preview_state(loading)
        panel.set_av_preview_state(loading)
        assert len(invalidations) == 1
        panel.set_av_preview_state(frame_state)
        panel.set_av_preview_state(loading)
        assert len(invalidations) == 2
    finally:
        panel.close()


def test_provisional_media_notice_replaces_the_frame_stage_badge() -> None:
    """A provisional Preview says so instead of claiming a verified frame."""

    _ensure_app()

    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.show()
    _ensure_app().processEvents()
    base = _make_av_preview_state()
    frame_state = replace(base, playback_status=PlaybackStatus.PAUSED)
    panel.set_provisional_media_verification(True)
    panel.set_av_preview_state(frame_state)
    assert panel._preview_status_label.text() == "Verifying media"
    assert panel._preview_status_label.property("movixPreviewState") == (
        "loading"
    )
    # The real frame is still painted; only the badge changes.
    assert panel.av_state is frame_state

    panel.set_provisional_media_verification(False)
    assert panel._preview_status_label.text() == "Frame"
    assert panel._preview_status_label.property("movixPreviewState") == "frame"

    # A settled verification arriving before the flag clears re-applies it.
    panel.set_provisional_media_verification(True)
    panel.set_av_preview_state(frame_state)
    assert panel._preview_status_label.text() == "Verifying media"
    panel.close()


def test_reference_panel_reports_the_display_cost_of_one_frame() -> None:
    """The monitor measures its own per-frame work, with a full identity.

    The automatic policy cannot see what the display does with an accepted
    frame, so the monitor reports it: source image → pixmap → smooth scale
    to the canvas physical size, for exactly one accepted Program frame,
    tagged with that frame's generation, raster tier and the monitor
    geometry the measurement belongs to. A repaint of the same frame at
    another geometry is not a new frame and must not become per-frame
    evidence.
    """

    application = _ensure_app()

    from PySide6.QtGui import QColor, QImage

    from movix.app import PreviewDisplayCost
    from movix.core import Time
    from movix.ui.qt import QtAVPreviewFrame, ReferencePreviewPanel

    coordinator = _make_preview_coordinator()
    request = coordinator.state.request
    assert request is not None
    accepted = AVPreviewFrame(
        generation=request.generation,
        clip_id=request.clip_id,
        presentation_time=request.timeline_time,
        label="display cost frame",
    )
    state = replace(
        _make_av_preview_state(),
        generation=request.generation,
        position=request.timeline_time,
        video_time=request.timeline_time,
        video_request=request,
        frame=accepted,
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
    reports: list[PreviewDisplayCost] = []
    panel.preview_display_cost_measured.connect(reports.append)

    image = QImage(320, 180, QImage.Format.Format_RGB32)
    image.fill(QColor("red"))
    qt_frame = QtAVPreviewFrame(
        request=request,
        frame=accepted,
        image=image,
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
        media_path=Path("display-cost.mp4"),
    )
    assert panel.set_av_preview_frame(qt_frame) is True
    assert len(reports) == 1
    report = reports[0]
    assert isinstance(report, PreviewDisplayCost)
    # The report names the exact frame that was measured, so it can only ever
    # complete that frame's request sample.
    assert report.frame_key == (
        accepted.generation,
        accepted.clip_id,
        accepted.presentation_time,
        accepted.raster_scale,
    )
    assert report.generation == request.generation
    assert report.clip_id == accepted.clip_id
    assert report.presentation_time == accepted.presentation_time
    assert report.raster_scale == request.raster_scale
    # One derivation owns the geometry: the report and the automatic ceiling
    # can never disagree about the physical pixels they describe.
    assert report.canvas_pixels == panel._physical_canvas_pixels()
    assert report.canvas_pixels[0] > 0 and report.canvas_pixels[1] > 0
    assert Time.zero() <= report.cost

    # A geometry repaint rescales the same accepted frame, but that is not a
    # new frame: it must not report again.
    panel.resize(720, 400)
    application.processEvents()
    assert len(reports) == 1

    # A genuinely new accepted frame is a new measurement, and it names that
    # frame instead of repeating the identity of the previous one.
    next_frame = AVPreviewFrame(
        generation=accepted.generation,
        clip_id=accepted.clip_id,
        presentation_time=accepted.presentation_time + Time(1, 25),
        label="display cost frame",
        raster_scale=accepted.raster_scale,
    )
    next_request = replace(
        request,
        timeline_time=next_frame.presentation_time,
    )
    next_qt_frame = QtAVPreviewFrame(
        request=next_request,
        frame=next_frame,
        image=image,
        source_presentation_time=request.top_layer.source_time,
        source_frame=request.top_layer.source_frame,
        media_path=Path("display-cost.mp4"),
    )
    panel.set_av_preview_state(
        replace(
            state,
            position=next_frame.presentation_time,
            video_time=next_frame.presentation_time,
            video_request=next_request,
            frame=next_frame,
        )
    )
    assert panel.set_av_preview_frame(next_qt_frame) is True
    assert len(reports) == 2
    assert reports[1].frame_key == (
        next_frame.generation,
        next_frame.clip_id,
        next_frame.presentation_time,
        next_frame.raster_scale,
    )
    assert reports[1].frame_key != reports[0].frame_key
    panel.close()
