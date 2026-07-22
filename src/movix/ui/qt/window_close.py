from __future__ import annotations

from inspect import signature
from typing import Protocol

try:
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QMainWindow
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import CommandId

from .command_dispatch import _QtCommandDispatchBridge


class _QtApplicationExitRequestPort(Protocol):
    """Request one ordinary application-exit Router dispatch."""

    def request_application_exit(self) -> None: ...


class _QtBridgeApplicationExitRequestPort:
    """Delegate ordinary native-close requests to the existing dispatch bridge."""

    def __init__(self, *, bridge: _QtCommandDispatchBridge) -> None:
        if not isinstance(bridge, _QtCommandDispatchBridge):
            raise TypeError("bridge must be a _QtCommandDispatchBridge")
        self._bridge = bridge

    def request_application_exit(self) -> None:
        self._bridge.dispatch(CommandId.APPLICATION_EXIT)


class _QtWindowCloseController:
    """Bind one QMainWindow to ordinary and Router-approved terminal close paths."""

    def __init__(
        self,
        *,
        window: QMainWindow,
        exit_request_port: _QtApplicationExitRequestPort,
    ) -> None:
        if not isinstance(window, QMainWindow):
            raise TypeError("window must be a QMainWindow")
        _validate_exit_request_port(exit_request_port)

        self._window = window
        self._exit_request_port = exit_request_port
        self._closed = False
        self._window_destroyed = False
        self._terminal_request_in_progress = False
        self._terminal_capability: object | None = None
        self._consumed_terminal_capability: object | None = None
        self._window_destroyed_slot = self._on_window_destroyed
        window.destroyed.connect(self._window_destroyed_slot)

    def is_bound_to(self, window: QMainWindow) -> bool:
        """Return whether this controller was constructed for this exact window."""

        if not isinstance(window, QMainWindow):
            raise TypeError("window must be a QMainWindow")
        return window is self._window

    def handle_close_event(self, window: QMainWindow, event: QCloseEvent) -> None:
        """Handle the bound window's QMainWindow.closeEvent delegation."""

        if not isinstance(window, QMainWindow):
            raise TypeError("window must be a QMainWindow")
        if not isinstance(event, QCloseEvent):
            raise TypeError("event must be a QCloseEvent")

        if window is not self._window:
            self._revoke_terminal_capability()
            event.ignore()
            return

        if self._closed or self._window_destroyed:
            event.ignore()
            return

        capability = self._terminal_capability
        if capability is not None and self._terminal_request_in_progress:
            self._terminal_capability = None
            self._consumed_terminal_capability = capability
            event.accept()
            return

        if capability is not None:
            self._revoke_terminal_capability()
        event.ignore()
        self._exit_request_port.request_application_exit()

    def request_terminal_close(self) -> bool:
        """Close the bound window only when a fresh terminal capability is consumed."""

        if (
            self._closed
            or self._window_destroyed
            or self._terminal_request_in_progress
            or self._terminal_capability is not None
            or self._consumed_terminal_capability is not None
        ):
            return False

        capability = object()
        self._terminal_capability = capability
        self._terminal_request_in_progress = True
        try:
            close_succeeded = self._window.close()
        except BaseException:
            if self._terminal_capability is capability:
                self._revoke_terminal_capability()
            raise
        finally:
            self._terminal_request_in_progress = False

        if close_succeeded is not True:
            if self._terminal_capability is capability:
                self._revoke_terminal_capability()
            return False
        if self._consumed_terminal_capability is not capability:
            if self._terminal_capability is capability:
                self._revoke_terminal_capability()
            return False
        return True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._revoke_terminal_capability()
        try:
            self._window.destroyed.disconnect(self._window_destroyed_slot)
        except (RuntimeError, TypeError):
            pass

    def _on_window_destroyed(self, *_arguments: object) -> None:
        self._window_destroyed = True
        self._revoke_terminal_capability()

    def _revoke_terminal_capability(self) -> None:
        self._terminal_capability = None


def _validate_exit_request_port(exit_request_port: object) -> None:
    request = getattr(exit_request_port, "request_application_exit", None)
    if not callable(request):
        raise TypeError("exit_request_port.request_application_exit must be callable")
    try:
        signature(request).bind()
    except (TypeError, ValueError) as error:
        raise TypeError(
            "exit_request_port.request_application_exit has an incompatible signature"
        ) from error
