from __future__ import annotations

import ast
import inspect
import os
from collections import deque
from pathlib import Path
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

import movix.app as app
import movix.ui.qt as qt_package
from movix.app import (
    CommandDialogKind,
    CommandDialogRequest,
    CommandId,
    CommandResult,
    CommandResultStatus,
    CommandRouter,
    CommandState,
    CommandStateSnapshot,
    DocumentDirtyAction,
    ExitExportAction,
    NewProjectCommandPayload,
)
from movix.ui.qt.command_dialogs import _QtNativeCommandDialogPort


_CHECKABLE_COMMAND_IDS = frozenset(
    {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.EXPORT_OPEN_PANEL,
    }
)


@pytest.fixture(scope="module")
def qt_app() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def parent_widget(qt_app: QApplication) -> QWidget:
    widget = QWidget()
    try:
        yield widget
    finally:
        widget.close()
        widget.deleteLater()
        qt_app.processEvents()


def _port(parent_widget: QWidget | None = None) -> _QtNativeCommandDialogPort:
    return _QtNativeCommandDialogPort(parent_widget=parent_widget)


def _patch_save_dialog(
    monkeypatch: pytest.MonkeyPatch,
    selected_path: str,
    calls: list[tuple[tuple[object, ...], dict[str, object]]],
) -> None:
    def fake_save_file_name(
        *arguments: object,
        **keyword_arguments: object,
    ) -> tuple[str, str]:
        calls.append((arguments, keyword_arguments))
        return selected_path, ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_save_file_name)


def _patch_open_dialog(
    monkeypatch: pytest.MonkeyPatch,
    selected_path: str,
    calls: list[tuple[tuple[object, ...], dict[str, object]]],
) -> None:
    def fake_open_file_name(
        *arguments: object,
        **keyword_arguments: object,
    ) -> tuple[str, str]:
        calls.append((arguments, keyword_arguments))
        return selected_path, ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", fake_open_file_name)


def _patch_message_box_result(
    monkeypatch: pytest.MonkeyPatch,
    response: QMessageBox.StandardButton,
    captures: list[dict[str, object]],
) -> None:
    def fake_exec(dialog: QMessageBox) -> int:
        captures.append(
            {
                "dialog": dialog,
                "parent": dialog.parentWidget(),
                "title": dialog.windowTitle(),
                "text": dialog.text(),
                "buttons": dialog.standardButtons(),
                "default": dialog.defaultButton(),
                "escape": dialog.escapeButton(),
                "yes_text": _standard_button_text(
                    dialog,
                    QMessageBox.StandardButton.Yes,
                ),
                "no_text": _standard_button_text(
                    dialog,
                    QMessageBox.StandardButton.No,
                ),
                "save_text": _standard_button_text(
                    dialog,
                    QMessageBox.StandardButton.Save,
                ),
                "discard_text": _standard_button_text(
                    dialog,
                    QMessageBox.StandardButton.Discard,
                ),
                "cancel_text": _standard_button_text(
                    dialog,
                    QMessageBox.StandardButton.Cancel,
                ),
            }
        )
        return int(response)

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)


def _standard_button_text(
    dialog: QMessageBox,
    button: QMessageBox.StandardButton,
) -> str | None:
    widget = dialog.button(button)
    return None if widget is None else widget.text()


def _has_button(
    buttons: QMessageBox.StandardButtons,
    button: QMessageBox.StandardButton,
) -> bool:
    return bool(buttons & button)


@pytest.mark.parametrize(
    (
        "method_name",
        "dialog_kind",
        "caption",
        "file_filter",
        "raw_name",
        "expected_name",
    ),
    (
        (
            "choose_new_project_target",
            "save",
            "新建 Movix 工程",
            "Movix Project (*.movix)",
            "new.movix",
            "new.movix",
        ),
        (
            "choose_open_project_path",
            "open",
            "打开 Movix 工程",
            "Movix Project (*.movix *.movix.json);;JSON Files (*.json);;All Files (*)",
            "opened.movix.json",
            "opened.movix.json",
        ),
        (
            "choose_save_as_target",
            "save",
            "另存 Movix 工程",
            "Movix Project (*.movix)",
            "save-as.movix",
            "save-as.movix",
        ),
        (
            "choose_export_target",
            "save",
            "导出 MP4",
            "MP4 Video (*.mp4)",
            "export.mp4",
            "export.mp4",
        ),
    ),
)
def test_file_dialogs_use_exact_parent_caption_filter_and_suggested_path(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    tmp_path: Path,
    method_name: str,
    dialog_kind: str,
    caption: str,
    file_filter: str,
    raw_name: str,
    expected_name: str,
) -> None:
    port = _port(parent_widget)
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    selected = tmp_path / raw_name
    suggested = tmp_path / "suggested.original"
    if dialog_kind == "save":
        _patch_save_dialog(monkeypatch, str(selected), calls)
    else:
        _patch_open_dialog(monkeypatch, str(selected), calls)

    result = getattr(port, method_name)(suggested)

    assert result == tmp_path / expected_name
    assert len(calls) == 1
    arguments, keyword_arguments = calls[0]
    assert arguments[:4] == (
        parent_widget,
        caption,
        str(suggested),
        file_filter,
    )
    if dialog_kind == "save":
        options = keyword_arguments["options"]
        assert options & QFileDialog.Option.DontConfirmOverwrite
    else:
        assert keyword_arguments == {}


@pytest.mark.parametrize(
    ("method_name", "dialog_kind", "selected_name"),
    (
        ("choose_new_project_target", "save", "new.movix"),
        ("choose_open_project_path", "open", "opened.movix"),
        ("choose_save_as_target", "save", "save-as.movix"),
        ("choose_export_target", "save", "export.mp4"),
    ),
)
def test_file_dialogs_use_empty_initial_path_without_a_suggestion(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    tmp_path: Path,
    method_name: str,
    dialog_kind: str,
    selected_name: str,
) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    selected = tmp_path / selected_name
    if dialog_kind == "save":
        _patch_save_dialog(monkeypatch, str(selected), calls)
    else:
        _patch_open_dialog(monkeypatch, str(selected), calls)

    assert getattr(_port(parent_widget), method_name)(None) is not None
    assert calls[0][0][2] == ""


@pytest.mark.parametrize(
    ("method_name", "dialog_kind"),
    (
        ("choose_new_project_target", "save"),
        ("choose_open_project_path", "open"),
        ("choose_save_as_target", "save"),
        ("choose_export_target", "save"),
    ),
)
def test_file_dialog_cancel_returns_none(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    method_name: str,
    dialog_kind: str,
) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    if dialog_kind == "save":
        _patch_save_dialog(monkeypatch, "", calls)
    else:
        _patch_open_dialog(monkeypatch, "", calls)

    assert getattr(_port(parent_widget), method_name)(None) is None


@pytest.mark.parametrize(
    "method_name",
    ("choose_new_project_target", "choose_save_as_target"),
)
@pytest.mark.parametrize(
    ("raw_name", "expected_name"),
    (
        ("project", "project.movix"),
        ("project.MOVIX", "project.movix"),
        ("project.json", "project.movix"),
        ("project.movix.json", "project.movix"),
        ("project.legacy", "project.movix"),
    ),
)
def test_project_target_uses_public_save_as_normalization_vectors(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    tmp_path: Path,
    method_name: str,
    raw_name: str,
    expected_name: str,
) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    _patch_save_dialog(monkeypatch, str(tmp_path / raw_name), calls)

    assert getattr(_port(parent_widget), method_name)(None) == tmp_path / expected_name


@pytest.mark.parametrize(
    ("raw_name", "expected_name"),
    (
        ("video", "video.mp4"),
        ("video.MP4", "video.mp4"),
        ("video.mov", "video.mp4"),
    ),
)
def test_export_target_uses_focused_pure_mp4_normalization(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    tmp_path: Path,
    raw_name: str,
    expected_name: str,
) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    _patch_save_dialog(monkeypatch, str(tmp_path / raw_name), calls)

    assert _port(parent_widget).choose_export_target(None) == tmp_path / expected_name


@pytest.mark.parametrize(
    ("method_name", "dialog_kind", "relative_name"),
    (
        ("choose_new_project_target", "save", "new.movix"),
        ("choose_open_project_path", "open", "opened.movix"),
        ("choose_save_as_target", "save", "save-as.movix"),
        ("choose_export_target", "save", "export.mp4"),
    ),
)
def test_relative_file_dialog_result_fails_fast_without_cwd_interpretation(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    method_name: str,
    dialog_kind: str,
    relative_name: str,
) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    if dialog_kind == "save":
        _patch_save_dialog(monkeypatch, relative_name, calls)
    else:
        _patch_open_dialog(monkeypatch, relative_name, calls)

    with pytest.raises(ValueError, match="relative path"):
        getattr(_port(parent_widget), method_name)(None)


@pytest.mark.parametrize(
    ("method_name", "dialog_kind", "selected_name"),
    (
        ("choose_new_project_target", "save", "new.movix"),
        ("choose_open_project_path", "open", "opened.movix"),
        ("choose_save_as_target", "save", "save-as.movix"),
        ("choose_export_target", "save", "export.mp4"),
    ),
)
def test_file_dialog_adapter_never_queries_or_resolves_paths(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    tmp_path: Path,
    method_name: str,
    dialog_kind: str,
    selected_name: str,
) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def forbidden_path_io(*arguments: object, **keyword_arguments: object) -> None:
        raise AssertionError("native dialog adapter must not perform path I/O")

    monkeypatch.setattr(Path, "exists", forbidden_path_io)
    monkeypatch.setattr(Path, "stat", forbidden_path_io)
    monkeypatch.setattr(Path, "resolve", forbidden_path_io)
    if dialog_kind == "save":
        _patch_save_dialog(monkeypatch, str(tmp_path / selected_name), calls)
    else:
        _patch_open_dialog(monkeypatch, str(tmp_path / selected_name), calls)

    assert getattr(_port(parent_widget), method_name)(None) is not None


def test_parent_widget_is_validated_and_never_created_by_the_port(
    parent_widget: QWidget,
) -> None:
    assert _port(parent_widget).parent() is parent_widget
    with pytest.raises(TypeError, match="parent_widget"):
        _QtNativeCommandDialogPort(parent_widget=QObject())  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="parent_widget"):
        _QtNativeCommandDialogPort(parent_widget=object())  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("response", "expected"),
    (
        (QMessageBox.StandardButton.Yes, True),
        (QMessageBox.StandardButton.No, False),
        (QMessageBox.StandardButton.NoButton, False),
    ),
    ids=("yes", "no", "closed"),
)
def test_project_replace_confirmation_uses_explicit_yes_no_mapping_and_safe_defaults(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    tmp_path: Path,
    response: QMessageBox.StandardButton,
    expected: bool,
) -> None:
    captures: list[dict[str, object]] = []
    _patch_message_box_result(monkeypatch, response, captures)
    target = tmp_path / "existing.movix"

    assert _port(parent_widget).confirm_project_replace(target) is expected

    capture = captures[0]
    assert capture["parent"] is parent_widget
    assert capture["title"] == "确认覆盖工程"
    assert str(target) in str(capture["text"])
    assert "最终发布仍由应用与存储层负责" in str(capture["text"])
    buttons = capture["buttons"]
    assert isinstance(buttons, QMessageBox.StandardButtons)
    assert _has_button(buttons, QMessageBox.StandardButton.Yes)
    assert _has_button(buttons, QMessageBox.StandardButton.No)
    assert capture["default"] == _captured_standard_button(
        capture,
        QMessageBox.StandardButton.No,
    )
    assert capture["escape"] == _captured_standard_button(
        capture,
        QMessageBox.StandardButton.No,
    )


@pytest.mark.parametrize(
    ("response", "expected"),
    (
        (QMessageBox.StandardButton.Yes, True),
        (QMessageBox.StandardButton.No, False),
        (QMessageBox.StandardButton.NoButton, False),
    ),
    ids=("yes", "no", "closed"),
)
def test_export_replace_confirmation_uses_explicit_yes_no_mapping_and_safe_defaults(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    tmp_path: Path,
    response: QMessageBox.StandardButton,
    expected: bool,
) -> None:
    captures: list[dict[str, object]] = []
    _patch_message_box_result(monkeypatch, response, captures)
    target = tmp_path / "existing.mp4"

    assert _port(parent_widget).confirm_export_replace(target) is expected

    capture = captures[0]
    assert capture["parent"] is parent_widget
    assert capture["title"] == "确认覆盖导出文件"
    assert str(target) in str(capture["text"])
    buttons = capture["buttons"]
    assert isinstance(buttons, QMessageBox.StandardButtons)
    assert _has_button(buttons, QMessageBox.StandardButton.Yes)
    assert _has_button(buttons, QMessageBox.StandardButton.No)
    assert capture["default"] == _captured_standard_button(
        capture,
        QMessageBox.StandardButton.No,
    )
    assert capture["escape"] == _captured_standard_button(
        capture,
        QMessageBox.StandardButton.No,
    )


@pytest.mark.parametrize(
    ("command_id", "expected_context"),
    (
        (CommandId.DOCUMENT_NEW, "新建工程前"),
        (CommandId.DOCUMENT_OPEN, "打开其他工程前"),
        (CommandId.DOCUMENT_CLOSE, "关闭工程前"),
        (CommandId.APPLICATION_EXIT, "退出 Movix 前"),
    ),
)
def test_dirty_dialog_uses_command_specific_context_without_showing_revision(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    command_id: CommandId,
    expected_context: str,
) -> None:
    captures: list[dict[str, object]] = []
    _patch_message_box_result(
        monkeypatch,
        QMessageBox.StandardButton.Cancel,
        captures,
    )

    assert _port(parent_widget).choose_dirty_action(command_id, 47) is None

    capture = captures[0]
    assert capture["title"] == "未保存的更改"
    assert expected_context in str(capture["text"])
    assert "当前工程有未保存的更改" in str(capture["text"])
    assert "47" not in str(capture["text"])
    buttons = capture["buttons"]
    assert isinstance(buttons, QMessageBox.StandardButtons)
    assert _has_button(buttons, QMessageBox.StandardButton.Save)
    assert _has_button(buttons, QMessageBox.StandardButton.Discard)
    assert _has_button(buttons, QMessageBox.StandardButton.Cancel)
    assert capture["save_text"] == "保存"
    assert capture["discard_text"] == "放弃更改"
    assert capture["cancel_text"] == "取消"


@pytest.mark.parametrize(
    ("response", "expected"),
    (
        (QMessageBox.StandardButton.Save, DocumentDirtyAction.SAVE),
        (QMessageBox.StandardButton.Discard, DocumentDirtyAction.DISCARD),
        (QMessageBox.StandardButton.Cancel, None),
        (QMessageBox.StandardButton.NoButton, None),
    ),
    ids=("save", "discard", "cancel", "closed"),
)
def test_dirty_dialog_maps_only_save_and_discard_to_document_dirty_actions(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    response: QMessageBox.StandardButton,
    expected: DocumentDirtyAction | None,
) -> None:
    captures: list[dict[str, object]] = []
    _patch_message_box_result(monkeypatch, response, captures)

    assert (
        _port(parent_widget).choose_dirty_action(CommandId.DOCUMENT_CLOSE, 0)
        is expected
    )
    capture = captures[0]
    assert capture["default"] == _captured_standard_button(
        capture,
        QMessageBox.StandardButton.Save,
    )
    assert capture["escape"] == _captured_standard_button(
        capture,
        QMessageBox.StandardButton.Cancel,
    )


def _captured_standard_button(
    capture: dict[str, object],
    button: QMessageBox.StandardButton,
) -> object:
    dialog = capture.get("dialog")
    if not isinstance(dialog, QMessageBox):
        raise AssertionError("message capture did not retain its dialog")
    return dialog.button(button)


def test_dirty_dialog_rejects_invalid_command_or_revision_before_showing_native_ui(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
) -> None:
    calls: list[dict[str, object]] = []
    _patch_message_box_result(monkeypatch, QMessageBox.StandardButton.Cancel, calls)
    port = _port(parent_widget)

    with pytest.raises(ValueError, match="does not support"):
        port.choose_dirty_action(CommandId.EXPORT_START, 0)
    with pytest.raises(TypeError, match="CommandId"):
        port.choose_dirty_action("document.new", 0)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="non-bool"):
        port.choose_dirty_action(CommandId.DOCUMENT_NEW, True)
    with pytest.raises(ValueError, match="non-negative"):
        port.choose_dirty_action(CommandId.DOCUMENT_NEW, -1)

    assert calls == []


@pytest.mark.parametrize(
    ("response", "expected"),
    (
        (QMessageBox.StandardButton.Yes, ExitExportAction.WAIT),
        (QMessageBox.StandardButton.No, ExitExportAction.CANCEL),
        (QMessageBox.StandardButton.Cancel, None),
        (QMessageBox.StandardButton.NoButton, None),
    ),
    ids=("wait", "cancel-export", "return-editing", "closed"),
)
def test_exit_export_dialog_uses_explicit_mapping_and_safe_return_to_editing(
    monkeypatch: pytest.MonkeyPatch,
    parent_widget: QWidget,
    response: QMessageBox.StandardButton,
    expected: ExitExportAction | None,
) -> None:
    captures: list[dict[str, object]] = []
    _patch_message_box_result(monkeypatch, response, captures)

    assert _port(parent_widget).choose_exit_export_action("job-internal-42") is expected

    capture = captures[0]
    assert capture["title"] == "导出仍在运行"
    assert "等待导出完成" in str(capture["text"])
    assert "请求取消导出后继续退出" in str(capture["text"])
    assert "返回编辑" in str(capture["text"])
    assert "job-internal-42" not in str(capture["text"])
    assert capture["yes_text"] == "等待导出完成"
    assert capture["no_text"] == "取消导出并退出"
    assert capture["cancel_text"] == "返回编辑"
    assert capture["default"] == _captured_standard_button(
        capture,
        QMessageBox.StandardButton.Cancel,
    )
    assert capture["escape"] == _captured_standard_button(
        capture,
        QMessageBox.StandardButton.Cancel,
    )


@pytest.mark.parametrize("value", ("", "   ", 7, None))
def test_exit_export_dialog_rejects_empty_or_non_string_job_id(
    parent_widget: QWidget,
    value: object,
) -> None:
    with pytest.raises((TypeError, ValueError), match="export_job_id"):
        _port(parent_widget).choose_exit_export_action(value)  # type: ignore[arg-type]


class _FocusProbe(QLineEdit):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.focus_reasons: list[Qt.FocusReason] = []

    def setFocus(
        self,
        reason: Qt.FocusReason = Qt.FocusReason.OtherFocusReason,
    ) -> None:
        self.focus_reasons.append(reason)
        super().setFocus(reason)


@pytest.fixture
def focus_widgets(qt_app: QApplication) -> tuple[QWidget, _FocusProbe, QLineEdit]:
    host = QWidget()
    layout = QVBoxLayout(host)
    original = _FocusProbe(host)
    other = QLineEdit(host)
    layout.addWidget(original)
    layout.addWidget(other)
    host.show()
    host.activateWindow()
    qt_app.processEvents()
    original.setFocus(Qt.FocusReason.OtherFocusReason)
    qt_app.processEvents()
    assert QApplication.focusWidget() is original
    try:
        yield host, original, other
    finally:
        host.close()
        host.deleteLater()
        qt_app.processEvents()


@pytest.mark.parametrize(
    "method_name",
    (
        "choose_new_project_target",
        "choose_open_project_path",
        "choose_save_as_target",
        "choose_export_target",
        "confirm_project_replace",
        "confirm_export_replace",
        "choose_dirty_action",
        "choose_exit_export_action",
    ),
)
def test_every_port_method_restores_the_original_content_focus(
    monkeypatch: pytest.MonkeyPatch,
    qt_app: QApplication,
    tmp_path: Path,
    focus_widgets: tuple[QWidget, _FocusProbe, QLineEdit],
    method_name: str,
) -> None:
    host, original, other = focus_widgets
    original.focus_reasons.clear()

    def steal_focus() -> None:
        other.setFocus(Qt.FocusReason.OtherFocusReason)
        qt_app.processEvents()

    def fake_save(*arguments: object, **keyword_arguments: object) -> tuple[str, str]:
        steal_focus()
        return str(tmp_path / "focus.movix"), ""

    def fake_open(*arguments: object, **keyword_arguments: object) -> tuple[str, str]:
        steal_focus()
        return str(tmp_path / "focus.movix.json"), ""

    def fake_exec(dialog: QMessageBox) -> int:
        steal_focus()
        return int(QMessageBox.StandardButton.Yes)

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_save)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", fake_open)
    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    port = _port(host)

    if method_name == "choose_new_project_target":
        port.choose_new_project_target(None)
    elif method_name == "choose_open_project_path":
        port.choose_open_project_path(None)
    elif method_name == "choose_save_as_target":
        port.choose_save_as_target(None)
    elif method_name == "choose_export_target":
        port.choose_export_target(None)
    elif method_name == "confirm_project_replace":
        port.confirm_project_replace(tmp_path / "focus.movix")
    elif method_name == "confirm_export_replace":
        port.confirm_export_replace(tmp_path / "focus.mp4")
    elif method_name == "choose_dirty_action":
        port.choose_dirty_action(CommandId.DOCUMENT_CLOSE, 1)
    else:
        port.choose_exit_export_action("focus-job")

    qt_app.processEvents()
    assert QApplication.focusWidget() is original
    assert original.focus_reasons[-1] is Qt.FocusReason.OtherFocusReason


@pytest.mark.parametrize("change", ("hidden", "disabled", "deleted"))
def test_focus_restore_skips_hidden_disabled_or_deleted_widgets_without_error(
    monkeypatch: pytest.MonkeyPatch,
    qt_app: QApplication,
    tmp_path: Path,
    focus_widgets: tuple[QWidget, _FocusProbe, QLineEdit],
    change: str,
) -> None:
    host, original, other = focus_widgets
    original.focus_reasons.clear()

    def fake_save(*arguments: object, **keyword_arguments: object) -> tuple[str, str]:
        other.setFocus(Qt.FocusReason.OtherFocusReason)
        if change == "hidden":
            original.hide()
        elif change == "disabled":
            original.setEnabled(False)
        else:
            original.deleteLater()
            qt_app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qt_app.processEvents()
        return str(tmp_path / "focus.movix"), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_save)

    assert _port(host).choose_new_project_target(None) == tmp_path / "focus.movix"
    if change != "deleted":
        assert original.focus_reasons == []


def test_native_dialog_exception_restores_focus_then_propagates_unchanged(
    monkeypatch: pytest.MonkeyPatch,
    qt_app: QApplication,
    focus_widgets: tuple[QWidget, _FocusProbe, QLineEdit],
) -> None:
    host, original, other = focus_widgets
    original.focus_reasons.clear()
    failure = RuntimeError("native dialog failed")

    def fake_save(*arguments: object, **keyword_arguments: object) -> tuple[str, str]:
        other.setFocus(Qt.FocusReason.OtherFocusReason)
        qt_app.processEvents()
        raise failure

    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_save)

    with pytest.raises(RuntimeError) as raised:
        _port(host).choose_new_project_target(None)

    assert raised.value is failure
    assert QApplication.focusWidget() is original
    assert original.focus_reasons[-1] is Qt.FocusReason.OtherFocusReason


def test_no_original_focus_does_not_force_focus_to_the_parent(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    focus_widgets: tuple[QWidget, _FocusProbe, QLineEdit],
) -> None:
    host, original, _ = focus_widgets
    original.focus_reasons.clear()

    def fake_save(*arguments: object, **keyword_arguments: object) -> tuple[str, str]:
        return str(tmp_path / "no-focus.movix"), ""

    monkeypatch.setattr(QApplication, "focusWidget", lambda: None)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", fake_save)

    assert _port(host).choose_new_project_target(None) == tmp_path / "no-focus.movix"
    assert original.focus_reasons == []


class _RecordingRouter(CommandRouter):
    def __init__(
        self,
        snapshot: CommandStateSnapshot,
        results: tuple[CommandResult, ...],
    ) -> None:
        self._snapshot_value = snapshot
        self._results = deque(results)
        self.invocations: list[app.CommandInvocation] = []

    def snapshot(self) -> CommandStateSnapshot:
        return self._snapshot_value

    def dispatch(self, invocation: app.CommandInvocation) -> CommandResult:
        self.invocations.append(invocation)
        return self._results.popleft()


def _snapshot() -> CommandStateSnapshot:
    return CommandStateSnapshot(
        session_id="dialog-session",
        document_revision=3,
        command_revision=5,
        states=tuple(
            CommandState(
                command_id=command_id,
                visible=True,
                enabled=True,
                reason_code=None,
                user_text=None,
                checked=False if command_id in _CHECKABLE_COMMAND_IDS else None,
            )
            for command_id in CommandId
        ),
    )


def _pump(qt_app: QApplication) -> None:
    for _ in range(10):
        qt_app.processEvents()


def test_native_new_target_drives_existing_result_driver_replace_transaction(
    monkeypatch: pytest.MonkeyPatch,
    qt_app: QApplication,
    parent_widget: QWidget,
    tmp_path: Path,
) -> None:
    from movix.ui.qt.command_actions import _QtCommandActionRegistry
    from movix.ui.qt.command_dispatch import _QtCommandDispatchBridge
    from movix.ui.qt.command_result_driver import (
        _QtCommandModalState,
        _QtCommandResultDriver,
    )

    raw_target = tmp_path / "new-project.MOVIX"
    normalized_target = tmp_path / "new-project.movix"
    file_calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    message_captures: list[dict[str, object]] = []
    _patch_save_dialog(monkeypatch, str(raw_target), file_calls)
    _patch_message_box_result(
        monkeypatch,
        QMessageBox.StandardButton.Yes,
        message_captures,
    )

    snapshot = _snapshot()
    requested = CommandResult(
        CommandResultStatus.DIALOG_REQUIRED,
        CommandId.DOCUMENT_NEW,
        snapshot,
        dialog=CommandDialogRequest(
            CommandDialogKind.NEW_PROJECT_TARGET,
            CommandId.DOCUMENT_NEW,
        ),
    )
    completed = CommandResult(
        CommandResultStatus.EXECUTED,
        CommandId.DOCUMENT_NEW,
        snapshot,
    )
    router = _RecordingRouter(snapshot, (requested, completed))
    registry = _QtCommandActionRegistry()
    bridge = _QtCommandDispatchBridge(router=router, registry=registry)
    modal_state = _QtCommandModalState()
    exists_calls: list[Path] = []

    def target_exists(path: Path) -> bool:
        exists_calls.append(path)
        return True

    driver = _QtCommandResultDriver(
        bridge=bridge,
        dialog_port=_port(parent_widget),
        modal_state=modal_state,
        target_exists=target_exists,
    )
    downstream: list[CommandResult] = []
    driver.result_ready.connect(downstream.append)
    try:
        bridge.dispatch(CommandId.DOCUMENT_NEW)
        _pump(qt_app)

        assert exists_calls == [normalized_target]
        assert [item.payload for item in router.invocations] == [
            None,
            NewProjectCommandPayload(normalized_target, replace_existing=True),
        ]
        assert downstream == [completed]
        assert modal_state.active is False
        assert file_calls[0][1]["options"] & QFileDialog.Option.DontConfirmOverwrite
        assert message_captures[0]["title"] == "确认覆盖工程"
    finally:
        driver.close()
        bridge.close()
        registry.close()
        driver.deleteLater()
        bridge.deleteLater()
        registry.deleteLater()
        qt_app.processEvents()


def test_native_adapter_is_private_and_has_no_forbidden_import_graph() -> None:
    import movix.ui.qt.command_dialogs as command_dialogs

    assert "_QtNativeCommandDialogPort" not in qt_package.__all__
    assert not hasattr(qt_package, "_QtNativeCommandDialogPort")
    assert "_QtNativeCommandDialogPort" not in app.__all__

    source = inspect.getsource(command_dialogs)
    tree = ast.parse(source)
    imports = {
        (node.level, node.module)
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
    }
    assert (0, "movix.app") in imports
    assert (1, "command_result_driver") in imports
    assert (0, "movix.core") not in imports
    assert (0, "movix.export") not in imports
    assert (0, "movix.app.document_session") not in imports
    for forbidden_name in (
        "CommandRouter",
        "CommandInvocation",
        "DocumentSession",
        "PyAV",
        "QTimer",
        "threading",
        "Thread",
        ".exists(",
        ".stat(",
        ".resolve(",
    ):
        assert forbidden_name not in source
