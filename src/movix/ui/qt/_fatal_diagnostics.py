"""Private Qt adapter for fatal, otherwise-unhandled program exceptions."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from types import TracebackType

from PySide6.QtWidgets import QApplication as _QtApplication

from movix.app._local_diagnostics import _FatalExceptionInput


class _FatalDiagnosticsApplication(_QtApplication):
    """The sole QApplication subtype used to add the notify supplement."""

    def __init__(self, argv: list[str]) -> None:
        super().__init__(argv)
        self._fatal_diagnostics_bridge: _FatalDiagnosticsBridge | None = None

    def _install_fatal_diagnostics_bridge(self, bridge: _FatalDiagnosticsBridge) -> None:
        if self._fatal_diagnostics_bridge is not None:
            raise RuntimeError("fatal diagnostics bridge is already installed")
        self._fatal_diagnostics_bridge = bridge

    def _remove_fatal_diagnostics_bridge(self, bridge: _FatalDiagnosticsBridge) -> None:
        if self._fatal_diagnostics_bridge is not bridge:
            raise RuntimeError("fatal diagnostics bridge is not installed")
        self._fatal_diagnostics_bridge = None

    def notify(self, receiver: object, event: object) -> bool:
        try:
            return super().notify(receiver, event)
        except BaseException as error:
            bridge = self._fatal_diagnostics_bridge
            if bridge is not None:
                bridge._handle_exception(type(error), error.__traceback__, error)
            raise


class _FatalDiagnosticsBridge:
    """Install one hook route and force termination after a bounded dispatch."""

    def __init__(
        self,
        application: _FatalDiagnosticsApplication,
        diagnostics_runtime: object,
        *,
        terminator: Callable[[int], object] = os._exit,
    ) -> None:
        self._application = application
        self._diagnostics_runtime = diagnostics_runtime
        self._terminator = terminator
        self._fatal_latched = False
        self._installed = False
        self._termination_started = False
        self._previous_sys_excepthook: object | None = None
        self._sys_excepthook = self._handle_sys_excepthook

    def install(self) -> None:
        if self._installed:
            raise RuntimeError("fatal diagnostics bridge is already installed")
        self._previous_sys_excepthook = sys.excepthook
        sys.excepthook = self._sys_excepthook
        try:
            self._application._install_fatal_diagnostics_bridge(self)
        except BaseException:
            try:
                self._application._remove_fatal_diagnostics_bridge(self)
            except BaseException:
                pass
            finally:
                sys.excepthook = self._previous_sys_excepthook
            raise
        self._installed = True

    def remove(self) -> None:
        if not self._installed:
            return
        self._application._remove_fatal_diagnostics_bridge(self)
        sys.excepthook = self._previous_sys_excepthook
        self._installed = False

    def _handle_sys_excepthook(
        self,
        exception_type: type[BaseException],
        exception_value: BaseException,
        traceback: TracebackType | None,
    ) -> None:
        self._handle_exception(exception_type, traceback, exception_value)

    def _handle_exception(
        self,
        exception_type: type[BaseException],
        traceback: TracebackType | None,
        exception: BaseException | None = None,
    ) -> None:
        if self._fatal_latched:
            return
        self._fatal_latched = True
        try:
            fatal_input = _FatalExceptionInput(
                exception_type=exception_type,
                traceback=traceback,
                exception=exception,
            )
            self._diagnostics_runtime._record_fatal_exception(fatal_input)
        except BaseException:
            pass
        self._force_terminate()

    def _force_terminate(self) -> None:
        if self._termination_started:
            return
        self._termination_started = True
        self._terminator(1)
        os._exit(1)


def _install_fatal_diagnostics_bridge(
    application: _FatalDiagnosticsApplication,
    diagnostics_runtime: object,
) -> _FatalDiagnosticsBridge:
    bridge = _FatalDiagnosticsBridge(application, diagnostics_runtime)
    bridge.install()
    return bridge
