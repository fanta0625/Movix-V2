"""Media card context menu and monitor zoom gestures.

Both gestures live in the panel that owns the pixels: the card asks for the one
menu the panel builds from its own toolbar buttons, and the canvas asks for one
monitor zoom step that the Inspector's own field then projects.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.ui.test_qt_media_panel_grid import _content, _view
from tests.ui.test_qt_workspace_window import (
    _dispose_window,
    _new_named_project,
    _settle_layout,
)


def _open(tmp_path: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_600, 1_000)
    _new_named_project(window, tmp_path / "card-menu.movix", "Card menu")
    window.show()
    _settle_layout(window)
    return window


def test_a_card_right_click_reaches_the_panel(qt_application, tmp_path: Path) -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QContextMenuEvent

    host, view = _view([_content("asset-a")], width=520)
    seen: list[tuple[str, object]] = []
    view.card_context_menu_requested.connect(
        lambda asset_id, position: seen.append((asset_id, position))
    )
    try:
        card = view._cards["asset-a"] if hasattr(view, "_cards") else None
        assert card is not None, "the view exposed no card to right-click"
        event = QContextMenuEvent(
            QContextMenuEvent.Reason.Mouse,
            QPoint(5, 5),
            card.mapToGlobal(QPoint(5, 5)),
        )
        card.contextMenuEvent(event)
        qt_application.processEvents()
        assert [asset_id for asset_id, _position in seen] == ["asset-a"]
    finally:
        host.deleteLater()
        qt_application.processEvents()


def test_the_card_menu_offers_the_toolbar_entries(
    qt_application, tmp_path: Path,
) -> None:
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QMenu

    window = _open(tmp_path)
    try:
        panel = window._current_runtime().media_panel_runtime.panel
        panel._open_card_context_menu("asset-a", QPoint(10, 10))
        qt_application.processEvents()
        menu = panel.findChild(QMenu, "movix-media-card-context-menu")
        assert menu is not None
        names = [
            action.objectName()
            for action in menu.actions()
            if not action.isSeparator()
        ]
        assert names == [
            "movix-media-panel-add-menu-entry",
            "movix-media-panel-relink-menu-entry",
            "movix-media-panel-replace-menu-entry",
            "movix-media-panel-reselect-streams-menu-entry",
            "movix-media-panel-recheck-menu-entry",
            "movix-media-panel-remove-menu-entry",
        ]
        # No card is selected in this empty project, so every entry is the same
        # disabled state the toolbar shows.
        assert all(not action.isEnabled() for action in menu.actions())
    finally:
        _dispose_window(window, qt_application)


def test_ctrl_wheel_and_ctrl_0_drive_the_monitor_zoom(
    qt_application, tmp_path: Path,
) -> None:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtTest import QTest

    window = _open(tmp_path)
    try:
        panel = window._current_runtime().preview_panel
        canvas = panel._preview_label
        spin = panel._compositing_panel._zoom_spin
        assert canvas.monitor_zoom() == pytest.approx(1.0)
        for _step in range(2):
            event = QWheelEvent(
                QPointF(40, 40),
                QPointF(40, 40),
                QPoint(0, 0),
                QPoint(0, 120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.ControlModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            qt_application.sendEvent(canvas, event)
        qt_application.processEvents()
        zoomed = canvas.monitor_zoom()
        assert zoomed > 1.0
        # The Inspector field is the one projection of the same value.
        assert spin.value() == pytest.approx(zoomed)

        panel.setFocus(Qt.FocusReason.OtherFocusReason)
        qt_application.processEvents()
        QTest.keyClick(panel, Qt.Key.Key_0, Qt.KeyboardModifier.ControlModifier)
        qt_application.processEvents()
        assert canvas.monitor_zoom() == pytest.approx(1.0)
        assert spin.value() == pytest.approx(1.0)
    finally:
        _dispose_window(window, qt_application)


def test_a_plain_wheel_over_the_canvas_does_not_zoom(
    qt_application, tmp_path: Path,
) -> None:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    window = _open(tmp_path)
    try:
        panel = window._current_runtime().preview_panel
        canvas = panel._preview_label
        event = QWheelEvent(
            QPointF(40, 40),
            QPointF(40, 40),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        qt_application.sendEvent(canvas, event)
        qt_application.processEvents()
        assert canvas.monitor_zoom() == pytest.approx(1.0)
    finally:
        _dispose_window(window, qt_application)
