from __future__ import annotations

import importlib.util
import inspect
import os
from collections.abc import Callable
from typing import Any

import pytest

import movix.app as app


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


class _RecordingExitRequestPort:
    def __init__(
        self,
        *,
        on_request: Callable[[], None] | None = None,
        error: BaseException | None = None,
    ) -> None:
        self.calls = 0
        self._on_request = on_request
        self._error = error

    def request_application_exit(self) -> None:
        self.calls += 1
        if self._on_request is not None:
            self._on_request()
        if self._error is not None:
            raise self._error


class _WrongExitRequestPort:
    def request_application_exit(self, unexpected: object) -> None:
        del unexpected


@pytest.fixture(scope="module")
def qt_app() -> Any:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])
    previous_quit_on_last_window_closed = application.quitOnLastWindowClosed()
    application.setQuitOnLastWindowClosed(False)
    try:
        yield application
    finally:
        application.setQuitOnLastWindowClosed(previous_quit_on_last_window_closed)


@pytest.fixture
def make_window(qt_app: Any) -> Any:
    from PySide6.QtCore import QCoreApplication, QEvent, Qt
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QMainWindow
    from movix.ui.qt.window_close import _QtWindowCloseController

    windows: list[tuple[Any, Any]] = []

    class _ControllerWindow(QMainWindow):
        def __init__(self, *, close_mode: str = "deliver") -> None:
            super().__init__()
            self.close_mode = close_mode
            self.controller: Any | None = None
            self.close_calls = 0
            self.event_acceptances: list[bool] = []
            self._active_event: Any | None = None
            self.foreign_window: Any | None = None
            self.reentrant_result: bool | None = None

        def close(self) -> bool:
            self.close_calls += 1
            if self.close_mode == "reject":
                return False
            if self.close_mode == "unconsumed":
                return True
            if self.close_mode == "raise":
                raise RuntimeError("window.close failed")
            if self.close_mode == "mismatched":
                assert self.controller is not None
                assert self.foreign_window is not None
                event = QCloseEvent()
                self.controller.handle_close_event(self.foreign_window, event)
                self.event_acceptances.append(event.isAccepted())
                return True
            if self.close_mode == "reentrant":
                assert self.controller is not None
                self.reentrant_result = self.controller.request_terminal_close()
            return QMainWindow.close(self)

        def closeEvent(self, event: QCloseEvent) -> None:
            assert self.controller is not None
            self._active_event = event
            self.controller.handle_close_event(self, event)
            self.event_acceptances.append(event.isAccepted())

    def create(
        port: _RecordingExitRequestPort,
        *,
        close_mode: str = "deliver",
    ) -> tuple[Any, Any]:
        window = _ControllerWindow(close_mode=close_mode)
        assert not window.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        controller = _QtWindowCloseController(
            window=window,
            exit_request_port=port,
        )
        window.controller = controller
        windows.append((window, controller))
        return window, controller

    try:
        yield create
    finally:
        for window, controller in reversed(windows):
            controller.close()
            try:
                window.hide()
                window.deleteLater()
            except RuntimeError:
                pass
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qt_app.processEvents()


def _close_event() -> Any:
    from PySide6.QtGui import QCloseEvent

    return QCloseEvent()


def test_request_port_protocol_and_bridge_adapter_are_narrow_and_typed(
    qt_app: Any,
) -> None:
    del qt_app

    from PySide6.QtCore import QObject
    from PySide6.QtGui import QAction
    from movix.app import CommandId
    from movix.ui.qt.command_dispatch import _QtCommandDispatchBridge
    from movix.ui.qt.window_close import (
        _QtApplicationExitRequestPort,
        _QtBridgeApplicationExitRequestPort,
    )

    class _RecordingBridge(_QtCommandDispatchBridge):
        def __init__(self) -> None:
            QObject.__init__(self)
            self.command_ids: list[CommandId] = []

        def dispatch(self, command_id: CommandId, payload: object = None) -> object:
            assert payload is None
            self.command_ids.append(command_id)
            return object()

    protocol_methods = [
        name
        for name, value in vars(_QtApplicationExitRequestPort).items()
        if callable(value) and not name.startswith("_")
    ]
    assert protocol_methods == ["request_application_exit"]
    assert tuple(
        inspect.signature(_QtApplicationExitRequestPort.request_application_exit).parameters
    ) == ("self",)

    bridge = _RecordingBridge()
    disabled_action = QAction()
    disabled_action.setEnabled(False)
    request_port = _QtBridgeApplicationExitRequestPort(bridge=bridge)

    request_port.request_application_exit()

    assert bridge.command_ids == [CommandId.APPLICATION_EXIT]
    assert disabled_action.isEnabled() is False
    with pytest.raises(TypeError, match="_QtCommandDispatchBridge"):
        _QtBridgeApplicationExitRequestPort(bridge=object())


def test_controller_validates_window_and_exit_request_port_boundaries(
    qt_app: Any,
) -> None:
    del qt_app

    from PySide6.QtWidgets import QMainWindow
    from movix.ui.qt.window_close import _QtWindowCloseController

    with pytest.raises(TypeError, match="window must be a QMainWindow"):
        _QtWindowCloseController(
            window=object(),
            exit_request_port=_RecordingExitRequestPort(),
        )
    with pytest.raises(TypeError, match="incompatible signature"):
        _QtWindowCloseController(
            window=QMainWindow(),
            exit_request_port=_WrongExitRequestPort(),
        )


def test_controller_binding_identity_is_read_only_and_requires_a_qmainwindow(
    make_window: Any,
) -> None:
    first_port = _RecordingExitRequestPort()
    first_window, controller = make_window(first_port)
    second_port = _RecordingExitRequestPort()
    second_window, _second_controller = make_window(second_port)

    assert controller.is_bound_to(first_window) is True
    assert controller.is_bound_to(second_window) is False
    with pytest.raises(TypeError, match="window must be a QMainWindow"):
        controller.is_bound_to(object())

    assert first_window.close_calls == 0
    assert second_window.close_calls == 0
    assert first_port.calls == 0
    assert second_port.calls == 0


def test_normal_close_event_ignores_before_request_and_keeps_window_visible(
    make_window: Any,
    qt_app: Any,
) -> None:
    observed_event_acceptance: list[bool] = []
    port = _RecordingExitRequestPort(
        on_request=lambda: observed_event_acceptance.append(
            window._active_event.isAccepted()
        )
    )
    window, _controller = make_window(port)
    window.show()
    qt_app.processEvents()

    assert window.close() is False
    assert port.calls == 1
    assert observed_event_acceptance == [False]
    assert window.event_acceptances == [False]
    assert window.isVisible() is True


def test_each_normal_close_is_a_new_application_exit_request(
    make_window: Any,
    qt_app: Any,
) -> None:
    port = _RecordingExitRequestPort()
    window, _controller = make_window(port)
    window.show()
    qt_app.processEvents()

    assert window.close() is False
    assert window.close() is False

    assert port.calls == 2
    assert window.event_acceptances == [False, False]
    assert window.isVisible() is True


def test_normal_close_request_exception_is_propagated_after_event_is_ignored(
    make_window: Any,
) -> None:
    error = RuntimeError("exit request failed")
    port = _RecordingExitRequestPort(error=error)
    window, _controller = make_window(port)
    event = _close_event()

    with pytest.raises(RuntimeError) as raised:
        window.closeEvent(event)

    assert raised.value is error
    assert event.isAccepted() is False
    assert port.calls == 1


def test_terminal_close_consumes_one_capability_accepts_and_skips_normal_dispatch(
    make_window: Any,
    qt_app: Any,
) -> None:
    port = _RecordingExitRequestPort()
    window, controller = make_window(port)
    window.show()
    qt_app.processEvents()

    assert controller.request_terminal_close() is True

    assert window.close_calls == 1
    assert window.event_acceptances == [True]
    assert port.calls == 0
    assert controller._terminal_capability is None
    assert controller._consumed_terminal_capability is not None
    assert window.isVisible() is False


def test_terminal_capability_is_not_reused_and_later_event_is_normal(
    make_window: Any,
) -> None:
    port = _RecordingExitRequestPort()
    window, controller = make_window(port)

    assert controller.request_terminal_close() is True
    assert controller.request_terminal_close() is False

    later_event = _close_event()
    window.closeEvent(later_event)

    assert window.close_calls == 1
    assert later_event.isAccepted() is False
    assert port.calls == 1


@pytest.mark.parametrize("close_mode", ("reject", "unconsumed"))
def test_terminal_close_rejection_or_unconsumed_capability_is_unavailable(
    make_window: Any,
    close_mode: str,
) -> None:
    port = _RecordingExitRequestPort()
    window, controller = make_window(port, close_mode=close_mode)

    assert controller.request_terminal_close() is False

    assert window.close_calls == 1
    assert controller._terminal_capability is None
    assert controller._consumed_terminal_capability is None
    assert port.calls == 0


def test_terminal_close_exception_revokes_capability_and_propagates_unchanged(
    make_window: Any,
) -> None:
    port = _RecordingExitRequestPort()
    window, controller = make_window(port, close_mode="raise")

    with pytest.raises(RuntimeError, match="window.close failed") as raised:
        controller.request_terminal_close()

    assert str(raised.value) == "window.close failed"
    assert window.close_calls == 1
    assert controller._terminal_capability is None
    assert controller._consumed_terminal_capability is None
    assert port.calls == 0


def test_mismatched_window_event_revokes_the_live_terminal_capability(
    make_window: Any,
) -> None:
    port = _RecordingExitRequestPort()
    window, controller = make_window(port, close_mode="mismatched")
    other_window, _other_controller = make_window(_RecordingExitRequestPort())
    window.foreign_window = other_window

    assert controller.request_terminal_close() is False

    assert window.close_calls == 1
    assert window.event_acceptances == [False]
    assert controller._terminal_capability is None
    assert controller._consumed_terminal_capability is None
    assert port.calls == 0


def test_reentrant_terminal_request_cannot_replace_the_live_capability(
    make_window: Any,
) -> None:
    port = _RecordingExitRequestPort()
    window, controller = make_window(port, close_mode="reentrant")

    assert controller.request_terminal_close() is True

    assert window.reentrant_result is False
    assert window.close_calls == 1
    assert window.event_acceptances == [True]
    assert port.calls == 0


def test_destroyed_window_and_closed_controller_revoke_terminal_access(
    make_window: Any,
    qt_app: Any,
) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    port = _RecordingExitRequestPort()
    window, controller = make_window(port)
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qt_app.processEvents()

    assert controller._window_destroyed is True
    assert controller.request_terminal_close() is False

    second_window, second_controller = make_window(_RecordingExitRequestPort())
    second_controller.close()
    second_controller.close()

    assert second_controller.request_terminal_close() is False
    assert second_window.close_calls == 0


def test_controller_close_is_idempotent_and_does_not_close_its_window(
    make_window: Any,
) -> None:
    port = _RecordingExitRequestPort()
    window, controller = make_window(port)

    controller.close()
    controller.close()

    assert window.close_calls == 0
    assert controller._terminal_capability is None
    assert controller.request_terminal_close() is False
    assert port.calls == 0


def test_window_close_module_stays_private_and_uses_no_forbidden_path() -> None:
    import movix.ui.qt.window_close as window_close

    source = inspect.getsource(window_close)

    assert "QApplication.quit" not in source
    assert "wait_for_terminal" not in source
    assert "QTimer" not in source
    assert "QThread" not in source
    assert "QAction" not in source
    assert ".trigger(" not in source
    assert "CommandRouter" not in source
    assert "DocumentSession" not in source
    assert "__all__" not in source


def test_existing_public_exports_remain_exact_and_unique() -> None:
    import movix.ui.qt as qt

    assert len(app.__all__) == 105
    assert len(set(app.__all__)) == 105
    assert len(qt.__all__) == 20
    assert len(set(qt.__all__)) == 20
