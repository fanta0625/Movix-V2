"""Private application-local Diagnostics file runtime.

The runtime deliberately owns only local, redacted file output.  It has no
Project, Workspace, Qt, terminal, or network dependency.
"""

from __future__ import annotations

import ctypes
import errno
import os
import platform
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from pathlib import Path
from traceback import extract_tb
from types import TracebackType
from uuid import uuid4

from movix import __version__


_ACTIVE_LOG_NAME = "movix.log"
_HISTORY_LOG_PREFIX = "movix-history-"
_MAX_ACTIVE_LOG_BYTES = 10 * 1024 * 1024
_MAX_TOTAL_LOG_BYTES = 200 * 1024 * 1024
_MAX_HISTORY_LOGS = 20
_MAX_HISTORY_AGE = timedelta(days=30)
_MAX_FATAL_STACK_FRAMES = 12
_MAX_FATAL_VALUE_CHARACTERS = 240

_SECRET_ASSIGNMENT = re.compile(
    r"(?i)\b(?P<name>api[_-]?key|access[_-]?token|refresh[_-]?token|token|"
    r"secret|password|passwd|credential|authorization|cookie)\b\s*"
    r"(?:=|:)\s*(?:bearer\s+)?(?:\"[^\"]*\"|'[^']*'|[^\s,;]+)"
)
_BEARER_TOKEN = re.compile(r"(?i)\bbearer\s+[a-z0-9._~+/-]+=*")
_SENSITIVE_WORD = re.compile(
    r"(?i)\b[a-z0-9_-]*(?:secret|token|password|credential)[a-z0-9_-]*\b"
)
_WINDOWS_PATH = re.compile(r"(?i)(?:[a-z]:[\\/]|\\\\)[^\s,;\]\[(){}<>\"']+")
_POSIX_HOME_PATH = re.compile(r"/(?:users|home)/[^\s,;\]\[(){}<>\"']+")


class _Guid(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_ulong),
        ("data2", ctypes.c_ushort),
        ("data3", ctypes.c_ushort),
        ("data4", ctypes.c_ubyte * 8),
    ]


_FOLDERID_LOCAL_APP_DATA = _Guid(
    0xF1B32785,
    0x6FBA,
    0x4FCF,
    (ctypes.c_ubyte * 8)(0x9D, 0x55, 0x7B, 0x8E, 0x7F, 0x15, 0x70, 0x91),
)

_PWSTR = ctypes.POINTER(ctypes.c_wchar)
_APPMODEL_ERROR_NO_PACKAGE = 15700
_ERROR_INSUFFICIENT_BUFFER = 122
_KF_FLAG_RETURN_FILTER_REDIRECTION_TARGET = 0x00040000


class _LocalDataProviderError(OSError):
    def __init__(self, category: str) -> None:
        super().__init__(category)
        self.category = category


class _LifecycleEvent(Enum):
    RUNTIME_STARTED = "runtime_started"
    RUNTIME_STOPPED = "runtime_stopped"


@dataclass(frozen=True, slots=True)
class _FatalExceptionInput:
    """Private, structured input accepted only from the Qt fatal bridge."""

    exception_type: type[BaseException]
    traceback: TracebackType | None


@dataclass(frozen=True, slots=True)
class _DiagnosticsProductSnapshot:
    """Product-safe values consumed by the private Qt Diagnostics view."""

    observed_at: str
    application_version: str
    build: str
    platform: str
    capabilities: tuple[tuple[str, str], ...]
    errors: tuple[str, ...]
    tasks: tuple[str, ...]
    recovery_status: str
    log_status: str
    disk_status: str
    path_status: str


@dataclass(frozen=True, slots=True)
class _DiagnosticsCopyPayload:
    """One independently generated, already-redacted Copy Summary payload."""

    text: str
    categories: tuple[str, ...]
    owner: str
    path_depth: str


@dataclass(frozen=True, slots=True)
class _DiagnosticsDetailsProjection:
    """Details-only values; these never participate in Copy Summary generation."""

    items: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class _DiagnosticsDirectoryObservation:
    """Private directory fact used by the view without exposing raw errors."""

    path: Path | None
    exists: bool
    has_logs: bool
    failure_category: str | None


class LocalDiagnosticsRuntime:
    """Own the private, redacted application-local file sink for one run."""

    def __init__(self, *, _terminal_capability: object | None = None) -> None:
        self._active_log_path: Path | None = None
        self._closed = False
        self._degraded_reason: str | None = None
        self._event_ordinal = 0
        self._log_directory: Path | None = None
        self._run_id = uuid4().hex
        self._terminal_capability = _terminal_capability

    @classmethod
    def start(
        cls,
        *,
        _terminal_capability: object | None = None,
    ) -> LocalDiagnosticsRuntime:
        runtime = cls(_terminal_capability=_terminal_capability)
        if runtime._terminal_capability is not None:
            runtime._terminal_capability._bind_runtime()
        runtime._start_file_sink()
        runtime._record_lifecycle(_LifecycleEvent.RUNTIME_STARTED)
        return runtime

    @property
    def active_log_path(self) -> Path | None:
        return self._active_log_path

    @property
    def degraded_reason(self) -> str | None:
        return self._degraded_reason

    @property
    def log_directory(self) -> Path | None:
        return self._log_directory

    @property
    def logging_degraded(self) -> bool:
        return self._degraded_reason is not None

    def _product_snapshot(self) -> _DiagnosticsProductSnapshot:
        """Return the current default-view projection without reading log files."""

        try:
            directory = self._log_directory_observation()
        except OSError as error:
            directory = _DiagnosticsDirectoryObservation(
                self._log_directory,
                False,
                False,
                _directory_failure_category(error),
            )
        log_status = _directory_status_text(directory)
        path_status = "Available" if directory.exists and directory.failure_category is None else "Unavailable"
        return _DiagnosticsProductSnapshot(
            observed_at=_utc_now().isoformat(timespec="seconds"),
            application_version=_safe_product_value(__version__),
            build=_safe_product_value(__version__),
            platform=_platform_description(),
            capabilities=(
                ("Local diagnostics runtime", "Available"),
                ("Redaction", "Available"),
                ("Local log file", log_status),
                ("Network upload", "Not provided"),
            ),
            errors=("No current error recorded.",),
            tasks=("No active or recent task summary.",),
            recovery_status="No recovery status available.",
            log_status=log_status,
            disk_status="Not collected.",
            path_status=path_status,
        )

    def _copy_summary_payload(self) -> _DiagnosticsCopyPayload:
        """Build a fresh product-redacted text payload for one explicit Copy."""

        snapshot = self._product_snapshot()
        lines = [
            "Movix Diagnostics Summary",
            f"Application version: {_safe_product_value(snapshot.application_version)}",
            f"Build: {_safe_product_value(snapshot.build)}",
            f"Platform: {_safe_product_value(snapshot.platform)}",
            f"Observed: {_safe_product_value(snapshot.observed_at)}",
            "Capabilities:",
        ]
        lines.extend(
            f"- {_safe_product_value(name)}: {_safe_product_value(value)}"
            for name, value in snapshot.capabilities
        )
        lines.extend(
            (
                "Errors:",
                *(
                    f"- {_safe_product_value(value)}"
                    for value in snapshot.errors
                ),
                "Tasks:",
                *(
                    f"- {_safe_product_value(value)}"
                    for value in snapshot.tasks
                ),
                f"Recovery: {_safe_product_value(snapshot.recovery_status)}",
                f"Log: {_safe_product_value(snapshot.log_status)}",
                f"Disk: {_safe_product_value(snapshot.disk_status)}",
                f"Path: {_safe_product_value(snapshot.path_status)}",
                "Data categories: version/platform, capabilities, stable errors, task/disk state, time.",
                "Owner: application-global.",
                "Path depth: none; file names, AI intent, service errors and Project fragments: none.",
            )
        )
        text = "\n".join(_safe_product_value(line) for line in lines)
        return _DiagnosticsCopyPayload(
            text=text,
            categories=(
                "version/platform",
                "capabilities",
                "stable errors",
                "task/disk state",
                "time",
            ),
            owner="application-global",
            path_depth="none",
        )

    def _details_projection(self) -> _DiagnosticsDetailsProjection:
        """Return the separately authorized, current-session Details projection."""

        directory = self._log_directory
        if directory is None:
            path = "Unavailable"
        else:
            path = _redact_event(str(directory), redact_paths=False)
        try:
            observation = self._log_directory_observation()
        except OSError as error:
            observation = _DiagnosticsDirectoryObservation(
                directory,
                False,
                False,
                _directory_failure_category(error),
            )
        logging_state = _directory_status_text(observation)
        degraded_reason = (
            "None"
            if observation.failure_category is None
            and self._degraded_reason is None
            else _safe_category(
                observation.failure_category
                or self._degraded_reason
                or "directory_unavailable"
            )
        )
        return _DiagnosticsDetailsProjection(
            items=(
                ("Log directory", path),
                ("Logging state", logging_state),
                ("Degraded reason", degraded_reason),
            )
        )

    def _log_directory_for_open(self) -> Path:
        """Return the verified path owned by this runtime, without fallback."""

        observation = self._log_directory_observation(
            repair_missing=True,
            verify_writable=True,
        )
        if observation.failure_category is not None or observation.path is None:
            raise _directory_failure_error(
                observation.failure_category or "directory_unavailable"
            )
        return observation.path

    def _log_directory_observation_for_open(self) -> _DiagnosticsDirectoryObservation:
        """Return the verified path and log presence for one Open action."""

        return self._log_directory_observation(
            repair_missing=True,
            verify_writable=True,
        )

    def _log_directory_observation(
        self,
        *,
        repair_missing: bool = False,
        verify_writable: bool = False,
    ) -> _DiagnosticsDirectoryObservation:
        directory = self._log_directory
        if directory is None:
            return _DiagnosticsDirectoryObservation(
                None,
                False,
                False,
                _stable_directory_failure(self._degraded_reason),
            )

        exists = False
        try:
            if not directory.is_absolute():
                raise OSError(errno.EINVAL, "directory is not absolute")
            if directory.is_symlink():
                raise OSError(errno.ELOOP, "directory was replaced")
            exists = directory.exists()
            recreated = False
            if not exists:
                if not repair_missing:
                    return _DiagnosticsDirectoryObservation(
                        directory,
                        False,
                        False,
                        "directory_missing",
                    )
                directory.mkdir(parents=True, exist_ok=True)
                recreated = True
                exists = True
            if directory.is_symlink():
                raise OSError(errno.ELOOP, "directory was replaced")
            if not directory.is_dir():
                raise OSError(errno.ENOTDIR, "directory is unavailable")
            if verify_writable or recreated:
                _probe_log_directory(directory)
            return _DiagnosticsDirectoryObservation(
                directory,
                True,
                _contains_movix_logs(directory),
                None,
            )
        except OSError as error:
            return _DiagnosticsDirectoryObservation(
                directory,
                exists,
                False,
                _directory_failure_category(error),
            )

    def close(self) -> None:
        if self._closed:
            return
        self._record_lifecycle(_LifecycleEvent.RUNTIME_STOPPED)
        self._closed = True

    def _record_lifecycle(self, event: _LifecycleEvent) -> None:
        """Append one whitelisted lifecycle observation when the sink is healthy."""

        if type(event) is not _LifecycleEvent:
            raise TypeError("event must be a local diagnostics lifecycle event")

        if self._closed:
            return

        self._event_ordinal += 1
        timestamp = _utc_now().isoformat(timespec="milliseconds")
        redacted_event = _redact_event(
            f"run={self._run_id} ordinal={self._event_ordinal} "
            f"time={timestamp} source=application event={event.value}"
        )
        if any(
            ord(character) < 32 or 127 <= ord(character) <= 159
            for character in redacted_event
        ):
            return
        line = f"{redacted_event}\n".encode("utf-8")

        if self._terminal_capability is not None:
            self._terminal_capability._write_lifecycle_projection(line)

        if self.logging_degraded:
            return

        try:
            active_log_path = self._require_active_log_path()
            if not active_log_path.exists():
                self._create_active_log()
            if (
                active_log_path.stat().st_size
                and active_log_path.stat().st_size + len(line) > _MAX_ACTIVE_LOG_BYTES
            ):
                self._rotate_active_log()
            with active_log_path.open("ab") as log_file:
                log_file.write(line)
                log_file.flush()
                os.fsync(log_file.fileno())
            self._enforce_retention()
        except OSError as error:
            self._mark_degraded(_reason_from_error(error))

    def _record_fatal_exception(self, fatal_input: _FatalExceptionInput) -> None:
        """Deliver one redacted, bounded fatal projection to each live sink."""

        if type(fatal_input) is not _FatalExceptionInput:
            raise TypeError("fatal input must be a private fatal exception input")
        if self._closed:
            return

        self._event_ordinal += 1
        timestamp = _utc_now().isoformat(timespec="milliseconds")
        file_projection, terminal_projection = _fatal_projections(
            run_id=self._run_id,
            ordinal=self._event_ordinal,
            timestamp=timestamp,
            fatal_input=fatal_input,
        )

        # A8 terminal loss exits the process itself and therefore wins over file I/O.
        if self._terminal_capability is not None:
            self._terminal_capability._write_fatal_projection(terminal_projection)

        if self.logging_degraded:
            return

        try:
            active_log_path = self._require_active_log_path()
            if not active_log_path.exists():
                self._create_active_log()
            if (
                active_log_path.stat().st_size
                and active_log_path.stat().st_size + len(file_projection)
                > _MAX_ACTIVE_LOG_BYTES
            ):
                self._rotate_active_log()
            with active_log_path.open("ab") as log_file:
                log_file.write(file_projection)
                log_file.flush()
                os.fsync(log_file.fileno())
            self._enforce_retention()
        except OSError as error:
            self._mark_degraded(_reason_from_error(error))

    def _start_file_sink(self) -> None:
        try:
            directory = _resolve_log_directory()
            self._log_directory = directory
            self._active_log_path = directory / _ACTIVE_LOG_NAME
            if self._active_log_path.exists():
                self._archive_previous_active_log()
            else:
                self._create_active_log()
            self._enforce_retention()
        except (OSError, ValueError, TypeError) as error:
            self._mark_degraded(_reason_from_error(error))

    def _rotate_active_log(self) -> None:
        active_log_path = self._require_active_log_path()
        if active_log_path.exists():
            if not active_log_path.is_file():
                raise OSError(errno.EISDIR, "active log path is not a file")
            active_log_path.replace(self._next_history_log_path("rotated"))
        self._create_active_log()
        self._enforce_retention()

    def _archive_previous_active_log(self) -> None:
        active_log_path = self._require_active_log_path()
        if not active_log_path.is_file():
            raise OSError(errno.EISDIR, "active log path is not a file")
        status = "complete" if self._has_clean_shutdown(active_log_path) else "partial"
        active_log_path.replace(self._next_history_log_path(status))
        self._create_active_log()
        self._enforce_retention()

    def _create_active_log(self) -> None:
        active_log_path = self._require_active_log_path()
        with active_log_path.open("ab") as log_file:
            log_file.flush()
            os.fsync(log_file.fileno())

    def _enforce_retention(self) -> None:
        directory = self._require_log_directory()
        now = _utc_now()
        for history_path in self._history_log_paths():
            modified_at = datetime.fromtimestamp(history_path.stat().st_mtime, tz=UTC)
            if now - modified_at > _MAX_HISTORY_AGE:
                history_path.unlink()

        histories = self._history_log_paths()
        while len(histories) > _MAX_HISTORY_LOGS:
            histories.pop(0).unlink()

        active_log_path = self._require_active_log_path()
        total_size = active_log_path.stat().st_size + sum(
            history_path.stat().st_size for history_path in histories
        )
        while total_size > _MAX_TOTAL_LOG_BYTES and histories:
            oldest = histories.pop(0)
            total_size -= oldest.stat().st_size
            oldest.unlink()

        if not directory.is_dir():
            raise OSError(errno.ENOENT, "log directory is unavailable")

    def _history_log_paths(self) -> list[Path]:
        directory = self._require_log_directory()
        histories = [
            path
            for path in directory.iterdir()
            if path.is_file()
            and path.name.startswith(_HISTORY_LOG_PREFIX)
            and path.suffix == ".log"
        ]
        return sorted(histories, key=lambda path: (path.stat().st_mtime, path.name))

    def _next_history_log_path(self, status: str) -> Path:
        directory = self._require_log_directory()
        timestamp = _utc_now().strftime("%Y%m%dT%H%M%S%fZ")
        return directory / f"{_HISTORY_LOG_PREFIX}{status}-{timestamp}-{uuid4().hex}.log"

    @staticmethod
    def _has_clean_shutdown(active_log_path: Path) -> bool:
        with active_log_path.open("rb") as log_file:
            log_file.seek(max(0, active_log_path.stat().st_size - 1024))
            tail = log_file.read()
        return tail.rstrip().endswith(b"event=runtime_stopped")

    def _require_active_log_path(self) -> Path:
        if self._active_log_path is None:
            raise OSError(errno.ENOENT, "active log path is unavailable")
        return self._active_log_path

    def _require_log_directory(self) -> Path:
        if self._log_directory is None:
            raise OSError(errno.ENOENT, "log directory is unavailable")
        return self._log_directory

    def _mark_degraded(self, reason: str) -> None:
        if self._degraded_reason is None:
            self._degraded_reason = reason


def create_local_diagnostics_runtime(
    *,
    _terminal_capability: object | None = None,
) -> LocalDiagnosticsRuntime:
    """Create the private runtime consumed by the sole Qt composition root."""

    return LocalDiagnosticsRuntime.start(_terminal_capability=_terminal_capability)


def _resolve_log_directory() -> Path:
    root = _resolve_local_app_data_root()
    application_directory = root / "Movix"
    directory = application_directory / "Logs"
    if not directory.is_absolute():
        raise OSError(errno.EINVAL, "local app-data directory is not absolute")
    if root.is_symlink() or application_directory.is_symlink() or directory.is_symlink():
        raise OSError(errno.ELOOP, "local app-data directory was replaced")
    directory.mkdir(parents=True, exist_ok=True)
    if directory.is_symlink() or not directory.is_dir():
        raise OSError(errno.ENOTDIR, "local app-data path is not a directory")
    _probe_log_directory(directory)
    return directory


def _resolve_local_app_data_root() -> Path:
    if sys.platform != "win32":
        raise OSError(errno.ENOSYS, "FOLDERID_LocalAppData is only available on Windows")

    windll = getattr(ctypes, "windll", None)
    kernel32 = getattr(windll, "kernel32", None)
    get_current_package_family_name = getattr(
        kernel32,
        "GetCurrentPackageFamilyName",
        None,
    )
    if get_current_package_family_name is None:
        raise _LocalDataProviderError("package_identity_unavailable")
    try:
        get_current_package_family_name.argtypes = [
            ctypes.POINTER(ctypes.c_uint32),
            _PWSTR,
        ]
        get_current_package_family_name.restype = ctypes.c_long
    except (AttributeError, TypeError) as error:
        raise _LocalDataProviderError("package_identity_unavailable") from error

    package_name_length = ctypes.c_uint32(0)
    try:
        identity_result = int(
            get_current_package_family_name(
                ctypes.byref(package_name_length),
                None,
            )
        )
    except OSError as error:
        raise _LocalDataProviderError("package_identity_unavailable") from error

    if identity_result == _APPMODEL_ERROR_NO_PACKAGE:
        known_folder_flags = 0
        known_folder_failure = "known_folder_unavailable"
    elif identity_result == _ERROR_INSUFFICIENT_BUFFER:
        known_folder_flags = _KF_FLAG_RETURN_FILTER_REDIRECTION_TARGET
        known_folder_failure = "package_redirection_target_unavailable"
    else:
        raise _LocalDataProviderError("package_identity_unavailable")

    shell32 = getattr(windll, "shell32", None)
    ole32 = getattr(windll, "ole32", None)
    get_known_folder_path = getattr(shell32, "SHGetKnownFolderPath", None)
    co_task_mem_free = getattr(ole32, "CoTaskMemFree", None)
    if get_known_folder_path is None or co_task_mem_free is None:
        raise _LocalDataProviderError(known_folder_failure)
    try:
        get_known_folder_path.argtypes = [
            ctypes.POINTER(_Guid),
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.POINTER(_PWSTR),
        ]
        get_known_folder_path.restype = ctypes.c_long
        co_task_mem_free.argtypes = [ctypes.c_void_p]
        co_task_mem_free.restype = None
    except (AttributeError, TypeError) as error:
        raise _LocalDataProviderError(known_folder_failure) from error

    path_pointer = _PWSTR()
    try:
        try:
            result = int(
                get_known_folder_path(
                    ctypes.byref(_FOLDERID_LOCAL_APP_DATA),
                    known_folder_flags,
                    None,
                    ctypes.byref(path_pointer),
                )
            )
        except OSError as error:
            raise _LocalDataProviderError(known_folder_failure) from error
        if result != 0 or not bool(path_pointer):
            raise _LocalDataProviderError(known_folder_failure)
        try:
            root = ctypes.wstring_at(path_pointer)
        except (OSError, ValueError) as error:
            raise _LocalDataProviderError(known_folder_failure) from error
        if not root:
            raise _LocalDataProviderError(known_folder_failure)
        return Path(root)
    finally:
        if bool(path_pointer):
            try:
                co_task_mem_free(ctypes.cast(path_pointer, ctypes.c_void_p))
            except OSError as error:
                raise _LocalDataProviderError(known_folder_failure) from error


def _probe_log_directory(directory: Path) -> None:
    probe_path = directory / f".movix-log-probe-{uuid4().hex}"
    try:
        with probe_path.open("xb") as probe_file:
            probe_file.write(_redact_event("movix directory write probe").encode("utf-8"))
            probe_file.flush()
            os.fsync(probe_file.fileno())
    finally:
        if probe_path.exists():
            probe_path.unlink()


def _redact_event(value: str, *, redact_paths: bool = True) -> str:
    """Return the sole sink-safe projection for every local file write."""

    redacted = _SECRET_ASSIGNMENT.sub(
        lambda match: f"{match.group('name')}=[REDACTED]",
        value,
    )
    redacted = _BEARER_TOKEN.sub("Bearer [REDACTED]", redacted)
    if redact_paths:
        redacted = _WINDOWS_PATH.sub("[PATH]", redacted)
        redacted = _POSIX_HOME_PATH.sub("[PATH]", redacted)
    return _SENSITIVE_WORD.sub("[REDACTED]", redacted)


def _fatal_projections(
    *,
    run_id: str,
    ordinal: int,
    timestamp: str,
    fatal_input: _FatalExceptionInput,
) -> tuple[bytes, bytes]:
    exception_name = _bounded_fatal_value(fatal_input.exception_type.__name__)
    header = (
        f"fatal run={run_id} ordinal={ordinal} time={timestamp} "
        f"source=qt category=unknown exception={exception_name}"
    )
    file_lines = [header]
    terminal_lines = [header]
    for index, frame in enumerate(extract_tb(fatal_input.traceback)[-_MAX_FATAL_STACK_FRAMES:], start=1):
        source_filename = _safe_stack_filename(frame.filename)
        file_name = _bounded_fatal_value(_file_name_only(source_filename))
        terminal_file_name = _bounded_fatal_value(source_filename, redact_paths=False)
        function_name = _bounded_fatal_value(frame.name)
        file_lines.append(
            f"fatal-frame index={index} file={file_name} "
            f"function={function_name} line={frame.lineno}"
        )
        terminal_lines.append(
            f"fatal-frame index={index} file={terminal_file_name} "
            f"function={function_name} line={frame.lineno}"
        )
    return (
        ("\n".join(file_lines) + "\n").encode("ascii", "strict"),
        ("\n".join(terminal_lines) + "\n").encode("ascii", "strict"),
    )


def _file_name_only(filename: str) -> str:
    return filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]


def _safe_stack_filename(filename: str) -> str:
    if filename.startswith("<") and filename.endswith(">"):
        return filename
    normalized = filename.replace("\\", "/")
    if normalized.lower().endswith((".py", ".pyw")):
        return filename
    return "[SOURCE]"


def _bounded_fatal_value(value: str, *, redact_paths: bool = True) -> str:
    redacted = _redact_event(value, redact_paths=redact_paths)
    control_filtered = "".join(
        "_" if ord(character) < 32 or 127 <= ord(character) <= 159 else character
        for character in redacted
    )
    ascii_value = control_filtered.encode("ascii", "backslashreplace").decode("ascii")
    return ascii_value[:_MAX_FATAL_VALUE_CHARACTERS]


def _reason_from_error(error: BaseException) -> str:
    if isinstance(error, _LocalDataProviderError):
        return error.category
    if isinstance(error, PermissionError):
        return "permission_denied"
    if isinstance(error, OSError) and error.errno in (errno.EACCES, errno.EPERM):
        return "permission_denied"
    if isinstance(error, FileNotFoundError):
        return "directory_missing"
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return "disk_full"
    if isinstance(error, OSError) and error.errno == errno.ELOOP:
        return "directory_replaced"
    if isinstance(error, OSError) and error.errno == errno.ENOTDIR:
        return "directory_unavailable"
    if isinstance(error, OSError) and error.errno == errno.EISDIR:
        return "active_log_unavailable"
    return "directory_unavailable"


def _directory_failure_category(error: OSError) -> str:
    category = _reason_from_error(error)
    if category in {
        "directory_missing",
        "permission_denied",
        "disk_full",
        "directory_replaced",
        "directory_unavailable",
        "package_identity_unavailable",
        "known_folder_unavailable",
        "package_redirection_target_unavailable",
    }:
        return category
    return "directory_unavailable"


def _stable_directory_failure(value: object | None) -> str:
    if value in {
        "directory_missing",
        "permission_denied",
        "disk_full",
        "directory_replaced",
        "directory_unavailable",
        "package_identity_unavailable",
        "known_folder_unavailable",
        "package_redirection_target_unavailable",
    }:
        return str(value)
    return "directory_unavailable"


def _directory_failure_error(category: str) -> OSError:
    error_numbers = {
        "directory_missing": errno.ENOENT,
        "permission_denied": errno.EACCES,
        "disk_full": errno.ENOSPC,
        "directory_replaced": errno.ELOOP,
        "directory_unavailable": errno.ENOTDIR,
        "package_identity_unavailable": errno.ENOSYS,
        "known_folder_unavailable": errno.ENOENT,
        "package_redirection_target_unavailable": errno.ENOENT,
    }
    stable_category = _stable_directory_failure(category)
    return OSError(error_numbers[stable_category], stable_category)


def _directory_status_text(observation: _DiagnosticsDirectoryObservation) -> str:
    if observation.failure_category is not None:
        if observation.failure_category == "directory_missing":
            return "No log directory yet."
        return f"Unavailable: {_safe_category(observation.failure_category)}"
    if not observation.exists:
        return "No log directory yet."
    if observation.has_logs:
        return "Available; logs present."
    return "Available; no logs yet."


def _contains_movix_logs(directory: Path) -> bool:
    return any(
        path.is_file()
        and (
            path.name == _ACTIVE_LOG_NAME
            or (
                path.name.startswith(_HISTORY_LOG_PREFIX)
                and path.suffix == ".log"
            )
        )
        for path in directory.iterdir()
    )


def _safe_category(value: object) -> str:
    return _safe_product_value(str(value).replace(" ", "_"))


def _safe_product_value(value: object) -> str:
    redacted = _redact_event(str(value))
    return "".join(
        "_" if ord(character) < 32 or 127 <= ord(character) <= 159 else character
        for character in redacted
    )


def _platform_description() -> str:
    values = [platform.system(), platform.release(), platform.machine()]
    return _safe_product_value(" ".join(value for value in values if value) or sys.platform)


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)
