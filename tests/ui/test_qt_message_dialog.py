"""Exercise shared dialog decisions through real Qt input."""

from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QScrollArea

from movix.ui.qt._message_dialog import _DialogAction, _MessageDialog
from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner
from tests.ui.support.semantic import QtSemanticDriver


@pytest.mark.parametrize("action", ["save", "discard", "cancel", "escape"])
def test_three_way_choice_returns_only_explicit_action(
    qt_application: Any, action: str,
) -> None:
    dialog = _MessageDialog(
        None, title="Close project", message="Keep or discard changes?",
        actions=(
            _DialogAction("save", "Save", primary=True),
            _DialogAction("discard", "Discard"),
            _DialogAction("cancel", "Cancel", accept=False),
        ),
        default="save",
    )
    driver = QtSemanticDriver(dialog, application=qt_application)
    try:
        dialog.show()
        driver.process_events()
        assert driver.layout_violations() == ()
        save = dialog.findChild(QPushButton, "movix-message-dialog-save")
        assert save.hasFocus()
        if action == "escape":
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
        else:
            QTest.mouseClick(
                dialog.findChild(
                    QPushButton, f"movix-message-dialog-{action}"
                ),
                Qt.MouseButton.LeftButton,
            )
        assert dialog.selected_key == (None if action == "escape" else action)
        assert not dialog.isVisible()
    finally:
        dialog.close()


def test_long_plain_text_scrolls_without_hiding_actions(
    qt_application: Any,
) -> None:
    theme = _QtSemanticThemeOwner(application=qt_application)
    message = "<untrusted project>\n" + "Long error details.\n" * 150
    dialog = _MessageDialog(
        None, title="Details", message=message,
        actions=(_DialogAction("ok", "OK", primary=True),), default="ok",
    )
    driver = QtSemanticDriver(dialog, application=qt_application)
    try:
        dialog.show()
        driver.process_events()
        assert driver.layout_violations() == ()
        body = dialog.findChild(QLabel, "movix-message-dialog-message")
        assert body.text() == message
        assert body.textFormat() == Qt.TextFormat.PlainText
        scroll = dialog.findChild(QScrollArea, "movix-message-dialog-body")
        bar = scroll.verticalScrollBar()
        assert bar.maximum() > 0
        assert scroll.horizontalScrollBar().maximum() == 0
        QTest.keyClick(bar, Qt.Key.Key_End)
        driver.process_events()
        assert bar.value() == bar.maximum()
        ok = dialog.findChild(QPushButton, "movix-message-dialog-ok")
        assert dialog.rect().contains(ok.mapTo(dialog, ok.rect().center()))
        QTest.keyClick(dialog, Qt.Key.Key_Return)
        assert dialog.selected_key == "ok"
    finally:
        dialog.close()
        theme._restore_application_visuals()


@pytest.mark.parametrize("kind", ["project", "export", "changed_export"])
@pytest.mark.parametrize("action", ["replace", "enter", "escape"])
def test_workspace_overwrite_uses_shared_safe_choice(
    qt_application: Any, tmp_path: Path, kind: str, action: str,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.show()
    QtSemanticDriver(window, application=qt_application).process_events()
    path = tmp_path / "exact-target.movix"
    seen: list[str] = []
    failures: list[str] = []

    def drive(attempt: int = 0) -> None:
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, _MessageDialog):
            if attempt < 100:
                QTimer.singleShot(0, lambda: drive(attempt + 1))
            else:
                failures.append("Shared overwrite dialog did not open")
                if dialog is not None:
                    dialog.close()
            return
        cancel = dialog.findChild(QPushButton, "movix-message-dialog-cancel")
        if not cancel.hasFocus() and attempt < 100:
            QTimer.singleShot(0, lambda: drive(attempt + 1))
            return
        seen.append(dialog.findChild(
            QLabel, "movix-message-dialog-message"
        ).text())
        if not cancel.isDefault() or not cancel.hasFocus():
            failures.append("Overwrite must default to Cancel")
        if action == "replace":
            QTest.mouseClick(
                dialog.findChild(QPushButton, "movix-message-dialog-replace"),
                Qt.MouseButton.LeftButton,
            )
        else:
            QTest.keyClick(
                dialog, Qt.Key.Key_Return if action == "enter"
                else Qt.Key.Key_Escape,
            )

    try:
        QTimer.singleShot(0, drive)
        if kind == "project":
            confirmed = window._confirm_exact_overwrite(path)
        else:
            confirmed = window._confirm_exact_export_overwrite(
                path, changed=kind == "changed_export",
            )
        assert failures == []
        assert len(seen) == 1
        assert str(path) in seen[0]
        if kind == "changed_export":
            assert "target changed" in seen[0]
        assert confirmed is (action == "replace")
    finally:
        window.close()
