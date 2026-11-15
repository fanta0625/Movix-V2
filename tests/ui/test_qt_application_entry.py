import importlib
import importlib.util
import inspect
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import ClassVar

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
    organization_names: ClassVar[list[str]] = []
    application_names: ClassVar[list[str]] = []

    def __init__(self, argv):
        self.argv = list(argv)
        type(self).instances.append(self)

    def setOrganizationName(self, name: str) -> None:
        type(self).organization_names.append(name)

    def setApplicationName(self, name: str) -> None:
        type(self).application_names.append(name)

    @classmethod
    def instance(cls):
        return None

    def exec(self):
        type(self).exec_calls += 1
        if type(self).on_exec is not None:
            type(self).on_exec()
        return type(self).exit_code


class _FakeTranslationOwner:
    instances = []
    events = []

    def __init__(self, *, application):
        type(self).events.append("created")
        type(self).instances.append(self)
        self.application = application

    def close(self):
        type(self).events.append("closed")


class _FakeThemeOwner:
    instances = []
    events = []
    fail = False
    fail_error = None

    def __init__(self, *, application, _diagnostics_observer=None):
        type(self).events.append("theme")
        _FakeTranslationOwner.events.append("theme")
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

    def __init__(
        self,
        *,
        _diagnostics_runtime=None,
        _timeline_filmstrip_cache_directory=None,
        _media_observation_cache_directory=None,
    ):
        _FakeThemeOwner.events.append("window")
        _FakeTranslationOwner.events.append("window")
        type(self).instances.append(self)
        self.diagnostics_runtime = _diagnostics_runtime
        # The production entry injects the derived filmstrip cache directory;
        # the fake records it so the wiring stays asserted instead of silently
        # accepting an unknown keyword.
        self.filmstrip_cache_directory = _timeline_filmstrip_cache_directory
        # The production entry also injects the derived verified-observation
        # cache directory; the fake records it for the same reason.
        self.observation_cache_directory = _media_observation_cache_directory
        self.workspace = SimpleNamespace(
            observe=lambda: SimpleNamespace(
                status=SimpleNamespace(value="closed" if type(self).closed else "active")
            )
        )

    def _install_semantic_theme_owner(self, owner):
        _FakeThemeOwner.events.append("install")
        _FakeTranslationOwner.events.append("install")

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
    application_versions = []
    observer_calls = 0

    def __init__(self, *, _terminal_capability=None, _application_version=None):
        type(self).instances.append(self)
        type(self).events.append("created")
        type(self).terminal_capabilities.append(_terminal_capability)
        type(self).application_versions.append(_application_version)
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


class _FakeLayoutPreferences:
    instances: ClassVar[list["_FakeLayoutPreferences"]] = []

    def __init__(self) -> None:
        type(self).instances.append(self)


@pytest.fixture
def fake_application(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    module = _application_module()
    _FakeApplication.instances = []
    _FakeApplication.exec_calls = 0
    _FakeApplication.on_exec = None
    _FakeApplication.exit_code = 0
    _FakeApplication.organization_names = []
    _FakeApplication.application_names = []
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
    _FakeDiagnosticsRuntime.application_versions = []
    _FakeDiagnosticsRuntime.observer_calls = 0
    _FakeFatalBridge.events = []
    _FakeLayoutPreferences.instances = []
    _FakeTranslationOwner.instances = []
    _FakeTranslationOwner.events = []

    def install_fatal_diagnostics_bridge(
        _application: object,
        _runtime: object,
    ) -> _FakeFatalBridge:
        return _FakeFatalBridge()

    monkeypatch.setattr(module, "QApplication", _FakeApplication)
    monkeypatch.setattr(module, "_QtTranslationOwner", _FakeTranslationOwner)
    monkeypatch.setattr(module, "_QtSemanticThemeOwner", _FakeThemeOwner)
    monkeypatch.setattr(module, "WorkspaceWindow", _FakeWindow)
    monkeypatch.setattr(module, "create_local_diagnostics_runtime", _FakeDiagnosticsRuntime)
    monkeypatch.setattr(
        module,
        "_install_fatal_diagnostics_bridge",
        install_fatal_diagnostics_bridge,
    )
    monkeypatch.setattr(
        module,
        "_create_workspace_layout_preferences",
        _FakeLayoutPreferences,
    )
    return module


def test_theme_is_applied_before_window_and_only_one_of_each_is_created(fake_application) -> None:
    assert fake_application.main([]) == 0
    assert _FakeThemeOwner.events == ["theme", "window", "install"]
    assert _FakeTranslationOwner.events == [
        "created",
        "theme",
        "window",
        "install",
        "closed",
    ]
    assert len(_FakeTranslationOwner.instances) == 1
    assert len(_FakeApplication.instances) == 1
    assert len(_FakeWindow.instances) == 1
    assert len(_FakeLayoutPreferences.instances) == 1
    assert _FakeApplication.organization_names == ["Movix"]
    assert _FakeApplication.application_names == ["Movix"]
    assert _FakeWindow.show_calls == 1
    # The single production entry injects the per-user derived filmstrip cache;
    # a plain Workspace keeps it disabled so tests and tools never write it.
    assert _FakeWindow.instances[0].filmstrip_cache_directory is not None
    assert _FakeWindow.instances[0].observation_cache_directory is not None
    assert _FakeApplication.exec_calls == 1
    assert (
        _FakeThemeOwner.instances[0].diagnostics_observer
        is _FakeDiagnosticsRuntime.instances[0].observer
    )
    assert _FakeDiagnosticsRuntime.observer_calls == 1


@pytest.mark.parametrize(
    "failure_stage",
    ("preferences_create", "preferences_bind", "diagnostics_create"),
)
def test_early_initialization_failure_closes_translation_owner(
    fake_application,
    monkeypatch,
    failure_stage,
) -> None:
    failure = RuntimeError("EARLY_INIT_FAILURE")

    if failure_stage == "preferences_create":
        def fail_create_preferences():
            raise failure

        monkeypatch.setattr(
            fake_application,
            "_create_workspace_layout_preferences",
            fail_create_preferences,
        )
    elif failure_stage == "preferences_bind":
        def fail_bind_preferences(application, preferences):
            raise failure

        monkeypatch.setattr(
            fake_application,
            "_bind_workspace_layout_preferences",
            fail_bind_preferences,
        )
    else:
        def fail_create_runtime(**kwargs):
            raise failure

        monkeypatch.setattr(
            fake_application,
            "create_local_diagnostics_runtime",
            fail_create_runtime,
        )

    with pytest.raises(RuntimeError, match="EARLY_INIT_FAILURE"):
        fake_application.main([])

    assert _FakeTranslationOwner.events == ["created", "closed"]
    assert _FakeFatalBridge.events == []
    assert _FakeThemeOwner.events == []
    assert _FakeWindow.instances == []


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


def test_private_application_version_reaches_diagnostics_runtime(fake_application) -> None:
    assert fake_application.main([], _application_version="test-version") == 0
    assert _FakeDiagnosticsRuntime.application_versions == ["test-version"]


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


def test_workspace_layout_preference_codec_is_versioned_and_stable() -> None:
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferenceRecord,
        _WorkspaceLayoutPreferencesCodec,
    )

    record = _WorkspaceLayoutPreferenceRecord(
        version=5,
        root_ratio=0.48,
        root_last_visible_ratio=0.48,
        dock_ratio=0.3,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.3,
        media_ratio=0.2,
        task_layout="color",
    )
    serialized = _WorkspaceLayoutPreferencesCodec.encode(record)

    assert serialized == (
        '{"root":{"last_visible_ratio":0.48,"ratio":0.48},'
        '"task_layout":"color",'
        '"upper":{"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3},'
        '"media":{"ratio":0.2}},"version":5}'
    )
    decoded = _WorkspaceLayoutPreferencesCodec.decode(serialized)
    assert decoded == record
    assert _WorkspaceLayoutPreferencesCodec.encode(decoded) == serialized


def test_workspace_layout_preference_codec_rejects_retired_v2_without_write() -> None:
    from PySide6.QtCore import QSettings
    from movix.ui.qt._workspace_layout_preferences import (
        _SETTINGS_KEY,
        _WorkspaceLayoutPreferences,
        _WorkspaceLayoutPreferencesCodec,
    )

    v2 = (
        '{"root":{"last_visible_ratio":0.48,"ratio":0.48},'
        '"upper":{"ai":{"last_visible_ratio":0.16,'
        '"manual_collapsed":false,"ratio":0.16},'
        '"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3}},"version":2}'
    )

    class _MemorySettings:
        def __init__(self) -> None:
            self.values = {_SETTINGS_KEY: v2}
            self.write_calls: list[tuple[str, object]] = []

        def value(self, key: str, default: object) -> object:
            return self.values.get(key, default)

        def setValue(self, key: str, value: object) -> None:
            self.write_calls.append((key, value))
            self.values[key] = value

        def remove(self, key: str) -> None:
            self.values.pop(key, None)

        def sync(self) -> None:
            return None

        def status(self) -> QSettings.Status:
            return QSettings.Status.NoError

    settings = _MemorySettings()
    adapter = _WorkspaceLayoutPreferences(_settings=settings)
    # v2 is retired: it is not a migration input, the caller uses the safe
    # default, and reading never rewrites or clears the stored value.
    assert adapter.read() is None
    assert settings.write_calls == []
    assert settings.values[_SETTINGS_KEY] == v2

    # A legal layout operation writes only the one current v5 shape.
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferenceRecord,
    )

    current = _WorkspaceLayoutPreferenceRecord(
        version=5,
        root_ratio=0.48,
        root_last_visible_ratio=0.48,
        dock_ratio=0.3,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.3,
        media_ratio=0.28,
        task_layout="edit",
    )
    assert adapter.write(current)
    assert len(settings.write_calls) == 1
    written = settings.write_calls[0][1]
    assert isinstance(written, str)
    import json

    payload = json.loads(written)
    assert payload["version"] == 5
    assert payload["task_layout"] == "edit"
    assert set(payload["upper"]) == {"dock", "media"}
    assert _WorkspaceLayoutPreferencesCodec.decode(written) == current


@pytest.mark.parametrize(
    "serialized",
    (
        '{"root":{},"upper":{"dock":{}},"version":1}',
        'corrupt',
        '{"root":{"last_visible_ratio":0.48,"ratio":0.48},'
        '"upper":{"ai":{"last_visible_ratio":0.16,'
        '"manual_collapsed":false,"ratio":0.16},'
        '"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3}},"version":4}',
        '{"root":{"last_visible_ratio":0.48,"ratio":NaN},'
        '"upper":{"ai":{"last_visible_ratio":0.16,'
        '"manual_collapsed":false,"ratio":0.16},'
        '"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3}},"version":2}',
        '{"root":{"last_visible_ratio":0.48,"ratio":0.48},'
        '"upper":{"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3}},"version":2}',
        '{"root":{"last_visible_ratio":0.48,"ratio":0.48},'
        '"upper":{"ai":{"last_visible_ratio":0.16,'
        '"manual_collapsed":false,"ratio":0.16},'
        '"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3}},"version":3}',
        '{"root":{"last_visible_ratio":0.48,"ratio":0.48},'
        '"upper":{"ai":{"last_visible_ratio":0.16,'
        '"manual_collapsed":false,"ratio":0.16},'
        '"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3},'
        '"media":{"ratio":0.2,"extra":true}},"version":3}',
        '{"root":{"last_visible_ratio":0.48,"ratio":0.48},'
        '"upper":{"ai":{"last_visible_ratio":0.16,'
        '"manual_collapsed":false,"ratio":0.16},'
        '"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3},'
        '"media":{}},"version":3}',
        '{"root":{"last_visible_ratio":0.48,"ratio":0.48},'
        '"upper":{"ai":{"last_visible_ratio":0.16,'
        '"manual_collapsed":false,"ratio":0.16},'
        '"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3},'
        '"media":{"ratio":0.0}},"version":3}',
    ),
)
def test_workspace_layout_preference_codec_rejects_invalid_records(
    serialized: str,
) -> None:
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferencesCodec,
    )

    assert _WorkspaceLayoutPreferencesCodec.decode(serialized) is None


def test_workspace_layout_preferences_reject_invalid_raw_value() -> None:
    from PySide6.QtCore import QSettings
    from movix.ui.qt._workspace_layout_preferences import (
        _SETTINGS_KEY,
        _WorkspaceLayoutPreferences,
    )

    invalid = (
        '{"root":{"last_visible_ratio":0.48,"ratio":0.48},'
        '"upper":{"ai":{"last_visible_ratio":0.16,'
        '"manual_collapsed":false,"ratio":0.16},'
        '"dock":{"last_visible_ratio":0.3,'
        '"manual_collapsed":false,"ratio":0.3},'
        '"media":{"ratio":1.0}},"version":3}'
    )

    class _RawSettings:
        def __init__(self) -> None:
            self.value_store = {_SETTINGS_KEY: invalid}

        def value(self, key: str, default: object) -> object:
            return self.value_store.get(key, default)

        def setValue(self, _key: str, _value: object) -> None:
            raise AssertionError("invalid read must not write")

        def remove(self, _key: str) -> None:
            raise AssertionError("invalid read must not remove")

        def sync(self) -> None:
            return None

        def status(self) -> QSettings.Status:
            return QSettings.Status.NoError

    settings = _RawSettings()
    adapter = _WorkspaceLayoutPreferences(_settings=settings)
    assert adapter.read() is None
    assert settings.value_store[_SETTINGS_KEY] == invalid


def test_workspace_layout_preferences_use_movix_ini_identity(
    tmp_path: Path,
) -> None:
    from PySide6.QtCore import QSettings
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferenceRecord,
        _WorkspaceLayoutPreferences,
    )

    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        str(tmp_path),
    )
    adapter = _WorkspaceLayoutPreferences()
    record = _WorkspaceLayoutPreferenceRecord(
        version=5,
        root_ratio=0.44,
        root_last_visible_ratio=0.44,
        dock_ratio=0.34,
        dock_manual_collapsed=True,
        dock_last_visible_ratio=0.34,
        media_ratio=0.2,
    )

    assert adapter.write(record)
    settings = QSettings(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        "Movix",
        "Movix",
    )
    assert tmp_path.resolve() in Path(settings.fileName()).resolve().parents
    assert adapter.read() == record


def test_workspace_layout_preferences_failures_are_safe() -> None:
    from PySide6.QtCore import QSettings
    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferenceRecord,
        _WorkspaceLayoutPreferences,
    )

    class _FailingSettings:
        values: dict[str, object]
        pending: dict[str, object]
        fail_next_sync: bool

        def __init__(self) -> None:
            self.values = {}
            self.pending = {}
            self.fail_next_sync = False

        def value(self, key: str, default: object) -> object:
            return self.values.get(key, default)

        def setValue(self, key: str, value: object) -> None:
            self.pending[key] = value

        def remove(self, key: str) -> None:
            self.pending.pop(key, None)

        def sync(self) -> None:
            if self.fail_next_sync:
                self.fail_next_sync = False
                raise OSError("settings unavailable")
            self.values = dict(self.pending)

        def status(self) -> QSettings.Status:
            return QSettings.Status.NoError

    record = _WorkspaceLayoutPreferenceRecord(
        version=5,
        root_ratio=0.48,
        root_last_visible_ratio=0.48,
        dock_ratio=0.3,
        dock_manual_collapsed=False,
        dock_last_visible_ratio=0.3,
        media_ratio=0.2,
    )
    settings = _FailingSettings()
    adapter = _WorkspaceLayoutPreferences(_settings=settings)
    settings.fail_next_sync = True
    assert adapter.read() is None
    assert adapter.write(record)
    settings.fail_next_sync = True
    changed = _WorkspaceLayoutPreferenceRecord(
        version=5,
        root_ratio=0.4,
        root_last_visible_ratio=0.4,
        dock_ratio=0.35,
        dock_manual_collapsed=True,
        dock_last_visible_ratio=0.35,
        media_ratio=0.22,
    )
    assert not adapter.write(changed)
    assert adapter.read() == record
