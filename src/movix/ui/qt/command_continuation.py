from __future__ import annotations

try:
    from PySide6.QtCore import QObject, QTimer, Signal
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    CommandContinuationKind,
    CommandId,
    CommandInvocation,
    CommandResult,
    CommandResultStatus,
    CommandRouter,
    CommandStateSnapshot,
)

from .command_actions import _QtCommandActionRegistry
from .command_result_driver import _QtCommandResultDriver


_CONTINUATION_INTERVAL_MS = 50
_DOCUMENT_CONTINUATION_KINDS = frozenset(
    {
        CommandContinuationKind.DOCUMENT_SWITCH,
        CommandContinuationKind.CLOSE_PROJECT,
        CommandContinuationKind.EXIT_APPLICATION,
    }
)


class _QtCommandContinuationDriver(QObject):
    """Drive one Router-owned document continuation without blocking Qt."""

    result_ready = Signal(object)

    def __init__(
        self,
        *,
        result_driver: _QtCommandResultDriver,
        router: CommandRouter,
        registry: _QtCommandActionRegistry,
        parent: QObject | None = None,
    ) -> None:
        if parent is not None and not isinstance(parent, QObject):
            raise TypeError("parent must be a QObject or None")
        if not isinstance(result_driver, _QtCommandResultDriver):
            raise TypeError("result_driver must be a _QtCommandResultDriver")
        if not isinstance(router, CommandRouter):
            raise TypeError("router must be a CommandRouter")
        if not isinstance(registry, _QtCommandActionRegistry):
            raise TypeError("registry must be a _QtCommandActionRegistry")
        super().__init__(parent)
        self._result_driver = result_driver
        self._router = router
        self._registry = registry
        self._active_command_id: CommandId | None = None
        self._active_continuation_id: str | None = None
        self._closed = False
        self._result_slot = self._on_result_ready
        self._timeout_slot = self._on_timeout
        self._timer = QTimer(self)
        self._timer.setInterval(_CONTINUATION_INTERVAL_MS)
        self._timer.timeout.connect(self._timeout_slot)
        result_driver.result_ready.connect(self._result_slot)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._clear_active_continuation()
        _disconnect_signal(self._result_driver.result_ready, self._result_slot)
        _disconnect_signal(self._timer.timeout, self._timeout_slot)

    def _on_result_ready(self, result: object) -> None:
        if self._closed:
            return
        if not isinstance(result, CommandResult):
            raise TypeError("result_driver.result_ready must emit a CommandResult")
        if _is_document_pending(result):
            self._install_document_continuation(result)
        self.result_ready.emit(result)

    def _install_document_continuation(self, result: CommandResult) -> None:
        continuation = result.continuation
        if continuation is None:
            raise ValueError("document PENDING result requires a continuation")
        continuation_id = continuation.continuation_id
        if not continuation_id:
            return

        active_id = self._active_continuation_id
        if active_id is None:
            if self._active_command_id is not None:
                raise RuntimeError("document continuation correlation is inconsistent")
            self._active_command_id = result.command_id
            self._active_continuation_id = continuation_id
            self._timer.start()
            return
        if active_id != continuation_id:
            raise RuntimeError(
                "a different document continuation is already active"
            )
        if self._active_command_id is not result.command_id:
            raise RuntimeError(
                "the active document token is bound to a different command"
            )

    def _on_timeout(self) -> None:
        if self._closed:
            return
        command_id = self._active_command_id
        continuation_id = self._active_continuation_id
        if command_id is None or continuation_id is None:
            self._clear_active_continuation()
            return

        snapshot = self._router.snapshot()
        if not isinstance(snapshot, CommandStateSnapshot):
            raise TypeError("router.snapshot() must return CommandStateSnapshot")
        self._registry.apply_snapshot(snapshot)
        invocation = CommandInvocation(
            command_id=command_id,
            session_id=snapshot.session_id,
            document_revision=snapshot.document_revision,
            command_revision=snapshot.command_revision,
            payload=None,
            continuation_id=continuation_id,
        )
        result = self._router.continue_pending(invocation)
        if not isinstance(result, CommandResult):
            raise TypeError("router.continue_pending() must return CommandResult")
        if result.command_id is not command_id:
            self._clear_active_continuation()
            raise ValueError(
                "router.continue_pending() result command_id must match invocation"
            )

        if not _keeps_active_continuation(result, continuation_id):
            self._clear_active_continuation()
        self._registry.apply_snapshot(result.snapshot)
        self.result_ready.emit(result)

    def _clear_active_continuation(self) -> None:
        self._timer.stop()
        self._active_command_id = None
        self._active_continuation_id = None


def _is_document_pending(result: CommandResult) -> bool:
    if result.status is not CommandResultStatus.PENDING:
        return False
    continuation = result.continuation
    return (
        continuation is not None
        and continuation.kind in _DOCUMENT_CONTINUATION_KINDS
        and bool(continuation.continuation_id)
    )


def _keeps_active_continuation(
    result: CommandResult,
    continuation_id: str,
) -> bool:
    if result.status is CommandResultStatus.COMMAND_STATE_STALE:
        return True
    if result.status is not CommandResultStatus.PENDING:
        return False
    continuation = result.continuation
    return (
        continuation is not None
        and continuation.kind in _DOCUMENT_CONTINUATION_KINDS
        and continuation.continuation_id == continuation_id
    )


def _disconnect_signal(signal: object, slot: object) -> None:
    try:
        signal.disconnect(slot)  # type: ignore[union-attr]
    except (RuntimeError, TypeError):
        pass
