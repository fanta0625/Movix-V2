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


def _capture_delegate(monkeypatch, module, result: int = 17):
    calls = []

    def delegate(argv, bootstrap_handoff):
        calls.append((list(argv), bootstrap_handoff))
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
        capability._write_lifecycle_projection(_LIFECYCLE_PROJECTION)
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
        capability._write_lifecycle_projection(_LIFECYCLE_PROJECTION)
    assert termination_codes == [1]
    assert stderr.writes == []


def test_terminal_capability_accepts_only_the_private_fatal_projection() -> None:
    module = _entry_module()
    stdout = _TerminalStream()
    stderr = _TerminalStream()
    capability = module._TerminalCapability(stdout, stderr)
    capability._bind_runtime()

    capability._write_fatal_projection(_FATAL_PROJECTION)

    assert stdout.writes == []
    assert stderr.writes == [_FATAL_PROJECTION.decode("ascii")]
    with pytest.raises(module._BootstrapInvariantError):
        capability._write_fatal_projection(b"unrestricted bytes\n")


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
