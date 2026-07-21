from __future__ import annotations

from pathlib import Path

try:
    from PySide6.QtCore import QObject, Qt
    from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QWidget
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    CommandId,
    DocumentDirtyAction,
    ExitExportAction,
    SaveAsProjectRequest,
)

from .command_result_driver import _QtCommandDialogPort


_PROJECT_FILE_FILTER = "Movix Project (*.movix)"
_OPEN_PROJECT_FILE_FILTER = (
    "Movix Project (*.movix *.movix.json);;JSON Files (*.json);;All Files (*)"
)
_EXPORT_FILE_FILTER = "MP4 Video (*.mp4)"

_DIRTY_CONTEXTS = {
    CommandId.DOCUMENT_NEW: "新建工程前",
    CommandId.DOCUMENT_OPEN: "打开其他工程前",
    CommandId.DOCUMENT_CLOSE: "关闭工程前",
    CommandId.APPLICATION_EXIT: "退出 Movix 前",
}


class _QtFocusRestoration:
    """Keep a transient focus reference around one native modal call."""

    def __init__(self) -> None:
        self._focus_widget: QWidget | None = None

    def __enter__(self) -> _QtFocusRestoration:
        try:
            self._focus_widget = QApplication.focusWidget()
        except Exception:
            self._focus_widget = None
        return self

    def __exit__(
        self,
        exception_type: object,
        exception_value: object,
        traceback: object,
    ) -> bool:
        focus_widget = self._focus_widget
        self._focus_widget = None
        if focus_widget is None:
            return False
        try:
            if (
                focus_widget.isVisible()
                and focus_widget.isEnabled()
                and focus_widget.focusPolicy() != Qt.FocusPolicy.NoFocus
            ):
                focus_widget.setFocus(Qt.FocusReason.OtherFocusReason)
        except Exception:
            # A native dialog may delete, hide, or disable the old focus widget.
            # Focus recovery must never alter the dialog's typed business result.
            pass
        return False


class _QtNativeCommandDialogPort(QObject):
    """Native Qt implementation of the private typed command-dialog boundary."""

    def __init__(self, *, parent_widget: QWidget | None = None) -> None:
        if parent_widget is not None and not isinstance(parent_widget, QWidget):
            raise TypeError("parent_widget must be a QWidget or None")
        super().__init__(parent_widget)
        self._parent_widget = parent_widget

    def choose_new_project_target(self, suggested_path: Path | None) -> Path | None:
        with _QtFocusRestoration():
            selected = self._choose_save_path(
                caption="新建 Movix 工程",
                file_filter=_PROJECT_FILE_FILTER,
                suggested_path=suggested_path,
            )
            if selected is None:
                return None
            return SaveAsProjectRequest(
                target=selected,
                replace_existing=False,
            ).target

    def choose_open_project_path(self, suggested_path: Path | None) -> Path | None:
        with _QtFocusRestoration():
            selected_path, _ = QFileDialog.getOpenFileName(
                self._parent_widget,
                "打开 Movix 工程",
                _initial_dialog_path(suggested_path),
                _OPEN_PROJECT_FILE_FILTER,
            )
            return _selected_absolute_path(selected_path, "open project dialog")

    def choose_save_as_target(self, suggested_path: Path | None) -> Path | None:
        with _QtFocusRestoration():
            selected = self._choose_save_path(
                caption="另存 Movix 工程",
                file_filter=_PROJECT_FILE_FILTER,
                suggested_path=suggested_path,
            )
            if selected is None:
                return None
            return SaveAsProjectRequest(
                target=selected,
                replace_existing=False,
            ).target

    def choose_export_target(self, suggested_path: Path | None) -> Path | None:
        with _QtFocusRestoration():
            selected = self._choose_save_path(
                caption="导出 MP4",
                file_filter=_EXPORT_FILE_FILTER,
                suggested_path=suggested_path,
            )
            if selected is None:
                return None
            return _normalize_export_target(selected)

    def confirm_project_replace(self, path: Path) -> bool:
        with _QtFocusRestoration():
            target = _absolute_path(path, "path")
            dialog = _new_message_box(
                parent=self._parent_widget,
                title="确认覆盖工程",
                text=(
                    f"目标工程已存在：\n{target}\n\n"
                    "确认覆盖现有目标吗？最终发布仍由应用与存储层负责。"
                ),
                buttons=(
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                ),
                default_button=QMessageBox.StandardButton.No,
                escape_button=QMessageBox.StandardButton.No,
            )
            return _message_box_result(dialog) == QMessageBox.StandardButton.Yes

    def confirm_export_replace(self, path: Path) -> bool:
        with _QtFocusRestoration():
            target = _absolute_path(path, "path")
            dialog = _new_message_box(
                parent=self._parent_widget,
                title="确认覆盖导出文件",
                text=f"目标导出文件已存在：\n{target}\n\n确认覆盖现有目标吗？",
                buttons=(
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                ),
                default_button=QMessageBox.StandardButton.No,
                escape_button=QMessageBox.StandardButton.No,
            )
            return _message_box_result(dialog) == QMessageBox.StandardButton.Yes

    def choose_dirty_action(
        self,
        command_id: CommandId,
        project_revision: int,
    ) -> DocumentDirtyAction | None:
        with _QtFocusRestoration():
            context = _dirty_context(command_id)
            _validate_project_revision(project_revision)
            dialog = _new_message_box(
                parent=self._parent_widget,
                title="未保存的更改",
                text=(
                    f"{context}，当前工程有未保存的更改。\n\n"
                    "请选择保存、放弃更改或取消。"
                ),
                buttons=(
                    QMessageBox.StandardButton.Save
                    | QMessageBox.StandardButton.Discard
                    | QMessageBox.StandardButton.Cancel
                ),
                default_button=QMessageBox.StandardButton.Save,
                escape_button=QMessageBox.StandardButton.Cancel,
            )
            _set_standard_button_text(
                dialog,
                QMessageBox.StandardButton.Save,
                "保存",
            )
            _set_standard_button_text(
                dialog,
                QMessageBox.StandardButton.Discard,
                "放弃更改",
            )
            _set_standard_button_text(
                dialog,
                QMessageBox.StandardButton.Cancel,
                "取消",
            )
            result = _message_box_result(dialog)
            if result == QMessageBox.StandardButton.Save:
                return DocumentDirtyAction.SAVE
            if result == QMessageBox.StandardButton.Discard:
                return DocumentDirtyAction.DISCARD
            return None

    def choose_exit_export_action(
        self,
        export_job_id: str,
    ) -> ExitExportAction | None:
        with _QtFocusRestoration():
            _validate_export_job_id(export_job_id)
            dialog = _new_message_box(
                parent=self._parent_widget,
                title="导出仍在运行",
                text=(
                    "导出仍在运行。你可以等待导出完成、请求取消导出后继续退出，"
                    "或返回编辑。"
                ),
                buttons=(
                    QMessageBox.StandardButton.Yes
                    | QMessageBox.StandardButton.No
                    | QMessageBox.StandardButton.Cancel
                ),
                default_button=QMessageBox.StandardButton.Cancel,
                escape_button=QMessageBox.StandardButton.Cancel,
            )
            _set_standard_button_text(
                dialog,
                QMessageBox.StandardButton.Yes,
                "等待导出完成",
            )
            _set_standard_button_text(
                dialog,
                QMessageBox.StandardButton.No,
                "取消导出并退出",
            )
            _set_standard_button_text(
                dialog,
                QMessageBox.StandardButton.Cancel,
                "返回编辑",
            )
            result = _message_box_result(dialog)
            if result == QMessageBox.StandardButton.Yes:
                return ExitExportAction.WAIT
            if result == QMessageBox.StandardButton.No:
                return ExitExportAction.CANCEL
            return None

    def _choose_save_path(
        self,
        *,
        caption: str,
        file_filter: str,
        suggested_path: Path | None,
    ) -> Path | None:
        selected_path, _ = QFileDialog.getSaveFileName(
            self._parent_widget,
            caption,
            _initial_dialog_path(suggested_path),
            file_filter,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        return _selected_absolute_path(selected_path, "save file dialog")


def _initial_dialog_path(suggested_path: Path | None) -> str:
    if suggested_path is None:
        return ""
    return str(_absolute_path(suggested_path, "suggested_path"))


def _selected_absolute_path(selected_path: object, field: str) -> Path | None:
    if not isinstance(selected_path, str):
        raise TypeError(f"{field} must return a string path")
    if selected_path == "":
        return None
    path = Path(selected_path)
    if not path.is_absolute():
        raise ValueError(f"{field} returned a relative path")
    return path


def _absolute_path(value: object, field: str) -> Path:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must be a Path")
    if not value.is_absolute():
        raise ValueError(f"{field} must be absolute")
    return value


def _normalize_export_target(path: Path) -> Path:
    _absolute_path(path, "path")
    return path.with_suffix(".mp4")


def _new_message_box(
    *,
    parent: QWidget | None,
    title: str,
    text: str,
    buttons: QMessageBox.StandardButtons,
    default_button: QMessageBox.StandardButton,
    escape_button: QMessageBox.StandardButton,
) -> QMessageBox:
    dialog = QMessageBox(parent)
    dialog.setIcon(QMessageBox.Icon.Warning)
    dialog.setWindowTitle(title)
    dialog.setText(text)
    dialog.setStandardButtons(buttons)
    dialog.setDefaultButton(default_button)
    dialog.setEscapeButton(escape_button)
    return dialog


def _set_standard_button_text(
    dialog: QMessageBox,
    button: QMessageBox.StandardButton,
    text: str,
) -> None:
    standard_button = dialog.button(button)
    if standard_button is not None:
        standard_button.setText(text)


def _message_box_result(dialog: QMessageBox) -> QMessageBox.StandardButton:
    result = dialog.exec()
    try:
        return QMessageBox.StandardButton(result)
    except (TypeError, ValueError):
        return QMessageBox.StandardButton.NoButton


def _dirty_context(command_id: object) -> str:
    if not isinstance(command_id, CommandId):
        raise TypeError("command_id must be a CommandId")
    try:
        return _DIRTY_CONTEXTS[command_id]
    except KeyError as error:
        raise ValueError("command_id does not support a dirty dialog") from error


def _validate_project_revision(project_revision: object) -> None:
    if isinstance(project_revision, bool) or not isinstance(project_revision, int):
        raise TypeError("project_revision must be a non-bool integer")
    if project_revision < 0:
        raise ValueError("project_revision must be non-negative")


def _validate_export_job_id(export_job_id: object) -> None:
    if not isinstance(export_job_id, str):
        raise TypeError("export_job_id must be a string")
    if not export_job_id.strip():
        raise ValueError("export_job_id must be a non-empty string")
