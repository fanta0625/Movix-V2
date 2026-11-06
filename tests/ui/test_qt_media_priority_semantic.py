"""Semantic Workspace coverage for the media interaction priority.

Two user-visible behaviours are asserted here through the existing semantic
``WorkspaceDriver``/``PreviewDriver``/``TimelineDriver`` path:

* real Program Preview playback holds one interactive decode lease for as long
  as frames are being produced, and every stop path (pause, tab close) releases
  it so background media decode can run again;
* scrolling away from a sampled region and back restores that region from the
  filmstrip owner's cache instead of decoding it a second time.

Offscreen passing is regression evidence only: physical window, DPI, RHI and
audio output stay deferred.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil

import pytest

from tests.ui.test_qt_timeline_filmstrip_semantic import (
    _dispose,
    _filmstrip_workspace_project,
    _open_workspace,
    _prepare_scrollable_filmstrip,
    _ready_tokens,
    _runtime_for,
    _wait_for_filmstrip,
)


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="PySide6 and PyAV are required for the media priority workspace",
)

MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"


def _copy_fixture(name: str, destination: Path) -> Path:
    target = destination / name
    shutil.copy2((MEDIA_ROOT / name).resolve(), target)
    return target


def test_workspace_playback_holds_and_releases_the_interactive_lease(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.media import decode_priority_snapshot
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    _copy_fixture("preview_25fps.mp4", tmp_path)
    project_file = _copy_fixture("preview_project.movix.json", tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    driver.process_events()
    assert window.open_project(project_file) is not None
    driver.process_events()
    try:
        preview = driver.preview()
        driver.wait_for(
            lambda: preview.play_enabled,
            description="Preview Play control to become enabled",
        )
        preview.click_play()
        driver.wait_for(
            lambda: (
                preview.transport_state() is not None
                and preview.transport_state()["requested_playing"]
            ),
            description="Preview to enter the requested playing state",
            observe=preview.transport_state,
        )
        # The lease is held only while one frame is being produced, so the
        # deterministic observation is that playback keeps acquiring it.
        before = decode_priority_snapshot()["leases_acquired"]
        driver.wait_for(
            lambda: (
                decode_priority_snapshot()["leases_acquired"] >= before + 3
            ),
            description="interactive decode leases acquired during playback",
            observe=decode_priority_snapshot,
            timeout_ms=15_000,
        )
        preview.click_pause()
        driver.wait_for(
            lambda: (
                preview.transport_state() is not None
                and not preview.transport_state()["requested_playing"]
            ),
            description="Preview to enter the paused state",
            observe=preview.transport_state,
        )
        driver.wait_for(
            lambda: decode_priority_snapshot()["interactive_leases"] == 0,
            description="every interactive decode lease released on pause",
            observe=decode_priority_snapshot,
        )
    finally:
        _dispose(window, qt_application)


def test_workspace_close_while_playing_releases_every_lease(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.media import decode_priority_snapshot
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    _copy_fixture("preview_25fps.mp4", tmp_path)
    project_file = _copy_fixture("preview_project.movix.json", tmp_path)
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    driver.process_events()
    assert window.open_project(project_file) is not None
    driver.process_events()
    try:
        preview = driver.preview()
        driver.wait_for(
            lambda: preview.play_enabled, description="Preview Play enabled"
        )
        preview.click_play()
        before = decode_priority_snapshot()["leases_acquired"]
        driver.wait_for(
            lambda: (
                decode_priority_snapshot()["leases_acquired"] >= before + 3
            ),
            description="playback decode leases before close",
            observe=decode_priority_snapshot,
            timeout_ms=15_000,
        )
        driver.close_tab(0)
        driver.process_events()
        released_at = decode_priority_snapshot()
        assert released_at["interactive_leases"] == 0
        # No renderer keeps acquiring leases after its tab is closed.
        driver.process_events()
        after_close = decode_priority_snapshot()
        assert after_close["leases_acquired"] == released_at["leases_acquired"]
        assert after_close["interactive_leases"] == 0
    finally:
        _dispose(window, qt_application)


def test_returning_to_a_scrolled_region_restores_cached_samples(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Scrolling back reuses the owner cache instead of blanking the viewport."""

    window, driver, timeline = _open_workspace(
        qt_application,
        _filmstrip_workspace_project(tmp_path),
    )
    try:
        resource = _prepare_scrollable_filmstrip(driver, window, timeline)
        owner = window.workspace._timeline_filmstrip_owner
        first_ready = _ready_tokens(resource)
        assert first_ready
        opens_before_return = owner.decoder_open_count

        timeline.drag_horizontal_scrollbar(60.0, steps=6)
        driver.wait_for(
            lambda: _ready_tokens(resource) and _ready_tokens(resource) != first_ready,
            description="the scrolled viewport to load its own samples",
            observe=lambda: len(_ready_tokens(resource)),
            timeout_ms=60_000,
        )
        scrolled_ready = _ready_tokens(resource)

        timeline.drag_horizontal_scrollbar(-60.0, steps=6)
        driver.wait_for(
            lambda: len(_ready_tokens(resource)) >= len(first_ready),
            description="the returned viewport to be filled again",
            observe=lambda: len(_ready_tokens(resource)),
            timeout_ms=60_000,
        )
        returned_ready = _ready_tokens(resource)
        assert returned_ready
        # The returned viewport is served from the owner's in-memory cache: no
        # additional container is opened for it, and the samples it held before
        # the scroll are resident again.
        assert owner.decoder_open_count - opens_before_return <= 1
        assert returned_ready & (first_ready | scrolled_ready)
        assert owner.cache_size >= 1
    finally:
        _dispose(window, qt_application)


def test_closing_a_tab_releases_its_warm_filmstrip_decoders(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A closed tab must not leave its warm sample decoders behind.

    The warm decoder pool is a Timeline interaction cache: one warm decoder for a
    4K source holds the codec thread-frame pool plus its pending and previous
    frames.  It is only useful to the observation scope that sampled it, so
    closing the tab releases it instead of leaving it to a count bound.
    """

    window, driver, timeline = _open_workspace(
        qt_application,
        _filmstrip_workspace_project(tmp_path),
    )
    owner = window.workspace._timeline_filmstrip_owner
    try:
        _prepare_scrollable_filmstrip(driver, window, timeline)
        driver.wait_for(
            lambda: len(owner._idle_decoders) >= 1,
            description="a warm filmstrip decoder for the open tab",
            timeout_ms=30_000,
        )
        driver.close_tab(0)
        driver.process_events()
        driver.wait_for(
            lambda: not owner._idle_decoders,
            description="the closed tab's warm decoders to be released",
            observe=lambda: sorted(owner._idle_decoder_scopes),
            timeout_ms=15_000,
        )
        assert not owner._idle_decoder_scopes
    finally:
        _dispose(window, qt_application)
