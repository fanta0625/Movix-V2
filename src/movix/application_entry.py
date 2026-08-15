"""Qt-free bootstrap for the sole Movix GUI entry point."""

from __future__ import annotations

import argparse
import ctypes
import importlib
import io
import os
import sys
from enum import Enum
from typing import Callable, Sequence


_STD_ERROR_HANDLE = -12
_STD_OUTPUT_HANDLE = -11
_BOOL = ctypes.c_int
_DWORD = ctypes.c_uint32
_HANDLE = ctypes.c_void_p
_LPDWORD = ctypes.POINTER(_DWORD)
_INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_TH32CS_SNAPPROCESS = 0x00000002
_ERROR_NO_MORE_FILES = 18
_ULONG_PTR = ctypes.c_size_t
_LONG = ctypes.c_int32


class _FILETIME(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", _DWORD),
        ("dwHighDateTime", _DWORD),
    ]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", _DWORD),
        ("cntUsage", _DWORD),
        ("th32ProcessID", _DWORD),
        ("th32DefaultHeapID", _ULONG_PTR),
        ("th32ModuleID", _DWORD),
        ("cntThreads", _DWORD),
        ("th32ParentProcessID", _DWORD),
        ("pcPriClassBase", _LONG),
        ("dwFlags", _DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


_LPFILETIME = ctypes.POINTER(_FILETIME)
_LPPROCESSENTRY32W = ctypes.POINTER(_PROCESSENTRY32W)


class _ArgumentParseExit(Exception):
    def __init__(self, code: int) -> None:
        self.code = code


class _BootstrapInvariantError(RuntimeError):
    """Signal a private bootstrap handoff invariant violation."""


class _ProcessDiscoveryError(RuntimeError):
    """Signal a failed snapshot enumeration."""


class _DebugProfile(Enum):
    ENABLED = "debug"


class _TerminalCapability:
    """Private, one-runtime terminal output and fail-fast capability."""

    def __init__(
        self,
        stdout: object,
        stderr: object,
        *,
        terminator: Callable[[int], object] = os._exit,
    ) -> None:
        self._stderr = stderr
        self._stdout = stdout
        self._runtime_bound = False
        self._terminator = terminator

    def _bind_runtime(self) -> None:
        if self._runtime_bound:
            raise _BootstrapInvariantError("terminal capability already bound")
        self._runtime_bound = True

    def _write_lifecycle_projection(self, projection: bytes) -> None:
        if not self._runtime_bound:
            raise _BootstrapInvariantError("terminal capability is not runtime bound")
        if not _is_lifecycle_projection(projection):
            raise _BootstrapInvariantError("terminal capability received an invalid projection")

        self._confirm_writable_or_force_exit()
        try:
            _write_projection(self._stderr, projection)
        except Exception:
            self._force_exit()

    def _write_fatal_projection(self, projection: bytes) -> None:
        if not self._runtime_bound:
            raise _BootstrapInvariantError("terminal capability is not runtime bound")
        if not _is_fatal_projection(projection):
            raise _BootstrapInvariantError("terminal capability received an invalid fatal projection")

        self._confirm_writable_or_force_exit()
        try:
            _write_projection(self._stderr, projection)
        except Exception:
            self._force_exit()

    def _confirm_writable_or_force_exit(self) -> None:
        if not _streams_are_writable(self._stdout, self._stderr):
            self._force_exit()

    def _force_exit(self) -> None:
        self._terminator(1)
        raise _BootstrapInvariantError("terminal terminator returned")


class _BootstrapHandoff:
    """Carry the one Debug profile and terminal capability across composition."""

    def __init__(self, terminal_capability: _TerminalCapability) -> None:
        self._debug_profile = _DebugProfile.ENABLED
        self._terminal_capability = terminal_capability
        self._consumed = False

    def _consume(self) -> _TerminalCapability:
        if self._consumed:
            raise _BootstrapInvariantError("bootstrap handoff already consumed")
        if self._debug_profile is not _DebugProfile.ENABLED:
            raise _BootstrapInvariantError("bootstrap handoff has no Debug profile")
        self._consumed = True
        return self._terminal_capability


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="movix",
        description="Run the Movix multi-tab Project editor.",
    )
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("project", nargs="?")
    try:
        return parser.parse_args(list(argv))
    except SystemExit as error:
        raise _ArgumentParseExit(int(error.code)) from None


def _establish_debug_terminal() -> _TerminalCapability | None:
    if _streams_are_writable(sys.stdout, sys.stderr):
        return _TerminalCapability(sys.stdout, sys.stderr)
    if sys.platform != "win32":
        return None
    try:
        kernel32 = _kernel32()
    except Exception:
        return None
    existing_handles = _get_console_handles(kernel32)
    if existing_handles is not None:
        return _terminal_capability_for_handles(*existing_handles)
    return _attach_parent_terminal_and_rebind(kernel32)


def _attach_parent_terminal_and_rebind(
    kernel32: object | None = None,
) -> _TerminalCapability | None:
    if kernel32 is None:
        kernel32 = _kernel32()

    parent_chain = _discover_debug_parent_chain(kernel32, os.getpid())
    if parent_chain is None:
        return None
    terminal_pid, terminal_handle = _prepare_terminal_process(kernel32, parent_chain)
    if terminal_handle is None:
        return None

    attached = False
    try:
        try:
            attached = bool(kernel32.AttachConsole(terminal_pid))
        except Exception:
            attached = False
        if not attached:
            _observe_last_error(kernel32)
    finally:
        terminal_closed = _close_process_handle(kernel32, terminal_handle)

    if not attached or not terminal_closed:
        return None

    handles = _get_console_handles(kernel32)
    if handles is None:
        return None
    stdout_handle, stderr_handle = handles
    if not _set_std_handle(kernel32, _STD_OUTPUT_HANDLE, stdout_handle):
        return None
    if not _set_std_handle(kernel32, _STD_ERROR_HANDLE, stderr_handle):
        return None

    return _terminal_capability_for_handles(stdout_handle, stderr_handle)


def _discover_debug_parent_chain(
    kernel32: object,
    current_pid: object,
) -> tuple[int, int, int] | None:
    current_process_id = _process_id_value(current_pid)
    if current_process_id is None:
        return None

    try:
        snapshot = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
    except Exception:
        return None
    if not _handle_is_valid(snapshot):
        _observe_last_error(kernel32)
        return None

    parent_chain: tuple[int, int, int] | None = None
    try:
        current_entry = _find_process_entry(
            kernel32,
            snapshot,
            current_process_id,
            read_parent=True,
            read_basename=False,
        )
        if current_entry is not None:
            launcher_pid = _process_id_value(current_entry[0])
            if launcher_pid is not None and launcher_pid != current_process_id:
                launcher_entry = _find_process_entry(
                    kernel32,
                    snapshot,
                    launcher_pid,
                    read_parent=True,
                    read_basename=True,
                )
                if launcher_entry is not None:
                    terminal_pid = _process_id_value(launcher_entry[0])
                    launcher_basename = launcher_entry[1]
                    if (
                        terminal_pid is not None
                        and terminal_pid not in {current_process_id, launcher_pid}
                        and launcher_basename is not None
                        and launcher_basename.casefold() == "movix.exe"
                    ):
                        terminal_entry = _find_process_entry(
                            kernel32,
                            snapshot,
                            terminal_pid,
                            read_parent=False,
                            read_basename=False,
                        )
                        if terminal_entry is not None:
                            parent_chain = (
                                current_process_id,
                                launcher_pid,
                                terminal_pid,
                            )
    except _ProcessDiscoveryError:
        parent_chain = None
    finally:
        snapshot_closed = _close_process_handle(kernel32, snapshot)

    if not snapshot_closed:
        return None
    return parent_chain


def _find_process_entry(
    kernel32: object,
    snapshot: object,
    target_pid: int,
    *,
    read_parent: bool,
    read_basename: bool,
) -> tuple[int | None, str | None] | None:
    entry = _PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
    try:
        has_entry = bool(kernel32.Process32FirstW(snapshot, ctypes.byref(entry)))
    except Exception as error:
        raise _ProcessDiscoveryError from error
    if not has_entry:
        _observe_last_error(kernel32)
        return None

    while True:
        if int(entry.th32ProcessID) == target_pid:
            parent_pid = int(entry.th32ParentProcessID) if read_parent else None
            basename = _process_entry_basename(entry) if read_basename else None
            return parent_pid, basename
        try:
            has_entry = bool(kernel32.Process32NextW(snapshot, ctypes.byref(entry)))
        except Exception as error:
            raise _ProcessDiscoveryError from error
        if has_entry:
            continue
        if _observe_last_error(kernel32) != _ERROR_NO_MORE_FILES:
            raise _ProcessDiscoveryError("process snapshot enumeration failed")
        return None


def _process_entry_basename(entry: _PROCESSENTRY32W) -> str:
    return str(entry.szExeFile).split("\x00", 1)[0]


def _process_id_value(value: object) -> int | None:
    try:
        process_id = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not 0 < process_id <= 0xFFFFFFFF:
        return None
    return process_id


def _prepare_terminal_process(
    kernel32: object,
    parent_chain: tuple[int, int, int],
) -> tuple[int, object | None]:
    current_pid, launcher_pid, terminal_pid = parent_chain
    current_time = _read_process_creation_time_and_close(kernel32, current_pid)
    if current_time is None:
        return terminal_pid, None
    launcher_time = _read_process_creation_time_and_close(kernel32, launcher_pid)
    if launcher_time is None:
        return terminal_pid, None

    try:
        terminal_handle = kernel32.OpenProcess(
            _PROCESS_QUERY_LIMITED_INFORMATION,
            False,
            terminal_pid,
        )
    except Exception:
        return terminal_pid, None
    if not _handle_is_valid(terminal_handle):
        _observe_last_error(kernel32)
        return terminal_pid, None

    terminal_time = _get_process_creation_time(kernel32, terminal_handle)
    if terminal_time is None:
        _close_process_handle(kernel32, terminal_handle)
        return terminal_pid, None
    if not terminal_time <= launcher_time <= current_time:
        _close_process_handle(kernel32, terminal_handle)
        return terminal_pid, None
    return terminal_pid, terminal_handle


def _read_process_creation_time_and_close(
    kernel32: object,
    process_id: int,
) -> int | None:
    try:
        process_handle = kernel32.OpenProcess(
            _PROCESS_QUERY_LIMITED_INFORMATION,
            False,
            process_id,
        )
    except Exception:
        return None
    if not _handle_is_valid(process_handle):
        _observe_last_error(kernel32)
        return None

    creation_time = _get_process_creation_time(kernel32, process_handle)
    process_closed = _close_process_handle(kernel32, process_handle)
    if not process_closed:
        return None
    return creation_time


def _get_process_creation_time(kernel32: object, process_handle: object) -> int | None:
    creation_time = _FILETIME()
    exit_time = _FILETIME()
    kernel_time = _FILETIME()
    user_time = _FILETIME()
    try:
        succeeded = bool(
            kernel32.GetProcessTimes(
                process_handle,
                ctypes.byref(creation_time),
                ctypes.byref(exit_time),
                ctypes.byref(kernel_time),
                ctypes.byref(user_time),
            )
        )
    except Exception:
        succeeded = False
    if not succeeded:
        _observe_last_error(kernel32)
        return None
    return (int(creation_time.dwHighDateTime) << 32) | int(
        creation_time.dwLowDateTime
    )


def _close_process_handle(kernel32: object, process_handle: object) -> bool:
    try:
        closed = bool(kernel32.CloseHandle(process_handle))
    except Exception:
        closed = False
    if not closed:
        _observe_last_error(kernel32)
    return closed


def _get_console_handles(kernel32: object) -> tuple[object, object] | None:
    try:
        stdout_handle = kernel32.GetStdHandle(_STD_OUTPUT_HANDLE)
        stderr_handle = kernel32.GetStdHandle(_STD_ERROR_HANDLE)
    except Exception:
        return None
    stdout_available = _console_mode_is_available(kernel32, stdout_handle)
    stderr_available = _console_mode_is_available(kernel32, stderr_handle)
    if not stdout_available or not stderr_available:
        return None
    return stdout_handle, stderr_handle


def _terminal_capability_for_handles(
    stdout_handle: object,
    stderr_handle: object,
) -> _TerminalCapability | None:
    try:
        rebound_streams = _rebind_console_streams(stdout_handle, stderr_handle)
    except Exception:
        return None
    if rebound_streams is None:
        return None
    stdout, stderr = rebound_streams
    return _TerminalCapability(stdout, stderr)


def _kernel32() -> object:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetStdHandle.argtypes = [_DWORD]
    kernel32.GetStdHandle.restype = _HANDLE
    kernel32.GetConsoleMode.argtypes = [_HANDLE, _LPDWORD]
    kernel32.GetConsoleMode.restype = _BOOL
    kernel32.AttachConsole.argtypes = [_DWORD]
    kernel32.AttachConsole.restype = _BOOL
    kernel32.SetStdHandle.argtypes = [_DWORD, _HANDLE]
    kernel32.SetStdHandle.restype = _BOOL
    kernel32.GetLastError.argtypes = []
    kernel32.GetLastError.restype = _DWORD
    kernel32.CreateToolhelp32Snapshot.argtypes = [_DWORD, _DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = _HANDLE
    kernel32.Process32FirstW.argtypes = [_HANDLE, _LPPROCESSENTRY32W]
    kernel32.Process32FirstW.restype = _BOOL
    kernel32.Process32NextW.argtypes = [_HANDLE, _LPPROCESSENTRY32W]
    kernel32.Process32NextW.restype = _BOOL
    kernel32.OpenProcess.argtypes = [_DWORD, _BOOL, _DWORD]
    kernel32.OpenProcess.restype = _HANDLE
    kernel32.GetProcessTimes.argtypes = [
        _HANDLE,
        _LPFILETIME,
        _LPFILETIME,
        _LPFILETIME,
        _LPFILETIME,
    ]
    kernel32.GetProcessTimes.restype = _BOOL
    kernel32.CloseHandle.argtypes = [_HANDLE]
    kernel32.CloseHandle.restype = _BOOL
    return kernel32


def _console_mode_is_available(kernel32: object, handle: object) -> bool:
    if not _handle_is_valid(handle):
        _observe_last_error(kernel32)
        return False
    mode = _DWORD()
    try:
        available = bool(kernel32.GetConsoleMode(handle, ctypes.byref(mode)))
    except Exception:
        available = False
    if not available:
        _observe_last_error(kernel32)
        return False
    return True


def _observe_last_error(kernel32: object) -> int:
    try:
        return int(kernel32.GetLastError())
    except Exception:
        return 0


def _handle_is_valid(handle: object) -> bool:
    value = getattr(handle, "value", handle)
    return value not in (None, 0, _INVALID_HANDLE_VALUE)


def _set_std_handle(kernel32: object, handle_kind: int, handle: object) -> bool:
    try:
        succeeded = bool(kernel32.SetStdHandle(handle_kind, handle))
    except Exception:
        succeeded = False
    if not succeeded:
        _observe_last_error(kernel32)
    return succeeded


def _rebind_console_streams(
    stdout_handle: object,
    stderr_handle: object,
) -> tuple[object, object] | None:
    stdout_handle_value = _handle_value(stdout_handle)
    stderr_handle_value = _handle_value(stderr_handle)
    stdout = _open_console_text_stream(stdout_handle_value)
    if stdout_handle_value == stderr_handle_value:
        # open_osfhandle transfers ownership, so one HANDLE must have one stream.
        stderr = stdout
    else:
        try:
            stderr = _open_console_text_stream(stderr_handle_value)
        except (OSError, ValueError):
            _close_streams(stdout)
            raise
    if not _streams_are_writable(stdout, stderr):
        _close_streams(stdout, stderr)
        return None
    sys.stdout = stdout
    sys.stderr = stderr
    return stdout, stderr


def _open_console_text_stream(handle: object) -> object:
    import msvcrt

    file_descriptor = msvcrt.open_osfhandle(_handle_value(handle), os.O_WRONLY)
    binary_stream = os.fdopen(file_descriptor, "wb", closefd=True)
    return io.TextIOWrapper(
        binary_stream,
        encoding="utf-8",
        errors="strict",
        line_buffering=True,
    )


def _handle_value(handle: object) -> int:
    value = getattr(handle, "value", handle)
    if type(value) is not int:
        raise ValueError("console handle is not an integer")
    return value


def _close_streams(*streams: object) -> None:
    closed_ids: set[int] = set()
    for stream in streams:
        if id(stream) in closed_ids:
            continue
        closed_ids.add(id(stream))
        try:
            stream.close()
        except Exception:
            pass


def _streams_are_writable(stdout: object, stderr: object) -> bool:
    return _stream_is_writable(stdout) and _stream_is_writable(stderr)


def _stream_is_writable(stream: object) -> bool:
    try:
        return not bool(stream.closed) and bool(stream.writable())
    except Exception:
        return False


def _write_projection(stream: object, projection: bytes) -> None:
    buffer = getattr(stream, "buffer", None)
    if buffer is not None:
        _require_complete_write(buffer.write(projection), len(projection))
        buffer.flush()
        return
    text_projection = projection.decode("ascii")
    _require_complete_write(stream.write(text_projection), len(text_projection))
    stream.flush()


def _require_complete_write(result: object, expected_length: int) -> None:
    if type(result) is not int or result != expected_length:
        raise OSError("terminal projection write was incomplete")


def _is_lifecycle_projection(projection: bytes) -> bool:
    if not projection.endswith(b"\n") or b"\r" in projection:
        return False
    line = projection[:-1]
    if b"\n" in line or any(byte < 32 or byte > 126 for byte in line):
        return False
    fields = line.split(b" ")
    if len(fields) != 5:
        return False
    if not fields[0].startswith(b"run=") or not fields[1].startswith(b"ordinal="):
        return False
    if not fields[2].startswith(b"time=") or fields[3] != b"source=application":
        return False
    return fields[4] in {b"event=runtime_started", b"event=runtime_stopped"}


def _is_fatal_projection(projection: bytes) -> bool:
    if not projection.endswith(b"\n") or b"\r" in projection:
        return False
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 13:
        return False
    if not lines[0].startswith(b"fatal run="):
        return False
    return all(
        line and all(32 <= byte <= 126 for byte in line)
        for line in lines
    ) and all(line.startswith(b"fatal-frame ") for line in lines[1:])


def _remove_debug_options(arguments: Sequence[str]) -> list[str]:
    forwarded: list[str] = []
    options_ended = False
    for argument in arguments:
        if argument == "--" and not options_ended:
            options_ended = True
            forwarded.append(argument)
        elif argument == "--debug" and not options_ended:
            continue
        else:
            forwarded.append(argument)
    return forwarded


def _delegate_to_qt(
    argv: Sequence[str],
    bootstrap_handoff: _BootstrapHandoff | None,
) -> int:
    application = importlib.import_module("movix.ui.qt.application")
    return application.main(argv, _bootstrap_handoff=bootstrap_handoff)


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the sole launcher argv and delegate once to Qt composition."""

    arguments = sys.argv[1:] if argv is None else list(argv)
    try:
        parsed = _parse_args(arguments)
    except _ArgumentParseExit as error:
        return error.code

    if not parsed.debug:
        return _delegate_to_qt(arguments, None)

    terminal_capability = _establish_debug_terminal()
    if terminal_capability is None:
        return 1
    forwarded_argv = _remove_debug_options(arguments)
    return _delegate_to_qt(forwarded_argv, _BootstrapHandoff(terminal_capability))


if __name__ == "__main__":
    raise SystemExit(main())
