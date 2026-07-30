from __future__ import annotations

import errno
import hashlib
import json
import os
import stat
from dataclasses import dataclass, replace
from enum import Enum
from os import PathLike
from pathlib import Path
from tempfile import mkstemp
from typing import Callable, Mapping, Protocol
from uuid import uuid4

from movix.core import CoreError, ErrorCode, Project
from movix.core._project_json_v03 import (
    ProjectFormatError,
    _target_project_pretty_bytes,
    target_project_from_dict,
)
from movix.core._project_semantic_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.core._target_project import _TargetProject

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


class _ProjectPathInspectionPurpose(str, Enum):
    PREPARE = "prepare"
    PREPUBLICATION = "prepublication"
    POSTPUBLICATION = "postpublication"
    TEMP_ARTIFACT = "temp_artifact"
    DISPLACED_ARTIFACT = "displaced_artifact"


@dataclass(frozen=True, slots=True)
class _ProjectPathIdentity:
    requested_path: Path
    publication_path: Path
    location_key: str
    object_key: str | None
    volume_key: str
    exists: bool
    is_regular_file: bool
    identity_revision: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "requested_path", _absolute_path(self.requested_path))
        object.__setattr__(
            self,
            "publication_path",
            _absolute_path(self.publication_path),
        )
        for field_name in (
            "location_key",
            "volume_key",
            "identity_revision",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty opaque key")
        if self.object_key is not None and (
            not isinstance(self.object_key, str) or not self.object_key
        ):
            raise ValueError("object_key must be a non-empty opaque key or None")
        if not isinstance(self.exists, bool):
            raise TypeError("exists must be bool")
        if not isinstance(self.is_regular_file, bool):
            raise TypeError("is_regular_file must be bool")
        if not self.exists and self.object_key is not None:
            raise ValueError("a missing path cannot have an object_key")
        if self.is_regular_file and not self.exists:
            raise ValueError("a missing path cannot be a regular file")


class _ProjectPathIdentityPort(Protocol):
    def inspect(
        self,
        path: Path,
        purpose: _ProjectPathInspectionPurpose,
    ) -> _ProjectPathIdentity: ...


class _StandardLibraryProjectPathIdentityPort:
    """Private physical-identity seam; opaque keys are never serialized."""

    def __init__(
        self,
        *,
        case_sensitivity_resolver: Callable[[Path], bool] | None = None,
    ) -> None:
        self._case_sensitivity_resolver = (
            case_sensitivity_resolver or _directory_is_case_sensitive
        )

    def inspect(
        self,
        path: Path,
        purpose: _ProjectPathInspectionPurpose,
    ) -> _ProjectPathIdentity:
        if not isinstance(purpose, _ProjectPathInspectionPurpose):
            raise TypeError("purpose must be a _ProjectPathInspectionPurpose")
        requested = _absolute_path(path)
        publication_path = requested.resolve(strict=False)
        parent = publication_path.parent.resolve(strict=True)
        publication_path = parent / publication_path.name
        parent_status = parent.stat()
        case_sensitive = self._case_sensitivity_resolver(parent)
        if not isinstance(case_sensitive, bool):
            raise TypeError("case_sensitivity_resolver must return bool")
        leaf_key = (
            publication_path.name
            if case_sensitive
            else publication_path.name.casefold()
        )
        volume_key = f"device:{parent_status.st_dev}"
        location_key = (
            f"parent:{parent_status.st_dev}:{parent_status.st_ino}:"
            f"case-sensitive:{int(case_sensitive)}:leaf:{leaf_key}"
        )
        try:
            target_status = publication_path.stat()
        except FileNotFoundError:
            exists = False
            is_regular_file = False
            object_key = None
        else:
            exists = True
            is_regular_file = stat.S_ISREG(target_status.st_mode)
            object_key = (
                f"object:{target_status.st_dev}:{target_status.st_ino}"
            )
        return _ProjectPathIdentity(
            requested_path=requested,
            publication_path=publication_path,
            location_key=location_key,
            object_key=object_key,
            volume_key=volume_key,
            exists=exists,
            is_regular_file=is_regular_file,
            identity_revision=str(uuid4()),
        )


def _directory_is_case_sensitive(path: Path) -> bool:
    """Query the actual directory rule or reject when it cannot be proved."""

    if os.name == "nt":
        return _windows_directory_is_case_sensitive(path)
    if os.name == "posix":
        return _linux_directory_is_case_sensitive(path)
    raise OSError(
        getattr(errno, "ENOTSUP", errno.EINVAL),
        "Project path case-sensitivity inspection is unsupported",
        str(path),
    )


def _windows_directory_is_case_sensitive(path: Path) -> bool:
    import ctypes
    from ctypes import wintypes

    create_file = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_information = kernel32.GetFileInformationByHandleEx
    get_information.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        wintypes.LPVOID,
        wintypes.DWORD,
    )
    get_information.restype = wintypes.BOOL
    close_handle = kernel32.CloseHandle

    handle = create_file(
        str(path),
        0,
        0x00000001 | 0x00000002 | 0x00000004,
        None,
        3,
        0x02000000,
        None,
    )
    invalid_handle = wintypes.HANDLE(-1).value
    if handle == invalid_handle:
        raise ctypes.WinError(ctypes.get_last_error())

    class _FileCaseSensitiveInfo(ctypes.Structure):
        _fields_ = (("flags", wintypes.DWORD),)

    info = _FileCaseSensitiveInfo()
    try:
        if not get_information(handle, 23, ctypes.byref(info), ctypes.sizeof(info)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        close_handle(handle)
    return bool(info.flags & 0x00000001)


def _linux_directory_is_case_sensitive(path: Path) -> bool:
    import array
    import fcntl

    if not hasattr(os, "O_DIRECTORY"):
        raise OSError(
            getattr(errno, "ENOTSUP", errno.EINVAL),
            "Directory flag inspection is unavailable",
            str(path),
        )
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    flags = array.array("L", [0])
    try:
        fcntl.ioctl(descriptor, 0x80086601, flags, True)
    except OSError as error:
        raise OSError(
            getattr(errno, "ENOTSUP", errno.EINVAL),
            "Cannot prove the Project directory case-sensitivity rule",
            str(path),
        ) from error
    finally:
        os.close(descriptor)
    return not bool(flags[0] & 0x40000000)


@dataclass(frozen=True, slots=True)
class _PrepareProjectPublicationRequest:
    operation_id: str
    project: _TargetProject
    semantic_snapshot: ProjectSemanticSnapshot
    target: Path
    replace_existing: bool

    def __post_init__(self) -> None:
        _validate_operation_id(self.operation_id)
        if not isinstance(self.project, _TargetProject):
            raise TypeError("project must be a target Core Project")
        if not isinstance(self.semantic_snapshot, ProjectSemanticSnapshot):
            raise TypeError(
                "semantic_snapshot must be a Core ProjectSemanticSnapshot"
            )
        object.__setattr__(self, "target", _absolute_path(self.target))
        if not isinstance(self.replace_existing, bool):
            raise TypeError("replace_existing must be bool")


@dataclass(frozen=True, slots=True)
class _PreparedProjectPublicationPlan:
    plan_id: str
    operation_id: str
    target: Path
    replace_existing: bool
    snapshot_sha256: str
    byte_count: int
    expected_target_identity: _ProjectPathIdentity | None
    temp_artifact_id: str

    def __post_init__(self) -> None:
        _validate_operation_id(self.plan_id)
        _validate_operation_id(self.operation_id)
        object.__setattr__(self, "target", _absolute_path(self.target))
        if not isinstance(self.replace_existing, bool):
            raise TypeError("replace_existing must be bool")
        _validate_sha256(self.snapshot_sha256, field_name="snapshot_sha256")
        if (
            isinstance(self.byte_count, bool)
            or not isinstance(self.byte_count, int)
            or self.byte_count < 0
        ):
            raise ValueError("byte_count must be a non-negative integer")
        if self.expected_target_identity is not None and not isinstance(
            self.expected_target_identity, _ProjectPathIdentity
        ):
            raise TypeError(
                "expected_target_identity must be a _ProjectPathIdentity or None"
            )
        _validate_operation_id(self.temp_artifact_id)


class _ProjectPublicationDisposition(str, Enum):
    NOT_PUBLISHED = "not_published"
    PUBLISHED = "published"
    OUTCOME_UNKNOWN = "outcome_unknown"


@dataclass(frozen=True, slots=True)
class _ProjectPublicationOutcome:
    plan_id: str
    disposition: _ProjectPublicationDisposition
    receipt: ProjectPublicationReceipt | None
    actual_target_identity: _ProjectPathIdentity | None
    error: ProjectStorageError | None

    def __post_init__(self) -> None:
        _validate_operation_id(self.plan_id)
        if not isinstance(self.disposition, _ProjectPublicationDisposition):
            raise TypeError("disposition must be a _ProjectPublicationDisposition")
        if self.receipt is not None and not isinstance(
            self.receipt, ProjectPublicationReceipt
        ):
            raise TypeError("receipt must be a ProjectPublicationReceipt or None")
        if self.actual_target_identity is not None and not isinstance(
            self.actual_target_identity, _ProjectPathIdentity
        ):
            raise TypeError(
                "actual_target_identity must be a _ProjectPathIdentity or None"
            )
        if self.error is not None and not isinstance(self.error, ProjectStorageError):
            raise TypeError("error must be a ProjectStorageError or None")
        if self.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
            valid = (
                self.receipt is None
                and self.actual_target_identity is None
                and self.error is not None
            )
        elif self.disposition is _ProjectPublicationDisposition.PUBLISHED:
            valid = (
                self.receipt is not None
                and self.actual_target_identity is not None
                and self.error is None
            )
        else:
            valid = self.receipt is None and self.error is not None
        if not valid:
            raise ValueError(
                "Project publication outcome fields violate the disposition matrix"
            )


class _PreparedProjectPublicationPort(Protocol):
    def prepare_publication(
        self,
        request: _PrepareProjectPublicationRequest,
    ) -> _PreparedProjectPublicationPlan: ...

    def publish_prepared(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> _ProjectPublicationOutcome: ...

    def discard_prepared(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> None: ...


class _PreparedPlanState(str, Enum):
    PREPARED = "prepared"
    NOT_PUBLISHED = "not_published"
    PUBLISHED = "published"
    OUTCOME_UNKNOWN = "outcome_unknown"
    DISCARDED = "discarded"


@dataclass(slots=True)
class _LivePreparedProjectPublication:
    plan: _PreparedProjectPublicationPlan
    snapshot: ProjectSemanticSnapshot
    payload: bytes
    temporary_path: Path
    temporary_identity: _ProjectPathIdentity
    state: _PreparedPlanState = _PreparedPlanState.PREPARED


@dataclass(frozen=True, slots=True)
class _AtomicProjectPublication:
    method: ProjectPublicationMethod
    displaced_path: Path | None
    diagnostics: tuple[ProjectStorageDiagnostic, ...] = ()


class _StandardLibraryPreparedProjectStorage:
    """Private v0.3 prepare/publish storage with exact single-use plans."""

    def __init__(
        self,
        *,
        identity_port: _ProjectPathIdentityPort | None = None,
    ) -> None:
        self._identity_port = identity_port or _StandardLibraryProjectPathIdentityPort()
        self._live_plans: dict[str, _LivePreparedProjectPublication] = {}

    def prepare_publication(
        self,
        request: _PrepareProjectPublicationRequest,
    ) -> _PreparedProjectPublicationPlan:
        if not isinstance(request, _PrepareProjectPublicationRequest):
            raise TypeError("request must be a _PrepareProjectPublicationRequest")

        payload = _prepare_target_project_bytes(
            request.project,
            request.semantic_snapshot,
            operation_id=request.operation_id,
            path=request.target,
        )
        expected_identity = self._inspect_identity(
            request.target,
            _ProjectPathInspectionPurpose.PREPARE,
            operation_id=request.operation_id,
        )
        target = expected_identity.publication_path
        _validate_preparation_identity(
            expected_identity,
            replace_existing=request.replace_existing,
            operation_id=request.operation_id,
        )

        temporary_path: Path | None = None
        try:
            temporary_path, descriptor = _create_sibling_temp(
                target,
                operation_id=request.operation_id,
            )
            _write_flush_sync_close(
                descriptor,
                payload,
                path=temporary_path,
                operation_id=request.operation_id,
            )
            _verify_target_temporary(
                temporary_path,
                request.semantic_snapshot,
                operation_id=request.operation_id,
            )
            temporary_identity = self._inspect_identity(
                temporary_path,
                _ProjectPathInspectionPurpose.TEMP_ARTIFACT,
                operation_id=request.operation_id,
            )
            if (
                not temporary_identity.exists
                or not temporary_identity.is_regular_file
                or temporary_identity.object_key is None
            ):
                raise _storage_error(
                    ProjectStorageErrorCode.VERIFY_FAILED,
                    "Prepared Project temporary artifact has no stable file identity",
                    ProjectStoragePhase.VERIFY,
                    request.operation_id,
                    path=temporary_path,
                )
            plan = _PreparedProjectPublicationPlan(
                plan_id=str(uuid4()),
                operation_id=request.operation_id,
                target=target,
                replace_existing=request.replace_existing,
                snapshot_sha256=request.semantic_snapshot.sha256,
                byte_count=len(payload),
                expected_target_identity=expected_identity,
                temp_artifact_id=str(uuid4()),
            )
            self._live_plans[plan.plan_id] = _LivePreparedProjectPublication(
                plan=plan,
                snapshot=request.semantic_snapshot,
                payload=payload,
                temporary_path=temporary_path,
                temporary_identity=temporary_identity,
            )
            temporary_path = None
            return plan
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
                default_code=ProjectStorageErrorCode.WRITE_FAILED,
                message="Cannot prepare Project publication",
                phase=ProjectStoragePhase.WRITE,
                operation_id=request.operation_id,
                path=temporary_path or target,
            )
            diagnostics = _cleanup_owned_temp(
                temporary_path,
                operation_id=request.operation_id,
            )
            if diagnostics:
                mapped = mapped.with_diagnostics(*diagnostics)
            raise mapped from error

    def publish_prepared(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> _ProjectPublicationOutcome:
        record = self._exact_live_plan(plan)
        if record.state is not _PreparedPlanState.PREPARED:
            raise ValueError("prepared publication plan has already been consumed")

        try:
            actual_before = self._inspect_identity(
                plan.target,
                _ProjectPathInspectionPurpose.PREPUBLICATION,
                operation_id=plan.operation_id,
            )
            _validate_prepublication_identity(plan, actual_before)
        except ProjectStorageError as error:
            return self._not_published(record, error)

        displaced_path = _publication_displaced_path(
            record.temporary_path,
            plan.target,
            replace_existing=plan.replace_existing,
            expected_target_exists=actual_before.exists,
            operation_id=plan.operation_id,
        )
        publication: _AtomicProjectPublication | None = None
        atomic_error: ProjectStorageError | None = None
        try:
            publication = _atomic_publish_target(
                record.temporary_path,
                plan.target,
                replace_existing=plan.replace_existing,
                expected_target_exists=actual_before.exists,
                displaced_path=displaced_path,
                operation_id=plan.operation_id,
            )
        except ProjectStorageError as error:
            atomic_error = error

        try:
            actual_identity = self._inspect_identity(
                plan.target,
                _ProjectPathInspectionPurpose.POSTPUBLICATION,
                operation_id=plan.operation_id,
            )
        except ProjectStorageError as error:
            return self._outcome_unknown(
                record,
                _publication_audit_error(
                    plan,
                    "Project target identity could not be audited after publication attempt",
                    atomic_error=atomic_error,
                    audit_error=error,
                    displaced_path=displaced_path,
                ),
            )

        target_is_published = _published_target_matches_prepared(
            plan.target,
            record.payload,
            record.temporary_identity,
            actual_identity,
        )
        displaced_matches = self._displaced_target_matches(
            displaced_path,
            actual_before,
            operation_id=plan.operation_id,
        )
        if target_is_published and displaced_matches:
            method = (
                publication.method
                if publication is not None
                else _expected_publication_method(
                    plan,
                    expected_target_exists=actual_before.exists,
                )
            )
            diagnostics = () if publication is None else publication.diagnostics
            if atomic_error is not None:
                diagnostics = (
                    *diagnostics,
                    ProjectStorageDiagnostic(
                        code="document_publication_reported_error",
                        message=(
                            "The atomic publication call reported an error, but "
                            "fresh identity and exact bytes prove the prepared artifact "
                            "is the published target"
                        ),
                        phase=ProjectStoragePhase.PUBLISH,
                        path=plan.target,
                    ),
                )
            cleanup_path = (
                publication.displaced_path
                if publication is not None
                else displaced_path
            )
            cleanup_diagnostics = _cleanup_owned_temp(
                cleanup_path,
                operation_id=plan.operation_id,
            )
            record.state = _PreparedPlanState.PUBLISHED
            return _ProjectPublicationOutcome(
                plan_id=plan.plan_id,
                disposition=_ProjectPublicationDisposition.PUBLISHED,
                receipt=ProjectPublicationReceipt(
                    operation_id=plan.operation_id,
                    target=plan.target,
                    published_sha256=plan.snapshot_sha256,
                    replace_existing=plan.replace_existing,
                    publication_method=method,
                    durability=ProjectDurability.FILE_DATA_SYNCED,
                    byte_count=plan.byte_count,
                    diagnostics=(*diagnostics, *cleanup_diagnostics),
                ),
                actual_target_identity=actual_identity,
                error=None,
            )

        if atomic_error is not None and _publication_proved_not_performed(
            record,
            actual_before,
            actual_identity,
            identity_port=self._identity_port,
        ):
            return self._not_published(record, atomic_error)

        return self._outcome_unknown(
            record,
            _publication_audit_error(
                plan,
                "Project publication attempt could not be correlated without ambiguity",
                atomic_error=atomic_error,
                displaced_path=displaced_path,
            ),
            actual_identity=actual_identity,
        )

    def discard_prepared(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> None:
        record = self._exact_live_plan(plan)
        if record.state not in (
            _PreparedPlanState.PREPARED,
            _PreparedPlanState.NOT_PUBLISHED,
        ):
            raise ValueError(
                "only a prepared or definitely not-published plan may be discarded"
            )
        diagnostics = _cleanup_owned_temp(
            record.temporary_path,
            operation_id=plan.operation_id,
        )
        record.state = _PreparedPlanState.DISCARDED
        if diagnostics:
            raise _storage_error(
                ProjectStorageErrorCode.REPLACE_FAILED,
                "Could not discard prepared Project temporary artifact",
                ProjectStoragePhase.CLEANUP,
                plan.operation_id,
                path=record.temporary_path,
                diagnostics=diagnostics,
            )

    def _exact_live_plan(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> _LivePreparedProjectPublication:
        if not isinstance(plan, _PreparedProjectPublicationPlan):
            raise TypeError("plan must be a _PreparedProjectPublicationPlan")
        record = self._live_plans.get(plan.plan_id)
        if record is None or record.plan is not plan:
            raise ValueError("plan is not the exact live prepared publication plan")
        return record

    def _inspect_identity(
        self,
        path: Path,
        purpose: _ProjectPathInspectionPurpose,
        *,
        operation_id: str,
    ) -> _ProjectPathIdentity:
        try:
            identity = self._identity_port.inspect(path, purpose)
        except OSError as error:
            raise _from_os_error(
                error,
                default_code=(
                    ProjectStorageErrorCode.INVALID_PATH
                    if purpose is _ProjectPathInspectionPurpose.PREPARE
                    else ProjectStorageErrorCode.VERIFY_FAILED
                    if purpose is _ProjectPathInspectionPurpose.TEMP_ARTIFACT
                    else ProjectStorageErrorCode.REPLACE_FAILED
                ),
                message="Cannot inspect Project path identity",
                phase=(
                    ProjectStoragePhase.TEMP_CREATE
                    if purpose is _ProjectPathInspectionPurpose.PREPARE
                    else ProjectStoragePhase.VERIFY
                    if purpose is _ProjectPathInspectionPurpose.TEMP_ARTIFACT
                    else ProjectStoragePhase.PUBLISH
                ),
                operation_id=operation_id,
                path=path,
            ) from error
        if not isinstance(identity, _ProjectPathIdentity):
            raise TypeError("identity port returned an invalid value")
        return identity

    def _not_published(
        self,
        record: _LivePreparedProjectPublication,
        error: ProjectStorageError,
    ) -> _ProjectPublicationOutcome:
        diagnostics = _cleanup_owned_temp(
            record.temporary_path,
            operation_id=record.plan.operation_id,
        )
        if diagnostics:
            error = error.with_diagnostics(*diagnostics)
        record.state = _PreparedPlanState.NOT_PUBLISHED
        return _ProjectPublicationOutcome(
            plan_id=record.plan.plan_id,
            disposition=_ProjectPublicationDisposition.NOT_PUBLISHED,
            receipt=None,
            actual_target_identity=None,
            error=error,
        )

    def _outcome_unknown(
        self,
        record: _LivePreparedProjectPublication,
        error: ProjectStorageError,
        *,
        actual_identity: _ProjectPathIdentity | None = None,
    ) -> _ProjectPublicationOutcome:
        record.state = _PreparedPlanState.OUTCOME_UNKNOWN
        return _ProjectPublicationOutcome(
            plan_id=record.plan.plan_id,
            disposition=_ProjectPublicationDisposition.OUTCOME_UNKNOWN,
            receipt=None,
            actual_target_identity=actual_identity,
            error=error,
        )

    def _displaced_target_matches(
        self,
        displaced_path: Path | None,
        expected_before: _ProjectPathIdentity,
        *,
        operation_id: str,
    ) -> bool:
        if not expected_before.exists:
            return displaced_path is None
        if displaced_path is None:
            return False
        try:
            displaced = self._inspect_identity(
                displaced_path,
                _ProjectPathInspectionPurpose.DISPLACED_ARTIFACT,
                operation_id=operation_id,
            )
        except ProjectStorageError:
            return False
        return (
            displaced.exists
            and displaced.is_regular_file
            and displaced.object_key == expected_before.object_key
            and displaced.volume_key == expected_before.volume_key
        )


def _validate_sha256(value: object, *, field_name: str) -> None:
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")


def _snapshots_match(
    left: ProjectSemanticSnapshot,
    right: ProjectSemanticSnapshot,
) -> bool:
    return (
        left.schema == right.schema
        and left.sha256 == right.sha256
        and left.normalized_bytes == right.normalized_bytes
    )


def _prepare_target_project_bytes(
    project: _TargetProject,
    snapshot: ProjectSemanticSnapshot,
    *,
    operation_id: str,
    path: Path,
) -> bytes:
    try:
        actual_snapshot = create_project_semantic_snapshot(project)
    except CoreError as error:
        raise _storage_error(
            ProjectStorageErrorCode.PROJECT_INVALID,
            "Target Project failed validation before publication preparation",
            ProjectStoragePhase.ROUND_TRIP,
            operation_id,
            path=path,
            cause=error,
        ) from error
    if not _snapshots_match(snapshot, actual_snapshot):
        raise _storage_error(
            ProjectStorageErrorCode.VERIFY_FAILED,
            "Target Project does not exactly match its semantic snapshot",
            ProjectStoragePhase.ROUND_TRIP,
            operation_id,
            path=path,
            details={
                "expected_sha256": snapshot.sha256,
                "actual_sha256": actual_snapshot.sha256,
            },
        )

    try:
        payload = _target_project_pretty_bytes(project)
        restored = target_project_from_dict(json.loads(payload.decode("utf-8")))
        round_trip_snapshot = create_project_semantic_snapshot(restored)
    except (
        CoreError,
        ProjectFormatError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        TypeError,
        ValueError,
        OverflowError,
    ) as error:
        cause = error if isinstance(error, CoreError) else None
        details: dict[str, object] = {"diagnostic": str(error)}
        if isinstance(error, ProjectFormatError):
            details["format_error_code"] = error.code.value
            if error.path is not None:
                details["format_error_path"] = error.path
        raise _storage_error(
            ProjectStorageErrorCode.VERIFY_FAILED,
            "Target Project failed v0.3 in-memory serialization round-trip",
            ProjectStoragePhase.ROUND_TRIP,
            operation_id,
            path=path,
            cause=cause,
            details=details,
        ) from error
    if not _snapshots_match(snapshot, round_trip_snapshot):
        raise _storage_error(
            ProjectStorageErrorCode.VERIFY_FAILED,
            "Target Project v0.3 serialization changed persistent semantics",
            ProjectStoragePhase.ROUND_TRIP,
            operation_id,
            path=path,
            details={
                "expected_sha256": snapshot.sha256,
                "actual_sha256": round_trip_snapshot.sha256,
            },
        )
    return payload


def _validate_preparation_identity(
    identity: _ProjectPathIdentity,
    *,
    replace_existing: bool,
    operation_id: str,
) -> None:
    if identity.exists and not identity.is_regular_file:
        raise _storage_error(
            ProjectStorageErrorCode.INVALID_PATH,
            "Project target must be a regular file path",
            ProjectStoragePhase.TEMP_CREATE,
            operation_id,
            path=identity.publication_path,
        )
    if identity.exists and not replace_existing:
        raise _storage_error(
            ProjectStorageErrorCode.TARGET_EXISTS,
            "Project target already exists and replace was not authorized",
            ProjectStoragePhase.TEMP_CREATE,
            operation_id,
            path=identity.publication_path,
        )


def _verify_target_temporary(
    path: Path,
    expected: ProjectSemanticSnapshot,
    *,
    operation_id: str,
) -> None:
    try:
        payload = _read_temporary_bytes(path)
        restored = target_project_from_dict(json.loads(payload.decode("utf-8")))
        actual = create_project_semantic_snapshot(restored)
    except (
        CoreError,
        ProjectFormatError,
        OSError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        TypeError,
        ValueError,
        OverflowError,
    ) as error:
        cause = error if isinstance(error, CoreError) else None
        details: dict[str, object] = {"diagnostic": str(error)}
        if isinstance(error, ProjectFormatError):
            details["format_error_code"] = error.code.value
            if error.path is not None:
                details["format_error_path"] = error.path
        raise _storage_error(
            ProjectStorageErrorCode.VERIFY_FAILED,
            "Prepared v0.3 Project temporary file could not be verified",
            ProjectStoragePhase.VERIFY,
            operation_id,
            path=path,
            cause=cause,
            details=details,
        ) from error
    if not _snapshots_match(expected, actual):
        raise _storage_error(
            ProjectStorageErrorCode.VERIFY_FAILED,
            "Prepared v0.3 Project temporary changed persistent semantics",
            ProjectStoragePhase.VERIFY,
            operation_id,
            path=path,
            details={
                "expected_sha256": expected.sha256,
                "actual_sha256": actual.sha256,
            },
        )


def _validate_prepublication_identity(
    plan: _PreparedProjectPublicationPlan,
    actual: _ProjectPathIdentity,
) -> None:
    expected = plan.expected_target_identity
    if expected is None:
        raise _storage_error(
            ProjectStorageErrorCode.REPLACE_FAILED,
            "Prepared Project plan has no prepublication identity",
            ProjectStoragePhase.PUBLISH,
            plan.operation_id,
            path=plan.target,
        )
    same_location = (
        expected.publication_path == actual.publication_path == plan.target
        and expected.location_key == actual.location_key
        and expected.volume_key == actual.volume_key
    )
    if not same_location:
        raise _storage_error(
            ProjectStorageErrorCode.REPLACE_FAILED,
            "Project target location identity changed before publication",
            ProjectStoragePhase.PUBLISH,
            plan.operation_id,
            path=plan.target,
            details={
                "expected_identity_revision": expected.identity_revision,
                "actual_identity_revision": actual.identity_revision,
            },
        )
    if not plan.replace_existing:
        if actual.exists:
            raise _storage_error(
                ProjectStorageErrorCode.TARGET_EXISTS,
                "Project target appeared before no-clobber publication",
                ProjectStoragePhase.PUBLISH,
                plan.operation_id,
                path=plan.target,
            )
        return
    if (
        expected.exists != actual.exists
        or expected.object_key != actual.object_key
        or expected.is_regular_file != actual.is_regular_file
    ):
        raise _storage_error(
            ProjectStorageErrorCode.REPLACE_FAILED,
            "Project target object identity changed before publication",
            ProjectStoragePhase.PUBLISH,
            plan.operation_id,
            path=plan.target,
            details={
                "expected_identity_revision": expected.identity_revision,
                "actual_identity_revision": actual.identity_revision,
            },
        )
    if actual.exists and not actual.is_regular_file:
        raise _storage_error(
            ProjectStorageErrorCode.INVALID_PATH,
            "Project target is no longer a regular file",
            ProjectStoragePhase.PUBLISH,
            plan.operation_id,
            path=plan.target,
        )


def _atomic_publish_target(
    temporary_path: Path,
    target: Path,
    *,
    replace_existing: bool,
    expected_target_exists: bool,
    displaced_path: Path | None,
    operation_id: str,
) -> _AtomicProjectPublication:
    if replace_existing and expected_target_exists:
        if displaced_path is None:
            raise ValueError("audited replace requires a displaced artifact path")
        try:
            if os.name == "nt":
                _windows_replace_with_backup(
                    temporary_path,
                    target,
                    displaced_path,
                )
            elif os.name == "posix":
                _linux_exchange_paths(temporary_path, target)
            else:
                raise OSError(
                    getattr(errno, "ENOTSUP", errno.EINVAL),
                    "Audited atomic Project replacement is unsupported",
                )
        except OSError as error:
            raise _from_os_error(
                error,
                default_code=ProjectStorageErrorCode.REPLACE_FAILED,
                message="Cannot perform audited atomic Project replacement",
                phase=ProjectStoragePhase.PUBLISH,
                operation_id=operation_id,
                path=target,
            ) from error
        return _AtomicProjectPublication(
            method=ProjectPublicationMethod.ATOMIC_REPLACE,
            displaced_path=displaced_path,
        )

    method, diagnostics = _atomic_publish(
        temporary_path,
        target,
        replace_existing=False,
        operation_id=operation_id,
    )
    return _AtomicProjectPublication(
        method=method,
        displaced_path=None,
        diagnostics=diagnostics,
    )


def _publication_displaced_path(
    temporary_path: Path,
    target: Path,
    *,
    replace_existing: bool,
    expected_target_exists: bool,
    operation_id: str,
) -> Path | None:
    if not replace_existing or not expected_target_exists:
        return None
    if os.name == "posix":
        return temporary_path
    return target.with_name(
        f".{target.name}.movix-displaced-{_operation_token(operation_id)}-"
        f"{uuid4().hex}.tmp"
    )


def _windows_replace_with_backup(
    temporary_path: Path,
    target: Path,
    displaced_path: Path,
) -> None:
    import ctypes
    from ctypes import wintypes

    replace_file = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
    replace_file.argtypes = (
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.LPVOID,
    )
    replace_file.restype = wintypes.BOOL
    if displaced_path.exists():
        raise FileExistsError(
            errno.EEXIST,
            "Project displaced artifact path already exists",
            str(displaced_path),
        )
    if not replace_file(
        str(target),
        str(temporary_path),
        str(displaced_path),
        0x00000001,
        None,
        None,
    ):
        raise ctypes.WinError(ctypes.get_last_error())


def _linux_exchange_paths(left: Path, right: Path) -> None:
    import ctypes

    library = ctypes.CDLL(None, use_errno=True)
    rename_at2 = getattr(library, "renameat2", None)
    if rename_at2 is None:
        raise OSError(
            getattr(errno, "ENOTSUP", errno.EINVAL),
            "renameat2 exchange is unavailable",
        )
    rename_at2.argtypes = (
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    )
    rename_at2.restype = ctypes.c_int
    result = rename_at2(
        -100,
        os.fsencode(left),
        -100,
        os.fsencode(right),
        0x00000002,
    )
    if result != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(right))


def _published_target_matches_prepared(
    target: Path,
    expected_payload: bytes,
    temporary_identity: _ProjectPathIdentity,
    actual: _ProjectPathIdentity,
) -> bool:
    if (
        not actual.exists
        or not actual.is_regular_file
        or actual.object_key is None
        or actual.object_key != temporary_identity.object_key
    ):
        return False
    try:
        return target.read_bytes() == expected_payload
    except OSError:
        return False


def _identity_state_matches(
    expected: _ProjectPathIdentity,
    actual: _ProjectPathIdentity,
) -> bool:
    return (
        expected.publication_path == actual.publication_path
        and expected.location_key == actual.location_key
        and expected.volume_key == actual.volume_key
        and expected.exists == actual.exists
        and expected.is_regular_file == actual.is_regular_file
        and expected.object_key == actual.object_key
    )


def _publication_proved_not_performed(
    record: _LivePreparedProjectPublication,
    expected_before: _ProjectPathIdentity,
    actual_target: _ProjectPathIdentity,
    *,
    identity_port: _ProjectPathIdentityPort,
) -> bool:
    if not _identity_state_matches(expected_before, actual_target):
        return False
    try:
        actual_temp = identity_port.inspect(
            record.temporary_path,
            _ProjectPathInspectionPurpose.TEMP_ARTIFACT,
        )
        payload = record.temporary_path.read_bytes()
    except (OSError, ProjectStorageError):
        return False
    return (
        actual_temp.exists
        and actual_temp.is_regular_file
        and actual_temp.object_key == record.temporary_identity.object_key
        and payload == record.payload
    )


def _expected_publication_method(
    plan: _PreparedProjectPublicationPlan,
    *,
    expected_target_exists: bool,
) -> ProjectPublicationMethod:
    if plan.replace_existing and expected_target_exists:
        return ProjectPublicationMethod.ATOMIC_REPLACE
    if os.name == "nt":
        return ProjectPublicationMethod.ATOMIC_RENAME_NO_CLOBBER
    return ProjectPublicationMethod.ATOMIC_HARD_LINK_NO_CLOBBER


def _publication_audit_error(
    plan: _PreparedProjectPublicationPlan,
    message: str,
    *,
    atomic_error: ProjectStorageError | None = None,
    audit_error: ProjectStorageError | None = None,
    displaced_path: Path | None = None,
) -> ProjectStorageError:
    diagnostics: list[ProjectStorageDiagnostic] = []
    details: dict[str, object] = {}
    if atomic_error is not None:
        details["atomic_error_code"] = atomic_error.code.value
        diagnostics.extend(atomic_error.diagnostics)
    if audit_error is not None:
        details["audit_error_code"] = audit_error.code.value
        diagnostics.extend(audit_error.diagnostics)
    if displaced_path is not None and displaced_path.exists():
        details["quarantined_artifact"] = str(displaced_path)
        diagnostics.append(
            ProjectStorageDiagnostic(
                code="document_publication_artifact_quarantined",
                message=(
                    "A displaced publication artifact was retained because the "
                    "publication outcome is unknown"
                ),
                phase=ProjectStoragePhase.PUBLISH,
                path=displaced_path,
            )
        )
    return _storage_error(
        ProjectStorageErrorCode.VERIFY_FAILED,
        message,
        ProjectStoragePhase.PUBLISH,
        plan.operation_id,
        path=plan.target,
        details=details,
        diagnostics=tuple(diagnostics),
    )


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
