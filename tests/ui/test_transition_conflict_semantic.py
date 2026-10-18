"""Breaking edits ask for explicit transition deletion and stay atomic."""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.core import FrameRate, Time
from tests.ui.support import WorkspaceDriver
from tests.ui.test_transition_edit_semantic import (
    _open, _real_cut_project, _session, _write,
)


def _schedule_dialog(choice: str) -> dict[str, object]:
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton

    state: dict[str, object] = {"finished": False, "message": "", "title": ""}

    def drive() -> None:
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, QDialog) or dialog.objectName() != (
            "movix-transition-conflict-dialog"
        ):
            QTimer.singleShot(0, drive)
            return
        button = dialog.findChild(
            QPushButton, f"movix-message-dialog-{choice}"
        )
        if button is None:
            raise AssertionError("transition conflict dialog has no action")
        body = dialog.findChild(QLabel, "movix-message-dialog-message")
        state["message"] = "" if body is None else body.text()
        state["title"] = dialog.windowTitle()
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        state["finished"] = True

    QTimer.singleShot(0, drive)
    return state


def _add_cross(
    driver: WorkspaceDriver, session: object,
) -> None:
    driver.timeline().select_clip("clip-0")
    driver.open_transition_inspection()
    driver.set_transition_inspection(alignment_index=0, duration_frames=5)
    driver.click_transition_apply()
    driver.wait_for(
        lambda: len(session.observe().project.timeline.transitions) == 1,
        description="transition added before breaking edit",
    )


def test_trim_cancel_keeps_transition_and_confirm_removes_it_atomically(
    qt_application: object, tmp_path: Path,
) -> None:
    pytest.importorskip("av")
    from movix.ui.qt import WorkspaceWindow

    path = _write(tmp_path / "break.movix", _real_cut_project())
    window = WorkspaceWindow()
    try:
        driver = _open(window, qt_application, path)
        session = _session(window)
        _add_cross(driver, session)
        before = session.observe()

        driver.timeline().select_clip("clip-0")
        state = _schedule_dialog("cancel")
        driver.timeline().trim_clip_end("clip-0", -48)
        driver.wait_for(
            lambda: state["finished"],
            description="cancel transition deletion",
        )
        after_cancel = session.observe()
        assert after_cancel.state == before.state
        assert after_cancel.editing == before.editing
        assert len(after_cancel.project.timeline.transitions) == 1
        assert state["title"] == "Delete transition and continue?"
        message = str(state["message"])
        assert "Cross Dissolve" in message
        assert "5 frames" in message
        assert "clip-0" in message and "clip-1" in message
        assert "Structural edit: Trim Clip End" in message

        driver.timeline().select_clip("clip-0")
        state = _schedule_dialog("delete")
        driver.timeline().trim_clip_end("clip-0", -48)
        driver.wait_for(
            lambda: state["finished"],
            description="confirm transition deletion and trim",
        )
        driver.wait_for(
            lambda: (
                not session.observe().project.timeline.transitions
                and session.observe().project.timeline.get_clip(
                    "clip-0"
                ).timeline_range.end < Time.frames(25, FrameRate(25))
            ),
            description="one atomic trim + transition delete",
        )
        trimmed = session.observe()
        assert trimmed.state.project_revision == before.state.project_revision + 1

        driver.timeline().click_undo()
        driver.wait_for(
            lambda: (
                len(session.observe().project.timeline.transitions) == 1
                and session.observe().project.timeline.get_clip(
                    "clip-0"
                ).timeline_range.end == Time.frames(25, FrameRate(25))
            ),
            description="undo restores transition and trim together",
        )
    finally:
        window.deleteLater()
        qt_application.processEvents()
