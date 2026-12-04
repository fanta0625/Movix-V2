"""Read-only History surface over one tab's committed editing steps.

The panel projects the observed history metadata only: it cannot jump, so it is
never a second writer over the session's own undo/redo.
"""

from __future__ import annotations

from pathlib import Path

from tests.ui.test_qt_workspace_window import (
    _dispose_window,
    _new_named_project,
    _settle_layout,
)


def _open(tmp_path: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_600, 1_000)
    _new_named_project(window, tmp_path / "history.movix", "History")
    window.show()
    _settle_layout(window)
    tab = window._current_tab()
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    return window, session


def _commit_tracks(session: object, count: int = 3) -> None:
    from movix.core import TrackKind
    from movix.editing import AddTrackEdit, ProjectEditRequest

    for index in range(count):
        observation = session.observe()
        result = session.editing.execute(
            ProjectEditRequest(
                observation.editing.version,
                (
                    AddTrackEdit(
                        kind=TrackKind.MEDIA,
                        name=f"M{index}",
                        track_id=f"track-{index}",
                    ),
                ),
                f"Add track {index}",
            )
        )
        assert result.status.value == "committed"


def _rows(dialog: object) -> list[tuple[str, str, str]]:
    tree = dialog.entries
    return [
        (
            tree.topLevelItem(index).text(0),
            tree.topLevelItem(index).text(1),
            tree.topLevelItem(index).text(2),
        )
        for index in range(tree.topLevelItemCount())
    ]


def test_history_lists_every_entry_newest_first(qt_application, tmp_path) -> None:
    from movix.ui.qt._workspace_history import _HistoryDialog

    window, session = _open(tmp_path)
    try:
        _commit_tracks(session)
        history = session.observe().editing.history
        dialog = _HistoryDialog(history, window)
        try:
            assert dialog.summary.text() == "3 applied · 0 redoable"
            assert _rows(dialog) == [
                ("3", "Add track 2", "Applied"),
                ("2", "Add track 1", "Applied"),
                ("1", "Add track 0", "Applied"),
            ]
        finally:
            dialog.deleteLater()
    finally:
        _dispose_window(window, qt_application)


def test_history_marks_the_redoable_tail_after_an_undo(
    qt_application, tmp_path,
) -> None:
    from movix.ui.qt._workspace_history import _HistoryDialog

    window, session = _open(tmp_path)
    try:
        _commit_tracks(session)
        version = session.observe().editing.version
        session.editing.undo(expected=version)
        history = session.observe().editing.history
        dialog = _HistoryDialog(history, window)
        try:
            assert dialog.summary.text() == "2 applied · 1 redoable"
            rows = _rows(dialog)
            assert rows[0] == ("3", "Add track 2", "Redoable")
            assert rows[1] == ("2", "Add track 1", "Applied")
        finally:
            dialog.deleteLater()
    finally:
        _dispose_window(window, qt_application)


def test_the_history_surface_is_read_only(qt_application, tmp_path) -> None:
    from movix.ui.qt._workspace_history import _HistoryDialog

    window, session = _open(tmp_path)
    try:
        _commit_tracks(session)
        before = session.observe()
        history = before.editing.history
        dialog = _HistoryDialog(history, window)
        try:
            dialog.show()
            qt_application.processEvents()
        finally:
            dialog.deleteLater()
        after = session.observe()
        assert after.editing.history.cursor == before.editing.history.cursor
        assert after.editing.history.entry_count == before.editing.history.entry_count
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is before.state.is_dirty
    finally:
        _dispose_window(window, qt_application)


def test_the_window_action_and_reference_point_at_the_surface(
    qt_application, tmp_path,
) -> None:
    window, _session = _open(tmp_path)
    try:
        action = window._history_action
        assert action.shortcut().toString() == "Ctrl+Shift+H"
        assert action.isEnabled()
        assert action in window._window_chrome.edit_menu.actions()
        rows = [
            row
            for row in window.shortcut_reference_rows()
            if row.name == "History"
        ]
        assert [row.keys for row in rows] == [("Ctrl+Shift+H",)]
        assert rows[0].group == "edit"
    finally:
        _dispose_window(window, qt_application)
