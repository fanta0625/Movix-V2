"""Semantic Workspace tests for the Timeline waveform leaf.

They drive the formal ``movix`` Workspace through the existing semantic
``WorkspaceDriver``/``TimelineDriver`` and observe the private waveform runtime
while the user operation is happening, never only after it settles.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="PySide6 and PyAV are required for the Timeline waveform leaf",
)


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _workspace_project(tmp_path: Path) -> Path:
    from movix.core import (
        FrameRate,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        Time,
        TimeRange,
        TrackKind,
    )
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        probe_local_media,
    )
    from tests.core.support import make_empty_project

    project = make_empty_project(
        name="Waveform workspace",
        project_id="waveform-workspace",
        edit_rate=FrameRate(25, 1),
    )
    media_path = (MEDIA_ROOT / "av_sync_preview.mp4").resolve()
    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    target = LocalSemanticMediaTarget(flavor, str(media_path).replace("\\", "/"))
    probe = probe_local_media(media_path, cadence_probe_mode=CadenceProbeMode.FULL_SCAN)
    confirmed = tuple(
        f"{stream.kind.value}-stream-{stream.container_stream_index}"
        for stream in probe.streams
    )
    import_probed_asset(
        project,
        probe,
        asset_id="asset-wave",
        name="Program A/V",
        semantic_media_target=target,
        confirmed_stream_ids=confirmed,
    )
    editor = project.edit_timeline(project.timeline.id)
    video = editor.add_track(track_id="v1", name="V1", kind=TrackKind.VIDEO)
    audio = editor.add_track(track_id="a1", name="A1", kind=TrackKind.AUDIO)
    editor.insert_linked_av_clips(
        video_track_id=video.id,
        audio_track_id=audio.id,
        asset_id="asset-wave",
        video_stream_id="video-stream-0",
        audio_stream_id="audio-stream-1",
        at=Time.zero(),
        asset_source_range=TimeRange(Time.zero(), Time.seconds(20)),
        video_clip_id="clip-linked-v",
        audio_clip_id="clip-linked-a",
        link_id="link-wave",
    )
    path = tmp_path / "waveform-workspace.movix"
    project.save_json(path)
    return path


def _open_workspace(qt_application: object, project_path: Path):
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    window = WorkspaceWindow()
    assert window.open_project(project_path) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
    )
    return window, driver, timeline


def _runtime_for(window: object) -> object:
    runtime = window._current_runtime()
    assert runtime is not None
    resource = runtime.timeline_resource_runtime
    assert resource is not None
    return resource


def _ready_cells(resource: object) -> int:
    return sum(
        1
        for visual in resource.waveform_visuals
        for sample in visual.samples
        if sample.state == "ready"
    )


def _mode_summary(timeline: object) -> str:
    root = timeline.root._quick_view.rootObject()
    assert root is not None
    return str(root.property("renderedWaveformModeSummary"))


def _wait_for_waveform(driver: object, window: object) -> object:
    resource = _runtime_for(window)
    driver.wait_for(
        lambda: resource.accepted_evidence is not None,
        description="accepted Timeline media observation",
    )
    driver.wait_for(
        lambda: _ready_cells(resource) > 0,
        description="ready waveform cells",
        timeout_ms=30_000,
    )
    return resource


def _settle_viewport(driver: object, timeline: object) -> None:
    """Bounded wait until the accepted viewport scale stops changing."""

    state: dict[str, object] = {"previous": None, "stable": 0}

    def settled() -> bool:
        current = timeline.viewport_scale()
        if current == state["previous"]:
            state["stable"] = int(state["stable"]) + 1
        else:
            state["stable"] = 0
        state["previous"] = current
        return int(state["stable"]) >= 5

    driver.wait_for(
        settled,
        description="Timeline viewport to settle",
        timeout_ms=10_000,
    )


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_formal_workspace_linked_card_shows_real_waveform(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline = _open_workspace(
        qt_application,
        _workspace_project(tmp_path),
    )
    try:
        resource = _wait_for_waveform(driver, window)
        summary = _mode_summary(timeline)
        # A linked pair stays one composite card and draws the single-sided
        # peak over the filmstrip; it never draws a second Audio card.
        assert ":single:" in summary
        assert ":double:" not in summary
        ready = _ready_cells(resource)
        assert ready > 0

        # A real selection click must not blank the accepted waveform.
        timeline.select_clip("clip-linked-v")
        driver.process_events()
        assert _ready_cells(resource) >= ready
    finally:
        _dispose(window, qt_application)


def test_formal_workspace_scroll_keeps_waveform_ready(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, timeline = _open_workspace(
        qt_application,
        _workspace_project(tmp_path),
    )
    try:
        resource = _wait_for_waveform(driver, window)
        before = timeline.viewport_scale()
        # Reach a real horizontally-scrollable zoom through the real Zoom In
        # button only; no private scale proposal is used by this test.
        for _ in range(40):
            if timeline.horizontal_scrollbar_active():
                break
            timeline.click_zoom_in()
            _settle_viewport(driver, timeline)
        assert timeline.horizontal_scrollbar_active()
        assert timeline.viewport_scale() != before
        _wait_for_waveform(driver, window)

        ready_counts: list[int] = []

        def observe() -> None:
            # Called while the scrollbar button is still held.
            ready_counts.append(_ready_cells(resource))
            assert ready_counts[-1] > 0, "scrolling blanked every loaded peak"

        timeline.drag_horizontal_scrollbar(60.0, steps=6, observe=observe)
        assert ready_counts
        assert min(ready_counts) > 0
    finally:
        _dispose(window, qt_application)
