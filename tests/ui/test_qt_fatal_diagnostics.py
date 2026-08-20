import importlib
import importlib.util
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _fatal_module():
    return importlib.import_module("movix.ui.qt._fatal_diagnostics")


class _FakeApplication:
    def __init__(self) -> None:
        self.installed = None
        self.remove_calls = 0

    def _install_fatal_diagnostics_bridge(self, bridge) -> None:
        assert self.installed is None
        self.installed = bridge

    def _remove_fatal_diagnostics_bridge(self, bridge) -> None:
        assert self.installed is bridge
        self.remove_calls += 1
        self.installed = None


class _Runtime:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.inputs = []

    def _record_fatal_exception(self, fatal_input) -> None:
        self.inputs.append(fatal_input)
        if self.fail:
            raise RuntimeError("SINK_FAILURE_TOKEN_LEAK")


def _traceback_for(error: BaseException):
    try:
        raise error
    except BaseException as caught:
        return caught.__traceback__


def test_normal_remove_restores_the_previous_hook_exactly_once(monkeypatch) -> None:
    module = _fatal_module()
    old_hook = sys.excepthook
    application = _FakeApplication()
    bridge = module._FatalDiagnosticsBridge(application, _Runtime())

    bridge.install()
    assert sys.excepthook is not old_hook
    bridge.remove()
    bridge.remove()

    assert sys.excepthook is old_hook
    assert application.remove_calls == 1


def test_partial_install_failure_restores_hook_and_qt_registration(monkeypatch) -> None:
    module = _fatal_module()
    old_hook = sys.excepthook

    class _PartiallyInstalledApplication(_FakeApplication):
        def _install_fatal_diagnostics_bridge(self, bridge) -> None:
            self.installed = bridge
            raise RuntimeError("install failed")

    application = _PartiallyInstalledApplication()
    bridge = module._FatalDiagnosticsBridge(application, _Runtime())

    with pytest.raises(RuntimeError, match="install failed"):
        bridge.install()

    assert sys.excepthook is old_hook
    assert application.installed is None
    assert application.remove_calls == 1
    assert bridge._installed is False


def test_sys_hook_dispatches_once_never_calls_old_hook_or_normal_cleanup(
    monkeypatch,
) -> None:
    module = _fatal_module()
    old_hook_calls = []
    termination_codes = []

    class _Terminated(BaseException):
        pass

    def old_hook(*args) -> None:
        old_hook_calls.append(args)

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _Terminated()

    monkeypatch.setattr(sys, "excepthook", old_hook)
    application = _FakeApplication()
    runtime = _Runtime()
    bridge = module._FatalDiagnosticsBridge(application, runtime, terminator=terminate)
    bridge.install()
    error = RuntimeError("TOKEN_LEAK")
    traceback = _traceback_for(error)

    with pytest.raises(_Terminated):
        sys.excepthook(RuntimeError, error, traceback)

    bridge._handle_exception(RuntimeError, traceback)
    assert len(runtime.inputs) == 1
    assert type(runtime.inputs[0]).__name__ == "_FatalExceptionInput"
    assert runtime.inputs[0].exception_type is RuntimeError
    assert runtime.inputs[0].exception is error
    assert old_hook_calls == []
    assert termination_codes == [1]

    assert application.remove_calls == 0


def test_redaction_or_sink_failure_still_terminates_once_without_old_hook(monkeypatch) -> None:
    module = _fatal_module()
    old_hook_calls = []
    termination_codes = []

    class _Terminated(BaseException):
        pass

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _Terminated()

    monkeypatch.setattr(sys, "excepthook", lambda *args: old_hook_calls.append(args))
    bridge = module._FatalDiagnosticsBridge(
        _FakeApplication(),
        _Runtime(fail=True),
        terminator=terminate,
    )
    bridge.install()

    with pytest.raises(_Terminated):
        bridge._handle_exception(RuntimeError, _traceback_for(RuntimeError("TOKEN_LEAK")))

    assert old_hook_calls == []
    assert termination_codes == [1]


def test_recursive_fatal_record_dispatches_and_terminates_once_without_old_hook(
    monkeypatch,
) -> None:
    module = _fatal_module()
    old_hook_calls = []
    termination_codes = []

    class _Terminated(BaseException):
        pass

    class _RecursiveRuntime:
        def __init__(self) -> None:
            self.inputs = []
            self.bridge = None

        def _record_fatal_exception(self, fatal_input) -> None:
            self.inputs.append(fatal_input)
            self.bridge._handle_exception(RuntimeError, None)

    def old_hook(*args) -> None:
        old_hook_calls.append(args)

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _Terminated()

    monkeypatch.setattr(sys, "excepthook", old_hook)
    runtime = _RecursiveRuntime()
    bridge = module._FatalDiagnosticsBridge(
        _FakeApplication(),
        runtime,
        terminator=terminate,
    )
    runtime.bridge = bridge
    bridge.install()

    with pytest.raises(_Terminated):
        bridge._handle_exception(RuntimeError, _traceback_for(RuntimeError("TOKEN_LEAK")))

    assert len(runtime.inputs) == 1
    assert termination_codes == [1]
    assert old_hook_calls == []


def test_fatal_input_construction_failure_still_terminates_once(monkeypatch) -> None:
    module = _fatal_module()
    termination_codes = []

    class _Terminated(BaseException):
        pass

    def fail_input(**kwargs):
        raise RuntimeError("REDACTION_FAILURE_TOKEN_LEAK")

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _Terminated()

    monkeypatch.setattr(module, "_FatalExceptionInput", fail_input)
    bridge = module._FatalDiagnosticsBridge(
        _FakeApplication(),
        _Runtime(),
        terminator=terminate,
    )
    bridge.install()

    with pytest.raises(_Terminated):
        bridge._handle_exception(RuntimeError, _traceback_for(RuntimeError("TOKEN_LEAK")))

    assert termination_codes == [1]


def _fatal_subprocess_script(mode: str, marker: Path) -> str:
    marker_literal = repr(str(marker))
    return textwrap.dedent(
        f"""
        import os
        from pathlib import Path
        from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal
        from movix.ui.qt._fatal_diagnostics import _FatalDiagnosticsApplication, _FatalDiagnosticsBridge

        marker = Path({marker_literal})
        continuation = marker.with_suffix('.continuation')

        class Runtime:
            calls = 0
            def _record_fatal_exception(self, fatal_input):
                type(self).calls += 1
                marker.write_text(str(type(self).calls), encoding='ascii')

        class Sender(QObject):
            fired = Signal()

        class Receiver(QObject):
            def event(self, event):
                raise RuntimeError('TOKEN_LEAK MEDIA_CONTENT_LEAK PROJECT_JSON_LEAK AI_RAW_LEAK')

        app = _FatalDiagnosticsApplication(['fatal-bridge-test'])
        bridge = _FatalDiagnosticsBridge(app, Runtime(), terminator=lambda code: os._exit(73))
        bridge.install()
        sender = Sender()
        receiver = Receiver()

        def boom():
            raise RuntimeError('TOKEN_LEAK MEDIA_CONTENT_LEAK PROJECT_JSON_LEAK AI_RAW_LEAK')

        if {mode!r} == 'timer':
            QTimer.singleShot(0, boom)
        elif {mode!r} == 'direct_signal':
            sender.fired.connect(boom)
            QTimer.singleShot(0, sender.fired.emit)
        elif {mode!r} == 'queued_signal':
            sender.fired.connect(boom, Qt.ConnectionType.QueuedConnection)
            QTimer.singleShot(0, sender.fired.emit)
        else:
            QTimer.singleShot(0, lambda: app.notify(receiver, QEvent(QEvent.Type.User)))

        QTimer.singleShot(250, lambda: continuation.write_text('continued', encoding='ascii'))
        app.exec()
        continuation.write_text('event-loop-returned', encoding='ascii')
        """
    )


@pytest.mark.parametrize("mode", ["timer", "direct_signal", "queued_signal", "notify"])
def test_real_qt_offscreen_callbacks_dispatch_once_and_force_exit_without_continuation(
    mode: str,
    tmp_path: Path,
) -> None:
    project_root = Path(__file__).resolve().parents[2]
    marker = tmp_path / f"{mode}.dispatch"
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    source_path = str(project_root / "src")
    environment["PYTHONPATH"] = source_path + os.pathsep + environment.get("PYTHONPATH", "")

    result = subprocess.run(
        [sys.executable, "-c", _fatal_subprocess_script(mode, marker)],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 73
    assert marker.read_text(encoding="ascii") == "1"
    assert not marker.with_suffix(".continuation").exists()
    for secret in (
        "TOKEN_LEAK",
        "MEDIA_CONTENT_LEAK",
        "PROJECT_JSON_LEAK",
        "AI_RAW_LEAK",
    ):
        assert secret not in output
