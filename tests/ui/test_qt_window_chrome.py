from __future__ import annotations

import importlib.util
from fractions import Fraction
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _dispose(window) -> None:
    app = _app()
    if window._exit_driver.active:
        raise AssertionError("test window must not leave Exit active")
    if window._lifecycle_driver.active:
        raise AssertionError("test window must not leave lifecycle active")
    app.removeEventFilter(window._interaction_observer)
    window._interaction_observer._delivery_pending = False
    window._interaction_observer._successor_requested = False
    window.hide()
    app.processEvents()
    window.deleteLater()
    app.processEvents()


def _show(window) -> None:
    window.show()
    _app().processEvents()


def _watched_at_window_position(window, window_position):
    watched = window.childAt(window_position) or window
    local_position = watched.mapFrom(window, window_position)
    if not watched.rect().contains(local_position):
        raise AssertionError("watched widget must contain the mapped test position")
    return watched, watched.mapToGlobal(local_position)


def test_native_configuration_applies_style_before_current_dwm_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QEvent
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    calls: list[tuple[str, int, int | None]] = []

    class _RecordingStyleAdapter:
        def apply(self, hwnd: int) -> bool:
            calls.append(("style", hwnd, None))
            return True

    class _RecordingDwmAdapter:
        def apply(self, hwnd: int, preference: int) -> bool:
            calls.append(("dwm", hwnd, preference))
            return True

    current_hwnd = [101]
    chrome = window._window_chrome
    try:
        _show(window)
        chrome._window_style_adapter = _RecordingStyleAdapter()
        chrome._dwm_corner_adapter = _RecordingDwmAdapter()
        monkeypatch.setattr(chrome, "_native_hwnd", lambda: current_hwnd[0])
        chrome.eventFilter(window, QEvent(QEvent.Type.WinIdChange))
        assert calls == [("style", 101, None), ("dwm", 101, 2)]

        state = {"maximized": True, "fullscreen": False, "minimized": False}
        monkeypatch.setattr(window, "isMaximized", lambda: state["maximized"])
        monkeypatch.setattr(window, "isFullScreen", lambda: state["fullscreen"])
        monkeypatch.setattr(window, "isMinimized", lambda: state["minimized"])
        chrome.sync_window_state()
        state.update(maximized=False, fullscreen=True)
        chrome.sync_window_state()
        state.update(fullscreen=False, minimized=True)
        chrome.sync_window_state()
        state.update(minimized=False)
        chrome.sync_window_state()
        assert calls == [
            ("style", 101, None),
            ("dwm", 101, 2),
            ("style", 101, None),
            ("dwm", 101, 1),
            ("style", 101, None),
            ("dwm", 101, 1),
            ("style", 101, None),
            ("style", 101, None),
            ("dwm", 101, 2),
        ]

        current_hwnd[0] = 202
        chrome.eventFilter(window, QEvent(QEvent.Type.WinIdChange))
        assert calls[-2:] == [("style", 202, None), ("dwm", 202, 2)]
    finally:
        _dispose(window)


def test_win_id_change_recursion_is_suppressed_during_native_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QEvent
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    chrome = window._window_chrome
    calls: list[str] = []

    class _RecursiveStyleAdapter:
        def apply(self, hwnd: int) -> bool:
            calls.append(f"style:{hwnd}")
            chrome.eventFilter(window, QEvent(QEvent.Type.WinIdChange))
            return True

    class _RecordingDwmAdapter:
        def apply(self, hwnd: int, preference: int) -> bool:
            calls.append(f"dwm:{hwnd}:{preference}")
            return True

    chrome._window_style_adapter = _RecursiveStyleAdapter()
    chrome._dwm_corner_adapter = _RecordingDwmAdapter()
    monkeypatch.setattr(chrome, "_native_hwnd", lambda: 101)
    try:
        assert chrome.eventFilter(window, QEvent(QEvent.Type.WinIdChange)) is False
        assert calls == ["style:101", "dwm:101:2"]
    finally:
        _dispose(window)


@pytest.mark.parametrize("failing_adapter", ["style", "dwm"])
def test_native_adapter_exception_does_not_break_window_interactions(
    monkeypatch: pytest.MonkeyPatch,
    failing_adapter: str,
) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QWindow
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    resize_calls: list[Qt.Edge] = []
    close_calls: list[bool] = []

    class _RaisingAdapter:
        def apply(self, hwnd: int, *_args: int) -> bool:
            raise RuntimeError(f"native failure for {hwnd}")

    class _SuccessfulAdapter:
        def apply(self, _hwnd: int, *_args: int) -> bool:
            return True

    chrome = window._window_chrome
    chrome._window_style_adapter = (
        _RaisingAdapter() if failing_adapter == "style" else _SuccessfulAdapter()
    )
    chrome._dwm_corner_adapter = (
        _RaisingAdapter() if failing_adapter == "dwm" else _SuccessfulAdapter()
    )
    monkeypatch.setattr(
        QWindow,
        "startSystemResize",
        lambda _handle, edges: resize_calls.append(edges) or True,
    )
    monkeypatch.setattr(window, "close", lambda: close_calls.append(True))
    try:
        _show(window)
        window.showNormal()
        assert (
            chrome.eventFilter(
                window,
                QEvent(QEvent.Type.WinIdChange),
            )
            is False
        )
        _app().processEvents()
        assert window.isVisible()
        assert chrome.titlebar.product_menu.actions()
        assert chrome._start_system_resize(Qt.Edge.LeftEdge) is True
        chrome.titlebar.close_button.click()
        assert resize_calls == [Qt.Edge.LeftEdge]
        assert close_calls == [True]
    finally:
        _dispose(window)


def test_frame_is_private_frameless_and_uses_compact_product_menu_chrome() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMainWindow, QMenuBar, QToolBar
    from movix.ui.qt import WorkspaceWindow
    import movix.ui.qt as qt

    window = WorkspaceWindow()
    try:
        assert window.windowFlags() & Qt.WindowType.FramelessWindowHint
        assert window.findChildren(QMainWindow) == []
        assert "_WindowChrome" not in qt.__all__
        assert window._window_chrome.titlebar.height() == 40
        assert window._window_chrome.titlebar.brand.text() == "Movix"
        brand_mark = window._window_chrome.titlebar._brand_mark
        assert brand_mark.objectName() == "movix-window-brand-mark"
        assert brand_mark.size().width() == 16
        assert brand_mark.size().height() == 16
        assert brand_mark.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert window._window_chrome.titlebar.brand.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert window._window_chrome.titlebar.product_menu_button.text() == "☰"
        assert window._window_chrome.titlebar.product_menu_button.menu() is (
            window._window_chrome.product_menu
        )
        assert window.tab_widget.objectName() == "movix-project-tabs"
        assert window.tab_widget.tabBar().objectName() == (
            "movix-project-tab-bar"
        )
        assert window.statusBar().objectName() == "movix-status-bar"
        assert window.statusBar().currentMessage() == ""
        assert window.findChildren(QMenuBar) == []
        assert window.findChildren(QToolBar, "movix-main-toolbar") == []
        assert window._window_chrome.product_menu is not (
            window._window_chrome.titlebar.system_window_menu
        )
        assert window._window_chrome.product_menu.actions()
    finally:
        _dispose(window)


def test_titlebar_controls_have_standard_accessibility_and_close_calls_window_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import Qt
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    close_calls: list[bool] = []
    monkeypatch.setattr(window, "close", lambda: close_calls.append(True))
    try:
        chrome = window._window_chrome.titlebar
        for button, name in (
            (chrome.product_menu_button, "Menu"),
            (chrome.minimize_button, "Minimize window"),
            (chrome.maximize_button, "Maximize window"),
            (chrome.close_button, "Close window"),
        ):
            assert button.accessibleName() == name
            assert button.toolTip() == name
            assert button.focusPolicy() == Qt.FocusPolicy.StrongFocus
            assert button.isEnabled()
        chrome.close_button.click()
        assert close_calls == [True]
    finally:
        _dispose(window)


def test_product_menu_tree_reuses_the_existing_action_objects() -> None:
    from movix.app import CommandId
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        chrome = window._window_chrome
        assert [action.text() for action in chrome.file_menu.actions()] == [
            window._actions[key].text()
            for key in (
                "new",
                "open",
                "import_media",
                "save",
                "save_as",
                "export",
                "close",
                "exit",
            )
        ]
        assert [action.text() for action in chrome.edit_menu.actions()] == [
            window._actions[key].text()
            for key in (
                "undo",
                "redo",
                "copy",
                "paste",
                "duplicate",
                "delete",
                "split",
                "detach",
                "mute_audio",
                "add_video_track",
                "add_audio_track",
            )
        ]
        for menu, keys in (
            (
                chrome.file_menu,
                (
                    "new",
                    "open",
                    "import_media",
                    "save",
                    "save_as",
                    "export",
                    "close",
                    "exit",
                ),
            ),
            (
                chrome.edit_menu,
                ("undo", "redo", "copy", "paste", "duplicate", "delete"),
            ),
        ):
            for action, key in zip(menu.actions(), keys):
                assert action is window._actions[key]
                assert action.property("movixCommandId") == (
                    window._action_commands[key].value
                )
        assert window._actions["export"].property("movixCommandId") == (
            CommandId.EXPORT_OPEN_PANEL.value
        )
        assert all(
            action not in chrome.product_menu.actions()
            for key, action in window._actions.items()
            if key not in ("recovery", "diagnostics")
        )
        assert window._actions["recovery"] in chrome.product_menu.actions()
        assert window._actions["recovery"].text() == "Recover Unsaved Work…"
        assert window._actions["diagnostics"] in chrome.product_menu.actions()
        assert window._actions["diagnostics"].text() == "Diagnostics…"
        assert not any(
            action.text() in {"Minimize window", "Maximize window", "Restore window", "Close window"}
            for action in chrome.product_menu.actions()
        )
    finally:
        _dispose(window)


def test_title_projection_uses_fresh_current_workspace_tab(tmp_path: Path) -> None:
    from movix.app import NewWorkspaceProjectRequest
    from movix.core import FrameRate, ProgramCanvas, ProgramSettings
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        result = window.workspace.new_project(
            NewWorkspaceProjectRequest(
                "Fresh Title",
                "Program",
                "Timeline",
                (tmp_path / "fresh-title.movix").resolve(),
                False,
                ProgramSettings(
                    FrameRate(25, 1),
                    ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
                ),
                window.workspace.observe().workspace_revision,
            )
        )
        assert result.status.value == "committed"
        window._accept_lifecycle(result)
        state = window.workspace.observe()
        current = next(tab for tab in state.tabs if tab.tab_id == state.current_tab_id)
        assert window.windowTitle() == f"Movix - {current.display_name}"
        assert window._window_chrome.titlebar.project_title.text() == window.windowTitle()

        session = window.workspace.get_project_session(
            tab_id=current.tab_id,
            session_id=current.session_id,
        )
        observation = session.observe()
        from movix.editing import (
            ProjectEditRequest,
            ProjectEditStatus,
        )
        from movix.editing.project_edits import ReplaceProgramSettingsEdit
        edit = session.editing.execute(
            ProjectEditRequest(
                expected=observation.editing.version,
                operations=(
                    ReplaceProgramSettingsEdit(
                        ProgramSettings(
                            FrameRate(25, 1),
                            ProgramCanvas(1_280, 720, Fraction(1, 1)),
                        )
                    ),
                ),
                name="Window Chrome dirty projection",
            )
        )
        assert edit.status is ProjectEditStatus.COMMITTED
        window._sync_from_workspace()
        assert window.windowTitle().endswith(" *")
        assert window._window_chrome.titlebar.project_title.property("movixDirty") is True

        window.tab_widget.setTabText(0, "stale widget label")
        window._sync_from_workspace()
        assert window.windowTitle() == f"Movix - {current.display_name} *"
        assert window.tab_widget.tabText(0) == f"{current.display_name} *"
    finally:
        _dispose(window)


def test_maximize_restore_minimize_and_accessible_state_projection() -> None:
    from PySide6.QtCore import QCoreApplication
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        QCoreApplication.processEvents()
        assert window._window_chrome.titlebar.maximize_button.accessibleName() == (
            "Maximize window"
        )

        window._window_chrome.titlebar.maximize_button.click()
        QCoreApplication.processEvents()
        assert window.isMaximized()
        assert window._window_chrome.titlebar.maximize_button.accessibleName() == (
            "Restore window"
        )
        assert window._window_chrome.titlebar.property("movixWindowState") == "maximized"

        window._window_chrome.titlebar.maximize_button.click()
        QCoreApplication.processEvents()
        assert not window.isMaximized()
        assert window._window_chrome.titlebar.maximize_button.accessibleName() == (
            "Maximize window"
        )

        window._window_chrome.titlebar.minimize_button.click()
        QCoreApplication.processEvents()
        assert window.isMinimized()
        assert window._window_chrome.titlebar.property("movixWindowState") == "minimized"
        window.showNormal()
        QCoreApplication.processEvents()
    finally:
        _dispose(window)


def test_all_owned_maximize_restore_intents_use_one_native_dispatch_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QEvent, Qt
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    calls: list[tuple[str, int]] = []
    state = {"maximized": False, "fullscreen": False}

    class _RecordingAdapter:
        def maximize(self, hwnd: int) -> bool:
            calls.append(("maximize", hwnd))
            return True

        def restore(self, hwnd: int) -> bool:
            calls.append(("restore", hwnd))
            return True

    chrome = window._window_chrome
    chrome._window_state_adapter = _RecordingAdapter()
    monkeypatch.setattr(chrome, "_native_show_state_enabled", lambda: True)
    monkeypatch.setattr(chrome, "_native_hwnd", lambda: 101)
    monkeypatch.setattr(window, "isMaximized", lambda: state["maximized"])
    monkeypatch.setattr(window, "isFullScreen", lambda: state["fullscreen"])
    try:
        _show(window)
        titlebar = chrome.titlebar

        titlebar.maximize_button.click()
        state["maximized"] = True
        titlebar.sync_window_state()
        titlebar.maximize_button.click()

        state["maximized"] = False
        titlebar.sync_window_state()
        surface = titlebar.drag_surface
        position = surface.mapToGlobal(surface.rect().center())
        assert chrome.eventFilter(
            surface,
            _mouse_event(
                QEvent.Type.MouseButtonDblClick,
                position,
                Qt.MouseButton.LeftButton,
            ),
        ) is True
        state["maximized"] = True
        titlebar.sync_window_state()
        assert chrome.eventFilter(
            surface,
            _mouse_event(
                QEvent.Type.MouseButtonDblClick,
                position,
                Qt.MouseButton.LeftButton,
            ),
        ) is True

        state["maximized"] = False
        titlebar.sync_window_state()
        titlebar._maximize_action.trigger()
        state["maximized"] = True
        titlebar.sync_window_state()
        titlebar._restore_action.trigger()

        state.update(maximized=True, fullscreen=False)
        titlebar.sync_window_state()
        state.update(maximized=False, fullscreen=True)
        titlebar.sync_window_state()
        titlebar._restore_from_fullscreen()

        state.update(maximized=False, fullscreen=False)
        titlebar.sync_window_state()
        state["fullscreen"] = True
        titlebar.sync_window_state()
        titlebar._restore_from_fullscreen()

        assert calls == [
            ("maximize", 101),
            ("restore", 101),
            ("maximize", 101),
            ("restore", 101),
            ("maximize", 101),
            ("restore", 101),
            ("maximize", 101),
            ("restore", 101),
        ]
    finally:
        _dispose(window)


def test_native_dispatch_waits_for_qt_window_state_projection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    state = {"maximized": False, "fullscreen": False, "minimized": False}
    commands: list[str] = []
    corners: list[int] = []

    class _RecordingStateAdapter:
        def maximize(self, _hwnd: int) -> bool:
            commands.append("maximize")
            return True

        def restore(self, _hwnd: int) -> bool:
            commands.append("restore")
            return True

    class _RecordingCornerAdapter:
        def apply(self, _hwnd: int, preference: int) -> bool:
            corners.append(preference)
            return True

    chrome = window._window_chrome
    chrome._window_state_adapter = _RecordingStateAdapter()
    chrome._dwm_corner_adapter = _RecordingCornerAdapter()
    monkeypatch.setattr(chrome, "_native_show_state_enabled", lambda: True)
    monkeypatch.setattr(chrome, "_native_hwnd", lambda: 101)
    monkeypatch.setattr(window, "isMaximized", lambda: state["maximized"])
    monkeypatch.setattr(window, "isFullScreen", lambda: state["fullscreen"])
    monkeypatch.setattr(window, "isMinimized", lambda: state["minimized"])
    try:
        _show(window)
        chrome.sync_window_state()
        corners.clear()

        assert chrome._request_maximize() is True
        assert commands == ["maximize"]
        assert chrome.titlebar.maximize_button.accessibleName() == "Maximize window"

        state["maximized"] = True
        chrome.sync_window_state()
        assert chrome.titlebar.maximize_button.accessibleName() == "Restore window"
        assert chrome.titlebar.property("movixWindowState") == "maximized"
        assert corners == [1]
        assert not chrome._resize_edges_for_global_position(
            window.mapToGlobal(QPoint(0, window.height() // 2)),
            window,
        )

        assert chrome._request_restore() is True
        assert commands == ["maximize", "restore"]
        state["maximized"] = False
        chrome.sync_window_state()
        assert chrome.titlebar.maximize_button.accessibleName() == "Maximize window"
        assert chrome.titlebar.property("movixWindowState") == "normal"
        assert corners == [1, 2]
        assert chrome._resize_edges_for_global_position(
            window.mapToGlobal(QPoint(0, window.height() // 2)),
            window,
        ) == Qt.Edge.LeftEdge
    finally:
        _dispose(window)


def test_modal_and_fullscreen_block_native_caption_menu_and_double_click(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    dialog = QDialog(window)
    dialog.setModal(True)
    calls: list[str] = []

    class _RecordingAdapter:
        def maximize(self, _hwnd: int) -> bool:
            calls.append("maximize")
            return True

        def restore(self, _hwnd: int) -> bool:
            calls.append("restore")
            return True

    chrome = window._window_chrome
    chrome._window_state_adapter = _RecordingAdapter()
    monkeypatch.setattr(chrome, "_native_show_state_enabled", lambda: True)
    monkeypatch.setattr(chrome, "_native_hwnd", lambda: 101)
    try:
        _show(window)
        dialog.show()
        _app().processEvents()
        chrome.sync_window_state()
        surface = chrome.titlebar.drag_surface
        position = surface.mapToGlobal(surface.rect().center())
        chrome.titlebar.maximize_button.click()
        chrome.titlebar._maximize_action.trigger()
        chrome.titlebar._restore_action.trigger()
        assert chrome.eventFilter(
            surface,
            _mouse_event(
                QEvent.Type.MouseButtonDblClick,
                position,
                Qt.MouseButton.LeftButton,
            ),
        ) is True
        assert calls == []

        window.showFullScreen()
        chrome.sync_window_state()
        chrome.titlebar._restore_from_fullscreen()
        assert calls == []
        window.showNormal()
        dialog.close()
        dialog.deleteLater()
        _app().processEvents()

        window.showFullScreen()
        chrome.sync_window_state()
        chrome.titlebar.maximize_button.click()
        chrome.titlebar._maximize_action.trigger()
        chrome.titlebar._restore_action.trigger()
        assert chrome.eventFilter(
            surface,
            _mouse_event(
                QEvent.Type.MouseButtonDblClick,
                position,
                Qt.MouseButton.LeftButton,
            ),
        ) is True
        assert calls == []

        chrome.titlebar._restore_from_fullscreen()
        assert calls == ["restore"]
        window.showNormal()
    finally:
        if dialog.isVisible():
            dialog.close()
            dialog.deleteLater()
            _app().processEvents()
        _dispose(window)


def test_fullscreen_hides_chrome_and_escape_restores_previous_window_state() -> None:
    from PySide6.QtCore import QCoreApplication, Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        QCoreApplication.processEvents()
        revision = window.workspace.observe().workspace_revision
        window.showFullScreen()
        QCoreApplication.processEvents()
        assert window.isFullScreen()
        assert not window._window_chrome.isVisible()
        assert not window._window_chrome.titlebar.minimize_button.isEnabled()
        assert not window._window_chrome.titlebar.maximize_button.isEnabled()
        assert not window._window_chrome.titlebar.close_button.isEnabled()

        QTest.keyClick(window, Qt.Key.Key_Escape)
        QCoreApplication.processEvents()
        assert not window.isFullScreen()
        assert window._window_chrome.isVisible()
        assert not window.isMaximized()
        assert window.workspace.observe().workspace_revision == revision

        window.showMaximized()
        QCoreApplication.processEvents()
        window.showFullScreen()
        QCoreApplication.processEvents()
        assert window.isFullScreen()
        QTest.keyClick(window, Qt.Key.Key_Escape)
        QCoreApplication.processEvents()
        assert window.isMaximized()
        assert window.workspace.observe().workspace_revision == revision
    finally:
        _dispose(window)


def _mouse_event(event_type, global_position, button):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    return QMouseEvent(
        event_type,
        QPointF(global_position),
        QPointF(global_position),
        button,
        button,
        Qt.KeyboardModifier.NoModifier,
    )


def test_titlebar_export_button_and_save_status_project_real_state() -> None:
    from PySide6.QtCore import Qt
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        chrome = window._window_chrome
        titlebar = chrome.titlebar
        button = titlebar.export_button
        assert button.objectName() == "movix-window-export-button"
        assert button.text() == "Export"
        assert button.accessibleName() == "Export"
        assert button.toolButtonStyle() is Qt.ToolButtonStyle.ToolButtonTextOnly
        assert button.focusPolicy() is Qt.FocusPolicy.StrongFocus

        # The titlebar surface reuses the one export action; it does not
        # create a second command and mirrors its enabled/visible state.
        action = window._actions["export"]
        action.setEnabled(True)
        assert button.isEnabled() is True
        action.setEnabled(False)
        assert button.isEnabled() is False
        action.setVisible(False)
        assert button.isHidden() is True
        action.setVisible(True)
        assert button.isHidden() is False

        action.setEnabled(True)
        triggered: list[bool] = []
        action.triggered.disconnect()
        action.triggered.connect(
            lambda _checked=False: triggered.append(True)
        )
        button.click()
        assert triggered == [True]

        status = titlebar.save_status
        assert status.objectName() == "movix-window-save-status"
        assert status.isHidden() is True
        assert status.property("movixDirty") is False

        chrome.set_project_projection(
            "Movix - Rail",
            dirty=False,
            has_project=True,
        )
        assert status.isHidden() is False
        assert status.property("movixDirty") is False
        assert status.text() == "Saved"

        chrome.set_project_projection(
            "Movix - Rail *",
            dirty=True,
            has_project=True,
        )
        assert status.property("movixDirty") is True
        assert status.text() == "Unsaved changes"

        chrome.set_project_projection("Movix", dirty=False, has_project=False)
        assert status.isHidden() is True
    finally:
        _dispose(window)


def test_explicit_drag_surface_starts_system_move_once_and_controls_do_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QWindow
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        surface = window._window_chrome.titlebar.drag_surface
        assert surface.property("movixDragSurface") is True
        assert surface is not window._window_chrome.titlebar.project_title
        position = surface.mapToGlobal(surface.rect().center())
        before = window.workspace.observe()
        calls: list[QWindow] = []
        monkeypatch.setattr(
            QWindow,
            "startSystemMove",
            lambda handle: calls.append(handle) or True,
        )

        handled = window._window_chrome.eventFilter(
            surface,
            _mouse_event(QEvent.Type.MouseButtonPress, position, Qt.MouseButton.LeftButton),
        )
        assert handled is True
        assert len(calls) == 1

        for widget in (
            window._window_chrome.titlebar.menu_button,
            window._window_chrome.titlebar.maximize_button,
            window._window_chrome.titlebar.project_title,
        ):
            control_position = widget.mapToGlobal(widget.rect().center())
            window._window_chrome.eventFilter(
                widget,
                _mouse_event(
                    QEvent.Type.MouseButtonPress,
                    control_position,
                    Qt.MouseButton.LeftButton,
                ),
            )
        window._window_chrome.eventFilter(
            surface,
            _mouse_event(QEvent.Type.MouseButtonPress, position, Qt.MouseButton.RightButton),
        )
        assert len(calls) == 1
        assert window.workspace.observe() == before
    finally:
        _dispose(window)


def test_product_menu_tabs_and_text_input_are_not_resize_or_double_click_targets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QWindow
    from PySide6.QtWidgets import QLineEdit
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    line_edit = QLineEdit(window)
    line_edit.setGeometry(100, 100, 160, 24)
    line_edit.show()
    moves: list[bool] = []
    monkeypatch.setattr(QWindow, "startSystemMove", lambda _handle: moves.append(True) or True)
    try:
        _show(window)
        window.showNormal()
        chrome = window._window_chrome
        widgets = (
            window.tab_widget.tabBar(),
            line_edit,
            chrome.titlebar.product_menu_button,
            chrome.titlebar.maximize_button,
        )
        for widget in widgets:
            position = widget.mapToGlobal(widget.rect().center())
            assert (
                chrome._resize_edges_for_global_position(position, widget)
                == Qt.Edge(0)
            )
            assert chrome.eventFilter(
                widget,
                _mouse_event(
                    QEvent.Type.MouseButtonDblClick,
                    widget.mapToGlobal(widget.rect().center()),
                    Qt.MouseButton.LeftButton,
                ),
            ) is False
        assert moves == []
        assert not window.isMaximized()
    finally:
        _dispose(window)


def test_alt_space_opens_the_existing_private_menu_once_and_respects_guards(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDialog, QMenu
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    popups = []
    monkeypatch.setattr(
        QMenu,
        "popup",
        lambda menu, position: popups.append((menu, position)),
    )
    try:
        _show(window)
        shortcut = window._window_chrome.titlebar._window_menu_shortcut
        menu = window._window_chrome.titlebar.window_menu
        assert shortcut.key() == QKeySequence("Alt+Space")
        assert shortcut.context() is Qt.ShortcutContext.WindowShortcut

        QTest.keyClick(
            window,
            Qt.Key.Key_Space,
            Qt.KeyboardModifier.AltModifier,
        )
        _app().processEvents()
        assert len(popups) == 1
        assert popups[0][0] is menu

        dialog = QDialog(window)
        dialog.setModal(True)
        dialog.show()
        _app().processEvents()
        shortcut.activated.emit()
        assert len(popups) == 1
        dialog.close()
        dialog.deleteLater()
        _app().processEvents()

        window.showFullScreen()
        window._window_chrome.sync_window_state()
        shortcut.activated.emit()
        assert len(popups) == 1
        window.showNormal()
        window._window_chrome.sync_window_state()
    finally:
        _dispose(window)


def test_product_menu_alt_m_button_esc_and_system_menu_restore_focus() -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    focus_target = QLineEdit(window)
    focus_target.setGeometry(100, 100, 160, 24)
    focus_target.show()
    try:
        _show(window)
        window.showNormal()
        focus_target.setFocus()
        _app().processEvents()
        titlebar = window._window_chrome.titlebar

        shortcut = titlebar._product_menu_shortcut
        assert shortcut.key() == QKeySequence("Alt+M")
        assert shortcut.context() is Qt.ShortcutContext.WindowShortcut
        QTest.keyClick(
            window,
            Qt.Key.Key_M,
            Qt.KeyboardModifier.AltModifier,
        )
        _app().processEvents()
        assert titlebar.product_menu.isVisible()
        assert not titlebar.system_window_menu.isVisible()
        QTest.keyClick(titlebar.product_menu, Qt.Key.Key_Escape)
        _app().processEvents()
        assert not titlebar.product_menu.isVisible()
        assert _app().focusWidget() is focus_target

        titlebar.product_menu_button.click()
        _app().processEvents()
        assert titlebar.product_menu.isVisible()
        titlebar.product_menu.hide()
        _app().processEvents()
        assert _app().focusWidget() is focus_target

        focus_target.setFocus()
        _app().processEvents()
        titlebar._show_system_window_menu()
        _app().processEvents()
        assert titlebar.system_window_menu.isVisible()
        assert not titlebar.product_menu.isVisible()
        titlebar.system_window_menu.hide()
        _app().processEvents()
        assert _app().focusWidget() is focus_target
    finally:
        _dispose(window)


def test_both_menus_are_guarded_during_modal_and_fullscreen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtWidgets import QDialog, QMenu
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    popups = []
    monkeypatch.setattr(
        QMenu,
        "popup",
        lambda menu, position: popups.append((menu, position)),
    )
    dialog = QDialog(window)
    dialog.setModal(True)
    try:
        _show(window)
        titlebar = window._window_chrome.titlebar
        dialog.show()
        _app().processEvents()
        titlebar.product_menu_button.click()
        titlebar._show_product_menu()
        titlebar._show_system_window_menu()
        assert chrome_right_click_is_blocked(window)
        assert popups == []

        dialog.close()
        dialog.deleteLater()
        _app().processEvents()
        window.showFullScreen()
        window._window_chrome.sync_window_state()
        titlebar._show_product_menu()
        titlebar._show_system_window_menu()
        assert popups == []
        window.showNormal()
        window._window_chrome.sync_window_state()
    finally:
        if dialog.isVisible():
            dialog.close()
        dialog.deleteLater()
        _app().processEvents()
        _dispose(window)


def chrome_right_click_is_blocked(window) -> bool:
    from PySide6.QtCore import QEvent, Qt

    titlebar = window._window_chrome.titlebar
    position = titlebar.mapToGlobal(titlebar.rect().center())
    return window._window_chrome.eventFilter(
        titlebar,
        _mouse_event(
            QEvent.Type.MouseButtonPress,
            position,
            Qt.MouseButton.RightButton,
        ),
    ) is True


def test_noninteractive_titlebar_right_click_opens_same_menu_without_system_move(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QPoint, QEvent, Qt
    from PySide6.QtGui import QWindow
    from PySide6.QtWidgets import QLineEdit, QMenu
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    popups = []
    moves: list[bool] = []
    resizes: list[Qt.Edge] = []
    monkeypatch.setattr(
        QMenu,
        "popup",
        lambda menu, position: popups.append((menu, position)),
    )
    monkeypatch.setattr(QWindow, "startSystemMove", lambda _handle: moves.append(True) or True)
    monkeypatch.setattr(
        QWindow,
        "startSystemResize",
        lambda _handle, edges: resizes.append(edges) or True,
    )
    line_edit = QLineEdit(window)
    line_edit.setGeometry(100, 100, 160, 24)
    line_edit.show()
    try:
        _show(window)
        window.showNormal()
        chrome = window._window_chrome
        menu = chrome.titlebar.window_menu
        targets = (
            chrome.titlebar,
            chrome.titlebar.brand,
            chrome.titlebar.drag_surface,
            chrome.titlebar.project_title,
        )
        for target in targets:
            position = target.mapToGlobal(target.rect().center())
            assert chrome.eventFilter(
                target,
                _mouse_event(
                    QEvent.Type.MouseButtonPress,
                    position,
                    Qt.MouseButton.RightButton,
                ),
            ) is True
        assert len(popups) == len(targets)
        assert all(item[0] is menu for item in popups)
        assert moves == []
        assert resizes == []

        excluded = (
            chrome.titlebar.product_menu_button,
            chrome.titlebar.maximize_button,
            window.tab_widget.tabBar(),
            line_edit,
        )
        for target in excluded:
            position = target.mapToGlobal(target.rect().center())
            assert chrome.eventFilter(
                target,
                _mouse_event(
                    QEvent.Type.MouseButtonPress,
                    position,
                    Qt.MouseButton.RightButton,
                ),
            ) is False
        assert len(popups) == len(targets)
        assert moves == []
        assert resizes == []

        # A right click on the resize boundary is consumed by neither
        # resize nor the titlebar menu path.
        brand = chrome.titlebar.brand
        boundary = brand.mapToGlobal(QPoint(0, brand.height() // 2))
        assert chrome.eventFilter(
            brand,
            _mouse_event(
                QEvent.Type.MouseButtonPress,
                boundary,
                Qt.MouseButton.RightButton,
            ),
        ) is False
        assert len(popups) == len(targets)
        assert moves == []
        assert resizes == []
    finally:
        _dispose(window)


def test_active_inactive_state_is_private_projection_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        chrome = window._window_chrome
        revision = window.workspace.observe().workspace_revision
        for active in (True, False, True):
            monkeypatch.setattr(window, "isActiveWindow", lambda active=active: active)
            chrome.sync_window_state()
            assert chrome.property("movixWindowActive") is active
            assert chrome.titlebar.property("movixWindowActive") is active
            assert chrome.titlebar.window_menu.property("movixWindowActive") is active
            assert window.workspace.observe().workspace_revision == revision
        assert chrome.styleSheet() == ""
    finally:
        _dispose(window)


def test_resize_hit_test_uses_real_brand_and_project_title_targets(monkeypatch) -> None:
    from PySide6.QtCore import QPoint, QEvent, Qt
    from PySide6.QtGui import QWindow
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        chrome = window._window_chrome
        titlebar = chrome.titlebar
        brand = titlebar.brand
        project_title = titlebar.project_title

        assert chrome._RESIZE_HIT_ZONE == 8
        assert brand.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert project_title.focusPolicy() == Qt.FocusPolicy.NoFocus

        cases = (
            (
                brand,
                QPoint(0, 0),
                Qt.Edge.TopEdge | Qt.Edge.LeftEdge,
                Qt.CursorShape.SizeFDiagCursor,
            ),
            (
                brand,
                QPoint(7, 7),
                Qt.Edge.TopEdge | Qt.Edge.LeftEdge,
                Qt.CursorShape.SizeFDiagCursor,
            ),
            (
                brand,
                QPoint(0, brand.height() // 2),
                Qt.Edge.LeftEdge,
                Qt.CursorShape.SizeHorCursor,
            ),
            (
                brand,
                QPoint(brand.width() // 2, 0),
                Qt.Edge.TopEdge,
                Qt.CursorShape.SizeVerCursor,
            ),
            (
                project_title,
                QPoint(project_title.width() // 2, 0),
                Qt.Edge.TopEdge,
                Qt.CursorShape.SizeVerCursor,
            ),
        )

        calls: list[Qt.Edge] = []
        moves: list[bool] = []
        monkeypatch.setattr(
            QWindow,
            "startSystemResize",
            lambda handle, edges: calls.append(edges) or True,
        )
        monkeypatch.setattr(
            QWindow,
            "startSystemMove",
            lambda handle: moves.append(True) or True,
        )

        for widget, local_position, expected_edges, expected_cursor in cases:
            global_position = widget.mapToGlobal(local_position)
            assert chrome._resize_edges_for_global_position(
                global_position, widget
            ) == expected_edges
            chrome._project_resize_cursor(widget, global_position)
            assert window.cursor().shape() == expected_cursor
            assert chrome.eventFilter(
                widget,
                _mouse_event(
                    QEvent.Type.MouseButtonPress,
                    global_position,
                    Qt.MouseButton.LeftButton,
                ),
            ) is True

        internal_position = brand.mapToGlobal(
            QPoint(brand.width() // 2, brand.height() // 2)
        )
        chrome._project_resize_cursor(brand, internal_position)
        assert window.cursor().shape() == Qt.CursorShape.ArrowCursor
        assert chrome._resize_edges_for_global_position(
            internal_position, brand
        ) == Qt.Edge(0)
        assert chrome.eventFilter(
            brand,
            _mouse_event(
                QEvent.Type.MouseButtonPress,
                internal_position,
                Qt.MouseButton.LeftButton,
            ),
        ) is False

        assert calls == [case[2] for case in cases]
        assert moves == []
    finally:
        _dispose(window)


def test_caption_and_product_menu_outer_perimeter_precedes_button_interaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QPoint, QEvent, Qt
    from PySide6.QtGui import QWindow
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        chrome = window._window_chrome
        titlebar = chrome.titlebar
        cases = (
            (
                titlebar.minimize_button,
                QPoint(titlebar.minimize_button.width() // 2, 7),
                Qt.Edge.TopEdge,
                Qt.CursorShape.SizeVerCursor,
            ),
            (
                titlebar.maximize_button,
                QPoint(titlebar.maximize_button.width() // 2, 7),
                Qt.Edge.TopEdge,
                Qt.CursorShape.SizeVerCursor,
            ),
            (
                titlebar.close_button,
                QPoint(titlebar.close_button.width() // 2, 7),
                Qt.Edge.TopEdge,
                Qt.CursorShape.SizeVerCursor,
            ),
            (
                titlebar.close_button,
                QPoint(
                    titlebar.close_button.width() - 8,
                    titlebar.close_button.height() // 2,
                ),
                Qt.Edge.RightEdge,
                Qt.CursorShape.SizeHorCursor,
            ),
            (
                titlebar.close_button,
                QPoint(titlebar.close_button.width() - 8, 7),
                Qt.Edge.TopEdge | Qt.Edge.RightEdge,
                Qt.CursorShape.SizeBDiagCursor,
            ),
            (
                titlebar.product_menu_button,
                QPoint(titlebar.product_menu_button.width() // 2, 7),
                Qt.Edge.TopEdge,
                Qt.CursorShape.SizeVerCursor,
            ),
        )
        resize_calls: list[Qt.Edge] = []
        move_calls: list[bool] = []
        clicked: list[str] = []
        for name, button in (
            ("minimize", titlebar.minimize_button),
            ("maximize", titlebar.maximize_button),
            ("close", titlebar.close_button),
            ("menu", titlebar.product_menu_button),
        ):
            button.clicked.connect(lambda _checked=False, name=name: clicked.append(name))
        monkeypatch.setattr(
            QWindow,
            "startSystemResize",
            lambda _handle, edges: resize_calls.append(edges) or True,
        )
        monkeypatch.setattr(
            QWindow,
            "startSystemMove",
            lambda _handle: move_calls.append(True) or True,
        )

        for button, local_position, expected_edges, expected_cursor in cases:
            global_position = button.mapToGlobal(local_position)
            assert chrome._resize_edges_for_global_position(
                global_position,
                button,
            ) == expected_edges
            chrome._project_resize_cursor(button, global_position)
            assert window.cursor().shape() == expected_cursor
            before = len(resize_calls)
            assert chrome.eventFilter(
                button,
                _mouse_event(
                    QEvent.Type.MouseButtonPress,
                    global_position,
                    Qt.MouseButton.LeftButton,
                ),
            ) is True
            assert resize_calls[before:] == [expected_edges]
            assert move_calls == []
            assert clicked == []
    finally:
        _dispose(window)


def test_caption_button_interiors_remain_clickable_without_resize_or_move(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QWindow
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    close_calls: list[bool] = []
    monkeypatch.setattr(window, "close", lambda: close_calls.append(True))
    resize_calls: list[Qt.Edge] = []
    move_calls: list[bool] = []
    monkeypatch.setattr(
        QWindow,
        "startSystemResize",
        lambda _handle, edges: resize_calls.append(edges) or True,
    )
    monkeypatch.setattr(
        QWindow,
        "startSystemMove",
        lambda _handle: move_calls.append(True) or True,
    )
    try:
        _show(window)
        window.showNormal()
        chrome = window._window_chrome
        titlebar = chrome.titlebar
        for button in (
            titlebar.minimize_button,
            titlebar.maximize_button,
            titlebar.close_button,
        ):
            global_position = button.mapToGlobal(button.rect().center())
            assert chrome._resize_edges_for_global_position(
                global_position,
                button,
            ) == Qt.Edge(0)
            assert chrome.eventFilter(
                button,
                _mouse_event(
                    QEvent.Type.MouseButtonPress,
                    global_position,
                    Qt.MouseButton.LeftButton,
                ),
            ) is False

        titlebar.maximize_button.click()
        assert window.isMaximized()
        titlebar.maximize_button.click()
        assert not window.isMaximized()
        titlebar.minimize_button.click()
        assert window.isMinimized()
        window.showNormal()
        titlebar.close_button.click()
        assert close_calls == [True]
        assert resize_calls == []
        assert move_calls == []
    finally:
        _dispose(window)


def test_resize_cursor_and_system_resize_are_disabled_for_maximized_and_fullscreen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QPoint, QEvent, Qt
    from PySide6.QtGui import QWindow
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        chrome = window._window_chrome
        close_button = chrome.titlebar.close_button
        edge = close_button.mapToGlobal(QPoint(close_button.width() - 8, 7))
        calls: list[Qt.Edge] = []
        monkeypatch.setattr(
            QWindow,
            "startSystemResize",
            lambda handle, edges: calls.append(edges) or True,
        )

        chrome._project_resize_cursor(close_button, edge)
        assert window.cursor().shape() == Qt.CursorShape.SizeBDiagCursor

        window.showMaximized()
        chrome.sync_window_state()
        edge = close_button.mapToGlobal(QPoint(close_button.width() - 8, 7))
        assert window.cursor().shape() == Qt.CursorShape.ArrowCursor
        assert chrome._resize_edges_for_global_position(
            edge,
            close_button,
        ) == Qt.Edge(0)
        chrome.eventFilter(
            close_button,
            _mouse_event(QEvent.Type.MouseButtonPress, edge, Qt.MouseButton.LeftButton),
        )
        assert calls == []

        window.showFullScreen()
        chrome.sync_window_state()
        edge = close_button.mapToGlobal(QPoint(close_button.width() - 8, 7))
        assert not chrome.isVisible()
        assert window.cursor().shape() == Qt.CursorShape.ArrowCursor
        assert chrome._resize_edges_for_global_position(
            edge,
            close_button,
        ) == Qt.Edge(0)
        assert chrome.eventFilter(
            close_button,
            _mouse_event(QEvent.Type.MouseButtonPress, edge, Qt.MouseButton.LeftButton),
        ) is False
        assert calls == []
        window.showNormal()
        chrome.sync_window_state()
        window.showMinimized()
        chrome.sync_window_state()
        edge = close_button.mapToGlobal(QPoint(close_button.width() - 8, 7))
        assert window.cursor().shape() == Qt.CursorShape.ArrowCursor
        chrome.eventFilter(
            close_button,
            _mouse_event(QEvent.Type.MouseButtonPress, edge, Qt.MouseButton.LeftButton),
        )
        assert calls == []
        window.showNormal()
        chrome.sync_window_state()
    finally:
        _dispose(window)


def test_system_move_resize_failure_does_not_change_geometry_or_use_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QPoint, QEvent, Qt
    from PySide6.QtGui import QWindow
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        chrome = window._window_chrome
        surface = chrome.titlebar.drag_surface
        surface_position = surface.mapToGlobal(surface.rect().center())
        brand = chrome.titlebar.brand
        edge_position = brand.mapToGlobal(QPoint(0, brand.height() // 2))
        geometry = window.geometry()
        geometry_calls: list[tuple[object, ...]] = []
        monkeypatch.setattr(QWindow, "startSystemMove", lambda _handle: False)
        monkeypatch.setattr(QWindow, "startSystemResize", lambda _handle, _edges: False)
        monkeypatch.setattr(
            window,
            "setGeometry",
            lambda *args: geometry_calls.append(args),
        )

        chrome.eventFilter(
            surface,
            _mouse_event(
                QEvent.Type.MouseButtonPress,
                surface_position,
                Qt.MouseButton.LeftButton,
            ),
        )
        chrome.eventFilter(
            brand,
            _mouse_event(
                QEvent.Type.MouseButtonPress,
                edge_position,
                Qt.MouseButton.LeftButton,
            ),
        )
        assert window.geometry() == geometry
        assert geometry_calls == []
    finally:
        _dispose(window)


def test_resize_cursor_maps_all_corners_without_dpi_conversion(monkeypatch) -> None:
    from PySide6.QtCore import QPoint, Qt
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        chrome = window._window_chrome
        points = (
            (0, 0, Qt.CursorShape.SizeFDiagCursor),
            (window.width() - 1, 0, Qt.CursorShape.SizeBDiagCursor),
            (0, window.height() - 1, Qt.CursorShape.SizeBDiagCursor),
            (window.width() - 1, window.height() - 1, Qt.CursorShape.SizeFDiagCursor),
        )
        for dpr in (1.0, 1.5, 2.0):
            monkeypatch.setattr(window, "devicePixelRatioF", lambda: dpr)
            for x, y, expected in points:
                watched, global_position = _watched_at_window_position(
                    window,
                    QPoint(x, y),
                )
                chrome._project_resize_cursor(
                    watched,
                    global_position,
                )
                assert window.cursor().shape() == expected

            # The zone remains eight logical pixels; no physical-pixel
            # conversion participates in hit-test.
            left_watched, left_position = _watched_at_window_position(
                window,
                QPoint(7, window.height() // 2),
            )
            inner_watched, inner_position = _watched_at_window_position(
                window,
                QPoint(8, window.height() // 2),
            )
            assert chrome._resize_edges_for_global_position(
                left_position,
                left_watched,
            ) == Qt.Edge.LeftEdge
            assert not chrome._resize_edges_for_global_position(
                inner_position,
                inner_watched,
            )
    finally:
        _dispose(window)


def test_screen_and_logical_resize_recompute_edges_without_physical_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        # The documented desktop minimum is 1200x720 logical px (Desktop UI
        # Foundation §4.4, 2026-10-22); this exercises the hit-test at exactly
        # that size from logical widget geometry.
        window.resize(1_200, 720)
        _app().processEvents()
        chrome = window._window_chrome
        assert window.minimumWidth() == 1_200
        assert window.minimumHeight() == 720
        assert window.width() == 1_200
        assert window.height() == 720
        right_watched, right_position = _watched_at_window_position(
            window,
            QPoint(window.width() - 1, window.height() // 2),
        )
        assert chrome._resize_edges_for_global_position(
            right_position,
            right_watched,
        ) == Qt.Edge.RightEdge

        # A screen/DPI notification only invalidates transient cursor state;
        # the next hit-test reads the current logical widget geometry.
        window.setCursor(Qt.CursorShape.SizeHorCursor)
        chrome._on_screen_changed(None)
        assert window.cursor().shape() == Qt.CursorShape.ArrowCursor
        monkeypatch.setattr(window, "devicePixelRatioF", lambda: 2.0)
        left_watched, left_position = _watched_at_window_position(
            window,
            QPoint(7, window.height() // 2),
        )
        inner_watched, inner_position = _watched_at_window_position(
            window,
            QPoint(8, window.height() // 2),
        )
        assert chrome._resize_edges_for_global_position(
            left_position,
            left_watched,
        ) == Qt.Edge.LeftEdge
        assert not chrome._resize_edges_for_global_position(
            inner_position,
            inner_watched,
        )
    finally:
        _dispose(window)


def test_double_click_drag_surface_only_toggles_window_state() -> None:
    from PySide6.QtCore import QEvent, Qt
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        _show(window)
        window.showNormal()
        surface = window._window_chrome.titlebar.drag_surface
        position = surface.mapToGlobal(surface.rect().center())
        event = _mouse_event(
            QEvent.Type.MouseButtonDblClick,
            position,
            Qt.MouseButton.LeftButton,
        )
        assert window._window_chrome.eventFilter(surface, event) is True
        assert window.isMaximized()
        assert window.workspace.observe().workspace_revision == 0

        event = _mouse_event(
            QEvent.Type.MouseButtonDblClick,
            position,
            Qt.MouseButton.LeftButton,
        )
        assert window._window_chrome.eventFilter(surface, event) is True
        assert not window.isMaximized()
        assert window.workspace.observe().workspace_revision == 0

        for widget in (
            window._window_chrome.titlebar.project_title,
            window._window_chrome.titlebar.maximize_button,
            window._window_chrome.titlebar.menu_button,
        ):
            event = _mouse_event(
                QEvent.Type.MouseButtonDblClick,
                widget.mapToGlobal(widget.rect().center()),
                Qt.MouseButton.LeftButton,
            )
            assert window._window_chrome.eventFilter(widget, event) is False
            assert not window.isMaximized()
        assert window.workspace.observe().workspace_revision == 0
    finally:
        _dispose(window)


def test_equivalent_window_menu_uses_window_callbacks_and_tracks_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QCoreApplication
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    close_calls: list[bool] = []
    monkeypatch.setattr(window, "close", lambda: close_calls.append(True))
    try:
        menu = window._window_chrome.titlebar.window_menu
        actions = {action.text(): action for action in menu.actions() if not action.isSeparator()}
        assert set(actions) == {
            "Minimize window",
            "Maximize window",
            "Restore window",
            "Close window",
        }

        actions["Maximize window"].trigger()
        QCoreApplication.processEvents()
        assert window.isMaximized()
        assert actions["Restore window"].isVisible()
        assert not actions["Maximize window"].isVisible()

        actions["Restore window"].trigger()
        QCoreApplication.processEvents()
        assert not window.isMaximized()
        actions["Minimize window"].trigger()
        QCoreApplication.processEvents()
        assert window.isMinimized()
        window.showNormal()
        QCoreApplication.processEvents()

        actions["Close window"].trigger()
        assert close_calls == [True]
    finally:
        _dispose(window)


def test_modal_window_blocks_move_resize_and_fullscreen_escape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtCore import QPoint, QEvent, Qt
    from PySide6.QtGui import QWindow
    from PySide6.QtWidgets import QDialog
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    dialog = QDialog(window)
    dialog.setModal(True)
    dialog.setWindowTitle("Test modal")
    moves: list[bool] = []
    resizes: list[Qt.Edge] = []
    monkeypatch.setattr(QWindow, "startSystemMove", lambda _handle: moves.append(True) or True)
    monkeypatch.setattr(
        QWindow,
        "startSystemResize",
        lambda _handle, edges: resizes.append(edges) or True,
    )
    try:
        _show(window)
        window.showNormal()
        dialog.show()
        _app().processEvents()
        chrome = window._window_chrome
        surface = chrome.titlebar.drag_surface
        surface_position = surface.mapToGlobal(surface.rect().center())
        close_button = chrome.titlebar.close_button
        edge_position = close_button.mapToGlobal(
            QPoint(close_button.width() - 8, 7)
        )

        assert _app().activeModalWidget() is dialog
        assert not chrome._window_can_interact()
        chrome._project_resize_cursor(close_button, edge_position)
        assert window.cursor().shape() == Qt.CursorShape.ArrowCursor
        window.showFullScreen()
        chrome.sync_window_state()
        chrome.titlebar._restore_from_fullscreen()
        assert window.isFullScreen()
        window.showNormal()
        chrome.sync_window_state()
        surface_position = surface.mapToGlobal(surface.rect().center())
        edge_position = close_button.mapToGlobal(
            QPoint(close_button.width() - 8, 7)
        )
        assert chrome.eventFilter(
            surface,
            _mouse_event(
                QEvent.Type.MouseButtonPress,
                surface_position,
                Qt.MouseButton.LeftButton,
            ),
        ) is True
        assert chrome.eventFilter(
            close_button,
            _mouse_event(
                QEvent.Type.MouseButtonPress,
                edge_position,
                Qt.MouseButton.LeftButton,
            ),
        ) is False
        assert moves == []
        assert resizes == []
    finally:
        dialog.close()
        dialog.deleteLater()
        _app().processEvents()
        _dispose(window)
