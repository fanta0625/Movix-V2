from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest


pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from movix.app import CommandId, CommandResultStatus
from movix.app import CommandShellEffectKind
from movix.ui.qt import WorkspaceWindow
import movix.ui.qt._diagnostics_dialog as diagnostics_dialog_module


def _app() -> QApplication:
    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


class _Runtime:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.copy_calls = 0
        self.open_calls = 0
        self.has_logs = True
        self.directory_failure = None
        self.observer = _WorkspaceObserver()

    def _workspace_observer(self):
        return self.observer

    def _product_snapshot(self):
        return SimpleNamespace(
            observed_at="2026-08-16T12:00:00+00:00",
            application_version="0.1.0a0",
            build="0.1.0a0",
            platform="Windows test",
            capabilities=(("Local runtime", "Available"),),
            errors=("No current error recorded.",),
            tasks=("No active or recent task summary.",),
            recovery_status="No recovery status available.",
            log_status="Available",
            disk_status="Not collected.",
            path_status="Available",
        )

    def _details_projection(self):
        return SimpleNamespace(
            items=(("Log directory", str(self.directory)),),
        )

    def _copy_summary_payload(self):
        self.copy_calls += 1
        return SimpleNamespace(
            text=(
                "Movix Diagnostics Summary\n"
                "Platform: Windows test\n"
                "Path depth: none"
            ),
            categories=("version/platform", "capabilities"),
            owner="application-global",
            path_depth="none",
        )

    def _log_directory_observation_for_open(self):
        self.open_calls += 1
        return SimpleNamespace(
            path=self.directory,
            exists=True,
            has_logs=self.has_logs,
            failure_category=self.directory_failure,
        )


class _WorkspaceObserver:
    def _observe_workspace_projection_degraded(self, **_kwargs) -> bool:
        return True

    def _observe_workspace_operation_failure(self, **_kwargs) -> bool:
        return True

    def _observe_workspace_caught_exception(self, **_kwargs) -> bool:
        return True


class _DiagnosticsFatal(BaseException):
    pass


def _open_window(runtime: _Runtime) -> WorkspaceWindow:
    window = WorkspaceWindow(_diagnostics_runtime=runtime)
    window.show()
    _app().processEvents()
    result = window._show_diagnostics_command()
    assert result.status is CommandResultStatus.EFFECT_REQUIRED
    assert result.shell_effect is not None
    assert result.shell_effect.kind is CommandShellEffectKind.SHOW_DIAGNOSTICS
    _app().processEvents()
    assert window._diagnostics_dialog is not None
    return window


def test_diagnostics_is_one_async_window_modal_dialog_with_exact_cleanup(tmp_path: Path) -> None:
    directory = tmp_path / "logs"
    directory.mkdir()
    runtime = _Runtime(directory)
    window = _open_window(runtime)
    try:
        dialog = window._diagnostics_dialog
        assert dialog is not None
        assert dialog.parentWidget() is window
        assert dialog.windowModality().name == "WindowModal"
        assert not window._command_router.snapshot().state_for(
            CommandId.APPLICATION_SHOW_DIAGNOSTICS
        ).enabled

        dialog.reject()
        _app().processEvents()
        assert window._diagnostics_dialog is None
        assert window._diagnostics_modal_active is False
        assert window._command_router.snapshot().state_for(
            CommandId.APPLICATION_SHOW_DIAGNOSTICS
        ).enabled
    finally:
        window.deleteLater()
        _app().processEvents()


def test_copy_preview_cancel_and_confirm_use_the_same_fresh_redacted_payload(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "logs"
    directory.mkdir()
    runtime = _Runtime(directory)
    window = _open_window(runtime)
    try:
        dialog = window._diagnostics_dialog
        assert dialog is not None
        clipboard = _app().clipboard()
        clipboard.setText("before")

        dialog._details_button.click()
        assert str(directory) in dialog._details_label.text()
        dialog._copy_button.click()
        assert runtime.copy_calls == 1
        preview = dialog._copy_preview.toPlainText()
        assert preview == "Movix Diagnostics Summary\nPlatform: Windows test\nPath depth: none"
        assert str(directory) not in preview
        dialog._cancel_copy_button.click()
        assert clipboard.text() == "before"

        dialog._copy_button.click()
        assert runtime.copy_calls == 2
        preview = dialog._copy_preview.toPlainText()
        dialog._confirm_copy_button.click()
        assert clipboard.text() == preview
        assert str(directory) not in clipboard.text()
    finally:
        window._diagnostics_dialog.reject()
        _app().processEvents()
        window.deleteLater()
        _app().processEvents()


def test_copy_preview_blocks_implicit_copy_routes_and_confirm_writes_once(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    directory = tmp_path / "logs"
    directory.mkdir()
    runtime = _Runtime(directory)
    window = _open_window(runtime)
    writes: list[str] = []
    clipboard = SimpleNamespace(setText=lambda text: writes.append(text))
    monkeypatch.setattr(
        diagnostics_dialog_module.QApplication,
        "clipboard",
        lambda: clipboard,
    )
    try:
        dialog = window._diagnostics_dialog
        assert dialog is not None
        dialog._copy_button.click()
        preview = dialog._copy_preview

        QTest.keyClick(
            preview,
            Qt.Key.Key_C,
            Qt.KeyboardModifier.ControlModifier,
        )
        QTest.keyClick(
            preview,
            Qt.Key.Key_Insert,
            Qt.KeyboardModifier.ControlModifier,
        )
        preview.copy()
        QTest.mouseClick(preview, Qt.MouseButton.RightButton)
        QTest.mousePress(
            preview,
            Qt.MouseButton.LeftButton,
            pos=QPoint(4, 4),
        )
        QTest.mouseMove(preview, QPoint(120, 4))
        QTest.mouseRelease(
            preview,
            Qt.MouseButton.LeftButton,
            pos=QPoint(120, 4),
        )

        assert writes == []
        assert preview.toPlainText()
        assert preview.textInteractionFlags() == Qt.TextInteractionFlag.NoTextInteraction
        assert preview.contextMenuPolicy() == Qt.ContextMenuPolicy.NoContextMenu
        assert not preview.textCursor().hasSelection()
        assert preview.accessibleName() == "Copy Summary preview"

        dialog._cancel_copy_button.click()
        assert writes == []

        dialog._copy_button.click()
        expected = dialog._copy_preview.toPlainText()
        dialog._confirm_copy_button.click()
        dialog._confirm_copy_button.click()
        assert writes == [expected]
    finally:
        window._diagnostics_dialog.reject()
        _app().processEvents()
        window.deleteLater()
        _app().processEvents()


def test_closing_before_copy_confirmation_never_writes_clipboard(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    directory = tmp_path / "logs"
    directory.mkdir()
    runtime = _Runtime(directory)
    window = _open_window(runtime)
    writes: list[str] = []
    monkeypatch.setattr(
        diagnostics_dialog_module.QApplication,
        "clipboard",
        lambda: SimpleNamespace(setText=lambda text: writes.append(text)),
    )
    try:
        dialog = window._diagnostics_dialog
        assert dialog is not None
        dialog._copy_button.click()
        dialog.close()
        _app().processEvents()
        assert writes == []
        assert window._diagnostics_dialog is None
    finally:
        window.deleteLater()
        _app().processEvents()


def test_open_folder_failure_is_independent_and_retry_uses_runtime_directory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    directory = tmp_path / "logs"
    directory.mkdir()
    runtime = _Runtime(directory)
    window = _open_window(runtime)
    opened: list[str] = []
    attempts = iter((False, True))
    monkeypatch.setattr(
        diagnostics_dialog_module.QDesktopServices,
        "openUrl",
        lambda url: opened.append(url.toLocalFile()) or next(attempts),
    )
    try:
        dialog = window._diagnostics_dialog
        assert dialog is not None
        dialog._open_folder_button.click()
        assert runtime.open_calls == 1
        assert dialog._retry_button.isVisible()
        assert "system open failed" in dialog._status_label.text()
        dialog._retry_button.click()
        assert runtime.open_calls == 2
        assert [Path(value) for value in opened] == [directory, directory]
        assert "Log folder opened." == dialog._status_label.text()
    finally:
        window._diagnostics_dialog.reject()
        _app().processEvents()
        window.deleteLater()
        _app().processEvents()


def test_open_folder_directory_failure_never_calls_system_and_retry_recovers(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    directory = tmp_path / "logs"
    directory.mkdir()
    runtime = _Runtime(directory)
    runtime.directory_failure = "permission_denied"
    window = _open_window(runtime)
    opened: list[str] = []
    monkeypatch.setattr(
        diagnostics_dialog_module.QDesktopServices,
        "openUrl",
        lambda url: opened.append(url.toLocalFile()) or True,
    )
    try:
        dialog = window._diagnostics_dialog
        assert dialog is not None
        dialog._open_folder_button.click()
        assert runtime.open_calls == 1
        assert opened == []
        assert "permission denied" in dialog._status_label.text()

        runtime.directory_failure = None
        runtime.has_logs = False
        dialog._retry_button.click()
        assert runtime.open_calls == 2
        assert [Path(value) for value in opened] == [directory]
        assert "No logs yet." in dialog._status_label.text()
    finally:
        window._diagnostics_dialog.reject()
        _app().processEvents()
        window.deleteLater()
        _app().processEvents()


def test_dialog_creation_failure_clears_modal_state_without_replaying_effect(
    tmp_path: Path,
) -> None:
    directory = tmp_path / "logs"
    directory.mkdir()
    window = WorkspaceWindow(_diagnostics_runtime=_Runtime(directory))
    window._diagnostics_dialog_factory = lambda *_: (_ for _ in ()).throw(
        RuntimeError("UNIQUE_SECRET C:\\Users\\alice\\private")
    )
    try:
        result = window._show_diagnostics_command()
        assert result.status is CommandResultStatus.EFFECT_REQUIRED
        assert result.shell_effect is not None
        assert window._diagnostics_dialog is None
        assert window._diagnostics_modal_active is False
        assert "UNIQUE_SECRET" not in window.statusBar().currentMessage()
        assert r"C:\Users\alice" not in window.statusBar().currentMessage()
        assert (
            window.statusBar().currentMessage()
            == "A workspace shell effect failed. Investigate this issue in Diagnostics."
        )
        assert window._command_router.snapshot().state_for(
            CommandId.APPLICATION_SHOW_DIAGNOSTICS
        ).enabled
    finally:
        window.deleteLater()
        _app().processEvents()


def test_dialog_open_failure_clears_modal_state_and_redacts_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    class _OpenFailureDialog(QDialog):
        def open(self) -> None:
            raise RuntimeError("OPEN_SECRET C:\\Users\\alice\\private")

    directory = tmp_path / "logs"
    directory.mkdir()
    window = WorkspaceWindow(_diagnostics_runtime=_Runtime(directory))
    window._diagnostics_dialog_factory = lambda _runtime, parent: _OpenFailureDialog(parent)
    try:
        result = window._show_diagnostics_command()
        assert result.status is CommandResultStatus.EFFECT_REQUIRED
        assert window._diagnostics_dialog is None
        assert window._diagnostics_modal_active is False
        message = window.statusBar().currentMessage()
        assert "OPEN_SECRET" not in message
        assert r"C:\Users\alice" not in message
        assert (
            message
            == "A workspace shell effect failed. Investigate this issue in Diagnostics."
        )
    finally:
        window.deleteLater()
        _app().processEvents()


def test_dialog_factory_base_exception_is_propagated_after_exact_cleanup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    directory = tmp_path / "logs"
    directory.mkdir()
    window = WorkspaceWindow(_diagnostics_runtime=_Runtime(directory))
    window.show()
    _app().processEvents()
    fatal = _DiagnosticsFatal("FACTORY_SECRET C:\\Users\\alice\\private")
    window._diagnostics_dialog_factory = lambda *_: (_ for _ in ()).throw(fatal)
    restore_calls: list[None] = []
    restore_focus = window._restore_diagnostics_focus

    def record_restore() -> None:
        restore_calls.append(None)
        restore_focus()

    monkeypatch.setattr(window, "_restore_diagnostics_focus", record_restore)
    try:
        with pytest.raises(_DiagnosticsFatal) as raised:
            window._show_diagnostics_command()
        assert raised.value is fatal
        assert window._diagnostics_dialog is None
        assert window._diagnostics_modal_active is False
        assert window._diagnostics_focus_widget is None
        assert restore_calls == [None]
        assert "FACTORY_SECRET" not in window.statusBar().currentMessage()
        assert r"C:\Users\alice" not in window.statusBar().currentMessage()
        assert window._command_router.snapshot().state_for(
            CommandId.APPLICATION_SHOW_DIAGNOSTICS
        ).enabled
    finally:
        window.deleteLater()
        _app().processEvents()


def test_dialog_open_base_exception_is_propagated_after_dialog_cleanup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    class _OpenFatalDialog(QDialog):
        def __init__(self, parent, fatal: BaseException) -> None:
            super().__init__(parent)
            self.fatal = fatal
            self.close_calls = 0
            self.delete_later_calls = 0

        def open(self) -> None:
            raise self.fatal

        def close(self) -> bool:
            self.close_calls += 1
            return super().close()

        def deleteLater(self) -> None:
            self.delete_later_calls += 1
            super().deleteLater()

    directory = tmp_path / "logs"
    directory.mkdir()
    window = WorkspaceWindow(_diagnostics_runtime=_Runtime(directory))
    window.show()
    _app().processEvents()
    fatal = _DiagnosticsFatal("OPEN_SECRET C:\\Users\\alice\\private")
    dialog = _OpenFatalDialog(window, fatal)
    window._diagnostics_dialog_factory = lambda _runtime, _parent: dialog
    restore_calls: list[None] = []
    restore_focus = window._restore_diagnostics_focus

    def record_restore() -> None:
        restore_calls.append(None)
        restore_focus()

    monkeypatch.setattr(window, "_restore_diagnostics_focus", record_restore)
    try:
        with pytest.raises(_DiagnosticsFatal) as raised:
            window._show_diagnostics_command()
        assert raised.value is fatal
        assert dialog.close_calls == 1
        assert dialog.delete_later_calls == 1
        assert window._diagnostics_dialog is None
        assert window._diagnostics_modal_active is False
        assert window._diagnostics_focus_widget is None
        assert restore_calls == [None]
        message = window.statusBar().currentMessage()
        assert "OPEN_SECRET" not in message
        assert r"C:\Users\alice" not in message
        assert window._command_router.snapshot().state_for(
            CommandId.APPLICATION_SHOW_DIAGNOSTICS
        ).enabled
    finally:
        window.deleteLater()
        _app().processEvents()
