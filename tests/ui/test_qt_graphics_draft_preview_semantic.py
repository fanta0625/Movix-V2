"""Uncommitted graphics text echoes into Program Preview through one owner."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from movix.ui.qt import WorkspaceWindow
from tests.ui.support import WorkspaceDriver
from tests.ui.test_qt_timeline_graphics_semantic import (
    _project as _graphics_project,
)
from tests.ui.test_qt_workspace_window import _dispose_window


def _open_titles_tab(window: object, application: object, path: Path):
    driver = WorkspaceDriver(window, application=application)
    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    tab = next(
        item for item in window.workspace.observe().tabs if item.is_current
    )
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id,
    )
    driver.open_titles()
    driver.add_graphics_title()
    return driver, timeline, session


def test_typing_a_title_publishes_one_monitor_echo(
    qt_application, tmp_path: Path,
) -> None:
    """Typing stays a draft while the panel echoes it for the Program monitor."""

    window = WorkspaceWindow()
    try:
        driver, _, session = _open_titles_tab(
            window, qt_application, _graphics_project(tmp_path, objects=())
        )
        panel = window._current_runtime().graphics_panel
        before = session.observe()
        accepted = panel._title_text.toPlainText()
        emitted: list[object] = []
        panel.draft_previewed.connect(emitted.append)
        assert panel._preview_draft_emitted is False

        driver.set_graphics_title_text("Live title")
        assert emitted, "the panel must publish its uncommitted object"
        draft = emitted[-1]
        assert draft is not None
        assert draft.text.text == "Live title"
        assert panel._preview_draft_emitted is True
        # The echo is monitor-only: nothing is written before Apply.
        after = session.observe()
        assert after.state == before.state
        assert after.editing == before.editing
        assert after.semantic_snapshot == before.semantic_snapshot
        assert accepted != "Live title"

        # Apply commits once and takes the echo back.
        driver.apply_graphics()
        driver.wait_for(
            lambda: panel._preview_draft_emitted is False,
            description="the monitor echo to clear after Apply",
        )
        assert emitted[-1] is None
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        committed = session.observe().project.timeline.get_graphics_object(
            panel.selected_object_id()
        )
        assert committed.text.text == "Live title"
        # No stale echo survives the commit on a repeated projection.
        driver.process_events()
        assert panel._preview_draft_emitted is False
    finally:
        _dispose_window(window, qt_application)


def test_cancel_drops_the_monitor_echo_without_a_command(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, _, session = _open_titles_tab(
            window, qt_application, _graphics_project(tmp_path, objects=())
        )
        panel = window._current_runtime().graphics_panel
        accepted = panel._title_text.toPlainText()
        before = session.observe()
        driver.set_graphics_title_text("Discarded")
        assert panel._preview_draft_emitted is True
        driver.click_graphics_control("movix-graphics-cancel")
        driver.wait_for(
            lambda: panel._preview_draft_emitted is False,
            description="Cancel to drop the monitor echo",
        )
        assert panel._title_text.toPlainText() == accepted
        after = session.observe()
        assert after.state == before.state
        assert after.editing == before.editing
        assert after.semantic_snapshot == before.semantic_snapshot
    finally:
        _dispose_window(window, qt_application)
