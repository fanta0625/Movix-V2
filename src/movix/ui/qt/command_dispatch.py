from __future__ import annotations

try:
    from PySide6.QtCore import QObject, Signal
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    CommandId,
    CommandInvocation,
    CommandPayload,
    CommandResult,
    CommandRouter,
    CommandStateSnapshot,
)

from .command_actions import _QtCommandActionRegistry


class _QtCommandDispatchBridge(QObject):
    """Dispatch one fresh Router invocation for each registry QAction trigger."""

    result_ready = Signal(object)

    def __init__(
        self,
        *,
        router: CommandRouter,
        registry: _QtCommandActionRegistry,
        parent: QObject | None = None,
    ) -> None:
        if parent is not None and not isinstance(parent, QObject):
            raise TypeError("parent must be a QObject or None")
        if not isinstance(router, CommandRouter):
            raise TypeError("router must be a CommandRouter")
        if not isinstance(registry, _QtCommandActionRegistry):
            raise TypeError("registry must be a _QtCommandActionRegistry")
        super().__init__(parent)
        self._router = router
        self._registry = registry
        self._closed = False
        self._command_trigger_slot = self._on_command_triggered
        registry.command_triggered.connect(self._command_trigger_slot)

    def refresh(self) -> CommandStateSnapshot:
        """Project one fresh Router snapshot onto the existing QAction registry."""

        self._ensure_open()
        snapshot = self._router.snapshot()
        if not isinstance(snapshot, CommandStateSnapshot):
            raise TypeError("router.snapshot() must return CommandStateSnapshot")
        self._registry.apply_snapshot(snapshot)
        return snapshot

    def dispatch(
        self,
        command_id: CommandId,
        payload: CommandPayload = None,
    ) -> CommandResult:
        """Run one normal Router dispatch from a newly observed snapshot."""

        self._ensure_open()
        if not isinstance(command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        snapshot = self.refresh()
        invocation = CommandInvocation(
            command_id=command_id,
            session_id=snapshot.session_id,
            document_revision=snapshot.document_revision,
            command_revision=snapshot.command_revision,
            payload=payload,
            continuation_id=None,
        )
        result = self._router.dispatch(invocation)
        if not isinstance(result, CommandResult):
            raise TypeError("router.dispatch() must return CommandResult")
        if result.command_id is not command_id:
            raise ValueError(
                "router.dispatch() result command_id must match invocation"
            )
        if not isinstance(result.snapshot, CommandStateSnapshot):
            raise TypeError(
                "router.dispatch() result.snapshot must be a CommandStateSnapshot"
            )
        if result.snapshot.command_revision < snapshot.command_revision:
            raise ValueError(
                "router.dispatch() result snapshot command_revision must not decrease"
            )
        self._registry.apply_snapshot(result.snapshot)
        self.result_ready.emit(result)
        return result

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._registry.command_triggered.disconnect(self._command_trigger_slot)
        except (RuntimeError, TypeError):
            pass

    def _on_command_triggered(self, command_id: object) -> None:
        if self._closed:
            return
        if not isinstance(command_id, CommandId):
            raise TypeError("command_triggered must emit a CommandId")
        self.dispatch(command_id)

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("_QtCommandDispatchBridge is closed")
