from __future__ import annotations

import importlib.util
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import movix.app as app
from movix.app import (
    CommandContinuation,
    CommandContinuationKind,
    CommandDialogKind,
    CommandDialogRequest,
    CommandId,
    CommandInteractionContext,
    CommandInvocation,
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
    DocumentSession,
    FocusScope,
    NewProjectCommandPayload,
    SelectionSummary,
)
from movix.app._command_context import _CommandContextProvider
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
        snapshots: tuple[object, ...],
        results: tuple[object, ...] = (),
        dispatch_error: BaseException | None = None,
        on_dispatch: Callable[[CommandInvocation], None] | None = None,
    ) -> None:
        self._snapshots = list(snapshots)
        self._results = list(results)
        self._dispatch_error = dispatch_error
        self._on_dispatch = on_dispatch
        self.snapshot_calls = 0
        self.dispatch_calls = 0
        self.continue_pending_calls = 0
        self.invocations: list[CommandInvocation] = []

    def snapshot(self) -> object:
        self.snapshot_calls += 1
        if not self._snapshots:
            raise AssertionError("snapshot() was called more often than expected")
        value = self._snapshots.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value

    def dispatch(self, invocation: CommandInvocation) -> object:
        self.dispatch_calls += 1
        self.invocations.append(invocation)
        if self._on_dispatch is not None:
            self._on_dispatch(invocation)
        if self._dispatch_error is not None:
            raise self._dispatch_error
        if not self._results:
            raise AssertionError("dispatch() was called more often than expected")
        return self._results.pop(0)

    def continue_pending(self, invocation: CommandInvocation) -> object:
        self.continue_pending_calls += 1
        raise AssertionError("the dispatch bridge must not continue a result")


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


def _bridge(router: CommandRouter, registry: Any) -> Any:
    from movix.ui.qt.command_dispatch import _QtCommandDispatchBridge

    return _QtCommandDispatchBridge(router=router, registry=registry)


def _visible_state(
    command_id: CommandId,
    *,
    enabled: bool = True,
    checked: bool = False,
    reason_code: app.CommandReasonCode | None = None,
) -> CommandState:
    if enabled:
        assert reason_code is None
    else:
        assert reason_code is not None
    return CommandState(
        command_id=command_id,
        enabled=enabled,
        reason_code=reason_code,
        user_text=None,
        visible=True,
        checked=checked if command_id in _CHECKABLE_COMMAND_IDS else None,
    )


def _hidden_state(command_id: CommandId) -> CommandState:
    return CommandState(
        command_id=command_id,
        enabled=False,
        reason_code=app.CommandReasonCode.FEATURE_UNAVAILABLE,
        user_text=None,
        visible=False,
        checked=None,
    )


def _snapshot(
    command_revision: int,
    *,
    session_id: str | None = "session-1",
    document_revision: int = 3,
    overrides: dict[CommandId, CommandState] | None = None,
) -> CommandStateSnapshot:
    replacements = {} if overrides is None else overrides
    return CommandStateSnapshot(
        session_id=session_id,
        document_revision=document_revision,
        command_revision=command_revision,
        states=tuple(
            replacements.get(
                command_id,
                _visible_state(command_id)
                if command_id in _PRODUCT_COMMAND_IDS
                else _hidden_state(command_id),
            )
            for command_id in CommandId
        ),
    )


def _router_error(code: str = "router/test") -> CommandOwnerError:
    return CommandOwnerError("router", code, "test result")


def _rejected_result(
    command_id: CommandId,
    snapshot: CommandStateSnapshot,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.REJECTED,
        command_id,
        snapshot,
        error=_router_error(),
    )


def _assert_snapshot_projection(registry: Any, snapshot: CommandStateSnapshot) -> None:
    from movix.ui.qt.command_actions import _COMMAND_REASON_TEXT

    for command_id in _PRODUCT_COMMAND_IDS:
        state = snapshot.state_for(command_id)
        action = registry.action_for(command_id)

        assert action.isVisible() is state.visible
        assert action.isEnabled() is state.enabled
        if action.isCheckable():
            assert action.isChecked() is state.checked
        if state.enabled:
            assert action.statusTip() == ""
        else:
            expected_text = _COMMAND_REASON_TEXT[state.reason_code]
            assert action.toolTip() == expected_text
            assert action.statusTip() == expected_text


def _interaction() -> CommandInteractionContext:
    return CommandInteractionContext(
        focus_scope=FocusScope.GLOBAL,
        modal_active=False,
        timeline_drag_active=False,
        selection=SelectionSummary(),
        media_panel_visible=False,
        export_panel_visible=False,
        theme_light_active=True,
        canvas_preset_selected=True,
    )


def test_bridge_holds_the_existing_router_and_registry_only(registry: Any) -> None:
    from PySide6.QtGui import QAction

    router = _RecordingRouter(snapshots=())
    bridge = _bridge(router, registry)
    try:
        assert bridge._router is router
        assert bridge._registry is registry
        assert len(registry.findChildren(QAction)) == 22
    finally:
        bridge.close()


def test_refresh_reads_once_and_projects_the_complete_snapshot(registry: Any) -> None:
    snapshot = _snapshot(
        7,
        document_revision=11,
        overrides={
            CommandId.DOCUMENT_SAVE: _visible_state(
                CommandId.DOCUMENT_SAVE,
                enabled=False,
                reason_code=app.CommandReasonCode.DOCUMENT_CLEAN,
            ),
            CommandId.PLAYBACK_TOGGLE: _visible_state(
                CommandId.PLAYBACK_TOGGLE,
                checked=True,
            ),
        },
    )
    router = _RecordingRouter(snapshots=(snapshot,))
    bridge = _bridge(router, registry)
    try:
        assert bridge.refresh() is snapshot

        assert router.snapshot_calls == 1
        assert router.dispatch_calls == 0
        _assert_snapshot_projection(registry, snapshot)
    finally:
        bridge.close()


def test_action_trigger_uses_a_fresh_snapshot_and_dispatches_once(
    registry: Any,
    qt_app: Any,
) -> None:
    old_snapshot = _snapshot(
        1,
        session_id="old-session",
        document_revision=2,
    )
    fresh_snapshot = _snapshot(
        8,
        session_id="fresh-session",
        document_revision=13,
        overrides={
            CommandId.DOCUMENT_SAVE: _visible_state(
                CommandId.DOCUMENT_SAVE,
                enabled=False,
                reason_code=app.CommandReasonCode.DOCUMENT_CLEAN,
            )
        },
    )
    result = _rejected_result(CommandId.DOCUMENT_SAVE, fresh_snapshot)
    seen_enabled_values: list[bool] = []

    def observe_dispatch(_invocation: CommandInvocation) -> None:
        action = registry.action_for(CommandId.DOCUMENT_SAVE)
        seen_enabled_values.append(action.isEnabled())

    router = _RecordingRouter(
        snapshots=(fresh_snapshot,),
        results=(result,),
        on_dispatch=observe_dispatch,
    )
    assert registry.apply_snapshot(old_snapshot) is True
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        registry.action_for(CommandId.DOCUMENT_SAVE).trigger()
        qt_app.processEvents()

        assert router.snapshot_calls == 1
        assert router.dispatch_calls == 1
        assert len(router.invocations) == 1
        invocation = router.invocations[0]
        assert invocation.command_id is CommandId.DOCUMENT_SAVE
        assert invocation.session_id == fresh_snapshot.session_id
        assert invocation.document_revision == fresh_snapshot.document_revision
        assert invocation.command_revision == fresh_snapshot.command_revision
        assert invocation.payload is None
        assert invocation.continuation_id is None
        assert seen_enabled_values == [False]
        assert emitted == [result]
    finally:
        bridge.close()


def test_programmatic_dispatch_preserves_the_typed_payload_identity(
    registry: Any,
) -> None:
    fresh_snapshot = _snapshot(3, document_revision=9)
    result_snapshot = _snapshot(4, document_revision=10)
    result = CommandResult(
        CommandResultStatus.EXECUTED,
        CommandId.DOCUMENT_NEW,
        result_snapshot,
    )
    payload = NewProjectCommandPayload(
        Path.cwd() / "bridge-project.movix",
        replace_existing=False,
    )
    router = _RecordingRouter(
        snapshots=(fresh_snapshot,),
        results=(result,),
    )
    bridge = _bridge(router, registry)
    try:
        assert bridge.dispatch(CommandId.DOCUMENT_NEW, payload) is result

        invocation = router.invocations[0]
        assert invocation.payload is payload
        assert invocation.session_id == fresh_snapshot.session_id
        assert invocation.document_revision == fresh_snapshot.document_revision
        assert invocation.command_revision == fresh_snapshot.command_revision
        assert invocation.continuation_id is None
    finally:
        bridge.close()


def test_result_snapshot_is_projected_before_the_result_observer_runs(
    registry: Any,
) -> None:
    fresh_snapshot = _snapshot(4)
    result_snapshot = _snapshot(
        5,
        overrides={
            CommandId.HELP_ABOUT: _visible_state(
                CommandId.HELP_ABOUT,
                enabled=False,
                reason_code=app.CommandReasonCode.MODAL_ACTIVE,
            )
        },
    )
    result = _rejected_result(CommandId.HELP_ABOUT, result_snapshot)
    router = _RecordingRouter(
        snapshots=(fresh_snapshot,),
        results=(result,),
    )
    bridge = _bridge(router, registry)
    observed: list[tuple[object, bool, str]] = []
    action = registry.action_for(CommandId.HELP_ABOUT)
    bridge.result_ready.connect(
        lambda received: observed.append(
            (received, action.isEnabled(), action.statusTip())
        )
    )
    try:
        assert bridge.dispatch(CommandId.HELP_ABOUT) is result

        assert observed == [
            (result, False, "请先完成当前对话框"),
        ]
    finally:
        bridge.close()


@pytest.mark.parametrize(
    ("command_id", "result_factory"),
    (
        (
            CommandId.HELP_ABOUT,
            lambda snapshot: CommandResult(
                CommandResultStatus.EXECUTED,
                CommandId.HELP_ABOUT,
                snapshot,
            ),
        ),
        (
            CommandId.HELP_ABOUT,
            lambda snapshot: _rejected_result(CommandId.HELP_ABOUT, snapshot),
        ),
        (
            CommandId.HELP_ABOUT,
            lambda snapshot: CommandResult(
                CommandResultStatus.COMMAND_STATE_STALE,
                CommandId.HELP_ABOUT,
                snapshot,
                error=_router_error("router/command_state_stale"),
            ),
        ),
        (
            CommandId.DOCUMENT_NEW,
            lambda snapshot: CommandResult(
                CommandResultStatus.DIALOG_REQUIRED,
                CommandId.DOCUMENT_NEW,
                snapshot,
                dialog=CommandDialogRequest(
                    CommandDialogKind.NEW_PROJECT_TARGET,
                    CommandId.DOCUMENT_NEW,
                ),
            ),
        ),
        (
            CommandId.HELP_ABOUT,
            lambda snapshot: CommandResult(
                CommandResultStatus.EFFECT_REQUIRED,
                CommandId.HELP_ABOUT,
                snapshot,
                effect=CommandShellEffect(CommandShellEffectKind.SHOW_ABOUT),
            ),
        ),
        (
            CommandId.EXPORT_START,
            lambda snapshot: CommandResult(
                CommandResultStatus.PENDING,
                CommandId.EXPORT_START,
                snapshot,
                continuation=CommandContinuation(
                    CommandContinuationKind.EXPORT_JOB,
                    CommandId.EXPORT_START,
                    snapshot.session_id,
                ),
            ),
        ),
    ),
    ids=(
        "executed",
        "rejected",
        "command-state-stale",
        "dialog-required",
        "effect-required",
        "pending",
    ),
)
def test_representative_result_statuses_are_forwarded_without_rewriting(
    registry: Any,
    command_id: CommandId,
    result_factory: Callable[[CommandStateSnapshot], CommandResult],
) -> None:
    fresh_snapshot = _snapshot(20)
    result_snapshot = _snapshot(21)
    result = result_factory(result_snapshot)
    router = _RecordingRouter(
        snapshots=(fresh_snapshot,),
        results=(result,),
    )
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        assert bridge.dispatch(command_id) is result

        assert emitted == [result]
        assert router.snapshot_calls == 1
        assert router.dispatch_calls == 1
        assert router.continue_pending_calls == 0
        _assert_snapshot_projection(registry, result_snapshot)
    finally:
        bridge.close()


def test_stale_result_is_not_retried(registry: Any) -> None:
    fresh_snapshot = _snapshot(30)
    result = CommandResult(
        CommandResultStatus.COMMAND_STATE_STALE,
        CommandId.DOCUMENT_SAVE,
        _snapshot(31),
        error=_router_error("router/command_state_stale"),
    )
    router = _RecordingRouter(
        snapshots=(fresh_snapshot,),
        results=(result,),
    )
    bridge = _bridge(router, registry)
    try:
        assert bridge.dispatch(CommandId.DOCUMENT_SAVE) is result

        assert router.snapshot_calls == 1
        assert router.dispatch_calls == 1
        assert router.continue_pending_calls == 0
    finally:
        bridge.close()


def test_dialog_required_is_not_interpreted_or_opened(registry: Any) -> None:
    fresh_snapshot = _snapshot(40)
    result = CommandResult(
        CommandResultStatus.DIALOG_REQUIRED,
        CommandId.DOCUMENT_NEW,
        _snapshot(41),
        dialog=CommandDialogRequest(
            CommandDialogKind.NEW_PROJECT_TARGET,
            CommandId.DOCUMENT_NEW,
        ),
    )
    router = _RecordingRouter(
        snapshots=(fresh_snapshot,),
        results=(result,),
    )
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        assert bridge.dispatch(CommandId.DOCUMENT_NEW) is result

        assert emitted == [result]
        assert router.snapshot_calls == 1
        assert router.dispatch_calls == 1
        assert router.continue_pending_calls == 0
    finally:
        bridge.close()


def test_pending_does_not_call_continue_pending(registry: Any) -> None:
    fresh_snapshot = _snapshot(50)
    result_snapshot = _snapshot(51)
    result = CommandResult(
        CommandResultStatus.PENDING,
        CommandId.EXPORT_START,
        result_snapshot,
        continuation=CommandContinuation(
            CommandContinuationKind.EXPORT_JOB,
            CommandId.EXPORT_START,
            result_snapshot.session_id,
        ),
    )
    router = _RecordingRouter(
        snapshots=(fresh_snapshot,),
        results=(result,),
    )
    bridge = _bridge(router, registry)
    try:
        assert bridge.dispatch(CommandId.EXPORT_START) is result

        assert router.dispatch_calls == 1
        assert router.continue_pending_calls == 0
    finally:
        bridge.close()


def test_snapshot_failures_are_not_converted_to_results(registry: Any) -> None:
    failure = RuntimeError("snapshot failed")
    router = _RecordingRouter(snapshots=(failure,))
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        with pytest.raises(RuntimeError) as raised:
            bridge.refresh()

        assert raised.value is failure
        assert router.snapshot_calls == 1
        assert router.dispatch_calls == 0
        assert emitted == []
    finally:
        bridge.close()


def test_snapshot_wrong_type_and_projection_violation_fail_fast(
    registry: Any,
) -> None:
    router = _RecordingRouter(snapshots=(object(),))
    bridge = _bridge(router, registry)
    try:
        with pytest.raises(TypeError, match="router.snapshot\\(\\) must return"):
            bridge.refresh()
        assert router.dispatch_calls == 0
    finally:
        bridge.close()

    malformed_snapshot = _snapshot(1)
    object.__setattr__(malformed_snapshot, "states", malformed_snapshot.states[:-1])
    malformed_router = _RecordingRouter(snapshots=(malformed_snapshot,))
    malformed_bridge = _bridge(malformed_router, registry)
    try:
        with pytest.raises(ValueError, match="every CommandId"):
            malformed_bridge.refresh()
        assert malformed_router.dispatch_calls == 0
    finally:
        malformed_bridge.close()


def test_router_dispatch_exception_propagates_without_a_fake_result(
    registry: Any,
) -> None:
    fresh_snapshot = _snapshot(60)
    failure = RuntimeError("dispatch failed")
    router = _RecordingRouter(
        snapshots=(fresh_snapshot,),
        dispatch_error=failure,
    )
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        with pytest.raises(RuntimeError) as raised:
            bridge.dispatch(CommandId.HELP_ABOUT)

        assert raised.value is failure
        assert router.dispatch_calls == 1
        assert emitted == []
    finally:
        bridge.close()


def test_non_result_return_is_rejected_without_notification(registry: Any) -> None:
    router = _RecordingRouter(
        snapshots=(_snapshot(70),),
        results=(object(),),
    )
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        with pytest.raises(TypeError, match="router.dispatch\\(\\) must return"):
            bridge.dispatch(CommandId.HELP_ABOUT)

        assert router.dispatch_calls == 1
        assert emitted == []
    finally:
        bridge.close()


def test_wrong_result_command_id_is_rejected_without_notification(
    registry: Any,
) -> None:
    router = _RecordingRouter(
        snapshots=(_snapshot(80),),
        results=(
            CommandResult(
                CommandResultStatus.EXECUTED,
                CommandId.DOCUMENT_NEW,
                _snapshot(81),
            ),
        ),
    )
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        with pytest.raises(ValueError, match="command_id must match"):
            bridge.dispatch(CommandId.HELP_ABOUT)

        assert emitted == []
    finally:
        bridge.close()


def test_result_revision_rollback_is_rejected_without_notification(
    registry: Any,
) -> None:
    router = _RecordingRouter(
        snapshots=(_snapshot(90),),
        results=(
            CommandResult(
                CommandResultStatus.EXECUTED,
                CommandId.HELP_ABOUT,
                _snapshot(89),
            ),
        ),
    )
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        with pytest.raises(ValueError, match="must not decrease"):
            bridge.dispatch(CommandId.HELP_ABOUT)

        assert emitted == []
    finally:
        bridge.close()


def test_same_revision_with_different_action_presentation_fails_fast(
    registry: Any,
) -> None:
    fresh_snapshot = _snapshot(100)
    conflicting_snapshot = _snapshot(
        100,
        overrides={
            CommandId.HELP_ABOUT: _visible_state(
                CommandId.HELP_ABOUT,
                enabled=False,
                reason_code=app.CommandReasonCode.MODAL_ACTIVE,
            )
        },
    )
    router = _RecordingRouter(
        snapshots=(fresh_snapshot,),
        results=(_rejected_result(CommandId.HELP_ABOUT, conflicting_snapshot),),
    )
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        with pytest.raises(ValueError, match="same command_revision"):
            bridge.dispatch(CommandId.HELP_ABOUT)

        assert registry.action_for(CommandId.HELP_ABOUT).isEnabled() is True
        assert emitted == []
    finally:
        bridge.close()


def test_close_is_idempotent_disconnects_the_trigger_and_rejects_later_calls(
    registry: Any,
    qt_app: Any,
) -> None:
    snapshot = _snapshot(110)
    result = CommandResult(
        CommandResultStatus.EXECUTED,
        CommandId.HELP_ABOUT,
        snapshot,
    )
    router = _RecordingRouter(
        snapshots=(snapshot, snapshot),
        results=(result,),
    )
    bridge = _bridge(router, registry)
    try:
        bridge.refresh()
        action = registry.action_for(CommandId.HELP_ABOUT)
        action.trigger()
        qt_app.processEvents()
        assert router.dispatch_calls == 1

        bridge.close()
        bridge.close()
        action.trigger()
        qt_app.processEvents()

        assert router.dispatch_calls == 1
        assert registry.action_for(CommandId.HELP_ABOUT) is action
        with pytest.raises(RuntimeError, match="is closed"):
            bridge.refresh()
        with pytest.raises(RuntimeError, match="is closed"):
            bridge.dispatch(CommandId.HELP_ABOUT)
    finally:
        bridge.close()


def test_real_router_offscreen_new_action_returns_a_typed_target_dialog(
    registry: Any,
    qt_app: Any,
) -> None:
    session = DocumentSession(storage=FakeProjectStorage())
    provider = _CommandContextProvider(
        document_session=session,
        interaction_provider=_interaction,
    )
    router = CommandRouter(
        command_state=CommandStateCoordinator(
            available_commands=(CommandId.DOCUMENT_NEW,),
        ),
        context_provider=provider,
    )
    bridge = _bridge(router, registry)
    emitted: list[object] = []
    bridge.result_ready.connect(emitted.append)
    try:
        first_snapshot = bridge.refresh()
        assert first_snapshot.session_id is None
        assert registry.action_for(CommandId.DOCUMENT_NEW).isEnabled() is True

        registry.action_for(CommandId.DOCUMENT_NEW).trigger()
        qt_app.processEvents()

        assert len(emitted) == 1
        result = emitted[0]
        assert isinstance(result, CommandResult)
        assert result.status is CommandResultStatus.DIALOG_REQUIRED
        assert result.command_id is CommandId.DOCUMENT_NEW
        assert result.dialog == CommandDialogRequest(
            CommandDialogKind.NEW_PROJECT_TARGET,
            CommandId.DOCUMENT_NEW,
        )
    finally:
        bridge.close()


def test_bridge_stays_private_and_has_no_forbidden_runtime_dependencies() -> None:
    import movix.ui.qt as qt

    source = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "ui"
        / "qt"
        / "command_dispatch.py"
    ).read_text(encoding="utf-8")

    assert len(app.__all__) == 105
    assert len(set(app.__all__)) == 105
    assert len(qt.__all__) == 20
    assert len(set(qt.__all__)) == 20
    assert "_QtCommandDispatchBridge" not in qt.__all__
    assert not hasattr(qt, "_QtCommandDispatchBridge")
    for forbidden in (
        "from movix.core",
        "import movix.core",
        "from movix.export",
        "import movix.export",
        "DocumentSession",
        "TimelineEditCoordinator",
        "AVPreviewCoordinator",
        "QTimer",
        "QThread",
        "threading",
        "Thread",
        "QDialog",
        "QWidget",
        "QMainWindow",
        "continue_pending",
        "CommandBus",
    ):
        assert forbidden not in source
