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

    def __init__(self, *, application):
        type(self).events.append("theme")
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

    def __init__(self):
        _FakeThemeOwner.events.append("window")
        type(self).instances.append(self)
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
    monkeypatch.setattr(module, "QApplication", _FakeApplication)
    monkeypatch.setattr(module, "_QtSemanticThemeOwner", _FakeThemeOwner)
    monkeypatch.setattr(module, "WorkspaceWindow", _FakeWindow)
    return module


def test_theme_is_applied_before_window_and_only_one_of_each_is_created(fake_application) -> None:
    assert fake_application.main([]) == 0
    assert _FakeThemeOwner.events == ["theme", "window", "install"]
    assert len(_FakeApplication.instances) == 1
    assert len(_FakeWindow.instances) == 1
    assert _FakeWindow.show_calls == 1
    assert _FakeApplication.exec_calls == 1


def test_pre_show_theme_failure_has_no_window(fake_application) -> None:
    theme_failure = fake_application._ThemeStartupFailure(
        "resource_unavailable",
        "theme resource failure",
    )
    _FakeThemeOwner.fail = True
    _FakeThemeOwner.fail_error = theme_failure
    assert fake_application.main([]) == 1
    assert _FakeWindow.instances == []


def test_unclassified_theme_exception_propagates_without_creating_window(
    fake_application,
) -> None:
    _FakeThemeOwner.fail = True
    _FakeThemeOwner.fail_error = RuntimeError("unexpected theme failure")
    with pytest.raises(RuntimeError, match="unexpected theme failure"):
        fake_application.main([])
    assert _FakeWindow.instances == []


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
