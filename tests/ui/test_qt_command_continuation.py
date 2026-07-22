from __future__ import annotations

import importlib.util
import os
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import pytest

import movix.app as app
from movix.app import (
    CommandContinuation,
    CommandContinuationKind,
    CommandId,
    CommandInvocation,
    CommandOwnerError,
    CommandResult,
    CommandResultStatus,
    CommandRouter,
    CommandState,
    CommandStateSnapshot,
)


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


_PRODUCT_COMMAND_IDS = frozenset(
    {
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_OPEN,
        CommandId.DOCUMENT_CLOSE,
        CommandId.DOCUMENT_SAVE,
        CommandId.DOCUMENT_SAVE_AS,
        CommandId.APPLICATION_EXIT,
        CommandId.EDIT_UNDO,
        CommandId.EDIT_REDO,
        CommandId.EDIT_SPLIT,
        CommandId.EDIT_DELETE,
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.PLAYBACK_BEGIN,
        CommandId.PLAYBACK_RETRY,
        CommandId.EXPORT_OPEN_PANEL,
        CommandId.EXPORT_START,
        CommandId.EXPORT_CANCEL,
        CommandId.EXPORT_RETRY,
        CommandId.EXPORT_OPEN_OUTPUT,
        CommandId.HELP_ABOUT,
    }
)
_CHECKABLE_COMMAND_IDS = frozenset(
    {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.EXPORT_OPEN_PANEL,
    }
)


class _RecordingRouter(CommandRouter):
    def __init__(
        self,
        *,
        snapshots: tuple[object, ...] = (),
        dispatch_results: tuple[object, ...] = (),
        continuation_results: tuple[object, ...] = (),
        on_continue: Callable[[CommandInvocation], None] | None = None,
    ) -> None:
        self._snapshots = deque(snapshots)
        self._dispatch_results = deque(dispatch_results)
        self._continuation_results = deque(continuation_results)
        self._on_continue = on_continue
        self.snapshot_calls = 0
        self.dispatch_calls = 0
        self.continue_pending_calls = 0
        self.dispatch_invocations: list[CommandInvocation] = []
        self.continuation_invocations: list[CommandInvocation] = []

    def snapshot(self) -> object:
        self.snapshot_calls += 1
        if not self._snapshots:
            raise AssertionError("snapshot() was called more often than expected")
        value = self._snapshots.popleft()
        if isinstance(value, BaseException):
            raise value
        return value

    def dispatch(self, invocation: CommandInvocation) -> object:
        self.dispatch_calls += 1
        self.dispatch_invocations.append(invocation)
        if not self._dispatch_results:
            raise AssertionError("dispatch() was called more often than expected")
        value = self._dispatch_results.popleft()
        if isinstance(value, BaseException):
            raise value
        return value

    def continue_pending(self, invocation: CommandInvocation) -> object:
        self.continue_pending_calls += 1
        self.continuation_invocations.append(invocation)
        if self._on_continue is not None:
            self._on_continue(invocation)
        if not self._continuation_results:
            raise AssertionError(
                "continue_pending() was called more often than expected"
            )
        value = self._continuation_results.popleft()
        if isinstance(value, BaseException):
            raise value
        return value


class _UnusedDialogPort:
    def _unexpected(self) -> None:
        raise AssertionError("the continuation driver must not open a dialog")

    def choose_new_project_target(self, suggested_path: Path | None) -> Path | None:
        self._unexpected()

    def choose_open_project_path(self, suggested_path: Path | None) -> Path | None:
        self._unexpected()

    def choose_save_as_target(self, suggested_path: Path | None) -> Path | None:
        self._unexpected()

    def choose_export_target(self, suggested_path: Path | None) -> Path | None:
        self._unexpected()

    def confirm_project_replace(self, path: Path) -> bool:
        self._unexpected()

    def confirm_export_replace(self, path: Path) -> bool:
        self._unexpected()

    def choose_dirty_action(
        self,
        command_id: CommandId,
        project_revision: int,
    ) -> app.DocumentDirtyAction | None:
        self._unexpected()

    def choose_exit_export_action(
        self,
        export_job_id: str,
    ) -> app.ExitExportAction | None:
        self._unexpected()


@dataclass(slots=True)
class _Harness:
    router: _RecordingRouter
    registry: Any
    bridge: Any
    result_driver: Any
    driver: Any


@pytest.fixture(scope="module")
def qt_app() -> Any:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def make_harness(qt_app: Any) -> Any:
    from movix.ui.qt.command_actions import _QtCommandActionRegistry
    from movix.ui.qt.command_continuation import _QtCommandContinuationDriver
    from movix.ui.qt.command_dispatch import _QtCommandDispatchBridge
    from movix.ui.qt.command_result_driver import (
        _QtCommandModalState,
        _QtCommandResultDriver,
    )

    harnesses: list[_Harness] = []

    def create(router: _RecordingRouter) -> _Harness:
        registry = _QtCommandActionRegistry()
        bridge = _QtCommandDispatchBridge(router=router, registry=registry)
        result_driver = _QtCommandResultDriver(
            bridge=bridge,
            dialog_port=_UnusedDialogPort(),
            modal_state=_QtCommandModalState(),
            target_exists=lambda _path: False,
        )
        driver = _QtCommandContinuationDriver(
            result_driver=result_driver,
            router=router,
            registry=registry,
        )
        harness = _Harness(router, registry, bridge, result_driver, driver)
        harnesses.append(harness)
        return harness

    try:
        yield create
    finally:
        for harness in reversed(harnesses):
            harness.driver.close()
            harness.result_driver.close()
            harness.bridge.close()
            harness.registry.close()
            harness.driver.deleteLater()
            harness.result_driver.deleteLater()
            harness.bridge.deleteLater()
            harness.registry.deleteLater()
        qt_app.processEvents()


def _snapshot(
    command_revision: int,
    *,
    session_id: str | None = "session-1",
    document_revision: int = 1,
    save_enabled: bool = True,
) -> CommandStateSnapshot:
    return CommandStateSnapshot(
        session_id=session_id,
        document_revision=document_revision,
        command_revision=command_revision,
        states=tuple(
            _command_state(command_id, save_enabled=save_enabled)
            for command_id in CommandId
        ),
    )


def _command_state(
    command_id: CommandId,
    *,
    save_enabled: bool,
) -> CommandState:
    if command_id not in _PRODUCT_COMMAND_IDS:
        return CommandState(
            command_id=command_id,
            enabled=False,
            reason_code=app.CommandReasonCode.FEATURE_UNAVAILABLE,
            user_text=None,
            visible=False,
            checked=None,
        )
    enabled = save_enabled if command_id is CommandId.DOCUMENT_SAVE else True
    return CommandState(
        command_id=command_id,
        enabled=enabled,
        reason_code=None if enabled else app.CommandReasonCode.DOCUMENT_CLEAN,
        user_text=None,
        visible=True,
        checked=False if command_id in _CHECKABLE_COMMAND_IDS else None,
    )


def _document_pending(
    kind: CommandContinuationKind,
    command_id: CommandId,
    token: str,
    snapshot: CommandStateSnapshot,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.PENDING,
        command_id,
        snapshot,
        continuation=CommandContinuation(
            kind,
            command_id,
            snapshot.session_id,
            token,
        ),
    )


def _stale(command_id: CommandId, snapshot: CommandStateSnapshot) -> CommandResult:
    return CommandResult(
        CommandResultStatus.COMMAND_STATE_STALE,
        command_id,
        snapshot,
        error=CommandOwnerError(
            "router",
            "command_state_stale",
            "Command state is stale",
        ),
    )


def _executed(command_id: CommandId, snapshot: CommandStateSnapshot) -> CommandResult:
    return CommandResult(CommandResultStatus.EXECUTED, command_id, snapshot)


def _emit_upstream(harness: _Harness, result: CommandResult) -> None:
    harness.result_driver.result_ready.emit(result)


def _pump(qt_app: Any) -> None:
    for _ in range(10):
        qt_app.processEvents()


@pytest.mark.parametrize(
    ("kind", "command_id"),
    (
        (CommandContinuationKind.DOCUMENT_SWITCH, CommandId.DOCUMENT_NEW),
        (CommandContinuationKind.CLOSE_PROJECT, CommandId.DOCUMENT_CLOSE),
        (CommandContinuationKind.EXIT_APPLICATION, CommandId.APPLICATION_EXIT),
    ),
    ids=("document-switch", "close-project", "exit-application"),
)
def test_three_document_continuations_install_one_owned_50ms_timer(
    make_harness: Any,
    kind: CommandContinuationKind,
    command_id: CommandId,
) -> None:
    from PySide6.QtCore import QTimer

    harness = make_harness(_RecordingRouter())
    result = _document_pending(kind, command_id, "document-token", _snapshot(1))
    downstream: list[object] = []
    harness.driver.result_ready.connect(downstream.append)

    _emit_upstream(harness, result)

    assert downstream == [result]
    assert harness.driver._active_command_id is command_id
    assert harness.driver._active_continuation_id == "document-token"
    assert harness.driver._timer.interval() == 50
    assert harness.driver._timer.isActive() is True
    assert harness.driver._timer.parent() is harness.driver
    assert harness.driver.findChildren(QTimer) == [harness.driver._timer]


def test_same_token_is_idempotent_and_different_token_fails_without_replacement(
    make_harness: Any,
) -> None:
    harness = make_harness(_RecordingRouter())
    snapshot = _snapshot(1)
    first = _document_pending(
        CommandContinuationKind.CLOSE_PROJECT,
        CommandId.DOCUMENT_CLOSE,
        "close-token",
        snapshot,
    )
    conflicting = _document_pending(
        CommandContinuationKind.CLOSE_PROJECT,
        CommandId.DOCUMENT_CLOSE,
        "other-token",
        snapshot,
    )
    downstream: list[object] = []
    harness.driver.result_ready.connect(downstream.append)

    harness.driver._on_result_ready(first)
    timer_id = harness.driver._timer.timerId()
    harness.driver._on_result_ready(first)

    assert downstream == [first, first]
    assert harness.driver._timer.timerId() == timer_id
    with pytest.raises(RuntimeError, match="different document continuation"):
        harness.driver._on_result_ready(conflicting)
    assert harness.driver._active_continuation_id == "close-token"
    assert harness.driver._timer.isActive() is True
    assert downstream == [first, first]


@pytest.mark.parametrize("result_kind", ("terminal", "reinvoke", "export-job"))
def test_results_without_a_document_token_do_not_start_the_timer(
    make_harness: Any,
    result_kind: str,
) -> None:
    snapshot = _snapshot(1)
    if result_kind == "terminal":
        result = _executed(CommandId.HELP_ABOUT, snapshot)
    elif result_kind == "reinvoke":
        result = CommandResult(
            CommandResultStatus.PENDING,
            CommandId.DOCUMENT_CLOSE,
            snapshot,
            continuation=CommandContinuation(
                CommandContinuationKind.REINVOKE_COMMAND,
                CommandId.DOCUMENT_CLOSE,
                snapshot.session_id,
            ),
        )
    else:
        result = CommandResult(
            CommandResultStatus.PENDING,
            CommandId.EXPORT_START,
            snapshot,
            continuation=CommandContinuation(
                CommandContinuationKind.EXPORT_JOB,
                CommandId.EXPORT_START,
                snapshot.session_id,
            ),
        )
    harness = make_harness(_RecordingRouter())
    downstream: list[object] = []
    harness.driver.result_ready.connect(downstream.append)

    _emit_upstream(harness, result)

    assert downstream == [result]
    assert harness.driver._active_command_id is None
    assert harness.driver._active_continuation_id is None
    assert harness.driver._timer.isActive() is False
    assert harness.router.continue_pending_calls == 0


def test_timeout_projects_before_and_after_one_latest_identity_continuation_call(
    make_harness: Any,
) -> None:
    initial_snapshot = _snapshot(
        1,
        session_id="old-session",
        document_revision=2,
    )
    latest_snapshot = _snapshot(
        2,
        session_id="latest-session",
        document_revision=17,
        save_enabled=False,
    )
    result_snapshot = _snapshot(
        3,
        session_id="latest-session",
        document_revision=18,
        save_enabled=True,
    )
    pending = _document_pending(
        CommandContinuationKind.DOCUMENT_SWITCH,
        CommandId.DOCUMENT_OPEN,
        "switch-token",
        result_snapshot,
    )
    holder: dict[str, _Harness] = {}
    observed_before_call: list[tuple[bool, str]] = []

    def observe_registry(_invocation: CommandInvocation) -> None:
        action = holder["harness"].registry.action_for(CommandId.DOCUMENT_SAVE)
        observed_before_call.append((action.isEnabled(), action.statusTip()))

    router = _RecordingRouter(
        snapshots=(latest_snapshot,),
        continuation_results=(pending,),
        on_continue=observe_registry,
    )
    harness = make_harness(router)
    holder["harness"] = harness
    initial = _document_pending(
        CommandContinuationKind.DOCUMENT_SWITCH,
        CommandId.DOCUMENT_OPEN,
        "switch-token",
        initial_snapshot,
    )
    observed_downstream: list[tuple[object, bool]] = []
    harness.driver.result_ready.connect(
        lambda result: observed_downstream.append(
            (
                result,
                harness.registry.action_for(CommandId.DOCUMENT_SAVE).isEnabled(),
            )
        )
    )
    _emit_upstream(harness, initial)

    harness.driver._on_timeout()

    assert router.snapshot_calls == 1
    assert router.continue_pending_calls == 1
    invocation = router.continuation_invocations[0]
    assert invocation.command_id is CommandId.DOCUMENT_OPEN
    assert invocation.session_id == "latest-session"
    assert invocation.document_revision == 17
    assert invocation.command_revision == 2
    assert invocation.payload is None
    assert invocation.continuation_id == "switch-token"
    assert observed_before_call == [(False, "工程没有需要保存的更改")]
    assert observed_downstream[-1] == (pending, True)
    assert harness.driver._active_continuation_id == "switch-token"
    assert harness.driver._timer.isActive() is True


@pytest.mark.parametrize("outcome", ("terminal", "owner-error", "invalid-correlation"))
def test_terminal_and_nonrecoverable_results_stop_and_clear_before_forwarding(
    make_harness: Any,
    outcome: str,
) -> None:
    result_snapshot = _snapshot(2)
    if outcome == "terminal":
        result = _executed(CommandId.DOCUMENT_CLOSE, result_snapshot)
    elif outcome == "owner-error":
        result = CommandResult(
            CommandResultStatus.OWNER_ERROR,
            CommandId.DOCUMENT_CLOSE,
            result_snapshot,
            error=CommandOwnerError(
                "document",
                "document_child_close_failed",
                "Child close failed",
            ),
        )
    else:
        result = CommandResult(
            CommandResultStatus.REJECTED,
            CommandId.DOCUMENT_CLOSE,
            result_snapshot,
            error=CommandOwnerError(
                "router",
                "command_continuation_invalid",
                "Continuation correlation is invalid",
            ),
        )
    router = _RecordingRouter(
        snapshots=(_snapshot(1),),
        continuation_results=(result,),
    )
    harness = make_harness(router)
    initial = _document_pending(
        CommandContinuationKind.CLOSE_PROJECT,
        CommandId.DOCUMENT_CLOSE,
        "close-token",
        _snapshot(0),
    )
    observed_active: list[object] = []
    harness.driver.result_ready.connect(
        lambda _result: observed_active.append(
            harness.driver._active_continuation_id
        )
    )
    _emit_upstream(harness, initial)

    harness.driver._on_timeout()
    harness.driver._on_timeout()

    assert router.continue_pending_calls == 1
    assert harness.driver._active_command_id is None
    assert harness.driver._active_continuation_id is None
    assert harness.driver._timer.isActive() is False
    assert observed_active == ["close-token", None]


def test_mismatched_pending_token_is_forwarded_as_invalid_and_stops(
    make_harness: Any,
) -> None:
    mismatched = _document_pending(
        CommandContinuationKind.CLOSE_PROJECT,
        CommandId.DOCUMENT_CLOSE,
        "wrong-token",
        _snapshot(2),
    )
    router = _RecordingRouter(
        snapshots=(_snapshot(1),),
        continuation_results=(mismatched,),
    )
    harness = make_harness(router)
    _emit_upstream(
        harness,
        _document_pending(
            CommandContinuationKind.CLOSE_PROJECT,
            CommandId.DOCUMENT_CLOSE,
            "live-token",
            _snapshot(0),
        ),
    )

    harness.driver._on_timeout()

    assert harness.driver._active_continuation_id is None
    assert harness.driver._timer.isActive() is False


def test_command_state_stale_keeps_token_and_next_tick_uses_new_identity(
    make_harness: Any,
) -> None:
    stale_result = _stale(
        CommandId.APPLICATION_EXIT,
        _snapshot(
            3,
            session_id="session-after-race",
            document_revision=6,
        ),
    )
    terminal = _executed(
        CommandId.APPLICATION_EXIT,
        _snapshot(
            5,
            session_id=None,
            document_revision=9,
        ),
    )
    router = _RecordingRouter(
        snapshots=(
            _snapshot(2, session_id="session-before-race", document_revision=5),
            _snapshot(4, session_id="session-after-race", document_revision=8),
        ),
        continuation_results=(stale_result, terminal),
    )
    harness = make_harness(router)
    initial = _document_pending(
        CommandContinuationKind.EXIT_APPLICATION,
        CommandId.APPLICATION_EXIT,
        "exit-token",
        _snapshot(1, session_id="old-result-session"),
    )
    downstream: list[object] = []
    harness.driver.result_ready.connect(downstream.append)
    _emit_upstream(harness, initial)

    harness.driver._on_timeout()

    assert harness.driver._active_continuation_id == "exit-token"
    assert harness.driver._timer.isActive() is True
    assert router.continuation_invocations[0].session_id == "session-before-race"
    assert router.continuation_invocations[0].document_revision == 5
    assert router.continuation_invocations[0].command_revision == 2

    harness.driver._on_timeout()

    assert router.continue_pending_calls == 2
    assert router.continuation_invocations[1].session_id == "session-after-race"
    assert router.continuation_invocations[1].document_revision == 8
    assert router.continuation_invocations[1].command_revision == 4
    assert router.continuation_invocations[1].continuation_id == "exit-token"
    assert downstream == [initial, stale_result, terminal]
    assert harness.driver._active_continuation_id is None
    assert harness.driver._timer.isActive() is False


def test_existing_result_driver_forwards_document_pending_into_continuation_driver(
    make_harness: Any,
    qt_app: Any,
) -> None:
    dispatch_snapshot = _snapshot(1)
    initial = _document_pending(
        CommandContinuationKind.CLOSE_PROJECT,
        CommandId.DOCUMENT_CLOSE,
        "chain-token",
        dispatch_snapshot,
    )
    terminal = _executed(CommandId.DOCUMENT_CLOSE, _snapshot(3))
    router = _RecordingRouter(
        snapshots=(dispatch_snapshot, _snapshot(2)),
        dispatch_results=(initial,),
        continuation_results=(terminal,),
    )
    harness = make_harness(router)
    downstream: list[object] = []
    harness.driver.result_ready.connect(downstream.append)

    harness.bridge.dispatch(CommandId.DOCUMENT_CLOSE)
    _pump(qt_app)

    assert downstream == [initial]
    assert harness.driver._active_continuation_id == "chain-token"
    harness.driver._on_timeout()
    assert downstream == [initial, terminal]
    assert router.dispatch_calls == 1
    assert router.continue_pending_calls == 1


def test_close_is_idempotent_disconnects_both_inputs_and_prevents_continuation(
    make_harness: Any,
) -> None:
    harness = make_harness(_RecordingRouter())
    initial = _document_pending(
        CommandContinuationKind.CLOSE_PROJECT,
        CommandId.DOCUMENT_CLOSE,
        "close-token",
        _snapshot(1),
    )
    downstream: list[object] = []
    harness.driver.result_ready.connect(downstream.append)
    _emit_upstream(harness, initial)

    harness.driver.close()
    harness.driver.close()
    _emit_upstream(harness, initial)
    harness.driver._timer.timeout.emit()
    harness.driver._on_timeout()

    assert downstream == [initial]
    assert harness.driver._timer.isActive() is False
    assert harness.driver._active_command_id is None
    assert harness.driver._active_continuation_id is None
    assert harness.router.snapshot_calls == 0
    assert harness.router.continue_pending_calls == 0


def test_wrong_upstream_and_router_result_types_fail_fast(
    make_harness: Any,
) -> None:
    harness = make_harness(_RecordingRouter())
    with pytest.raises(TypeError, match="must emit a CommandResult"):
        harness.driver._on_result_ready(object())

    wrong_snapshot_router = _RecordingRouter(snapshots=(object(),))
    wrong_snapshot = make_harness(wrong_snapshot_router)
    _emit_upstream(
        wrong_snapshot,
        _document_pending(
            CommandContinuationKind.CLOSE_PROJECT,
            CommandId.DOCUMENT_CLOSE,
            "snapshot-token",
            _snapshot(1),
        ),
    )
    with pytest.raises(TypeError, match=r"snapshot\(\) must return"):
        wrong_snapshot.driver._on_timeout()
    assert wrong_snapshot.driver._active_continuation_id == "snapshot-token"

    wrong_result_router = _RecordingRouter(
        snapshots=(_snapshot(2),),
        continuation_results=(object(),),
    )
    wrong_result = make_harness(wrong_result_router)
    _emit_upstream(
        wrong_result,
        _document_pending(
            CommandContinuationKind.CLOSE_PROJECT,
            CommandId.DOCUMENT_CLOSE,
            "result-token",
            _snapshot(1),
        ),
    )
    with pytest.raises(TypeError, match=r"continue_pending\(\) must return"):
        wrong_result.driver._on_timeout()
    assert wrong_result.driver._active_continuation_id == "result-token"


def test_driver_stays_private_and_uses_only_the_authorized_dependencies() -> None:
    import movix.ui.qt as qt

    source = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "ui"
        / "qt"
        / "command_continuation.py"
    ).read_text(encoding="utf-8")

    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert len(qt.__all__) == len(set(qt.__all__)) == 20
    assert "_QtCommandContinuationDriver" not in app.__all__
    assert "_QtCommandContinuationDriver" not in qt.__all__
    assert not hasattr(qt, "_QtCommandContinuationDriver")
    assert source.count("QTimer(self)") == 1
    for forbidden in (
        "from movix.core",
        "import movix.core",
        "from movix.export",
        "import movix.export",
        "DocumentSession",
        "ExportCoordinator",
        "PyAV",
        "QThread",
        "threading",
        "Thread",
        "QWidget",
        "QMainWindow",
        "wait_for_terminal",
        "processEvents",
        "sleep(",
        ".dispatch(",
    ):
        assert forbidden not in source
