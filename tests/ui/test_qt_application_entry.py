import importlib
import importlib.util
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _application_module():
    return importlib.import_module("movix.ui.qt.application")


def test_import_has_no_application_or_window_creation() -> None:
    from PySide6.QtWidgets import QApplication

    before = QApplication.instance()
    assert _application_module() is not None
    assert QApplication.instance() is before


def test_invalid_argv_returns_two_without_qt_or_window(monkeypatch) -> None:
    module = _application_module()

    class _NoTouchApplication:
        @staticmethod
        def instance():
            raise AssertionError("Qt touched")

    monkeypatch.setattr(module, "QApplication", _NoTouchApplication)
    monkeypatch.setattr(module, "_QtSemanticThemeOwner", lambda **_: (_ for _ in ()).throw(
        AssertionError("theme touched")
    ))
    monkeypatch.setattr(module, "WorkspaceWindow", lambda: (_ for _ in ()).throw(
        AssertionError("window touched")
    ))
    assert module.main(["--unknown-option"]) == 2


class _FakeApplication:
    instances = []
    exec_calls = 0
    on_exec = None
    exit_code = 0

    def __init__(self, argv):
        self.argv = list(argv)
        type(self).instances.append(self)

    @classmethod
    def instance(cls):
        return None

    def exec(self):
        type(self).exec_calls += 1
        if type(self).on_exec is not None:
            type(self).on_exec()
        return type(self).exit_code


class _FakeThemeOwner:
    instances = []
    events = []
    fail = False
    fail_error = None

    def __init__(self, *, application, _diagnostics_observer=None):
        type(self).events.append("theme")
        self.diagnostics_observer = _diagnostics_observer
        if type(self).fail:
            error = type(self).fail_error
            if error is None:
                error = RuntimeError("theme resource failure")
            raise error
        type(self).instances.append(self)

    def _restore_application_visuals(self):
        type(self).events.append("restore")


class _FakeWindow:
    instances = []
    open_calls = []
    new_calls = []
    show_calls = 0
    closed = True
    result = None

    def __init__(self, *, _diagnostics_runtime=None):
        _FakeThemeOwner.events.append("window")
        type(self).instances.append(self)
        self.diagnostics_runtime = _diagnostics_runtime
        self.workspace = SimpleNamespace(
            observe=lambda: SimpleNamespace(
                status=SimpleNamespace(value="closed" if type(self).closed else "active")
            )
        )

    def _install_semantic_theme_owner(self, owner):
        _FakeThemeOwner.events.append("install")

    def show(self):
        type(self).show_calls += 1

    def open_project(self, path):
        type(self).open_calls.append(path)
        return type(self).result

    def new_project(self, path):
        type(self).new_calls.append(path)
        return type(self).result


class _FakeDiagnosticsRuntime:
    instances = []
    events = []
    terminal_capabilities = []
    observer_calls = 0

    def __init__(self, *, _terminal_capability=None):
        type(self).instances.append(self)
        type(self).events.append("created")
        type(self).terminal_capabilities.append(_terminal_capability)
        self.observer = object()

    def _workspace_observer(self):
        type(self).observer_calls += 1
        return self.observer

    def close(self):
        type(self).events.append("closed")


class _FakeFatalBridge:
    events = []

    def remove(self) -> None:
        type(self).events.append("bridge_removed")

    def _handle_exception(self, exception_type, traceback) -> None:
        type(self).events.append(("fatal", exception_type, traceback))


@pytest.fixture
def fake_application(monkeypatch):
    module = _application_module()
    _FakeApplication.instances = []
    _FakeApplication.exec_calls = 0
    _FakeApplication.on_exec = None
    _FakeApplication.exit_code = 0
    _FakeThemeOwner.instances = []
    _FakeThemeOwner.events = []
    _FakeThemeOwner.fail = False
    _FakeThemeOwner.fail_error = None
    _FakeWindow.instances = []
    _FakeWindow.open_calls = []
    _FakeWindow.new_calls = []
    _FakeWindow.show_calls = 0
    _FakeWindow.closed = True
    _FakeWindow.result = None
    _FakeDiagnosticsRuntime.instances = []
    _FakeDiagnosticsRuntime.events = []
    _FakeDiagnosticsRuntime.terminal_capabilities = []
    _FakeDiagnosticsRuntime.observer_calls = 0
    _FakeFatalBridge.events = []
    monkeypatch.setattr(module, "QApplication", _FakeApplication)
    monkeypatch.setattr(module, "_QtSemanticThemeOwner", _FakeThemeOwner)
    monkeypatch.setattr(module, "WorkspaceWindow", _FakeWindow)
    monkeypatch.setattr(module, "create_local_diagnostics_runtime", _FakeDiagnosticsRuntime)
    monkeypatch.setattr(
        module,
        "_install_fatal_diagnostics_bridge",
        lambda application, runtime: _FakeFatalBridge(),
    )
    return module


def test_theme_is_applied_before_window_and_only_one_of_each_is_created(fake_application) -> None:
    assert fake_application.main([]) == 0
    assert _FakeThemeOwner.events == ["theme", "window", "install"]
    assert len(_FakeApplication.instances) == 1
    assert len(_FakeWindow.instances) == 1
    assert _FakeWindow.show_calls == 1
    assert _FakeApplication.exec_calls == 1
    assert (
        _FakeThemeOwner.instances[0].diagnostics_observer
        is _FakeDiagnosticsRuntime.instances[0].observer
    )
    assert _FakeDiagnosticsRuntime.observer_calls == 1


def test_diagnostics_runtime_is_created_once_before_show_and_closed_after_event_loop(
    fake_application,
    monkeypatch,
) -> None:
    events = _FakeDiagnosticsRuntime.events
    original_show = _FakeWindow.show

    def show(window):
        events.append("show")
        original_show(window)

    monkeypatch.setattr(_FakeWindow, "show", show)
    _FakeApplication.on_exec = lambda: events.append("event_loop_returned")

    assert fake_application.main([]) == 0
    assert len(_FakeDiagnosticsRuntime.instances) == 1
    assert events == ["created", "show", "event_loop_returned", "closed"]
    assert _FakeDiagnosticsRuntime.terminal_capabilities == [None]
    assert (
        _FakeWindow.instances[0].diagnostics_runtime
        is _FakeDiagnosticsRuntime.instances[0]
    )


def test_debug_handoff_is_consumed_before_application_and_passed_once_to_runtime(
    fake_application,
    monkeypatch,
) -> None:
    events = []
    terminal_capability = object()

    class _Handoff:
        consumed = False

        def _consume(self):
            assert not self.consumed
            self.consumed = True
            events.append("handoff")
            return terminal_capability

    class _Runtime:
        def __init__(self, *, _terminal_capability=None):
            events.append("runtime")
            assert _terminal_capability is terminal_capability
            self.observer = object()

        def _workspace_observer(self):
            return self.observer

        def close(self):
            events.append("closed")

    original_init = _FakeApplication.__init__

    def init(application, argv):
        events.append("application")
        original_init(application, argv)

    monkeypatch.setattr(_FakeApplication, "__init__", init)
    monkeypatch.setattr(fake_application, "create_local_diagnostics_runtime", _Runtime)

    handoff = _Handoff()
    assert fake_application.main([], _bootstrap_handoff=handoff) == 0
    assert events[:3] == ["handoff", "application", "runtime"]
    assert events[-1] == "closed"

    with pytest.raises(AssertionError):
        fake_application.main([], _bootstrap_handoff=handoff)


def test_pre_show_theme_failure_has_no_window(fake_application) -> None:
    theme_failure = fake_application._ThemeStartupFailure(
        "resource_unavailable",
        "theme resource failure",
    )
    _FakeThemeOwner.fail = True
    _FakeThemeOwner.fail_error = theme_failure
    assert fake_application.main([]) == 1
    assert _FakeWindow.instances == []


def test_pre_show_application_capture_failure_does_not_enter_fatal_bridge(
    fake_application,
) -> None:
    theme_failure = fake_application._ThemeStartupFailure(
        "application_capture",
        "Qt theme palette or stylesheet capture failed",
    )
    _FakeThemeOwner.fail = True
    _FakeThemeOwner.fail_error = theme_failure

    assert fake_application.main([]) == 1
    assert _FakeWindow.instances == []
    assert _FakeFatalBridge.events == ["bridge_removed"]
    assert _FakeDiagnosticsRuntime.events == ["created", "closed"]


def test_fatal_bridge_is_installed_before_theme_and_removed_before_runtime_close(
    fake_application,
    monkeypatch,
) -> None:
    events = []

    class _Runtime:
        def __init__(self, *, _terminal_capability=None):
            events.append("runtime")
            self.observer = object()

        def close(self):
            events.append("runtime_close")

        def _workspace_observer(self):
            return self.observer

    class _Bridge:
        def remove(self):
            events.append("bridge_remove")

        def _handle_exception(self, exception_type, traceback):
            events.append("fatal")

    class _Theme:
        def __init__(self, *, application, _diagnostics_observer=None):
            events.append("theme")
            assert _diagnostics_observer is not None

    original_show = _FakeWindow.show

    def show(window):
        events.append("show")
        original_show(window)

    monkeypatch.setattr(fake_application, "create_local_diagnostics_runtime", _Runtime)
    monkeypatch.setattr(
        fake_application,
        "_install_fatal_diagnostics_bridge",
        lambda application, runtime: events.append("bridge_install") or _Bridge(),
    )
    monkeypatch.setattr(fake_application, "_QtSemanticThemeOwner", _Theme)
    monkeypatch.setattr(_FakeWindow, "show", show)

    assert fake_application.main([]) == 0
    assert events == [
        "runtime",
        "bridge_install",
        "theme",
        "show",
        "bridge_remove",
        "runtime_close",
    ]


def test_fatal_bridge_install_failure_closes_runtime_and_stops_startup(
    fake_application,
    monkeypatch,
) -> None:
    old_hook_calls = []

    def old_hook(*args) -> None:
        old_hook_calls.append(args)

    def fail_install(application, runtime):
        raise RuntimeError("INSTALL_FAILURE_TOKEN_LEAK")

    monkeypatch.setattr(fake_application.sys, "excepthook", old_hook)
    monkeypatch.setattr(
        fake_application,
        "_install_fatal_diagnostics_bridge",
        fail_install,
    )

    assert fake_application.main([]) == 1
    assert _FakeDiagnosticsRuntime.events == ["created", "closed"]
    assert _FakeThemeOwner.events == []
    assert _FakeWindow.instances == []
    assert _FakeWindow.show_calls == 0
    assert _FakeApplication.exec_calls == 0
    assert old_hook_calls == []


def test_unknown_pre_show_failure_enters_fatal_bridge_without_runtime_close(
    fake_application,
    monkeypatch,
) -> None:
    fatal_inputs = []

    class _FatalExit(BaseException):
        pass

    class _Bridge:
        def remove(self):
            raise AssertionError("fatal bridge was removed")

        def _handle_exception(self, exception_type, traceback):
            fatal_inputs.append((exception_type, traceback))
            raise _FatalExit()

    monkeypatch.setattr(
        fake_application,
        "_install_fatal_diagnostics_bridge",
        lambda application, runtime: _Bridge(),
    )
    monkeypatch.setattr(
        fake_application,
        "WorkspaceWindow",
        lambda **_: (_ for _ in ()).throw(RuntimeError("TOKEN_LEAK")),
    )

    with pytest.raises(_FatalExit):
        fake_application.main([])
    assert [exception_type for exception_type, _ in fatal_inputs] == [RuntimeError]
    assert _FakeDiagnosticsRuntime.events == ["created"]


def test_unclassified_theme_exception_enters_fatal_bridge_without_creating_window(
    fake_application,
) -> None:
    _FakeThemeOwner.fail = True
    _FakeThemeOwner.fail_error = RuntimeError("unexpected theme failure")
    assert fake_application.main([]) == 1
    assert _FakeWindow.instances == []
    assert _FakeFatalBridge.events[0][0] == "fatal"
    assert _FakeFatalBridge.events[0][1] is RuntimeError


def test_existing_application_returns_three_without_taking_ownership(monkeypatch) -> None:
    module = _application_module()

    class _ExistingApplication:
        @staticmethod
        def instance():
            return object()

    monkeypatch.setattr(module, "QApplication", _ExistingApplication)
    monkeypatch.setattr(module, "_QtSemanticThemeOwner", lambda **_: (_ for _ in ()).throw(
        AssertionError("theme touched")
    ))
    assert module.main([]) == 3


def test_existing_project_uses_absolute_open_only(fake_application, tmp_path: Path) -> None:
    path = tmp_path / "existing.movix"
    path.write_bytes(b"project")
    assert fake_application.main([str(path)]) == 0
    assert _FakeWindow.open_calls == [path.resolve()]
    assert _FakeWindow.new_calls == []


def test_missing_project_uses_absolute_new_only(fake_application, tmp_path: Path) -> None:
    path = tmp_path / "missing.movix"
    assert fake_application.main([str(path)]) == 0
    assert _FakeWindow.new_calls == [path.resolve()]
    assert _FakeWindow.open_calls == []


def test_early_event_loop_exit_is_invariant_failure(fake_application) -> None:
    _FakeWindow.closed = False
    assert fake_application.main([]) == 1


def test_application_does_not_define_quit_or_second_event_loop() -> None:
    source = inspect.getsource(_application_module())
    assert "QApplication.quit" not in source
    assert "QEventLoop" not in source


def test_main_is_not_package_root_public_api() -> None:
    import movix.ui.qt as qt

    assert "main" not in qt.__all__
