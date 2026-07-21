from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from inspect import signature
from pathlib import Path
from typing import Protocol

try:
    from PySide6.QtCore import QObject, Qt, Signal
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import (
    CloseProjectCommandPayload,
    CommandContinuationKind,
    CommandDialogCancelledPayload,
    CommandDialogKind,
    CommandDialogRequest,
    CommandId,
    CommandPayload,
    CommandResult,
    CommandResultStatus,
    DocumentDirtyAction,
    ExitApplicationCommandPayload,
    ExitExportAction,
    ExportStartCommandPayload,
    NewProjectCommandPayload,
    OpenProjectCommandPayload,
    SaveAsCommandPayload,
)

from .command_dispatch import _QtCommandDispatchBridge


class _QtCommandDialogPort(Protocol):
    """Narrow typed boundary for the future native command dialogs."""

    def choose_new_project_target(self, suggested_path: Path | None) -> Path | None: ...

    def choose_open_project_path(self, suggested_path: Path | None) -> Path | None: ...

    def choose_save_as_target(self, suggested_path: Path | None) -> Path | None: ...

    def choose_export_target(self, suggested_path: Path | None) -> Path | None: ...

    def confirm_project_replace(self, path: Path) -> bool: ...

    def confirm_export_replace(self, path: Path) -> bool: ...

    def choose_dirty_action(
        self,
        command_id: CommandId,
        project_revision: int,
    ) -> DocumentDirtyAction | None: ...

    def choose_exit_export_action(
        self,
        export_job_id: str,
    ) -> ExitExportAction | None: ...


class _QtCommandModalState(QObject):
    """Pure Qt modal observation for command-state projection only."""

    changed = Signal(bool)

    def __init__(self, *, parent: QObject | None = None) -> None:
        if parent is not None and not isinstance(parent, QObject):
            raise TypeError("parent must be a QObject or None")
        super().__init__(parent)
        self._active = False

    @property
    def active(self) -> bool:
        return self._active

    def set_active(self, active: bool) -> None:
        if not isinstance(active, bool):
            raise TypeError("active must be a bool")
        if active is self._active:
            return
        self._active = active
        self.changed.emit(active)


@dataclass(frozen=True, slots=True)
class _QtCommandDialogTransaction:
    """Only the user intent needed to merge fixed command dialog branches."""

    command_id: CommandId
    new_target: Path | None = None
    new_replace_existing: bool | None = None
    open_path: Path | None = None
    exit_export_action: ExitExportAction | None = None
    exit_export_job_id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.command_id, CommandId):
            raise TypeError("command_id must be a CommandId")
        if self.new_target is not None:
            _validate_project_target(self.new_target, "new_target")
        if (self.new_target is None) != (self.new_replace_existing is None):
            raise ValueError("new target and replace intent must coexist")
        if self.new_replace_existing is not None and not isinstance(
            self.new_replace_existing,
            bool,
        ):
            raise TypeError("new_replace_existing must be a bool or None")
        if self.open_path is not None:
            _validate_open_path(self.open_path, "open_path")
        if self.exit_export_action is not None and not isinstance(
            self.exit_export_action,
            ExitExportAction,
        ):
            raise TypeError(
                "exit_export_action must be an ExitExportAction or None"
            )
        if self.exit_export_job_id is not None:
            _validate_identity(self.exit_export_job_id, "exit_export_job_id")
        if (self.exit_export_action is None) != (
            self.exit_export_job_id is None
        ):
            raise ValueError("exit export action and job id must coexist")


@dataclass(frozen=True, slots=True)
class _QtQueuedCommandResult:
    result: CommandResult
    from_driver_dispatch: bool

    def __post_init__(self) -> None:
        if not isinstance(self.result, CommandResult):
            raise TypeError("result must be a CommandResult")
        if not isinstance(self.from_driver_dispatch, bool):
            raise TypeError("from_driver_dispatch must be a bool")


_DIALOG_COMMAND_IDS = {
    CommandDialogKind.NEW_PROJECT_TARGET: frozenset({CommandId.DOCUMENT_NEW}),
    CommandDialogKind.OPEN_PROJECT_PATH: frozenset({CommandId.DOCUMENT_OPEN}),
    CommandDialogKind.SAVE_AS_TARGET: frozenset(
        {
            CommandId.DOCUMENT_SAVE,
            CommandId.DOCUMENT_SAVE_AS,
            CommandId.DOCUMENT_NEW,
            CommandId.DOCUMENT_OPEN,
            CommandId.DOCUMENT_CLOSE,
            CommandId.APPLICATION_EXIT,
        }
    ),
    CommandDialogKind.DOCUMENT_DIRTY: frozenset(
        {
            CommandId.DOCUMENT_NEW,
            CommandId.DOCUMENT_OPEN,
            CommandId.DOCUMENT_CLOSE,
            CommandId.APPLICATION_EXIT,
        }
    ),
    CommandDialogKind.EXIT_EXPORT: frozenset({CommandId.APPLICATION_EXIT}),
    CommandDialogKind.EXPORT_TARGET: frozenset({CommandId.EXPORT_START}),
}

_REINVOKE_COMMAND_IDS = frozenset(
    {
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_OPEN,
        CommandId.DOCUMENT_CLOSE,
        CommandId.APPLICATION_EXIT,
    }
)


class _QtCommandResultDriver(QObject):
    """Consume typed dialog/reinvoke results without owning command truth."""

    result_ready = Signal(object)
    _queued_result_ready = Signal(object)

    def __init__(
        self,
        *,
        bridge: _QtCommandDispatchBridge,
        dialog_port: _QtCommandDialogPort,
        modal_state: _QtCommandModalState,
        target_exists: Callable[[Path], bool],
        parent: QObject | None = None,
    ) -> None:
        if parent is not None and not isinstance(parent, QObject):
            raise TypeError("parent must be a QObject or None")
        if not isinstance(bridge, _QtCommandDispatchBridge):
            raise TypeError("bridge must be a _QtCommandDispatchBridge")
        if not isinstance(modal_state, _QtCommandModalState):
            raise TypeError("modal_state must be a _QtCommandModalState")
        _validate_dialog_port(dialog_port)
        _validate_callable_accepts(
            target_exists,
            "target_exists",
            Path.cwd(),
        )
        super().__init__(parent)
        self._bridge = bridge
        self._dialog_port = dialog_port
        self._modal_state = modal_state
        self._target_exists = target_exists
        self._transaction: _QtCommandDialogTransaction | None = None
        self._driver_dispatch_depth = 0
        self._closed = False
        self._bridge_result_slot = self._on_bridge_result
        self._queued_result_slot = self._on_queued_result
        bridge.result_ready.connect(self._bridge_result_slot)
        self._queued_result_ready.connect(
            self._queued_result_slot,
            Qt.ConnectionType.QueuedConnection,
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._transaction = None
        _disconnect_signal(self._bridge.result_ready, self._bridge_result_slot)
        _disconnect_signal(self._queued_result_ready, self._queued_result_slot)

    def _on_bridge_result(self, result: object) -> None:
        self._ensure_open()
        if not isinstance(result, CommandResult):
            raise TypeError("bridge.result_ready must emit a CommandResult")
        self._queued_result_ready.emit(
            _QtQueuedCommandResult(
                result=result,
                from_driver_dispatch=self._driver_dispatch_depth > 0,
            )
        )

    def _on_queued_result(self, queued: object) -> None:
        self._ensure_open()
        if not isinstance(queued, _QtQueuedCommandResult):
            raise TypeError("queued command result has an invalid type")
        self._consume_result(queued)

    def _consume_result(self, queued: _QtQueuedCommandResult) -> None:
        result = queued.result
        if result.status is CommandResultStatus.DIALOG_REQUIRED:
            self._consume_dialog_required(result, queued.from_driver_dispatch)
            return
        if result.status is CommandResultStatus.PENDING:
            continuation = result.continuation
            if continuation is None:
                raise ValueError("PENDING result requires a continuation")
            if continuation.kind is CommandContinuationKind.REINVOKE_COMMAND:
                self._consume_reinvoke(result, queued.from_driver_dispatch)
                return

        self._transaction = None
        self.result_ready.emit(result)

    def _consume_dialog_required(
        self,
        result: CommandResult,
        from_driver_dispatch: bool,
    ) -> None:
        request = result.dialog
        if request is None:
            raise ValueError("DIALOG_REQUIRED result requires a dialog request")
        if not isinstance(request, CommandDialogRequest):
            raise TypeError("DIALOG_REQUIRED dialog must be a CommandDialogRequest")
        if result.command_id is not request.command_id:
            raise ValueError("dialog command_id must match result command_id")
        _validate_dialog_request(request)

        transaction = self._transaction
        if transaction is None:
            if from_driver_dispatch:
                raise RuntimeError(
                    "driver dispatch returned a dialog without an active transaction"
                )
            transaction = _QtCommandDialogTransaction(request.command_id)
            self._transaction = transaction
        else:
            if not from_driver_dispatch:
                raise RuntimeError("a dialog transaction is already active")
            if transaction.command_id is not request.command_id:
                raise RuntimeError(
                    "dialog command_id does not match the active transaction"
                )

        self._route_dialog(request, transaction)

    def _consume_reinvoke(
        self,
        result: CommandResult,
        from_driver_dispatch: bool,
    ) -> None:
        continuation = result.continuation
        if continuation is None:
            raise ValueError("REINVOKE_COMMAND result requires a continuation")
        if continuation.kind is not CommandContinuationKind.REINVOKE_COMMAND:
            raise ValueError("result continuation is not REINVOKE_COMMAND")
        if result.command_id not in _REINVOKE_COMMAND_IDS:
            raise RuntimeError("REINVOKE_COMMAND is not valid for this command")
        if not from_driver_dispatch:
            raise RuntimeError(
                "REINVOKE_COMMAND must be produced by the active driver dispatch"
            )

        transaction = self._transaction
        if transaction is None:
            raise RuntimeError("REINVOKE_COMMAND has no active parent transaction")
        if transaction.command_id is not result.command_id:
            raise RuntimeError(
                "REINVOKE_COMMAND command_id does not match the active transaction"
            )

        command_id = result.command_id
        if command_id is CommandId.DOCUMENT_NEW:
            payload: CommandPayload = NewProjectCommandPayload(
                _transaction_new_target(transaction),
                _transaction_new_replace_existing(transaction),
            )
        elif command_id is CommandId.DOCUMENT_OPEN:
            payload = OpenProjectCommandPayload(_transaction_open_path(transaction))
        elif command_id is CommandId.DOCUMENT_CLOSE:
            payload = None
        elif command_id is CommandId.APPLICATION_EXIT:
            self._transaction = _QtCommandDialogTransaction(command_id)
            payload = None
        else:
            raise AssertionError("REINVOKE_COMMAND command is not implemented")

        self._dispatch_from_driver(command_id, payload)

    def _route_dialog(
        self,
        request: CommandDialogRequest,
        transaction: _QtCommandDialogTransaction,
    ) -> None:
        if request.command_id is not transaction.command_id:
            raise RuntimeError(
                "dialog command_id does not match the active transaction"
            )

        kind = request.dialog_kind
        if kind is CommandDialogKind.NEW_PROJECT_TARGET:
            self._route_new_project_target(request, transaction)
            return
        if kind is CommandDialogKind.OPEN_PROJECT_PATH:
            self._route_open_project_path(request, transaction)
            return
        if kind is CommandDialogKind.SAVE_AS_TARGET:
            self._route_save_as_target(request, transaction)
            return
        if kind is CommandDialogKind.DOCUMENT_DIRTY:
            self._route_document_dirty(request, transaction)
            return
        if kind is CommandDialogKind.EXIT_EXPORT:
            self._route_exit_export(request, transaction)
            return
        if kind is CommandDialogKind.EXPORT_TARGET:
            self._route_export_target(request, transaction)
            return
        raise AssertionError("CommandDialogKind has no driver route")

    def _route_new_project_target(
        self,
        request: CommandDialogRequest,
        transaction: _QtCommandDialogTransaction,
    ) -> None:
        if transaction.command_id is not CommandId.DOCUMENT_NEW:
            raise RuntimeError("NEW_PROJECT_TARGET has an impossible command")
        if transaction.new_target is not None:
            raise RuntimeError("NEW_PROJECT_TARGET cannot follow a selected target")

        selected = self._run_modal_dialog(
            lambda: self._dialog_port.choose_new_project_target(
                request.suggested_path
            )
        )
        if selected is None:
            self._dispatch_cancel(request)
            return
        target = _require_project_target(selected, "choose_new_project_target")
        replace_existing = self._project_replace_intent(request, target)
        if replace_existing is None:
            return
        self._transaction = _QtCommandDialogTransaction(
            command_id=transaction.command_id,
            new_target=target,
            new_replace_existing=replace_existing,
            open_path=transaction.open_path,
            exit_export_action=transaction.exit_export_action,
            exit_export_job_id=transaction.exit_export_job_id,
        )
        self._dispatch_from_driver(
            request.command_id,
            NewProjectCommandPayload(target, replace_existing),
        )

    def _route_open_project_path(
        self,
        request: CommandDialogRequest,
        transaction: _QtCommandDialogTransaction,
    ) -> None:
        if transaction.command_id is not CommandId.DOCUMENT_OPEN:
            raise RuntimeError("OPEN_PROJECT_PATH has an impossible command")
        if transaction.open_path is not None:
            raise RuntimeError("OPEN_PROJECT_PATH cannot follow a selected path")

        selected = self._run_modal_dialog(
            lambda: self._dialog_port.choose_open_project_path(
                request.suggested_path
            )
        )
        if selected is None:
            self._dispatch_cancel(request)
            return
        path = _require_open_path(selected, "choose_open_project_path")
        self._transaction = _QtCommandDialogTransaction(
            command_id=transaction.command_id,
            new_target=transaction.new_target,
            new_replace_existing=transaction.new_replace_existing,
            open_path=path,
            exit_export_action=transaction.exit_export_action,
            exit_export_job_id=transaction.exit_export_job_id,
        )
        self._dispatch_from_driver(
            request.command_id,
            OpenProjectCommandPayload(path),
        )

    def _route_save_as_target(
        self,
        request: CommandDialogRequest,
        transaction: _QtCommandDialogTransaction,
    ) -> None:
        revision = _request_project_revision(request, "SAVE_AS_TARGET")
        if request.command_id is CommandId.DOCUMENT_NEW:
            _transaction_new_target(transaction)
            _transaction_new_replace_existing(transaction)
        elif request.command_id is CommandId.DOCUMENT_OPEN:
            _transaction_open_path(transaction)

        selected = self._run_modal_dialog(
            lambda: self._dialog_port.choose_save_as_target(request.suggested_path)
        )
        if selected is None:
            self._dispatch_cancel(request)
            return
        target = _require_project_target(selected, "choose_save_as_target")
        replace_existing = self._project_replace_intent(request, target)
        if replace_existing is None:
            return
        self._dispatch_from_driver(
            request.command_id,
            SaveAsCommandPayload(
                target=target,
                replace_existing=replace_existing,
                source_project_revision=revision,
            ),
        )

    def _route_document_dirty(
        self,
        request: CommandDialogRequest,
        transaction: _QtCommandDialogTransaction,
    ) -> None:
        revision = _request_project_revision(request, "DOCUMENT_DIRTY")
        self._validate_dirty_parent(transaction)
        selected = self._run_modal_dialog(
            lambda: self._dialog_port.choose_dirty_action(
                request.command_id,
                revision,
            )
        )
        if selected is None:
            self._dispatch_cancel(request)
            return
        if not isinstance(selected, DocumentDirtyAction):
            raise TypeError(
                "choose_dirty_action must return a DocumentDirtyAction or None"
            )
        payload = self._dirty_payload(transaction, revision, selected)
        self._dispatch_from_driver(request.command_id, payload)

    def _route_exit_export(
        self,
        request: CommandDialogRequest,
        transaction: _QtCommandDialogTransaction,
    ) -> None:
        if transaction.command_id is not CommandId.APPLICATION_EXIT:
            raise RuntimeError("EXIT_EXPORT has an impossible command")
        export_job_id = _request_export_job_id(request)
        selected = self._run_modal_dialog(
            lambda: self._dialog_port.choose_exit_export_action(export_job_id)
        )
        if selected is None:
            self._dispatch_cancel(request)
            return
        if not isinstance(selected, ExitExportAction):
            raise TypeError(
                "choose_exit_export_action must return an ExitExportAction or None"
            )
        self._transaction = _QtCommandDialogTransaction(
            command_id=transaction.command_id,
            new_target=transaction.new_target,
            new_replace_existing=transaction.new_replace_existing,
            open_path=transaction.open_path,
            exit_export_action=selected,
            exit_export_job_id=export_job_id,
        )
        self._dispatch_from_driver(
            request.command_id,
            ExitApplicationCommandPayload(
                active_export_action=selected,
                active_export_job_id=export_job_id,
            ),
        )

    def _route_export_target(
        self,
        request: CommandDialogRequest,
        transaction: _QtCommandDialogTransaction,
    ) -> None:
        if transaction.command_id is not CommandId.EXPORT_START:
            raise RuntimeError("EXPORT_TARGET has an impossible command")
        selected = self._run_modal_dialog(
            lambda: self._dialog_port.choose_export_target(request.suggested_path)
        )
        if selected is None:
            self._dispatch_cancel(request)
            return
        target = _require_export_target(selected, "choose_export_target")
        replace_existing = self._export_replace_intent(request, target)
        if replace_existing is None:
            return
        self._dispatch_from_driver(
            request.command_id,
            ExportStartCommandPayload(
                target=target,
                replace_existing=replace_existing,
            ),
        )

    def _validate_dirty_parent(
        self,
        transaction: _QtCommandDialogTransaction,
    ) -> None:
        command_id = transaction.command_id
        if command_id is CommandId.DOCUMENT_NEW:
            _transaction_new_target(transaction)
            _transaction_new_replace_existing(transaction)
            return
        if command_id is CommandId.DOCUMENT_OPEN:
            _transaction_open_path(transaction)
            return
        if command_id in {
            CommandId.DOCUMENT_CLOSE,
            CommandId.APPLICATION_EXIT,
        }:
            return
        raise RuntimeError("DOCUMENT_DIRTY has an impossible command")

    def _dirty_payload(
        self,
        transaction: _QtCommandDialogTransaction,
        revision: int,
        action: DocumentDirtyAction,
    ) -> CommandPayload:
        command_id = transaction.command_id
        if command_id is CommandId.DOCUMENT_NEW:
            return NewProjectCommandPayload(
                target=_transaction_new_target(transaction),
                replace_existing=_transaction_new_replace_existing(transaction),
                dirty_action=action,
                dirty_project_revision=revision,
            )
        if command_id is CommandId.DOCUMENT_OPEN:
            return OpenProjectCommandPayload(
                path=_transaction_open_path(transaction),
                dirty_action=action,
                dirty_project_revision=revision,
            )
        if command_id is CommandId.DOCUMENT_CLOSE:
            return CloseProjectCommandPayload(
                dirty_action=action,
                dirty_project_revision=revision,
            )
        if command_id is CommandId.APPLICATION_EXIT:
            return ExitApplicationCommandPayload(
                dirty_action=action,
                dirty_project_revision=revision,
                active_export_action=transaction.exit_export_action,
                active_export_job_id=transaction.exit_export_job_id,
            )
        raise AssertionError("DOCUMENT_DIRTY command is not implemented")

    def _project_replace_intent(
        self,
        request: CommandDialogRequest,
        target: Path,
    ) -> bool | None:
        if not self._target_exists_for(target):
            return False
        confirmed = self._run_modal_dialog(
            lambda: self._dialog_port.confirm_project_replace(target)
        )
        if not isinstance(confirmed, bool):
            raise TypeError("confirm_project_replace must return a bool")
        if not confirmed:
            self._dispatch_cancel(request)
            return None
        return True

    def _export_replace_intent(
        self,
        request: CommandDialogRequest,
        target: Path,
    ) -> bool | None:
        if not self._target_exists_for(target):
            return False
        confirmed = self._run_modal_dialog(
            lambda: self._dialog_port.confirm_export_replace(target)
        )
        if not isinstance(confirmed, bool):
            raise TypeError("confirm_export_replace must return a bool")
        if not confirmed:
            self._dispatch_cancel(request)
            return None
        return True

    def _target_exists_for(self, target: Path) -> bool:
        exists = self._target_exists(target)
        if not isinstance(exists, bool):
            raise TypeError("target_exists must return a bool")
        return exists

    def _dispatch_cancel(self, request: CommandDialogRequest) -> None:
        self._dispatch_from_driver(
            request.command_id,
            CommandDialogCancelledPayload(request.dialog_kind),
        )

    def _dispatch_from_driver(
        self,
        command_id: CommandId,
        payload: CommandPayload,
    ) -> None:
        self._ensure_open()
        self._driver_dispatch_depth += 1
        try:
            self._bridge.dispatch(command_id, payload)
        finally:
            self._driver_dispatch_depth -= 1

    def _run_modal_dialog(self, callback: Callable[[], object]) -> object:
        self._ensure_open()
        self._modal_state.set_active(True)
        try:
            self._bridge.refresh()
            value = callback()
        except BaseException:
            self._restore_modal_after_failure()
            raise

        self._modal_state.set_active(False)
        self._bridge.refresh()
        return value

    def _restore_modal_after_failure(self) -> None:
        try:
            self._modal_state.set_active(False)
        finally:
            try:
                self._bridge.refresh()
            except BaseException:
                pass

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("_QtCommandResultDriver is closed")


def _validate_dialog_port(dialog_port: object) -> None:
    methods = (
        ("choose_new_project_target", (None,)),
        ("choose_open_project_path", (None,)),
        ("choose_save_as_target", (None,)),
        ("choose_export_target", (None,)),
        ("confirm_project_replace", (Path.cwd(),)),
        ("confirm_export_replace", (Path.cwd(),)),
        ("choose_dirty_action", (CommandId.DOCUMENT_NEW, 0)),
        ("choose_exit_export_action", ("job-1",)),
    )
    for name, arguments in methods:
        _validate_callable_accepts(
            getattr(dialog_port, name, None),
            f"dialog_port.{name}",
            *arguments,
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


def _validate_dialog_request(request: CommandDialogRequest) -> None:
    if request.command_id not in _DIALOG_COMMAND_IDS[request.dialog_kind]:
        raise ValueError("dialog kind has an impossible command_id")
    kind = request.dialog_kind
    if kind in {
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandDialogKind.OPEN_PROJECT_PATH,
        CommandDialogKind.EXPORT_TARGET,
    }:
        if (
            request.document_project_revision is not None
            or request.export_job_id is not None
        ):
            raise ValueError("target/path dialog has invalid request fields")
        return
    if kind is CommandDialogKind.SAVE_AS_TARGET:
        _request_project_revision(request, "SAVE_AS_TARGET")
        if request.export_job_id is not None:
            raise ValueError("SAVE_AS_TARGET has an invalid export job id")
        return
    if kind is CommandDialogKind.DOCUMENT_DIRTY:
        _request_project_revision(request, "DOCUMENT_DIRTY")
        if request.suggested_path is not None or request.export_job_id is not None:
            raise ValueError("DOCUMENT_DIRTY has invalid request fields")
        return
    if kind is CommandDialogKind.EXIT_EXPORT:
        _request_export_job_id(request)
        if (
            request.suggested_path is not None
            or request.document_project_revision is not None
        ):
            raise ValueError("EXIT_EXPORT has invalid request fields")
        return
    raise AssertionError("CommandDialogKind has no request validation")


def _request_project_revision(request: CommandDialogRequest, field: str) -> int:
    revision = request.document_project_revision
    if isinstance(revision, bool) or not isinstance(revision, int):
        raise ValueError(f"{field} requires a document_project_revision")
    if revision < 0:
        raise ValueError(f"{field} document_project_revision must be non-negative")
    return revision


def _request_export_job_id(request: CommandDialogRequest) -> str:
    export_job_id = request.export_job_id
    if not isinstance(export_job_id, str) or not export_job_id.strip():
        raise ValueError("EXIT_EXPORT requires an export_job_id")
    return export_job_id


def _transaction_new_target(transaction: _QtCommandDialogTransaction) -> Path:
    target = transaction.new_target
    if target is None:
        raise RuntimeError("New transaction has no selected target")
    return target


def _transaction_new_replace_existing(
    transaction: _QtCommandDialogTransaction,
) -> bool:
    replace_existing = transaction.new_replace_existing
    if not isinstance(replace_existing, bool):
        raise RuntimeError("New transaction has no replace intent")
    return replace_existing


def _transaction_open_path(transaction: _QtCommandDialogTransaction) -> Path:
    path = transaction.open_path
    if path is None:
        raise RuntimeError("Open transaction has no selected path")
    return path


def _require_project_target(value: object, field: str) -> Path:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must return a Path or None")
    _validate_project_target(value, field)
    return value


def _require_open_path(value: object, field: str) -> Path:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must return a Path or None")
    _validate_open_path(value, field)
    return value


def _require_export_target(value: object, field: str) -> Path:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must return a Path or None")
    _validate_export_target(value, field)
    return value


def _validate_project_target(value: Path, field: str) -> None:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must be a Path")
    if not value.is_absolute():
        raise ValueError(f"{field} must be absolute")
    if not value.name.endswith(".movix"):
        raise ValueError(f"{field} must use the .movix extension")


def _validate_open_path(value: Path, field: str) -> None:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must be a Path")
    if not value.is_absolute():
        raise ValueError(f"{field} must be absolute")


def _validate_export_target(value: Path, field: str) -> None:
    if not isinstance(value, Path):
        raise TypeError(f"{field} must be a Path")
    if not value.is_absolute():
        raise ValueError(f"{field} must be absolute")
    if not value.name.endswith(".mp4"):
        raise ValueError(f"{field} must use the .mp4 extension")


def _validate_identity(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")


def _disconnect_signal(signal: object, slot: object) -> None:
    try:
        signal.disconnect(slot)  # type: ignore[union-attr]
    except (RuntimeError, TypeError):
        pass
