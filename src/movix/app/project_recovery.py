"""Application-global Project recovery snapshot owner.

The owner protects *unsaved durable Project content* of every registered
ProjectSession with a local, atomically published copy. It is not a second
Project truth:

* it only reads immutable captures from the per-tab ProjectSession;
* it never decides dirty, history, revision or the saved baseline;
* a failed recovery write never fails or changes an edit, Save or Close.

Storage layout (one directory per candidate, published atomically)::

    <root>/candidates/<candidate-id>/project.movix.json   Project JSON v0.12
    <root>/candidates/<candidate-id>/candidate.json       management manifest

The payload is written by the same prepared/atomic publication used by normal
Save, so a candidate only becomes usable after a verified, fsync'ed and
atomically published file exists. The management manifest is written last; a
directory without a valid manifest is an owned partial candidate, never a
successful one.

Candidates are grouped, marked and cleaned by their :class:`RecoverySource`,
the durable identity of one document lineage: the Core ``project_id`` plus the
kind and absolute path of the document the lineage started from. A path alone
cannot identify a source (a file copy, the original Project and a recovered
branch may carry the same ``project_id``), and the Core id alone cannot either.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import stat
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from queue import Empty, Full, Queue
from time import monotonic, time
from typing import Callable, Iterable, Mapping
from uuid import UUID, uuid4

from movix.core import (
    CoreError,
    EntityId,
    MediaPathFlavor,
    Project,
    ProjectDocumentContext,
    ProjectFormatError,
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.core._project_codec import project_from_bytes

from .project_session import (
    DocumentSourceKind,
    ProjectSession,
    _RecoverySnapshotCapture,
    _SessionPersistenceFact,
    _SessionPersistenceKind,
)
from .project_storage import (
    ProjectStorageError,
    _PreparedProjectPublicationPort,
    _PrepareProjectPublicationRequest,
    _ProjectPublicationDisposition,
    _StandardLibraryPreparedProjectStorage,
)


RECOVERY_CANDIDATE_SCHEMA = "movix.recovery.candidate.v3"

_PAYLOAD_FILE_NAME = "project.movix.json"
_MANIFEST_FILE_NAME = "candidate.json"
_MANIFEST_TEMP_PREFIX = ".candidate.json.tmp-"
_CANDIDATES_DIRECTORY_NAME = "candidates"

__all__ = (
    "ProjectRecoveryOwner",
    "ProjectRecoveryPolicy",
    "ProjectRecoveryState",
    "RecoveryCandidate",
    "RecoveryCandidateContent",
    "RecoveryCandidateGroup",
    "RecoveryCandidateState",
    "RecoveryCleanupEntry",
    "RecoveryCleanupOutcome",
    "RecoveryCleanupReport",
    "RecoveryIssueCode",
    "RecoveryProtection",
    "RecoveryProtectionState",
    "RecoverySource",
    "RecoveryUsage",
    "default_project_recovery_root",
)


class RecoveryIssueCode(str, Enum):
    """Closed, user-visible recovery issue vocabulary."""

    WRITE_IN_PROGRESS = "recovery_write_in_progress"
    VERIFY_IN_PROGRESS = "recovery_verify_in_progress"
    MANIFEST_INVALID = "recovery_manifest_invalid"
    PAYLOAD_MISSING = "recovery_payload_missing"
    PAYLOAD_UNREADABLE = "recovery_payload_unreadable"
    PAYLOAD_SIZE_MISMATCH = "recovery_payload_size_mismatch"
    PAYLOAD_DIGEST_MISMATCH = "recovery_payload_digest_mismatch"
    PAYLOAD_UNDECODABLE = "recovery_payload_undecodable"
    ACCESS_DENIED = "recovery_access_denied"
    STORAGE_UNAVAILABLE = "recovery_storage_unavailable"
    SOURCE_MISSING = "recovery_source_missing"
    CANDIDATE_EXPIRED = "recovery_candidate_expired"
    SUPERSEDED_BY_SAVE = "recovery_superseded_by_save"
    ABANDONED_RETAINED = "recovery_abandoned_retained"
    DISK_FULL = "recovery_disk_full"
    SAFE_FREE_SPACE_LOW = "recovery_safe_free_space_low"
    BUDGET_EXHAUSTED = "recovery_budget_exhausted"
    ALL_CANDIDATES_PROTECTED = "recovery_all_candidates_protected"
    WRITE_FAILED = "recovery_write_failed"
    PUBLICATION_UNKNOWN = "recovery_publication_unknown"
    PROTECTION_STALE = "recovery_protection_not_updated"


class RecoveryCandidateState(str, Enum):
    """Per-candidate availability; only ``USABLE`` may be recovered."""

    PENDING = "pending"
    USABLE = "usable"
    CORRUPT = "corrupt"
    UNREADABLE = "unreadable"
    EXPIRED = "expired"
    SOURCE_MISSING = "source_missing"
    SUPERSEDED = "superseded"
    ABANDONED = "abandoned"


class RecoveryProtectionState(str, Enum):
    """Per-tab protection projection owned by the recovery owner."""

    IDLE = "idle"
    PENDING = "pending"
    PROTECTED = "protected"
    NOT_UPDATED = "not_updated"
    BLOCKED = "blocked"


class RecoveryCleanupOutcome(str, Enum):
    DELETED = "deleted"
    MISSING = "missing"
    FAILED = "failed"


class _CandidateLifecycle(str, Enum):
    OPEN = "open"
    SUPERSEDED = "superseded"
    ABANDONED = "abandoned"


#: Issue codes that stop protection for reasons the user must act on. They are
#: projected as ``BLOCKED`` and never downgraded to a generic stale warning.
_BLOCKED_ISSUES: frozenset[RecoveryIssueCode] = frozenset(
    {
        RecoveryIssueCode.SAFE_FREE_SPACE_LOW,
        RecoveryIssueCode.BUDGET_EXHAUSTED,
        RecoveryIssueCode.ALL_CANDIDATES_PROTECTED,
        RecoveryIssueCode.ACCESS_DENIED,
        RecoveryIssueCode.DISK_FULL,
        RecoveryIssueCode.STORAGE_UNAVAILABLE,
    }
)


@dataclass(frozen=True, slots=True)
class RecoverySource:
    """Durable identity of one recovery source chain (one lineage).

    A source chain is one document lineage: the Core ``project_id``, the kind
    (``canonical``/``recovered``) and absolute path of the document the lineage
    started from, plus an owner-generated ``lineage`` token when the document
    identity alone is not unique.

    Save As only changes the *current* path of a lineage, so the old and the new
    path candidates of one tab stay in the same chain. ``lineage`` is ``None``
    when the document identity itself identifies the chain, which keeps the
    candidates of one file together across runs; a restored branch, and any
    new tab whose document identity is still held by another lineage, carries
    its own token instead, so two such chains can never share grouping, Save
    coverage, life-cycle marking or cleanup scope.

    Grouping, lifecycle marking and cleanup use exactly this identity. It is
    never derived from the Project name and never widened to a path fragment.
    """

    project_id: EntityId
    origin_path: Path
    origin_kind: DocumentSourceKind
    lineage: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.project_id, str) or not self.project_id.strip():
            raise ValueError("project_id must be a non-empty string")
        if not isinstance(self.origin_path, Path):
            raise TypeError("origin_path must be a Path")
        if not self.origin_path.is_absolute():
            raise ValueError("origin_path must be absolute")
        if not isinstance(self.origin_kind, DocumentSourceKind):
            raise TypeError("origin_kind must be a DocumentSourceKind")
        if self.lineage is not None:
            if not isinstance(self.lineage, str):
                raise TypeError("lineage must be a string or None")
            if not _is_candidate_id(self.lineage):
                raise ValueError(
                    "lineage must be a 32-character lowercase UUID"
                )

    @property
    def document_identity(self) -> tuple[str, str, str]:
        """The document this lineage started from, without the token."""
        return (
            self.project_id,
            self.origin_kind.value,
            self.origin_path.as_posix(),
        )


@dataclass(frozen=True, slots=True)
class ProjectRecoveryPolicy:
    """Locked product numbers for snapshot timing, retention and budget."""

    first_candidate_delay_seconds: float = 120.0
    periodic_interval_seconds: float = 300.0
    important_quiet_seconds: float = 30.0
    minimum_candidate_interval_seconds: float = 120.0
    inactive_candidate_grace_seconds: float = 60.0
    max_candidates_per_project: int = 8
    max_candidates_total: int = 80
    max_candidate_age_seconds: float = float(30 * 24 * 60 * 60)
    lifecycle_retention_seconds: float = float(7 * 24 * 60 * 60)
    total_budget_bytes: int = 2 * 1024 * 1024 * 1024
    safe_free_bytes_floor: int = 10 * 1024 * 1024 * 1024
    safe_free_volume_fraction: float = 0.05
    partial_grace_seconds: float = 900.0
    write_timeout_seconds: float = 120.0
    verification_interval_seconds: float = 30.0
    failure_retry_seconds: float = 30.0
    max_scan_verification_bytes: int = 64 * 1024 * 1024

    def __post_init__(self) -> None:
        for field_name in (
            "first_candidate_delay_seconds",
            "periodic_interval_seconds",
            "important_quiet_seconds",
            "minimum_candidate_interval_seconds",
            "inactive_candidate_grace_seconds",
            "max_candidate_age_seconds",
            "lifecycle_retention_seconds",
            "partial_grace_seconds",
            "write_timeout_seconds",
            "verification_interval_seconds",
            "failure_retry_seconds",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{field_name} must be a number")
            if value < 0:
                raise ValueError(f"{field_name} must be non-negative")
        for field_name in (
            "max_candidates_per_project",
            "max_candidates_total",
            "total_budget_bytes",
            "safe_free_bytes_floor",
            "max_scan_verification_bytes",
        ):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{field_name} must be an integer")
            if value <= 0:
                raise ValueError(f"{field_name} must be positive")
        if not 0.0 <= self.safe_free_volume_fraction <= 1.0:
            raise ValueError("safe_free_volume_fraction must be a fraction")

    def safe_free_bytes(self, volume_total_bytes: int | None) -> int:
        """``max(floor, volume share)`` for the recovery volume."""
        if volume_total_bytes is None or volume_total_bytes <= 0:
            return self.safe_free_bytes_floor
        share = int(volume_total_bytes * self.safe_free_volume_fraction)
        return max(self.safe_free_bytes_floor, share)


@dataclass(frozen=True, slots=True)
class RecoveryCandidate:
    """Immutable projection of one recovery candidate for the product surface.

    A candidate whose management manifest is missing or unreadable is still
    listed, because the product must show per-candidate state rather than hide
    an unusable entry. Such an entry has no known source, name or digest, so
    the corresponding fields are empty/``None`` and it can never be recovered.
    """

    candidate_id: str
    source: RecoverySource | None
    source_path: Path | None
    source_kind: DocumentSourceKind | None
    source_schema: str
    display_name: str
    project_id: str
    sequence_id: str
    timeline_id: str
    snapshot_time: datetime
    saved_at: datetime | None
    source_modified_time: datetime | None
    content_sha256: str
    payload_sha256: str
    saved_baseline_sha256: str | None
    byte_count: int
    state: RecoveryCandidateState
    issue: RecoveryIssueCode | None
    lifecycle: str
    recovered_at: datetime | None

    def __post_init__(self) -> None:
        if not isinstance(self.candidate_id, str) or not self.candidate_id:
            raise ValueError("candidate_id must be non-empty")
        if self.source is not None and not isinstance(self.source, RecoverySource):
            raise TypeError("source must be a RecoverySource or None")
        if self.source_path is not None and not isinstance(self.source_path, Path):
            raise TypeError("source_path must be a Path or None")
        if self.source_kind is not None and not isinstance(
            self.source_kind, DocumentSourceKind
        ):
            raise TypeError("source_kind must be a DocumentSourceKind or None")
        if not isinstance(self.state, RecoveryCandidateState):
            raise TypeError("state must be a RecoveryCandidateState")
        if self.issue is not None and not isinstance(self.issue, RecoveryIssueCode):
            raise TypeError("issue must be a RecoveryIssueCode or None")
        if self.snapshot_time.tzinfo is None:
            raise ValueError("snapshot_time must be timezone-aware")
        if isinstance(self.byte_count, bool) or not isinstance(
            self.byte_count, int
        ):
            raise TypeError("byte_count must be an integer")
        if self.byte_count < 0:
            raise ValueError("byte_count must be non-negative")

    @property
    def is_usable(self) -> bool:
        return self.state is RecoveryCandidateState.USABLE

    @property
    def recoverable(self) -> bool:
        """Whether an explicit Recover attempt may verify and open this entry.

        A structurally complete candidate whose digest check was deferred by
        the bounded scan budget is still recoverable: the explicit attempt
        verifies the full payload before anything is opened. A copy that a
        successful Save covered, or that the user explicitly discarded, is a
        read-only safety copy and stays recoverable until its retention window
        releases it.
        """
        if self.state in (
            RecoveryCandidateState.USABLE,
            RecoveryCandidateState.SUPERSEDED,
            RecoveryCandidateState.ABANDONED,
        ):
            return True
        return (
            self.state is RecoveryCandidateState.PENDING
            and self.issue is RecoveryIssueCode.VERIFY_IN_PROGRESS
        )

    @property
    def source_known(self) -> bool:
        return self.source is not None


@dataclass(frozen=True, slots=True)
class RecoveryCandidateGroup:
    """Candidates of one recovery source chain, newest first."""

    source: RecoverySource | None
    project_id: str
    display_name: str
    source_path: Path | None
    candidates: tuple[RecoveryCandidate, ...]

    @property
    def newest(self) -> RecoveryCandidate:
        return self.candidates[0]


@dataclass(frozen=True, slots=True)
class RecoveryCandidateContent:
    """Verified, decoded Project content of exactly one usable candidate."""

    candidate: RecoveryCandidate
    project: Project
    semantic_snapshot: ProjectSemanticSnapshot


@dataclass(frozen=True, slots=True)
class RecoveryProtection:
    """Owner projection of one registered session's protection state."""

    tab_id: EntityId
    session_id: EntityId
    source: RecoverySource
    project_id: str
    display_name: str
    source_path: Path
    state: RecoveryProtectionState
    is_dirty: bool
    last_success_time: datetime | None
    last_success_candidate_id: str | None
    next_due_time: datetime | None
    issue: RecoveryIssueCode | None


@dataclass(frozen=True, slots=True)
class RecoveryUsage:
    candidate_count: int
    project_count: int
    byte_count: int
    max_candidates_total: int
    max_candidates_per_project: int
    max_age_seconds: float
    budget_bytes: int
    safe_free_bytes: int
    free_bytes: int | None
    partial_count: int


@dataclass(frozen=True, slots=True)
class ProjectRecoveryState:
    candidates: tuple[RecoveryCandidate, ...]
    groups: tuple[RecoveryCandidateGroup, ...]
    protections: tuple[RecoveryProtection, ...]
    usage: RecoveryUsage
    blocked_issue: RecoveryIssueCode | None
    root: Path


@dataclass(frozen=True, slots=True)
class RecoveryCleanupEntry:
    candidate_id: str
    outcome: RecoveryCleanupOutcome
    issue: RecoveryIssueCode | None
    released_bytes: int


@dataclass(frozen=True, slots=True)
class RecoveryCleanupReport:
    entries: tuple[RecoveryCleanupEntry, ...]
    released_bytes: int

    @property
    def deleted_count(self) -> int:
        return sum(
            1
            for entry in self.entries
            if entry.outcome is RecoveryCleanupOutcome.DELETED
        )

    @property
    def failed_count(self) -> int:
        return sum(
            1
            for entry in self.entries
            if entry.outcome is RecoveryCleanupOutcome.FAILED
        )

    @property
    def missing_count(self) -> int:
        return sum(
            1
            for entry in self.entries
            if entry.outcome is RecoveryCleanupOutcome.MISSING
        )


class RecoveryOperationError(Exception):
    """Typed recovery operation failure for the product surface."""

    def __init__(
        self,
        code: RecoveryIssueCode,
        message: str,
        *,
        candidate_id: str | None = None,
    ) -> None:
        super().__init__(message)
        if not isinstance(code, RecoveryIssueCode):
            raise TypeError("code must be a RecoveryIssueCode")
        self.code = code
        self.message = message
        self.candidate_id = candidate_id

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True, slots=True)
class _CandidateManifest:
    candidate_id: str
    source: RecoverySource
    sequence_id: str
    timeline_id: str
    display_name: str
    source_path: Path
    source_kind: DocumentSourceKind
    source_schema: str
    snapshot_time: datetime
    source_modified_time: datetime | None
    saved_at: datetime | None
    saved_baseline_sha256: str | None
    content_sha256: str
    payload_sha256: str
    byte_count: int
    project_revision: int
    session_revision: int
    lifecycle: _CandidateLifecycle
    lifecycle_time: datetime | None
    recovered_at: datetime | None


class _ManifestError(Exception):
    """Private typed rejection for untrusted on-disk manifest content."""

    def __init__(self, issue: RecoveryIssueCode) -> None:
        super().__init__(issue.value)
        self.issue = issue


def _utc_now(wall_clock: Callable[[], float]) -> datetime:
    return datetime.fromtimestamp(wall_clock(), tz=timezone.utc)


def _format_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_time(value: object) -> datetime:
    if not isinstance(value, str) or not value:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID) from error
    if parsed.tzinfo is None:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    return parsed.astimezone(timezone.utc)


def _optional_time(value: object) -> datetime | None:
    if value is None:
        return None
    return _parse_time(value)


def _manifest_document(manifest: _CandidateManifest) -> dict[str, object]:
    return {
        "schema": RECOVERY_CANDIDATE_SCHEMA,
        "candidate_id": manifest.candidate_id,
        "project_id": manifest.source.project_id,
        "sequence_id": manifest.sequence_id,
        "timeline_id": manifest.timeline_id,
        "display_name": manifest.display_name,
        "source": {
            "path": manifest.source_path.as_posix(),
            "kind": manifest.source_kind.value,
            "schema": manifest.source_schema,
        },
        "origin": {
            "path": manifest.source.origin_path.as_posix(),
            "kind": manifest.source.origin_kind.value,
            "lineage": manifest.source.lineage,
        },
        "snapshot_time": _format_time(manifest.snapshot_time),
        "source_modified_time": (
            None
            if manifest.source_modified_time is None
            else _format_time(manifest.source_modified_time)
        ),
        "saved_at": (
            None if manifest.saved_at is None else _format_time(manifest.saved_at)
        ),
        "saved_baseline_sha256": manifest.saved_baseline_sha256,
        "content_sha256": manifest.content_sha256,
        "payload_sha256": manifest.payload_sha256,
        "byte_count": manifest.byte_count,
        "project_revision": manifest.project_revision,
        "session_revision": manifest.session_revision,
        "lifecycle": manifest.lifecycle.value,
        "lifecycle_time": (
            None
            if manifest.lifecycle_time is None
            else _format_time(manifest.lifecycle_time)
        ),
        "recovered_at": (
            None
            if manifest.recovered_at is None
            else _format_time(manifest.recovered_at)
        ),
    }


def _manifest_from_document(document: object) -> _CandidateManifest:
    if not isinstance(document, Mapping):
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    if document.get("schema") != RECOVERY_CANDIDATE_SCHEMA:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    source = document.get("source")
    if not isinstance(source, Mapping):
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    source_path = source.get("path")
    if not isinstance(source_path, str) or not source_path:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    try:
        source_kind = DocumentSourceKind(source.get("kind"))
    except ValueError as error:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID) from error
    source_schema = source.get("schema")
    if not isinstance(source_schema, str) or not source_schema:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    try:
        lifecycle = _CandidateLifecycle(document.get("lifecycle"))
    except ValueError as error:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID) from error
    project_id = _required_text(document, "project_id")
    candidate = _CandidateManifest(
        candidate_id=_required_text(document, "candidate_id"),
        source=_source_from_document(document, project_id=project_id),
        sequence_id=_required_text(document, "sequence_id"),
        timeline_id=_required_text(document, "timeline_id"),
        display_name=str(document.get("display_name") or ""),
        source_path=Path(source_path),
        source_kind=source_kind,
        source_schema=source_schema,
        snapshot_time=_parse_time(document.get("snapshot_time")),
        source_modified_time=_optional_time(document.get("source_modified_time")),
        saved_at=_optional_time(document.get("saved_at")),
        saved_baseline_sha256=_optional_digest(document, "saved_baseline_sha256"),
        content_sha256=_required_digest(document, "content_sha256"),
        payload_sha256=_required_digest(document, "payload_sha256"),
        byte_count=_required_int(document, "byte_count"),
        project_revision=_required_int(document, "project_revision"),
        session_revision=_required_int(document, "session_revision"),
        lifecycle=lifecycle,
        lifecycle_time=_optional_time(document.get("lifecycle_time")),
        recovered_at=_optional_time(document.get("recovered_at")),
    )
    return candidate


def _required_text(document: Mapping[str, object], key: str) -> str:
    value = document.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    return value


def _source_from_document(
    document: Mapping[str, object],
    *,
    project_id: str,
) -> RecoverySource:
    """Parse the durable source-chain identity of one candidate manifest."""
    origin = document.get("origin")
    if not isinstance(origin, Mapping):
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    origin_path = origin.get("path")
    if not isinstance(origin_path, str) or not origin_path:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    try:
        origin_kind = DocumentSourceKind(origin.get("kind"))
    except ValueError as error:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID) from error
    lineage = origin.get("lineage")
    if lineage is not None and not isinstance(lineage, str):
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    try:
        source = RecoverySource(
            project_id,
            Path(origin_path),
            origin_kind,
            lineage,
        )
    except (TypeError, ValueError) as error:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID) from error
    return source


def _required_digest(document: Mapping[str, object], key: str) -> str:
    value = document.get(key)
    if (
        not isinstance(value, str)
        or len(value) != 64
        or any(character not in "0123456789abcdef" for character in value)
    ):
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    return value


def _optional_digest(document: Mapping[str, object], key: str) -> str | None:
    if document.get(key) is None:
        return None
    return _required_digest(document, key)


def _required_int(document: Mapping[str, object], key: str) -> int:
    value = document.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID)
    return value


@dataclass(frozen=True, slots=True)
class _ScannedCandidate:
    """One directory entry observed on disk before projection."""

    candidate_id: str
    directory: Path
    manifest: _CandidateManifest | None
    payload_path: Path | None
    payload_size: int | None
    directory_modified: float
    state: RecoveryCandidateState
    issue: RecoveryIssueCode | None
    payload_verified: bool


class _RecoveryCandidateStore:
    """Private owner of the candidate directory, manifest and payload I/O."""

    def __init__(
        self,
        *,
        root: Path,
        storage: _PreparedProjectPublicationPort,
        policy: ProjectRecoveryPolicy,
        wall_clock: Callable[[], float],
    ) -> None:
        if not isinstance(root, Path) or not root.is_absolute():
            raise ValueError("recovery root must be an absolute Path")
        self._root = root
        self._storage = storage
        self._policy = policy
        self._wall_clock = wall_clock
        self._candidates_root = root / _CANDIDATES_DIRECTORY_NAME

    @property
    def root(self) -> Path:
        return self._root

    @property
    def candidates_root(self) -> Path:
        return self._candidates_root

    def prepare_directories(self) -> None:
        self._candidates_root.mkdir(parents=True, exist_ok=True)

    def publish(
        self,
        *,
        candidate_id: str,
        capture: _RecoverySnapshotCapture,
        source: RecoverySource,
        saved_at: datetime | None,
        source_modified_time: datetime | None,
    ) -> RecoveryCandidate:
        """Publish one complete candidate; a partial directory is not usable."""
        _validate_candidate_id(candidate_id)
        if not isinstance(source, RecoverySource):
            raise TypeError("source must be a RecoverySource")
        self.prepare_directories()
        directory = self._candidates_root / candidate_id
        directory.mkdir(parents=False, exist_ok=False)
        payload_target = directory / _PAYLOAD_FILE_NAME
        context = _document_context_for(capture.fact.path)
        plan = self._storage.prepare_publication(
            _PrepareProjectPublicationRequest(
                operation_id=f"recovery-{candidate_id}",
                project=capture.project,
                semantic_snapshot=capture.semantic_snapshot,
                target=payload_target,
                replace_existing=False,
                document_context=context,
            )
        )
        outcome = self._storage.publish_prepared(plan)
        if outcome.disposition is not _ProjectPublicationDisposition.PUBLISHED:
            if outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
                self._storage.discard_prepared(plan)
                self._remove_partial_directory(directory)
                raise _write_error(
                    outcome.error,
                    RecoveryIssueCode.WRITE_FAILED,
                )
            raise RecoveryOperationError(
                RecoveryIssueCode.PUBLICATION_UNKNOWN,
                "Recovery candidate publication outcome is unknown",
                candidate_id=candidate_id,
            )
        receipt = outcome.receipt
        if receipt is None:  # pragma: no cover - disposition matrix guarantees it
            raise RecoveryOperationError(
                RecoveryIssueCode.PUBLICATION_UNKNOWN,
                "Recovery candidate publication produced no receipt",
                candidate_id=candidate_id,
            )
        payload_sha256, byte_count = _digest_file(payload_target)
        manifest = _CandidateManifest(
            candidate_id=candidate_id,
            source=source,
            sequence_id=capture.fact.sequence_id,
            timeline_id=capture.fact.graph_id,
            display_name=capture.fact.display_name,
            source_path=capture.fact.path,
            source_kind=capture.fact.source_kind,
            source_schema=capture.fact.source_schema,
            snapshot_time=_utc_now(self._wall_clock),
            source_modified_time=source_modified_time,
            saved_at=saved_at,
            saved_baseline_sha256=capture.fact.saved_baseline_sha256,
            content_sha256=capture.semantic_snapshot.sha256,
            payload_sha256=payload_sha256,
            byte_count=min(byte_count, receipt.byte_count or byte_count),
            project_revision=capture.fact.project_revision,
            session_revision=capture.fact.session_revision,
            lifecycle=_CandidateLifecycle.OPEN,
            lifecycle_time=None,
            recovered_at=None,
        )
        self._write_manifest(directory, manifest)
        return _candidate_projection(
            manifest,
            state=RecoveryCandidateState.USABLE,
            issue=None,
        )

    def scan(self) -> tuple[_ScannedCandidate, ...]:
        """Observe every owned candidate directory without trusting its content."""
        try:
            entries = list(os.scandir(self._candidates_root))
        except FileNotFoundError:
            return ()
        except OSError as error:
            raise RecoveryOperationError(
                RecoveryIssueCode.STORAGE_UNAVAILABLE,
                f"Recovery directory cannot be read: {error}",
            ) from error
        scanned: list[_ScannedCandidate] = []
        verification_budget = self._policy.max_scan_verification_bytes
        for entry in entries:
            if not entry.is_dir(follow_symlinks=False):
                continue
            candidate_id = entry.name
            if not _is_candidate_id(candidate_id):
                continue
            try:
                directory = Path(entry.path)
                modified = entry.stat(follow_symlinks=False).st_mtime
            except OSError:
                continue
            scanned.append(
                self._inspect_directory(
                    candidate_id,
                    directory,
                    modified,
                    verification_budget,
                )
            )
            candidate = scanned[-1]
            if candidate.state is RecoveryCandidateState.USABLE and (
                candidate.payload_verified
            ):
                verification_budget -= candidate.payload_size or 0
        scanned.sort(
            key=lambda item: (
                item.manifest.snapshot_time
                if item.manifest is not None
                else datetime.fromtimestamp(
                item.directory_modified, tz=timezone.utc
            )
            ),
            reverse=True,
        )
        return tuple(scanned)

    def load_payload(
        self,
        candidate: _CandidateManifest,
        *,
        directory: Path,
    ) -> bytes:
        payload_path = directory / _PAYLOAD_FILE_NAME
        try:
            payload = payload_path.read_bytes()
        except FileNotFoundError as error:
            raise RecoveryOperationError(
                RecoveryIssueCode.PAYLOAD_MISSING,
                "Recovery candidate payload is missing",
                candidate_id=candidate.candidate_id,
            ) from error
        except PermissionError as error:
            raise RecoveryOperationError(
                RecoveryIssueCode.ACCESS_DENIED,
                "Recovery candidate payload cannot be read",
                candidate_id=candidate.candidate_id,
            ) from error
        except OSError as error:
            raise RecoveryOperationError(
                RecoveryIssueCode.PAYLOAD_UNREADABLE,
                f"Recovery candidate payload cannot be read: {error}",
                candidate_id=candidate.candidate_id,
            ) from error
        if len(payload) != candidate.byte_count:
            raise RecoveryOperationError(
                RecoveryIssueCode.PAYLOAD_SIZE_MISMATCH,
                "Recovery candidate payload size does not match its manifest",
                candidate_id=candidate.candidate_id,
            )
        if hashlib.sha256(payload).hexdigest() != candidate.payload_sha256:
            raise RecoveryOperationError(
                RecoveryIssueCode.PAYLOAD_DIGEST_MISMATCH,
                "Recovery candidate payload does not match its recorded digest",
                candidate_id=candidate.candidate_id,
            )
        return payload

    def mark_lifecycle(
        self,
        candidate: _CandidateManifest,
        *,
        directory: Path,
        lifecycle: _CandidateLifecycle,
        recovered: bool = False,
    ) -> _CandidateManifest:
        now = _utc_now(self._wall_clock)
        updated = replace(
            candidate,
            lifecycle=lifecycle,
            lifecycle_time=now,
            recovered_at=(candidate.recovered_at if not recovered else now),
        )
        self._write_manifest(directory, updated)
        return updated

    def delete(self, candidate_id: str) -> RecoveryCleanupEntry:
        """Delete one owned candidate without widening the deletion scope."""
        _validate_candidate_id(candidate_id)
        directory = self._candidates_root / candidate_id
        if not directory.is_dir():
            return RecoveryCleanupEntry(
                candidate_id,
                RecoveryCleanupOutcome.MISSING,
                None,
                0,
            )
        try:
            names = tuple(entry.name for entry in os.scandir(directory))
        except FileNotFoundError:
            return RecoveryCleanupEntry(
                candidate_id,
                RecoveryCleanupOutcome.MISSING,
                None,
                0,
            )
        except OSError as error:
            return RecoveryCleanupEntry(
                candidate_id,
                RecoveryCleanupOutcome.FAILED,
                _issue_for_os_error(error),
                0,
            )
        owned = _owned_names(names)
        if len(owned) != len(names) or not owned:
            # Not provably ours: refuse instead of deleting part of a directory
            # this mechanism did not create.
            return RecoveryCleanupEntry(
                candidate_id,
                RecoveryCleanupOutcome.FAILED,
                RecoveryIssueCode.MANIFEST_INVALID,
                0,
            )
        try:
            manifest = self._read_manifest(directory)
        except (_ManifestError, OSError):
            manifest = None
        if manifest is not None and manifest.candidate_id != candidate_id:
            return RecoveryCleanupEntry(
                candidate_id,
                RecoveryCleanupOutcome.FAILED,
                RecoveryIssueCode.MANIFEST_INVALID,
                0,
            )
        released = 0
        for name in owned:
            path = directory / name
            try:
                size = path.stat().st_size
                path.unlink()
            except FileNotFoundError:
                continue
            except OSError as error:
                return RecoveryCleanupEntry(
                    candidate_id,
                    RecoveryCleanupOutcome.FAILED,
                    _issue_for_os_error(error),
                    released,
                )
            released += size
        try:
            directory.rmdir()
        except OSError as error:
            return RecoveryCleanupEntry(
                candidate_id,
                RecoveryCleanupOutcome.FAILED,
                _issue_for_os_error(error),
                released,
            )
        return RecoveryCleanupEntry(
            candidate_id,
            RecoveryCleanupOutcome.DELETED,
            None,
            released,
        )

    def free_space(self) -> tuple[int, int] | None:
        """Free/total bytes of the volume that holds the recovery directory.

        The root may not exist yet (first run), so the deepest existing
        ancestor is measured instead of reporting an unavailable volume.
        """
        probe = self._root
        while True:
            try:
                usage = shutil.disk_usage(probe)
            except OSError:
                parent = probe.parent
                if parent == probe:
                    return None
                probe = parent
                continue
            return usage.free, usage.total

    def _inspect_directory(
        self,
        candidate_id: str,
        directory: Path,
        modified: float,
        verification_budget: int,
    ) -> _ScannedCandidate:
        payload_path = directory / _PAYLOAD_FILE_NAME
        try:
            manifest = self._read_manifest(directory)
        except PermissionError:
            return _ScannedCandidate(
                candidate_id,
                directory,
                None,
                None,
                None,
                modified,
                RecoveryCandidateState.UNREADABLE,
                RecoveryIssueCode.ACCESS_DENIED,
                False,
            )
        except _ManifestError:
            payload_size = _safe_size(payload_path)
            return _ScannedCandidate(
                candidate_id,
                directory,
                None,
                payload_path,
                payload_size,
                modified,
                RecoveryCandidateState.CORRUPT,
                RecoveryIssueCode.MANIFEST_INVALID,
                False,
            )
        except OSError:
            return _ScannedCandidate(
                candidate_id,
                directory,
                None,
                None,
                None,
                modified,
                RecoveryCandidateState.UNREADABLE,
                RecoveryIssueCode.PAYLOAD_UNREADABLE,
                False,
            )
        if manifest is None:
            return _ScannedCandidate(
                candidate_id,
                directory,
                None,
                None,
                None,
                modified,
                RecoveryCandidateState.PENDING,
                RecoveryIssueCode.WRITE_IN_PROGRESS,
                False,
            )
        try:
            payload_stat = payload_path.stat()
        except FileNotFoundError:
            return _ScannedCandidate(
                candidate_id,
                directory,
                manifest,
                None,
                None,
                modified,
                RecoveryCandidateState.CORRUPT,
                RecoveryIssueCode.PAYLOAD_MISSING,
                False,
            )
        except OSError:
            return _ScannedCandidate(
                candidate_id,
                directory,
                manifest,
                payload_path,
                None,
                modified,
                RecoveryCandidateState.UNREADABLE,
                RecoveryIssueCode.PAYLOAD_UNREADABLE,
                False,
            )
        if not stat.S_ISREG(payload_stat.st_mode):
            return _ScannedCandidate(
                candidate_id,
                directory,
                manifest,
                payload_path,
                None,
                modified,
                RecoveryCandidateState.CORRUPT,
                RecoveryIssueCode.PAYLOAD_UNREADABLE,
                False,
            )
        if payload_stat.st_size != manifest.byte_count:
            return _ScannedCandidate(
                candidate_id,
                directory,
                manifest,
                payload_path,
                payload_stat.st_size,
                modified,
                RecoveryCandidateState.CORRUPT,
                RecoveryIssueCode.PAYLOAD_SIZE_MISMATCH,
                False,
            )
        if manifest.byte_count > verification_budget:
            return _ScannedCandidate(
                candidate_id,
                directory,
                manifest,
                payload_path,
                payload_stat.st_size,
                modified,
                RecoveryCandidateState.PENDING,
                RecoveryIssueCode.VERIFY_IN_PROGRESS,
                False,
            )
        try:
            verified = (
                _digest_file(payload_path)[0] == manifest.payload_sha256
            )
        except OSError:
            return _ScannedCandidate(
                candidate_id,
                directory,
                manifest,
                payload_path,
                payload_stat.st_size,
                modified,
                RecoveryCandidateState.UNREADABLE,
                RecoveryIssueCode.PAYLOAD_UNREADABLE,
                False,
            )
        if not verified:
            return _ScannedCandidate(
                candidate_id,
                directory,
                manifest,
                payload_path,
                payload_stat.st_size,
                modified,
                RecoveryCandidateState.CORRUPT,
                RecoveryIssueCode.PAYLOAD_DIGEST_MISMATCH,
                False,
            )
        return _ScannedCandidate(
            candidate_id,
            directory,
            manifest,
            payload_path,
            payload_stat.st_size,
            modified,
            RecoveryCandidateState.USABLE,
            None,
            True,
        )

    def _read_manifest(self, directory: Path) -> _CandidateManifest | None:
        path = directory / _MANIFEST_FILE_NAME
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return None
        try:
            document = json.loads(raw.decode("utf-8"))
            return _manifest_from_document(document)
        except (_ManifestError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise _ManifestError(RecoveryIssueCode.MANIFEST_INVALID) from error

    def _write_manifest(
        self,
        directory: Path,
        manifest: _CandidateManifest,
    ) -> None:
        payload = json.dumps(
            _manifest_document(manifest),
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
        temporary = directory / f"{_MANIFEST_TEMP_PREFIX}{uuid4().hex}"
        try:
            descriptor = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
            )
            try:
                os.write(descriptor, payload)
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            os.replace(temporary, directory / _MANIFEST_FILE_NAME)
        except PermissionError as error:
            _discard_path(temporary)
            raise RecoveryOperationError(
                RecoveryIssueCode.ACCESS_DENIED,
                "Recovery candidate manifest cannot be written",
                candidate_id=manifest.candidate_id,
            ) from error
        except OSError as error:
            _discard_path(temporary)
            raise RecoveryOperationError(
                _issue_for_os_error(error),
                f"Recovery candidate manifest cannot be written: {error}",
                candidate_id=manifest.candidate_id,
            ) from error

    def _remove_partial_directory(self, directory: Path) -> None:
        for name in _owned_file_names(directory):
            _discard_path(directory / name)
        try:
            directory.rmdir()
        except OSError:
            return


def _owned_names(names: tuple[str, ...]) -> tuple[str, ...]:
    """Return only the file names this owner is allowed to delete.

    Anything else means the directory is not provably owned by this mechanism,
    so the caller must refuse rather than widen the deletion scope.
    """
    return tuple(
        name
        for name in names
        if name == _PAYLOAD_FILE_NAME
        or name == _MANIFEST_FILE_NAME
        or name.startswith(_MANIFEST_TEMP_PREFIX)
        or name.startswith(f".{_PAYLOAD_FILE_NAME}.")
    )


def _owned_file_names(directory: Path) -> tuple[str, ...]:
    """Return only the owned file names of one candidate directory."""
    try:
        names = tuple(entry.name for entry in os.scandir(directory))
    except OSError:
        return ()
    return _owned_names(names)



def _discard_path(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        return


def _issue_for_os_error(error: OSError) -> RecoveryIssueCode:
    winerror = getattr(error, "winerror", None)
    if (
        error.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1))
        or winerror == 112
    ):
        return RecoveryIssueCode.DISK_FULL
    if isinstance(error, PermissionError) or error.errno in (
        errno.EACCES,
        errno.EPERM,
    ) or winerror == 5:
        return RecoveryIssueCode.ACCESS_DENIED
    return RecoveryIssueCode.WRITE_FAILED


def _write_error(
    error: ProjectStorageError | None,
    fallback: RecoveryIssueCode,
) -> RecoveryOperationError:
    if error is None:
        return RecoveryOperationError(
            fallback,
            "Recovery candidate could not be written",
        )
    code = error.code.value
    if code in (
        "document_disk_full",
        "document_write_failed",
    ):
        issue = RecoveryIssueCode.DISK_FULL
    elif code in (
        "document_access_denied",
        "document_permission_denied",
        "document_sharing_violation",
    ):
        issue = RecoveryIssueCode.ACCESS_DENIED
    elif code in (
        "document_atomic_publish_unsupported",
        "document_replace_failed",
    ):
        issue = RecoveryIssueCode.PUBLICATION_UNKNOWN
    else:
        issue = fallback
    return RecoveryOperationError(issue, error.message)


def _safe_size(path: Path) -> int | None:
    try:
        status = path.stat()
    except OSError:
        return None
    return status.st_size


def _digest_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    byte_count = 0
    with path.open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
            byte_count += len(block)
    return digest.hexdigest(), byte_count


def _is_candidate_id(value: str) -> bool:
    if not isinstance(value, str) or len(value) != 32:
        return False
    try:
        parsed = UUID(hex=value)
    except ValueError:
        return False
    return parsed.hex == value.lower()


def _validate_candidate_id(value: object) -> None:
    if not isinstance(value, str) or not _is_candidate_id(value):
        raise ValueError("candidate id must be a 32-character lowercase UUID")


def _document_context_for(path: Path) -> ProjectDocumentContext:
    document_path = path.as_posix()
    if (
        len(document_path) >= 3
        and document_path[1] == ":"
        and document_path[2] == "/"
        and document_path[0].isascii()
        and document_path[0].isalpha()
    ):
        return ProjectDocumentContext(
            MediaPathFlavor.WINDOWS,
            document_path[0].upper() + document_path[1:],
        )
    if document_path.startswith("//"):
        return ProjectDocumentContext(MediaPathFlavor.WINDOWS, document_path)
    return ProjectDocumentContext(MediaPathFlavor.POSIX, document_path)


def _unknown_candidate(entry: _ScannedCandidate) -> RecoveryCandidate:
    """Project one candidate directory whose manifest is absent or unreadable."""
    return RecoveryCandidate(
        candidate_id=entry.candidate_id,
        source=None,
        source_path=None,
        source_kind=None,
        source_schema="",
        display_name="",
        project_id="",
        sequence_id="",
        timeline_id="",
        snapshot_time=datetime.fromtimestamp(
            entry.directory_modified, tz=timezone.utc
        ),
        saved_at=None,
        source_modified_time=None,
        content_sha256="",
        payload_sha256="",
        saved_baseline_sha256=None,
        byte_count=entry.payload_size or 0,
        state=entry.state,
        issue=entry.issue,
        lifecycle=_CandidateLifecycle.OPEN.value,
        recovered_at=None,
    )


def _candidate_projection(
    manifest: _CandidateManifest,
    *,
    state: RecoveryCandidateState,
    issue: RecoveryIssueCode | None,
) -> RecoveryCandidate:
    return RecoveryCandidate(
        candidate_id=manifest.candidate_id,
        source=manifest.source,
        source_path=manifest.source_path,
        source_kind=manifest.source_kind,
        source_schema=manifest.source_schema,
        display_name=manifest.display_name,
        project_id=manifest.source.project_id,
        sequence_id=manifest.sequence_id,
        timeline_id=manifest.timeline_id,
        snapshot_time=manifest.snapshot_time,
        saved_at=manifest.saved_at,
        source_modified_time=manifest.source_modified_time,
        content_sha256=manifest.content_sha256,
        payload_sha256=manifest.payload_sha256,
        saved_baseline_sha256=manifest.saved_baseline_sha256,
        byte_count=manifest.byte_count,
        state=state,
        issue=issue,
        lifecycle=manifest.lifecycle.value,
        recovered_at=manifest.recovered_at,
    )


def default_project_recovery_root() -> Path:
    """Return the product default recovery directory for this platform."""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        if base:
            return Path(base) / "Movix" / "Recovery"
        return Path.home() / "AppData" / "Local" / "Movix" / "Recovery"
    if os.name == "posix":
        base = os.environ.get("XDG_DATA_HOME")
        if base:
            return Path(base) / "movix" / "recovery"
        return Path.home() / ".local" / "share" / "movix" / "recovery"
    raise RuntimeError("Project recovery has no supported default directory")


@dataclass(slots=True)
class _Protection:
    """Owner-internal protection bookkeeping for one registered session."""

    tab_id: EntityId
    session: ProjectSession
    origin: RecoverySource
    display_name: str
    current_path: Path
    dirty: bool
    source: RecoverySource | None = None
    dirty_since: float | None = None
    episode: int = 0
    protected_episode: int = -1
    important_since: float | None = None
    last_attempt: float | None = None
    last_success: float | None = None
    last_success_time: datetime | None = None
    last_success_candidate_id: str | None = None
    saved_at: datetime | None = None
    saved_baseline_sha256: str | None = None
    issue: RecoveryIssueCode | None = None
    in_flight_candidate_id: str | None = None
    in_flight_since: float | None = None
    in_flight_fact: _SessionPersistenceFact | None = None
    in_flight_episode: int | None = None
    in_flight_timed_out: bool = False
    retry_not_before: float | None = None
    disposed: Callable[[], None] | None = None

    @property
    def session_id(self) -> EntityId:
        return self.session.session_id

    @property
    def project_id(self) -> str:
        return self.origin.project_id

    @property
    def resolved_source(self) -> RecoverySource:
        """The identity this protection has, or its provisional document one."""
        return self.source if self.source is not None else self.origin


@dataclass(frozen=True, slots=True)
class _WriteJob:
    candidate_id: str
    session_id: EntityId
    tab_id: EntityId
    source: RecoverySource
    capture: _RecoverySnapshotCapture
    episode: int
    saved_at: datetime | None
    source_modified_time: datetime | None
    submitted_at: float


@dataclass(frozen=True, slots=True)
class _WriteOutcome:
    candidate_id: str
    session_id: EntityId
    tab_id: EntityId
    episode: int
    candidate: RecoveryCandidate | None
    issue: RecoveryIssueCode | None
    message: str | None


_MAINTENANCE_JOB = "maintenance"


class _RecoveryWorker:
    """One bounded background thread for candidate writes and maintenance."""

    _QUEUE_LIMIT = 4

    def __init__(self, handler: Callable[[object], _WriteOutcome | None]) -> None:
        self._handler = handler
        self._queue: Queue[object] = Queue(maxsize=self._QUEUE_LIMIT)
        self._outcomes: Queue[_WriteOutcome] = Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stopped = False
        self._busy = False

    def submit(self, job: object) -> bool:
        with self._lock:
            if self._stopped:
                return False
            self._start_locked()
            try:
                self._queue.put_nowait(job)
            except Full:
                return False
            return True

    def drain(self) -> tuple[_WriteOutcome, ...]:
        drained: list[_WriteOutcome] = []
        while True:
            try:
                drained.append(self._outcomes.get_nowait())
            except Empty:
                break
        return tuple(drained)

    def idle(self) -> bool:
        with self._lock:
            return not self._busy and self._queue.empty()

    def flush(self, timeout: float) -> bool:
        waited = 0.0
        while waited < timeout:
            if self.idle():
                return True
            threading.Event().wait(0.01)
            waited += 0.01
        return self.idle()

    def close(self, timeout: float) -> None:
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            thread = self._thread
            self._thread = None
        if thread is None:
            return
        try:
            self._queue.put_nowait(_MAINTENANCE_JOB)
        except Full:
            pass
        thread.join(timeout)

    def _start_locked(self) -> None:
        if self._thread is not None:
            return
        thread = threading.Thread(
            target=self._run,
            name="movix-project-recovery",
            daemon=True,
        )
        self._thread = thread
        thread.start()

    def _run(self) -> None:
        while True:
            with self._lock:
                if self._stopped:
                    return
                self._busy = False
            try:
                job = self._queue.get(timeout=0.2)
            except Empty:
                continue
            with self._lock:
                if self._stopped:
                    return
                self._busy = True
            if job == _MAINTENANCE_JOB:
                with self._lock:
                    if self._stopped and self._queue.empty():
                        self._busy = False
                        return
                continue
            try:
                outcome = self._handler(job)
            except BaseException:
                continue
            if outcome is not None:
                self._outcomes.put(outcome)


class ProjectRecoveryOwner:
    """Application-global owner of recovery snapshots and candidate retention.

    One instance exists per application process. It is created by the
    composition root with an explicit root directory and injected into the
    Workspace, which registers and unregisters the exact ProjectSession of each
    tab. Every durable fact the owner acts on comes from the session's own
    immutable persistence facts, never from a Widget or from a second dirty
    model.
    """

    def __init__(
        self,
        *,
        root: Path,
        policy: ProjectRecoveryPolicy | None = None,
        _storage: _PreparedProjectPublicationPort | None = None,
        _monotonic: Callable[[], float] | None = None,
        _wall_clock: Callable[[], float] | None = None,
    ) -> None:
        if not isinstance(root, Path) or not root.is_absolute():
            raise ValueError("recovery root must be an absolute Path")
        self._policy = policy or ProjectRecoveryPolicy()
        self._monotonic = _monotonic or monotonic
        self._wall_clock = _wall_clock or time
        self._lock = threading.RLock()
        self._protections: dict[EntityId, _Protection] = {}
        self._candidates_by_id: dict[str, RecoveryCandidate] = {}
        self._scanned: tuple[_ScannedCandidate, ...] = ()
        self._coverage_queue: list[tuple[RecoverySource, str | None]] = []
        self._finish_queue: list[tuple[RecoverySource, bool]] = []
        self._last_scan: float | None = None
        self._scan_dirty = True
        self._blocked_issue: RecoveryIssueCode | None = None
        self._closed = False
        self._store = _RecoveryCandidateStore(
            root=root,
            storage=_storage or _StandardLibraryPreparedProjectStorage(),
            policy=self._policy,
            wall_clock=self._wall_clock,
        )
        self._worker = _RecoveryWorker(self._run_job)

    # -- registration ---------------------------------------------------

    def _register_session(
        self,
        session: ProjectSession,
        *,
        tab_id: EntityId,
    ) -> None:
        """Start protecting one exact session; called by the Workspace."""
        if not isinstance(session, ProjectSession):
            raise TypeError("session must be a ProjectSession")
        if not isinstance(tab_id, str) or not tab_id:
            raise ValueError("tab_id must be a non-empty string")
        fact = session._recovery_fact()
        if fact is None:
            return
        now = self._monotonic()
        protection = _Protection(
            tab_id=tab_id,
            session=session,
            origin=RecoverySource(
                fact.project_id,
                fact.path,
                fact.source_kind,
            ),
            display_name=fact.display_name,
            current_path=fact.path,
            dirty=fact.is_dirty,
            dirty_since=now if fact.is_dirty else None,
            saved_baseline_sha256=fact.saved_baseline_sha256,
        )
        protection.disposed = session._subscribe_persistence(
            lambda event: self._accept_fact(tab_id, event)
        )
        stale: tuple[Callable[[], None], ...] = ()
        with self._lock:
            if self._closed:
                stale = tuple(
                    value
                    for value in (protection.disposed,) if value is not None
                )
                protection.disposed = None
            else:
                previous = self._protections.pop(protection.session_id, None)
                if previous is not None and previous.disposed is not None:
                    stale = (previous.disposed,)
                self._protections[protection.session_id] = protection
        for dispose in stale:
            dispose()
        if protection.dirty:
            # A dirty tab is protected from its first observation onward, so its
            # durable lineage identity is decided while it is still cheap to do.
            self._resolved_source(protection)

    def _resolved_source(self, protection: _Protection) -> RecoverySource:
        """Return, and freeze, the durable lineage identity of one session.

        The document identity (Core id + source kind + origin path) is the
        chain identity of an ordinary document. Two situations need an
        owner-generated token instead: a restored branch has no document of its
        own (every restore act is its own branch), and a new tab whose document
        identity is still owned by another lineage is not a continuation of it.

        Ownership is judged from everything this owner already knows, not only
        from published candidates: a live tab that started at this document has
        already moved to another path right after Save As, before any candidate
        of that path exists. Both facts are checked while the identity is frozen
        and then never re-evaluated, so isolation does not depend on the next
        snapshot having completed.
        """
        with self._lock:
            if protection.source is not None:
                return protection.source
            candidates = tuple(self._candidates_by_id.values())
            scanned = self._last_scan is not None
            live_clash = self._live_source_identity_clash(protection)
        token: str | None = None
        if protection.origin.origin_kind is DocumentSourceKind.RECOVERED:
            token = uuid4().hex
        elif live_clash:
            token = uuid4().hex
        elif not scanned:
            # No scan has observed the recovery directory yet, so a recorded
            # lineage of this identity cannot be contradicted; the provisional
            # document identity is reported and the decision is taken on the
            # next use.
            return protection.origin
        elif self._document_identity_has_moved(protection.origin, candidates):
            token = uuid4().hex
        resolved = (
            protection.origin
            if token is None
            else replace(protection.origin, lineage=token)
        )
        with self._lock:
            if protection.source is None:
                protection.source = resolved
            return protection.source

    def _live_source_identity_clash(self, protection: _Protection) -> bool:
        """Whether another live lineage already holds this document identity.

        This is the fact that covers the window between a Save As and the first
        candidate of the new path: the moved tab still owns the document
        identity, yet nothing on disk records the new path yet.
        """
        identity = protection.origin.document_identity
        with self._lock:
            others = tuple(
                item
                for item in self._protections.values()
                if item is not protection
            )
        for other in others:
            if other.origin.document_identity != identity:
                continue
            if other.resolved_source.lineage is not None:
                continue
            return True
        return False

    @staticmethod
    def _document_identity_has_moved(
        origin: RecoverySource,
        candidates: tuple[RecoveryCandidate, ...],
    ) -> bool:
        """Whether a recorded lineage owns this document identity elsewhere."""
        identity = origin.document_identity
        for candidate in candidates:
            source = candidate.source
            if source is None or source.lineage is not None:
                continue
            if source.document_identity != identity:
                continue
            if candidate.source_path != origin.origin_path:
                return True
        return False

    def _unregister_session(
        self,
        session_id: EntityId,
        *,
        discarded: bool,
    ) -> None:
        """Stop protecting a session; a late write result is discarded."""
        with self._lock:
            protection = self._protections.pop(session_id, None)
            if protection is None:
                return
            dispose = protection.disposed
            protection.disposed = None
        if dispose is not None:
            dispose()
        if discarded:
            self._mark_source_candidates(
                self._resolved_source(protection),
                lifecycle=_CandidateLifecycle.ABANDONED,
            )

    def _accept_fact(self, tab_id: EntityId, fact: _SessionPersistenceFact) -> None:
        if fact.kind is _SessionPersistenceKind.CLOSED:
            # The session is the single authority for "this tab is done".
            # A dirty terminal session means the user closed or exited with
            # Discard, so its candidates are retained as explicitly abandoned
            # copies instead of being silently deleted.
            self._finish_session(fact.session_id, discarded=fact.is_dirty)
            return
        with self._lock:
            protection = self._protections.get(fact.session_id)
            if protection is None:
                return
            now = self._monotonic()
            if fact.is_dirty and (
                not protection.dirty or protection.dirty_since is None
            ):
                # A clean -> dirty transition starts a new dirty episode. The
                # two-minute promise applies once per episode, not per edit.
                protection.dirty_since = now
                protection.episode += 1
            if not fact.is_dirty:
                protection.dirty_since = None
                protection.important_since = None
            elif fact.important:
                protection.important_since = now
            protection.dirty = fact.is_dirty
            protection.display_name = fact.display_name
            protection.current_path = fact.path
            protection.saved_baseline_sha256 = fact.saved_baseline_sha256
            if fact.kind is _SessionPersistenceKind.SAVE:
                protection.saved_at = _utc_now(self._wall_clock)
                if not fact.is_dirty:
                    protection.dirty_since = None
                protection.issue = None
                self._cover_saved_candidates(protection, fact)

    def _finish_session(self, session_id: EntityId, *, discarded: bool) -> None:
        with self._lock:
            protection = self._protections.pop(session_id, None)
            if protection is None:
                return
            dispose = protection.disposed
            protection.disposed = None
        source = self._resolved_source(protection)
        with self._lock:
            self._finish_queue.append((source, discarded))
        if dispose is not None:
            dispose()

    def _cover_saved_candidates(
        self,
        protection: _Protection,
        fact: _SessionPersistenceFact,
    ) -> None:
        """Mark candidates proven to be contained in the new saved baseline."""
        # Called with the owner lock held; recording the request keeps disk I/O
        # out of the caller's (UI) thread. The request names the exact source
        # chain, so saving one document never covers a same-id copy elsewhere.
        self._coverage_queue.append(
            (
                self._resolved_source(protection),
                fact.saved_baseline_sha256,
            )
        )

    def _apply_coverage(self) -> None:
        with self._lock:
            pending = tuple(self._coverage_queue)
            self._coverage_queue.clear()
        if not pending:
            return
        self.refresh()
        with self._lock:
            scanned = self._scanned
            candidates = dict(self._candidates_by_id)
        targets: dict[str, _ScannedCandidate] = {}
        for source, baseline_sha256 in pending:
            if baseline_sha256 is None:
                continue
            for entry in scanned:
                manifest = entry.manifest
                if manifest is None:
                    continue
                if manifest.source != source:
                    continue
                if manifest.content_sha256 != baseline_sha256:
                    continue
                if manifest.lifecycle is not _CandidateLifecycle.OPEN:
                    continue
                candidate = candidates.get(entry.candidate_id)
                if candidate is None or not candidate.is_usable:
                    continue
                targets[entry.candidate_id] = entry
        for entry in targets.values():
            assert entry.manifest is not None
            try:
                self._store.mark_lifecycle(
                    entry.manifest,
                    directory=entry.directory,
                    lifecycle=_CandidateLifecycle.SUPERSEDED,
                )
            except RecoveryOperationError:
                continue
        if targets:
            self._scan_dirty = True

    def _apply_finish(self) -> None:
        with self._lock:
            pending = tuple(self._finish_queue)
            self._finish_queue.clear()
        discarded_sources = [source for source, discarded in pending if discarded]
        for source in discarded_sources:
            self._mark_source_candidates(
                source,
                lifecycle=_CandidateLifecycle.ABANDONED,
            )

    # -- scheduling -----------------------------------------------------

    def tick(self, now: float | None = None) -> None:
        """Advance protection and adoption; cheap enough for a UI timer."""
        moment = self._monotonic() if now is None else float(now)
        self._adopt_outcomes(moment)
        self._apply_finish()
        self._apply_coverage()
        self._refresh_if_stale(moment)
        with self._lock:
            protections = tuple(self._protections.values())
        for protection in protections:
            self._advance(moment, protection)

    def note_application_inactive(self, now: float | None = None) -> None:
        """Best-effort extra candidate before the app loses the foreground."""
        moment = self._monotonic() if now is None else float(now)
        grace = self._policy.inactive_candidate_grace_seconds
        with self._lock:
            protections = tuple(self._protections.values())
        for protection in protections:
            if not protection.dirty:
                continue
            if protection.in_flight_candidate_id is not None:
                continue
            reference = (
                protection.last_success
                if protection.last_success is not None
                else protection.dirty_since
            )
            if reference is None or moment - reference < grace:
                continue
            self._submit(moment, protection, force=True)

    def retry_protection(self, *, tab_id: EntityId) -> bool:
        """Explicit user retry after a protection or cleanup failure."""
        moment = self._monotonic()
        with self._lock:
            protection = next(
                (
                    item
                    for item in self._protections.values()
                    if item.tab_id == tab_id
                ),
                None,
            )
            if protection is None:
                return False
            protection.issue = None
            protection.retry_not_before = None
            # An explicit Retry replaces whatever attempt is still tracked; a
            # stuck write cannot block the user's own corrective action.
            protection.in_flight_candidate_id = None
            protection.in_flight_since = None
            protection.in_flight_fact = None
            protection.in_flight_timed_out = False
            self._blocked_issue = None
        self._worker.submit(_MAINTENANCE_JOB)
        return self._submit(moment, protection, force=True)

    def _advance(self, moment: float, protection: _Protection) -> None:
        due = self._next_due(protection)
        overdue = due is not None and moment > due
        if protection.in_flight_candidate_id is not None:
            since = protection.in_flight_since or moment
            if moment - since > self._policy.write_timeout_seconds:
                if not protection.in_flight_timed_out:
                    # The attempt exceeded its own I/O budget. The attempt is
                    # still observed, so a late success is adopted; the product
                    # promise is already reported as broken.
                    with self._lock:
                        protection.in_flight_timed_out = True
                        protection.issue = RecoveryIssueCode.PROTECTION_STALE
                        protection.retry_not_before = (
                            moment + self._policy.failure_retry_seconds
                        )
                return
            if overdue:
                # The locked two/five-minute boundary has passed while the
                # write is still running: report the broken promise now instead
                # of waiting for the unrelated I/O timeout. The write keeps
                # running and a success restores the projection on adoption.
                self._mark_protection_degraded(protection)
            return
        if protection.retry_not_before is not None:
            # A failed or blocked attempt is retried on the bounded failure
            # cadence, never once per ticker wake-up.
            if moment < protection.retry_not_before:
                return
            protection.retry_not_before = None
        if not protection.dirty:
            if protection.issue is RecoveryIssueCode.PROTECTION_STALE:
                with self._lock:
                    protection.issue = None
            return
        if protection.dirty_since is None:
            protection.dirty_since = moment
        if due is None or moment < due:
            return
        self._submit(moment, protection, force=False)

    def _mark_protection_degraded(self, protection: _Protection) -> None:
        """Project a missed deadline without masking a blocking reason."""
        with self._lock:
            if protection.issue in _BLOCKED_ISSUES:
                return
            protection.issue = RecoveryIssueCode.PROTECTION_STALE

    def _next_due(self, protection: _Protection) -> float | None:
        """Return the next protection deadline for one dirty session.

        A *dirty episode* starts when the session becomes dirty after a
        successful save (or when the tab opens dirty). The first usable
        candidate of an episode is due within the two-minute promise; further
        candidates of the same episode follow the five-minute period.
        """
        if protection.dirty_since is None:
            return None
        last_success = protection.last_success
        if (
            last_success is None
            or protection.protected_episode != protection.episode
        ):
            due = protection.dirty_since + (
                self._policy.first_candidate_delay_seconds
            )
        else:
            due = last_success + self._policy.periodic_interval_seconds
        important_since = protection.important_since
        if important_since is not None:
            early = important_since + self._policy.important_quiet_seconds
            if last_success is not None:
                early = max(
                    early,
                    last_success
                    + self._policy.minimum_candidate_interval_seconds,
                )
            due = min(due, early)
        return due

    def _submit(
        self,
        moment: float,
        protection: _Protection,
        *,
        force: bool,
    ) -> bool:
        session = protection.session
        capacity_issue = self._capacity_issue()
        if capacity_issue is not None:
            with self._lock:
                self._blocked_issue = capacity_issue
                protection.issue = capacity_issue
                protection.retry_not_before = (
                    moment + self._policy.failure_retry_seconds
                )
            self._worker.submit(_MAINTENANCE_JOB)
            return False
        capture = session._capture_recovery_snapshot()
        if capture is None:
            return False
        candidate_id = uuid4().hex
        source_modified = _source_modified_time(protection.current_path)
        episode = protection.episode
        job = _WriteJob(
            candidate_id=candidate_id,
            session_id=protection.session_id,
            tab_id=protection.tab_id,
            source=self._resolved_source(protection),
            capture=capture,
            episode=episode,
            saved_at=protection.saved_at,
            source_modified_time=source_modified,
            submitted_at=moment,
        )
        if not self._worker.submit(job):
            with self._lock:
                protection.issue = RecoveryIssueCode.WRITE_FAILED
                protection.retry_not_before = (
                    moment + self._policy.failure_retry_seconds
                )
            return False
        with self._lock:
            protection.in_flight_candidate_id = candidate_id
            protection.in_flight_since = moment
            protection.in_flight_fact = capture.fact
            protection.in_flight_episode = episode
            protection.in_flight_timed_out = False
            protection.last_attempt = moment
        return True

    def _session_for(self, session_id: EntityId) -> ProjectSession | None:
        with self._lock:
            protection = self._protections.get(session_id)
        return None if protection is None else protection.session

    def _capacity_issue(self) -> RecoveryIssueCode | None:
        with self._lock:
            candidates = tuple(self._candidates_by_id.values())
        byte_count = sum(item.byte_count for item in candidates)
        if len(candidates) >= self._policy.max_candidates_total:
            return RecoveryIssueCode.BUDGET_EXHAUSTED
        if byte_count >= self._policy.total_budget_bytes:
            return RecoveryIssueCode.BUDGET_EXHAUSTED
        space = self._store.free_space()
        if space is None:
            return RecoveryIssueCode.STORAGE_UNAVAILABLE
        free, total = space
        if free < self._policy.safe_free_bytes(total):
            return RecoveryIssueCode.SAFE_FREE_SPACE_LOW
        return None

    # -- worker ---------------------------------------------------------

    def _run_job(self, job: object) -> _WriteOutcome | None:
        if job == _MAINTENANCE_JOB:
            self._maintain_on_disk()
            return None
        if not isinstance(job, _WriteJob):
            return None
        try:
            candidate = self._store.publish(
                candidate_id=job.candidate_id,
                capture=job.capture,
                source=job.source,
                saved_at=job.saved_at,
                source_modified_time=job.source_modified_time,
            )
        except RecoveryOperationError as error:
            return _WriteOutcome(
                job.candidate_id,
                job.session_id,
                job.tab_id,
                job.episode,
                None,
                error.code,
                error.message,
            )
        except ProjectStorageError as error:
            mapped = _write_error(error, RecoveryIssueCode.WRITE_FAILED)
            return _WriteOutcome(
                job.candidate_id,
                job.session_id,
                job.tab_id,
                job.episode,
                None,
                mapped.code,
                mapped.message,
            )
        except ProjectFormatError as error:
            return _WriteOutcome(
                job.candidate_id,
                job.session_id,
                job.tab_id,
                job.episode,
                None,
                RecoveryIssueCode.WRITE_FAILED,
                str(error),
            )
        except OSError as error:
            return _WriteOutcome(
                job.candidate_id,
                job.session_id,
                job.tab_id,
                job.episode,
                None,
                _issue_for_os_error(error),
                str(error),
            )
        self._maintain_on_disk()
        return _WriteOutcome(
            job.candidate_id,
            job.session_id,
            job.tab_id,
            job.episode,
            candidate,
            None,
            None,
        )

    def _adopt_outcomes(self, moment: float) -> None:
        for outcome in self._worker.drain():
            with self._lock:
                protection = self._protections.get(outcome.session_id)
                if protection is None:
                    # A late result never resurrects a closed tab, and never
                    # becomes that tab's protection claim.
                    continue
                if protection.in_flight_candidate_id != outcome.candidate_id:
                    continue
                protection.in_flight_candidate_id = None
                protection.in_flight_since = None
                protection.in_flight_fact = None
                protection.in_flight_episode = None
                protection.in_flight_timed_out = False
                if outcome.candidate is not None:
                    # A late success still restores the copy: it is a real,
                    # usable candidate even when its own I/O budget was
                    # exceeded or its episode already ended.
                    current_episode = outcome.episode == protection.episode
                    protection.last_success = moment
                    protection.last_success_time = outcome.candidate.snapshot_time
                    protection.last_success_candidate_id = (
                        outcome.candidate.candidate_id
                    )
                    # The copy belongs to the episode it was captured in, never
                    # to whatever episode happens to be open when it lands.
                    protection.protected_episode = outcome.episode
                    protection.retry_not_before = None
                    self._candidates_by_id[outcome.candidate.candidate_id] = (
                        outcome.candidate
                    )
                    self._scan_dirty = True
                    if current_episode:
                        protection.issue = None
                        protection.important_since = None
                        self._blocked_issue = None
                    elif protection.saved_baseline_sha256 is not None:
                        # A copy from an earlier episode may already be
                        # contained in a Save that happened since; the normal
                        # coverage proof decides its life cycle.
                        self._coverage_queue.append(
                            (
                                protection.resolved_source,
                                protection.saved_baseline_sha256,
                            )
                        )
                else:
                    protection.issue = (
                        outcome.issue or RecoveryIssueCode.WRITE_FAILED
                    )
                    protection.retry_not_before = (
                        moment + self._policy.failure_retry_seconds
                    )

    # -- observation ----------------------------------------------------

    def refresh(self) -> None:
        """Rescan the owned recovery directory (bounded metadata I/O)."""
        self._refresh_now(self._monotonic())

    def _refresh_if_stale(self, moment: float) -> None:
        with self._lock:
            last = self._last_scan
            dirty = self._scan_dirty
        if last is not None and not dirty:
            if moment - last < self._policy.verification_interval_seconds:
                return
        self._refresh_now(moment)

    def _refresh_now(self, moment: float) -> None:
        try:
            scanned = self._store.scan()
        except RecoveryOperationError as error:
            with self._lock:
                self._blocked_issue = error.code
                self._last_scan = moment
                self._scan_dirty = False
            return
        now = _utc_now(self._wall_clock)
        candidates: dict[str, RecoveryCandidate] = {}
        for entry in scanned:
            if entry.manifest is None:
                candidates[entry.candidate_id] = _unknown_candidate(entry)
                continue
            candidates[entry.candidate_id] = _candidate_projection(
                entry.manifest,
                state=_lifecycle_state(entry, now, self._policy),
                issue=_lifecycle_issue(entry, now, self._policy),
            )
        with self._lock:
            self._scanned = scanned
            self._candidates_by_id = candidates
            self._last_scan = moment
            self._scan_dirty = False

    def observe(self) -> ProjectRecoveryState:
        with self._lock:
            candidates = tuple(
                sorted(
                    self._candidates_by_id.values(),
                    key=lambda item: item.snapshot_time,
                    reverse=True,
                )
            )
            moment = self._monotonic()
            wall_now = _utc_now(self._wall_clock)
            protections = tuple(
                _protection_projection(
                    item,
                    due=self._next_due(item),
                    moment=moment,
                    wall_now=wall_now,
                )
                for item in sorted(
                    self._protections.values(),
                    key=lambda item: item.display_name.casefold(),
                )
            )
            blocked = self._blocked_issue
            scanned = self._scanned
        groups = _candidate_groups(candidates)
        byte_count = sum(item.byte_count for item in candidates)
        partial_count = sum(1 for entry in scanned if entry.manifest is None)
        space = self._store.free_space()
        free_bytes = None if space is None else space[0]
        total_bytes = None if space is None else space[1]
        usage = RecoveryUsage(
            candidate_count=len(candidates),
            project_count=len(groups),
            byte_count=byte_count,
            max_candidates_total=self._policy.max_candidates_total,
            max_candidates_per_project=self._policy.max_candidates_per_project,
            max_age_seconds=self._policy.max_candidate_age_seconds,
            budget_bytes=self._policy.total_budget_bytes,
            safe_free_bytes=self._policy.safe_free_bytes(total_bytes),
            free_bytes=free_bytes,
            partial_count=partial_count,
        )
        return ProjectRecoveryState(
            candidates=candidates,
            groups=groups,
            protections=protections,
            usage=usage,
            blocked_issue=blocked,
            root=self._store.root,
        )

    # -- recovery and maintenance ---------------------------------------

    def load_candidate(self, candidate_id: str) -> RecoveryCandidateContent:
        """Fully verify and decode one candidate, or raise a typed failure."""
        _validate_candidate_id(candidate_id)
        self.refresh()
        with self._lock:
            candidate = self._candidates_by_id.get(candidate_id)
            scanned = next(
                (
                    item
                    for item in self._scanned
                    if item.candidate_id == candidate_id
                ),
                None,
            )
        if candidate is None or scanned is None or scanned.manifest is None:
            raise RecoveryOperationError(
                RecoveryIssueCode.MANIFEST_INVALID,
                "Recovery candidate does not exist",
                candidate_id=candidate_id,
            )
        if not candidate.recoverable:
            raise RecoveryOperationError(
                candidate.issue or RecoveryIssueCode.WRITE_FAILED,
                "Recovery candidate is not usable",
                candidate_id=candidate_id,
            )
        payload = self._store.load_payload(
            scanned.manifest, directory=scanned.directory
        )
        context = _document_context_for(scanned.manifest.source_path)
        try:
            project = project_from_bytes(payload, source_context=context)
            snapshot = create_project_semantic_snapshot(project)
        except (
            CoreError,
            ProjectFormatError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
            OverflowError,
        ) as error:
            raise RecoveryOperationError(
                RecoveryIssueCode.PAYLOAD_UNDECODABLE,
                f"Recovery candidate payload cannot be decoded: {error}",
                candidate_id=candidate_id,
            ) from error
        if snapshot.sha256 != scanned.manifest.content_sha256:
            raise RecoveryOperationError(
                RecoveryIssueCode.PAYLOAD_DIGEST_MISMATCH,
                "Recovery candidate content does not match its recorded digest",
                candidate_id=candidate_id,
            )
        return RecoveryCandidateContent(
            candidate=candidate,
            project=project,
            semantic_snapshot=snapshot,
        )

    def mark_recovered(self, candidate_id: str) -> RecoveryCandidate | None:
        """Record that one candidate was explicitly restored into a tab."""
        _validate_candidate_id(candidate_id)
        self.refresh()
        with self._lock:
            scanned = next(
                (
                    item
                    for item in self._scanned
                    if item.candidate_id == candidate_id
                ),
                None,
            )
        if scanned is None or scanned.manifest is None:
            return None
        try:
            updated = self._store.mark_lifecycle(
                scanned.manifest,
                directory=scanned.directory,
                lifecycle=_CandidateLifecycle(scanned.manifest.lifecycle.value),
                recovered=True,
            )
        except RecoveryOperationError:
            return None
        projection = _candidate_projection(
            updated,
            state=RecoveryCandidateState.USABLE,
            issue=None,
        )
        with self._lock:
            self._candidates_by_id[candidate_id] = projection
        return projection

    def discard_candidates(
        self,
        candidate_ids: Iterable[str],
    ) -> RecoveryCleanupReport:
        """Explicit user deletion of exactly the selected candidates."""
        entries: list[RecoveryCleanupEntry] = []
        for candidate_id in candidate_ids:
            _validate_candidate_id(candidate_id)
            entries.append(self._store.delete(candidate_id))
        with self._lock:
            for entry in entries:
                if entry.outcome is not RecoveryCleanupOutcome.FAILED:
                    self._candidates_by_id.pop(entry.candidate_id, None)
            self._scan_dirty = True
        return _report(entries)

    def cleanup_source(self, source: RecoverySource) -> RecoveryCleanupReport:
        """Explicit user deletion of every candidate of one recovery source.

        The scope is the exact source chain. A file copy of the same Project at
        another path, or a recovered branch of the same file, is a different
        chain and is never touched by this call.
        """
        if not isinstance(source, RecoverySource):
            raise TypeError("source must be a RecoverySource")
        self.refresh()
        with self._lock:
            identifiers = tuple(
                item.candidate_id
                for item in self._candidates_by_id.values()
                if item.source == source
            )
        return self.discard_candidates(identifiers)

    def cleanup_all(self) -> RecoveryCleanupReport:
        """Explicit user deletion of every recovery candidate."""
        self.refresh()
        with self._lock:
            identifiers = tuple(self._candidates_by_id)
        return self.discard_candidates(identifiers)

    def cleanup_automatic(self) -> RecoveryCleanupReport:
        """Apply the locked retention order without touching protected items."""
        self.refresh()
        return self._delete_automatic()

    def _delete_automatic(self) -> RecoveryCleanupReport:
        with self._lock:
            scanned = self._scanned
        now = _utc_now(self._wall_clock)
        space = self._store.free_space()
        plan = _retention_plan(
            scanned,
            policy=self._policy,
            now=now,
            free_bytes=None if space is None else space[0],
            volume_bytes=None if space is None else space[1],
        )
        entries = [self._store.delete(candidate_id) for candidate_id in plan]
        with self._lock:
            for entry in entries:
                if entry.outcome is not RecoveryCleanupOutcome.FAILED:
                    self._candidates_by_id.pop(entry.candidate_id, None)
            self._scan_dirty = True
        if entries:
            self._refresh_now(self._monotonic())
        return _report(entries)

    def _mark_source_candidates(
        self,
        source: RecoverySource,
        *,
        lifecycle: _CandidateLifecycle,
    ) -> None:
        self.refresh()
        with self._lock:
            scanned = tuple(
                item
                for item in self._scanned
                if item.manifest is not None
                and item.manifest.source == source
                and item.manifest.lifecycle is _CandidateLifecycle.OPEN
            )
        for entry in scanned:
            assert entry.manifest is not None
            try:
                self._store.mark_lifecycle(
                    entry.manifest,
                    directory=entry.directory,
                    lifecycle=lifecycle,
                )
            except RecoveryOperationError:
                continue
        if scanned:
            self._refresh_now(self._monotonic())

    def _maintain_on_disk(self) -> None:
        try:
            self.refresh()
            self._delete_automatic()
        except RecoveryOperationError:
            return

    # -- lifecycle ------------------------------------------------------

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait for the background writer; used at shutdown and by tests."""
        settled = self._worker.flush(timeout)
        self._adopt_outcomes(self._monotonic())
        return settled

    def close(self, timeout: float = 5.0) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            protections = tuple(self._protections.values())
            self._protections.clear()
        for protection in protections:
            dispose = protection.disposed
            protection.disposed = None
            if dispose is not None:
                dispose()
        self._worker.close(timeout)


def _protection_projection(
    protection: _Protection,
    *,
    due: float | None,
    moment: float,
    wall_now: datetime,
) -> RecoveryProtection:
    if protection.issue is not None:
        state = RecoveryProtectionState.NOT_UPDATED
    elif not protection.dirty:
        state = RecoveryProtectionState.IDLE
    elif protection.last_success is None:
        state = RecoveryProtectionState.PENDING
    elif (
        protection.important_since is not None
        or protection.dirty_since is not None
    ):
        state = RecoveryProtectionState.PROTECTED
    else:
        state = RecoveryProtectionState.IDLE
    if protection.issue in _BLOCKED_ISSUES:
        state = RecoveryProtectionState.BLOCKED
    next_due_time = (
        None
        if due is None
        else wall_now + timedelta(seconds=due - moment)
    )
    return RecoveryProtection(
        tab_id=protection.tab_id,
        session_id=protection.session_id,
        source=protection.resolved_source,
        project_id=protection.project_id,
        display_name=protection.display_name,
        source_path=protection.current_path,
        state=state,
        is_dirty=protection.dirty,
        last_success_time=protection.last_success_time,
        last_success_candidate_id=protection.last_success_candidate_id,
        next_due_time=next_due_time,
        issue=protection.issue,
    )


def _manifest_lifecycle_state(
    manifest: _CandidateManifest,
    now: datetime,
    policy: ProjectRecoveryPolicy,
) -> RecoveryCandidateState:
    """Resolve lifecycle and expiry from the manifest alone.

    Retention never depends on whether the payload digest has been checked:
    a complete candidate whose verification was deferred by the scan budget is
    still an unresolved candidate, not an incomplete publication.
    """
    if manifest.lifecycle is _CandidateLifecycle.SUPERSEDED:
        return RecoveryCandidateState.SUPERSEDED
    if manifest.lifecycle is _CandidateLifecycle.ABANDONED:
        return RecoveryCandidateState.ABANDONED
    if now - manifest.snapshot_time > timedelta(
        seconds=policy.max_candidate_age_seconds
    ):
        return RecoveryCandidateState.EXPIRED
    return RecoveryCandidateState.USABLE


def _verification_deferred(entry: _ScannedCandidate) -> bool:
    """Whether the payload exists and only its digest check was postponed."""
    return (
        entry.manifest is not None
        and entry.state is RecoveryCandidateState.PENDING
        and entry.issue is RecoveryIssueCode.VERIFY_IN_PROGRESS
    )


#: How much recovery value one scanned directory provably has. Retention must
#: never let a directory with less value displace one with more value
#: (`RDI-REQ-018`): a newer copy that is corrupt, missing its payload or merely
#: unreadable is not "the last usable candidate" of its source.
_AVAILABLE = 3
_DEFERRED = 2
_UNKNOWN = 1
_UNAVAILABLE = 0


def _availability_rank(entry: _ScannedCandidate) -> int:
    """Classify one candidate directory by provable recovery value."""
    state = entry.state
    if state is RecoveryCandidateState.USABLE:
        return _AVAILABLE
    if _verification_deferred(entry):
        return _DEFERRED
    if state is RecoveryCandidateState.CORRUPT:
        return _UNAVAILABLE
    return _UNKNOWN


def _protected_candidate_ids(
    entries: Iterable[_ScannedCandidate],
) -> tuple[str, ...]:
    """Candidate ids of one chain that automatic cleanup must never release.

    A provably available copy and a copy whose digest check was deferred are
    protected independently, so protecting the newest deferred (or a newer
    broken) copy can never cost the last provably available copy its
    protection. A directory with no recovery value is never protected.
    """
    by_rank: dict[int, list[_ScannedCandidate]] = {}
    for entry in entries:
        by_rank.setdefault(_availability_rank(entry), []).append(entry)
    protected: list[_ScannedCandidate] = []
    for rank in (_AVAILABLE, _DEFERRED):
        candidates = by_rank.get(rank)
        if candidates:
            protected.append(max(candidates, key=_snapshot_time))
    if not protected:
        unknown = by_rank.get(_UNKNOWN)
        if unknown:
            protected.append(max(unknown, key=_snapshot_time))
    return tuple(entry.candidate_id for entry in protected)


def _lifecycle_state(
    entry: _ScannedCandidate,
    now: datetime,
    policy: ProjectRecoveryPolicy,
) -> RecoveryCandidateState:
    """Project one entry's state; a proven lifecycle wins over a pending check.

    A deferred digest check keeps its own ``PENDING`` projection (it is not
    proven usable yet) unless the candidate is already proven covered,
    abandoned or expired by its manifest.
    """
    manifest = entry.manifest
    if manifest is None:
        return entry.state
    if entry.state is RecoveryCandidateState.USABLE or _verification_deferred(
        entry
    ):
        resolved = _manifest_lifecycle_state(manifest, now, policy)
        if resolved is not RecoveryCandidateState.USABLE:
            return resolved
    return entry.state


def _lifecycle_issue(
    entry: _ScannedCandidate,
    now: datetime,
    policy: ProjectRecoveryPolicy,
) -> RecoveryIssueCode | None:
    state = _lifecycle_state(entry, now, policy)
    if state is RecoveryCandidateState.SUPERSEDED:
        return RecoveryIssueCode.SUPERSEDED_BY_SAVE
    if state is RecoveryCandidateState.ABANDONED:
        return RecoveryIssueCode.ABANDONED_RETAINED
    if state is RecoveryCandidateState.EXPIRED:
        return RecoveryIssueCode.CANDIDATE_EXPIRED
    return entry.issue


def _candidate_groups(
    candidates: tuple[RecoveryCandidate, ...],
) -> tuple[RecoveryCandidateGroup, ...]:
    """Group candidates by durable source chain; a bad candidate stays alone."""
    grouped: dict[tuple[object, ...], list[RecoveryCandidate]] = {}
    for candidate in candidates:
        source = candidate.source
        key: tuple[object, ...] = (
            ("unknown", candidate.candidate_id)
            if source is None
            else ("source", source)
        )
        grouped.setdefault(key, []).append(candidate)
    groups: list[RecoveryCandidateGroup] = []
    for items in grouped.values():
        ordered = tuple(
            sorted(items, key=lambda item: item.snapshot_time, reverse=True)
        )
        newest = ordered[0]
        groups.append(
            RecoveryCandidateGroup(
                source=newest.source,
                project_id=newest.project_id,
                display_name=newest.display_name,
                source_path=newest.source_path,
                candidates=ordered,
            )
        )
    groups.sort(key=lambda group: group.newest.snapshot_time, reverse=True)
    return tuple(groups)


def _lifecycle_retention_anchor(manifest: _CandidateManifest) -> datetime:
    """The event that starts the seven-day life-cycle retention window.

    A covered or explicitly abandoned copy is retained for seven days after the
    Save/Discard event that produced that state, never after the (possibly much
    older) snapshot time.
    """
    if manifest.lifecycle is _CandidateLifecycle.OPEN:
        return manifest.snapshot_time
    if manifest.lifecycle_time is not None:
        return manifest.lifecycle_time
    return manifest.snapshot_time


def _retention_plan(
    scanned: tuple[_ScannedCandidate, ...],
    *,
    policy: ProjectRecoveryPolicy,
    now: datetime,
    free_bytes: int | None,
    volume_bytes: int | None,
) -> tuple[str, ...]:
    """Return the ordered candidate ids automatic cleanup may delete.

    The locked order is: owned partial files, expired non-protected candidates,
    life-cycle copies past their retention window, then the oldest unprotected
    candidate of one source chain, then the global oldest unprotected candidate.
    Each source chain keeps its provably available candidates and the copy whose
    verification was deferred, so a newer broken directory can never be the
    reason the last usable candidate loses its protection.
    """
    incomplete = [entry for entry in scanned if entry.manifest is None]
    stale_partials = sorted(
        (
            entry
            for entry in incomplete
            if _partial_is_stale(entry, now, policy)
        ),
        key=lambda entry: entry.directory_modified,
    )

    total_count = 0
    total_bytes = 0
    unresolved: dict[RecoverySource, list[_ScannedCandidate]] = {}
    expired: list[_ScannedCandidate] = []
    lifecycle_groups: dict[
        tuple[RecoverySource, RecoveryCandidateState],
        list[_ScannedCandidate],
    ] = {}
    for entry in scanned:
        manifest = entry.manifest
        if manifest is None:
            continue
        total_count += 1
        total_bytes += manifest.byte_count
        state = _manifest_lifecycle_state(manifest, now, policy)
        if state is RecoveryCandidateState.EXPIRED:
            expired.append(entry)
        elif state is RecoveryCandidateState.USABLE:
            unresolved.setdefault(manifest.source, []).append(entry)
        else:
            lifecycle_groups.setdefault((manifest.source, state), []).append(
                entry
            )

    def sorting_time(entry: _ScannedCandidate) -> datetime:
        manifest = entry.manifest
        return now if manifest is None else _lifecycle_retention_anchor(manifest)

    newest_unresolved: dict[RecoverySource, tuple[str, ...]] = {}
    for source, entries in unresolved.items():
        newest_unresolved[source] = _protected_candidate_ids(entries)

    deletable_lifecycle: list[_ScannedCandidate] = []
    window = timedelta(seconds=policy.lifecycle_retention_seconds)
    for entries in lifecycle_groups.values():
        # The retained seven-day safety copies of a chain follow the same
        # availability rule: a copy that is corrupt, missing or unreadable is
        # never the retained safety copy, and an older provably available copy
        # keeps its place when a newer one is deferred.
        retained = set(_protected_candidate_ids(entries))
        for entry in entries:
            if entry.candidate_id in retained and not _window_passed(
                entry, now, window
            ):
                continue
            deletable_lifecycle.append(entry)

    unprotected: list[_ScannedCandidate] = []
    for source, entries in unresolved.items():
        for entry in entries:
            if entry.candidate_id not in newest_unresolved[source]:
                unprotected.append(entry)

    ordered: list[_ScannedCandidate] = []
    ordered.extend(stale_partials)
    ordered.extend(sorted(expired, key=sorting_time))
    ordered.extend(sorted(deletable_lifecycle, key=sorting_time))
    by_source: dict[RecoverySource, list[_ScannedCandidate]] = {}
    for entry in unprotected:
        manifest = entry.manifest
        assert manifest is not None
        by_source.setdefault(manifest.source, []).append(entry)
    for entries in by_source.values():
        ordered.extend(sorted(entries, key=sorting_time))
    ordered.extend(sorted(unprotected, key=sorting_time))

    deletable_ids = {entry.candidate_id for entry in expired}
    deletable_ids.update(entry.candidate_id for entry in deletable_lifecycle)
    unresolved_ids = {
        entry.candidate_id for entries in unresolved.values() for entry in entries
    }
    remaining_count = total_count
    remaining_bytes = total_bytes
    per_source = {
        source: len(entries) for source, entries in unresolved.items()
    }
    free = free_bytes
    safe_free = policy.safe_free_bytes(volume_bytes)
    planned: list[str] = []
    seen: set[str] = set()
    for entry in ordered:
        if entry.candidate_id in seen:
            continue
        seen.add(entry.candidate_id)
        manifest = entry.manifest
        if manifest is None:
            planned.append(entry.candidate_id)
            continue
        exceeds = (
            remaining_count > policy.max_candidates_total
            or remaining_bytes > policy.total_budget_bytes
            or (free is not None and free < safe_free)
            or any(
                value > policy.max_candidates_per_project
                for value in per_source.values()
            )
            or entry.candidate_id in deletable_ids
        )
        if not exceeds:
            continue
        planned.append(entry.candidate_id)
        remaining_count -= 1
        remaining_bytes -= manifest.byte_count
        if free is not None:
            free += manifest.byte_count
        if manifest.source in per_source and (
            entry.candidate_id in unresolved_ids
        ):
            per_source[manifest.source] = max(
                0, per_source[manifest.source] - 1
            )

    return tuple(planned)


def _snapshot_time(entry: _ScannedCandidate) -> datetime:
    """Sort key for one scanned entry; unscanned times fall back to epoch."""
    manifest = entry.manifest
    if manifest is None:
        return datetime.fromtimestamp(0, tz=timezone.utc)
    return manifest.snapshot_time


def _window_passed(
    entry: _ScannedCandidate,
    now: datetime,
    window: timedelta,
) -> bool:
    """Whether one life-cycle copy is past its own seven-day window."""
    manifest = entry.manifest
    if manifest is None:
        return True
    return now - _lifecycle_retention_anchor(manifest) > window


def _partial_is_stale(
    entry: _ScannedCandidate,
    now: datetime,
    policy: ProjectRecoveryPolicy,
) -> bool:
    modified = datetime.fromtimestamp(entry.directory_modified, tz=timezone.utc)
    return now - modified > timedelta(seconds=policy.partial_grace_seconds)


def _source_modified_time(path: Path) -> datetime | None:
    try:
        status = path.stat()
    except OSError:
        return None
    return datetime.fromtimestamp(status.st_mtime, tz=timezone.utc)


def _report(entries: list[RecoveryCleanupEntry]) -> RecoveryCleanupReport:
    released = sum(
        entry.released_bytes
        for entry in entries
        if entry.outcome is RecoveryCleanupOutcome.DELETED
    )
    return RecoveryCleanupReport(tuple(entries), released)
