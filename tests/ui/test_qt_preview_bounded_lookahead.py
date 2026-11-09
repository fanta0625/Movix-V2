"""Semantic Workspace coverage for bounded same-source Preview lookahead.

Drives the formal Workspace Program Monitor through the existing
``WorkspaceDriver``/``PreviewDriver`` user path (Play/Pause) and asserts that
the bounded lookahead demand stays a Preview-runtime concern: Project,
history, dirty, revision and Timeline selection never change.  Offscreen
passing here is regression evidence only, not physical GUI/audio acceptance.
"""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest
from PySide6.QtWidgets import QApplication

from movix.core import Time
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _copy_fixture(name: str, tmp_path: Path) -> Path:
    src = (_FIXTURES / name).resolve()
    dst = tmp_path / name
    shutil.copy2(src, dst)
    return dst


def _prepare_preview_project(tmp_path: Path) -> Path:
    _copy_fixture("preview_25fps.mp4", tmp_path)
    return _copy_fixture("preview_project.movix.json", tmp_path)


def test_workspace_bounded_lookahead_is_project_read_only(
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

    runtime = window._current_runtime()
    assert runtime is not None
    session_owner = window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )
    initial = session_owner.observe()
    initial_selection = driver.timeline().selected_clip_ids()
    assert not initial.state.is_dirty

    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="Preview Play control to become enabled",
        timeout_ms=10_000,
    )

    preview.click_play()
    preview.wait_for_playing(True)

    coordinator = window._current_runtime().preview_runtime.coordinator
    assert coordinator.state.requested_playing is True
    # The lookahead window exists only while the next edit frames keep the very
    # same layer stack, so this fixture has none for the frames right before its
    # overlay Clip starts. Playback may already be anywhere in the first clip by
    # the time this wait runs, so the pair is captured in one observation
    # instead of comparing two later samples.
    observed: dict[str, object] = {}

    def _lookahead_ready() -> bool:
        current = coordinator.state.video_request
        window = coordinator._video_lookahead_request
        if current is None or not window:
            return False
        observed["current"] = current
        observed["window"] = window
        return True

    driver.wait_for(
        _lookahead_ready,
        description="bounded same-source lookahead window",
        timeout_ms=10_000,
    )
    current_request = observed["current"]
    lookahead = observed["window"]
    assert 1 <= len(lookahead) <= coordinator.tuning.video_lookahead_frames
    assert all(
        item.clip_id == current_request.clip_id for item in lookahead
    )
    assert all(
        item.timeline_time > current_request.timeline_time for item in lookahead
    )
    assert lookahead[0].timeline_time == (
        current_request.timeline_time + coordinator.edit_rate.frame_duration
    )
    # The window is ordered nearest first and never repeats a Program instant.
    times = [item.timeline_time for item in lookahead]
    assert times == sorted(times)
    assert len(set(times)) == len(times)

    driver.wait_for(
        lambda: coordinator.state.position > Time.zero(),
        description="Program position to advance while playing",
        timeout_ms=10_000,
    )

    preview.click_pause()
    preview.wait_for_playing(False)

    current = session_owner.observe()
    assert not current.state.is_dirty
    assert current.state.project_revision == initial.state.project_revision
    assert (
        current.semantic_snapshot.sha256 == initial.semantic_snapshot.sha256
    )
    assert (
        current.semantic_snapshot.normalized_bytes
        == initial.semantic_snapshot.normalized_bytes
    )
    assert current.editing.history == initial.editing.history
    assert driver.timeline().selected_clip_ids() == initial_selection

    window.close()
    driver.process_events()
