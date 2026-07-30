from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from movix.core._project_semantic_snapshot import ProjectSemanticSnapshot
from movix.core._target_project import _TargetProject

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
    _PrepareProjectPublicationRequest,
    _PreparedPlanState,
    _PreparedProjectPublicationPlan,
    _ProjectPathIdentity,
    _ProjectPathInspectionPurpose,
    _ProjectPublicationDisposition,
    _ProjectPublicationOutcome,
    _candidate_from_bytes,
    _prepare_target_project_bytes,
    _prepare_pretty_project_bytes,
    _storage_error,
    _validate_preparation_identity,
    _validate_prepublication_identity,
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


class _FakeProjectPathIdentityPort:
    """Explicit Contract fake; keys model observations rather than path parsing."""

    def __init__(self) -> None:
        self._objects: dict[Path, tuple[str, bool]] = {}
        self._locations: dict[Path, tuple[str, str]] = {}
        self._inspection_counter = 0
        self._object_counter = 0
        self._failures: dict[_ProjectPathInspectionPurpose, OSError] = {}

    def define_location(
        self,
        path: str | Path,
        *,
        location_key: str,
        volume_key: str,
    ) -> None:
        absolute = _fake_absolute_path(path)
        self._locations[absolute] = (location_key, volume_key)

    def set_file(
        self,
        path: str | Path,
        *,
        object_key: str | None = None,
        is_regular_file: bool = True,
    ) -> str:
        absolute = _fake_absolute_path(path)
        self._object_counter += 1
        resolved_key = object_key or f"fake-object-{self._object_counter}"
        self._objects[absolute] = (resolved_key, is_regular_file)
        self._ensure_location(absolute)
        return resolved_key

    def set_missing(self, path: str | Path) -> None:
        absolute = _fake_absolute_path(path)
        self._objects.pop(absolute, None)
        self._ensure_location(absolute)

    def fail_next(
        self,
        purpose: _ProjectPathInspectionPurpose,
        error: OSError,
    ) -> None:
        if not isinstance(purpose, _ProjectPathInspectionPurpose):
            raise TypeError("purpose must be a _ProjectPathInspectionPurpose")
        if not isinstance(error, OSError):
            raise TypeError("error must be an OSError")
        self._failures[purpose] = error

    def inspect(
        self,
        path: Path,
        purpose: _ProjectPathInspectionPurpose,
    ) -> _ProjectPathIdentity:
        absolute = _fake_absolute_path(path)
        failure = self._failures.pop(purpose, None)
        if failure is not None:
            raise failure
        location_key, volume_key = self._ensure_location(absolute)
        observed = self._objects.get(absolute)
        self._inspection_counter += 1
        return _ProjectPathIdentity(
            requested_path=absolute,
            publication_path=absolute,
            location_key=location_key,
            object_key=None if observed is None else observed[0],
            volume_key=volume_key,
            exists=observed is not None,
            is_regular_file=False if observed is None else observed[1],
            identity_revision=f"fake-inspection-{self._inspection_counter}",
        )

    def move_object(self, source: Path, target: Path) -> None:
        source_path = _fake_absolute_path(source)
        target_path = _fake_absolute_path(target)
        observed = self._objects.pop(source_path)
        self._objects[target_path] = observed
        self._ensure_location(target_path)

    def remove_object(self, path: Path) -> None:
        self._objects.pop(_fake_absolute_path(path), None)

    def _ensure_location(self, path: Path) -> tuple[str, str]:
        current = self._locations.get(path)
        if current is None:
            current = (f"fake-location:{path}", "fake-volume")
            self._locations[path] = current
        return current


@dataclass(slots=True)
class _FakePreparedRecord:
    plan: _PreparedProjectPublicationPlan
    snapshot: ProjectSemanticSnapshot
    payload: bytes
    temporary_path: Path
    temporary_identity: _ProjectPathIdentity
    state: _PreparedPlanState = _PreparedPlanState.PREPARED


@dataclass(frozen=True, slots=True)
class _QueuedPublicationOutcome:
    disposition: _ProjectPublicationDisposition
    publish_on_unknown: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.disposition, _ProjectPublicationDisposition):
            raise TypeError("disposition must be a _ProjectPublicationDisposition")
        if not isinstance(self.publish_on_unknown, bool):
            raise TypeError("publish_on_unknown must be bool")
        if (
            self.disposition is not _ProjectPublicationDisposition.OUTCOME_UNKNOWN
            and self.publish_on_unknown
        ):
            raise ValueError("publish_on_unknown is only valid for OUTCOME_UNKNOWN")


class _FakePreparedProjectPublicationStorage:
    """Private deterministic v0.3 storage fake with the exact outcome matrix."""

    def __init__(
        self,
        files: Mapping[str | Path, bytes] | None = None,
        *,
        identity_port: _FakeProjectPathIdentityPort | None = None,
    ) -> None:
        self.identity_port = identity_port or _FakeProjectPathIdentityPort()
        self._files: dict[Path, bytes] = {}
        self._records: dict[str, _FakePreparedRecord] = {}
        self._queued_outcomes: list[_QueuedPublicationOutcome] = []
        self._temporary_counter = 0
        self._cleanup_failure = False
        self._race_after_prepublication: bytes | None = None
        for path, payload in (files or {}).items():
            self.add_file(path, payload)

    @property
    def remaining_temporaries(self) -> tuple[Path, ...]:
        return tuple(
            sorted(
                (
                    record.temporary_path
                    for record in self._records.values()
                    if record.temporary_path in self._files
                ),
                key=str,
            )
        )

    def add_file(self, path: str | Path, payload: bytes) -> None:
        absolute = _fake_absolute_path(path)
        if not isinstance(payload, bytes):
            raise TypeError("payload must be bytes")
        self._files[absolute] = payload
        self.identity_port.set_file(absolute)

    def read_file(self, path: str | Path) -> bytes:
        return self._files[_fake_absolute_path(path)]

    def queue_outcome(
        self,
        disposition: _ProjectPublicationDisposition,
        *,
        publish_on_unknown: bool = False,
    ) -> None:
        self._queued_outcomes.append(
            _QueuedPublicationOutcome(disposition, publish_on_unknown)
        )

    def fail_cleanup_once(self) -> None:
        self._cleanup_failure = True

    def replace_target_after_prepublication_once(self, payload: bytes) -> None:
        if not isinstance(payload, bytes):
            raise TypeError("payload must be bytes")
        self._race_after_prepublication = payload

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
        expected_identity = self.identity_port.inspect(
            request.target,
            _ProjectPathInspectionPurpose.PREPARE,
        )
        _validate_preparation_identity(
            expected_identity,
            replace_existing=request.replace_existing,
            operation_id=request.operation_id,
        )
        self._temporary_counter += 1
        temporary_path = request.target.with_name(
            f".{request.target.name}.movix-v03-{self._temporary_counter}.tmp"
        )
        self._files[temporary_path] = payload
        self.identity_port.set_file(temporary_path)
        temporary_identity = self.identity_port.inspect(
            temporary_path,
            _ProjectPathInspectionPurpose.TEMP_ARTIFACT,
        )
        plan = _PreparedProjectPublicationPlan(
            plan_id=str(uuid4()),
            operation_id=request.operation_id,
            target=expected_identity.publication_path,
            replace_existing=request.replace_existing,
            snapshot_sha256=request.semantic_snapshot.sha256,
            byte_count=len(payload),
            expected_target_identity=expected_identity,
            temp_artifact_id=str(uuid4()),
        )
        self._records[plan.plan_id] = _FakePreparedRecord(
            plan=plan,
            snapshot=request.semantic_snapshot,
            payload=payload,
            temporary_path=temporary_path,
            temporary_identity=temporary_identity,
        )
        return plan

    def publish_prepared(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> _ProjectPublicationOutcome:
        record = self._exact_record(plan)
        if record.state is not _PreparedPlanState.PREPARED:
            raise ValueError("prepared publication plan has already been consumed")
        try:
            actual_before = self.identity_port.inspect(
                plan.target,
                _ProjectPathInspectionPurpose.PREPUBLICATION,
            )
            _validate_prepublication_identity(plan, actual_before)
        except ProjectStorageError as error:
            return self._not_published(record, error)

        queued = (
            self._queued_outcomes.pop(0)
            if self._queued_outcomes
            else _QueuedPublicationOutcome(
                _ProjectPublicationDisposition.PUBLISHED
            )
        )
        if self._race_after_prepublication is not None:
            racing_payload = self._race_after_prepublication
            self._race_after_prepublication = None
            self.add_file(plan.target, racing_payload)
        if queued.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
            return self._not_published(
                record,
                self._publication_error(plan, "simulated publication rejection"),
            )
        if queued.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN:
            actual_hint = None
            if queued.publish_on_unknown:
                self._publish_record(record)
                actual_hint = self.identity_port.inspect(
                    plan.target,
                    _ProjectPathInspectionPurpose.POSTPUBLICATION,
                )
            record.state = _PreparedPlanState.OUTCOME_UNKNOWN
            return _ProjectPublicationOutcome(
                plan_id=plan.plan_id,
                disposition=_ProjectPublicationDisposition.OUTCOME_UNKNOWN,
                receipt=None,
                actual_target_identity=actual_hint,
                error=self._publication_error(
                    plan,
                    "simulated publication outcome is unknown",
                ),
            )

        if not plan.replace_existing and plan.target in self._files:
            return self._not_published(
                record,
                _storage_error(
                    ProjectStorageErrorCode.TARGET_EXISTS,
                    "Fake Project target appeared before atomic publication",
                    ProjectStoragePhase.PUBLISH,
                    plan.operation_id,
                    path=plan.target,
                ),
            )
        displaced_object_key = self._publish_record(record)
        actual_identity = self.identity_port.inspect(
            plan.target,
            _ProjectPathInspectionPurpose.POSTPUBLICATION,
        )
        target_matches = (
            actual_identity.exists
            and actual_identity.is_regular_file
            and actual_identity.object_key == record.temporary_identity.object_key
            and self._files[plan.target] == record.payload
        )
        displaced_matches = (
            displaced_object_key is None
            if not actual_before.exists
            else displaced_object_key == actual_before.object_key
        )
        if not target_matches or not displaced_matches:
            record.state = _PreparedPlanState.OUTCOME_UNKNOWN
            return _ProjectPublicationOutcome(
                plan_id=plan.plan_id,
                disposition=_ProjectPublicationDisposition.OUTCOME_UNKNOWN,
                receipt=None,
                actual_target_identity=actual_identity,
                error=self._publication_error(
                    plan,
                    "Fake publication correlation became ambiguous",
                ),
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
                publication_method=(
                    ProjectPublicationMethod.FAKE_ATOMIC_REPLACE
                    if plan.replace_existing
                    else ProjectPublicationMethod.FAKE_ATOMIC_NO_CLOBBER
                ),
                durability=ProjectDurability.SIMULATED,
                byte_count=plan.byte_count,
            ),
            actual_target_identity=actual_identity,
            error=None,
        )

    def discard_prepared(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> None:
        record = self._exact_record(plan)
        if record.state not in (
            _PreparedPlanState.PREPARED,
            _PreparedPlanState.NOT_PUBLISHED,
        ):
            raise ValueError(
                "only a prepared or definitely not-published plan may be discarded"
            )
        diagnostic = self._cleanup_record(record)
        record.state = _PreparedPlanState.DISCARDED
        if diagnostic is not None:
            raise _storage_error(
                ProjectStorageErrorCode.REPLACE_FAILED,
                "Could not discard fake prepared Project artifact",
                ProjectStoragePhase.CLEANUP,
                plan.operation_id,
                path=record.temporary_path,
                diagnostics=(diagnostic,),
            )

    def _exact_record(
        self,
        plan: _PreparedProjectPublicationPlan,
    ) -> _FakePreparedRecord:
        if not isinstance(plan, _PreparedProjectPublicationPlan):
            raise TypeError("plan must be a _PreparedProjectPublicationPlan")
        record = self._records.get(plan.plan_id)
        if record is None or record.plan is not plan:
            raise ValueError("plan is not the exact live prepared publication plan")
        return record

    def _publish_record(self, record: _FakePreparedRecord) -> str | None:
        displaced = self.identity_port.inspect(
            record.plan.target,
            _ProjectPathInspectionPurpose.PREPUBLICATION,
        )
        self._files[record.plan.target] = self._files.pop(record.temporary_path)
        self.identity_port.move_object(
            record.temporary_path,
            record.plan.target,
        )
        return displaced.object_key

    def _not_published(
        self,
        record: _FakePreparedRecord,
        error: ProjectStorageError,
    ) -> _ProjectPublicationOutcome:
        diagnostic = self._cleanup_record(record)
        if diagnostic is not None:
            error = error.with_diagnostics(diagnostic)
        record.state = _PreparedPlanState.NOT_PUBLISHED
        return _ProjectPublicationOutcome(
            plan_id=record.plan.plan_id,
            disposition=_ProjectPublicationDisposition.NOT_PUBLISHED,
            receipt=None,
            actual_target_identity=None,
            error=error,
        )

    def _cleanup_record(
        self,
        record: _FakePreparedRecord,
    ) -> ProjectStorageDiagnostic | None:
        if record.temporary_path not in self._files:
            return None
        if self._cleanup_failure:
            self._cleanup_failure = False
            return ProjectStorageDiagnostic(
                code="document_cleanup_failed",
                message="Simulated prepared Project cleanup failure",
                phase=ProjectStoragePhase.CLEANUP,
                path=record.temporary_path,
            )
        self._files.pop(record.temporary_path)
        self.identity_port.remove_object(record.temporary_path)
        return None

    @staticmethod
    def _publication_error(
        plan: _PreparedProjectPublicationPlan,
        message: str,
    ) -> ProjectStorageError:
        return _storage_error(
            ProjectStorageErrorCode.REPLACE_FAILED,
            message,
            ProjectStoragePhase.PUBLISH,
            plan.operation_id,
            path=plan.target,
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
