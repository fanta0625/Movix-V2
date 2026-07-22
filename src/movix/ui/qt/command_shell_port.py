from __future__ import annotations

from inspect import signature
from pathlib import Path
from typing import Protocol

try:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import QMainWindow, QMessageBox
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from .command_dialogs import _QtFocusRestoration
from .command_result_driver import _QtCommandModalState
from .command_shell_effects import (
    _QtCommandShellEffectFailure,
    _QtCommandShellEffectPort,
)
from .window_close import _QtWindowCloseController


class _QtMediaPanelOwner(Protocol):
    """Commit the shell's media-panel expanded observation."""

    def set_media_panel_expanded(self, expanded: bool) -> bool: ...


class _QtExportPanelOwner(Protocol):
    """Commit the shell's export-panel visibility observation."""

    def set_export_panel_visible(self, visible: bool) -> bool: ...


class _QtSemanticThemeOwner(Protocol):
    """Commit one application-level semantic theme observation."""

    def activate_light(self) -> bool: ...

    def activate_dark(self) -> bool: ...


class _QtNativeCommandShellEffectPort(_QtCommandShellEffectPort):
    """Delegate typed shell effects to narrow native Qt and shell owners."""

    def __init__(
        self,
        *,
        window: QMainWindow,
        media_panel_owner: _QtMediaPanelOwner,
        export_panel_owner: _QtExportPanelOwner,
        semantic_theme_owner: _QtSemanticThemeOwner,
        modal_state: _QtCommandModalState,
        window_close_controller: _QtWindowCloseController,
    ) -> None:
        if not isinstance(window, QMainWindow):
            raise TypeError("window must be a QMainWindow")
        _validate_media_panel_owner(media_panel_owner)
        _validate_export_panel_owner(export_panel_owner)
        _validate_semantic_theme_owner(semantic_theme_owner)
        if not isinstance(modal_state, _QtCommandModalState):
            raise TypeError("modal_state must be a _QtCommandModalState")
        if not isinstance(window_close_controller, _QtWindowCloseController):
            raise TypeError(
                "window_close_controller must be a _QtWindowCloseController"
            )
        if window_close_controller.is_bound_to(window) is not True:
            raise ValueError("window_close_controller must be bound to window")

        self._window = window
        self._media_panel_owner = media_panel_owner
        self._export_panel_owner = export_panel_owner
        self._semantic_theme_owner = semantic_theme_owner
        self._modal_state = modal_state
        self._window_close_controller = window_close_controller
        self._closed = False
        self._window_destroyed = False
        self._window_destroyed_slot = self._on_window_destroyed
        window.destroyed.connect(self._window_destroyed_slot)

    def set_media_panel_visible(
        self,
        target_visible: bool,
    ) -> _QtCommandShellEffectFailure | None:
        _require_bool(target_visible, "target_visible")
        if self._closed:
            return _failure("media_panel_unavailable")
        returned = self._media_panel_owner.set_media_panel_expanded(target_visible)
        return _owner_result(
            returned,
            failure_code="media_panel_unavailable",
            field="media_panel_owner.set_media_panel_expanded",
        )

    def set_export_panel_visible(
        self,
        target_visible: bool,
    ) -> _QtCommandShellEffectFailure | None:
        _require_bool(target_visible, "target_visible")
        if self._closed:
            return _failure("export_panel_unavailable")
        returned = self._export_panel_owner.set_export_panel_visible(target_visible)
        return _owner_result(
            returned,
            failure_code="export_panel_unavailable",
            field="export_panel_owner.set_export_panel_visible",
        )

    def activate_light_theme(self) -> _QtCommandShellEffectFailure | None:
        if self._closed:
            return _failure("theme_activation_failed")
        returned = self._semantic_theme_owner.activate_light()
        return _owner_result(
            returned,
            failure_code="theme_activation_failed",
            field="semantic_theme_owner.activate_light",
        )

    def activate_dark_theme(self) -> _QtCommandShellEffectFailure | None:
        if self._closed:
            return _failure("theme_activation_failed")
        returned = self._semantic_theme_owner.activate_dark()
        return _owner_result(
            returned,
            failure_code="theme_activation_failed",
            field="semantic_theme_owner.activate_dark",
        )

    def show_about(self) -> _QtCommandShellEffectFailure | None:
        if self._closed or self._window_destroyed:
            return _failure("about_unavailable")
        with _QtFocusRestoration():
            self._modal_state.set_active(True)
            try:
                QMessageBox.about(
                    self._window,
                    "Movix",
                    "桌面优先的视频编辑器",
                )
            finally:
                self._modal_state.set_active(False)
        return None

    def open_output(
        self,
        output_path: Path,
    ) -> _QtCommandShellEffectFailure | None:
        _require_absolute_path(output_path, "output_path")
        if self._closed:
            return _failure("output_open_failed")
        url = QUrl.fromLocalFile(str(output_path))
        returned = QDesktopServices.openUrl(url)
        return _owner_result(
            returned,
            failure_code="output_open_failed",
            field="QDesktopServices.openUrl",
        )

    def close_application(self) -> _QtCommandShellEffectFailure | None:
        if self._closed or self._window_destroyed:
            return _failure("terminal_close_unavailable")
        returned = self._window_close_controller.request_terminal_close()
        return _owner_result(
            returned,
            failure_code="terminal_close_unavailable",
            field="window_close_controller.request_terminal_close",
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._window.destroyed.disconnect(self._window_destroyed_slot)
        except (RuntimeError, TypeError):
            pass

    def _on_window_destroyed(self, *_arguments: object) -> None:
        self._window_destroyed = True


def _validate_media_panel_owner(owner: object) -> None:
    _validate_callable_accepts(
        getattr(owner, "set_media_panel_expanded", None),
        "media_panel_owner.set_media_panel_expanded",
        False,
    )


def _validate_export_panel_owner(owner: object) -> None:
    _validate_callable_accepts(
        getattr(owner, "set_export_panel_visible", None),
        "export_panel_owner.set_export_panel_visible",
        False,
    )


def _validate_semantic_theme_owner(owner: object) -> None:
    _validate_callable_accepts(
        getattr(owner, "activate_light", None),
        "semantic_theme_owner.activate_light",
    )
    _validate_callable_accepts(
        getattr(owner, "activate_dark", None),
        "semantic_theme_owner.activate_dark",
    )


def _validate_callable_accepts(
    value: object,
    field: str,
    *arguments: object,
) -> None:
    if not callable(value):
        raise TypeError(f"{field} must be callable")
    try:
        signature(value).bind(*arguments)
    except (TypeError, ValueError) as error:
        raise TypeError(f"{field} has an incompatible signature") from error


def _require_bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field} must be a bool")
    return value


def _require_absolute_path(value: object, field: str) -> Path:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must be a Path")
    if not value.is_absolute():
        raise ValueError(f"{field} must be absolute")
    return value


def _owner_result(
    returned: object,
    *,
    failure_code: str,
    field: str,
) -> _QtCommandShellEffectFailure | None:
    if returned is True:
        return None
    if returned is False:
        return _failure(failure_code)
    raise TypeError(f"{field} must return a bool")


def _failure(code: str) -> _QtCommandShellEffectFailure:
    return _QtCommandShellEffectFailure(code)
