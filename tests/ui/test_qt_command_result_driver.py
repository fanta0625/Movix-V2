from __future__ import annotations

import importlib.util
import os
from collections import deque
from dataclasses import fields
from pathlib import Path
from typing import Any, Callable

import pytest

import movix.app as app
from movix.app import (
    CloseProjectCommandPayload,
    CommandContinuation,
    CommandContinuationKind,
    CommandDialogCancelledPayload,
    CommandDialogKind,
    CommandDialogRequest,
    CommandId,
    CommandInteractionContext,
    CommandOwnerError,
    CommandPayload,
    CommandResult,
    CommandResultStatus,
    CommandRouter,
    CommandShellEffect,
    CommandShellEffectKind,
    CommandState,
    CommandStateCoordinator,
    CommandStateSnapshot,
    DocumentDirtyAction,
    DocumentSession,
    ExitApplicationCommandPayload,
    ExitExportAction,
    ExportStartCommandPayload,
    FocusScope,
    NewProjectCommandPayload,
    OpenProjectCommandPayload,
    SaveAsCommandPayload,
    SelectionSummary,
)
from movix.app._command_context import _CommandContextProvider
from movix.app.document_session import DocumentStatus
from movix.app.project_storage_fakes import FakeProjectStorage


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


_PRODUCT_COMMAND_IDS = (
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
        snapshot: CommandStateSnapshot,
        results: tuple[CommandResult, ...],
        on_snapshot: Callable[[], None] | None = None,
        on_dispatch: Callable[[CommandInvocationLike], None] | None = None,
    ) -> None:
        self._snapshot_value = snapshot
        self._results = deque(results)
        self._on_snapshot = on_snapshot
        self._on_dispatch = on_dispatch
        self.snapshot_calls = 0
        self.dispatch_calls = 0
        self.continue_pending_calls = 0
        self.invocations: list[CommandInvocationLike] = []

    def snapshot(self) -> CommandStateSnapshot:
        self.snapshot_calls += 1
        if self._on_snapshot is not None:
            self._on_snapshot()
        return self._snapshot_value

    def dispatch(self, invocation: CommandInvocationLike) -> CommandResult:
        self.dispatch_calls += 1
        self.invocations.append(invocation)
        if self._on_dispatch is not None:
            self._on_dispatch(invocation)
        if not self._results:
            raise AssertionError("dispatch() was called more often than expected")
        return self._results.popleft()

    def continue_pending(self, invocation: CommandInvocationLike) -> CommandResult:
        self.continue_pending_calls += 1
        raise AssertionError("the result driver must not continue a result")


# CommandRouter only needs its invocation shape at runtime.  Keeping this alias
# local avoids importing another private module into the test fixture surface.
CommandInvocationLike = app.CommandInvocation


class _FakeDialogPort:
    def __init__(
        self,
        *,
        modal_state: Any,
        new_targets: tuple[object, ...] = (),
        open_paths: tuple[object, ...] = (),
        save_as_targets: tuple[object, ...] = (),
        export_targets: tuple[object, ...] = (),
        project_replaces: tuple[object, ...] = (),
        export_replaces: tuple[object, ...] = (),
        dirty_actions: tuple[object, ...] = (),
        exit_export_actions: tuple[object, ...] = (),
    ) -> None:
        self._modal_state = modal_state
        self._values = {
            "choose_new_project_target": deque(new_targets),
            "choose_open_project_path": deque(open_paths),
            "choose_save_as_target": deque(save_as_targets),
            "choose_export_target": deque(export_targets),
            "confirm_project_replace": deque(project_replaces),
            "confirm_export_replace": deque(export_replaces),
            "choose_dirty_action": deque(dirty_actions),
            "choose_exit_export_action": deque(exit_export_actions),
        }
        self.calls: list[tuple[str, tuple[object, ...]]] = []
        self.modal_values: list[bool] = []

    def choose_new_project_target(self, suggested_path: Path | None) -> Path | None:
        return self._take("choose_new_project_target", suggested_path)

    def choose_open_project_path(self, suggested_path: Path | None) -> Path | None:
        return self._take("choose_open_project_path", suggested_path)

    def choose_save_as_target(self, suggested_path: Path | None) -> Path | None:
        return self._take("choose_save_as_target", suggested_path)

    def choose_export_target(self, suggested_path: Path | None) -> Path | None:
        return self._take("choose_export_target", suggested_path)

    def confirm_project_replace(self, path: Path) -> bool:
        return self._take("confirm_project_replace", path)

    def confirm_export_replace(self, path: Path) -> bool:
        return self._take("confirm_export_replace", path)

    def choose_dirty_action(
        self,
        command_id: CommandId,
        project_revision: int,
    ) -> DocumentDirtyAction | None:
        return self._take("choose_dirty_action", command_id, project_revision)

    def choose_exit_export_action(
        self,
        export_job_id: str,
    ) -> ExitExportAction | None:
        return self._take("choose_exit_export_action", export_job_id)

    def _take(self, name: str, *arguments: object) -> object:
        self.calls.append((name, arguments))
        self.modal_values.append(self._modal_state.active)
        values = self._values[name]
        if not values:
            raise AssertionError(f"unexpected dialog port call: {name}")
        value = values.popleft()
        if isinstance(value, BaseException):
            raise value
        return value


class _TargetExists:
    def __init__(self, value: bool | dict[Path, bool] = False) -> None:
        self._value = value
        self.calls: list[Path] = []

    def __call__(self, target: Path) -> bool:
        self.calls.append(target)
        if isinstance(self._value, dict):
            return self._value.get(target, False)
        return self._value


@pytest.fixture(scope="module")
def qt_app() -> Any:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def registry(qt_app: Any) -> Any:
    from movix.ui.qt.command_actions import _QtCommandActionRegistry

    value = _QtCommandActionRegistry()
    try:
        yield value
    finally:
        value.close()
        value.deleteLater()
        qt_app.processEvents()


def _modal_state() -> Any:
    from movix.ui.qt.command_result_driver import _QtCommandModalState

    return _QtCommandModalState()


def _driver(
    *,
    bridge: Any,
    dialog_port: _FakeDialogPort,
    modal_state: Any,
    target_exists: _TargetExists,
) -> Any:
    from movix.ui.qt.command_result_driver import _QtCommandResultDriver

    return _QtCommandResultDriver(
        bridge=bridge,
        dialog_port=dialog_port,
        modal_state=modal_state,
        target_exists=target_exists,
    )


def _bridge(router: CommandRouter, registry: Any) -> Any:
    from movix.ui.qt.command_dispatch import _QtCommandDispatchBridge

    return _QtCommandDispatchBridge(router=router, registry=registry)


def _snapshot(
    command_revision: int = 1,
    *,
    document_revision: int = 4,
    session_id: str | None = "session-1",
) -> CommandStateSnapshot:
    return CommandStateSnapshot(
        session_id=session_id,
        document_revision=document_revision,
        command_revision=command_revision,
        states=tuple(
            CommandState(
                command_id=command_id,
                enabled=True,
                reason_code=None,
                user_text=None,
                visible=True,
                checked=False if command_id in _CHECKABLE_COMMAND_IDS else None,
            )
            if command_id in _PRODUCT_COMMAND_IDS
            else CommandState(
                command_id=command_id,
                enabled=False,
                reason_code=app.CommandReasonCode.FEATURE_UNAVAILABLE,
                user_text=None,
                visible=False,
                checked=None,
            )
            for command_id in CommandId
        ),
    )


def _dialog_result(
    snapshot: CommandStateSnapshot,
    kind: CommandDialogKind,
    command_id: CommandId,
    *,
    suggested_path: Path | None = None,
    project_revision: int | None = None,
    export_job_id: str | None = None,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.DIALOG_REQUIRED,
        command_id,
        snapshot,
        dialog=CommandDialogRequest(
            kind,
            command_id,
            suggested_path=suggested_path,
            document_project_revision=project_revision,
            export_job_id=export_job_id,
        ),
    )


def _executed(snapshot: CommandStateSnapshot, command_id: CommandId) -> CommandResult:
    return CommandResult(CommandResultStatus.EXECUTED, command_id, snapshot)


def _cancelled(snapshot: CommandStateSnapshot, command_id: CommandId) -> CommandResult:
    return CommandResult(
        CommandResultStatus.DIALOG_CANCELLED,
        command_id,
        snapshot,
    )


def _reinvoke(snapshot: CommandStateSnapshot, command_id: CommandId) -> CommandResult:
    return CommandResult(
        CommandResultStatus.PENDING,
        command_id,
        snapshot,
        continuation=CommandContinuation(
            CommandContinuationKind.REINVOKE_COMMAND,
            command_id,
            snapshot.session_id,
        ),
    )


def _pump(qt_app: Any) -> None:
    for _ in range(10):
        qt_app.processEvents()


def _close(driver: Any, bridge: Any, qt_app: Any) -> None:
    driver.close()
    bridge.close()
    driver.deleteLater()
    bridge.deleteLater()
    qt_app.processEvents()


def _project_target(name: str = "project.movix") -> Path:
    return Path.cwd() / name


def _open_path(name: str = "opened.movix") -> Path:
    return Path.cwd() / name


def _export_target(name: str = "output.mp4") -> Path:
    return Path.cwd() / name


def test_modal_state_starts_false_emits_only_semantic_changes() -> None:
    modal_state = _modal_state()
    changes: list[bool] = []
    modal_state.changed.connect(changes.append)

    assert modal_state.active is False
    modal_state.set_active(False)
    modal_state.set_active(True)
    modal_state.set_active(True)
    modal_state.set_active(False)

    assert modal_state.active is False
    assert changes == [True, False]
    with pytest.raises(TypeError, match="must be a bool"):
        modal_state.set_active(1)  # type: ignore[arg-type]


def test_dialog_work_is_queued_and_each_target_and_replace_modal_refreshes(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    modal_state = _modal_state()
    modal_observations: list[bool] = []
    initial = _dialog_result(
        snapshot,
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandId.DOCUMENT_NEW,
    )
    final = _executed(snapshot, CommandId.DOCUMENT_NEW)
    router = _RecordingRouter(
        snapshot=snapshot,
        results=(initial, final),
        on_snapshot=lambda: modal_observations.append(modal_state.active),
    )
    bridge = _bridge(router, registry)
    port = _FakeDialogPort(
        modal_state=modal_state,
        new_targets=(_project_target(),),
        project_replaces=(True,),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(True),
    )
    downstream: list[object] = []
    modal_changes: list[bool] = []
    driver.result_ready.connect(downstream.append)
    modal_state.changed.connect(modal_changes.append)
    try:
        bridge.dispatch(CommandId.DOCUMENT_NEW)

        assert port.calls == []
        _pump(qt_app)

        assert [name for name, _ in port.calls] == [
            "choose_new_project_target",
            "confirm_project_replace",
        ]
        assert port.modal_values == [True, True]
        assert modal_changes == [True, False, True, False]
        assert modal_state.active is False
        assert modal_observations == [False, True, False, True, False, False]
        assert router.snapshot_calls == 6
        assert router.invocations[1].payload == NewProjectCommandPayload(
            _project_target(),
            replace_existing=True,
        )
        assert downstream == [final]
    finally:
        _close(driver, bridge, qt_app)


@pytest.mark.parametrize(
    ("kind", "command_id", "request_kwargs", "port_kwargs", "expected_payload"),
    (
        (
            CommandDialogKind.NEW_PROJECT_TARGET,
            CommandId.DOCUMENT_NEW,
            {},
            {"new_targets": (_project_target("new.movix"),)},
            NewProjectCommandPayload(_project_target("new.movix"), False),
        ),
        (
            CommandDialogKind.OPEN_PROJECT_PATH,
            CommandId.DOCUMENT_OPEN,
            {},
            {"open_paths": (_open_path("open.movix"),)},
            OpenProjectCommandPayload(_open_path("open.movix")),
        ),
        (
            CommandDialogKind.SAVE_AS_TARGET,
            CommandId.DOCUMENT_SAVE_AS,
            {"project_revision": 7},
            {"save_as_targets": (_project_target("save-as.movix"),)},
            SaveAsCommandPayload(_project_target("save-as.movix"), False, 7),
        ),
        (
            CommandDialogKind.DOCUMENT_DIRTY,
            CommandId.DOCUMENT_CLOSE,
            {"project_revision": 8},
            {"dirty_actions": (DocumentDirtyAction.DISCARD,)},
            CloseProjectCommandPayload(DocumentDirtyAction.DISCARD, 8),
        ),
        (
            CommandDialogKind.EXIT_EXPORT,
            CommandId.APPLICATION_EXIT,
            {"export_job_id": "job-7"},
            {"exit_export_actions": (ExitExportAction.WAIT,)},
            ExitApplicationCommandPayload(
                active_export_action=ExitExportAction.WAIT,
                active_export_job_id="job-7",
            ),
        ),
        (
            CommandDialogKind.EXPORT_TARGET,
            CommandId.EXPORT_START,
            {},
            {"export_targets": (_export_target(),)},
            ExportStartCommandPayload(_export_target(), False),
        ),
    ),
    ids=(
        "new-target",
        "open-path",
        "save-as-target",
        "document-dirty",
        "exit-export",
        "export-target",
    ),
)
def test_every_typed_dialog_uses_its_exact_port_and_payload(
    registry: Any,
    qt_app: Any,
    kind: CommandDialogKind,
    command_id: CommandId,
    request_kwargs: dict[str, object],
    port_kwargs: dict[str, tuple[object, ...]],
    expected_payload: CommandPayload,
) -> None:
    snapshot = _snapshot()
    initial = _dialog_result(snapshot, kind, command_id, **request_kwargs)
    final = _executed(snapshot, command_id)
    router = _RecordingRouter(snapshot=snapshot, results=(initial, final))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(modal_state=modal_state, **port_kwargs)
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    downstream: list[object] = []
    driver.result_ready.connect(downstream.append)
    try:
        bridge.dispatch(command_id)
        _pump(qt_app)

        assert len(router.invocations) == 2
        assert router.invocations[1].payload == expected_payload
        assert len(port.calls) == 1
        assert port.modal_values == [True]
        assert downstream == [final]
    finally:
        _close(driver, bridge, qt_app)


@pytest.mark.parametrize(
    ("kind", "command_id", "request_kwargs", "port_kwargs"),
    (
        (
            CommandDialogKind.NEW_PROJECT_TARGET,
            CommandId.DOCUMENT_NEW,
            {},
            {"new_targets": (None,)},
        ),
        (
            CommandDialogKind.OPEN_PROJECT_PATH,
            CommandId.DOCUMENT_OPEN,
            {},
            {"open_paths": (None,)},
        ),
        (
            CommandDialogKind.SAVE_AS_TARGET,
            CommandId.DOCUMENT_SAVE,
            {"project_revision": 4},
            {"save_as_targets": (None,)},
        ),
        (
            CommandDialogKind.DOCUMENT_DIRTY,
            CommandId.DOCUMENT_CLOSE,
            {"project_revision": 4},
            {"dirty_actions": (None,)},
        ),
        (
            CommandDialogKind.EXIT_EXPORT,
            CommandId.APPLICATION_EXIT,
            {"export_job_id": "job-cancel"},
            {"exit_export_actions": (None,)},
        ),
        (
            CommandDialogKind.EXPORT_TARGET,
            CommandId.EXPORT_START,
            {},
            {"export_targets": (None,)},
        ),
    ),
    ids=("new", "open", "save-as", "dirty", "exit-export", "export"),
)
def test_every_dialog_cancel_dispatches_the_exact_typed_cancel_payload(
    registry: Any,
    qt_app: Any,
    kind: CommandDialogKind,
    command_id: CommandId,
    request_kwargs: dict[str, object],
    port_kwargs: dict[str, tuple[object, ...]],
) -> None:
    snapshot = _snapshot()
    initial = _dialog_result(snapshot, kind, command_id, **request_kwargs)
    final = _cancelled(snapshot, command_id)
    router = _RecordingRouter(snapshot=snapshot, results=(initial, final))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(modal_state=modal_state, **port_kwargs)
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    downstream: list[object] = []
    driver.result_ready.connect(downstream.append)
    try:
        bridge.dispatch(command_id)
        _pump(qt_app)

        assert router.invocations[1].payload == CommandDialogCancelledPayload(kind)
        assert downstream == [final]
        assert driver._transaction is None
    finally:
        _close(driver, bridge, qt_app)


def test_replace_rejection_is_the_current_target_dialog_cancel(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    initial = _dialog_result(
        snapshot,
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandId.DOCUMENT_NEW,
    )
    final = _cancelled(snapshot, CommandId.DOCUMENT_NEW)
    router = _RecordingRouter(snapshot=snapshot, results=(initial, final))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    target = _project_target("replace.movix")
    port = _FakeDialogPort(
        modal_state=modal_state,
        new_targets=(target,),
        project_replaces=(False,),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(True),
    )
    try:
        bridge.dispatch(CommandId.DOCUMENT_NEW)
        _pump(qt_app)

        assert router.invocations[1].payload == CommandDialogCancelledPayload(
            CommandDialogKind.NEW_PROJECT_TARGET
        )
        assert [name for name, _ in port.calls] == [
            "choose_new_project_target",
            "confirm_project_replace",
        ]
    finally:
        _close(driver, bridge, qt_app)


@pytest.mark.parametrize(
    ("command_id", "target_port_kwargs", "initial_kind", "expected_first", "expected_dirty"),
    (
        (
            CommandId.DOCUMENT_NEW,
            {"new_targets": (_project_target("discard-new.movix"),)},
            CommandDialogKind.NEW_PROJECT_TARGET,
            NewProjectCommandPayload(_project_target("discard-new.movix"), False),
            NewProjectCommandPayload(
                _project_target("discard-new.movix"),
                False,
                DocumentDirtyAction.DISCARD,
                11,
            ),
        ),
        (
            CommandId.DOCUMENT_OPEN,
            {"open_paths": (_open_path("discard-open.movix"),)},
            CommandDialogKind.OPEN_PROJECT_PATH,
            OpenProjectCommandPayload(_open_path("discard-open.movix")),
            OpenProjectCommandPayload(
                _open_path("discard-open.movix"),
                DocumentDirtyAction.DISCARD,
                11,
            ),
        ),
    ),
    ids=("new", "open"),
)
def test_new_and_open_retain_selected_intent_for_dirty_discard(
    registry: Any,
    qt_app: Any,
    command_id: CommandId,
    target_port_kwargs: dict[str, tuple[object, ...]],
    initial_kind: CommandDialogKind,
    expected_first: CommandPayload,
    expected_dirty: CommandPayload,
) -> None:
    snapshot = _snapshot()
    initial = _dialog_result(snapshot, initial_kind, command_id)
    dirty = _dialog_result(
        snapshot,
        CommandDialogKind.DOCUMENT_DIRTY,
        command_id,
        project_revision=11,
    )
    final = _executed(snapshot, command_id)
    router = _RecordingRouter(snapshot=snapshot, results=(initial, dirty, final))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(
        modal_state=modal_state,
        dirty_actions=(DocumentDirtyAction.DISCARD,),
        **target_port_kwargs,
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        bridge.dispatch(command_id)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            expected_first,
            expected_dirty,
        ]
    finally:
        _close(driver, bridge, qt_app)


def test_close_dirty_save_reinvokes_with_none_payload(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    dirty = _dialog_result(
        snapshot,
        CommandDialogKind.DOCUMENT_DIRTY,
        CommandId.DOCUMENT_CLOSE,
        project_revision=9,
    )
    pending = _reinvoke(snapshot, CommandId.DOCUMENT_CLOSE)
    final = _executed(snapshot, CommandId.DOCUMENT_CLOSE)
    router = _RecordingRouter(snapshot=snapshot, results=(dirty, pending, final))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(
        modal_state=modal_state,
        dirty_actions=(DocumentDirtyAction.SAVE,),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    downstream: list[object] = []
    driver.result_ready.connect(downstream.append)
    try:
        bridge.dispatch(CommandId.DOCUMENT_CLOSE)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            CloseProjectCommandPayload(DocumentDirtyAction.SAVE, 9),
            None,
        ]
        assert downstream == [final]
        assert router.continue_pending_calls == 0
    finally:
        _close(driver, bridge, qt_app)


@pytest.mark.parametrize(
    ("command_id", "first_kind", "port_kwargs", "first_payload", "dirty_payload", "reinvoke_payload"),
    (
        (
            CommandId.DOCUMENT_NEW,
            CommandDialogKind.NEW_PROJECT_TARGET,
            {"new_targets": (_project_target("canonical-new.movix"),)},
            NewProjectCommandPayload(_project_target("canonical-new.movix"), False),
            NewProjectCommandPayload(
                _project_target("canonical-new.movix"),
                False,
                DocumentDirtyAction.SAVE,
                6,
            ),
            NewProjectCommandPayload(
                _project_target("canonical-new.movix"),
                False,
            ),
        ),
        (
            CommandId.DOCUMENT_OPEN,
            CommandDialogKind.OPEN_PROJECT_PATH,
            {"open_paths": (_open_path("canonical-open.movix"),)},
            OpenProjectCommandPayload(_open_path("canonical-open.movix")),
            OpenProjectCommandPayload(
                _open_path("canonical-open.movix"),
                DocumentDirtyAction.SAVE,
                6,
            ),
            OpenProjectCommandPayload(_open_path("canonical-open.movix")),
        ),
    ),
    ids=("new", "open"),
)
def test_canonical_dirty_save_reinvoke_retains_parent_intent_and_clears_dirty_pair(
    registry: Any,
    qt_app: Any,
    command_id: CommandId,
    first_kind: CommandDialogKind,
    port_kwargs: dict[str, tuple[object, ...]],
    first_payload: CommandPayload,
    dirty_payload: CommandPayload,
    reinvoke_payload: CommandPayload,
) -> None:
    snapshot = _snapshot()
    initial = _dialog_result(snapshot, first_kind, command_id)
    dirty = _dialog_result(
        snapshot,
        CommandDialogKind.DOCUMENT_DIRTY,
        command_id,
        project_revision=6,
    )
    pending = _reinvoke(snapshot, command_id)
    final = _executed(snapshot, command_id)
    router = _RecordingRouter(
        snapshot=snapshot,
        results=(initial, dirty, pending, final),
    )
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(
        modal_state=modal_state,
        dirty_actions=(DocumentDirtyAction.SAVE,),
        **port_kwargs,
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        bridge.dispatch(command_id)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            first_payload,
            dirty_payload,
            reinvoke_payload,
        ]
    finally:
        _close(driver, bridge, qt_app)


@pytest.mark.parametrize(
    ("command_id", "initial_results", "port_kwargs", "expected_payloads"),
    (
        (
            CommandId.DOCUMENT_NEW,
            (
                "new",
                "dirty",
                "save_as",
            ),
            {
                "new_targets": (_project_target("legacy-new.movix"),),
                "save_as_targets": (_project_target("legacy-save-new.movix"),),
                "dirty_actions": (DocumentDirtyAction.SAVE,),
            },
            (
                NewProjectCommandPayload(_project_target("legacy-new.movix"), False),
                NewProjectCommandPayload(
                    _project_target("legacy-new.movix"),
                    False,
                    DocumentDirtyAction.SAVE,
                    5,
                ),
                SaveAsCommandPayload(
                    _project_target("legacy-save-new.movix"),
                    False,
                    8,
                ),
                NewProjectCommandPayload(_project_target("legacy-new.movix"), False),
            ),
        ),
        (
            CommandId.DOCUMENT_OPEN,
            (
                "open",
                "dirty",
                "save_as",
            ),
            {
                "open_paths": (_open_path("legacy-open.movix"),),
                "save_as_targets": (_project_target("legacy-save-open.movix"),),
                "dirty_actions": (DocumentDirtyAction.SAVE,),
            },
            (
                OpenProjectCommandPayload(_open_path("legacy-open.movix")),
                OpenProjectCommandPayload(
                    _open_path("legacy-open.movix"),
                    DocumentDirtyAction.SAVE,
                    5,
                ),
                SaveAsCommandPayload(
                    _project_target("legacy-save-open.movix"),
                    False,
                    8,
                ),
                OpenProjectCommandPayload(_open_path("legacy-open.movix")),
            ),
        ),
        (
            CommandId.DOCUMENT_CLOSE,
            ("dirty", "save_as"),
            {
                "save_as_targets": (_project_target("legacy-save-close.movix"),),
                "dirty_actions": (DocumentDirtyAction.SAVE,),
            },
            (
                CloseProjectCommandPayload(DocumentDirtyAction.SAVE, 5),
                SaveAsCommandPayload(
                    _project_target("legacy-save-close.movix"),
                    False,
                    8,
                ),
                None,
            ),
        ),
    ),
    ids=("new", "open", "close"),
)
def test_legacy_dirty_save_as_reinvokes_the_parent_command(
    registry: Any,
    qt_app: Any,
    command_id: CommandId,
    initial_results: tuple[str, ...],
    port_kwargs: dict[str, tuple[object, ...]],
    expected_payloads: tuple[CommandPayload, ...],
) -> None:
    snapshot = _snapshot()
    results: list[CommandResult] = []
    for item in initial_results:
        if item == "new":
            results.append(
                _dialog_result(
                    snapshot,
                    CommandDialogKind.NEW_PROJECT_TARGET,
                    command_id,
                )
            )
        elif item == "open":
            results.append(
                _dialog_result(
                    snapshot,
                    CommandDialogKind.OPEN_PROJECT_PATH,
                    command_id,
                )
            )
        elif item == "dirty":
            results.append(
                _dialog_result(
                    snapshot,
                    CommandDialogKind.DOCUMENT_DIRTY,
                    command_id,
                    project_revision=5,
                )
            )
        elif item == "save_as":
            results.append(
                _dialog_result(
                    snapshot,
                    CommandDialogKind.SAVE_AS_TARGET,
                    command_id,
                    project_revision=8,
                )
            )
        else:
            raise AssertionError(item)
    results.extend((_reinvoke(snapshot, command_id), _executed(snapshot, command_id)))
    router = _RecordingRouter(snapshot=snapshot, results=tuple(results))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(modal_state=modal_state, **port_kwargs)
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        bridge.dispatch(command_id)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            *expected_payloads,
        ]
    finally:
        _close(driver, bridge, qt_app)


@pytest.mark.parametrize("action", (ExitExportAction.WAIT, ExitExportAction.CANCEL))
def test_exit_export_choice_is_preserved_when_dirty_decision_is_submitted(
    registry: Any,
    qt_app: Any,
    action: ExitExportAction,
) -> None:
    snapshot = _snapshot()
    export_dialog = _dialog_result(
        snapshot,
        CommandDialogKind.EXIT_EXPORT,
        CommandId.APPLICATION_EXIT,
        export_job_id="active-job",
    )
    dirty_dialog = _dialog_result(
        snapshot,
        CommandDialogKind.DOCUMENT_DIRTY,
        CommandId.APPLICATION_EXIT,
        project_revision=13,
    )
    final = _executed(snapshot, CommandId.APPLICATION_EXIT)
    router = _RecordingRouter(
        snapshot=snapshot,
        results=(export_dialog, dirty_dialog, final),
    )
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(
        modal_state=modal_state,
        exit_export_actions=(action,),
        dirty_actions=(DocumentDirtyAction.DISCARD,),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        bridge.dispatch(CommandId.APPLICATION_EXIT)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            ExitApplicationCommandPayload(
                active_export_action=action,
                active_export_job_id="active-job",
            ),
            ExitApplicationCommandPayload(
                dirty_action=DocumentDirtyAction.DISCARD,
                dirty_project_revision=13,
                active_export_action=action,
                active_export_job_id="active-job",
            ),
        ]
    finally:
        _close(driver, bridge, qt_app)


def test_exit_save_reinvoke_clears_old_dirty_and_export_intent(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    captures: list[object] = []
    holder: dict[str, Any] = {}

    def capture_reinvoke(invocation: CommandInvocationLike) -> None:
        if (
            invocation.command_id is CommandId.APPLICATION_EXIT
            and invocation.payload is None
            and len(router.invocations) == 4
        ):
            captures.append(holder["driver"]._transaction)

    old_export = _dialog_result(
        snapshot,
        CommandDialogKind.EXIT_EXPORT,
        CommandId.APPLICATION_EXIT,
        export_job_id="old-job",
    )
    dirty = _dialog_result(
        snapshot,
        CommandDialogKind.DOCUMENT_DIRTY,
        CommandId.APPLICATION_EXIT,
        project_revision=14,
    )
    fresh_export = _dialog_result(
        snapshot,
        CommandDialogKind.EXIT_EXPORT,
        CommandId.APPLICATION_EXIT,
        export_job_id="fresh-job",
    )
    final = _executed(snapshot, CommandId.APPLICATION_EXIT)
    router = _RecordingRouter(
        snapshot=snapshot,
        results=(old_export, dirty, _reinvoke(snapshot, CommandId.APPLICATION_EXIT), fresh_export, final),
        on_dispatch=capture_reinvoke,
    )
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(
        modal_state=modal_state,
        exit_export_actions=(ExitExportAction.WAIT, ExitExportAction.CANCEL),
        dirty_actions=(DocumentDirtyAction.SAVE,),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    holder["driver"] = driver
    try:
        bridge.dispatch(CommandId.APPLICATION_EXIT)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            ExitApplicationCommandPayload(
                active_export_action=ExitExportAction.WAIT,
                active_export_job_id="old-job",
            ),
            ExitApplicationCommandPayload(
                dirty_action=DocumentDirtyAction.SAVE,
                dirty_project_revision=14,
                active_export_action=ExitExportAction.WAIT,
                active_export_job_id="old-job",
            ),
            None,
            ExitApplicationCommandPayload(
                active_export_action=ExitExportAction.CANCEL,
                active_export_job_id="fresh-job",
            ),
        ]
        assert len(captures) == 1
        transaction = captures[0]
        assert transaction.command_id is CommandId.APPLICATION_EXIT
        assert transaction.exit_export_action is None
        assert transaction.exit_export_job_id is None
    finally:
        _close(driver, bridge, qt_app)


@pytest.mark.parametrize(
    "command_id",
    (CommandId.DOCUMENT_SAVE, CommandId.DOCUMENT_SAVE_AS),
)
def test_direct_save_and_save_as_complete_without_reinvoke(
    registry: Any,
    qt_app: Any,
    command_id: CommandId,
) -> None:
    snapshot = _snapshot()
    dialog = _dialog_result(
        snapshot,
        CommandDialogKind.SAVE_AS_TARGET,
        command_id,
        project_revision=21,
    )
    final = _executed(snapshot, command_id)
    router = _RecordingRouter(snapshot=snapshot, results=(dialog, final))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    target = _project_target(f"{command_id.value.replace('.', '-')}.movix")
    port = _FakeDialogPort(modal_state=modal_state, save_as_targets=(target,))
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        bridge.dispatch(command_id)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            SaveAsCommandPayload(target, False, 21),
        ]
        assert router.continue_pending_calls == 0
    finally:
        _close(driver, bridge, qt_app)


def test_export_payload_contains_only_target_and_replace_intent(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    dialog = _dialog_result(
        snapshot,
        CommandDialogKind.EXPORT_TARGET,
        CommandId.EXPORT_START,
    )
    final = _executed(snapshot, CommandId.EXPORT_START)
    router = _RecordingRouter(snapshot=snapshot, results=(dialog, final))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    target = _export_target()
    port = _FakeDialogPort(modal_state=modal_state, export_targets=(target,))
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        bridge.dispatch(CommandId.EXPORT_START)
        _pump(qt_app)

        payload = router.invocations[1].payload
        assert payload == ExportStartCommandPayload(target, False)
        assert tuple(field.name for field in fields(type(payload))) == (
            "target",
            "replace_existing",
        )
    finally:
        _close(driver, bridge, qt_app)


def test_repeated_dirty_save_as_and_exit_requests_use_the_current_request_values(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    save_as_first = _dialog_result(
        snapshot,
        CommandDialogKind.SAVE_AS_TARGET,
        CommandId.DOCUMENT_SAVE_AS,
        project_revision=3,
    )
    save_as_second = _dialog_result(
        snapshot,
        CommandDialogKind.SAVE_AS_TARGET,
        CommandId.DOCUMENT_SAVE_AS,
        project_revision=9,
    )
    final = _executed(snapshot, CommandId.DOCUMENT_SAVE_AS)
    router = _RecordingRouter(
        snapshot=snapshot,
        results=(save_as_first, save_as_second, final),
    )
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    first_target = _project_target("revision-first.movix")
    second_target = _project_target("revision-second.movix")
    port = _FakeDialogPort(
        modal_state=modal_state,
        save_as_targets=(first_target, second_target),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        bridge.dispatch(CommandId.DOCUMENT_SAVE_AS)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            SaveAsCommandPayload(first_target, False, 3),
            SaveAsCommandPayload(second_target, False, 9),
        ]
    finally:
        _close(driver, bridge, qt_app)


def test_dirty_dialog_reprompt_uses_the_new_project_revision(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    target = _project_target("dirty-revision.movix")
    initial = _dialog_result(
        snapshot,
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandId.DOCUMENT_NEW,
    )
    first_dirty = _dialog_result(
        snapshot,
        CommandDialogKind.DOCUMENT_DIRTY,
        CommandId.DOCUMENT_NEW,
        project_revision=3,
    )
    second_dirty = _dialog_result(
        snapshot,
        CommandDialogKind.DOCUMENT_DIRTY,
        CommandId.DOCUMENT_NEW,
        project_revision=10,
    )
    final = _executed(snapshot, CommandId.DOCUMENT_NEW)
    router = _RecordingRouter(
        snapshot=snapshot,
        results=(initial, first_dirty, second_dirty, final),
    )
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(
        modal_state=modal_state,
        new_targets=(target,),
        dirty_actions=(DocumentDirtyAction.SAVE, DocumentDirtyAction.DISCARD),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        bridge.dispatch(CommandId.DOCUMENT_NEW)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            NewProjectCommandPayload(target, False),
            NewProjectCommandPayload(target, False, DocumentDirtyAction.SAVE, 3),
            NewProjectCommandPayload(
                target,
                False,
                DocumentDirtyAction.DISCARD,
                10,
            ),
        ]
        assert [arguments for name, arguments in port.calls if name == "choose_dirty_action"] == [
            (CommandId.DOCUMENT_NEW, 3),
            (CommandId.DOCUMENT_NEW, 10),
        ]
    finally:
        _close(driver, bridge, qt_app)


def test_exit_export_reprompt_uses_the_new_exact_job_identity(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    old = _dialog_result(
        snapshot,
        CommandDialogKind.EXIT_EXPORT,
        CommandId.APPLICATION_EXIT,
        export_job_id="old-job",
    )
    fresh = _dialog_result(
        snapshot,
        CommandDialogKind.EXIT_EXPORT,
        CommandId.APPLICATION_EXIT,
        export_job_id="fresh-job",
    )
    final = _executed(snapshot, CommandId.APPLICATION_EXIT)
    router = _RecordingRouter(snapshot=snapshot, results=(old, fresh, final))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(
        modal_state=modal_state,
        exit_export_actions=(ExitExportAction.WAIT, ExitExportAction.CANCEL),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        bridge.dispatch(CommandId.APPLICATION_EXIT)
        _pump(qt_app)

        assert [item.payload for item in router.invocations] == [
            None,
            ExitApplicationCommandPayload(
                active_export_action=ExitExportAction.WAIT,
                active_export_job_id="old-job",
            ),
            ExitApplicationCommandPayload(
                active_export_action=ExitExportAction.CANCEL,
                active_export_job_id="fresh-job",
            ),
        ]
        assert [arguments for name, arguments in port.calls if name == "choose_exit_export_action"] == [
            ("old-job",),
            ("fresh-job",),
        ]
    finally:
        _close(driver, bridge, qt_app)


@pytest.mark.parametrize(
    ("returned", "exception_type"),
    (
        ("not-a-path", TypeError),
        (Path("relative.movix"), ValueError),
        (_export_target("wrong-extension.mp4"), ValueError),
    ),
    ids=("wrong-type", "relative", "wrong-extension"),
)
def test_invalid_dialog_target_fails_before_a_new_dispatch(
    registry: Any,
    qt_app: Any,
    returned: object,
    exception_type: type[BaseException],
) -> None:
    from movix.ui.qt.command_result_driver import _QtQueuedCommandResult

    snapshot = _snapshot()
    initial = _dialog_result(
        snapshot,
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandId.DOCUMENT_NEW,
    )
    router = _RecordingRouter(snapshot=snapshot, results=())
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(modal_state=modal_state, new_targets=(returned,))
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        with pytest.raises(exception_type):
            driver._on_queued_result(_QtQueuedCommandResult(initial, False))

        assert router.dispatch_calls == 0
        assert modal_state.active is False
    finally:
        _close(driver, bridge, qt_app)


@pytest.mark.parametrize(
    ("status", "command_id"),
    (
        (CommandResultStatus.COMMAND_STATE_STALE, CommandId.DOCUMENT_SAVE),
        (CommandResultStatus.REJECTED, CommandId.DOCUMENT_SAVE),
        (CommandResultStatus.OWNER_ERROR, CommandId.DOCUMENT_SAVE),
    ),
)
def test_stale_rejected_and_owner_error_are_forwarded_without_retry(
    registry: Any,
    qt_app: Any,
    status: CommandResultStatus,
    command_id: CommandId,
) -> None:
    snapshot = _snapshot()
    result = CommandResult(
        status,
        command_id,
        snapshot,
        error=CommandOwnerError("router", "router/test", "test"),
    )
    router = _RecordingRouter(snapshot=snapshot, results=(result,))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(modal_state=modal_state)
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    downstream: list[object] = []
    driver.result_ready.connect(downstream.append)
    try:
        bridge.dispatch(command_id)
        _pump(qt_app)

        assert downstream == [result]
        assert router.dispatch_calls == 1
        assert router.continue_pending_calls == 0
        assert port.calls == []
    finally:
        _close(driver, bridge, qt_app)


def test_effect_and_non_reinvoke_pending_are_forwarded_once_without_execution(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    effect = CommandResult(
        CommandResultStatus.EFFECT_REQUIRED,
        CommandId.HELP_ABOUT,
        snapshot,
        effect=CommandShellEffect(CommandShellEffectKind.SHOW_ABOUT),
    )
    document_pending = CommandResult(
        CommandResultStatus.PENDING,
        CommandId.DOCUMENT_NEW,
        snapshot,
        continuation=CommandContinuation(
            CommandContinuationKind.DOCUMENT_SWITCH,
            CommandId.DOCUMENT_NEW,
            snapshot.session_id,
            "switch-token",
        ),
    )
    export_pending = CommandResult(
        CommandResultStatus.PENDING,
        CommandId.EXPORT_START,
        snapshot,
        continuation=CommandContinuation(
            CommandContinuationKind.EXPORT_JOB,
            CommandId.EXPORT_START,
            snapshot.session_id,
        ),
    )
    router = _RecordingRouter(
        snapshot=snapshot,
        results=(effect, document_pending, export_pending),
    )
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(modal_state=modal_state)
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    downstream: list[object] = []
    driver.result_ready.connect(downstream.append)
    try:
        bridge.dispatch(CommandId.HELP_ABOUT)
        bridge.dispatch(CommandId.DOCUMENT_NEW)
        bridge.dispatch(CommandId.EXPORT_START)
        _pump(qt_app)

        assert downstream == [effect, document_pending, export_pending]
        assert router.dispatch_calls == 3
        assert router.continue_pending_calls == 0
        assert port.calls == []
    finally:
        _close(driver, bridge, qt_app)


def test_internal_bridge_result_is_consumed_once_not_as_a_second_transaction(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    dialog = _dialog_result(
        snapshot,
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandId.DOCUMENT_NEW,
    )
    final = _executed(snapshot, CommandId.DOCUMENT_NEW)
    router = _RecordingRouter(snapshot=snapshot, results=(dialog, final))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(
        modal_state=modal_state,
        new_targets=(_project_target("single.movix"),),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    downstream: list[object] = []
    driver.result_ready.connect(downstream.append)
    try:
        bridge.dispatch(CommandId.DOCUMENT_NEW)
        _pump(qt_app)

        assert len(port.calls) == 1
        assert router.dispatch_calls == 2
        assert downstream == [final]
        assert driver._transaction is None
    finally:
        _close(driver, bridge, qt_app)


def test_dialog_port_exception_restores_modal_and_propagates_unchanged(
    registry: Any,
    qt_app: Any,
) -> None:
    from movix.ui.qt.command_result_driver import _QtQueuedCommandResult

    snapshot = _snapshot()
    request_result = _dialog_result(
        snapshot,
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandId.DOCUMENT_NEW,
    )
    router = _RecordingRouter(snapshot=snapshot, results=())
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    failure = RuntimeError("dialog failed")
    port = _FakeDialogPort(modal_state=modal_state, new_targets=(failure,))
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    changes: list[bool] = []
    modal_state.changed.connect(changes.append)
    try:
        with pytest.raises(RuntimeError) as raised:
            driver._on_queued_result(_QtQueuedCommandResult(request_result, False))

        assert raised.value is failure
        assert modal_state.active is False
        assert changes == [True, False]
        assert router.snapshot_calls == 2
        assert router.dispatch_calls == 0
    finally:
        _close(driver, bridge, qt_app)


def test_concurrent_and_wrong_order_dialogs_fail_fast_before_port_calls(
    registry: Any,
    qt_app: Any,
) -> None:
    from movix.ui.qt.command_result_driver import _QtQueuedCommandResult

    snapshot = _snapshot()
    first = _dialog_result(
        snapshot,
        CommandDialogKind.NEW_PROJECT_TARGET,
        CommandId.DOCUMENT_NEW,
    )
    second = _dialog_result(
        snapshot,
        CommandDialogKind.OPEN_PROJECT_PATH,
        CommandId.DOCUMENT_OPEN,
    )
    dirty_without_target = _dialog_result(
        snapshot,
        CommandDialogKind.DOCUMENT_DIRTY,
        CommandId.DOCUMENT_NEW,
        project_revision=3,
    )
    router = _RecordingRouter(
        snapshot=snapshot,
        results=(
            _dialog_result(
                snapshot,
                CommandDialogKind.DOCUMENT_DIRTY,
                CommandId.DOCUMENT_NEW,
                project_revision=3,
            ),
        ),
    )
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(
        modal_state=modal_state,
        new_targets=(_project_target("concurrent.movix"),),
    )
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    try:
        driver._on_queued_result(_QtQueuedCommandResult(first, False))
        with pytest.raises(RuntimeError, match="already active"):
            driver._on_queued_result(_QtQueuedCommandResult(second, False))

        driver.close()
        another_driver = _driver(
            bridge=bridge,
            dialog_port=_FakeDialogPort(modal_state=modal_state),
            modal_state=modal_state,
            target_exists=_TargetExists(),
        )
        try:
            with pytest.raises(RuntimeError, match="no selected target"):
                another_driver._on_queued_result(
                    _QtQueuedCommandResult(dirty_without_target, False)
                )
            assert another_driver._dialog_port.calls == []
        finally:
            another_driver.close()
    finally:
        _close(driver, bridge, qt_app)


def test_close_is_idempotent_disconnects_without_closing_bridge_or_registry(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot()
    result = _executed(snapshot, CommandId.HELP_ABOUT)
    router = _RecordingRouter(snapshot=snapshot, results=(result,))
    bridge = _bridge(router, registry)
    modal_state = _modal_state()
    port = _FakeDialogPort(modal_state=modal_state)
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    downstream: list[object] = []
    driver.result_ready.connect(downstream.append)
    try:
        driver.close()
        driver.close()
        assert bridge.dispatch(CommandId.HELP_ABOUT) is result
        _pump(qt_app)

        assert downstream == []
        assert router.dispatch_calls == 1
        assert registry.action_for(CommandId.HELP_ABOUT) is not None
        with pytest.raises(RuntimeError, match="is closed"):
            driver._dispatch_from_driver(CommandId.HELP_ABOUT, None)
    finally:
        _close(driver, bridge, qt_app)


def test_real_router_offscreen_no_document_new_target_reaches_executed(
    registry: Any,
    qt_app: Any,
) -> None:
    session = DocumentSession(storage=FakeProjectStorage())
    modal_state = _modal_state()

    def interaction() -> CommandInteractionContext:
        return CommandInteractionContext(
            focus_scope=FocusScope.GLOBAL,
            modal_active=modal_state.active,
            timeline_drag_active=False,
            selection=SelectionSummary(),
            media_panel_visible=False,
            export_panel_visible=False,
            theme_light_active=True,
            canvas_preset_selected=True,
        )

    router = CommandRouter(
        command_state=CommandStateCoordinator(
            available_commands=(CommandId.DOCUMENT_NEW,),
        ),
        context_provider=_CommandContextProvider(
            document_session=session,
            interaction_provider=interaction,
        ),
    )
    bridge = _bridge(router, registry)
    target = _project_target("real-router-new.movix")
    port = _FakeDialogPort(modal_state=modal_state, new_targets=(target,))
    driver = _driver(
        bridge=bridge,
        dialog_port=port,
        modal_state=modal_state,
        target_exists=_TargetExists(),
    )
    downstream: list[object] = []
    driver.result_ready.connect(downstream.append)
    try:
        bridge.refresh()
        registry.action_for(CommandId.DOCUMENT_NEW).trigger()
        _pump(qt_app)

        assert len(downstream) == 1
        result = downstream[0]
        assert isinstance(result, CommandResult)
        assert result.status is CommandResultStatus.EXECUTED
        assert result.command_id is CommandId.DOCUMENT_NEW
        assert session.state.status is DocumentStatus.READY
        assert session.state.path == target
        assert port.modal_values == [True]
    finally:
        _close(driver, bridge, qt_app)


def test_driver_stays_private_and_has_no_forbidden_runtime_dependencies() -> None:
    import movix.ui.qt as qt

    source = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "ui"
        / "qt"
        / "command_result_driver.py"
    ).read_text(encoding="utf-8")

    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert len(qt.__all__) == len(set(qt.__all__)) == 20
    for name in (
        "_QtCommandModalState",
        "_QtCommandDialogPort",
        "_QtCommandResultDriver",
    ):
        assert name not in qt.__all__
        assert not hasattr(qt, name)
    for forbidden in (
        "QtWidgets",
        "QFileDialog",
        "QMessageBox",
        "QTimer",
        "from movix.core",
        "import movix.core",
        "from movix.export",
        "import movix.export",
        "CommandRouter",
        "continue_pending",
        "CommandBus",
    ):
        assert forbidden not in source
