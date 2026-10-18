"""Semantic Workspace coverage for the retained Preview stable frame.

Drives the formal Workspace Program Monitor through the existing
``WorkspaceDriver``/``PreviewDriver`` user path and asserts, on the real
``ReferencePreviewPanel``, that the accepted image survives a same-contribution
demand change (the coordinator retains the displayed frame while the next
demand is in flight) and that a new authoritative frame replaces it.

The transport clock and the first successor request are injected at the
existing production port boundaries so the in-flight window is deterministic;
the Play intent and every observable image still go through the real Qt path.
Offscreen passing here is regression evidence only, not physical GUI/audio
acceptance.
"""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from movix.app import (
    AVPreviewState,
    FakePlaybackClock,
    PlaybackClockKind,
    VisualStatus,
)
from movix.core import Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_DEFER_MS = 1_500


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _prepare_preview_project(tmp_path: Path) -> Path:
    for name in ("preview_25fps.mp4", "preview_project.movix.json"):
        shutil.copy2((_FIXTURES / name).resolve(), tmp_path / name)
    return tmp_path / "preview_project.movix.json"


def test_workspace_panel_keeps_stable_frame_across_same_contribution_demand(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()

    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()
    window.open_project(project_file)
    driver.process_events()

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )
    panel = preview.root
    driver.wait_for(
        lambda: panel.has_preview_image
        and panel.av_state is not None
        and panel.av_state.visual_status is VisualStatus.FRAME,
        description="initial accepted frame on the real panel",
        timeout_ms=10_000,
    )

    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    preview_runtime = runtime.preview_runtime
    coordinator = preview_runtime.coordinator
    adapter = preview_runtime._video_decoder
    assert adapter is not None
    assert coordinator.state.clock_kind is PlaybackClockKind.MONOTONIC

    initial_frame = coordinator.state.frame
    assert initial_frame is not None
    initial_key = panel._preview_source_pixmap.cacheKey()

    # Deterministic in-flight window.  The playback clock port is replaced by
    # the existing fake so the position only moves when this test asks, and the
    # first successor request is deferred at the decoder port.  No product
    # state is changed and no test-only production entry point is added.
    fake_clock = FakePlaybackClock(coordinator._clock.now)
    original_clock = coordinator._clock
    coordinator._clock = fake_clock
    original_request = adapter.request
    deferred: dict[str, object] = {"done": False}

    def defer_first_successor(request):
        if deferred["done"]:
            original_request(request)
            return
        deferred["done"] = True
        QTimer.singleShot(
            _DEFER_MS,
            lambda: original_request(request),
        )

    adapter.request = defer_first_successor
    try:
        preview.click_play()
        preview.wait_for_playing(True)
        fake_clock.advance(coordinator.edit_rate.frame_duration)
        driver.wait_for(
            lambda: coordinator.state.video_request is not None
            and coordinator.state.frame == initial_frame
            and coordinator.state.video_request.timeline_time
            > initial_frame.presentation_time,
            description="successor demand in flight over the retained frame",
            timeout_ms=10_000,
        )

        # The exact accepted pixels must still be rendered by the real panel.
        assert panel.has_preview_image is True
        assert panel.qt_av_frame is not None
        assert panel.qt_av_frame.frame == initial_frame
        assert panel._preview_source_pixmap is not None
        assert panel._preview_source_pixmap.cacheKey() == initial_key

        # The new authoritative frame replaces the retained stable frame.
        driver.wait_for(
            lambda: coordinator.state.frame is not None
            and coordinator.state.frame.presentation_time
            > initial_frame.presentation_time
            and panel.has_preview_image,
            description="new authoritative frame replaces the stable frame",
            timeout_ms=10_000,
        )
        assert panel.qt_av_frame is not None
        assert panel.qt_av_frame.frame == coordinator.state.frame
    finally:
        adapter.request = original_request
        coordinator._clock = original_clock

    session_owner = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    observed = session_owner.observe()
    assert not observed.state.is_dirty

    preview.click_pause()
    preview.wait_for_playing(False)
    window.close()
    driver.process_events()


@pytest.mark.parametrize("prepared", [True, False])
def test_ready_overlay_exit_does_not_publish_loading(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    prepared: bool,
) -> None:
    """A prepared cut is atomic; a real miss must still expose loading."""
    project_file = _prepare_preview_project(tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()
    window.open_project(project_file)
    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled and preview.has_preview_image(),
        description="initial Preview frame",
        timeout_ms=10_000,
    )
    runtime = window._current_runtime()
    assert runtime is not None and runtime.preview_runtime is not None
    preview_runtime = runtime.preview_runtime
    coordinator = preview_runtime.coordinator
    adapter = preview_runtime._video_decoder
    controller = preview_runtime._controller
    assert adapter is not None and controller is not None
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id, session_id=runtime.session_id,
    )
    initial = session.observe()
    cut = Time(13, 25)
    preview.seek_to_time(cut - coordinator.edit_rate.frame_duration)
    driver.wait_for(
        lambda: preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time
        == cut - coordinator.edit_rate.frame_duration,
        description="last composite before the overlay ends",
        timeout_ms=10_000,
    )
    assert len(preview.root.qt_av_frame.request.layers) == 2
    original_clock = coordinator._clock
    fake_clock = FakePlaybackClock(original_clock.now)
    coordinator._clock = fake_clock
    observed: list[AVPreviewState] = []
    controller.state_observed.connect(observed.append)
    if not prepared:
        # Inject only at the decoder port: controls and displayed results still
        # traverse the formal Workspace path. No prepared frame may be faked.
        monkeypatch.setattr(adapter, "prewarm", lambda request: None)
    try:
        preview.click_play()
        preview.wait_for_playing(True)
        if prepared:
            driver.wait_for(
                lambda: adapter.retained_prefetch_frames == 1,
                description="complete cut frame prepared privately",
                timeout_ms=10_000,
            )
        else:
            assert adapter.retained_prefetch_frames == 0
        target = coordinator._video_cut_prewarm_request
        assert target is not None and target.timeline_time == cut
        assert len(target.layers) == 1
        assert preview.root.qt_av_frame.request.timeline_time < cut
        promotions = adapter.promoted_prewarms
        fake_clock.advance(coordinator.edit_rate.frame_duration)
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time == cut,
            description="prepared lower-track frame displayed at the cut",
            timeout_ms=10_000,
        )
        after_cut = [state for state in observed if state.video_time >= cut]
        assert after_cut
        if prepared:
            assert all(
                state.visual_status is VisualStatus.FRAME for state in after_cut
            )
        else:
            loading = [
                state for state in after_cut
                if state.visual_status is VisualStatus.LOADING
            ]
            assert loading
            assert all(state.frame is None for state in loading)
        assert adapter.promoted_prewarms == promotions + int(prepared)
        assert coordinator._video_request_pending is None
        displayed = preview.root.qt_av_frame
        assert len(displayed.request.layers) == 1
        assert displayed.request.clip_id == "clip-base-a"
        assert displayed.frame.presentation_time == cut
        assert preview.has_preview_image()
        current = session.observe()
        assert current.state == initial.state
        assert current.editing.history == initial.editing.history
        assert (
            current.semantic_snapshot.sha256 == initial.semantic_snapshot.sha256
        )
        preview.click_pause()
        preview.wait_for_playing(False)
    finally:
        controller.state_observed.disconnect(observed.append)
        coordinator._clock = original_clock
        window.close()
        driver.process_events()
