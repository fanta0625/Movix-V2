from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path

from .project_storage import (
    LoadedProjectCandidate,
    ProjectDurability,
    ProjectLoadRequest,
    ProjectPublicationMethod,
    ProjectPublicationReceipt,
    ProjectPublishRequest,
    ProjectStorageDiagnostic,
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
    _candidate_from_bytes,
    _prepare_pretty_project_bytes,
    _storage_error,
)


class FakeProjectStorage:
    """Deterministic in-memory Project storage with stage-specific failures."""

    def __init__(
        self,
        files: Mapping[str | Path, bytes] | None = None,
    ) -> None:
        self._files: dict[Path, bytes] = {}
        for path, payload in (files or {}).items():
            self.add_file(path, payload)
        self._failures: dict[
            ProjectStoragePhase, tuple[ProjectStorageErrorCode, str]
        ] = {}
        self._temporary_owners: dict[Path, str] = {}
        self._created_temporaries: list[tuple[str, Path]] = []
        self._effects: list[tuple[str, ProjectStoragePhase]] = []
        self._temporary_counter = 0

    @property
    def effects(self) -> tuple[tuple[str, ProjectStoragePhase], ...]:
        return tuple(self._effects)

    @property
    def created_temporaries(self) -> tuple[tuple[str, Path], ...]:
        return tuple(self._created_temporaries)

    @property
    def remaining_temporaries(self) -> tuple[tuple[str, Path], ...]:
        return tuple(
            sorted(
                (
                    (operation_id, path)
                    for path, operation_id in self._temporary_owners.items()
                ),
                key=lambda value: str(value[1]),
            )
        )

    @property
    def paths(self) -> tuple[Path, ...]:
        return tuple(sorted(self._files, key=str))

    def add_file(self, path: str | Path, payload: bytes) -> None:
        resolved = _fake_absolute_path(path)
        if not isinstance(payload, bytes):
            raise TypeError("Fake Project file payload must be bytes")
        self._files[resolved] = payload

    def read_file(self, path: str | Path) -> bytes:
        return self._files[_fake_absolute_path(path)]

    def fail_next(
        self,
        phase: ProjectStoragePhase,
        *,
        code: ProjectStorageErrorCode | None = None,
        message: str = "simulated Project storage failure",
    ) -> None:
        if not isinstance(phase, ProjectStoragePhase):
            raise TypeError("phase must be a ProjectStoragePhase")
        if phase is ProjectStoragePhase.CLEANUP:
            resolved_code = ProjectStorageErrorCode.REPLACE_FAILED
        else:
            resolved_code = code or _default_error_code(phase)
        if not isinstance(resolved_code, ProjectStorageErrorCode):
            raise TypeError("code must be a ProjectStorageErrorCode")
        if not isinstance(message, str):
            raise TypeError("message must be a string")
        self._failures[phase] = (resolved_code, message)

    def load_candidate(
        self, request: ProjectLoadRequest
    ) -> LoadedProjectCandidate:
        if not isinstance(request, ProjectLoadRequest):
            raise TypeError("request must be a ProjectLoadRequest")
        path = _fake_absolute_path(request.path)
        self._effects.append((request.operation_id, ProjectStoragePhase.LOAD))
        self._raise_failure(
            ProjectStoragePhase.LOAD,
            operation_id=request.operation_id,
            path=path,
        )
        payload = self._files.get(path)
        if payload is None:
            raise _storage_error(
                ProjectStorageErrorCode.SOURCE_NOT_FILE,
                "Fake Project source is not a file",
                ProjectStoragePhase.LOAD,
                request.operation_id,
                path=path,
            )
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
        target = _fake_absolute_path(request.target)
        if target in self._files and not request.replace_existing:
            raise _storage_error(
                ProjectStorageErrorCode.TARGET_EXISTS,
                "Fake Project target exists and replace was not authorized",
                ProjectStoragePhase.TEMP_CREATE,
                request.operation_id,
                path=target,
            )

        temporary_path: Path | None = None
        try:
            self._effects.append(
                (request.operation_id, ProjectStoragePhase.ROUND_TRIP)
            )
            self._raise_failure(
                ProjectStoragePhase.ROUND_TRIP,
                operation_id=request.operation_id,
                path=target,
            )
            pretty_bytes = _prepare_pretty_project_bytes(
                request.snapshot,
                operation_id=request.operation_id,
                path=target,
            )

            self._effects.append(
                (request.operation_id, ProjectStoragePhase.TEMP_CREATE)
            )
            self._raise_failure(
                ProjectStoragePhase.TEMP_CREATE,
                operation_id=request.operation_id,
                path=target,
            )
            temporary_path = self._create_exclusive_temp(
                target,
                operation_id=request.operation_id,
            )

            self._effects.append((request.operation_id, ProjectStoragePhase.WRITE))
            if ProjectStoragePhase.WRITE in self._failures:
                self._files[temporary_path] = pretty_bytes[: len(pretty_bytes) // 2]
                self._raise_failure(
                    ProjectStoragePhase.WRITE,
                    operation_id=request.operation_id,
                    path=temporary_path,
                )
            self._files[temporary_path] = pretty_bytes

            self._effects.append((request.operation_id, ProjectStoragePhase.FLUSH))
            self._raise_failure(
                ProjectStoragePhase.FLUSH,
                operation_id=request.operation_id,
                path=temporary_path,
            )

            self._effects.append((request.operation_id, ProjectStoragePhase.VERIFY))
            self._raise_failure(
                ProjectStoragePhase.VERIFY,
                operation_id=request.operation_id,
                path=temporary_path,
            )
            candidate = _candidate_from_bytes(
                self._files[temporary_path],
                path=temporary_path,
                operation_id=request.operation_id,
            )
            if not request.snapshot.matches(candidate.snapshot):
                raise _storage_error(
                    ProjectStorageErrorCode.VERIFY_FAILED,
                    "Fake Project temporary verification changed semantics",
                    ProjectStoragePhase.VERIFY,
                    request.operation_id,
                    path=temporary_path,
                )

            self._effects.append(
                (request.operation_id, ProjectStoragePhase.PUBLISH)
            )
            self._raise_failure(
                ProjectStoragePhase.PUBLISH,
                operation_id=request.operation_id,
                path=target,
            )
            if target in self._files and not request.replace_existing:
                raise _storage_error(
                    ProjectStorageErrorCode.TARGET_EXISTS,
                    "Fake Project target appeared before publication",
                    ProjectStoragePhase.PUBLISH,
                    request.operation_id,
                    path=target,
                )
            self._files[target] = self._files.pop(temporary_path)
            del self._temporary_owners[temporary_path]
            temporary_path = None
            return ProjectPublicationReceipt(
                operation_id=request.operation_id,
                target=target,
                published_sha256=request.snapshot.sha256,
                replace_existing=request.replace_existing,
                publication_method=(
                    ProjectPublicationMethod.FAKE_ATOMIC_REPLACE
                    if request.replace_existing
                    else ProjectPublicationMethod.FAKE_ATOMIC_NO_CLOBBER
                ),
                durability=ProjectDurability.SIMULATED,
                byte_count=len(pretty_bytes),
            )
        except ProjectStorageError as error:
            diagnostic = self._cleanup_owned_temp(
                temporary_path,
                operation_id=request.operation_id,
            )
            if diagnostic is not None:
                error = error.with_diagnostics(diagnostic)
            raise error

    def _create_exclusive_temp(self, target: Path, *, operation_id: str) -> Path:
        token = hashlib.sha256(operation_id.encode("utf-8")).hexdigest()[:16]
        while True:
            self._temporary_counter += 1
            path = target.with_name(
                f".{target.name}.movix-save-{token}-"
                f"fake-{self._temporary_counter:04d}.tmp"
            )
            if path not in self._files:
                break
        self._files[path] = b""
        self._temporary_owners[path] = operation_id
        self._created_temporaries.append((operation_id, path))
        return path

    def _cleanup_owned_temp(
        self,
        path: Path | None,
        *,
        operation_id: str,
    ) -> ProjectStorageDiagnostic | None:
        if path is None or self._temporary_owners.get(path) != operation_id:
            return None
        self._effects.append((operation_id, ProjectStoragePhase.CLEANUP))
        if ProjectStoragePhase.CLEANUP in self._failures:
            self._failures.pop(ProjectStoragePhase.CLEANUP)
            return ProjectStorageDiagnostic(
                code="document_cleanup_failed",
                message="Simulated cleanup failure for operation-owned temp",
                phase=ProjectStoragePhase.CLEANUP,
                path=path,
            )
        self._files.pop(path, None)
        del self._temporary_owners[path]
        return None

    def _raise_failure(
        self,
        phase: ProjectStoragePhase,
        *,
        operation_id: str,
        path: Path,
    ) -> None:
        failure = self._failures.pop(phase, None)
        if failure is None:
            return
        code, message = failure
        raise _storage_error(
            code,
            message,
            phase,
            operation_id,
            path=path,
        )


def _fake_absolute_path(path: str | Path) -> Path:
    value = Path(path)
    if not value.is_absolute():
        raise ValueError("Fake Project storage paths must be absolute")
    return value


def _default_error_code(phase: ProjectStoragePhase) -> ProjectStorageErrorCode:
    return {
        ProjectStoragePhase.LOAD: ProjectStorageErrorCode.ACCESS_DENIED,
        ProjectStoragePhase.ROUND_TRIP: ProjectStorageErrorCode.VERIFY_FAILED,
        ProjectStoragePhase.TEMP_CREATE: ProjectStorageErrorCode.TEMP_CREATE_FAILED,
        ProjectStoragePhase.WRITE: ProjectStorageErrorCode.WRITE_FAILED,
        ProjectStoragePhase.FLUSH: ProjectStorageErrorCode.WRITE_FAILED,
        ProjectStoragePhase.VERIFY: ProjectStorageErrorCode.VERIFY_FAILED,
        ProjectStoragePhase.PUBLISH: ProjectStorageErrorCode.REPLACE_FAILED,
        ProjectStoragePhase.CLEANUP: ProjectStorageErrorCode.REPLACE_FAILED,
    }[phase]


__all__ = ["FakeProjectStorage"]
