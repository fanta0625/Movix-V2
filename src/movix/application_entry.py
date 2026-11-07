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

from movix import __version__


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

    def _write_debug_projection(self, projection: bytes) -> None:
        if not self._runtime_bound:
            raise _BootstrapInvariantError("terminal capability is not runtime bound")
        if not _is_debug_projection(projection):
            raise _BootstrapInvariantError("terminal capability received an invalid debug projection")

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
    if not 1 <= len(lines) <= 38:
        return False
    if not lines[0].startswith(b"fatal run="):
        return False
    return all(
        line and all(32 <= byte <= 126 for byte in line)
        for line in lines
    ) and all(
        line.startswith((b"fatal-chain ", b"fatal-frame ", b"truncated="))
        for line in lines[1:]
    )


def _is_media_import_projection(projection: bytes) -> bool:
    """Accept only the closed, runtime-filtered Media Import Review family."""

    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return False
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40 or any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return False
    header = lines[0].split(b" ")
    if not header or header[0] != b"media-import":
        return False
    fields: dict[bytes, bytes] = {}
    order: list[bytes] = []
    for field in header[1:]:
        key, separator, value = field.partition(b"=")
        if not key or not separator or not value or key in fields:
            return False
        fields[key] = value
        order.append(key)
    if (
        set(fields) != _MEDIA_IMPORT_REQUIRED_FIELDS
        or tuple(order) != _MEDIA_IMPORT_HEADER_ORDER
    ):
        return False
    if (
        fields[b"source"] != b"media_import"
        or fields[b"category"] != b"media_import_review"
        or fields[b"origin"]
        not in {b"media_import_review_dialog", b"workspace_media_import"}
        or fields[b"late_discarded"] not in {b"true", b"false"}
    ):
        return False
    if not _is_positive_decimal(fields[b"ordinal"]):
        return False
    if not _is_entry_identity(fields[b"run"], allow_sentinel=False):
        return False
    if not _is_entry_identity(fields[b"time"], allow_sentinel=False):
        return False
    for key in (b"review", b"item"):
        if not _is_entry_identity(fields[key], allow_sentinel=False):
            return False
    if not _is_entry_identity(fields[b"asset"], allow_sentinel=True):
        return False
    if fields[b"stream"] != b"-" and not _is_nonnegative_decimal(
        fields[b"stream"]
    ):
        return False
    row = _MEDIA_IMPORT_ROWS.get(fields[b"code"])
    if row is None or row != (
        fields[b"phase"],
        fields[b"reason"],
        fields[b"lifecycle"],
    ):
        return False
    return _is_media_import_body(lines[1:])


def _is_media_import_body(lines: list[bytes]) -> bool:
    """Accept only the ordered Debug body of the media import family."""

    stage = 0
    chain_index = 0
    frame_index = 0
    seen_truncation: set[bytes] = set()
    for line in lines:
        if line.startswith(b"truncated="):
            reason = line.partition(b"=")[2]
            if not reason or reason in seen_truncation:
                return False
            seen_truncation.add(reason)
            stage = 3
            continue
        if line.startswith(b"media-import-source "):
            if stage != 0:
                return False
            if not line[len(b"media-import-source ") :].startswith(b"file="):
                return False
            if not line.partition(b"file=")[2]:
                return False
            stage = 1
            continue
        if line.startswith(b"media-import-chain "):
            if stage == 3 or chain_index >= 12:
                return False
            rest = line[len(b"media-import-chain ") :]
            index, separator, rest = rest.partition(b" relation=")
            if separator != b" relation=" or not index.startswith(b"index="):
                return False
            if not _is_positive_decimal(index[len(b"index=") :]):
                return False
            relation, separator, rest = rest.partition(b" exception=")
            if separator != b" exception=" or relation not in {
                b"root",
                b"cause",
                b"context",
            }:
                return False
            exception, separator, message = rest.partition(b" message=")
            if separator != b" message=" or not exception or not message:
                return False
            if chain_index == 0 and relation != b"root":
                return False
            chain_index += 1
            if int(index[len(b"index=") :]) != chain_index:
                return False
            stage = 2
            continue
        if line.startswith(b"media-import-frame "):
            if stage == 3 or frame_index >= 12:
                return False
            rest = line[len(b"media-import-frame ") :]
            index, separator, rest = rest.partition(b" file=")
            if separator != b" file=" or not index.startswith(b"index="):
                return False
            if not _is_positive_decimal(index[len(b"index=") :]):
                return False
            filename, separator, rest = rest.rpartition(b" function=")
            if separator != b" function=" or not filename:
                return False
            function, separator, line_number = rest.rpartition(b" line=")
            if (
                separator != b" line="
                or not function
                or not line_number.isdigit()
            ):
                return False
            frame_index += 1
            if int(index[len(b"index=") :]) != frame_index:
                return False
            stage = 2
            continue
        return False
    return True


def _is_media_drop_at(value: bytes) -> bool:
    if value == b"-":
        return True
    left, separator, right = value.partition(b"/")
    if separator != b"/":
        return False
    return (
        _is_nonnegative_decimal(left)
        and _is_positive_decimal(right)
    )


def _is_media_drop_window(value: bytes) -> bool:
    if value == b"-":
        return True
    left, separator, right = value.partition(b"x")
    if separator != b"x":
        return False
    return _is_nonnegative_decimal(left) and _is_nonnegative_decimal(right)


def _is_media_drop_projection(projection: bytes) -> bool:
    """Accept only the closed, runtime-filtered Media drop lifecycle family."""

    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return False
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40 or any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return False
    header = lines[0].split(b" ")
    if not header or header[0] != b"media-drop":
        return False
    fields: dict[bytes, bytes] = {}
    order: list[bytes] = []
    for field in header[1:]:
        key, separator, value = field.partition(b"=")
        if not key or not separator or not value or key in fields:
            return False
        fields[key] = value
        order.append(key)
    if (
        set(fields) != _MEDIA_DROP_REQUIRED_FIELDS
        or tuple(order) != _MEDIA_DROP_HEADER_ORDER
    ):
        return False
    if (
        fields[b"source"] != b"media_drop"
        or fields[b"category"] != b"media_drop_lifecycle"
        or fields[b"origin"] != b"timeline_media_drop"
        or fields[b"late_discarded"] not in {b"true", b"false"}
    ):
        return False
    if not _is_positive_decimal(fields[b"ordinal"]):
        return False
    if not _is_entry_identity(fields[b"run"], allow_sentinel=False):
        return False
    if not _is_entry_identity(fields[b"time"], allow_sentinel=False):
        return False
    if not _is_entry_identity(fields[b"gesture"], allow_sentinel=False):
        return False
    for key in (b"asset", b"track"):
        if not _is_entry_identity(fields[key], allow_sentinel=True):
            return False
    row = _MEDIA_DROP_ROWS.get(fields[b"code"])
    if row is None or row != (fields[b"phase"], fields[b"lifecycle"]):
        return False
    if fields[b"reason"] not in _MEDIA_DROP_REASONS_BY_CODE[fields[b"code"]]:
        return False
    if not _is_media_drop_at(fields[b"at"]):
        return False
    if not _is_media_drop_window(fields[b"window"]):
        return False
    if fields[b"scale"] != b"-" and not _is_positive_decimal(fields[b"scale"]):
        return False
    discarded = fields[b"late_discarded"] == b"true"
    if discarded != (fields[b"code"] == b"media_drop_admission_late"):
        return False
    for line in lines[1:]:
        if not line.startswith(b"truncated=") or not line.partition(b"=")[2]:
            return False
    return True


def _is_media_projection(projection: bytes) -> bool:
    if not projection.endswith(b"\n") or b"\r" in projection:
        return False
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40:
        return False
    if any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return False

    header_fields = lines[0].split(b" ")
    required_fields = {
        b"run",
        b"ordinal",
        b"time",
        b"source",
        b"category",
        b"phase",
        b"lifecycle",
        b"late_discarded",
        b"origin",
        b"work",
        b"subscription",
        b"batch",
        b"revision",
        b"evidence",
        b"tab",
        b"session",
        b"runtime",
        b"runtime_generation",
        b"project",
        b"project_revision",
        b"source_context",
        b"source_context_revision",
        b"exception",
    }
    if not header_fields or header_fields[0] != b"media":
        return False
    parsed_fields = {}
    for field in header_fields[1:]:
        key, separator, value = field.partition(b"=")
        if not separator or not value or key in parsed_fields:
            return False
        parsed_fields[key] = value
    if set(parsed_fields) != required_fields:
        return False
    if parsed_fields[b"source"] != b"media":
        return False
    if parsed_fields[b"category"] not in {
        b"media_worker_execution_failure",
        b"media_delivery_construction_failure",
        b"media_continuation_dispatch_failure",
        b"media_batch_continuation_dispatch_failure",
    }:
        return False
    expected_phases = {
        b"media_worker_execution_failure": b"worker_execution",
        b"media_delivery_construction_failure": b"delivery_construction",
        b"media_continuation_dispatch_failure": b"continuation_dispatch",
        b"media_batch_continuation_dispatch_failure": b"batch_continuation_dispatch",
    }
    if parsed_fields[b"phase"] != expected_phases[parsed_fields[b"category"]]:
        return False
    if parsed_fields[b"lifecycle"] not in {
        b"pending",
        b"ready",
        b"failed",
        b"cancelled",
        b"stale",
        b"closed",
    }:
        return False
    if parsed_fields[b"late_discarded"] not in {b"true", b"false"}:
        return False
    if parsed_fields[b"origin"] != b"media_observation_owner":
        return False
    for line in lines[1:]:
        if line.startswith(b"truncated="):
            if not line.partition(b"=")[2]:
                return False
            continue
        if line.startswith(b"media-chain "):
            chain_fields = line.split(b" ")
            if len(chain_fields) != 4:
                return False
            if chain_fields[1].partition(b"=")[0] != b"index":
                return False
            if not chain_fields[1].partition(b"=")[2].isdigit():
                return False
            if chain_fields[2] not in {
                b"relation=root",
                b"relation=cause",
                b"relation=context",
            }:
                return False
            if (
                chain_fields[3].partition(b"=")[0] != b"exception"
                or not chain_fields[3].partition(b"=")[2]
            ):
                return False
            continue
        if line.startswith(b"media-frame "):
            rest = line[len(b"media-frame ") :]
            index, separator, rest = rest.partition(b" file=")
            if separator != b" file=" or not index.startswith(b"index="):
                return False
            if not index.partition(b"=")[2].isdigit():
                return False
            filename, separator, rest = rest.partition(b" function=")
            if separator != b" function=" or not filename:
                return False
            function, separator, line_number = rest.partition(b" line=")
            if separator != b" line=" or not function or not line_number.isdigit():
                return False
            continue
        return False
    return True


def _is_workspace_projection(projection: bytes) -> bool:
    parsed = _parse_workspace_projection_header(projection)
    if parsed is None:
        return False
    _lines, fields = parsed
    category = fields.get(b"category")
    if category == b"workspace_operation_failure":
        return _is_workspace_operation_projection(projection)
    if category == b"workspace_caught_exception":
        return _is_workspace_caught_exception_projection(projection)
    return _is_workspace_projection_degraded(projection)


def _is_workspace_projection_degraded(projection: bytes) -> bool:
    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return False
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40:
        return False
    if any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return False

    header_fields = lines[0].split(b" ")
    required_fields = {
        b"run",
        b"ordinal",
        b"time",
        b"source",
        b"category",
        b"code",
        b"phase",
        b"lifecycle",
        b"origin",
        b"operation",
        b"workspace",
        b"workspace_revision",
        b"command",
        b"tab",
        b"session",
        b"runtime",
        b"runtime_generation",
        b"project",
        b"project_revision",
        b"command_revision",
        b"exception",
    }
    if not header_fields or header_fields[0] != b"workspace":
        return False
    parsed_fields = {}
    for field in header_fields[1:]:
        key, separator, value = field.partition(b"=")
        if not separator or not value or key in parsed_fields:
            return False
        parsed_fields[key] = value
    if set(parsed_fields) != required_fields:
        return False
    fixed_fields = {
        b"source": b"workspace",
        b"category": b"workspace_projection_degraded",
        b"code": b"program_settings_projection_refresh_failed",
        b"phase": b"program_settings_projection_refresh",
        b"lifecycle": b"committed",
        b"origin": b"workspace_command_router",
        b"command": b"edit.apply_program_settings",
    }
    if any(parsed_fields[key] != value for key, value in fixed_fields.items()):
        return False
    if (
        not parsed_fields[b"ordinal"].isdigit()
        or int(parsed_fields[b"ordinal"]) < 1
    ):
        return False
    for field in (
        b"workspace_revision",
        b"runtime_generation",
        b"project_revision",
        b"command_revision",
    ):
        if not parsed_fields[field].isdigit():
            return False

    allowed_truncations = {
        b"exception_type",
        b"exception_chain",
        b"exception_chain_cycle",
        b"traceback_frames",
        b"traceback_filename",
        b"traceback_function",
        b"operation_id",
        b"workspace_id",
        b"tab_id",
        b"session_id",
        b"runtime_id",
        b"project_id",
        b"profile_bytes",
    }
    chain_count = 0
    first_exception = None
    frame_count = 0
    section = "chain"
    truncations = set()
    for line in lines[1:]:
        if line.startswith(b"workspace-chain "):
            if section != "chain" or chain_count == 12:
                return False
            fields = line.split(b" ")
            if len(fields) != 4:
                return False
            index_key, separator, index_value = fields[1].partition(b"=")
            relation_key, relation_separator, relation = fields[2].partition(b"=")
            exception_key, exception_separator, exception = fields[3].partition(b"=")
            if (
                index_key != b"index"
                or not separator
                or not index_value.isdigit()
                or int(index_value) != chain_count + 1
                or relation_key != b"relation"
                or not relation_separator
                or exception_key != b"exception"
                or not exception_separator
                or not exception
            ):
                return False
            if chain_count == 0:
                if relation != b"root":
                    return False
                first_exception = exception
            elif relation not in {b"cause", b"context"}:
                return False
            chain_count += 1
            continue

        if line.startswith(b"workspace-frame "):
            if chain_count == 0 or section == "truncation" or frame_count == 12:
                return False
            section = "frame"
            rest = line[len(b"workspace-frame ") :]
            index, separator, rest = rest.partition(b" file=")
            if separator != b" file=" or not index.startswith(b"index="):
                return False
            index_value = index.partition(b"=")[2]
            if not index_value.isdigit() or int(index_value) != frame_count + 1:
                return False
            filename, separator, rest = rest.partition(b" function=")
            if separator != b" function=" or not filename:
                return False
            function, separator, line_number = rest.partition(b" line=")
            if separator != b" line=" or not function or not line_number.isdigit():
                return False
            frame_count += 1
            continue

        if line.startswith(b"truncated="):
            if chain_count == 0:
                return False
            section = "truncation"
            reason = line.partition(b"=")[2]
            if (
                reason not in allowed_truncations
                or reason in truncations
                or line != b"truncated=" + reason
            ):
                return False
            truncations.add(reason)
            continue
        return False

    return (
        1 <= chain_count <= 12
        and 0 <= frame_count <= 12
        and first_exception == parsed_fields[b"exception"]
    )


def _parse_workspace_projection_header(
    projection: bytes,
) -> tuple[list[bytes], dict[bytes, bytes]] | None:
    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return None
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40 or any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return None
    header = lines[0].split(b" ")
    if not header or header[0] != b"workspace":
        return None
    fields: dict[bytes, bytes] = {}
    for field in header[1:]:
        key, separator, value = field.partition(b"=")
        if not key or not separator or not value or key in fields:
            return None
        fields[key] = value
    return lines, fields


_PREVIEW_TYPED_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"tab",
    b"session",
    b"runtime",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"source_context",
    b"source_context_revision",
    b"request",
    b"request_revision",
    b"batch",
    b"batch_revision",
    b"subscription",
}
_PREVIEW_CAUGHT_REQUIRED_FIELDS = _PREVIEW_TYPED_REQUIRED_FIELDS | {b"exception"}
_PREVIEW_TYPED_HEADER_ORDER = (
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"tab",
    b"session",
    b"runtime",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"source_context",
    b"source_context_revision",
    b"request",
    b"request_revision",
    b"batch",
    b"batch_revision",
    b"subscription",
)
_PREVIEW_CAUGHT_HEADER_ORDER = _PREVIEW_TYPED_HEADER_ORDER + (b"exception",)
_PREVIEW_PLAN_CODES = {
    b"invalid_project_type",
    b"core_graph_invalid",
    b"project_snapshot_mismatch",
    b"project_id_mismatch",
    b"sequence_id_mismatch",
    b"graph_id_mismatch",
    b"negative_time",
    b"range_empty",
    b"range_reversed",
    b"range_starts_at_or_after_eos",
    b"range_crosses_eos",
    b"audio_only_program",
    b"independent_audio_clip",
    b"unrecognized_core_object",
    b"unrecognized_core_enum",
    b"required_semantic_fact_missing",
}
_PREVIEW_DELIVERY_CODES = {
    b"unsupported_locator",
    b"target_not_addressable_on_host",
    b"invalid_location",
    b"media_file_missing",
    b"media_access_denied",
    b"media_not_file",
    b"media_open_failed",
    b"media_probe_failed",
    b"media_dependency_missing",
    b"observation_changed",
    b"cadence_evidence_incomplete",
    b"worker_failed",
}
_PREVIEW_PREFLIGHT_CODES = {
    b"media_missing",
    b"media_validation_pending",
    b"media_validation_failed",
    b"media_offline",
    b"media_changed",
    b"media_observation_unknown",
    b"media_observation_failed",
    b"media_decode_failed",
    b"media_decode_unknown",
    b"binding_missing",
    b"binding_index_mismatch",
    b"binding_kind_mismatch",
    b"binding_format_id_mismatch",
    b"source_presentation_timing_missing",
    b"source_declaration_fact_missing",
    b"source_declaration_mismatch",
    b"video_coded_raster_missing",
    b"video_pixel_aspect_ratio_missing",
    b"media_audio_layout_unsupported",
    b"media_audio_layout_unknown",
    b"capability_unsupported",
    b"capability_unknown",
    b"consumer_kind_mismatch",
    b"correlation_component_mismatch",
    b"foreign_origin_component",
    b"component_revision_mismatch",
    b"missing_asset_evidence",
    b"duplicate_asset_evidence",
    b"unexpected_asset_evidence",
    b"contradictory_asset_evidence",
    b"missing_stream_evidence",
    b"duplicate_stream_evidence",
    b"unexpected_stream_evidence",
    b"contradictory_stream_evidence",
    b"missing_capability_evidence",
    b"duplicate_capability_evidence",
    b"unexpected_capability_evidence",
    b"contradictory_capability_evidence",
    b"color_confirmation_required",
    b"color_conflict",
    b"color_unsupported",
    b"color_unknown",
    b"color_stale",
    b"color_binding_mismatch",
    b"lut_missing",
    b"lut_size_mismatch",
}
_PREVIEW_PHASE_CODES = {
    b"plan": _PREVIEW_PLAN_CODES,
    b"subscribe": set(),
    b"delivery": _PREVIEW_DELIVERY_CODES,
    b"preflight": _PREVIEW_PREFLIGHT_CODES,
}
_PREVIEW_CAUGHT_ROWS = {
    b"preview_plan_exception": (b"plan", b"failed"),
    b"preview_subscribe_exception": (b"subscribe", b"failed"),
    b"preview_delivery_exception": (b"delivery", b"failed"),
    b"preview_preflight_exception": (b"preflight", b"failed"),
}
_PREVIEW_TRUNCATIONS = {
    b"exception_type",
    b"exception_chain",
    b"exception_chain_cycle",
    b"traceback_frames",
    b"traceback_filename",
    b"traceback_function",
    b"tab_id",
    b"session_id",
    b"runtime_id",
    b"project_id",
    b"source_context_id",
    b"request_id",
    b"batch_id",
    b"subscription_id",
    b"profile_bytes",
}

_EXPORT_TYPED_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"tab",
    b"session",
    b"runtime",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"source_context",
    b"source_context_revision",
    b"request",
    b"request_revision",
    b"batch",
    b"batch_revision",
    b"subscription",
    b"job",
}
_EXPORT_CAUGHT_REQUIRED_FIELDS = _EXPORT_TYPED_REQUIRED_FIELDS | {b"exception"}
_EXPORT_TYPED_HEADER_ORDER = (
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"tab",
    b"session",
    b"runtime",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"source_context",
    b"source_context_revision",
    b"request",
    b"request_revision",
    b"batch",
    b"batch_revision",
    b"subscription",
    b"job",
)
_EXPORT_CAUGHT_HEADER_ORDER = _EXPORT_TYPED_HEADER_ORDER + (b"exception",)
_EXPORT_PLAN_CODES = _PREVIEW_PLAN_CODES | {
    b"export_invalid_project",
    b"export_no_video_program",
    b"export_unsupported_item",
    b"export_frame_rate_unsupported",
    b"export_preset_unsupported",
    b"export_frame_index_out_of_range",
    b"export_segment_index_out_of_range",
    b"export_audio_frame_out_of_range",
}
_EXPORT_DELIVERY_CODES = _PREVIEW_DELIVERY_CODES
_EXPORT_PREFLIGHT_CODES = _PREVIEW_PREFLIGHT_CODES
_EXPORT_PHASE_CODES = {
    b"plan": _EXPORT_PLAN_CODES,
    b"subscribe": set(),
    b"delivery": _EXPORT_DELIVERY_CODES,
    b"preflight": _EXPORT_PREFLIGHT_CODES,
}
_EXPORT_CAUGHT_ROWS = {
    b"export_plan_exception": (b"plan", b"failed"),
    b"export_subscribe_exception": (b"subscribe", b"failed"),
    b"export_delivery_exception": (b"delivery", b"failed"),
    b"export_preflight_exception": (b"preflight", b"failed"),
}
_EXPORT_TRUNCATIONS = _PREVIEW_TRUNCATIONS | {b"job_id"}

_EXPORT_BACKEND_TYPED_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"tab",
    b"session",
    b"runtime",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"source_context",
    b"source_context_revision",
    b"request",
    b"request_revision",
    b"job",
    b"lease",
}
_EXPORT_BACKEND_CAUGHT_REQUIRED_FIELDS = (
    _EXPORT_BACKEND_TYPED_REQUIRED_FIELDS | {b"exception"}
)
_EXPORT_BACKEND_TYPED_HEADER_ORDER = (
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"tab",
    b"session",
    b"runtime",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"source_context",
    b"source_context_revision",
    b"request",
    b"request_revision",
    b"job",
    b"lease",
)
_EXPORT_BACKEND_CAUGHT_HEADER_ORDER = (
    _EXPORT_BACKEND_TYPED_HEADER_ORDER + (b"exception",)
)
_EXPORT_BACKEND_TYPED_CODES = {
    b"export_profile_not_found",
    b"export_provider_unavailable",
    b"export_provider_unsupported_plan",
    b"export_invalid_color_contract",
    b"export_source_color_unsupported",
    b"media_binding_missing",
    b"media_binding_index_missing",
    b"media_binding_kind_mismatch",
    b"media_binding_id_mismatch",
    b"media_offline",
    b"relative_media_uri_without_project",
    b"media_revision_unverifiable",
    b"media_changed_during_export",
    b"export_decoder_failed",
    b"export_resample_failed",
    b"export_encoder_unavailable",
    b"export_muxer_unavailable",
    b"export_filter_unavailable",
    b"export_encoder_open_failed",
    b"export_option_rejected",
    b"export_timestamp_violation",
    b"export_source_eof_early",
    b"export_source_attribute_changed",
    b"export_frame_count_mismatch",
    b"export_encode_failed",
    b"export_muxer_write_failed",
    b"export_output_validation_failed",
    b"export_target_exists",
    b"export_target_invalid",
    b"export_disk_full",
    b"export_permission_denied",
    b"export_atomic_publish_unsupported",
    b"export_backend_unexpected",
}
_EXPORT_BACKEND_PHASES = {
    b"resolve",
    b"preflight",
    b"render",
    b"flush",
    b"verify",
    b"publish",
}
_EXPORT_BACKEND_CAUGHT_CODE = b"export_backend_exception"
_EXPORT_BACKEND_TRUNCATIONS = {
    b"exception_type",
    b"exception_chain",
    b"exception_chain_cycle",
    b"traceback_frames",
    b"traceback_filename",
    b"traceback_function",
    b"tab_id",
    b"session_id",
    b"runtime_id",
    b"project_id",
    b"source_context_id",
    b"request_id",
    b"job_id",
    b"lease_id",
    b"profile_bytes",
}

_QT_THEME_TYPED_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"sink",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
}
_QT_THEME_CAUGHT_REQUIRED_FIELDS = _QT_THEME_TYPED_REQUIRED_FIELDS | {b"exception"}
_QT_THEME_TYPED_HEADER_ORDER = (
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"sink",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
)
_QT_THEME_CAUGHT_HEADER_ORDER = _QT_THEME_TYPED_HEADER_ORDER + (b"exception",)
_QT_THEME_SINKS = {
    b"application",
    b"timeline_quick_adapter",
    b"reference_preview_panel",
    b"private_sink",
}
_QT_THEME_ROWS = {
    b"qt_theme_application_capture_failed": (b"application", b"capture"),
    b"qt_theme_application_apply_failed": (b"application", b"apply"),
    b"qt_theme_application_restore_failed": (b"application", b"restore"),
    b"qt_theme_sink_capture_failed": (b"sink", b"capture"),
    b"qt_theme_sink_apply_failed": (b"sink", b"apply"),
    b"qt_theme_sink_restore_failed": (b"sink", b"restore"),
}
_QT_THEME_PHASES = {b"capture", b"apply", b"restore"}
_QT_THEME_TRUNCATIONS = {
    b"exception_type",
    b"exception_chain",
    b"exception_chain_cycle",
    b"traceback_frames",
    b"traceback_filename",
    b"traceback_function",
    b"sink_id",
    b"profile_bytes",
}
_TIMELINE_RENDERER_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"embedding",
    b"backend",
    b"device_state",
    b"generation",
    b"lifecycle",
    b"failure_code",
}
_TIMELINE_RENDERER_HEADER_ORDER = (
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"embedding",
    b"backend",
    b"device_state",
    b"generation",
    b"lifecycle",
    b"failure_code",
)
_TIMELINE_RENDERER_BACKENDS = {
    b"opengl",
    b"openvg",
    b"direct3d11",
    b"direct3d12",
    b"vulkan",
    b"metal",
    b"software",
    b"null",
    b"unavailable",
}
_TIMELINE_RENDERER_DEVICE_STATES = {
    b"present",
    b"null",
    b"unavailable",
}
_TIMELINE_RENDERER_LIFECYCLES = {
    b"initialization",
    b"scenegraph",
    b"after_synchronizing",
    b"after_frame_end",
    b"typed_failure",
    b"release",
}
_TIMELINE_RENDERER_FAILURE_CODES = {
    b"qml_load",
    b"rhi",
    b"scenegraph",
    b"frame_lifecycle",
    b"projection_apply",
}

_MEDIA_IMPORT_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"origin",
    b"review",
    b"item",
    b"asset",
    b"code",
    b"reason",
    b"stream",
}
_MEDIA_IMPORT_HEADER_ORDER = (
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"origin",
    b"review",
    b"item",
    b"asset",
    b"code",
    b"reason",
    b"stream",
)
# Closed code -> (phase, reason, lifecycle) matrix.  The Application Entry only
# proves the runtime-filtered bytes; it never inspects a UI or media object.
_MEDIA_IMPORT_ROWS = {
    b"selected_path_is_not_file": (b"stat", b"file_not_regular", b"failed"),
    b"media_file_missing": (b"stat", b"file_missing", b"failed"),
    b"media_not_file": (b"stat", b"file_not_regular", b"failed"),
    b"media_access_denied": (b"stat", b"access_denied", b"failed"),
    b"media_file_unavailable": (b"stat", b"file_unavailable", b"failed"),
    b"media_dependency_missing": (b"probe", b"dependency_missing", b"failed"),
    b"media_open_failed": (b"probe", b"container_open_failed", b"failed"),
    b"media_has_no_supported_streams": (
        b"probe",
        b"no_supported_streams",
        b"failed",
    ),
    b"media_timing_unavailable": (b"probe", b"timing_unavailable", b"failed"),
    b"unsupported_display_transform": (
        b"probe",
        b"display_transform_unsupported",
        b"failed",
    ),
    b"media_decode_failed": (b"probe", b"decode_failed", b"failed"),
    b"media_probe_failed": (b"probe", b"probe_failed", b"failed"),
    b"media_probe_succeeded": (b"probe", b"probe_succeeded", b"ready"),
    b"media_probe_cancelled": (b"probe", b"probe_cancelled", b"cancelled"),
    b"media_baseline_failed": (b"baseline", b"baseline_failed", b"failed"),
    b"file_changed_while_checking": (
        b"baseline",
        b"source_changed_during_probe",
        b"stale",
    ),
    b"file_changed_since_review": (
        b"classify",
        b"source_changed_after_review",
        b"stale",
    ),
    b"media_duplicate_match": (b"classify", b"duplicate_match", b"ready"),
    b"media_duplicate_unverified": (
        b"classify",
        b"duplicate_unverified",
        b"failed",
    ),
    b"media_duplicate_changed": (b"classify", b"duplicate_changed", b"failed"),
    b"media_duplicate_ambiguous": (
        b"classify",
        b"duplicate_ambiguous",
        b"failed",
    ),
    b"media_import_candidate_failed": (
        b"commit",
        b"candidate_invalid",
        b"failed",
    ),
    b"media_import_review_confirmed": (
        b"commit",
        b"import_confirmed",
        b"ready",
    ),
    b"media_import_committed": (
        b"commit",
        b"import_committed",
        b"committed",
    ),
    b"media_import_discarded": (
        b"commit",
        b"import_discarded",
        b"stale",
    ),
}

_MEDIA_DROP_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"origin",
    b"gesture",
    b"asset",
    b"code",
    b"reason",
    b"track",
    b"at",
    b"window",
    b"scale",
}
_MEDIA_DROP_HEADER_ORDER = (
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"origin",
    b"gesture",
    b"asset",
    b"code",
    b"reason",
    b"track",
    b"at",
    b"window",
    b"scale",
)
# One closed stage-transition matrix for the bounded Media drop lifecycle.
_MEDIA_DROP_ROWS = {
    b"media_drop_pressed": (b"press", b"started"),
    b"media_drop_threshold_crossed": (b"threshold", b"armed"),
    b"media_drop_arm_rejected": (b"threshold", b"rejected"),
    b"media_drop_placement_valid": (b"placement", b"ready"),
    b"media_drop_placement_blocked": (b"placement", b"blocked"),
    b"media_drop_released": (b"release", b"released"),
    b"media_drop_release_blocked": (b"release", b"blocked"),
    b"media_drop_admission_pending": (b"admission", b"pending"),
    b"media_drop_admission_accepted": (b"admission", b"accepted"),
    b"media_drop_admission_failed": (b"admission", b"failed"),
    b"media_drop_admission_late": (b"admission", b"discarded"),
    b"media_drop_committed": (b"dispatch", b"committed"),
    b"media_drop_dispatch_failed": (b"dispatch", b"failed"),
    b"media_drop_cancelled": (b"cancel", b"cancelled"),
}
_MEDIA_DROP_BLOCKER_REASONS = frozenset(
    {
        b"stale_revision",
        b"source_not_ready",
        b"component_unavailable",
        b"stream_ambiguous",
        b"source_range_unavailable",
        b"patch_disabled",
        b"patch_target_missing",
        b"no_compatible_target",
        b"target_not_found",
        b"target_locked",
        b"target_collision",
        b"drop_target_incompatible",
    }
)
# Mirrors ``movix.app._local_diagnostics._MEDIA_DROP_DISPATCH_CODES`` for the
# bytes-only Debug projection reader. Kept literal and frozen so the runtime
# and Application Entry accept exactly the same bounded dispatch identities.
_MEDIA_DROP_DISPATCH_CODES = frozenset(
    {
        b"duplicate_id",
        b"invalid_id",
        b"entity_not_found",
        b"invalid_time",
        b"invalid_time_range",
        b"invalid_project",
        b"invalid_asset",
        b"invalid_timeline",
        b"invalid_track",
        b"invalid_clip",
        b"source_out_of_bounds",
        b"track_type_mismatch",
        b"clip_overlap",
        b"frame_misaligned",
        b"conform_required",
        b"unsupported_conform",
        b"entity_in_use",
        b"invalid_metadata",
        b"invalid_operation",
        b"unsupported_operation",
        b"invalid_track_order",
        b"invalid_stream_binding",
        b"invalid_av_link",
        b"linked_edit_required",
        b"track_locked",
        b"nothing_to_undo",
        b"nothing_to_redo",
        b"session_stale",
        b"session_not_editable",
        b"project_stale",
        b"target_stale",
        b"mutation_conflict",
        b"history_conflict",
        b"invalid_request",
        b"transaction_failed",
        b"workspace_current_tab_required",
        b"workspace_command_target_not_accepting",
        b"workspace_command_target_stale",
        b"workspace_command_target_forbidden",
        b"workspace_command_policy_blocked",
    }
)
_MEDIA_DROP_REASONS_BY_CODE = {
    b"media_drop_pressed": frozenset({b"-"}),
    b"media_drop_threshold_crossed": frozenset({b"-"}),
    b"media_drop_arm_rejected": frozenset(
        {b"no_render_envelope", b"tab_mismatch", b"identity_unavailable"}
    ),
    b"media_drop_placement_valid": frozenset({b"-", b"new_tracks"}),
    b"media_drop_placement_blocked": _MEDIA_DROP_BLOCKER_REASONS,
    b"media_drop_released": frozenset({b"-", b"new_tracks"}),
    b"media_drop_release_blocked": _MEDIA_DROP_BLOCKER_REASONS
    | frozenset({b"release_outside"}),
    b"media_drop_admission_pending": frozenset({b"-"}),
    b"media_drop_admission_accepted": frozenset({b"-"}),
    b"media_drop_admission_failed": _MEDIA_DROP_BLOCKER_REASONS
    | frozenset({b"admission_failed"}),
    b"media_drop_admission_late": frozenset({b"-"}),
    b"media_drop_committed": frozenset({b"-"}),
    b"media_drop_dispatch_failed": _MEDIA_DROP_BLOCKER_REASONS
    | _MEDIA_DROP_DISPATCH_CODES
    | frozenset({b"dispatch_failed"}),
    b"media_drop_cancelled": frozenset(
        {
            b"escape",
            b"window_deactivate",
            b"tab_switch",
            b"tab_close",
            b"asset_removed",
            b"superseded",
            b"renderer_revoked",
            b"release_outside",
            b"project_changed",
        }
    ),
}

_PREVIEW_PLAYBACK_TYPED_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"kind",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"tab",
    b"session",
    b"runtime",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"source_context",
    b"source_context_revision",
    b"request",
    b"request_revision",
    b"generation",
    b"device_epoch",
    b"request_identity",
}
_PREVIEW_PLAYBACK_CAUGHT_REQUIRED_FIELDS = (
    _PREVIEW_PLAYBACK_TYPED_REQUIRED_FIELDS | {b"exception"}
)
_PREVIEW_PLAYBACK_TYPED_HEADER_ORDER = (
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"origin",
    b"kind",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"tab",
    b"session",
    b"runtime",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"source_context",
    b"source_context_revision",
    b"request",
    b"request_revision",
    b"generation",
    b"device_epoch",
    b"request_identity",
)
_PREVIEW_PLAYBACK_CAUGHT_HEADER_ORDER = (
    _PREVIEW_PLAYBACK_TYPED_HEADER_ORDER + (b"exception",)
)
_PREVIEW_PLAYBACK_PHASE_CODES = {
    (b"coordinator", b"core"): {
        b"invalid_project",
        b"invalid_time",
        b"frame_misaligned",
        b"unsupported_conform",
        b"unsupported_operation",
    },
    (b"coordinator", b"media"): {b"media_binding_missing"},
    (b"coordinator", b"audio_device"): {
        b"audio_output_device_missing",
        b"audio_output_fatal",
    },
    (b"coordinator", b"playback"): {
        b"playback_audio_decoder_missing",
        b"playback_audio_result_mismatch",
        b"playback_buffer_discontinuity",
        b"playback_buffer_identity_mismatch",
        b"playback_buffer_payload_invalid",
        b"playback_clock_invalid",
        b"playback_plan_invalid",
        b"playback_plan_no_progress",
    },
    (b"audio_worker", b"media"): {
        b"media_access_denied",
        b"media_audio_layout_unsupported",
        b"media_audio_pts_discontinuity",
        b"media_audio_sample_mapping_invalid",
        b"media_audio_sample_rate_mismatch",
        b"media_audio_sample_unavailable",
        b"media_audio_timing_unavailable",
        b"media_binding_id_mismatch",
        b"media_binding_index_missing",
        b"media_binding_kind_mismatch",
        b"media_binding_missing",
        b"media_decode_failed",
        b"media_dependency_missing",
        b"media_file_missing",
        b"media_not_file",
        b"media_open_failed",
        b"media_presentation_offset_mismatch",
        b"media_resample_failed",
        b"media_resample_output_short",
        b"media_resample_phase_unrepresentable",
        b"media_seek_failed",
    },
    (b"video_worker", b"media"): {
        b"media_access_denied",
        b"media_binding_id_mismatch",
        b"media_binding_index_missing",
        b"media_binding_kind_mismatch",
        b"media_binding_missing",
        b"media_decode_failed",
        b"media_dependency_missing",
        b"media_file_missing",
        b"media_frame_unavailable",
        b"media_image_conversion_failed",
        b"media_not_file",
        b"media_open_failed",
        b"media_seek_failed",
        b"media_target_not_addressable",
        b"media_time_out_of_range",
        b"media_timing_unavailable",
        b"unsupported_media_target",
    },
    (b"port", b"audio_device"): {
        b"audio_output_device_missing",
        b"audio_output_fatal",
        b"audio_output_format_unsupported",
        b"audio_output_io_failed",
        b"audio_output_open_failed",
    },
    (b"port", b"media"): {
        b"media_target_not_addressable",
        b"unsupported_media_target",
    },
    (b"port", b"playback"): {
        b"playback_buffer_discontinuity",
        b"playback_buffer_payload_invalid",
        b"playback_clock_invalid",
        b"playback_device_epoch_mismatch",
    },
}
_PREVIEW_PLAYBACK_CAUGHT_ROWS = {
    b"preview_playback_coordinator_exception": b"coordinator",
    b"preview_playback_audio_worker_exception": b"audio_worker",
    b"preview_playback_video_worker_exception": b"video_worker",
    b"preview_playback_port_exception": b"port",
}
_PREVIEW_PLAYBACK_CAUGHT_KIND = {
    b"coordinator": b"playback",
    b"audio_worker": b"media",
    b"video_worker": b"media",
    b"port": b"playback",
}
_PREVIEW_PLAYBACK_TRUNCATIONS = {
    b"exception_type",
    b"exception_chain",
    b"exception_chain_cycle",
    b"traceback_frames",
    b"traceback_filename",
    b"traceback_function",
    b"tab_id",
    b"session_id",
    b"runtime_id",
    b"project_id",
    b"source_context_id",
    b"request_id",
    b"generation",
    b"device_epoch",
    b"request_identity",
    b"profile_bytes",
}


def _parse_preview_projection_header(
    projection: bytes,
) -> tuple[list[bytes], dict[bytes, bytes], tuple[bytes, ...]] | None:
    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return None
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40 or any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return None
    header = lines[0].split(b" ")
    if not header or header[0] != b"preview":
        return None
    fields: dict[bytes, bytes] = {}
    order: list[bytes] = []
    for field in header[1:]:
        key, separator, value = field.partition(b"=")
        if not key or not separator or not value or key in fields:
            return None
        fields[key] = value
        order.append(key)
    return lines, fields, tuple(order)


def _is_preview_projection(projection: bytes) -> bool:
    parsed = _parse_preview_projection_header(projection)
    if parsed is None:
        return False
    lines, fields, order = parsed
    is_caught = b"exception" in fields
    required = (
        _PREVIEW_CAUGHT_REQUIRED_FIELDS
        if is_caught
        else _PREVIEW_TYPED_REQUIRED_FIELDS
    )
    expected_order = (
        _PREVIEW_CAUGHT_HEADER_ORDER
        if is_caught
        else _PREVIEW_TYPED_HEADER_ORDER
    )
    if set(fields) != required or order != expected_order:
        return False
    if (
        fields[b"source"] != b"preview"
        or fields[b"category"] != b"preview_admission_failure"
        or fields[b"origin"] != b"workspace_preview_runtime"
    ):
        return False
    if not _is_positive_decimal(fields[b"ordinal"]):
        return False
    if not _is_entry_identity(fields[b"run"], allow_sentinel=False):
        return False
    if not _is_entry_identity(fields[b"time"], allow_sentinel=False):
        return False
    if fields[b"phase"] not in _PREVIEW_PHASE_CODES:
        return False
    phase = fields[b"phase"]
    if is_caught:
        row = _PREVIEW_CAUGHT_ROWS.get(fields[b"code"])
        if row is None or row[0] != phase:
            return False
        if fields[b"late_discarded"] == b"true":
            if fields[b"lifecycle"] != b"terminal":
                return False
        elif fields[b"lifecycle"] != row[1]:
            return False
        if not _is_entry_identity(fields[b"exception"], allow_sentinel=False):
            return False
    else:
        if fields[b"code"] not in _PREVIEW_PHASE_CODES[phase]:
            return False
        expected_lifecycle = b"failed" if phase == b"delivery" else b"blocked"
        if fields[b"late_discarded"] != b"false" or fields[b"lifecycle"] != expected_lifecycle:
            return False
    if fields[b"late_discarded"] not in {b"true", b"false"}:
        return False

    for key in {
        b"tab",
        b"session",
        b"runtime",
        b"project",
        b"source_context",
        b"request",
    }:
        if not _is_entry_identity(fields[key], allow_sentinel=False):
            return False
    for key in {b"runtime_generation", b"project_revision", b"source_context_revision", b"request_revision"}:
        if not _is_nonnegative_decimal(fields[key]):
            return False
    if phase in {b"plan", b"subscribe"}:
        if fields[b"batch"] != b"-" or fields[b"subscription"] != b"-" or fields[b"batch_revision"] != b"-":
            return False
    else:
        if (
            not _is_entry_identity(fields[b"batch"], allow_sentinel=False)
            or not _is_entry_identity(fields[b"subscription"], allow_sentinel=False)
            or not _is_nonnegative_decimal(fields[b"batch_revision"])
        ):
            return False

    chain_count = 0
    frame_count = 0
    first_exception: bytes | None = None
    section = "chain"
    truncations: set[bytes] = set()
    allowed_truncations = _PREVIEW_TRUNCATIONS
    for line in lines[1:]:
        if line.startswith(b"preview-chain "):
            if not is_caught or section != "chain" or chain_count >= 12:
                return False
            fields_in_line = line.split(b" ")
            if len(fields_in_line) != 4:
                return False
            index_key, separator, index_value = fields_in_line[1].partition(b"=")
            relation_key, relation_separator, relation = fields_in_line[2].partition(b"=")
            exception_key, exception_separator, exception_value = fields_in_line[3].partition(b"=")
            if (
                index_key != b"index"
                or not separator
                or not index_value.isdigit()
                or int(index_value) != chain_count + 1
                or relation_key != b"relation"
                or not relation_separator
                or exception_key != b"exception"
                or not exception_separator
                or b"=" in exception_value
                or not _is_entry_identity(exception_value, allow_sentinel=False)
            ):
                return False
            if chain_count == 0:
                if relation != b"root":
                    return False
                first_exception = exception_value
            elif relation not in {b"cause", b"context"}:
                return False
            chain_count += 1
            continue
        if line.startswith(b"preview-frame "):
            if not is_caught or chain_count == 0 or section == "truncation" or frame_count >= 12:
                return False
            section = "frame"
            rest = line[len(b"preview-frame ") :]
            index, separator, rest = rest.partition(b" file=")
            if separator != b" file=" or not index.startswith(b"index="):
                return False
            index_value = index.partition(b"=")[2]
            if not index_value.isdigit() or int(index_value) != frame_count + 1:
                return False
            filename, separator, rest = rest.partition(b" function=")
            if separator != b" function=" or not _is_preview_frame_filename(filename):
                return False
            function, separator, line_number = rest.partition(b" line=")
            if separator != b" line=" or not _is_entry_identity(function, allow_sentinel=False) or not _is_nonnegative_decimal(line_number):
                return False
            frame_count += 1
            continue
        if line.startswith(b"truncated="):
            reason = line.partition(b"=")[2]
            if reason not in allowed_truncations or reason in truncations:
                return False
            if not is_caught and reason in {
                b"exception_type",
                b"exception_chain",
                b"exception_chain_cycle",
                b"traceback_frames",
                b"traceback_filename",
                b"traceback_function",
            }:
                return False
            if is_caught and chain_count == 0:
                return False
            section = "truncation"
            truncations.add(reason)
            continue
        return False
    if not is_caught:
        return True
    return (
        1 <= chain_count <= 12
        and 0 <= frame_count <= 12
        and first_exception == fields[b"exception"]
    )


def _is_export_projection(projection: bytes) -> bool:
    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return False
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40 or any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return False
    header = lines[0].split(b" ")
    if not header or header[0] != b"export":
        return False
    fields: dict[bytes, bytes] = {}
    order: list[bytes] = []
    for field in header[1:]:
        key, separator, value = field.partition(b"=")
        if (
            not key
            or not separator
            or not value
            or b"=" in value
            or key in fields
        ):
            return False
        fields[key] = value
        order.append(key)
    is_caught = b"exception" in fields
    required = (
        _EXPORT_CAUGHT_REQUIRED_FIELDS
        if is_caught
        else _EXPORT_TYPED_REQUIRED_FIELDS
    )
    expected_order = (
        _EXPORT_CAUGHT_HEADER_ORDER
        if is_caught
        else _EXPORT_TYPED_HEADER_ORDER
    )
    if set(fields) != required or tuple(order) != expected_order:
        return False
    if (
        fields[b"source"] != b"export"
        or fields[b"category"] != b"export_preflight_or_plan_failure"
        or fields[b"origin"] != b"workspace_export_runtime"
    ):
        return False
    if not _is_positive_decimal(fields[b"ordinal"]):
        return False
    if not _is_entry_identity(fields[b"run"], allow_sentinel=False):
        return False
    if not _is_entry_identity(fields[b"time"], allow_sentinel=False):
        return False
    phase = fields[b"phase"]
    if phase not in _EXPORT_PHASE_CODES:
        return False
    if is_caught:
        row = _EXPORT_CAUGHT_ROWS.get(fields[b"code"])
        if row is None or row[0] != phase:
            return False
        if fields[b"late_discarded"] == b"true":
            if fields[b"lifecycle"] != b"terminal":
                return False
        elif fields[b"lifecycle"] != row[1]:
            return False
        if not _is_entry_identity(fields[b"exception"], allow_sentinel=False):
            return False
    else:
        if fields[b"code"] not in _EXPORT_PHASE_CODES[phase]:
            return False
        expected_lifecycle = b"failed" if phase == b"delivery" else b"blocked"
        if (
            fields[b"late_discarded"] != b"false"
            or fields[b"lifecycle"] != expected_lifecycle
        ):
            return False
    if fields[b"late_discarded"] not in {b"true", b"false"}:
        return False

    for key in {
        b"tab",
        b"session",
        b"runtime",
        b"project",
        b"source_context",
        b"request",
    }:
        if not _is_entry_identity(fields[key], allow_sentinel=False):
            return False
    for key in {
        b"runtime_generation",
        b"project_revision",
        b"source_context_revision",
        b"request_revision",
    }:
        if not _is_nonnegative_decimal(fields[key]):
            return False

    batch = fields[b"batch"]
    subscription = fields[b"subscription"]
    batch_revision = fields[b"batch_revision"]
    batch_empty = batch == b"-" and subscription == b"-" and batch_revision == b"-"
    batch_complete = (
        _is_entry_identity(batch, allow_sentinel=False)
        and _is_entry_identity(subscription, allow_sentinel=False)
        and _is_nonnegative_decimal(batch_revision)
    )
    if phase == b"subscribe" and not batch_empty:
        return False
    if phase == b"plan" and not (batch_empty or batch_complete):
        return False
    if phase in {b"delivery", b"preflight"} and not batch_complete:
        return False
    if fields[b"job"] != b"-" and not _is_entry_identity(
        fields[b"job"],
        allow_sentinel=False,
    ):
        return False

    chain_count = 0
    frame_count = 0
    first_exception: bytes | None = None
    section = "chain"
    truncations: set[bytes] = set()
    for line in lines[1:]:
        if line.startswith(b"export-chain "):
            if not is_caught or section != "chain" or chain_count >= 12:
                return False
            fields_in_line = line.split(b" ")
            if len(fields_in_line) != 4:
                return False
            index_key, separator, index_value = fields_in_line[1].partition(b"=")
            relation_key, relation_separator, relation = fields_in_line[2].partition(b"=")
            exception_key, exception_separator, exception_value = fields_in_line[3].partition(b"=")
            if (
                index_key != b"index"
                or not separator
                or not index_value.isdigit()
                or int(index_value) != chain_count + 1
                or relation_key != b"relation"
                or not relation_separator
                or exception_key != b"exception"
                or not exception_separator
                or not _is_entry_identity(exception_value, allow_sentinel=False)
            ):
                return False
            if chain_count == 0:
                if relation != b"root":
                    return False
                first_exception = exception_value
            elif relation not in {b"cause", b"context"}:
                return False
            chain_count += 1
            continue
        if line.startswith(b"export-frame "):
            if not is_caught or chain_count == 0 or section == "truncation" or frame_count >= 12:
                return False
            section = "frame"
            rest = line[len(b"export-frame ") :]
            index, separator, rest = rest.partition(b" file=")
            if separator != b" file=" or not index.startswith(b"index="):
                return False
            index_value = index.partition(b"=")[2]
            if not index_value.isdigit() or int(index_value) != frame_count + 1:
                return False
            filename, separator, rest = rest.partition(b" function=")
            if separator != b" function=" or not _is_preview_frame_filename(filename):
                return False
            function, separator, line_number = rest.partition(b" line=")
            if (
                separator != b" line="
                or b"=" in function
                or not _is_entry_identity(function, allow_sentinel=False)
                or not _is_nonnegative_decimal(line_number)
            ):
                return False
            frame_count += 1
            continue
        if line.startswith(b"truncated="):
            reason = line.partition(b"=")[2]
            if reason not in _EXPORT_TRUNCATIONS or reason in truncations:
                return False
            if not is_caught and reason in {
                b"exception_type",
                b"exception_chain",
                b"exception_chain_cycle",
                b"traceback_frames",
                b"traceback_filename",
                b"traceback_function",
            }:
                return False
            if is_caught and chain_count == 0:
                return False
            section = "truncation"
            truncations.add(reason)
            continue
        return False
    if not is_caught:
        return True
    return (
        1 <= chain_count <= 12
        and 0 <= frame_count <= 12
        and first_exception == fields[b"exception"]
    )


def _is_export_backend_projection(projection: bytes) -> bool:
    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return False
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40 or any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return False
    header = lines[0].split(b" ")
    if not header or header[0] != b"export-backend":
        return False
    fields: dict[bytes, bytes] = {}
    order: list[bytes] = []
    for field in header[1:]:
        key, separator, value = field.partition(b"=")
        if (
            not key
            or not separator
            or not value
            or b"=" in value
            or key in fields
        ):
            return False
        fields[key] = value
        order.append(key)
    is_caught = b"exception" in fields
    required = (
        _EXPORT_BACKEND_CAUGHT_REQUIRED_FIELDS
        if is_caught
        else _EXPORT_BACKEND_TYPED_REQUIRED_FIELDS
    )
    expected_order = (
        _EXPORT_BACKEND_CAUGHT_HEADER_ORDER
        if is_caught
        else _EXPORT_BACKEND_TYPED_HEADER_ORDER
    )
    if set(fields) != required or tuple(order) != expected_order:
        return False
    if (
        fields[b"source"] != b"export"
        or fields[b"category"] != b"export_backend_failure"
        or fields[b"origin"] != b"workspace_export_runtime"
    ):
        return False
    if not _is_positive_decimal(fields[b"ordinal"]):
        return False
    if not _is_entry_identity(fields[b"run"], allow_sentinel=False):
        return False
    if not _is_entry_identity(fields[b"time"], allow_sentinel=False):
        return False
    if fields[b"phase"] not in _EXPORT_BACKEND_PHASES:
        return False
    if is_caught:
        if fields[b"code"] != _EXPORT_BACKEND_CAUGHT_CODE:
            return False
        if fields[b"late_discarded"] == b"true":
            if fields[b"lifecycle"] != b"terminal":
                return False
        elif (
            fields[b"late_discarded"] != b"false"
            or fields[b"lifecycle"] != b"failed"
        ):
            return False
        if not _is_entry_identity(fields[b"exception"], allow_sentinel=False):
            return False
    else:
        if (
            fields[b"code"] not in _EXPORT_BACKEND_TYPED_CODES
            or fields[b"late_discarded"] != b"false"
            or fields[b"lifecycle"] != b"failed"
        ):
            return False
    for key in {
        b"tab",
        b"session",
        b"runtime",
        b"project",
        b"source_context",
        b"request",
        b"job",
        b"lease",
    }:
        if (
            not _is_entry_identity(fields[key], allow_sentinel=False)
            or fields[key] == b"-"
        ):
            return False
    for key in {
        b"runtime_generation",
        b"project_revision",
        b"source_context_revision",
        b"request_revision",
    }:
        if not _is_nonnegative_decimal(fields[key]):
            return False

    chain_count = 0
    frame_count = 0
    first_exception: bytes | None = None
    section = "chain"
    truncations: set[bytes] = set()
    for line in lines[1:]:
        if line.startswith(b"export-backend-chain "):
            if not is_caught or section != "chain" or chain_count >= 12:
                return False
            fields_in_line = line.split(b" ")
            if len(fields_in_line) != 4:
                return False
            index_key, separator, index_value = fields_in_line[1].partition(b"=")
            relation_key, relation_separator, relation = fields_in_line[2].partition(b"=")
            exception_key, exception_separator, exception_value = fields_in_line[3].partition(b"=")
            if (
                index_key != b"index"
                or not separator
                or not index_value.isdigit()
                or int(index_value) != chain_count + 1
                or relation_key != b"relation"
                or not relation_separator
                or exception_key != b"exception"
                or not exception_separator
                or not _is_entry_identity(exception_value, allow_sentinel=False)
            ):
                return False
            if chain_count == 0:
                if relation != b"root":
                    return False
                first_exception = exception_value
            elif relation not in {b"cause", b"context"}:
                return False
            chain_count += 1
            continue
        if line.startswith(b"export-backend-frame "):
            if not is_caught or chain_count == 0 or section == "truncation" or frame_count >= 12:
                return False
            section = "frame"
            rest = line[len(b"export-backend-frame ") :]
            index, separator, rest = rest.partition(b" file=")
            if separator != b" file=" or not index.startswith(b"index="):
                return False
            index_value = index.partition(b"=")[2]
            if not index_value.isdigit() or int(index_value) != frame_count + 1:
                return False
            filename, separator, rest = rest.partition(b" function=")
            if separator != b" function=" or not _is_preview_frame_filename(filename):
                return False
            function, separator, line_number = rest.partition(b" line=")
            if (
                separator != b" line="
                or b"=" in function
                or not _is_entry_identity(function, allow_sentinel=False)
                or not _is_nonnegative_decimal(line_number)
            ):
                return False
            frame_count += 1
            continue
        if line.startswith(b"truncated="):
            reason = line.partition(b"=")[2]
            if reason not in _EXPORT_BACKEND_TRUNCATIONS or reason in truncations:
                return False
            if not is_caught and reason in {
                b"exception_type",
                b"exception_chain",
                b"exception_chain_cycle",
                b"traceback_frames",
                b"traceback_filename",
                b"traceback_function",
            }:
                return False
            if is_caught and chain_count == 0:
                return False
            section = "truncation"
            truncations.add(reason)
            continue
        return False
    if not is_caught:
        return True
    return (
        1 <= chain_count <= 12
        and 0 <= frame_count <= 12
        and first_exception == fields[b"exception"]
    )


def _is_timeline_renderer_projection(projection: bytes) -> bool:
    """Validate the fixed, runtime-filtered Timeline renderer grammar."""

    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return False
    lines = projection[:-1].split(b"\n")
    if len(lines) != 1 or any(
        byte < 32 or byte > 126 for byte in lines[0]
    ):
        return False
    header = lines[0].split(b" ")
    if not header or header[0] != b"timeline-renderer":
        return False
    fields: dict[bytes, bytes] = {}
    order: list[bytes] = []
    for field in header[1:]:
        key, separator, value = field.partition(b"=")
        if (
            not key
            or not separator
            or not value
            or b"=" in value
            or key in fields
        ):
            return False
        fields[key] = value
        order.append(key)
    if (
        set(fields) != _TIMELINE_RENDERER_REQUIRED_FIELDS
        or tuple(order) != _TIMELINE_RENDERER_HEADER_ORDER
    ):
        return False
    if (
        fields[b"source"] != b"qt"
        or fields[b"category"] != b"timeline_renderer_runtime_observation"
        or fields[b"origin"] != b"timeline_quick_adapter"
        or fields[b"embedding"] != b"qquickview_window_container"
        or fields[b"backend"] not in _TIMELINE_RENDERER_BACKENDS
        or fields[b"device_state"] not in _TIMELINE_RENDERER_DEVICE_STATES
        or fields[b"lifecycle"] not in _TIMELINE_RENDERER_LIFECYCLES
    ):
        return False
    try:
        valid_ordinal = _is_positive_decimal(fields[b"ordinal"])
        valid_generation = _is_nonnegative_decimal(fields[b"generation"])
    except ValueError:
        return False
    if not valid_ordinal or not valid_generation:
        return False
    if not _is_entry_identity(fields[b"run"], allow_sentinel=False):
        return False
    if not _is_entry_identity(fields[b"time"], allow_sentinel=False):
        return False
    if fields[b"lifecycle"] == b"typed_failure":
        return fields[b"failure_code"] in _TIMELINE_RENDERER_FAILURE_CODES
    return fields[b"failure_code"] == b"-"


def _is_qt_theme_projection(projection: bytes) -> bool:
    """Validate the independent, runtime-filtered Qt Theme debug grammar."""

    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return False
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40 or any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return False
    header = lines[0].split(b" ")
    if not header or header[0] != b"qt-theme":
        return False
    fields: dict[bytes, bytes] = {}
    order: list[bytes] = []
    for field in header[1:]:
        key, separator, value = field.partition(b"=")
        if (
            not key
            or not separator
            or not value
            or b"=" in value
            or key in fields
        ):
            return False
        fields[key] = value
        order.append(key)
    is_caught = b"exception" in fields
    required = (
        _QT_THEME_CAUGHT_REQUIRED_FIELDS
        if is_caught
        else _QT_THEME_TYPED_REQUIRED_FIELDS
    )
    expected_order = (
        _QT_THEME_CAUGHT_HEADER_ORDER
        if is_caught
        else _QT_THEME_TYPED_HEADER_ORDER
    )
    if set(fields) != required or tuple(order) != expected_order:
        return False
    if (
        fields[b"source"] != b"qt"
        or fields[b"category"] != b"qt_theme_projection_failure"
        or fields[b"origin"] != b"semantic_theme"
        or fields[b"sink"] not in _QT_THEME_SINKS
        or fields[b"phase"] not in _QT_THEME_PHASES
        or fields[b"late_discarded"] not in {b"true", b"false"}
    ):
        return False
    if not _is_positive_decimal(fields[b"ordinal"]):
        return False
    if not _is_entry_identity(fields[b"run"], allow_sentinel=False):
        return False
    if not _is_entry_identity(fields[b"time"], allow_sentinel=False):
        return False
    row = _QT_THEME_ROWS.get(fields[b"code"])
    if row is None or row[1] != fields[b"phase"]:
        return False
    if row[0] == b"application" and fields[b"sink"] != b"application":
        return False
    if row[0] == b"sink" and fields[b"sink"] == b"application":
        return False
    if is_caught:
        if (
            fields[b"lifecycle"]
            != (
                b"terminal"
                if fields[b"late_discarded"] == b"true"
                else b"failed"
            )
            or not _is_entry_identity(fields[b"exception"], allow_sentinel=False)
        ):
            return False
    elif (
        fields[b"lifecycle"] != b"failed"
        or fields[b"late_discarded"] != b"false"
    ):
        return False

    chain_count = 0
    frame_count = 0
    first_exception: bytes | None = None
    section = "chain"
    truncations: set[bytes] = set()
    for line in lines[1:]:
        if line.startswith(b"qt-theme-chain "):
            if not is_caught or section != "chain" or chain_count >= 12:
                return False
            fields_in_line = line.split(b" ")
            if len(fields_in_line) != 4:
                return False
            index_key, index_separator, index_value = fields_in_line[1].partition(b"=")
            relation_key, relation_separator, relation = fields_in_line[2].partition(b"=")
            exception_key, exception_separator, exception_value = fields_in_line[3].partition(b"=")
            if (
                index_key != b"index"
                or not index_separator
                or not index_value.isdigit()
                or int(index_value) != chain_count + 1
                or relation_key != b"relation"
                or not relation_separator
                or exception_key != b"exception"
                or not exception_separator
                or not _is_entry_identity(exception_value, allow_sentinel=False)
            ):
                return False
            if chain_count == 0:
                if relation != b"root":
                    return False
                first_exception = exception_value
            elif relation not in {b"cause", b"context"}:
                return False
            chain_count += 1
            continue
        if line.startswith(b"qt-theme-frame "):
            if not is_caught or chain_count == 0 or section == "truncation" or frame_count >= 12:
                return False
            section = "frame"
            rest = line[len(b"qt-theme-frame ") :]
            index, separator, rest = rest.partition(b" file=")
            if separator != b" file=" or not index.startswith(b"index="):
                return False
            index_value = index.partition(b"=")[2]
            if not index_value.isdigit() or int(index_value) != frame_count + 1:
                return False
            filename, separator, rest = rest.partition(b" function=")
            if separator != b" function=" or not _is_preview_frame_filename(filename):
                return False
            function, separator, line_number = rest.partition(b" line=")
            if (
                separator != b" line="
                or b"=" in function
                or not _is_entry_identity(function, allow_sentinel=False)
                or not _is_nonnegative_decimal(line_number)
            ):
                return False
            frame_count += 1
            continue
        if line.startswith(b"truncated="):
            reason = line.partition(b"=")[2]
            if reason not in _QT_THEME_TRUNCATIONS or reason in truncations:
                return False
            if not is_caught and reason in {
                b"exception_type",
                b"exception_chain",
                b"exception_chain_cycle",
                b"traceback_frames",
                b"traceback_filename",
                b"traceback_function",
            }:
                return False
            if is_caught and chain_count == 0:
                return False
            section = "truncation"
            truncations.add(reason)
            continue
        return False
    if not is_caught:
        return True
    return (
        1 <= chain_count <= 12
        and 0 <= frame_count <= 12
        and first_exception == fields[b"exception"]
    )


def _is_preview_playback_projection(projection: bytes) -> bool:
    if (
        type(projection) is not bytes
        or len(projection) > 8192
        or not projection.endswith(b"\n")
        or b"\r" in projection
    ):
        return False
    lines = projection[:-1].split(b"\n")
    if not 1 <= len(lines) <= 40 or any(
        not line or any(byte < 32 or byte > 126 for byte in line)
        for line in lines
    ):
        return False
    header = lines[0].split(b" ")
    if not header or header[0] != b"preview":
        return False
    fields: dict[bytes, bytes] = {}
    order: list[bytes] = []
    for field in header[1:]:
        key, separator, value = field.partition(b"=")
        if (
            not key
            or not separator
            or not value
            or key in fields
            or b"=" in value
        ):
            return False
        fields[key] = value
        order.append(key)
    is_caught = b"exception" in fields
    required = (
        _PREVIEW_PLAYBACK_CAUGHT_REQUIRED_FIELDS
        if is_caught
        else _PREVIEW_PLAYBACK_TYPED_REQUIRED_FIELDS
    )
    expected_order = (
        _PREVIEW_PLAYBACK_CAUGHT_HEADER_ORDER
        if is_caught
        else _PREVIEW_PLAYBACK_TYPED_HEADER_ORDER
    )
    if set(fields) != required or tuple(order) != expected_order:
        return False
    if (
        fields[b"source"] != b"preview"
        or fields[b"category"] != b"preview_playback_failure"
        or fields[b"origin"] != b"workspace_preview_runtime"
        or fields[b"kind"] not in {b"core", b"media", b"audio_device", b"playback"}
        or fields[b"phase"] not in {b"coordinator", b"audio_worker", b"video_worker", b"port"}
        or fields[b"late_discarded"] not in {b"true", b"false"}
    ):
        return False
    if not _is_positive_decimal(fields[b"ordinal"]):
        return False
    if not _is_entry_identity(fields[b"run"], allow_sentinel=False):
        return False
    if not _is_entry_identity(fields[b"time"], allow_sentinel=False):
        return False
    for key in {
        b"tab",
        b"session",
        b"runtime",
        b"project",
        b"source_context",
        b"request",
        b"request_identity",
    }:
        if (
            not _is_entry_identity(fields[key], allow_sentinel=False)
            or b"=" in fields[key]
        ):
            return False
    for key in {
        b"runtime_generation",
        b"project_revision",
        b"source_context_revision",
        b"request_revision",
        b"generation",
        b"device_epoch",
    }:
        if not _is_nonnegative_decimal(fields[key]):
            return False

    phase = fields[b"phase"]
    kind = fields[b"kind"]
    if is_caught:
        if (
            _PREVIEW_PLAYBACK_CAUGHT_ROWS.get(fields[b"code"]) != phase
            or _PREVIEW_PLAYBACK_CAUGHT_KIND.get(phase) != kind
            or fields[b"lifecycle"]
            != (b"terminal" if fields[b"late_discarded"] == b"true" else b"failed")
            or not _is_entry_identity(fields[b"exception"], allow_sentinel=False)
            or b"=" in fields[b"exception"]
        ):
            return False
    else:
        if (
            fields[b"code"] not in _PREVIEW_PLAYBACK_PHASE_CODES.get((phase, kind), set())
            or fields[b"lifecycle"] != b"failed"
            or fields[b"late_discarded"] != b"false"
        ):
            return False

    chain_count = 0
    frame_count = 0
    first_exception: bytes | None = None
    section = "chain"
    truncations: set[bytes] = set()
    for line in lines[1:]:
        if line.startswith(b"playback-chain "):
            if not is_caught or section != "chain" or chain_count >= 12:
                return False
            fields_in_line = line.split(b" ")
            if len(fields_in_line) != 4:
                return False
            index_key, index_separator, index_value = fields_in_line[1].partition(b"=")
            relation_key, relation_separator, relation = fields_in_line[2].partition(b"=")
            exception_key, exception_separator, exception_value = fields_in_line[3].partition(b"=")
            if (
                index_key != b"index"
                or not index_separator
                or not index_value.isdigit()
                or int(index_value) != chain_count + 1
                or relation_key != b"relation"
                or not relation_separator
                or relation not in {b"root", b"cause", b"context"}
                or exception_key != b"exception"
                or not exception_separator
                or not _is_entry_identity(exception_value, allow_sentinel=False)
                or b"=" in exception_value
            ):
                return False
            if chain_count == 0:
                if relation != b"root":
                    return False
                first_exception = exception_value
            elif relation not in {b"cause", b"context"}:
                return False
            chain_count += 1
            continue
        if line.startswith(b"playback-frame "):
            if not is_caught or chain_count == 0 or section == "truncation" or frame_count >= 12:
                return False
            section = "frame"
            rest = line[len(b"playback-frame ") :]
            index, separator, rest = rest.partition(b" file=")
            if separator != b" file=" or not index.startswith(b"index="):
                return False
            index_value = index.partition(b"=")[2]
            if not index_value.isdigit() or int(index_value) != frame_count + 1:
                return False
            filename, separator, rest = rest.partition(b" function=")
            if (
                separator != b" function="
                or not _is_preview_frame_filename(filename)
                or b"=" in filename
            ):
                return False
            function, separator, line_number = rest.partition(b" line=")
            if (
                separator != b" line="
                or not _is_entry_identity(function, allow_sentinel=False)
                or b"=" in function
                or not _is_nonnegative_decimal(line_number)
            ):
                return False
            frame_count += 1
            continue
        if line.startswith(b"truncated="):
            reason = line.partition(b"=")[2]
            if reason not in _PREVIEW_PLAYBACK_TRUNCATIONS or reason in truncations:
                return False
            if not is_caught and reason in {
                b"exception_type",
                b"exception_chain",
                b"exception_chain_cycle",
                b"traceback_frames",
                b"traceback_filename",
                b"traceback_function",
            }:
                return False
            if is_caught and chain_count == 0:
                return False
            section = "truncation"
            truncations.add(reason)
            continue
        return False
    if not is_caught:
        return True
    return (
        1 <= chain_count <= 12
        and 0 <= frame_count <= 12
        and first_exception == fields[b"exception"]
    )


_G2B_OPERATION_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"owner",
    b"code",
    b"reason",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"origin",
    b"invocation",
    b"operation",
    b"workspace",
    b"workspace_revision",
    b"command",
    b"continuation",
    b"tab",
    b"tab_revision",
    b"session",
    b"session_revision",
    b"runtime",
    b"runtime_revision",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"command_revision",
}
_G2B_PATH_IDENTITY_REASONS = {
    b"identity_inspection_failed",
    b"path_normalization_failed",
    b"path_resolution_failed",
    b"parent_resolution_failed",
    b"parent_identity_failed",
    b"directory_case_rule_unavailable",
    b"directory_case_rule_invalid",
    b"target_identity_failed",
}
_G2B_CAUGHT_REQUIRED_FIELDS = {
    b"run",
    b"ordinal",
    b"time",
    b"source",
    b"category",
    b"code",
    b"phase",
    b"lifecycle",
    b"late_discarded",
    b"origin",
    b"invocation",
    b"operation",
    b"workspace",
    b"workspace_revision",
    b"command",
    b"continuation",
    b"effect",
    b"effect_kind",
    b"tab",
    b"tab_revision",
    b"session",
    b"session_revision",
    b"runtime",
    b"runtime_revision",
    b"runtime_generation",
    b"project",
    b"project_revision",
    b"command_revision",
    b"exception",
}
_G2B_OPERATION_TRUNCATIONS = {
    b"invocation_id",
    b"operation_id",
    b"workspace_id",
    b"continuation_id",
    b"tab_id",
    b"session_id",
    b"runtime_id",
    b"project_id",
    b"profile_bytes",
}
_G2B_CAUGHT_TRUNCATIONS = {
    b"exception_type",
    b"exception_chain",
    b"exception_chain_cycle",
    b"traceback_frames",
    b"traceback_filename",
    b"traceback_function",
    b"invocation_id",
    b"operation_id",
    b"workspace_id",
    b"continuation_id",
    b"effect_id",
    b"tab_id",
    b"session_id",
    b"runtime_id",
    b"project_id",
    b"profile_bytes",
}
_G2B_COMMANDS = {
    b"document.new",
    b"document.open",
    b"document.save",
    b"document.save_as",
    b"document.close",
    b"application.exit",
}
_G2B_EFFECT_COMMANDS = {
    b"set_export_panel_visible": b"export.open_panel",
    b"activate_light_theme": b"view.theme_light",
    b"activate_dark_theme": b"view.theme_dark",
    b"show_about": b"help.about",
    b"open_output": b"export.open_output",
    b"close_application": b"application.exit",
    b"show_diagnostics": b"application.show_diagnostics",
}
_G2B_CAUGHT_COMMANDS = _G2B_COMMANDS | set(_G2B_EFFECT_COMMANDS.values())
_G2B_EFFECT_KINDS = {
    b"set_export_panel_visible",
    b"activate_light_theme",
    b"activate_dark_theme",
    b"show_about",
    b"open_output",
    b"close_application",
    b"show_diagnostics",
}


def _is_workspace_operation_projection(projection: bytes) -> bool:
    parsed = _parse_workspace_projection_header(projection)
    if parsed is None:
        return False
    lines, fields = parsed
    if set(fields) != _G2B_OPERATION_REQUIRED_FIELDS:
        return False
    fixed = {
        b"source": b"workspace",
        b"category": b"workspace_operation_failure",
        b"late_discarded": b"false",
        b"origin": b"workspace_command_router",
    }
    if any(fields[key] != value for key, value in fixed.items()):
        return False
    if not _is_positive_decimal(fields[b"ordinal"]):
        return False
    if not _is_nonnegative_decimal(fields[b"workspace_revision"]):
        return False
    if not _is_nonnegative_decimal(fields[b"command_revision"]):
        return False
    if not _is_entry_identity(fields[b"run"]):
        return False
    if not _is_entry_identity(fields[b"time"]):
        return False
    if fields[b"owner"] not in {
        b"workspace",
        b"project_storage",
        b"project_format",
        b"project_session",
    }:
        return False
    if fields[b"command"] not in _G2B_COMMANDS:
        return False
    if fields[b"code"] == b"workspace_path_identity_unavailable":
        if fields[b"reason"] not in _G2B_PATH_IDENTITY_REASONS:
            return False
    elif fields[b"reason"] != b"-":
        return False
    if not _g2b_operation_matrix(fields):
        return False
    if not _validate_g2b_correlations(fields, operation=True):
        return False
    seen_truncations: set[bytes] = set()
    for line in lines[1:]:
        if not line.startswith(b"truncated="):
            return False
        reason = line.partition(b"=")[2]
        if reason not in _G2B_OPERATION_TRUNCATIONS or reason in seen_truncations:
            return False
        seen_truncations.add(reason)
    return True


def _is_workspace_caught_exception_projection(projection: bytes) -> bool:
    parsed = _parse_workspace_projection_header(projection)
    if parsed is None:
        return False
    lines, fields = parsed
    if set(fields) != _G2B_CAUGHT_REQUIRED_FIELDS:
        return False
    if fields[b"source"] != b"workspace" or fields[b"category"] != b"workspace_caught_exception":
        return False
    if not _is_positive_decimal(fields[b"ordinal"]):
        return False
    if not _is_nonnegative_decimal(fields[b"workspace_revision"]):
        return False
    if not _is_nonnegative_decimal(fields[b"command_revision"]):
        return False
    if not _is_entry_identity(fields[b"run"]) or not _is_entry_identity(fields[b"time"]):
        return False
    if fields[b"command"] not in _G2B_CAUGHT_COMMANDS:
        return False
    code_rows = {
        b"workspace_continuation_dispatch_failed": (
            b"continuation_dispatch",
            b"workspace_command_router",
            {b"available", b"quarantined"},
        ),
        b"workspace_lifecycle_dispatch_failed": (
            b"lifecycle_dispatch",
            b"workspace_lifecycle_driver",
            {b"failed"},
        ),
        b"workspace_lifecycle_continue_failed": (
            b"lifecycle_continue",
            b"workspace_lifecycle_driver",
            {b"failed"},
        ),
        b"workspace_exit_primary_continue_failed": (
            b"exit_primary_continue",
            b"workspace_exit_driver",
            {b"failed"},
        ),
        b"workspace_exit_return_continue_failed": (
            b"exit_return_continue",
            b"workspace_exit_driver",
            {b"failed"},
        ),
        b"workspace_active_task_terminal_failed": (
            b"active_task_terminal",
            b"workspace_window",
            {b"retryable"},
        ),
        b"workspace_close_teardown_retry_failed": (
            b"close_teardown_retry",
            b"workspace_window",
            {b"retryable"},
        ),
        b"workspace_exit_teardown_retry_failed": (
            b"exit_teardown_retry",
            b"workspace_window",
            {b"retryable"},
        ),
        b"workspace_shell_effect_failed": (
            b"shell_effect",
            b"workspace_shell_effect_executor",
            {b"terminal"},
        ),
    }
    row = code_rows.get(fields[b"code"])
    if row is None or fields[b"phase"] != row[0] or fields[b"origin"] != row[1]:
        return False
    late = fields[b"late_discarded"] == b"true"
    if fields[b"late_discarded"] not in {b"true", b"false"}:
        return False
    if late:
        if fields[b"lifecycle"] != b"terminal":
            return False
    elif fields[b"lifecycle"] not in row[2]:
        return False
    if not _is_entry_identity(fields[b"exception"]):
        return False
    if not _validate_g2b_correlations(fields, operation=False):
        return False
    if fields[b"code"] == b"workspace_shell_effect_failed":
        if fields[b"effect"] == b"-" or fields[b"effect_kind"] not in _G2B_EFFECT_KINDS:
            return False
        if fields[b"operation"] != b"-" or fields[b"continuation"] != b"-":
            return False
        if _G2B_EFFECT_COMMANDS.get(fields[b"effect_kind"]) != fields[b"command"]:
            return False
    elif fields[b"effect"] != b"-" or fields[b"effect_kind"] != b"-":
        return False
    expected_continuation = {
        b"workspace_continuation_dispatch_failed",
        b"workspace_lifecycle_continue_failed",
        b"workspace_exit_primary_continue_failed",
        b"workspace_exit_return_continue_failed",
    }
    if fields[b"code"] in expected_continuation:
        if fields[b"continuation"] == b"-":
            return False
        if fields[b"code"] in {
            b"workspace_exit_primary_continue_failed",
            b"workspace_exit_return_continue_failed",
        } and fields[b"command"] != b"application.exit":
            return False
        if fields[b"code"] == b"workspace_continuation_dispatch_failed":
            if fields[b"lifecycle"] == b"available" and fields[b"command"] != b"application.exit":
                return False
    elif fields[b"code"] == b"workspace_lifecycle_dispatch_failed" and fields[b"continuation"] != b"-":
        return False
    elif fields[b"code"] == b"workspace_lifecycle_continue_failed" and fields[b"continuation"] == b"-":
        return False
    elif fields[b"code"] not in {b"workspace_shell_effect_failed"} and fields[b"continuation"] != b"-":
        return False
    if fields[b"code"] == b"workspace_active_task_terminal_failed":
        if fields[b"command"] != b"application.exit" or fields[b"operation"] == b"-":
            return False
    elif fields[b"code"] == b"workspace_close_teardown_retry_failed":
        if fields[b"command"] != b"document.close" or fields[b"operation"] == b"-":
            return False
    elif fields[b"code"] == b"workspace_exit_teardown_retry_failed":
        if fields[b"command"] != b"application.exit" or fields[b"operation"] == b"-":
            return False
    return _is_workspace_caught_body(lines, fields[b"exception"])


def _g2b_operation_matrix(fields: dict[bytes, bytes]) -> bool:
    owner = fields[b"owner"]
    code = fields[b"code"]
    phase = fields[b"phase"]
    lifecycle = fields[b"lifecycle"]
    command = fields[b"command"]
    if owner == b"workspace":
        rows = {
            (b"workspace_path_invalid", b"loading", b"rejected", b"document.open"),
            *(
                (b"workspace_path_identity_unavailable", b"preparing", b"rejected", value)
                for value in (b"document.new", b"document.open", b"document.save", b"document.save_as")
            ),
            *(
                (b"workspace_path_identity_changed", b"preparing", b"rejected", value)
                for value in (b"document.save", b"document.save_as")
            ),
            (b"workspace_path_identity_changed", b"committing", b"rejected", b"document.open"),
            *(
                (code_value, b"preparing", b"rejected", command_value)
                for code_value in (b"workspace_path_owned_by_other_tab", b"workspace_path_reserved")
                for command_value in (b"document.new", b"document.open", b"document.save_as")
            ),
            (b"workspace_close_blocked", b"tearing_down", b"pending", b"document.close"),
            (b"workspace_close_blocked", b"tearing_down", b"pending", b"application.exit"),
            (b"workspace_exit_plan_invalid", b"waiting_for_decision", b"rejected", b"application.exit"),
        }
        return (code, phase, lifecycle, command) in rows
    if owner == b"project_storage":
        return (
            code in {
                b"document_invalid_path",
                b"document_target_exists",
                b"document_source_not_file",
                b"document_access_denied",
                b"document_invalid_json",
                b"document_schema_unsupported",
                b"document_project_invalid",
                b"document_temp_create_failed",
                b"document_write_failed",
                b"document_verify_failed",
                b"document_disk_full",
                b"document_permission_denied",
                b"document_sharing_violation",
                b"document_replace_failed",
                b"document_atomic_publish_unsupported",
            }
            and phase in {
                b"load", b"round_trip", b"temp_create", b"write", b"flush",
                b"verify", b"publish", b"cleanup",
            }
            and lifecycle in {b"rejected", b"pending"}
            and command in _G2B_COMMANDS
            and (
                phase == b"load" and command == b"document.open"
                or phase != b"load"
                and command in {
                    b"document.save",
                    b"document.save_as",
                    b"document.close",
                    b"application.exit",
                }
            )
        )
    if owner == b"project_format":
        return (
            code in {
                b"project_format_invalid_json",
                b"project_format_unsupported_schema",
                b"project_format_missing_field",
                b"project_format_unknown_field",
                b"project_format_invalid_field",
                b"project_format_reference_error",
                b"project_format_model_invalid",
            }
            and phase == b"loading"
            and lifecycle == b"rejected"
            and command == b"document.open"
        )
    return (
        owner == b"project_session"
        and code == b"project_session_publication_plan_mismatch"
        and lifecycle == b"pending"
        and (
            phase == b"close_save_prepublication" and command == b"document.close"
            or phase == b"exit_save_prepublication" and command == b"application.exit"
        )
    )


def _validate_g2b_correlations(
    fields: dict[bytes, bytes],
    *,
    operation: bool,
) -> bool:
    for key in (b"invocation", b"workspace"):
        if not _is_entry_identity(fields[key], allow_sentinel=False):
            return False
    optional_identity_keys = (
        b"operation",
        b"continuation",
        b"tab",
        b"session",
        b"runtime",
        b"project",
    )
    if any(not _is_entry_identity(fields[key]) for key in optional_identity_keys):
        return False
    revision_keys = (
        b"tab_revision",
        b"session_revision",
        b"runtime_revision",
        b"runtime_generation",
        b"project_revision",
    )
    if any(not _is_entry_revision(fields[key]) for key in revision_keys):
        return False
    target_values = [
        fields[key]
        for key in (
            b"tab", b"tab_revision", b"session", b"session_revision",
            b"runtime", b"runtime_revision", b"runtime_generation",
            b"project", b"project_revision",
        )
    ]
    target_empty = all(value == b"-" for value in target_values)
    target_complete = all(value != b"-" for value in target_values)
    if not target_empty and not target_complete:
        return False
    command = fields[b"command"]
    code = fields[b"code"]
    if operation:
        if fields[b"continuation"] != b"-" and not _is_entry_identity(fields[b"continuation"]):
            return False
        if fields[b"owner"] == b"workspace" and code in {
            b"workspace_path_invalid",
            b"workspace_exit_plan_invalid",
        } and not target_empty:
            return False
        if command in {b"document.new", b"document.open"} and not target_empty:
            return False
        if command in {b"document.save", b"document.save_as", b"document.close"} and not target_complete:
            return False
        if command == b"application.exit" and fields[b"owner"] in {b"project_storage", b"project_session"} and not target_complete:
            return False
        if fields[b"operation"] == b"-" and not (
            fields[b"owner"] == b"workspace"
            and fields[b"code"] == b"workspace_path_identity_unavailable"
            and command == b"document.save_as"
        ):
            return False
        return True
    if code in {
        b"workspace_active_task_terminal_failed",
        b"workspace_close_teardown_retry_failed",
    } and not target_complete:
        return False
    return True


def _is_entry_identity(value: bytes, *, allow_sentinel: bool = True) -> bool:
    if allow_sentinel and value == b"-":
        return True
    return bool(value) and all(33 <= byte <= 126 for byte in value)


def _is_preview_frame_filename(value: bytes) -> bool:
    """Allow filtered ASCII paths to retain internal spaces without new fields."""

    return bool(value) and value[0] != 32 and value[-1] != 32 and all(
        33 <= byte <= 126 or byte == 32
        for byte in value
    ) and b"=" not in value


def _is_entry_revision(value: bytes) -> bool:
    return value == b"-" or _is_nonnegative_decimal(value)


def _is_positive_decimal(value: bytes) -> bool:
    return value.isdigit() and int(value) > 0


def _is_nonnegative_decimal(value: bytes) -> bool:
    return value.isdigit() and (value == b"0" or not value.startswith(b"0"))


def _is_workspace_caught_body(lines: list[bytes], exception: bytes) -> bool:
    chain_count = 0
    frame_count = 0
    first_exception: bytes | None = None
    section = "chain"
    truncations: set[bytes] = set()
    for line in lines[1:]:
        if line.startswith(b"workspace-chain "):
            if section != "chain" or chain_count >= 12:
                return False
            fields = line.split(b" ")
            if len(fields) != 4:
                return False
            index_key, separator, index_value = fields[1].partition(b"=")
            relation_key, relation_separator, relation = fields[2].partition(b"=")
            exception_key, exception_separator, exception_value = fields[3].partition(b"=")
            if (
                index_key != b"index" or not separator or not index_value.isdigit()
                or int(index_value) != chain_count + 1
                or relation_key != b"relation" or not relation_separator
                or exception_key != b"exception" or not exception_separator
                or not _is_entry_identity(exception_value, allow_sentinel=False)
            ):
                return False
            if chain_count == 0:
                if relation != b"root":
                    return False
                first_exception = exception_value
            elif relation not in {b"cause", b"context"}:
                return False
            chain_count += 1
            continue
        if line.startswith(b"workspace-frame "):
            if chain_count == 0 or section == "truncation" or frame_count >= 12:
                return False
            section = "frame"
            rest = line[len(b"workspace-frame ") :]
            index, separator, rest = rest.partition(b" file=")
            if separator != b" file=" or not index.startswith(b"index="):
                return False
            index_value = index.partition(b"=")[2]
            if not index_value.isdigit() or int(index_value) != frame_count + 1:
                return False
            filename, separator, rest = rest.partition(b" function=")
            if separator != b" function=" or not _is_entry_identity(filename, allow_sentinel=False):
                return False
            function, separator, line_number = rest.partition(b" line=")
            if separator != b" line=" or not _is_entry_identity(function, allow_sentinel=False) or not _is_nonnegative_decimal(line_number):
                return False
            frame_count += 1
            continue
        if line.startswith(b"truncated="):
            if chain_count == 0:
                return False
            section = "truncation"
            reason = line.partition(b"=")[2]
            if reason not in _G2B_CAUGHT_TRUNCATIONS or reason in truncations:
                return False
            truncations.add(reason)
            continue
        return False
    return 1 <= chain_count <= 12 and frame_count <= 12 and first_exception == exception


def _is_debug_projection(projection: bytes) -> bool:
    return (
        _is_lifecycle_projection(projection)
        or _is_fatal_projection(projection)
        or _is_media_projection(projection)
        or _is_media_import_projection(projection)
        or _is_media_drop_projection(projection)
        or _is_preview_projection(projection)
        or _is_export_projection(projection)
        or _is_export_backend_projection(projection)
        or _is_timeline_renderer_projection(projection)
        or _is_qt_theme_projection(projection)
        or _is_preview_playback_projection(projection)
        or _is_workspace_projection(projection)
    )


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
    application_version: str,
) -> int:
    application = importlib.import_module("movix.ui.qt.application")
    return application.main(
        argv,
        _bootstrap_handoff=bootstrap_handoff,
        _application_version=application_version,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the sole launcher argv and delegate once to Qt composition."""

    arguments = sys.argv[1:] if argv is None else list(argv)
    try:
        parsed = _parse_args(arguments)
    except _ArgumentParseExit as error:
        return error.code

    if not parsed.debug:
        return _delegate_to_qt(arguments, None, __version__)

    terminal_capability = _establish_debug_terminal()
    if terminal_capability is None:
        return 1
    forwarded_argv = _remove_debug_options(arguments)
    return _delegate_to_qt(
        forwarded_argv,
        _BootstrapHandoff(terminal_capability),
        __version__,
    )


if __name__ == "__main__":
    raise SystemExit(main())
