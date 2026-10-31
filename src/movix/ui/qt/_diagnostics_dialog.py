"""Private asynchronous Qt Diagnostics dialog."""

from __future__ import annotations

import errno
from pathlib import Path
from typing import Callable

try:
    from PySide6.QtCore import Qt, QUrl
    from PySide6.QtGui import QContextMenuEvent, QDesktopServices, QKeyEvent
    from PySide6.QtWidgets import (
        QDialog,
        QFormLayout,
        QGroupBox,
        QHBoxLayout,
        QLabel,
        QPlainTextEdit,
        QPushButton,
        QSizePolicy,
        QVBoxLayout,
        QWidget,
        QApplication,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise


def _translate(source: str) -> str:
    """Translate one Diagnostics surface string through the one translator."""

    from PySide6.QtCore import QCoreApplication

    return QCoreApplication.translate("_DiagnosticsDialog", source)


class _DiagnosticsPreview(QPlainTextEdit):
    """Accessible, visible preview with every implicit clipboard route disabled."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setAcceptDrops(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(_translate("Copy Summary preview"))
        self.setAccessibleDescription(
            _translate("Product-redacted Copy Summary preview")
        )

    def copy(self) -> None:
        return None

    def cut(self) -> None:
        return None

    def paste(self) -> None:
        return None

    def keyPressEvent(self, event: QKeyEvent) -> None:
        modifiers = event.modifiers()
        copy_modifier = (
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.MetaModifier
        )
        if (
            event.key() in (Qt.Key.Key_C, Qt.Key.Key_Insert)
            and modifiers & copy_modifier
        ):
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        event.accept()


class _DiagnosticsDialog(QDialog):
    """One parented WindowModal view with dialog-local diagnostics actions."""

    def __init__(
        self,
        runtime: object | None,
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self._runtime = runtime
        self._copy_payload: str | None = None
        self._retry_callback: Callable[[], None] | None = None
        self.setObjectName("movix-diagnostics-dialog")
        self.setWindowTitle(self.tr("Diagnostics"))
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumSize(720, 560)
        self._build_ui()
        self._refresh_snapshot()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        heading = QLabel(self.tr("Diagnostics"), self)
        heading.setObjectName("movix-diagnostics-heading")
        root.addWidget(heading)

        self._status_label = QLabel(self)
        self._status_label.setObjectName("movix-diagnostics-status")
        self._status_label.setWordWrap(True)
        self._status_label.setVisible(False)
        root.addWidget(self._status_label)

        application_group = QGroupBox(self.tr("Application"), self)
        application_form = QFormLayout(application_group)
        self._application_values = {
            name: self._value_label(application_form)
            for name in ("Version", "Build", "Platform", "Observed")
        }
        for name, label in self._application_values.items():
            application_form.setWidget(
                list(self._application_values).index(name),
                QFormLayout.ItemRole.LabelRole,
                QLabel(f"{self.tr(name)}:", application_group),
            )
            application_form.setWidget(
                list(self._application_values).index(name),
                QFormLayout.ItemRole.FieldRole,
                label,
            )
        root.addWidget(application_group)

        capabilities_group = QGroupBox(self.tr("Capabilities"), self)
        capabilities_layout = QVBoxLayout(capabilities_group)
        self._capabilities_label = QLabel(capabilities_group)
        self._capabilities_label.setObjectName("movix-diagnostics-capabilities")
        self._capabilities_label.setWordWrap(True)
        capabilities_layout.addWidget(self._capabilities_label)
        root.addWidget(capabilities_group)

        state_group = QGroupBox(self.tr("State"), self)
        state_form = QFormLayout(state_group)
        self._state_values = {
            name: self._value_label(state_form)
            for name in ("Errors", "Tasks", "Recovery", "Log", "Disk", "Path")
        }
        for row, (name, label) in enumerate(self._state_values.items()):
            state_form.setWidget(
                row,
                QFormLayout.ItemRole.LabelRole,
                QLabel(f"{self.tr(name)}:", state_group),
            )
            state_form.setWidget(row, QFormLayout.ItemRole.FieldRole, label)
        root.addWidget(state_group)

        self._details_label = QLabel(self)
        self._details_label.setObjectName("movix-diagnostics-details")
        self._details_label.setWordWrap(True)
        self._details_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self._details_label.setVisible(False)
        root.addWidget(self._details_label)

        self._copy_preview = _DiagnosticsPreview(self)
        self._copy_preview.setObjectName("movix-diagnostics-copy-preview")
        self._copy_preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self._copy_preview.setMinimumHeight(150)
        self._copy_preview.setVisible(False)
        root.addWidget(self._copy_preview, 1)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        self._details_button = QPushButton(self.tr("Details"), self)
        self._details_button.setObjectName("movix-diagnostics-details-button")
        self._details_button.setCheckable(True)
        self._details_button.clicked.connect(self._toggle_details)
        action_row.addWidget(self._details_button)

        self._copy_button = QPushButton(self.tr("Copy Summary"), self)
        self._copy_button.setObjectName("movix-diagnostics-copy-button")
        self._copy_button.clicked.connect(self._start_copy)
        action_row.addWidget(self._copy_button)

        self._open_folder_button = QPushButton(
            self.tr("Open Log Folder"), self
        )
        self._open_folder_button.setObjectName("movix-diagnostics-open-folder-button")
        self._open_folder_button.clicked.connect(self._open_log_folder)
        action_row.addWidget(self._open_folder_button)

        self._retry_button = QPushButton(self.tr("Retry"), self)
        self._retry_button.setObjectName("movix-diagnostics-retry-button")
        self._retry_button.setVisible(False)
        self._retry_button.clicked.connect(self._retry)
        action_row.addWidget(self._retry_button)
        action_row.addStretch(1)

        self._confirm_copy_button = QPushButton(self.tr("Copy"), self)
        self._confirm_copy_button.setObjectName("movix-diagnostics-confirm-copy-button")
        self._confirm_copy_button.setVisible(False)
        self._confirm_copy_button.clicked.connect(self._confirm_copy)
        action_row.addWidget(self._confirm_copy_button)

        self._cancel_copy_button = QPushButton(self.tr("Cancel"), self)
        self._cancel_copy_button.setObjectName("movix-diagnostics-cancel-copy-button")
        self._cancel_copy_button.setVisible(False)
        self._cancel_copy_button.clicked.connect(self._cancel_copy)
        action_row.addWidget(self._cancel_copy_button)

        close_button = QPushButton(self.tr("Close"), self)
        close_button.setObjectName("movix-diagnostics-close-button")
        close_button.clicked.connect(self.reject)
        action_row.addWidget(close_button)
        root.addLayout(action_row)

    @staticmethod
    def _value_label(form: QFormLayout) -> QLabel:
        label = QLabel(form.parentWidget())
        label.setWordWrap(True)
        label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        return label

    def _refresh_snapshot(self) -> None:
        try:
            snapshot = self._runtime_snapshot()
        except Exception as error:
            self._show_failure(
                self.tr(
                    "Diagnostics snapshot unavailable: %1"
                ).replace("%1", _error_category(error)),
                self._refresh_snapshot,
            )
            return

        self._application_values["Version"].setText(
            _display_value(snapshot, "application_version")
        )
        self._application_values["Build"].setText(
            _display_value(snapshot, "build")
        )
        self._application_values["Platform"].setText(
            _display_value(snapshot, "platform")
        )
        self._application_values["Observed"].setText(
            _display_value(snapshot, "observed_at")
        )
        capabilities = _pairs_value(snapshot, "capabilities")
        self._capabilities_label.setText(
            "\n".join(f"{name}: {value}" for name, value in capabilities)
            or self.tr("No capability status available.")
        )
        self._state_values["Errors"].setText(
            _list_value(
                snapshot,
                "errors",
                self.tr("No current error recorded."),
            )
        )
        self._state_values["Tasks"].setText(
            _list_value(
                snapshot,
                "tasks",
                self.tr("No active or recent task summary."),
            )
        )
        self._state_values["Recovery"].setText(
            _display_value(snapshot, "recovery_status")
        )
        self._state_values["Log"].setText(_display_value(snapshot, "log_status"))
        self._state_values["Disk"].setText(_display_value(snapshot, "disk_status"))
        self._state_values["Path"].setText(_display_value(snapshot, "path_status"))
        self._clear_failure()
        if self._details_button.isChecked():
            self._toggle_details(True)

    def _runtime_snapshot(self) -> object:
        if self._runtime is None:
            raise OSError(errno.ENOENT, "diagnostics runtime is unavailable")
        method = getattr(self._runtime, "_product_snapshot", None)
        if not callable(method):
            raise TypeError("diagnostics runtime has no product snapshot")
        return method()

    def _toggle_details(self, checked: bool) -> None:
        if not checked:
            self._details_label.clear()
            self._details_label.setVisible(False)
            self._details_button.setText(self.tr("Details"))
            return
        try:
            details = self._runtime_details()
        except Exception as error:
            self._show_failure(
                self.tr("Details unavailable: %1").replace(
                    "%1", _error_category(error)
                ),
                lambda: self._toggle_details(True),
            )
            return
        items = _pairs_value(details, "items")
        self._details_label.setText(
            "\n".join(f"{name}: {value}" for name, value in items)
            or self.tr("No additional details available.")
        )
        self._details_label.setVisible(True)
        self._details_button.setText(self.tr("Hide Details"))

    def _runtime_details(self) -> object:
        if self._runtime is None:
            raise OSError(errno.ENOENT, "diagnostics runtime is unavailable")
        method = getattr(self._runtime, "_details_projection", None)
        if not callable(method):
            raise TypeError("diagnostics runtime has no details projection")
        return method()

    def _start_copy(self) -> None:
        try:
            payload = self._runtime_copy_payload()
            text = payload if isinstance(payload, str) else getattr(payload, "text", None)
            if not isinstance(text, str) or not text:
                raise ValueError("copy payload is unavailable")
        except Exception as error:
            self._show_failure(
                self.tr("Copy Summary unavailable: %1").replace(
                    "%1", _error_category(error)
                ),
                self._start_copy,
            )
            return

        self._copy_payload = text
        self._copy_preview.setPlainText(text)
        self._copy_preview.setVisible(True)
        self._copy_button.setVisible(False)
        self._confirm_copy_button.setVisible(True)
        self._cancel_copy_button.setVisible(True)
        self._show_copy_metadata(payload)

    def _runtime_copy_payload(self) -> object:
        if self._runtime is None:
            raise OSError(errno.ENOENT, "diagnostics runtime is unavailable")
        method = getattr(self._runtime, "_copy_summary_payload", None)
        if not callable(method):
            raise TypeError("diagnostics runtime has no copy payload")
        return method()

    def _show_copy_metadata(self, payload: object) -> None:
        categories = getattr(payload, "categories", ())
        owner = getattr(payload, "owner", "application-global")
        path_depth = getattr(payload, "path_depth", "none")
        category_text = ", ".join(str(value) for value in categories) or "none"
        self._show_failure(
            self.tr("Preview: %1. Owner: %2. Path depth: %3.")
            .replace("%1", category_text)
            .replace("%2", str(owner))
            .replace("%3", str(path_depth)),
            None,
            failure=False,
        )

    def _confirm_copy(self) -> None:
        text = self._copy_payload
        if text is None:
            return
        try:
            clipboard = QApplication.clipboard()
            if clipboard is None:
                raise RuntimeError("clipboard unavailable")
            clipboard.setText(text)
        except Exception as error:
            self._show_failure(
                self.tr("Copy failed: %1").replace(
                    "%1", _error_category(error)
                ),
                self._confirm_copy,
            )
            return
        self._finish_copy(self.tr("Summary copied."))

    def _cancel_copy(self) -> None:
        self._copy_payload = None
        self._copy_preview.clear()
        self._copy_preview.setVisible(False)
        self._copy_button.setVisible(True)
        self._confirm_copy_button.setVisible(False)
        self._cancel_copy_button.setVisible(False)
        self._clear_failure()

    def _finish_copy(self, message: str) -> None:
        self._copy_payload = None
        self._copy_preview.clear()
        self._copy_preview.setVisible(False)
        self._copy_button.setVisible(True)
        self._confirm_copy_button.setVisible(False)
        self._cancel_copy_button.setVisible(False)
        self._show_failure(message, None, failure=False)

    def _open_log_folder(self) -> None:
        try:
            result = self._runtime_log_directory()
            failure = _directory_failure_text(
                getattr(result, "failure_category", None)
            )
            if failure is not None:
                self._show_failure(
                    self.tr("Open Log Folder failed: %1").replace(
                        "%1", failure
                    ),
                    self._open_log_folder,
                )
                return
            path = result if isinstance(result, Path) else getattr(result, "path", None)
            is_runtime_observation = not isinstance(result, Path) and hasattr(
                result,
                "exists",
            )
            if (
                not isinstance(path, Path)
                or not path.is_absolute()
                or (
                    is_runtime_observation
                    and getattr(result, "exists", False) is not True
                )
                or (not is_runtime_observation and not path.is_dir())
            ):
                self._show_failure(
                    self.tr("Open Log Folder failed: directory unavailable"),
                    self._open_log_folder,
                )
                return
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                self._show_failure(
                    self.tr("Open Log Folder failed: system open failed"),
                    self._open_log_folder,
                )
                return
        except Exception as error:
            self._show_failure(
                self.tr("Open Log Folder failed: %1").replace(
                    "%1", _error_category(error)
                ),
                self._open_log_folder,
            )
            return
        message = self.tr("Log folder opened.")
        if getattr(result, "has_logs", None) is False:
            message = self.tr("Log folder opened. No logs yet.")
        self._show_failure(message, None, failure=False)

    def _runtime_log_directory(self) -> object:
        if self._runtime is None:
            raise OSError(errno.ENOENT, "diagnostics runtime is unavailable")
        method = getattr(self._runtime, "_log_directory_observation_for_open", None)
        if not callable(method):
            method = getattr(self._runtime, "_log_directory_for_open", None)
        if not callable(method):
            raise TypeError("diagnostics runtime has no log directory capability")
        return method()

    def _retry(self) -> None:
        callback = self._retry_callback
        if callback is None:
            return
        callback()

    def _show_failure(
        self,
        message: str,
        retry_callback: Callable[[], None] | None,
        *,
        failure: bool = True,
    ) -> None:
        self._retry_callback = retry_callback
        self._retry_button.setVisible(retry_callback is not None)
        self._status_label.setText(message)
        self._status_label.setProperty("movixFailure", failure)
        self._status_label.setVisible(bool(message))
        self._status_label.style().unpolish(self._status_label)
        self._status_label.style().polish(self._status_label)

    def _clear_failure(self) -> None:
        self._retry_callback = None
        self._retry_button.setVisible(False)
        self._status_label.clear()
        self._status_label.setVisible(False)


def _display_value(value: object, name: str) -> str:
    result = getattr(value, name, None)
    if isinstance(result, str) and result:
        return result
    return _translate("Unavailable")


def _list_value(value: object, name: str, empty: str) -> str:
    values = getattr(value, name, ())
    if not isinstance(values, tuple):
        return empty
    return "\n".join(str(item) for item in values) or empty


def _pairs_value(value: object, name: str) -> tuple[tuple[str, str], ...]:
    pairs = getattr(value, name, ())
    if not isinstance(pairs, tuple):
        return ()
    return tuple(
        (str(pair[0]), str(pair[1]))
        for pair in pairs
        if isinstance(pair, tuple) and len(pair) == 2
    )


def _error_category(error: BaseException) -> str:
    """Localized reason for one Diagnostics action failure."""

    if isinstance(error, PermissionError):
        return _translate("permission denied")
    if isinstance(error, FileNotFoundError):
        return _translate("directory missing")
    if isinstance(error, OSError) and error.errno == errno.ENOTDIR:
        return _translate("directory unavailable")
    if isinstance(error, OSError) and error.errno == errno.ELOOP:
        return _translate("directory replaced")
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return _translate("disk full")
    if isinstance(error, OSError) and error.errno in (errno.EACCES, errno.EPERM):
        return _translate("permission denied")
    if isinstance(error, RuntimeError) and "open log directory" in str(error):
        return _translate("system open failed")
    if isinstance(error, OSError) and error.errno in (errno.EINVAL, errno.EIO):
        return _translate("directory unavailable")
    return _translate("operation unavailable")


def _directory_failure_text(value: object) -> str | None:
    labels = {
        "directory_missing": "directory missing",
        "permission_denied": "permission denied",
        "disk_full": "disk full",
        "directory_replaced": "directory replaced",
        "directory_unavailable": "directory unavailable",
    }
    if value is None:
        return None
    return _translate(labels.get(value, "directory unavailable"))


__all__: list[str] = []
