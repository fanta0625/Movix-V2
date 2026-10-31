"""Built-in task layouts: menu entry, pane projection and persistence.

The layouts only reorganize panels that already exist. They must never change
the Project, history, dirty state, selection, playhead or any task, and the
choice is an application-level view preference rather than Project content.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from movix.ui.qt import WorkspaceWindow

from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_clip_compositing_editor_semantic import _project


def _pane_sizes(layout: object) -> tuple[int, int, int, int]:
    media = layout.workspace_splitter.sizes()[0]
    upper = layout.upper_splitter.sizes()
    return (media, upper[0], upper[1], upper[2])


def _open(
    window: WorkspaceWindow,
    application: object,
    path: Path,
):
    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=application)
    for _ in range(8):
        driver.process_events()
    runtime = window._current_runtime()
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id, session_id=runtime.session_id
    )
    return driver, runtime, session


def _dispose(window: WorkspaceWindow, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_task_layout_menu_reorganizes_panes_without_touching_the_project(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, runtime, session = _open(
            window, qt_application, _project(tmp_path / "layout.movix")
        )
        timeline = driver.timeline()
        timeline.select_clip("clip-v1")
        driver.process_events()
        layout = runtime.workspace_layout
        menu = window._window_chrome.workspace_menu
        assert menu is not None
        assert [action.text() for action in menu.actions()] == [
            "Editing",
            "Color",
            "Audio",
            "Delivery",
            "",
            "Restore Default Layout",
        ]
        # A fresh application scope opens in the accepted default layout.
        assert window._task_layout_actions["edit"].isChecked()
        base = _pane_sizes(layout)
        assert all(value > 0 for value in base)
        before = session.observe()
        playhead = timeline.playhead()
        selection = timeline.selected_clip_ids()

        color_action = next(
            action for action in menu.actions() if action.text() == "Color"
        )
        color_action.trigger()
        driver.process_events()
        assert layout.current_task_layout() == "color"
        assert window._task_layout_actions["color"].isChecked()
        media, program, dock, ai = _pane_sizes(layout)
        assert media < base[0]
        assert dock > base[2]
        assert program > 0 and ai > 0
        after = session.observe()
        # Layout switching is a view operation: no Project, history, dirty,
        # revision, selection or playhead change.
        assert (after.state, after.editing) == (before.state, before.editing)
        assert after.semantic_snapshot == before.semantic_snapshot
        assert timeline.selected_clip_ids() == selection
        assert timeline.playhead() == playhead

        restore = next(
            action
            for action in menu.actions()
            if action.text() == "Restore Default Layout"
        )
        restore.trigger()
        driver.process_events()
        assert layout.current_task_layout() == "edit"
        assert window._task_layout_actions["edit"].isChecked()
        assert _pane_sizes(layout) == base
        assert session.observe().state == before.state
    finally:
        _dispose(window, qt_application)


def test_task_layout_is_persisted_for_later_tabs(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, runtime, session = _open(
            window, qt_application, _project(tmp_path / "layout-one.movix")
        )
        layout = runtime.workspace_layout
        window._apply_task_layout("audio")
        driver.process_events()
        audio_proportions = _panel_proportions(layout)
        assert layout.current_task_layout() == "audio"
        assert audio_proportions == pytest.approx(
            (0.18, 0.32, 0.45), abs=0.02
        )

        second = _project(tmp_path / "layout-two.movix")
        assert window.open_project(second) is not None
        driver.process_events()
        other = window._current_runtime()
        assert other.workspace_layout.current_task_layout() == "audio"
        assert _panel_proportions(
            other.workspace_layout
        ) == pytest.approx(audio_proportions, abs=0.02)
        assert window._task_layout_actions["audio"].isChecked()

        window._tabs.setCurrentIndex(0)
        driver.process_events()
        assert window._task_layout_actions["audio"].isChecked()
        assert session.observe().state.project_revision == 0
    finally:
        _dispose(window, qt_application)


def _panel_proportions(
    layout: object,
) -> tuple[float, float, float]:
    media = layout.workspace_splitter.sizes()[0]
    upper = layout.upper_splitter.sizes()
    available = media + sum(upper)
    root = layout.root_splitter.sizes()
    return (
        media / available,
        upper[1] / available,
        root[0] / sum(root),
    )
