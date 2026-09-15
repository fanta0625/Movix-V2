import ctypes
import importlib
import re
import sys
import tomllib
from pathlib import Path

import pytest


def _entry_module():
    return importlib.import_module("movix.application_entry")


class _TerminalStream:
    def __init__(self, *, writable: bool = True) -> None:
        self.close_calls = 0
        self.closed = False
        self._writable = writable
        self.writes = []

    def close(self) -> None:
        self.close_calls += 1
        self.closed = True

    def flush(self) -> None:
        return None

    def writable(self) -> bool:
        return self._writable

    def write(self, value: str) -> int:
        self.writes.append(value)
        return len(value)


class _FakeKernel32:
    def __init__(
        self,
        *,
        attach: bool = True,
        stdout_mode: bool = True,
        stderr_mode: bool = True,
        set_stdout: bool = True,
        set_stderr: bool = True,
        stdout_handle: int = 101,
        stderr_handle: int = 102,
        existing_stdout_mode: bool = False,
        existing_stderr_mode: bool = False,
        existing_stdout_handle: int = 201,
        existing_stderr_handle: int = 202,
        process_entries: list[tuple[int, int, str]] | None = None,
        process_times: dict[int, int] | None = None,
        snapshot_result: int = 900,
        process_first_result: bool = True,
        process_next_error: int | None = None,
        open_fail_pids: set[int] | None = None,
        time_fail_pids: set[int] | None = None,
        close_fail_handles: set[int] | None = None,
    ) -> None:
        self.attach = attach
        self.attached = False
        self.calls = []
        self.existing_stderr_handle = existing_stderr_handle
        self.existing_stderr_mode = existing_stderr_mode
        self.existing_stdout_handle = existing_stdout_handle
        self.existing_stdout_mode = existing_stdout_mode
        self.stdout_mode = stdout_mode
        self.stderr_mode = stderr_mode
        self.set_stderr = set_stderr
        self.set_stdout = set_stdout
        self.stderr_handle = stderr_handle
        self.stdout_handle = stdout_handle
        self.process_entries = list(process_entries or [])
        self.process_times = dict(process_times or {})
        self.snapshot_result = snapshot_result
        self.process_first_result = process_first_result
        self.process_next_error = process_next_error
        self.open_fail_pids = set(open_fail_pids or set())
        self.time_fail_pids = set(time_fail_pids or set())
        self.close_fail_handles = set(close_fail_handles or set())
        self._last_error = 5
        self._snapshot_cursors = {}
        self._handles_by_pid = {}

    def AttachConsole(self, process_id: int) -> bool:
        self.calls.append(("AttachConsole", process_id))
        self.attached = self.attach
        return self.attach

    def CreateToolhelp32Snapshot(self, flags: int, process_id: int) -> int:
        self.calls.append(("CreateToolhelp32Snapshot", flags, process_id))
        if not self.snapshot_result:
            self._last_error = 6
            return self.snapshot_result
        self._snapshot_cursors[self.snapshot_result] = 0
        return self.snapshot_result

    def Process32FirstW(self, snapshot: int, entry: object) -> bool:
        self.calls.append(("Process32FirstW", snapshot))
        self._snapshot_cursors[snapshot] = 0
        if not self.process_first_result or not self.process_entries:
            self._last_error = 5 if self.process_first_result else 6
            return False
        self._fill_process_entry(entry, self.process_entries[0])
        return True

    def Process32NextW(self, snapshot: int, entry: object) -> bool:
        self.calls.append(("Process32NextW", snapshot))
        if self.process_next_error is not None:
            self._last_error = self.process_next_error
            return False
        index = self._snapshot_cursors[snapshot] + 1
        if index >= len(self.process_entries):
            self._last_error = 18
            return False
        self._snapshot_cursors[snapshot] = index
        self._fill_process_entry(entry, self.process_entries[index])
        return True

    def OpenProcess(self, access: int, inherit_handle: bool, process_id: int) -> int:
        self.calls.append(("OpenProcess", access, inherit_handle, process_id))
        if process_id in self.open_fail_pids:
            self._last_error = 5
            return 0
        handle = 1000 + process_id
        self._handles_by_pid[handle] = process_id
        return handle

    def GetProcessTimes(
        self,
        process_handle: int,
        creation_time: object,
        exit_time: object,
        kernel_time: object,
        user_time: object,
    ) -> bool:
        process_id = self._handles_by_pid[process_handle]
        self.calls.append(("GetProcessTimes", process_handle, process_id))
        if process_id in self.time_fail_pids:
            self._last_error = 5
            return False
        value = self.process_times[process_id]
        filetime = creation_time._obj
        filetime.dwLowDateTime = value & 0xFFFFFFFF
        filetime.dwHighDateTime = value >> 32
        return True

    def CloseHandle(self, process_handle: int) -> bool:
        self.calls.append(("CloseHandle", process_handle))
        if process_handle in self.close_fail_handles:
            self._last_error = 6
            return False
        return True

    @staticmethod
    def _fill_process_entry(entry: object, record: tuple[int, int, str]) -> None:
        process_entry = entry._obj
        process_entry.th32ProcessID = record[0]
        process_entry.th32ParentProcessID = record[1]
        process_entry.szExeFile = record[2]

    def handle_for_pid(self, process_id: int) -> int:
        return 1000 + process_id

    def GetConsoleMode(self, handle: int, mode: object) -> bool:
        self.calls.append(("GetConsoleMode", handle))
        if self.attached:
            return self.stdout_mode if handle == self.stdout_handle else self.stderr_mode
        return (
            self.existing_stdout_mode
            if handle == self.existing_stdout_handle
            else self.existing_stderr_mode
        )

    def GetLastError(self) -> int:
        self.calls.append(("GetLastError",))
        return self._last_error

    def GetStdHandle(self, handle_kind: int) -> int:
        self.calls.append(("GetStdHandle", handle_kind))
        if self.attached:
            return self.stdout_handle if handle_kind == -11 else self.stderr_handle
        return (
            self.existing_stdout_handle
            if handle_kind == -11
            else self.existing_stderr_handle
        )

    def SetStdHandle(self, handle_kind: int, handle: int) -> bool:
        self.calls.append(("SetStdHandle", handle_kind, handle))
        return self.set_stdout if handle_kind == -11 else self.set_stderr


class _DelegateCalls(list):
    """Keep handoff assertions while recording the private version scalar."""

    def __init__(self) -> None:
        super().__init__()
        self.application_versions: list[str] = []


def _capture_delegate(monkeypatch, module, result: int = 17):
    calls = _DelegateCalls()

    def delegate(argv, bootstrap_handoff, application_version):
        calls.append((list(argv), bootstrap_handoff))
        calls.application_versions.append(application_version)
        return result

    monkeypatch.setattr(module, "_delegate_to_qt", delegate)
    return calls


def _parent_process_entries(
    *,
    current_pid: int = 400,
    launcher_pid: int = 300,
    terminal_pid: int = 200,
    launcher_name: str = "MoViX.ExE",
    current_parent: int | None = None,
    launcher_parent: int | None = None,
    include_launcher: bool = True,
    include_terminal: bool = True,
) -> list[tuple[int, int, str]]:
    current_parent = launcher_pid if current_parent is None else current_parent
    launcher_parent = terminal_pid if launcher_parent is None else launcher_parent
    entries = [(current_pid, current_parent, "python.exe")]
    if include_launcher:
        entries.append((launcher_pid, launcher_parent, launcher_name))
    if include_terminal:
        entries.append((terminal_pid, 1, "WindowsTerminal.exe"))
    return entries


def _parent_process_times(
    *,
    current_pid: int = 400,
    launcher_pid: int = 300,
    terminal_pid: int = 200,
    current_time: int = 300,
    launcher_time: int = 200,
    terminal_time: int = 100,
) -> dict[int, int]:
    return {
        current_pid: current_time,
        launcher_pid: launcher_time,
        terminal_pid: terminal_time,
    }


def _configure_parent_debug(monkeypatch, module, kernel32, *, current_pid: int = 400):
    monkeypatch.setattr(module.sys, "platform", "win32")
    monkeypatch.setattr(module.sys, "stdout", _TerminalStream(writable=False))
    monkeypatch.setattr(module.sys, "stderr", _TerminalStream(writable=False))
    monkeypatch.setattr(module.os, "getpid", lambda: current_pid)
    monkeypatch.setattr(module, "_kernel32", lambda: kernel32)


def test_bootstrap_import_does_not_load_qt() -> None:
    before = set(sys.modules)
    module = _entry_module()
    newly_loaded = set(sys.modules) - before

    assert module is not None
    assert not any(name == "PySide6" or name.startswith("PySide6.") for name in newly_loaded)
    assert "movix.ui.qt.application" not in newly_loaded


def test_invalid_argv_returns_two_without_importing_qt(monkeypatch) -> None:
    module = _entry_module()

    def fail_qt_import(name: str):
        raise AssertionError(f"Qt imported for {name}")

    monkeypatch.setattr(module.importlib, "import_module", fail_qt_import)

    assert module.main(["--unknown-option"]) == 2


def test_normal_mode_skips_terminal_effect_and_delegates_once_with_existing_argv(
    monkeypatch,
) -> None:
    module = _entry_module()
    calls = _capture_delegate(monkeypatch, module, result=23)

    monkeypatch.setattr(
        module,
        "_establish_debug_terminal",
        lambda: (_ for _ in ()).throw(AssertionError("terminal effect touched")),
    )

    assert module.main(["relative-project.movix"]) == 23
    assert calls == [(["relative-project.movix"], None)]
    assert calls.application_versions == [module.__version__]


def test_windows_existing_writable_streams_are_reused_without_attach(monkeypatch) -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    calls = _capture_delegate(monkeypatch, module)

    monkeypatch.setattr(module.sys, "platform", "win32")
    monkeypatch.setattr(module.sys, "stdout", stdout)
    monkeypatch.setattr(module.sys, "stderr", stderr)
    monkeypatch.setattr(
        module,
        "_attach_parent_terminal_and_rebind",
        lambda: (_ for _ in ()).throw(AssertionError("AttachConsole called")),
    )

    assert module.main(["--debug", "relative-project.movix"]) == 17
    assert calls[0][0] == ["relative-project.movix"]
    assert calls.application_versions == [module.__version__]
    capability = calls[0][1]._consume()
    assert capability._stdout is stdout
    assert capability._stderr is stderr


def test_windows_existing_os_handles_are_rebound_without_attach(monkeypatch) -> None:
    module = _entry_module()
    stdout_handle = 0x1_0000_0001
    stderr_handle = 0x1_0000_0002
    kernel32 = _FakeKernel32(
        existing_stdout_handle=stdout_handle,
        existing_stderr_handle=stderr_handle,
        existing_stdout_mode=True,
        existing_stderr_mode=True,
    )
    rebound_stdout = _TerminalStream()
    rebound_stderr = _TerminalStream()
    calls = _capture_delegate(monkeypatch, module)

    monkeypatch.setattr(module.sys, "platform", "win32")
    monkeypatch.setattr(module.sys, "stdout", None)
    monkeypatch.setattr(module.sys, "stderr", None)
    monkeypatch.setattr(module, "_kernel32", lambda: kernel32)
    monkeypatch.setattr(
        module,
        "_rebind_console_streams",
        lambda stdout_handle, stderr_handle: (rebound_stdout, rebound_stderr),
    )

    assert module.main(["--debug"]) == 17
    capability = calls[0][1]._consume()
    assert capability._stdout is rebound_stdout
    assert capability._stderr is rebound_stderr
    assert kernel32.calls == [
        ("GetStdHandle", -11),
        ("GetStdHandle", -12),
        ("GetConsoleMode", stdout_handle),
        ("GetConsoleMode", stderr_handle),
    ]


def test_windows_invalid_existing_handles_attach_fixed_two_hop_and_rebind(monkeypatch) -> None:
    module = _entry_module()
    stdout_handle = 0x1_0000_0001
    stderr_handle = 0x1_0000_0002
    kernel32 = _FakeKernel32(
        stdout_handle=stdout_handle,
        stderr_handle=stderr_handle,
        process_entries=_parent_process_entries(),
        process_times=_parent_process_times(),
    )
    rebound_stdout = _TerminalStream()
    rebound_stderr = _TerminalStream()
    calls = _capture_delegate(monkeypatch, module)

    _configure_parent_debug(monkeypatch, module, kernel32)
    monkeypatch.setattr(
        module,
        "_rebind_console_streams",
        lambda stdout_handle, stderr_handle: (rebound_stdout, rebound_stderr),
    )

    assert module.main(["--debug"]) == 17
    handoff = calls[0][1]
    capability = handoff._consume()
    assert capability._stdout is rebound_stdout
    assert capability._stderr is rebound_stderr
    assert [call for call in kernel32.calls if call[0] == "AttachConsole"] == [
        ("AttachConsole", 200)
    ]
    assert [call for call in kernel32.calls if call[0] == "CreateToolhelp32Snapshot"] == [
        ("CreateToolhelp32Snapshot", module._TH32CS_SNAPPROCESS, 0)
    ]
    assert len([call for call in kernel32.calls if call[0] == "Process32FirstW"]) == 3
    assert len([call for call in kernel32.calls if call[0] == "Process32NextW"]) == 3
    open_calls = [call for call in kernel32.calls if call[0] == "OpenProcess"]
    assert open_calls == [
        ("OpenProcess", module._PROCESS_QUERY_LIMITED_INFORMATION, False, 400),
        ("OpenProcess", module._PROCESS_QUERY_LIMITED_INFORMATION, False, 300),
        ("OpenProcess", module._PROCESS_QUERY_LIMITED_INFORMATION, False, 200),
    ]
    close_calls = [call for call in kernel32.calls if call[0] == "CloseHandle"]
    assert [call[1] for call in close_calls] == [900, 1400, 1300, 1200]
    attach_index = kernel32.calls.index(("AttachConsole", 200))
    terminal_close_index = kernel32.calls.index(("CloseHandle", 1200))
    assert attach_index < terminal_close_index
    assert kernel32.calls.index(("SetStdHandle", -11, stdout_handle)) > terminal_close_index


def test_windows_invalid_existing_handles_and_attach_failure_return_one_before_qt(
    monkeypatch,
) -> None:
    module = _entry_module()
    kernel32 = _FakeKernel32(
        attach=False,
        process_entries=_parent_process_entries(),
        process_times=_parent_process_times(),
    )

    _configure_parent_debug(monkeypatch, module, kernel32)
    monkeypatch.setattr(
        module.importlib,
        "import_module",
        lambda name: (_ for _ in ()).throw(AssertionError(f"Qt imported for {name}")),
    )

    assert module.main(["--debug"]) == 1
    assert ("AttachConsole", 200) in kernel32.calls
    assert ("CloseHandle", 1200) in kernel32.calls
    assert not any(call[0] == "SetStdHandle" for call in kernel32.calls)


@pytest.mark.parametrize(
    ("entries", "times"),
    [
        (
            _parent_process_entries(launcher_name="python.exe"),
            _parent_process_times(),
        ),
        (
            _parent_process_entries(current_parent=0),
            _parent_process_times(),
        ),
        (
            _parent_process_entries(launcher_parent=400),
            _parent_process_times(),
        ),
        (
            _parent_process_entries(current_parent=301),
            _parent_process_times(),
        ),
        (
            _parent_process_entries(include_launcher=False),
            _parent_process_times(),
        ),
        (
            _parent_process_entries(include_terminal=False),
            _parent_process_times(),
        ),
        (
            _parent_process_entries(),
            _parent_process_times(current_time=100, launcher_time=200, terminal_time=300),
        ),
    ],
)
def test_fixed_two_hop_rejects_invalid_parent_chain_before_attach(
    monkeypatch,
    entries,
    times,
) -> None:
    module = _entry_module()
    kernel32 = _FakeKernel32(process_entries=entries, process_times=times)

    _configure_parent_debug(monkeypatch, module, kernel32)
    monkeypatch.setattr(
        module.importlib,
        "import_module",
        lambda name: (_ for _ in ()).throw(AssertionError(f"Qt imported for {name}")),
    )

    assert module.main(["--debug"]) == 1
    assert not any(call[0] == "AttachConsole" for call in kernel32.calls)


def test_fixed_two_hop_rejects_zero_and_duplicate_process_ids(monkeypatch) -> None:
    module = _entry_module()
    entries = _parent_process_entries(current_parent=400)
    kernel32 = _FakeKernel32(process_entries=entries, process_times=_parent_process_times())

    _configure_parent_debug(monkeypatch, module, kernel32)
    monkeypatch.setattr(
        module.importlib,
        "import_module",
        lambda name: (_ for _ in ()).throw(AssertionError(f"Qt imported for {name}")),
    )

    assert module.main(["--debug"]) == 1
    assert not any(call[0] == "AttachConsole" for call in kernel32.calls)

    kernel32 = _FakeKernel32(
        process_entries=_parent_process_entries(launcher_parent=0),
        process_times=_parent_process_times(),
    )
    monkeypatch.setattr(module, "_kernel32", lambda: kernel32)

    assert module.main(["--debug"]) == 1
    assert not any(call[0] == "AttachConsole" for call in kernel32.calls)


def test_kernel32_declares_exact_allowed_function_signatures(monkeypatch) -> None:
    module = _entry_module()

    class _Function:
        argtypes = None
        restype = None

    class _Kernel32:
        AttachConsole = _Function()
        CloseHandle = _Function()
        CreateToolhelp32Snapshot = _Function()
        GetConsoleMode = _Function()
        GetLastError = _Function()
        GetProcessTimes = _Function()
        GetStdHandle = _Function()
        OpenProcess = _Function()
        Process32FirstW = _Function()
        Process32NextW = _Function()
        SetStdHandle = _Function()

    kernel32 = _Kernel32()
    calls = []

    def load_kernel32(name: str, *, use_last_error: bool):
        calls.append((name, use_last_error))
        return kernel32

    monkeypatch.setattr(module.ctypes, "WinDLL", load_kernel32, raising=False)

    assert module._kernel32() is kernel32
    assert calls == [("kernel32", True)]
    assert kernel32.GetStdHandle.argtypes == [module._DWORD]
    assert kernel32.GetStdHandle.restype is module._HANDLE
    assert kernel32.GetConsoleMode.argtypes == [module._HANDLE, module._LPDWORD]
    assert kernel32.GetConsoleMode.restype is module._BOOL
    assert kernel32.AttachConsole.argtypes == [module._DWORD]
    assert kernel32.AttachConsole.restype is module._BOOL
    assert kernel32.SetStdHandle.argtypes == [module._DWORD, module._HANDLE]
    assert kernel32.SetStdHandle.restype is module._BOOL
    assert kernel32.GetLastError.argtypes == []
    assert kernel32.GetLastError.restype is module._DWORD
    assert kernel32.CreateToolhelp32Snapshot.argtypes == [module._DWORD, module._DWORD]
    assert kernel32.CreateToolhelp32Snapshot.restype is module._HANDLE
    assert kernel32.Process32FirstW.argtypes == [
        module._HANDLE,
        module._LPPROCESSENTRY32W,
    ]
    assert kernel32.Process32FirstW.restype is module._BOOL
    assert kernel32.Process32NextW.argtypes == [
        module._HANDLE,
        module._LPPROCESSENTRY32W,
    ]
    assert kernel32.Process32NextW.restype is module._BOOL
    assert kernel32.OpenProcess.argtypes == [
        module._DWORD,
        module._BOOL,
        module._DWORD,
    ]
    assert kernel32.OpenProcess.restype is module._HANDLE
    assert kernel32.GetProcessTimes.argtypes == [
        module._HANDLE,
        module._LPFILETIME,
        module._LPFILETIME,
        module._LPFILETIME,
        module._LPFILETIME,
    ]
    assert kernel32.GetProcessTimes.restype is module._BOOL
    assert kernel32.CloseHandle.argtypes == [module._HANDLE]
    assert kernel32.CloseHandle.restype is module._BOOL


def test_win32_process_types_are_64_bit_compatible() -> None:
    module = _entry_module()

    assert ctypes.sizeof(module._HANDLE) == ctypes.sizeof(ctypes.c_void_p)
    assert ctypes.sizeof(module._DWORD) == 4
    assert ctypes.sizeof(module._ULONG_PTR) == ctypes.sizeof(ctypes.c_void_p)
    assert ctypes.sizeof(module._FILETIME) == 8
    field_names = [name for name, _field_type in module._PROCESSENTRY32W._fields_]
    assert field_names == [
        "dwSize",
        "cntUsage",
        "th32ProcessID",
        "th32DefaultHeapID",
        "th32ModuleID",
        "cntThreads",
        "th32ParentProcessID",
        "pcPriClassBase",
        "dwFlags",
        "szExeFile",
    ]


@pytest.mark.parametrize(
    "failure",
    [
        "snapshot",
        "first",
        "next",
        "open_current",
        "open_launcher",
        "open_terminal",
        "time_current",
        "time_launcher",
        "time_terminal",
        "close_snapshot",
        "close_current",
        "close_launcher",
        "close_terminal",
        "attach",
        "post_attach_handles",
        "post_attach_stdout_invalid",
        "post_attach_stderr_invalid",
        "set_stdout",
        "set_stderr",
        "rebind",
    ],
)
def test_windows_terminal_failures_return_one_before_qt(monkeypatch, failure: str) -> None:
    module = _entry_module()
    kwargs = {
        "process_entries": _parent_process_entries(),
        "process_times": _parent_process_times(),
    }
    if failure == "snapshot":
        kwargs["snapshot_result"] = 0
    elif failure == "first":
        kwargs["process_first_result"] = False
    elif failure == "next":
        kwargs["process_entries"] = [
            (999, 1, "unrelated.exe"),
            *_parent_process_entries(),
        ]
        kwargs["process_next_error"] = 5
    elif failure.startswith("open_"):
        kwargs["open_fail_pids"] = {
            {"open_current": 400, "open_launcher": 300, "open_terminal": 200}[failure]
        }
    elif failure.startswith("time_"):
        kwargs["time_fail_pids"] = {
            "time_current": {400},
            "time_launcher": {300},
            "time_terminal": {200},
        }[failure]
    elif failure.startswith("close_"):
        kwargs["close_fail_handles"] = {
            "close_snapshot": {900},
            "close_current": {1400},
            "close_launcher": {1300},
            "close_terminal": {1200},
        }[failure]
    elif failure == "attach":
        kwargs["attach"] = False
    elif failure == "post_attach_handles":
        kwargs["stdout_mode"] = False
    elif failure == "post_attach_stdout_invalid":
        kwargs["stdout_handle"] = 0
    elif failure == "post_attach_stderr_invalid":
        kwargs["stderr_handle"] = 0
    elif failure == "set_stdout":
        kwargs["set_stdout"] = False
    elif failure == "set_stderr":
        kwargs["set_stderr"] = False

    kernel32 = _FakeKernel32(**kwargs)
    _configure_parent_debug(monkeypatch, module, kernel32)
    if failure == "rebind":
        monkeypatch.setattr(module, "_rebind_console_streams", lambda *handles: None)
    monkeypatch.setattr(
        module.importlib,
        "import_module",
        lambda name: (_ for _ in ()).throw(AssertionError(f"Qt imported for {name}")),
    )

    assert module.main(["--debug"]) == 1


def test_existing_os_handle_rebind_failure_does_not_attach_or_import_qt(
    monkeypatch,
) -> None:
    module = _entry_module()
    kernel32 = _FakeKernel32(
        existing_stdout_mode=True,
        existing_stderr_mode=True,
    )

    monkeypatch.setattr(module.sys, "platform", "win32")
    monkeypatch.setattr(module.sys, "stdout", None)
    monkeypatch.setattr(module.sys, "stderr", None)
    monkeypatch.setattr(module, "_kernel32", lambda: kernel32)
    monkeypatch.setattr(module, "_rebind_console_streams", lambda *handles: None)
    monkeypatch.setattr(
        module.importlib,
        "import_module",
        lambda name: (_ for _ in ()).throw(AssertionError(f"Qt imported for {name}")),
    )

    assert module.main(["--debug"]) == 1
    assert not any(call[0] == "AttachConsole" for call in kernel32.calls)


@pytest.mark.parametrize("writable", [True, False])
def test_shared_console_handle_has_one_stream_owner(monkeypatch, writable: bool) -> None:
    module = _entry_module()
    shared_handle = 0x1_0000_0001
    stream = _TerminalStream(writable=writable)
    opened_handles = []

    def open_stream(handle: object) -> object:
        opened_handles.append(handle)
        return stream

    monkeypatch.setattr(module, "_open_console_text_stream", open_stream)
    monkeypatch.setattr(module.sys, "stdout", module.sys.stdout)
    monkeypatch.setattr(module.sys, "stderr", module.sys.stderr)

    rebound = module._rebind_console_streams(shared_handle, shared_handle)
    assert opened_handles == [shared_handle]
    if writable:
        assert rebound == (stream, stream)
        assert module.sys.stdout is stream
        assert module.sys.stderr is stream
        stream.close()
    else:
        assert rebound is None
    assert stream.close_calls == 1


def test_non_windows_debug_fails_closed_without_importing_qt(monkeypatch) -> None:
    module = _entry_module()

    monkeypatch.setattr(module.sys, "platform", "linux")
    monkeypatch.setattr(module.sys, "stdout", _TerminalStream(writable=False))
    monkeypatch.setattr(module.sys, "stderr", _TerminalStream(writable=False))
    monkeypatch.setattr(
        module.importlib,
        "import_module",
        lambda name: (_ for _ in ()).throw(AssertionError(f"Qt imported for {name}")),
    )

    assert module.main(["--debug"]) == 1


def test_private_handoff_consumes_exactly_once() -> None:
    module = _entry_module()
    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())
    handoff = module._BootstrapHandoff(capability)

    assert handoff._consume() is capability
    with pytest.raises(module._BootstrapInvariantError):
        handoff._consume()


def test_debug_option_removal_preserves_project_after_double_dash(monkeypatch) -> None:
    module = _entry_module()
    calls = _capture_delegate(monkeypatch, module)
    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())

    monkeypatch.setattr(module, "_establish_debug_terminal", lambda: capability)

    assert module.main(["--debug", "--", "--debug"]) == 17
    assert calls == [(["--", "--debug"], calls[0][1])]
    assert calls[0][1]._consume() is capability


class _ProjectionTextStream(_TerminalStream):
    def __init__(
        self,
        *,
        write_result: object = None,
        write_error: BaseException | None = None,
        flush_error: BaseException | None = None,
    ) -> None:
        super().__init__()
        self._flush_error = flush_error
        self._write_error = write_error
        self._write_result = write_result

    def flush(self) -> None:
        if self._flush_error is not None:
            raise self._flush_error

    def write(self, value: str) -> object:
        self.writes.append(value)
        if self._write_error is not None:
            raise self._write_error
        return self._write_result


class _ProjectionBytesBuffer:
    def __init__(
        self,
        *,
        write_result: object = None,
        write_error: BaseException | None = None,
        flush_error: BaseException | None = None,
    ) -> None:
        self.flush_error = flush_error
        self.write_error = write_error
        self.write_result = write_result
        self.writes = []

    def flush(self) -> None:
        if self.flush_error is not None:
            raise self.flush_error

    def write(self, value: bytes) -> object:
        self.writes.append(value)
        if self.write_error is not None:
            raise self.write_error
        return self.write_result


class _ProjectionBytesStream(_TerminalStream):
    def __init__(self, buffer: _ProjectionBytesBuffer) -> None:
        super().__init__()
        self.buffer = buffer


_LIFECYCLE_PROJECTION = (
    b"run=0123456789abcdef0123456789abcdef ordinal=1 "
    b"time=2026-08-14T00:00:00.000+00:00 source=application "
    b"event=runtime_started\n"
)

_FATAL_PROJECTION = (
    b"fatal run=0123456789abcdef0123456789abcdef ordinal=2 "
    b"time=2026-08-14T00:00:00.000+00:00 source=qt category=unknown "
    b"exception=RuntimeError\n"
    b"fatal-frame index=1 file=C:\\Users\\alice\\source.py function=callback line=12\n"
)

_MEDIA_PROJECTION = (
    b"media run=0123456789abcdef0123456789abcdef ordinal=3 "
    b"time=2026-08-17T00:00:00.000+00:00 source=media "
    b"category=media_worker_execution_failure phase=worker_execution "
    b"lifecycle=pending late_discarded=false origin=media_observation_owner "
    b"work=media-work-owned subscription=media-subscription-owned "
    b"batch=media-batch-owned revision=4 evidence=- tab=tab-owned "
    b"session=session-owned runtime=runtime-owned runtime_generation=2 "
    b"project=project-owned project_revision=8 source_context=source-owned "
    b"source_context_revision=3 exception=RuntimeError\n"
    b"media-chain index=1 relation=root exception=RuntimeError\n"
    b"media-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=callback line=12\n"
)

_MEDIA_IMPORT_PROJECTION = (
    b"media-import run=0123456789abcdef0123456789abcdef ordinal=6 "
    b"time=2026-08-17T00:00:00.000+00:00 source=media_import "
    b"category=media_import_review phase=probe lifecycle=failed "
    b"late_discarded=false origin=media_import_review_dialog "
    b"review=Review-owned item=Item-owned asset=- "
    b"code=media_decode_failed reason=decode_failed stream=-\n"
)

_MEDIA_IMPORT_DEBUG_PROJECTION = (
    b"media-import run=0123456789abcdef0123456789abcdef ordinal=6 "
    b"time=2026-08-17T00:00:00.000+00:00 source=media_import "
    b"category=media_import_review phase=probe lifecycle=failed "
    b"late_discarded=false origin=media_import_review_dialog "
    b"review=media-import-review-owned item=asset-owned asset=- "
    b"code=media_open_failed reason=container_open_failed stream=2\n"
    b"media-import-source file=C:\\Users\\alice\\bad.mp4\n"
    b"media-import-chain index=1 relation=root exception=MediaError "
    b"message=Unable to open media file C:\\Users\\alice\\bad.mp4: "
    b"Invalid data found when processing input\n"
    b"media-import-chain index=2 relation=cause exception=FFmpegError "
    b"message=Invalid data found when processing input\n"
    b"media-import-frame index=1 file=C:\\Users\\alice\\probe.py "
    b"function=probe_with_pyav line=120\n"
)

_MEDIA_DROP_PROJECTION = (
    b"media-drop run=0123456789abcdef0123456789abcdef ordinal=6 "
    b"time=2026-08-17T00:00:00.000+00:00 source=media_drop "
    b"category=media_drop_lifecycle phase=placement lifecycle=blocked "
    b"late_discarded=false origin=timeline_media_drop gesture=Gesture-owned "
    b"asset=Asset-owned code=media_drop_placement_blocked "
    b"reason=target_collision track=Track-owned at=50/25 "
    b"window=1280x720 scale=200\n"
)

_WORKSPACE_PROJECTION = (
    b"workspace run=0123456789abcdef0123456789abcdef ordinal=4 "
    b"time=2026-08-17T00:00:00.000+00:00 source=workspace "
    b"category=workspace_projection_degraded "
    b"code=program_settings_projection_refresh_failed "
    b"phase=program_settings_projection_refresh lifecycle=committed "
    b"origin=workspace_command_router operation=operation-owned "
    b"workspace=workspace-owned workspace_revision=7 "
    b"command=edit.apply_program_settings tab=tab-owned "
    b"session=session-owned runtime=runtime-owned runtime_generation=2 "
    b"project=project-owned project_revision=8 command_revision=11 "
    b"exception=RuntimeError\n"
    b"workspace-chain index=1 relation=root exception=RuntimeError\n"
    b"workspace-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=callback line=12\n"
)

_WORKSPACE_OPERATION_PROJECTION = (
    b"workspace run=0123456789abcdef0123456789abcdef ordinal=5 "
    b"time=2026-08-18T00:00:00.000+00:00 source=workspace "
    b"category=workspace_operation_failure owner=workspace "
    b"code=workspace_path_invalid phase=loading lifecycle=rejected "
    b"late_discarded=false origin=workspace_command_router "
    b"invocation=invocation-owned operation=operation-owned "
    b"workspace=workspace-owned workspace_revision=7 command=document.open "
    b"continuation=- reason=- tab=- tab_revision=- session=- session_revision=- "
    b"runtime=- runtime_revision=- runtime_generation=- project=- "
    b"project_revision=- command_revision=12\n"
)

_WORKSPACE_PATH_IDENTITY_PROJECTION = (
    _WORKSPACE_OPERATION_PROJECTION.replace(
        b"code=workspace_path_invalid phase=loading",
        b"code=workspace_path_identity_unavailable phase=preparing",
    ).replace(b"reason=-", b"reason=directory_case_rule_unavailable")
)

_WORKSPACE_CAUGHT_PROJECTION = (
    b"workspace run=0123456789abcdef0123456789abcdef ordinal=6 "
    b"time=2026-08-18T00:00:00.000+00:00 source=workspace "
    b"category=workspace_caught_exception "
    b"code=workspace_lifecycle_continue_failed phase=lifecycle_continue "
    b"lifecycle=failed late_discarded=false origin=workspace_lifecycle_driver "
    b"invocation=invocation-owned operation=operation-owned "
    b"workspace=workspace-owned workspace_revision=7 command=document.close "
    b"continuation=continuation-owned effect=- effect_kind=- "
    b"tab=tab-owned tab_revision=2 session=session-owned session_revision=3 "
    b"runtime=runtime-owned runtime_revision=4 runtime_generation=5 "
    b"project=project-owned project_revision=6 command_revision=12 "
    b"exception=RuntimeError\n"
    b"workspace-chain index=1 relation=root exception=RuntimeError\n"
    b"workspace-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=callback line=12\n"
)

_WORKSPACE_SHELL_EFFECT_PROJECTION = (
    b"workspace run=0123456789abcdef0123456789abcdef ordinal=7 "
    b"time=2026-08-18T00:00:00.000+00:00 source=workspace "
    b"category=workspace_caught_exception code=workspace_shell_effect_failed "
    b"phase=shell_effect lifecycle=terminal late_discarded=false "
    b"origin=workspace_shell_effect_executor invocation=invocation-owned "
    b"operation=- workspace=workspace-owned workspace_revision=7 "
    b"command=export.open_panel continuation=- effect=effect-owned "
    b"effect_kind=set_export_panel_visible tab=tab-owned tab_revision=2 "
    b"session=session-owned session_revision=3 runtime=runtime-owned "
    b"runtime_revision=4 runtime_generation=5 project=project-owned "
    b"project_revision=6 command_revision=12 exception=RuntimeError\n"
    b"workspace-chain index=1 relation=root exception=RuntimeError\n"
)

_PREVIEW_TYPED_PROJECTION = (
    b"preview run=0123456789abcdef0123456789abcdef ordinal=8 "
    b"time=2026-08-18T00:00:00.000+00:00 source=preview "
    b"category=preview_admission_failure origin=workspace_preview_runtime "
    b"code=core_graph_invalid phase=plan lifecycle=blocked "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 batch=- batch_revision=- "
    b"subscription=-\n"
)

_PREVIEW_CAUGHT_PROJECTION = (
    b"preview run=0123456789abcdef0123456789abcdef ordinal=9 "
    b"time=2026-08-18T00:00:00.000+00:00 source=preview "
    b"category=preview_admission_failure origin=workspace_preview_runtime "
    b"code=preview_preflight_exception phase=preflight lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 batch=batch-owned "
    b"batch_revision=4 subscription=subscription-owned exception=RuntimeError\n"
    b"preview-chain index=1 relation=root exception=RuntimeError\n"
    b"preview-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=callback line=12\n"
)

_EXPORT_TYPED_PROJECTION = (
    b"export run=0123456789abcdef0123456789abcdef ordinal=12 "
    b"time=2026-08-18T00:00:00.000+00:00 source=export "
    b"category=export_preflight_or_plan_failure origin=workspace_export_runtime "
    b"code=export_frame_rate_unsupported phase=plan lifecycle=blocked "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 batch=- batch_revision=- "
    b"subscription=- job=-\n"
)

_EXPORT_CAUGHT_PROJECTION = (
    b"export run=0123456789abcdef0123456789abcdef ordinal=13 "
    b"time=2026-08-18T00:00:00.000+00:00 source=export "
    b"category=export_preflight_or_plan_failure origin=workspace_export_runtime "
    b"code=export_preflight_exception phase=preflight lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 batch=batch-owned "
    b"batch_revision=4 subscription=subscription-owned job=- exception=RuntimeError\n"
    b"export-chain index=1 relation=root exception=RuntimeError\n"
    b"export-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=preflight line=12\n"
)

_EXPORT_BACKEND_TYPED_PROJECTION = (
    b"export-backend run=0123456789abcdef0123456789abcdef ordinal=14 "
    b"time=2026-08-18T00:00:00.000+00:00 source=export "
    b"category=export_backend_failure origin=workspace_export_runtime "
    b"code=export_backend_unexpected phase=render lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 job=job-owned lease=lease-owned\n"
)

_EXPORT_BACKEND_CAUGHT_PROJECTION = (
    b"export-backend run=0123456789abcdef0123456789abcdef ordinal=15 "
    b"time=2026-08-18T00:00:00.000+00:00 source=export "
    b"category=export_backend_failure origin=workspace_export_runtime "
    b"code=export_backend_exception phase=render lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned "
    b"runtime=runtime-owned runtime_generation=2 project=project-owned "
    b"project_revision=8 source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 job=job-owned lease=lease-owned "
    b"exception=RuntimeError\n"
    b"export-backend-chain index=1 relation=root exception=RuntimeError\n"
    b"export-backend-frame index=1 file=C:\\Users\\alice\\source.py "
    b"function=backend line=12\n"
)

_PREVIEW_PLAYBACK_TYPED_PROJECTION = (
    b"preview run=0123456789abcdef0123456789abcdef ordinal=10 "
    b"time=2026-08-18T00:00:00.000+00:00 source=preview "
    b"category=preview_playback_failure origin=workspace_preview_runtime "
    b"kind=media code=media_decode_failed phase=audio_worker lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned runtime=runtime-owned "
    b"runtime_generation=2 project=project-owned project_revision=8 "
    b"source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 generation=4 device_epoch=2 "
    b"request_identity=audio-4-2-7\n"
)

_PREVIEW_PLAYBACK_CAUGHT_PROJECTION = (
    b"preview run=0123456789abcdef0123456789abcdef ordinal=11 "
    b"time=2026-08-18T00:00:00.000+00:00 source=preview "
    b"category=preview_playback_failure origin=workspace_preview_runtime "
    b"kind=playback code=preview_playback_port_exception phase=port lifecycle=failed "
    b"late_discarded=false tab=tab-owned session=session-owned runtime=runtime-owned "
    b"runtime_generation=2 project=project-owned project_revision=8 "
    b"source_context=source-owned source_context_revision=3 "
    b"request=request-owned request_revision=1 generation=4 device_epoch=2 "
    b"request_identity=port-4-2 exception=RuntimeError\n"
    b"playback-chain index=1 relation=root exception=RuntimeError\n"
    b"playback-frame index=1 file=C:\\Program Files\\Movix\\preview source.py "
    b"function=callback line=12\n"
)

_QT_THEME_TYPED_PROJECTION = (
    b"qt-theme run=0123456789abcdef0123456789abcdef ordinal=16 "
    b"time=2026-08-18T00:00:00.000+00:00 source=qt "
    b"category=qt_theme_projection_failure origin=semantic_theme "
    b"sink=application code=qt_theme_application_apply_failed phase=apply "
    b"lifecycle=failed late_discarded=false\n"
)

_QT_THEME_CAUGHT_PROJECTION = (
    b"qt-theme run=0123456789abcdef0123456789abcdef ordinal=17 "
    b"time=2026-08-18T00:00:00.000+00:00 source=qt "
    b"category=qt_theme_projection_failure origin=semantic_theme "
    b"sink=private_sink code=qt_theme_sink_restore_failed phase=restore "
    b"lifecycle=failed late_discarded=false exception=RuntimeError\n"
    b"qt-theme-chain index=1 relation=root exception=RuntimeError\n"
    b"qt-theme-frame index=1 file=C:\\Program Files\\Movix\\semantic theme.py "
    b"function=restore_theme line=12\n"
)


@pytest.mark.parametrize(
    "stderr",
    [
        _ProjectionTextStream(write_result=1),
        _ProjectionTextStream(write_result=None),
        _ProjectionTextStream(write_error=OSError("write failed")),
        _ProjectionTextStream(write_error=RuntimeError("write failed")),
        _ProjectionTextStream(write_result=len(_LIFECYCLE_PROJECTION), flush_error=OSError("flush failed")),
        _ProjectionTextStream(
            write_result=len(_LIFECYCLE_PROJECTION),
            flush_error=RuntimeError("flush failed"),
        ),
        _ProjectionBytesStream(_ProjectionBytesBuffer(write_result=1)),
        _ProjectionBytesStream(_ProjectionBytesBuffer(write_result=None)),
        _ProjectionBytesStream(_ProjectionBytesBuffer(write_error=OSError("write failed"))),
        _ProjectionBytesStream(
            _ProjectionBytesBuffer(
                write_result=len(_LIFECYCLE_PROJECTION),
                flush_error=OSError("flush failed"),
            )
        ),
    ],
)
def test_terminal_projection_failures_force_exit_once(stderr) -> None:
    module = _entry_module()
    termination_codes = []

    class _TerminalExit(BaseException):
        pass

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _TerminalExit()

    capability = module._TerminalCapability(
        _TerminalStream(),
        stderr,
        terminator=terminate,
    )
    capability._bind_runtime()

    with pytest.raises(_TerminalExit):
        capability._write_debug_projection(_LIFECYCLE_PROJECTION)
    assert termination_codes == [1]


@pytest.mark.parametrize("stream_name", ["stdout", "stderr"])
@pytest.mark.parametrize("failure", ["closed", "unwritable"])
def test_terminal_stream_loss_forces_exit_once_before_write(
    stream_name: str,
    failure: str,
) -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    broken_stream = stdout if stream_name == "stdout" else stderr
    if failure == "closed":
        broken_stream.closed = True
    else:
        broken_stream._writable = False
    termination_codes = []

    class _TerminalExit(BaseException):
        pass

    def terminate(code: int) -> None:
        termination_codes.append(code)
        raise _TerminalExit()

    capability = module._TerminalCapability(stdout, stderr, terminator=terminate)
    capability._bind_runtime()

    with pytest.raises(_TerminalExit):
        capability._write_debug_projection(_LIFECYCLE_PROJECTION)
    assert termination_codes == [1]
    assert stderr.writes == []


def test_terminal_capability_accepts_only_private_debug_projections() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_FATAL_PROJECTION)

    assert stdout.writes == []
    assert stderr.writes == [_FATAL_PROJECTION.decode("ascii")]
    with pytest.raises(module._BootstrapInvariantError):
        capability._write_debug_projection(b"unrestricted bytes\n")


def test_terminal_capability_accepts_only_runtime_filtered_media_projection() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_MEDIA_PROJECTION)

    assert stderr.writes == [_MEDIA_PROJECTION.decode("ascii")]
    with pytest.raises(module._BootstrapInvariantError):
        capability._write_debug_projection(
            _MEDIA_PROJECTION.replace(
                b"media-chain index=1 relation=root exception=RuntimeError",
                b"media-chain index=1 relation=root message=RAW_ARGS",
            )
        )


def test_terminal_capability_accepts_filtered_media_import_projection() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_MEDIA_IMPORT_PROJECTION)

    assert stderr.writes == [_MEDIA_IMPORT_PROJECTION.decode("ascii")]
    for forged in (
        _MEDIA_IMPORT_PROJECTION.replace(
            b"source=media_import",
            b"source=media",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"category=media_import_review",
            b"category=media_worker_execution_failure",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"reason=decode_failed",
            b"reason=RAW_REASON",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"code=media_decode_failed",
            b"code=media_decode_failed exception=Raw",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"late_discarded=false",
            b"late_discarded=maybe",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(b" ordinal=6", b" ordinal=0"),
        _MEDIA_IMPORT_PROJECTION.replace(
            b"code=media_decode_failed",
            b"code=media_decode_failed extra=raw",
        ),
        _MEDIA_IMPORT_PROJECTION.replace(b"\n", b"\r\n"),
    ):
        with pytest.raises(module._BootstrapInvariantError):
            capability._write_debug_projection(forged)


def test_terminal_capability_accepts_filtered_media_drop_projection() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_MEDIA_DROP_PROJECTION)

    assert stderr.writes == [_MEDIA_DROP_PROJECTION.decode("ascii")]
    for forged in (
        _MEDIA_DROP_PROJECTION.replace(b"source=media_drop", b"source=media"),
        _MEDIA_DROP_PROJECTION.replace(
            b"category=media_drop_lifecycle",
            b"category=media_drop_other",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"origin=timeline_media_drop",
            b"origin=other",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"phase=placement lifecycle=blocked",
            b"phase=dispatch lifecycle=blocked",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"reason=target_collision",
            b"reason=RAW_REASON",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"reason=target_collision",
            b"reason=-",
        ),
        _MEDIA_DROP_PROJECTION.replace(b"late_discarded=false", b"late_discarded=maybe"),
        _MEDIA_DROP_PROJECTION.replace(b" ordinal=6", b" ordinal=0"),
        _MEDIA_DROP_PROJECTION.replace(b"at=50/25", b"at=50"),
        _MEDIA_DROP_PROJECTION.replace(b"at=50/25", b"at=50/0"),
        _MEDIA_DROP_PROJECTION.replace(b"window=1280x720", b"window=1280x"),
        _MEDIA_DROP_PROJECTION.replace(b"scale=200", b"scale=0"),
        _MEDIA_DROP_PROJECTION.replace(b"asset=Asset-owned", b"asset=sp ace"),
        _MEDIA_DROP_PROJECTION.replace(
            b"code=media_drop_placement_blocked",
            b"code=media_drop_placement_blocked extra=raw",
        ),
        _MEDIA_DROP_PROJECTION.replace(
            b"asset=Asset-owned",
            b"extra=raw asset=Asset-owned",
        ),
        _MEDIA_DROP_PROJECTION.replace(b"\n", b"\r\n"),
    ):
        with pytest.raises(module._BootstrapInvariantError):
            capability._write_debug_projection(forged)


def test_terminal_capability_accepts_media_import_debug_body() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_MEDIA_IMPORT_DEBUG_PROJECTION)

    assert stderr.writes == [_MEDIA_IMPORT_DEBUG_PROJECTION.decode("ascii")]
    source_line = b"media-import-source file=C:\\Users\\alice\\bad.mp4\n"
    source_moved = _MEDIA_IMPORT_DEBUG_PROJECTION.replace(source_line, b"")
    source_moved = source_moved[:-1] + source_line
    for forged in (
        source_moved,
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"media-import-chain index=2",
            b"media-import-chain index=3",
        ),
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"relation=root exception=MediaError",
            b"relation=cause exception=MediaError",
        ),
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"media-import-frame index=1",
            b"media-import-frame index=2",
        ),
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"media-import-source",
            b"media-import-raw",
        ),
        _MEDIA_IMPORT_DEBUG_PROJECTION.replace(
            b"reason=container_open_failed stream=2",
            b"reason=container_open_failed stream=-1",
        ),
    ):
        with pytest.raises(module._BootstrapInvariantError):
            capability._write_debug_projection(forged)


def test_terminal_capability_accepts_only_filtered_workspace_projection() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_WORKSPACE_PROJECTION)

    assert stdout.writes == []
    assert stderr.writes == [_WORKSPACE_PROJECTION.decode("ascii")]


@pytest.mark.parametrize(
    "projection",
    (
        _WORKSPACE_OPERATION_PROJECTION,
        _WORKSPACE_PATH_IDENTITY_PROJECTION,
        _WORKSPACE_CAUGHT_PROJECTION,
        _WORKSPACE_SHELL_EFFECT_PROJECTION,
    ),
)
def test_terminal_capability_accepts_g2b_workspace_debug_projections(
    projection: bytes,
) -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_debug_projection(projection)

    assert stdout.writes == []
    assert stderr.writes == [projection.decode("ascii")]


@pytest.mark.parametrize(
    "projection",
    (
        _WORKSPACE_OPERATION_PROJECTION.replace(
            b" command=document.open", b" command=document.open exception=RuntimeError"
        ),
        _WORKSPACE_OPERATION_PROJECTION.replace(
            b"tab=- tab_revision=-", b"tab=tab-owned tab_revision=-"
        ),
        _WORKSPACE_OPERATION_PROJECTION.replace(
            b"reason=-", b"reason=directory_case_rule_unavailable"
        ),
        _WORKSPACE_PATH_IDENTITY_PROJECTION.replace(
            b"reason=directory_case_rule_unavailable", b"reason=WinError5"
        ),
        _WORKSPACE_CAUGHT_PROJECTION.replace(
            b"workspace-chain index=1", b"workspace-chain index=2"
        ),
        _WORKSPACE_CAUGHT_PROJECTION.replace(
            b"effect=- effect_kind=-", b"effect=effect-owned effect_kind=-"
        ),
        _WORKSPACE_SHELL_EFFECT_PROJECTION.replace(
            b"command=export.open_panel", b"command=view.theme_light"
        ),
    ),
)
def test_workspace_g2b_validator_rejects_crossed_or_raw_projection(
    projection: bytes,
) -> None:
    module = _entry_module()

    assert not module._is_workspace_projection(projection)

    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())
    capability._bind_runtime()
    with pytest.raises(module._BootstrapInvariantError):
        capability._write_debug_projection(projection)


def test_terminal_capability_accepts_strict_preview_admission_debug_projections(
) -> None:
    module = _entry_module()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(_TerminalStream(), stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_PREVIEW_TYPED_PROJECTION)
    capability._write_debug_projection(_PREVIEW_CAUGHT_PROJECTION)

    assert stderr.writes == [
        _PREVIEW_TYPED_PROJECTION.decode("ascii"),
        _PREVIEW_CAUGHT_PROJECTION.decode("ascii"),
    ]


def test_terminal_capability_accepts_strict_preview_playback_debug_projections() -> None:
    module = _entry_module()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(_TerminalStream(), stderr)
    capability._bind_runtime()

    capability._write_debug_projection(_PREVIEW_PLAYBACK_TYPED_PROJECTION)
    capability._write_debug_projection(_PREVIEW_PLAYBACK_CAUGHT_PROJECTION)

    assert stderr.writes == [
        _PREVIEW_PLAYBACK_TYPED_PROJECTION.decode("ascii"),
        _PREVIEW_PLAYBACK_CAUGHT_PROJECTION.decode("ascii"),
    ]


def test_preview_playback_validator_rejects_cross_family_and_structure_injection() -> None:
    module = _entry_module()
    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())
    capability._bind_runtime()
    invalid_projections = (
        _PREVIEW_PLAYBACK_TYPED_PROJECTION.replace(
            b"kind=media code=media_decode_failed",
            b"kind=core code=media_decode_failed",
        ),
        _PREVIEW_PLAYBACK_TYPED_PROJECTION.replace(
            b"request_identity=audio-4-2-7",
            b"request_identity=audio-4-2-7=inject",
        ),
        _PREVIEW_PLAYBACK_TYPED_PROJECTION.replace(
            b"request_identity=audio-4-2-7\n",
            b"request_identity=audio-4-2-7 batch=-\n",
        ),
        _PREVIEW_PLAYBACK_CAUGHT_PROJECTION.replace(
            b"playback-chain index=1",
            b"preview-chain index=1",
        ),
        _PREVIEW_PLAYBACK_CAUGHT_PROJECTION.replace(
            b"kind=playback code=preview_playback_port_exception",
            b"kind=media code=preview_playback_port_exception",
        ),
        _PREVIEW_PLAYBACK_CAUGHT_PROJECTION.replace(
            b"lifecycle=failed late_discarded=false",
            b"lifecycle=terminal late_discarded=true",
        ).replace(
            b"file=C:\\Program Files\\Movix\\preview source.py",
            b"file=C:\\Program Files\\Movix\\preview=source.py",
        ),
    )
    for projection in invalid_projections:
        assert not module._is_preview_playback_projection(projection)
        with pytest.raises(module._BootstrapInvariantError):
            capability._write_debug_projection(projection)


def test_preview_validator_accepts_terminal_late_and_ascii_space_frame_path() -> None:
    module = _entry_module()
    late_projection = _PREVIEW_CAUGHT_PROJECTION.replace(
        b"lifecycle=failed late_discarded=false",
        b"lifecycle=terminal late_discarded=true",
    ).replace(
        b"file=C:\\Users\\alice\\source.py",
        b"file=C:\\Program Files\\Movix\\preview source.py",
    )

    assert module._is_preview_projection(late_projection)
    assert module._is_debug_projection(late_projection)


def test_preview_validator_covers_registered_typed_codes_and_rejects_terminal_sets() -> None:
    module = _entry_module()
    from movix.media import MediaObservationFailureReason
    from movix.preflight import (
        ProgramPreflightBlockedCode,
        ProgramPreflightInvalidCode,
        ProgramPreflightStaleCode,
    )
    from movix.program import (
        ProgramInvalidCode,
        ProgramUnknownCode,
        ProgramUnsupportedCode,
    )

    typed_rows = (
        (
            b"plan",
            b"blocked",
            tuple(
                code.value.encode("ascii")
                for code in (
                    *ProgramInvalidCode,
                    *ProgramUnsupportedCode,
                    *ProgramUnknownCode,
                )
            ),
        ),
        (
            b"delivery",
            b"failed",
            tuple(
                code.value.encode("ascii")
                for code in MediaObservationFailureReason
                if code
                not in {
                    MediaObservationFailureReason.CANCELLED,
                    MediaObservationFailureReason.STALE,
                    MediaObservationFailureReason.CLOSED,
                }
            ),
        ),
        (
            b"preflight",
            b"blocked",
            tuple(
                code.value.encode("ascii")
                for code in (*ProgramPreflightBlockedCode, *ProgramPreflightInvalidCode)
            ),
        ),
    )
    for phase, lifecycle, codes in typed_rows:
        for code in codes:
            projection = _PREVIEW_TYPED_PROJECTION.replace(
                b"code=core_graph_invalid phase=plan lifecycle=blocked",
                b"code=" + code + b" phase=" + phase + b" lifecycle=" + lifecycle,
            )
            if phase in {b"delivery", b"preflight"}:
                projection = projection.replace(
                    b"batch=- batch_revision=- subscription=-",
                    b"batch=batch-owned batch_revision=4 subscription=subscription-owned",
                )
            assert module._is_preview_projection(projection), (phase, code)

    for stale_code in ProgramPreflightStaleCode:
        projection = _PREVIEW_TYPED_PROJECTION.replace(
            b"code=core_graph_invalid phase=plan lifecycle=blocked",
            b"code=" + stale_code.value.encode("ascii") + b" phase=preflight lifecycle=blocked",
        ).replace(
            b"batch=- batch_revision=- subscription=-",
            b"batch=batch-owned batch_revision=4 subscription=subscription-owned",
        )
        assert not module._is_preview_projection(projection)

    for terminal_reason in (
        MediaObservationFailureReason.CANCELLED,
        MediaObservationFailureReason.STALE,
        MediaObservationFailureReason.CLOSED,
    ):
        projection = _PREVIEW_TYPED_PROJECTION.replace(
            b"code=core_graph_invalid phase=plan lifecycle=blocked",
            b"code="
            + terminal_reason.value.encode("ascii")
            + b" phase=delivery lifecycle=failed",
        ).replace(
            b"batch=- batch_revision=- subscription=-",
            b"batch=batch-owned batch_revision=4 subscription=subscription-owned",
        )
        assert not module._is_preview_projection(projection)


def test_export_validator_accepts_typed_and_caught_debug_projections() -> None:
    module = _entry_module()
    delivery = _EXPORT_TYPED_PROJECTION.replace(
        b"code=export_frame_rate_unsupported phase=plan lifecycle=blocked",
        b"code=worker_failed phase=delivery lifecycle=failed",
    ).replace(
        b"batch=- batch_revision=- subscription=-",
        b"batch=batch-owned batch_revision=4 subscription=subscription-owned",
    )
    for projection in (_EXPORT_TYPED_PROJECTION, delivery, _EXPORT_CAUGHT_PROJECTION):
        assert module._is_export_projection(projection)
        assert module._is_debug_projection(projection)


def test_export_backend_validator_is_an_independent_strict_debug_family() -> None:
    module = _entry_module()

    for projection in (
        _EXPORT_BACKEND_TYPED_PROJECTION,
        _EXPORT_BACKEND_CAUGHT_PROJECTION,
    ):
        assert module._is_export_backend_projection(projection)
        assert module._is_debug_projection(projection)
        assert not module._is_export_projection(projection)

    for code in module._EXPORT_BACKEND_TYPED_CODES:
        projection = _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"code=export_backend_unexpected",
            b"code=" + code,
        )
        assert module._is_export_backend_projection(projection), code

    invalid = (
        _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"code=export_backend_unexpected",
            b"code=export_cancelled",
        ),
        _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"job=job-owned lease=lease-owned\n",
            b"job=- lease=lease-owned\n",
        ),
        _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"late_discarded=false",
            b"late_discarded=true",
        ),
        _EXPORT_BACKEND_CAUGHT_PROJECTION.replace(
            b"export-backend-chain index=1",
            b"export-chain index=1",
        ),
        _EXPORT_BACKEND_TYPED_PROJECTION.replace(
            b"request=request-owned request_revision=1",
            b"request=request-owned request_revision=1 message=RAW",
        ),
    )
    for projection in invalid:
        assert not module._is_export_backend_projection(projection)
        assert not module._is_debug_projection(projection)


def test_qt_theme_validator_is_an_independent_strict_debug_family() -> None:
    module = _entry_module()

    for projection in (_QT_THEME_TYPED_PROJECTION, _QT_THEME_CAUGHT_PROJECTION):
        assert module._is_qt_theme_projection(projection)
        assert module._is_debug_projection(projection)
        assert not module._is_export_projection(projection)
        assert not module._is_export_backend_projection(projection)

    for code, (sink_kind, phase) in module._QT_THEME_ROWS.items():
        sink = b"application" if sink_kind == b"application" else b"private_sink"
        projection = (
            _QT_THEME_TYPED_PROJECTION
            .replace(b"sink=application", b"sink=" + sink)
            .replace(b"code=qt_theme_application_apply_failed", b"code=" + code)
            .replace(b"phase=apply", b"phase=" + phase)
        )
        assert module._is_qt_theme_projection(projection), code

    invalid = (
        _QT_THEME_TYPED_PROJECTION.replace(
            b"category=qt_theme_projection_failure",
            b"category=export_backend_failure",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(b"source=qt", b"source=export"),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"sink=application code=qt_theme_application_apply_failed",
            b"sink=private_sink code=qt_theme_application_apply_failed",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"phase=apply lifecycle=failed",
            b"phase=capture lifecycle=failed",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"late_discarded=false",
            b"late_discarded=true",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"late_discarded=false\n",
            b"late_discarded=false message=RAW\n",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"sink=application",
            b"sink=application sink=private_sink",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"qt-theme-chain index=1",
            b"export-chain index=1",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"relation=root",
            b"relation=cause",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"qt-theme-frame index=1",
            b"qt-theme-frame index=2",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"qt-theme-frame index=1",
            b"truncated=unknown_reason\nqt-theme-frame index=1",
        ),
        _QT_THEME_CAUGHT_PROJECTION.replace(
            b"exception=RuntimeError\n",
            b"exception=RuntimeError=RAW\n",
            1,
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"code=qt_theme_application_apply_failed",
            b"code=future_theme_code",
        ),
        _QT_THEME_TYPED_PROJECTION.replace(
            b"source=qt",
            b"source=qt\xff",
        ),
    )
    for projection in invalid:
        assert not module._is_qt_theme_projection(projection)
        assert not module._is_debug_projection(projection)


@pytest.mark.parametrize(
    "projection",
    [
        _EXPORT_TYPED_PROJECTION.replace(
            b"category=export_preflight_or_plan_failure",
            b"category=preview_admission_failure",
        ),
        _EXPORT_TYPED_PROJECTION.replace(
            b"code=export_frame_rate_unsupported",
            b"code=future_export_code",
        ),
        _EXPORT_TYPED_PROJECTION.replace(
            b"subscription=- job=-\n",
            b"subscription=- job=- message=RAW\n",
        ),
        _EXPORT_TYPED_PROJECTION.replace(
            b"runtime=runtime-owned",
            b"runtime=runtime-owned\xff",
        ),
        _EXPORT_TYPED_PROJECTION.replace(
            b"phase=plan lifecycle=blocked",
            b"phase=plan lifecycle=failed",
        ),
        _EXPORT_CAUGHT_PROJECTION.replace(
            b"export-chain index=1",
            b"preview-chain index=1",
        ),
        _EXPORT_CAUGHT_PROJECTION.replace(
            b"exception=RuntimeError\n",
            b"exception=RuntimeError=RAW\n",
            1,
        ),
    ],
)
def test_export_validator_rejects_cross_family_raw_non_ascii_and_invalid_bytes(
    projection: bytes,
) -> None:
    module = _entry_module()
    assert not module._is_export_projection(projection)
    assert not module._is_debug_projection(projection)


@pytest.mark.parametrize(
    "projection",
    [
        _PREVIEW_TYPED_PROJECTION.replace(
            b"category=preview_admission_failure",
            b"category=preview_playback_failure",
        ),
        _PREVIEW_TYPED_PROJECTION.replace(
            b"code=core_graph_invalid",
            b"code=future_preview_code",
        ),
        _PREVIEW_TYPED_PROJECTION.replace(
            b"phase=plan lifecycle=blocked",
            b"phase=delivery lifecycle=blocked",
        ),
        _PREVIEW_TYPED_PROJECTION + b"preview-chain index=1 relation=root exception=RuntimeError\n",
        _PREVIEW_CAUGHT_PROJECTION.replace(
            b"preview-chain index=1 relation=root exception=RuntimeError\n",
            b"raw message=provider failure\n",
        ),
        _PREVIEW_CAUGHT_PROJECTION.replace(
            b"late_discarded=false",
            b"late_discarded=true",
        ),
    ],
)
def test_preview_validator_rejects_future_raw_or_invalid_projection(
    projection: bytes,
) -> None:
    module = _entry_module()
    assert not module._is_preview_projection(projection)
    assert not module._is_debug_projection(projection)


def test_workspace_validator_accepts_runtime_filtered_projection() -> None:
    entry_module = _entry_module()
    runtime_module = importlib.import_module("movix.app._local_diagnostics")
    try:
        raise RuntimeError("RAW_MESSAGE token=TOKEN_LEAK")
    except RuntimeError as error:
        record_input = runtime_module._validate_workspace_projection_degraded_input(
            source="workspace",
            category="workspace_projection_degraded",
            code="program_settings_projection_refresh_failed",
            phase="program_settings_projection_refresh",
            lifecycle="committed",
            origin="workspace_command_router",
            operation_id="operation-owned",
            workspace_id="workspace-owned",
            workspace_revision=7,
            command="edit.apply_program_settings",
            tab_id="tab-owned",
            session_id="session-owned",
            runtime_id="runtime-owned",
            runtime_generation=2,
            project_id="project-owned",
            project_revision=8,
            command_revision=11,
            exception=error,
        )
    assert record_input is not None
    observation = runtime_module._canonical_workspace_observation(
        run_id="0123456789abcdef0123456789abcdef",
        ordinal=4,
        timestamp="2026-08-17T00:00:00.000+00:00",
        record_input=record_input,
    )
    projection = runtime_module._project_canonical_observation(observation).debug

    assert entry_module._is_workspace_projection(projection)
    text = projection.decode("ascii")
    assert "workspace-chain index=1 relation=root exception=RuntimeError" in text
    assert "RAW_MESSAGE" not in text
    assert "TOKEN_LEAK" not in text


@pytest.mark.parametrize(
    "category",
    (
        b"workspace_operation_failure",
        b"workspace_caught_exception",
        b"preview_admission_failure",
        b"preview_playback_failure",
        b"export_preflight_or_plan_failure",
        b"export_backend_failure",
        b"qt_theme_projection_failure",
    ),
)
def test_workspace_projection_rejects_every_future_category(category: bytes) -> None:
    module = _entry_module()
    projection = _WORKSPACE_PROJECTION.replace(
        b"category=workspace_projection_degraded",
        b"category=" + category,
    )

    assert not module._is_workspace_projection(projection)


@pytest.mark.parametrize(
    "projection",
    (
        _WORKSPACE_PROJECTION.replace(
            b" exception=RuntimeError\n",
            b" message=RAW_MESSAGE exception=RuntimeError\n",
        ),
        _WORKSPACE_PROJECTION.replace(
            b" code=program_settings_projection_refresh_failed",
            b" unknown=forged code=program_settings_projection_refresh_failed",
        ),
        _WORKSPACE_PROJECTION.replace(
            b" code=program_settings_projection_refresh_failed",
            b"",
        ),
        _WORKSPACE_PROJECTION.replace(
            b" code=program_settings_projection_refresh_failed",
            b" code=program_settings_projection_refresh_failed"
            b" code=program_settings_projection_refresh_failed",
        ),
        _WORKSPACE_PROJECTION.replace(b"RuntimeError", b"Runtime\xffError", 1),
        _WORKSPACE_PROJECTION.replace(b"operation-owned", b"operation\towned"),
        _WORKSPACE_PROJECTION.replace(b"\n", b"\r\n", 1),
        _WORKSPACE_PROJECTION[:-1],
        _WORKSPACE_PROJECTION.replace(
            b"workspace-chain",
            b"\nworkspace-chain",
            1,
        ),
        _WORKSPACE_PROJECTION.replace(b"ordinal=4", b"ordinal=0"),
        _WORKSPACE_PROJECTION.replace(b"index=1 relation=root", b"index=2 relation=root"),
        _WORKSPACE_PROJECTION.replace(b"relation=root", b"relation=cause"),
        _WORKSPACE_PROJECTION.replace(
            b"command_revision=11 exception=RuntimeError",
            b"command_revision=11 exception=LookupError",
        ),
        _WORKSPACE_PROJECTION.replace(
            b"workspace-frame index=1",
            b"workspace-frame index=2",
        ),
        _WORKSPACE_PROJECTION.replace(b" function=callback", b" function="),
        _WORKSPACE_PROJECTION.replace(
            b"workspace-frame index=1",
            b"truncated=traceback_frames\nworkspace-frame index=1",
        ),
        _WORKSPACE_PROJECTION[:-1] + b"\ntruncated=unknown_reason\n",
        _WORKSPACE_PROJECTION[:-1]
        + b"\ntruncated=traceback_frames\ntruncated=traceback_frames\n",
        _WORKSPACE_PROJECTION[:-1] + (b"x" * 8192) + b"\n",
        _WORKSPACE_PROJECTION + (b"extra\n" * 40),
    ),
)
def test_workspace_projection_rejects_malformed_or_raw_bytes(projection: bytes) -> None:
    module = _entry_module()
    capability = module._TerminalCapability(_TerminalStream(), _TerminalStream())
    capability._bind_runtime()

    assert not module._is_workspace_projection(projection)
    with pytest.raises(module._BootstrapInvariantError):
        capability._write_debug_projection(projection)


def test_workspace_projection_rejects_chain_and_frame_overflow() -> None:
    module = _entry_module()
    header, _chain, frame, _empty = _WORKSPACE_PROJECTION.split(b"\n")
    chains = [
        b"workspace-chain index=1 relation=root exception=RuntimeError",
        *(
            b"workspace-chain index="
            + str(index).encode("ascii")
            + b" relation=cause exception=RuntimeError"
            for index in range(2, 14)
        ),
    ]
    chain_overflow = b"\n".join((header, *chains, frame, b""))
    frames = [
        b"workspace-frame index="
        + str(index).encode("ascii")
        + b" file=C:\\Users\\alice\\source.py function=callback line=12"
        for index in range(1, 14)
    ]
    frame_overflow = b"\n".join((header, chains[0], *frames, b""))

    assert not module._is_workspace_projection(chain_overflow)
    assert not module._is_workspace_projection(frame_overflow)


def test_gui_script_has_one_qt_free_bootstrap_and_no_forbidden_terminal_api() -> None:
    module = _entry_module()
    project_root = Path(__file__).resolve().parents[1]
    with (project_root / "pyproject.toml").open("rb") as project_file:
        project = tomllib.load(project_file)
    source = Path(module.__file__).read_text(encoding="utf-8")

    assert project["project"]["gui-scripts"] == {"movix": "movix.application_entry:main"}
    assert source.count('import_module("movix.ui.qt.application")') == 1
    allowed_kernel32_calls = {
        "GetStdHandle",
        "GetConsoleMode",
        "SetStdHandle",
        "GetLastError",
        "AttachConsole",
        "CreateToolhelp32Snapshot",
        "Process32FirstW",
        "Process32NextW",
        "OpenProcess",
        "GetProcessTimes",
        "CloseHandle",
    }
    assert set(re.findall(r"kernel32\.([A-Za-z0-9_]+)", source)) == allowed_kernel32_calls
    assert module._PROCESS_QUERY_LIMITED_INFORMATION == 0x1000
    for forbidden in (
        "FreeConsole",
        "AllocConsole",
        "GetConsoleWindow",
        "Dwm",
        "winreg",
        "AttachConsole(-1)",
        "_ATTACH_PARENT_PROCESS",
        "GetCurrentProcessId",
        "GetModuleFileName",
        "QueryFullProcessImageName",
        "CommandLineToArgvW",
        "GetCommandLine",
        "fallback",
    ):
        assert forbidden not in source


def _timeline_renderer_projection(**overrides: bytes) -> bytes:
    fields = {
        b"run": b"0123456789abcdef0123456789abcdef",
        b"ordinal": b"7",
        b"time": b"2026-08-30T00:00:00.000+00:00",
        b"source": b"qt",
        b"category": b"timeline_renderer_runtime_observation",
        b"origin": b"timeline_quick_adapter",
        b"embedding": b"qquickview_window_container",
        b"backend": b"vulkan",
        b"device_state": b"present",
        b"generation": b"3",
        b"lifecycle": b"after_synchronizing",
        b"failure_code": b"-",
    }
    fields.update(
        {key.encode("ascii"): value for key, value in overrides.items()}
    )
    return (
        b"timeline-renderer "
        + b" ".join(key + b"=" + value for key, value in fields.items())
        + b"\n"
    )


def test_timeline_renderer_debug_projection_uses_fixed_ascii_grammar() -> None:
    module = _entry_module()
    projection = _timeline_renderer_projection()

    assert module._is_timeline_renderer_projection(projection)
    assert module._is_debug_projection(projection)
    for backend in (
        b"opengl",
        b"openvg",
        b"direct3d11",
        b"direct3d12",
        b"vulkan",
        b"metal",
        b"software",
        b"null",
        b"unavailable",
    ):
        assert module._is_timeline_renderer_projection(
            _timeline_renderer_projection(backend=backend)
        )
    for device_state in (b"present", b"null", b"unavailable"):
        assert module._is_timeline_renderer_projection(
            _timeline_renderer_projection(device_state=device_state)
        )
    for lifecycle in (
        b"initialization",
        b"scenegraph",
        b"after_synchronizing",
        b"after_frame_end",
        b"release",
    ):
        assert module._is_timeline_renderer_projection(
            _timeline_renderer_projection(lifecycle=lifecycle)
        )
    for failure_code in (
        b"qml_load",
        b"rhi",
        b"scenegraph",
        b"frame_lifecycle",
        b"projection_apply",
    ):
        assert module._is_timeline_renderer_projection(
            _timeline_renderer_projection(
                lifecycle=b"typed_failure",
                failure_code=failure_code,
            )
        )


@pytest.mark.parametrize(
    "projection",
    (
        _timeline_renderer_projection(backend=b"unknown"),
        _timeline_renderer_projection(device_state=b"false"),
        _timeline_renderer_projection(
            lifecycle=b"typed_failure",
            failure_code=b"-",
        ),
        _timeline_renderer_projection(
            lifecycle=b"after_frame_end",
            failure_code=b"rhi",
        ),
        _timeline_renderer_projection()[:-1] + b"\r\n",
        _timeline_renderer_projection() + b"raw=extra\n",
        _timeline_renderer_projection().replace(
            b"backend=vulkan",
            b"backend=vulkan exception=RuntimeError",
        ),
        _timeline_renderer_projection().replace(
            b"device_state=present",
            b"device_state=present vendor=NVIDIA",
        ),
    ),
)
def test_timeline_renderer_debug_projection_rejects_open_or_unbounded_fields(
    projection: bytes,
) -> None:
    module = _entry_module()

    assert not module._is_timeline_renderer_projection(projection)
    assert not module._is_debug_projection(projection)
