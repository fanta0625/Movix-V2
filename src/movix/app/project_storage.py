from __future__ import annotations

import errno
import hashlib
import json
import os
from dataclasses import dataclass, replace
from enum import Enum
from os import PathLike
from pathlib import Path
from tempfile import mkstemp
from typing import Mapping, Protocol

from movix.core import CoreError, ErrorCode, Project

from .project_snapshot import ProjectSnapshot, create_project_snapshot


class ProjectStoragePhase(str, Enum):
    LOAD = "load"
    ROUND_TRIP = "round_trip"
    TEMP_CREATE = "temp_create"
    WRITE = "write"
    FLUSH = "flush"
    VERIFY = "verify"
    PUBLISH = "publish"
    CLEANUP = "cleanup"


class ProjectStorageErrorCode(str, Enum):
    INVALID_PATH = "document_invalid_path"
    TARGET_EXISTS = "document_target_exists"
    SOURCE_NOT_FILE = "document_source_not_file"
    ACCESS_DENIED = "document_access_denied"
    INVALID_JSON = "document_invalid_json"
    SCHEMA_UNSUPPORTED = "document_schema_unsupported"
    PROJECT_INVALID = "document_project_invalid"
    TEMP_CREATE_FAILED = "document_temp_create_failed"
    WRITE_FAILED = "document_write_failed"
    VERIFY_FAILED = "document_verify_failed"
    DISK_FULL = "document_disk_full"
    PERMISSION_DENIED = "document_permission_denied"
    SHARING_VIOLATION = "document_sharing_violation"
    REPLACE_FAILED = "document_replace_failed"
    ATOMIC_PUBLISH_UNSUPPORTED = "document_atomic_publish_unsupported"


class ProjectPublicationMethod(str, Enum):
    ATOMIC_REPLACE = "atomic_replace"
    ATOMIC_RENAME_NO_CLOBBER = "atomic_rename_no_clobber"
    ATOMIC_HARD_LINK_NO_CLOBBER = "atomic_hard_link_no_clobber"
    FAKE_ATOMIC_REPLACE = "fake_atomic_replace"
    FAKE_ATOMIC_NO_CLOBBER = "fake_atomic_no_clobber"


class ProjectDurability(str, Enum):
    FILE_DATA_SYNCED = "file_data_synced"
    DIRECTORY_ENTRY_SYNCED = "directory_entry_synced"
    PLATFORM_UNDECLARED = "platform_undeclared"
    SIMULATED = "simulated"


@dataclass(frozen=True, slots=True)
class ProjectStorageDiagnostic:
    code: str
    message: str
    phase: ProjectStoragePhase
    path: Path | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, str) or not self.code:
            raise ValueError("ProjectStorageDiagnostic code must be non-empty")
        if not isinstance(self.message, str):
            raise TypeError("ProjectStorageDiagnostic message must be a string")
        if not isinstance(self.phase, ProjectStoragePhase):
            raise TypeError("ProjectStorageDiagnostic phase is invalid")
        if self.path is not None and not isinstance(self.path, Path):
            object.__setattr__(self, "path", Path(self.path))


ProjectStorageErrorDetails = tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class ProjectStorageError(Exception):
    code: ProjectStorageErrorCode
    message: str
    phase: ProjectStoragePhase
    operation_id: str
    path: Path | None = None
    cause_code: str | None = None
    cause_path: str | None = None
    details: ProjectStorageErrorDetails = ()
    diagnostics: tuple[ProjectStorageDiagnostic, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, ProjectStorageErrorCode):
            raise TypeError("ProjectStorageError code is invalid")
        if not isinstance(self.message, str):
            raise TypeError("ProjectStorageError message must be a string")
        if not isinstance(self.phase, ProjectStoragePhase):
            raise TypeError("ProjectStorageError phase is invalid")
        _validate_operation_id(self.operation_id)
        if self.path is not None and not isinstance(self.path, Path):
            object.__setattr__(self, "path", Path(self.path))
        pairs = tuple(tuple(pair) for pair in self.details)
        if any(
            len(pair) != 2
            or not isinstance(pair[0], str)
            or not isinstance(pair[1], str)
            for pair in pairs
        ):
            raise TypeError("ProjectStorageError details must contain string pairs")
        diagnostics = tuple(self.diagnostics)
        if any(
            not isinstance(value, ProjectStorageDiagnostic)
            for value in diagnostics
        ):
            raise TypeError(
                "ProjectStorageError diagnostics contain an invalid value"
            )
        object.__setattr__(self, "details", tuple(sorted(pairs)))
        object.__setattr__(self, "diagnostics", diagnostics)
        Exception.__init__(self, self.message)

    def with_diagnostics(
        self, *diagnostics: ProjectStorageDiagnostic
    ) -> ProjectStorageError:
        return replace(self, diagnostics=(*self.diagnostics, *diagnostics))

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True, slots=True)
class ProjectLoadRequest:
    path: Path
    operation_id: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", _absolute_path(self.path))
        _validate_operation_id(self.operation_id)


@dataclass(frozen=True, slots=True)
class ProjectPublishRequest:
    snapshot: ProjectSnapshot
    target: Path
    replace_existing: bool
    operation_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.snapshot, ProjectSnapshot):
            raise TypeError("ProjectPublishRequest snapshot must be a ProjectSnapshot")
        object.__setattr__(self, "target", _absolute_path(self.target))
        if not isinstance(self.replace_existing, bool):
            raise TypeError("ProjectPublishRequest replace_existing must be bool")
        _validate_operation_id(self.operation_id)


@dataclass(frozen=True, slots=True)
class LoadedProjectCandidate:
    project: Project
    observed_schema: str
    resolved_path: Path
    main_timeline_id: str | None
    snapshot: ProjectSnapshot
    operation_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.project, Project):
            raise TypeError("LoadedProjectCandidate project must be a Project")
        if not isinstance(self.observed_schema, str) or not self.observed_schema:
            raise ValueError(
                "LoadedProjectCandidate observed_schema must be non-empty"
            )
        if not isinstance(self.resolved_path, Path):
            object.__setattr__(self, "resolved_path", Path(self.resolved_path))
        if not isinstance(self.snapshot, ProjectSnapshot):
            raise TypeError("LoadedProjectCandidate snapshot is invalid")
        _validate_operation_id(self.operation_id)


@dataclass(frozen=True, slots=True)
class ProjectPublicationReceipt:
    operation_id: str
    target: Path
    published_sha256: str
    replace_existing: bool
    publication_method: ProjectPublicationMethod
    durability: ProjectDurability
    byte_count: int
    diagnostics: tuple[ProjectStorageDiagnostic, ...] = ()

    def __post_init__(self) -> None:
        _validate_operation_id(self.operation_id)
        if not isinstance(self.target, Path):
            object.__setattr__(self, "target", Path(self.target))
        if (
            not isinstance(self.published_sha256, str)
            or len(self.published_sha256) != 64
            or any(value not in "0123456789abcdef" for value in self.published_sha256)
        ):
            raise ValueError(
                "ProjectPublicationReceipt published_sha256 must be lowercase SHA-256"
            )
        if not isinstance(self.replace_existing, bool):
            raise TypeError("ProjectPublicationReceipt replace_existing must be bool")
        if not isinstance(self.publication_method, ProjectPublicationMethod):
            raise TypeError("ProjectPublicationReceipt publication_method is invalid")
        if not isinstance(self.durability, ProjectDurability):
            raise TypeError("ProjectPublicationReceipt durability is invalid")
        if (
            isinstance(self.byte_count, bool)
            or not isinstance(self.byte_count, int)
            or self.byte_count < 0
        ):
            raise ValueError(
                "ProjectPublicationReceipt byte_count must be non-negative"
            )
        diagnostics = tuple(self.diagnostics)
        if any(
            not isinstance(value, ProjectStorageDiagnostic)
            for value in diagnostics
        ):
            raise TypeError(
                "ProjectPublicationReceipt diagnostics contain an invalid value"
            )
        object.__setattr__(self, "diagnostics", diagnostics)


class ProjectStoragePort(Protocol):
    def load_candidate(
        self, request: ProjectLoadRequest
    ) -> LoadedProjectCandidate: ...

    def publish(
        self, request: ProjectPublishRequest
    ) -> ProjectPublicationReceipt: ...


class StandardLibraryProjectStorage:
    """Verified sibling-temp Project storage using only the standard library."""

    def load_candidate(
        self, request: ProjectLoadRequest
    ) -> LoadedProjectCandidate:
        if not isinstance(request, ProjectLoadRequest):
            raise TypeError("request must be a ProjectLoadRequest")
        path = request.path.resolve(strict=False)
        if not path.is_file():
            raise _storage_error(
                ProjectStorageErrorCode.SOURCE_NOT_FILE,
                "Project source is not a file",
                ProjectStoragePhase.LOAD,
                request.operation_id,
                path=path,
            )
        try:
            payload = path.read_bytes()
        except OSError as error:
            raise _from_os_error(
                error,
                default_code=ProjectStorageErrorCode.ACCESS_DENIED,
                message="Cannot read Project source",
                phase=ProjectStoragePhase.LOAD,
                operation_id=request.operation_id,
                path=path,
            ) from error
        return _candidate_from_bytes(
            payload,
            path=path,
            operation_id=request.operation_id,
        )

    def publish(
        self, request: ProjectPublishRequest
    ) -> ProjectPublicationReceipt:
        if not isinstance(request, ProjectPublishRequest):
            raise TypeError("request must be a ProjectPublishRequest")
        target = request.target.parent.resolve(strict=False) / request.target.name
        _validate_publish_target(request, target)
        pretty_bytes = _prepare_pretty_project_bytes(
            request.snapshot,
            operation_id=request.operation_id,
            path=target,
        )

        temporary_path: Path | None = None
        try:
            temporary_path, descriptor = _create_sibling_temp(
                target,
                operation_id=request.operation_id,
            )
            _write_flush_sync_close(
                descriptor,
                pretty_bytes,
                path=temporary_path,
                operation_id=request.operation_id,
            )
            _verify_temporary(
                temporary_path,
                request.snapshot,
                operation_id=request.operation_id,
            )
            if target.exists() and not request.replace_existing:
                raise _storage_error(
                    ProjectStorageErrorCode.TARGET_EXISTS,
                    "Project target appeared before atomic publication",
                    ProjectStoragePhase.PUBLISH,
                    request.operation_id,
                    path=target,
                )

            method, diagnostics = _atomic_publish(
                temporary_path,
                target,
                replace_existing=request.replace_existing,
                operation_id=request.operation_id,
            )
            temporary_path = None
            return ProjectPublicationReceipt(
                operation_id=request.operation_id,
                target=target,
                published_sha256=request.snapshot.sha256,
                replace_existing=request.replace_existing,
                publication_method=method,
                durability=ProjectDurability.FILE_DATA_SYNCED,
                byte_count=len(pretty_bytes),
                diagnostics=diagnostics,
            )
        except ProjectStorageError as error:
            diagnostics = _cleanup_owned_temp(
                temporary_path,
                operation_id=request.operation_id,
            )
            if diagnostics:
                error = error.with_diagnostics(*diagnostics)
            raise error
        except OSError as error:
            mapped = _from_os_error(
                error,
                default_code=ProjectStorageErrorCode.REPLACE_FAILED,
                message="Project publication failed",
                phase=ProjectStoragePhase.PUBLISH,
                operation_id=request.operation_id,
                path=target,
            )
            diagnostics = _cleanup_owned_temp(
                temporary_path,
                operation_id=request.operation_id,
            )
            if diagnostics:
                mapped = mapped.with_diagnostics(*diagnostics)
            raise mapped from error


def _absolute_path(value: str | PathLike[str] | Path) -> Path:
    try:
        path = Path(value)
    except TypeError as error:
        raise TypeError("Project storage path must be path-like") from error
    if not path.is_absolute():
        raise ValueError(
            "Project storage paths must be absolute; relative paths are not resolved from cwd"
        )
    return path


def _validate_operation_id(operation_id: object) -> None:
    if not isinstance(operation_id, str) or not operation_id.strip():
        raise ValueError("operation_id must be a non-empty string")


def _freeze_details(
    details: Mapping[str, object] | None,
) -> ProjectStorageErrorDetails:
    return tuple(
        sorted(
            (key, value if isinstance(value, str) else repr(value))
            for key, value in (details or {}).items()
        )
    )


def _storage_error(
    code: ProjectStorageErrorCode,
    message: str,
    phase: ProjectStoragePhase,
    operation_id: str,
    *,
    path: Path | None = None,
    cause: CoreError | None = None,
    details: Mapping[str, object] | None = None,
    diagnostics: tuple[ProjectStorageDiagnostic, ...] = (),
) -> ProjectStorageError:
    merged_details: dict[str, object] = dict(details or {})
    if cause is not None:
        merged_details.update(cause.details)
        if cause.entity_id is not None:
            merged_details["cause_entity_id"] = cause.entity_id
    return ProjectStorageError(
        code=code,
        message=message,
        phase=phase,
        operation_id=operation_id,
        path=path,
        cause_code=None if cause is None else cause.code.value,
        cause_path=None if cause is None else cause.path,
        details=_freeze_details(merged_details),
        diagnostics=diagnostics,
    )


def _candidate_from_bytes(
    payload: bytes,
    *,
    path: Path,
    operation_id: str,
) -> LoadedProjectCandidate:
    try:
        document = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise _storage_error(
            ProjectStorageErrorCode.INVALID_JSON,
            "Project source is not valid UTF-8 JSON",
            ProjectStoragePhase.LOAD,
            operation_id,
            path=path,
            details={"diagnostic": str(error)},
        ) from error
    observed_schema = document.get("schema") if isinstance(document, dict) else None
    try:
        project = Project.from_dict(document)
    except CoreError as error:
        code = (
            ProjectStorageErrorCode.SCHEMA_UNSUPPORTED
            if error.code is ErrorCode.UNSUPPORTED_OPERATION
            and error.path == "schema"
            else ProjectStorageErrorCode.PROJECT_INVALID
        )
        raise _storage_error(
            code,
            "Project source failed Core validation",
            ProjectStoragePhase.LOAD,
            operation_id,
            path=path,
            cause=error,
        ) from error
    if not isinstance(observed_schema, str) or not observed_schema:
        raise _storage_error(
            ProjectStorageErrorCode.PROJECT_INVALID,
            "Project source has no valid schema identity",
            ProjectStoragePhase.LOAD,
            operation_id,
            path=path,
        )
    return LoadedProjectCandidate(
        project=project,
        observed_schema=observed_schema,
        resolved_path=path,
        main_timeline_id=project.main_timeline_id,
        snapshot=create_project_snapshot(project),
        operation_id=operation_id,
    )


def _prepare_pretty_project_bytes(
    snapshot: ProjectSnapshot,
    *,
    operation_id: str,
    path: Path,
) -> bytes:
    try:
        normalized_document = json.loads(snapshot.normalized_bytes.decode("utf-8"))
        project = Project.from_dict(normalized_document)
        project.validate()
        pretty_bytes = json.dumps(
            project.to_dict(),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        ).encode("utf-8")
        round_trip = Project.from_dict(json.loads(pretty_bytes.decode("utf-8")))
        round_trip.validate()
        verified_snapshot = create_project_snapshot(round_trip)
    except (CoreError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        cause = error if isinstance(error, CoreError) else None
        raise _storage_error(
            ProjectStorageErrorCode.VERIFY_FAILED,
            "Project failed in-memory serialization round-trip",
            ProjectStoragePhase.ROUND_TRIP,
            operation_id,
            path=path,
            cause=cause,
            details={"diagnostic": str(error)},
        ) from error
    if not snapshot.matches(verified_snapshot):
        raise _storage_error(
            ProjectStorageErrorCode.VERIFY_FAILED,
            "Project in-memory round-trip changed persistent semantics",
            ProjectStoragePhase.ROUND_TRIP,
            operation_id,
            path=path,
            details={
                "expected_sha256": snapshot.sha256,
                "actual_sha256": verified_snapshot.sha256,
            },
        )
    return pretty_bytes


def _validate_publish_target(
    request: ProjectPublishRequest,
    target: Path,
) -> None:
    if not target.parent.is_dir():
        raise _storage_error(
            ProjectStorageErrorCode.INVALID_PATH,
            "Project target parent is not an existing directory",
            ProjectStoragePhase.TEMP_CREATE,
            request.operation_id,
            path=target,
        )
    if target.is_symlink() or (target.exists() and not target.is_file()):
        raise _storage_error(
            ProjectStorageErrorCode.INVALID_PATH,
            "Project target must be a regular file path",
            ProjectStoragePhase.TEMP_CREATE,
            request.operation_id,
            path=target,
        )
    if target.exists() and not request.replace_existing:
        raise _storage_error(
            ProjectStorageErrorCode.TARGET_EXISTS,
            "Project target already exists and replace was not authorized",
            ProjectStoragePhase.TEMP_CREATE,
            request.operation_id,
            path=target,
        )


def _operation_token(operation_id: str) -> str:
    return hashlib.sha256(operation_id.encode("utf-8")).hexdigest()[:16]


def _create_sibling_temp(
    target: Path,
    *,
    operation_id: str,
) -> tuple[Path, int]:
    try:
        descriptor, raw_path = mkstemp(
            prefix=(
                f".{target.name}.movix-save-{_operation_token(operation_id)}-"
            ),
            suffix=".tmp",
            dir=target.parent,
        )
    except OSError as error:
        raise _from_os_error(
            error,
            default_code=ProjectStorageErrorCode.TEMP_CREATE_FAILED,
            message="Cannot exclusively create sibling Project temporary file",
            phase=ProjectStoragePhase.TEMP_CREATE,
            operation_id=operation_id,
            path=target,
        ) from error
    return Path(raw_path), descriptor


def _write_flush_sync_close(
    descriptor: int,
    payload: bytes,
    *,
    path: Path,
    operation_id: str,
) -> None:
    try:
        handle = os.fdopen(descriptor, "wb")
    except OSError as error:
        try:
            os.close(descriptor)
        except OSError:
            pass
        raise _from_os_error(
            error,
            default_code=ProjectStorageErrorCode.WRITE_FAILED,
            message="Cannot open Project temporary file for writing",
            phase=ProjectStoragePhase.WRITE,
            operation_id=operation_id,
            path=path,
        ) from error

    failure: ProjectStorageError | None = None
    try:
        try:
            written = _write_bytes(handle, payload)
            if written != len(payload):
                raise OSError(errno.EIO, "short Project temporary write")
        except OSError as error:
            failure = _from_os_error(
                error,
                default_code=ProjectStorageErrorCode.WRITE_FAILED,
                message="Cannot completely write Project temporary file",
                phase=ProjectStoragePhase.WRITE,
                operation_id=operation_id,
                path=path,
            )
        if failure is None:
            try:
                _flush_file(handle)
                _sync_file_descriptor(handle.fileno())
            except OSError as error:
                failure = _from_os_error(
                    error,
                    default_code=ProjectStorageErrorCode.WRITE_FAILED,
                    message="Cannot flush and synchronize Project temporary file",
                    phase=ProjectStoragePhase.FLUSH,
                    operation_id=operation_id,
                    path=path,
                )
    finally:
        try:
            _close_file(handle)
        except OSError as error:
            if failure is None:
                failure = _from_os_error(
                    error,
                    default_code=ProjectStorageErrorCode.WRITE_FAILED,
                    message="Cannot close Project temporary file",
                    phase=ProjectStoragePhase.FLUSH,
                    operation_id=operation_id,
                    path=path,
                )
    if failure is not None:
        raise failure


def _write_bytes(handle: object, payload: bytes) -> int:
    return handle.write(payload)  # type: ignore[no-any-return, union-attr]


def _flush_file(handle: object) -> None:
    handle.flush()  # type: ignore[union-attr]


def _sync_file_descriptor(descriptor: int) -> None:
    os.fsync(descriptor)


def _close_file(handle: object) -> None:
    handle.close()  # type: ignore[union-attr]


def _verify_temporary(
    path: Path,
    expected: ProjectSnapshot,
    *,
    operation_id: str,
) -> None:
    try:
        payload = _read_temporary_bytes(path)
        document = json.loads(payload.decode("utf-8"))
        restored = Project.from_dict(document)
        restored.validate()
        actual = create_project_snapshot(restored)
    except (OSError, CoreError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise _storage_error(
            ProjectStorageErrorCode.VERIFY_FAILED,
            "Project temporary file could not be read and verified",
            ProjectStoragePhase.VERIFY,
            operation_id,
            path=path,
            cause=error if isinstance(error, CoreError) else None,
            details={"diagnostic": str(error)},
        ) from error
    if not expected.matches(actual):
        raise _storage_error(
            ProjectStorageErrorCode.VERIFY_FAILED,
            "Project temporary file changed persistent semantics",
            ProjectStoragePhase.VERIFY,
            operation_id,
            path=path,
            details={
                "expected_sha256": expected.sha256,
                "actual_sha256": actual.sha256,
            },
        )


def _read_temporary_bytes(path: Path) -> bytes:
    return path.read_bytes()


def _atomic_publish(
    temporary_path: Path,
    target: Path,
    *,
    replace_existing: bool,
    operation_id: str,
) -> tuple[ProjectPublicationMethod, tuple[ProjectStorageDiagnostic, ...]]:
    try:
        if replace_existing:
            os.replace(temporary_path, target)
            return ProjectPublicationMethod.ATOMIC_REPLACE, ()
        if os.name == "nt":
            os.rename(temporary_path, target)
            return ProjectPublicationMethod.ATOMIC_RENAME_NO_CLOBBER, ()
        os.link(temporary_path, target)
    except FileExistsError as error:
        raise _storage_error(
            ProjectStorageErrorCode.TARGET_EXISTS,
            "Project target appeared before atomic publication",
            ProjectStoragePhase.PUBLISH,
            operation_id,
            path=target,
        ) from error
    except OSError as error:
        raise _from_os_error(
            error,
            default_code=ProjectStorageErrorCode.REPLACE_FAILED,
            message="Cannot atomically publish Project temporary file",
            phase=ProjectStoragePhase.PUBLISH,
            operation_id=operation_id,
            path=target,
        ) from error

    diagnostics: tuple[ProjectStorageDiagnostic, ...] = ()
    try:
        temporary_path.unlink()
    except OSError as error:
        diagnostics = (
            _cleanup_diagnostic(temporary_path, error),
        )
    return ProjectPublicationMethod.ATOMIC_HARD_LINK_NO_CLOBBER, diagnostics


def _cleanup_owned_temp(
    path: Path | None,
    *,
    operation_id: str,
) -> tuple[ProjectStorageDiagnostic, ...]:
    del operation_id
    if path is None:
        return ()
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        return (_cleanup_diagnostic(path, error),)
    return ()


def _cleanup_diagnostic(path: Path, error: OSError) -> ProjectStorageDiagnostic:
    return ProjectStorageDiagnostic(
        code="document_cleanup_failed",
        message=(
            "Could not clean the operation-owned Project temporary file: "
            f"{error}"
        ),
        phase=ProjectStoragePhase.CLEANUP,
        path=path,
    )


def _from_os_error(
    error: OSError,
    *,
    default_code: ProjectStorageErrorCode,
    message: str,
    phase: ProjectStoragePhase,
    operation_id: str,
    path: Path,
) -> ProjectStorageError:
    winerror = getattr(error, "winerror", None)
    if error.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)) or winerror == 112:
        code = ProjectStorageErrorCode.DISK_FULL
    elif winerror in (32, 33):
        code = ProjectStorageErrorCode.SHARING_VIOLATION
    elif isinstance(error, PermissionError) or error.errno in (
        errno.EACCES,
        errno.EPERM,
    ) or winerror == 5:
        code = (
            ProjectStorageErrorCode.ACCESS_DENIED
            if phase is ProjectStoragePhase.LOAD
            else ProjectStorageErrorCode.PERMISSION_DENIED
        )
    elif error.errno in tuple(
        value
        for value in (
            getattr(errno, "EXDEV", None),
            getattr(errno, "ENOTSUP", None),
            getattr(errno, "EOPNOTSUPP", None),
            getattr(errno, "ENOSYS", None),
        )
        if value is not None
    ):
        code = ProjectStorageErrorCode.ATOMIC_PUBLISH_UNSUPPORTED
    else:
        code = default_code
    return _storage_error(
        code,
        message,
        phase,
        operation_id,
        path=path,
        details={
            "errno": error.errno,
            "winerror": winerror,
        },
        diagnostics=(
            ProjectStorageDiagnostic(
                code="document_platform_io_error",
                message=str(error),
                phase=phase,
                path=path,
            ),
        ),
    )


__all__ = [
    "LoadedProjectCandidate",
    "ProjectDurability",
    "ProjectLoadRequest",
    "ProjectPublicationMethod",
    "ProjectPublicationReceipt",
    "ProjectPublishRequest",
    "ProjectStorageDiagnostic",
    "ProjectStorageError",
    "ProjectStorageErrorCode",
    "ProjectStorageErrorDetails",
    "ProjectStoragePhase",
    "ProjectStoragePort",
    "StandardLibraryProjectStorage",
]
