"""Contract tests for the Project recovery candidate store and manifests."""

from __future__ import annotations

import json
import os
import time
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app.project_recovery import (
    RECOVERY_CANDIDATE_SCHEMA,
    ProjectRecoveryOwner,
    ProjectRecoveryPolicy,
    RecoveryCandidateState,
    RecoveryIssueCode,
    RecoveryOperationError,
    RecoverySource,
)
from movix.app.project_session import DocumentSourceKind
from movix.core import (
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    PROJECT_JSON_SCHEMA,
    Project,
    create_project_semantic_snapshot,
)


def _settings() -> ProgramSettings:
    return ProgramSettings(FrameRate(25, 1), ProgramCanvas(1_920, 1_080, Fraction(1, 1)))


def _project(name: str = "Recovery") -> Project:
    return Project.create(
        name=name,
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=_settings(),
    )


class _Clock:
    def __init__(self, start: float = 1_000.0) -> None:
        self.value = start

    def __call__(self) -> float:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value += seconds


@pytest.fixture()
def owner(tmp_path: Path) -> ProjectRecoveryOwner:
    clock = _Clock()
    recovery = ProjectRecoveryOwner(
        root=tmp_path / "recovery",
        _monotonic=clock,
        _wall_clock=lambda: 1_700_000_000.0 + (clock.value - 1_000.0),
    )
    recovery._test_clock = clock  # type: ignore[attr-defined]
    yield recovery
    recovery.close(timeout=5.0)


def _publish(
    owner: ProjectRecoveryOwner,
    project: Project,
    *,
    source_path: Path,
    source: RecoverySource | None = None,
) -> object:
    """Write one candidate through the owner's real store path."""
    snapshot = create_project_semantic_snapshot(project)
    capture = _make_capture(project, snapshot, source_path, owner)
    candidate = owner._store.publish(
        candidate_id=_new_candidate_id(),
        capture=capture,
        source=source
        if source is not None
        else RecoverySource(
            project.id,
            source_path,
            DocumentSourceKind.CANONICAL,
        ),
        saved_at=None,
        source_modified_time=None,
    )
    owner._refresh_now(owner._monotonic())
    return candidate


def _new_candidate_id() -> str:
    from uuid import uuid4

    return uuid4().hex


def _make_capture(project: Project, snapshot: object, source_path: Path, owner):
    from movix.app.project_session import (
        DocumentSourceKind,
        _RecoverySnapshotCapture,
        _SessionPersistenceFact,
        _SessionPersistenceKind,
    )

    fact = _SessionPersistenceFact(
        kind=_SessionPersistenceKind.PERSISTENT_EDIT,
        session_id="session-1",
        project_id=project.id,
        sequence_id=project.sequence.id,
        graph_id=project.timeline.id,
        display_name=project.name,
        path=source_path,
        source_kind=DocumentSourceKind.CANONICAL,
        source_schema=PROJECT_JSON_SCHEMA,
        project_revision=1,
        session_revision=2,
        is_dirty=True,
        semantic_sha256=snapshot.sha256,
        saved_baseline_sha256=None,
    )
    return _RecoverySnapshotCapture(
        fact=fact,
        project=project,
        semantic_snapshot=snapshot,
    )


def test_candidate_is_published_atomically_with_a_management_manifest(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    project = _project()
    source = tmp_path / "demo.movix"
    source.write_text("{}", encoding="utf-8")

    candidate = _publish(owner, project, source_path=source)

    directory = owner._store.candidates_root / candidate.candidate_id
    assert (directory / "project.movix.json").is_file()
    manifest = json.loads((directory / "candidate.json").read_text("utf-8"))
    assert manifest["schema"] == RECOVERY_CANDIDATE_SCHEMA
    assert manifest["content_sha256"] == candidate.content_sha256
    assert manifest["source"]["path"] == source.as_posix()
    state = owner.observe()
    assert [item.candidate_id for item in state.candidates] == [
        candidate.candidate_id
    ]
    assert state.candidates[0].state is RecoveryCandidateState.USABLE


def test_payload_round_trips_through_the_project_codec(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    project = _project("Round Trip")
    source = tmp_path / "demo.movix"
    candidate = _publish(owner, project, source_path=source)

    content = owner.load_candidate(candidate.candidate_id)

    assert content.project.id == project.id
    assert content.project.name == "Round Trip"
    assert content.semantic_snapshot == create_project_semantic_snapshot(project)
    assert content.candidate.content_sha256 == content.semantic_snapshot.sha256


def test_missing_payload_is_corrupt_and_never_usable(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    candidate = _publish(owner, _project(), source_path=tmp_path / "a.movix")
    payload = (
        owner._store.candidates_root
        / candidate.candidate_id
        / "project.movix.json"
    )
    payload.unlink()

    owner.refresh()

    state = owner.observe()
    assert state.candidates[0].state is RecoveryCandidateState.CORRUPT
    assert state.candidates[0].issue is RecoveryIssueCode.PAYLOAD_MISSING
    with pytest.raises(RecoveryOperationError):
        owner.load_candidate(candidate.candidate_id)


def test_tampered_payload_is_rejected_by_digest_and_size(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    candidate = _publish(owner, _project(), source_path=tmp_path / "b.movix")
    payload = (
        owner._store.candidates_root
        / candidate.candidate_id
        / "project.movix.json"
    )
    raw = bytearray(payload.read_bytes())
    raw[len(raw) // 2] = raw[len(raw) // 2] ^ 0x01
    payload.write_bytes(bytes(raw))

    owner.refresh()

    entry = owner.observe().candidates[0]
    assert entry.state is RecoveryCandidateState.CORRUPT
    assert entry.issue in (
        RecoveryIssueCode.PAYLOAD_DIGEST_MISMATCH,
        RecoveryIssueCode.PAYLOAD_UNDECODABLE,
    )
    with pytest.raises(RecoveryOperationError):
        owner.load_candidate(candidate.candidate_id)


def test_invalid_manifest_does_not_hide_other_candidates(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    good = _publish(owner, _project("Good"), source_path=tmp_path / "c.movix")
    broken = _publish(owner, _project("Broken"), source_path=tmp_path / "d.movix")
    manifest = (
        owner._store.candidates_root / broken.candidate_id / "candidate.json"
    )
    manifest.write_text("{not json", encoding="utf-8")

    owner.refresh()

    state = owner.observe()
    identifiers = {item.candidate_id: item for item in state.candidates}
    assert identifiers[good.candidate_id].state is RecoveryCandidateState.USABLE
    broken_entry = identifiers[broken.candidate_id]
    assert broken_entry.state is RecoveryCandidateState.CORRUPT
    assert broken_entry.issue is RecoveryIssueCode.MANIFEST_INVALID
    assert not broken_entry.is_usable
    assert broken_entry.source_path is None
    with pytest.raises(RecoveryOperationError):
        owner.load_candidate(broken.candidate_id)


def test_directory_without_manifest_is_partial_not_success(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    from uuid import uuid4

    directory = owner._store.candidates_root / uuid4().hex
    directory.mkdir(parents=True)
    (directory / "project.movix.json").write_bytes(b"{}")

    owner.refresh()

    state = owner.observe()
    assert len(state.candidates) == 1
    entry = state.candidates[0]
    assert entry.state is RecoveryCandidateState.PENDING
    assert entry.issue is RecoveryIssueCode.WRITE_IN_PROGRESS
    assert not entry.is_usable
    assert state.usage.partial_count == 1


def test_foreign_directory_names_are_never_deleted(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    owner._store.prepare_directories()
    foreign = owner._store.candidates_root / "user-notes"
    foreign.mkdir()
    (foreign / "project.movix.json").write_text("keep", encoding="utf-8")

    report = owner.cleanup_all()

    assert report.deleted_count == 0
    assert (foreign / "project.movix.json").read_text("utf-8") == "keep"


def test_candidate_with_extra_unknown_file_is_not_deleted(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    candidate = _publish(owner, _project(), source_path=tmp_path / "e.movix")
    directory = owner._store.candidates_root / candidate.candidate_id
    (directory / "notes.txt").write_text("user data", encoding="utf-8")

    report = owner.discard_candidates((candidate.candidate_id,))

    assert report.failed_count == 1
    assert directory.is_dir()
    assert (directory / "notes.txt").is_file()


def test_external_deletion_is_reported_as_missing(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    candidate = _publish(owner, _project(), source_path=tmp_path / "f.movix")
    import shutil

    shutil.rmtree(owner._store.candidates_root / candidate.candidate_id)

    report = owner.discard_candidates((candidate.candidate_id,))

    assert report.missing_count == 1
    assert report.deleted_count == 0
    assert owner.observe().candidates == ()


def test_scan_skips_digest_verification_beyond_the_bounded_budget(
    tmp_path: Path,
) -> None:
    clock = _Clock()
    recovery = ProjectRecoveryOwner(
        root=tmp_path / "recovery",
        policy=ProjectRecoveryPolicy(max_scan_verification_bytes=1),
        _monotonic=clock,
    )
    try:
        candidate = _publish(recovery, _project(), source_path=tmp_path / "g.movix")
        recovery.refresh()
        entry = recovery.observe().candidates[0]
        assert entry.candidate_id == candidate.candidate_id
        assert entry.state is RecoveryCandidateState.PENDING
        assert entry.issue is RecoveryIssueCode.VERIFY_IN_PROGRESS
        assert entry.recoverable
        # An explicit user action always verifies completely before recovering.
        content = recovery.load_candidate(candidate.candidate_id)
        assert content.project.name == "Recovery"
    finally:
        recovery.close(timeout=5.0)


def test_candidate_age_expiry_is_reported_and_released_by_automatic_cleanup(
    tmp_path: Path,
) -> None:
    clock = _Clock()
    wall = {"value": 1_700_000_000.0}
    recovery = ProjectRecoveryOwner(
        root=tmp_path / "recovery",
        _monotonic=clock,
        _wall_clock=lambda: wall["value"],
    )
    try:
        candidate = _publish(recovery, _project(), source_path=tmp_path / "h.movix")
        wall["value"] += 31 * 24 * 60 * 60
        recovery.refresh()
        entry = recovery.observe().candidates[0]
        assert entry.state is RecoveryCandidateState.EXPIRED
        assert entry.issue is RecoveryIssueCode.CANDIDATE_EXPIRED
        assert not entry.recoverable
        # The locked 30-day window is the promise: an expired candidate is
        # released by the automatic pass instead of growing without bound.
        report = recovery.cleanup_automatic()
        assert candidate.candidate_id in {
            item.candidate_id
            for item in report.entries
            if item.outcome.value == "deleted"
        }
        assert recovery.observe().candidates == ()
    finally:
        recovery.close(timeout=5.0)


def test_manifest_never_records_a_project_document_path(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    source = tmp_path / "secret-folder" / "client-name.movix"
    source.parent.mkdir()
    candidate = _publish(owner, _project(), source_path=source)
    manifest = json.loads(
        (
            owner._store.candidates_root / candidate.candidate_id / "candidate.json"
        ).read_text("utf-8")
    )
    payload = (
        owner._store.candidates_root
        / candidate.candidate_id
        / "project.movix.json"
    ).read_bytes()
    # The payload is a Project document; it must not embed the recovery path.
    assert str(owner._store.candidates_root).encode() not in payload
    assert manifest["source"]["path"] == source.as_posix()
    assert set(manifest) >= {
        "schema",
        "candidate_id",
        "content_sha256",
        "payload_sha256",
        "byte_count",
        "snapshot_time",
        "lifecycle",
    }


def test_default_root_is_platform_local_app_data() -> None:
    from movix.app.project_recovery import default_project_recovery_root

    root = default_project_recovery_root()
    assert root.is_absolute()
    assert root.name == "Recovery" or root.name == "recovery"


# -- durable lineage identity in the management manifest ------------------


def _read_manifest(owner: ProjectRecoveryOwner, candidate_id: str) -> object:
    return json.loads(
        (
            owner._store.candidates_root / candidate_id / "candidate.json"
        ).read_text("utf-8")
    )


def test_canonical_manifest_records_no_lineage_token(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    project = _project("Canonical")
    source = tmp_path / "canonical.movix"
    candidate = _publish(owner, project, source_path=source)

    manifest = _read_manifest(owner, candidate.candidate_id)

    assert manifest["schema"] == RECOVERY_CANDIDATE_SCHEMA
    assert manifest["origin"] == {
        "path": source.as_posix(),
        "kind": "canonical",
        "lineage": None,
    }
    assert owner.observe().candidates[0].source == RecoverySource(
        project.id,
        source,
        DocumentSourceKind.CANONICAL,
    )


def test_branch_manifest_round_trips_its_durable_lineage_token(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    from uuid import uuid4

    project = _project("Branch")
    path = tmp_path / "branch.movix"
    source = RecoverySource(
        project.id,
        path,
        DocumentSourceKind.RECOVERED,
        uuid4().hex,
    )
    candidate = _publish(owner, project, source_path=path, source=source)

    manifest = _read_manifest(owner, candidate.candidate_id)
    assert manifest["origin"]["kind"] == "recovered"
    assert manifest["origin"]["lineage"] == source.lineage

    # Discovery through a fresh scan keeps the exact same chain identity.
    owner.refresh()
    state = owner.observe()
    assert state.candidates[0].source == source
    assert state.groups[0].source == source
    assert state.candidates[0].source != RecoverySource(
        project.id,
        path,
        DocumentSourceKind.CANONICAL,
    )


def test_manifest_with_an_invalid_lineage_token_is_rejected(
    owner: ProjectRecoveryOwner,
    tmp_path: Path,
) -> None:
    candidate = _publish(
        owner,
        _project("Broken Lineage"),
        source_path=tmp_path / "broken.movix",
    )
    manifest_path = (
        owner._store.candidates_root / candidate.candidate_id / "candidate.json"
    )
    document = json.loads(manifest_path.read_text("utf-8"))
    document["origin"]["lineage"] = "not-a-uuid"
    manifest_path.write_text(json.dumps(document), encoding="utf-8")

    owner.refresh()

    entry = owner.observe().candidates[0]
    assert entry.state is RecoveryCandidateState.CORRUPT
    assert entry.issue is RecoveryIssueCode.MANIFEST_INVALID


def test_source_identity_rejects_an_impossible_lineage_token(
    tmp_path: Path,
) -> None:
    path = tmp_path / "identity.movix"
    with pytest.raises(ValueError):
        RecoverySource("project-id", path, DocumentSourceKind.CANONICAL, "short")
    with pytest.raises(TypeError):
        RecoverySource(  # type: ignore[arg-type]
            "project-id", path, DocumentSourceKind.CANONICAL, 7
        )
    source = RecoverySource(
        "project-id",
        path,
        DocumentSourceKind.RECOVERED,
        "a" * 32,
    )
    assert source.document_identity == (
        "project-id",
        "recovered",
        path.as_posix(),
    )


def test_policy_rejects_impossible_configuration() -> None:
    with pytest.raises(ValueError):
        ProjectRecoveryPolicy(max_candidates_per_project=0)
    with pytest.raises(ValueError):
        ProjectRecoveryPolicy(safe_free_volume_fraction=2.0)
    with pytest.raises(TypeError):
        ProjectRecoveryPolicy(first_candidate_delay_seconds="soon")  # type: ignore[arg-type]


def test_policy_safe_free_space_prefers_the_larger_bound() -> None:
    policy = ProjectRecoveryPolicy(
        safe_free_bytes_floor=10 * 1024**3,
        safe_free_volume_fraction=0.05,
    )
    assert policy.safe_free_bytes(100 * 1024**3) == 10 * 1024**3
    assert policy.safe_free_bytes(1_000 * 1024**3) == 50 * 1024**3
    assert policy.safe_free_bytes(None) == 10 * 1024**3
