from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from movix.app import PreviewCoordinator
from movix.core import Time, TimeRange, create_project_semantic_snapshot
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from movix.ui import PreviewError, PreviewErrorKind, PreviewStatus

from tests.core.support import make_scenario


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
        }
    )

    assert "resolve_video_at" not in source
    assert "source_range" not in source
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
    assert panel._playhead_label.minimumHeight() == 32
    assert panel._playhead_label.maximumHeight() == 32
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
    scenario = make_scenario()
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
    coordinator = PreviewCoordinator(program=_program(scenario))

    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.configure_timeline(
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
        duration=scenario.editor.timeline.duration,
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


def _make_preview_coordinator() -> PreviewCoordinator:
    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-video",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.seconds(5), Time.seconds(2)),
    )
    return PreviewCoordinator(program=_program(scenario))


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
