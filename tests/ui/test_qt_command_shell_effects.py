from __future__ import annotations

import importlib.util
import os
from collections import deque
from dataclasses import FrozenInstanceError, dataclass, fields, is_dataclass
from pathlib import Path
from typing import Any

import pytest

import movix.app as app
from movix.app import (
    CommandId,
    CommandResult,
    CommandResultStatus,
    CommandRouter,
    CommandShellEffect,
    CommandShellEffectKind,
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
_EFFECT_CASES = (
    (
        CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
        CommandId.VIEW_MEDIA_PANEL,
        "set_media_panel_visible",
        "media_panel_unavailable",
        {"target_visible": True},
        (True,),
    ),
    (
        CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
        CommandId.EXPORT_OPEN_PANEL,
        "set_export_panel_visible",
        "export_panel_unavailable",
        {"target_visible": False},
        (False,),
    ),
    (
        CommandShellEffectKind.ACTIVATE_LIGHT_THEME,
        CommandId.VIEW_THEME_LIGHT,
        "activate_light_theme",
        "theme_activation_failed",
        {},
        (),
    ),
    (
        CommandShellEffectKind.ACTIVATE_DARK_THEME,
        CommandId.VIEW_THEME_DARK,
        "activate_dark_theme",
        "theme_activation_failed",
        {},
        (),
    ),
    (
        CommandShellEffectKind.SHOW_ABOUT,
        CommandId.HELP_ABOUT,
        "show_about",
        "about_unavailable",
        {},
        (),
    ),
    (
        CommandShellEffectKind.OPEN_OUTPUT,
        CommandId.EXPORT_OPEN_OUTPUT,
        "open_output",
        "output_open_failed",
        {"output_path": Path.cwd() / "output.mp4"},
        (Path.cwd() / "output.mp4",),
    ),
    (
        CommandShellEffectKind.CLOSE_APPLICATION,
        CommandId.APPLICATION_EXIT,
        "close_application",
        "terminal_close_unavailable",
        {},
        (),
    ),
)
_EFFECT_COMMAND_IDS = {case[0]: case[1] for case in _EFFECT_CASES}


class _RecordingRouter(CommandRouter):
    def __init__(self, *, snapshots: tuple[object, ...] = ()) -> None:
        self._snapshots = deque(snapshots)
        self.snapshot_calls = 0
        self.dispatch_calls = 0
        self.continue_pending_calls = 0

    def snapshot(self) -> object:
        self.snapshot_calls += 1
        if not self._snapshots:
            raise AssertionError("snapshot() was called more often than expected")
        value = self._snapshots.popleft()
        if isinstance(value, BaseException):
            raise value
        return value

    def dispatch(self, _invocation: object) -> object:
        self.dispatch_calls += 1
        raise AssertionError("shell effect driver must not dispatch")

    def continue_pending(self, _invocation: object) -> object:
        self.continue_pending_calls += 1
        raise AssertionError("shell effect driver must not continue pending work")


class _UnusedDialogPort:
    def _unexpected(self) -> None:
        raise AssertionError("shell effect driver must not open a dialog")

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


class _RecordingPort:
    def __init__(
        self,
        *,
        outcomes: dict[str, object] | None = None,
        events: list[object] | None = None,
    ) -> None:
        self._outcomes = {} if outcomes is None else outcomes
        self.events = [] if events is None else events
        self.calls: list[tuple[str, tuple[object, ...]]] = []
        self.closed = False

    def set_media_panel_visible(self, target_visible: bool) -> object:
        return self._call("set_media_panel_visible", target_visible)

    def set_export_panel_visible(self, target_visible: bool) -> object:
        return self._call("set_export_panel_visible", target_visible)

    def activate_light_theme(self) -> object:
        return self._call("activate_light_theme")

    def activate_dark_theme(self) -> object:
        return self._call("activate_dark_theme")

    def show_about(self) -> object:
        return self._call("show_about")

    def open_output(self, output_path: Path) -> object:
        return self._call("open_output", output_path)

    def close_application(self) -> object:
        return self._call("close_application")

    def close(self) -> None:
        self.closed = True

    def _call(self, name: str, *arguments: object) -> object:
        self.calls.append((name, arguments))
        self.events.append(("port", name, arguments))
        outcome = self._outcomes.get(name)
        if isinstance(outcome, BaseException):
            raise outcome
        if outcome is None:
            self.events.append(("owner-committed", name))
        return outcome


@dataclass(slots=True)
class _Harness:
    router: _RecordingRouter
    registry: Any
    bridge: Any
    result_driver: Any
    continuation_driver: Any
    shell_drivers: list[Any]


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
        continuation_driver = _QtCommandContinuationDriver(
            result_driver=result_driver,
            router=router,
            registry=registry,
        )
        harness = _Harness(
            router,
            registry,
            bridge,
            result_driver,
            continuation_driver,
            [],
        )
        harnesses.append(harness)
        return harness

    try:
        yield create
    finally:
        for harness in reversed(harnesses):
            for driver in reversed(harness.shell_drivers):
                driver.close()
                try:
                    driver.deleteLater()
                except RuntimeError:
                    pass
            harness.continuation_driver.close()
            harness.result_driver.close()
            harness.bridge.close()
            harness.registry.close()
            harness.continuation_driver.deleteLater()
            harness.result_driver.deleteLater()
            harness.bridge.deleteLater()
            harness.registry.deleteLater()
        qt_app.processEvents()


def _shell_driver(harness: _Harness, port: object, parent: object = None) -> Any:
    from movix.ui.qt.command_shell_effects import _QtCommandShellEffectDriver

    driver = _QtCommandShellEffectDriver(
        continuation_driver=harness.continuation_driver,
        bridge=harness.bridge,
        effect_port=port,
        parent=parent,
    )
    harness.shell_drivers.append(driver)
    return driver


def _snapshot(
    command_revision: int,
    *,
    document_revision: int = 1,
    save_enabled: bool = True,
) -> CommandStateSnapshot:
    return CommandStateSnapshot(
        session_id="session-1",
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


def _effect_result(
    kind: CommandShellEffectKind,
    snapshot: CommandStateSnapshot,
    **effect_fields: object,
) -> CommandResult:
    return CommandResult(
        CommandResultStatus.EFFECT_REQUIRED,
        _EFFECT_COMMAND_IDS[kind],
        snapshot,
        effect=CommandShellEffect(kind, **effect_fields),
    )


def test_failure_and_completion_are_frozen_slots_strict_values() -> None:
    from movix.ui.qt.command_shell_effects import (
        _QtCommandShellEffectCompletion,
        _QtCommandShellEffectFailure,
    )

    failure = _QtCommandShellEffectFailure("about_unavailable")
    completion = _QtCommandShellEffectCompletion(
        CommandId.HELP_ABOUT,
        CommandShellEffectKind.SHOW_ABOUT,
        _snapshot(1),
        failure,
    )

    for value, names in (
        (failure, ("code",)),
        (completion, ("command_id", "effect_kind", "snapshot", "failure")),
    ):
        assert is_dataclass(value)
        assert tuple(field.name for field in fields(value)) == names
        assert hasattr(value, "__slots__")
        assert not hasattr(value, "__dict__")
    with pytest.raises(FrozenInstanceError):
        failure.code = "other"  # type: ignore[misc]
    with pytest.raises(TypeError, match="code must be a string"):
        _QtCommandShellEffectFailure(1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="code must be non-empty"):
        _QtCommandShellEffectFailure(" \t")
    with pytest.raises(TypeError, match="command_id must be"):
        _QtCommandShellEffectCompletion(
            "help.about",  # type: ignore[arg-type]
            CommandShellEffectKind.SHOW_ABOUT,
            _snapshot(1),
        )
    with pytest.raises(TypeError, match="snapshot must be"):
        _QtCommandShellEffectCompletion(
            CommandId.HELP_ABOUT,
            CommandShellEffectKind.SHOW_ABOUT,
            object(),  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="effect_kind is not valid"):
        _QtCommandShellEffectCompletion(
            CommandId.HELP_ABOUT,
            CommandShellEffectKind.ACTIVATE_LIGHT_THEME,
            _snapshot(1),
        )


def test_constructor_validates_parent_concrete_inputs_and_typed_port(
    make_harness: Any,
) -> None:
    from PySide6.QtCore import QObject
    from movix.ui.qt.command_shell_effects import _QtCommandShellEffectDriver

    harness = make_harness(_RecordingRouter())
    parent = QObject()
    driver = _shell_driver(harness, _RecordingPort(), parent)

    assert driver.parent() is parent
    with pytest.raises(TypeError, match="parent must be"):
        _QtCommandShellEffectDriver(
            continuation_driver=harness.continuation_driver,
            bridge=harness.bridge,
            effect_port=_RecordingPort(),
            parent=object(),
        )
    with pytest.raises(TypeError, match="continuation_driver must be"):
        _QtCommandShellEffectDriver(
            continuation_driver=object(),
            bridge=harness.bridge,
            effect_port=_RecordingPort(),
        )
    with pytest.raises(TypeError, match="bridge must be"):
        _QtCommandShellEffectDriver(
            continuation_driver=harness.continuation_driver,
            bridge=object(),
            effect_port=_RecordingPort(),
        )


@pytest.mark.parametrize(
    ("port", "message"),
    (
        (object(), "effect_port.set_media_panel_visible must be callable"),
        (
            type("MissingMethodPort", (), {"set_media_panel_visible": None})(),
            "effect_port.set_media_panel_visible must be callable",
        ),
        (
            type(
                "WrongSignaturePort",
                (),
                {
                    "set_media_panel_visible": lambda self: None,
                    "set_export_panel_visible": lambda self, value: None,
                    "activate_light_theme": lambda self: None,
                    "activate_dark_theme": lambda self: None,
                    "show_about": lambda self: None,
                    "open_output": lambda self, value: None,
                    "close_application": lambda self: None,
                },
            )(),
            "effect_port.set_media_panel_visible has an incompatible signature",
        ),
    ),
)
def test_constructor_rejects_missing_noncallable_or_incompatible_port_methods(
    make_harness: Any,
    port: object,
    message: str,
) -> None:
    harness = make_harness(_RecordingRouter())

    with pytest.raises(TypeError, match=message):
        _shell_driver(harness, port)


@pytest.mark.parametrize(
    ("kind", "command_id", "method", "failure_code", "effect_fields", "arguments"),
    _EFFECT_CASES,
    ids=(case[2] for case in _EFFECT_CASES),
)
def test_every_effect_has_one_exact_typed_mapping_and_fresh_completion(
    make_harness: Any,
    kind: CommandShellEffectKind,
    command_id: CommandId,
    method: str,
    failure_code: str,
    effect_fields: dict[str, object],
    arguments: tuple[object, ...],
) -> None:
    fresh = _snapshot(2)
    harness = make_harness(_RecordingRouter(snapshots=(fresh,)))
    port = _RecordingPort()
    driver = _shell_driver(harness, port)
    result = _effect_result(kind, _snapshot(1), **effect_fields)
    forwarded: list[object] = []
    completions: list[object] = []
    driver.result_ready.connect(forwarded.append)
    driver.effect_finished.connect(completions.append)

    harness.continuation_driver.result_ready.emit(result)

    assert result.command_id is command_id
    assert port.calls == [(method, arguments)]
    assert harness.router.snapshot_calls == 1
    assert forwarded == []
    assert len(completions) == 1
    completion = completions[0]
    assert completion.command_id is command_id
    assert completion.effect_kind is kind
    assert completion.snapshot is fresh
    assert completion.failure is None
    assert failure_code


def test_panel_arguments_are_strict_bools_and_open_output_uses_the_normalized_path(
    make_harness: Any,
) -> None:
    media_result = _effect_result(
        CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
        _snapshot(1),
        target_visible=True,
    )
    export_result = _effect_result(
        CommandShellEffectKind.SET_EXPORT_PANEL_VISIBLE,
        _snapshot(1),
        target_visible=False,
    )
    object.__setattr__(media_result.effect, "target_visible", 1)
    object.__setattr__(export_result.effect, "target_visible", "false")
    for result in (media_result, export_result):
        harness = make_harness(_RecordingRouter())
        port = _RecordingPort()
        driver = _shell_driver(harness, port)
        with pytest.raises(TypeError, match="effect.target_visible must be a bool"):
            driver._on_result_ready(result)
        assert port.calls == []
        assert harness.router.snapshot_calls == 0

    output_path = (Path.cwd() / "export" / "result.mp4").resolve()
    fresh = _snapshot(3)
    harness = make_harness(_RecordingRouter(snapshots=(fresh,)))
    port = _RecordingPort()
    driver = _shell_driver(harness, port)
    result = _effect_result(
        CommandShellEffectKind.OPEN_OUTPUT,
        _snapshot(2),
        output_path=output_path,
    )

    driver._on_result_ready(result)

    assert result.effect is not None
    assert port.calls == [("open_output", (result.effect.output_path,))]
    assert port.calls[0][1][0] == output_path
    assert port.calls[0][1][0].is_absolute()


@pytest.mark.parametrize(
    ("kind", "method"),
    tuple(
        (case[0], case[2])
        for case in _EFFECT_CASES
        if case[2]
        in {
            "activate_light_theme",
            "activate_dark_theme",
            "show_about",
            "close_application",
        }
    ),
    ids=(
        "activate_light_theme",
        "activate_dark_theme",
        "show_about",
        "close_application",
    ),
)
def test_no_argument_effect_methods_receive_no_synthetic_arguments(
    make_harness: Any,
    kind: CommandShellEffectKind,
    method: str,
) -> None:
    harness = make_harness(_RecordingRouter(snapshots=(_snapshot(2),)))
    port = _RecordingPort()
    driver = _shell_driver(harness, port)

    driver._on_result_ready(_effect_result(kind, _snapshot(1)))

    assert port.calls == [(method, ())]


def test_effect_success_commits_before_refresh_registry_and_completion(
    make_harness: Any,
) -> None:
    events: list[object] = []
    fresh = _snapshot(2, save_enabled=False)
    router = _RecordingRouter(snapshots=(fresh,))
    harness = make_harness(router)
    original_apply_snapshot = harness.registry.apply_snapshot
    original_refresh = harness.bridge.refresh

    def apply_snapshot(snapshot: CommandStateSnapshot) -> bool:
        events.append(("registry", snapshot))
        return original_apply_snapshot(snapshot)

    def refresh() -> CommandStateSnapshot:
        events.append(("refresh",))
        return original_refresh()

    harness.registry.apply_snapshot = apply_snapshot
    harness.bridge.refresh = refresh
    port = _RecordingPort(events=events)
    driver = _shell_driver(harness, port)
    completions: list[object] = []
    driver.effect_finished.connect(
        lambda completion: (events.append(("completion", completion)), completions.append(completion))
    )
    result = _effect_result(
        CommandShellEffectKind.SET_MEDIA_PANEL_VISIBLE,
        _snapshot(1),
        target_visible=True,
    )

    driver._on_result_ready(result)

    assert [event[0] for event in events] == [
        "port",
        "owner-committed",
        "refresh",
        "registry",
        "completion",
    ]
    assert port.calls == [("set_media_panel_visible", (True,))]
    assert completions[0].snapshot is fresh
    assert harness.registry.action_for(CommandId.DOCUMENT_SAVE).isEnabled() is False


@pytest.mark.parametrize(
    ("kind", "method", "failure_code", "effect_fields"),
    tuple((case[0], case[2], case[3], case[4]) for case in _EFFECT_CASES),
    ids=(case[2] for case in _EFFECT_CASES),
)
def test_expected_failure_refreshes_once_and_completes_without_replay(
    make_harness: Any,
    kind: CommandShellEffectKind,
    method: str,
    failure_code: str,
    effect_fields: dict[str, object],
) -> None:
    expected = None
    from movix.ui.qt.command_shell_effects import _QtCommandShellEffectFailure

    expected = _QtCommandShellEffectFailure(failure_code)
    fresh = _snapshot(2)
    harness = make_harness(_RecordingRouter(snapshots=(fresh,)))
    port = _RecordingPort(outcomes={method: expected})
    driver = _shell_driver(harness, port)
    completions: list[object] = []
    driver.effect_finished.connect(completions.append)

    driver._on_result_ready(_effect_result(kind, _snapshot(1), **effect_fields))

    assert len(port.calls) == 1
    assert port.calls[0][0] == method
    assert harness.router.snapshot_calls == 1
    assert completions[0].snapshot is fresh
    assert completions[0].failure is expected


@pytest.mark.parametrize(
    ("kind", "method", "effect_fields", "invalid_code"),
    tuple(
        (
            case[0],
            case[2],
            case[4],
            next(
                other[3]
                for other in _EFFECT_CASES[index + 1 :] + _EFFECT_CASES[:index]
                if other[3] != case[3]
            ),
        )
        for index, case in enumerate(_EFFECT_CASES)
    ),
    ids=(case[2] for case in _EFFECT_CASES),
)
def test_each_typed_method_rejects_cross_unknown_or_invalid_expected_failure(
    make_harness: Any,
    kind: CommandShellEffectKind,
    method: str,
    effect_fields: dict[str, object],
    invalid_code: str,
) -> None:
    from movix.ui.qt.command_shell_effects import _QtCommandShellEffectFailure

    for code in (invalid_code, "unknown_shell_failure"):
        harness = make_harness(_RecordingRouter())
        port = _RecordingPort(
            outcomes={method: _QtCommandShellEffectFailure(code)}
        )
        driver = _shell_driver(harness, port)
        completions: list[object] = []
        driver.effect_finished.connect(completions.append)

        with pytest.raises(ValueError, match="invalid failure code"):
            driver._on_result_ready(
                _effect_result(kind, _snapshot(1), **effect_fields)
            )
        assert len(port.calls) == 1
        assert harness.router.snapshot_calls == 0
        assert completions == []


def test_invalid_return_type_and_unknown_port_exception_propagate_without_completion(
    make_harness: Any,
) -> None:
    kind = CommandShellEffectKind.SHOW_ABOUT
    method = "show_about"
    for outcome, exception in ((object(), TypeError), (RuntimeError("boom"), RuntimeError)):
        harness = make_harness(_RecordingRouter())
        port = _RecordingPort(outcomes={method: outcome})
        driver = _shell_driver(harness, port)
        completions: list[object] = []
        driver.effect_finished.connect(completions.append)

        with pytest.raises(exception):
            driver._on_result_ready(_effect_result(kind, _snapshot(1)))
        assert port.calls == [(method, ())]
        assert harness.router.snapshot_calls == 0
        assert completions == []


def test_effect_command_mismatch_is_a_protocol_violation_before_port_or_refresh(
    make_harness: Any,
) -> None:
    harness = make_harness(_RecordingRouter())
    port = _RecordingPort()
    driver = _shell_driver(harness, port)
    result = _effect_result(
        CommandShellEffectKind.ACTIVATE_LIGHT_THEME,
        _snapshot(1),
    )
    assert result.effect is not None
    object.__setattr__(result.effect, "kind", CommandShellEffectKind.SHOW_ABOUT)

    with pytest.raises(ValueError, match="effect kind is not valid"):
        driver._on_result_ready(result)
    assert port.calls == []
    assert harness.router.snapshot_calls == 0


def test_refresh_or_registry_projection_failure_does_not_complete_or_replay(
    make_harness: Any,
) -> None:
    kind = CommandShellEffectKind.ACTIVATE_LIGHT_THEME
    method = "activate_light_theme"
    wrong_snapshot = make_harness(_RecordingRouter(snapshots=(object(),)))
    wrong_port = _RecordingPort()
    wrong_driver = _shell_driver(wrong_snapshot, wrong_port)
    wrong_completions: list[object] = []
    wrong_driver.effect_finished.connect(wrong_completions.append)

    with pytest.raises(TypeError, match=r"snapshot\(\) must return"):
        wrong_driver._on_result_ready(_effect_result(kind, _snapshot(1)))
    assert wrong_port.calls == [(method, ())]
    assert wrong_completions == []

    initial = _snapshot(3, save_enabled=True)
    conflicting = _snapshot(3, save_enabled=False)
    harness = make_harness(_RecordingRouter(snapshots=(conflicting,)))
    harness.registry.apply_snapshot(initial)
    port = _RecordingPort()
    driver = _shell_driver(harness, port)
    completions: list[object] = []
    driver.effect_finished.connect(completions.append)

    with pytest.raises(ValueError, match="same command_revision"):
        driver._on_result_ready(_effect_result(kind, _snapshot(2)))
    assert port.calls == [(method, ())]
    assert harness.router.snapshot_calls == 1
    assert completions == []


def test_non_effect_result_is_transparent_without_port_refresh_or_execution(
    make_harness: Any,
) -> None:
    harness = make_harness(_RecordingRouter())
    port = _RecordingPort()
    driver = _shell_driver(harness, port)
    result = CommandResult(
        CommandResultStatus.EXECUTED,
        CommandId.DOCUMENT_SAVE,
        _snapshot(1),
    )
    forwarded: list[object] = []
    completions: list[object] = []
    driver.result_ready.connect(forwarded.append)
    driver.effect_finished.connect(completions.append)

    harness.continuation_driver.result_ready.emit(result)

    assert forwarded == [result]
    assert forwarded[0] is result
    assert completions == []
    assert port.calls == []
    assert harness.router.snapshot_calls == 0
    assert harness.router.dispatch_calls == 0
    assert harness.router.continue_pending_calls == 0


def test_close_is_idempotent_disconnects_upstream_and_prevents_later_side_effects(
    make_harness: Any,
) -> None:
    fresh = _snapshot(2)
    harness = make_harness(_RecordingRouter(snapshots=(fresh,)))
    port = _RecordingPort()
    driver = _shell_driver(harness, port)
    result = _effect_result(
        CommandShellEffectKind.CLOSE_APPLICATION,
        _snapshot(1),
    )
    forwarded: list[object] = []
    completions: list[object] = []
    driver.result_ready.connect(forwarded.append)
    driver.effect_finished.connect(completions.append)

    driver.close()
    driver.close()
    harness.continuation_driver.result_ready.emit(result)
    driver._on_result_ready(result)

    assert port.calls == []
    assert harness.router.snapshot_calls == 0
    assert forwarded == []
    assert completions == []
    assert harness.continuation_driver._closed is False
    assert harness.bridge._closed is False
    assert harness.registry._closed is False
    assert port.closed is False


def test_close_suppresses_an_already_queued_result_callback(
    make_harness: Any,
    qt_app: Any,
) -> None:
    from PySide6.QtCore import QTimer

    harness = make_harness(_RecordingRouter(snapshots=(_snapshot(2),)))
    port = _RecordingPort()
    driver = _shell_driver(harness, port)
    result = _effect_result(
        CommandShellEffectKind.SHOW_ABOUT,
        _snapshot(1),
    )
    QTimer.singleShot(0, lambda: driver._on_result_ready(result))
    driver.close()
    for _ in range(5):
        qt_app.processEvents()

    assert port.calls == []
    assert harness.router.snapshot_calls == 0


def test_driver_stays_private_has_no_public_export_or_forbidden_executor_dependencies() -> None:
    import movix.ui.qt as qt
    from movix.ui.qt import command_shell_effects

    source = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "ui"
        / "qt"
        / "command_shell_effects.py"
    ).read_text(encoding="utf-8")

    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert len(qt.__all__) == len(set(qt.__all__)) == 20
    for private_name in (
        "_QtCommandShellEffectFailure",
        "_QtCommandShellEffectCompletion",
        "_QtCommandShellEffectPort",
        "_QtCommandShellEffectDriver",
    ):
        assert private_name not in app.__all__
        assert private_name not in qt.__all__
        assert not hasattr(qt, private_name)
        assert hasattr(command_shell_effects, private_name)
    for forbidden in (
        "from movix.core",
        "import movix.core",
        "from movix.export",
        "import movix.export",
        "DocumentSession",
        "ExportCoordinator",
        "QTimer",
        "QThread",
        "threading",
        "Thread",
        "QWidget",
        "QMainWindow",
        "wait_for_terminal",
        "processEvents",
        "sleep(",
        ".dispatch(",
        "continue_pending",
        "execute(",
        "service locator",
    ):
        assert forbidden not in source
