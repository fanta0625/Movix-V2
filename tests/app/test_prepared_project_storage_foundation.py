from __future__ import annotations

import errno
import inspect
import json
import os
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

import movix.app as app
import movix.core as core
import movix.editing as editing
from movix.editing import ReorderTrackEdit, RenameTrackEdit
from movix.app.project_storage import (
    ProjectDurability,
    ProjectPublicationMethod,
    ProjectStorageDiagnostic,
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
    _PrepareProjectPublicationRequest,
    _PreparedProjectPublicationPlan,
    _ProjectPathInspectionPurpose,
    _ProjectPathIdentityInspectionError,
    _ProjectPublicationDisposition,
    _ProjectPublicationOutcome,
    _StandardLibraryPreparedProjectStorage,
    _StandardLibraryProjectPathIdentityPort,
    _windows_directory_is_case_sensitive,
    _storage_error,
)
from movix.app.project_storage_fakes import (
    _FakePreparedProjectPublicationStorage,
)
from movix.core import (
    FrameRate,
    MediaPathFlavor,
    ProjectDocumentContext,
    target_project_from_v04_bytes,
    target_project_to_v04_dict,
)
from movix.core._project_semantic_snapshot import (
    create_project_semantic_snapshot,
)
from movix.core._sequence_program import ProgramCanvas, ProgramSettings
from movix.core._target_project import _TargetProject


def _project(*, name: str = "Storage") -> _TargetProject:
    return _TargetProject.create(
        name=name,
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(30, 1),
            ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id=f"project-{name.lower()}",
        sequence_id=f"sequence-{name.lower()}",
        timeline_id=f"timeline-{name.lower()}",
    )


def _request(
    project: _TargetProject,
    target: Path,
    *,
    replace_existing: bool,
    operation_id: str,
):
    return _PrepareProjectPublicationRequest(
        operation_id=operation_id,
        project=project,
        semantic_snapshot=create_project_semantic_snapshot(project),
        target=target,
        replace_existing=replace_existing,
    )


def _temps(target: Path) -> list[Path]:
    return sorted(
        target.parent.glob(f".{target.name}.movix-save-*.tmp"),
        key=str,
    )


def test_snapshot_mismatch_fails_before_temp_and_preserves_target_bytes(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    old_bytes = b"existing-target-byte-for-byte"
    target.write_bytes(old_bytes)
    project = _project()
    other_snapshot = create_project_semantic_snapshot(_project(name="Other"))

    with pytest.raises(ProjectStorageError) as raised:
        _StandardLibraryPreparedProjectStorage().prepare_publication(
            _PrepareProjectPublicationRequest(
                operation_id="prepare-mismatch",
                project=project,
                semantic_snapshot=other_snapshot,
                target=target,
                replace_existing=True,
            )
        )

    assert raised.value.code is ProjectStorageErrorCode.VERIFY_FAILED
    assert raised.value.phase is ProjectStoragePhase.ROUND_TRIP
    assert target.read_bytes() == old_bytes
    assert _temps(target) == []


def test_invalid_project_fails_before_temp_and_preserves_target_bytes(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    project = _project()
    snapshot = create_project_semantic_snapshot(project)
    project._sequence = object()

    with pytest.raises(ProjectStorageError) as raised:
        _StandardLibraryPreparedProjectStorage().prepare_publication(
            _PrepareProjectPublicationRequest(
                operation_id="prepare-invalid",
                project=project,
                semantic_snapshot=snapshot,
                target=target,
                replace_existing=True,
            )
        )

    assert raised.value.code is ProjectStorageErrorCode.PROJECT_INVALID
    assert target.read_bytes() == b"old"
    assert _temps(target) == []


def test_v04_serialization_failure_happens_before_temp_or_target_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    project = _project()

    monkeypatch.setattr(
        implementation,
        "target_project_to_v04_bytes",
        lambda candidate, *, target_context: (_ for _ in ()).throw(
            ValueError("serialization failed")
        ),
    )
    with pytest.raises(ProjectStorageError) as raised:
        _StandardLibraryPreparedProjectStorage().prepare_publication(
            _request(
                project,
                target,
                replace_existing=True,
                operation_id="prepare-serialization",
            )
        )

    assert raised.value.code is ProjectStorageErrorCode.VERIFY_FAILED
    assert target.read_bytes() == b"old"
    assert _temps(target) == []


def test_prepare_keeps_target_and_leaves_verified_v04_sibling_temp(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    old_bytes = b"old"
    target.write_bytes(old_bytes)
    project = _project()
    snapshot = create_project_semantic_snapshot(project)
    storage = _StandardLibraryPreparedProjectStorage()

    plan = storage.prepare_publication(
        _PrepareProjectPublicationRequest(
            operation_id="prepare-only",
            project=project,
            semantic_snapshot=snapshot,
            target=target,
            replace_existing=True,
        )
    )

    temporary = _temps(target)
    assert target.read_bytes() == old_bytes
    assert len(temporary) == 1
    restored = target_project_from_v04_bytes(
        temporary[0].read_bytes(),
        source_context=ProjectDocumentContext(
            MediaPathFlavor.WINDOWS,
            str(target.resolve()).replace("\\", "/"),
        ),
    )
    assert create_project_semantic_snapshot(restored) == snapshot
    assert plan.operation_id == "prepare-only"
    assert plan.target == target
    assert plan.replace_existing is True
    assert plan.snapshot_sha256 == snapshot.sha256
    assert plan.byte_count == len(temporary[0].read_bytes())
    assert plan.expected_target_identity is not None
    assert plan.temp_artifact_id

    storage.discard_prepared(plan)
    assert _temps(target) == []


@pytest.mark.parametrize(
    ("hook", "expected_phase"),
    (
        ("write", ProjectStoragePhase.WRITE),
        ("flush", ProjectStoragePhase.FLUSH),
        ("verify", ProjectStoragePhase.VERIFY),
    ),
)
def test_prepare_io_failures_preserve_target_and_clean_owned_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    hook: str,
    expected_phase: ProjectStoragePhase,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    if hook == "write":
        monkeypatch.setattr(
            implementation,
            "_write_bytes",
            lambda handle, payload: (_ for _ in ()).throw(
                OSError(errno.EIO, "write failed")
            ),
        )
    elif hook == "flush":
        monkeypatch.setattr(
            implementation,
            "_flush_file",
            lambda handle: (_ for _ in ()).throw(
                OSError(errno.ENOSPC, "disk full")
            ),
        )
    else:
        monkeypatch.setattr(
            implementation,
            "_read_temporary_bytes",
            lambda path: b"corrupt-v04-temp",
        )

    with pytest.raises(ProjectStorageError) as raised:
        _StandardLibraryPreparedProjectStorage().prepare_publication(
            _request(
                _project(),
                target,
                replace_existing=True,
                operation_id=f"prepare-{hook}",
            )
        )

    assert raised.value.phase is expected_phase
    assert target.read_bytes() == b"old"
    assert _temps(target) == []


def test_no_clobber_target_appearing_after_prepare_is_not_published(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    storage = _StandardLibraryPreparedProjectStorage()
    plan = storage.prepare_publication(
        _request(
            _project(),
            target,
            replace_existing=False,
            operation_id="no-clobber-race",
        )
    )
    target.write_bytes(b"racing-writer")

    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED
    assert outcome.receipt is None
    assert outcome.actual_target_identity is None
    assert outcome.error is not None
    assert outcome.error.code is ProjectStorageErrorCode.TARGET_EXISTS
    assert target.read_bytes() == b"racing-writer"
    assert _temps(target) == []
    storage.discard_prepared(plan)


def test_replace_identity_change_before_publication_is_not_published(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    storage = _StandardLibraryPreparedProjectStorage()
    plan = storage.prepare_publication(
        _request(
            _project(),
            target,
            replace_existing=True,
            operation_id="replace-race",
        )
    )
    target.unlink()
    target.write_bytes(b"replacement-by-other-owner")

    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED
    assert outcome.error is not None
    assert outcome.error.code is ProjectStorageErrorCode.REPLACE_FAILED
    assert target.read_bytes() == b"replacement-by-other-owner"
    assert _temps(target) == []


@pytest.mark.parametrize("replace_existing", (False, True))
def test_successful_publication_returns_correlated_actual_receipt(
    tmp_path: Path,
    replace_existing: bool,
) -> None:
    target = tmp_path / f"project-{replace_existing}.movix"
    if replace_existing:
        target.write_bytes(b"old")
    project = _project(name=f"Success{replace_existing}")
    snapshot = create_project_semantic_snapshot(project)
    storage = _StandardLibraryPreparedProjectStorage()
    plan = storage.prepare_publication(
        _request(
            project,
            target,
            replace_existing=replace_existing,
            operation_id=f"publish-{replace_existing}",
        )
    )

    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.PUBLISHED
    assert outcome.error is None
    assert outcome.actual_target_identity is not None
    assert outcome.actual_target_identity.exists is True
    assert outcome.actual_target_identity.is_regular_file is True
    receipt = outcome.receipt
    assert receipt is not None
    assert receipt.operation_id == plan.operation_id
    assert receipt.target == plan.target
    assert receipt.published_sha256 == snapshot.sha256 == plan.snapshot_sha256
    assert receipt.replace_existing is replace_existing
    assert receipt.publication_method is (
        ProjectPublicationMethod.ATOMIC_REPLACE
        if replace_existing
        else ProjectPublicationMethod.ATOMIC_RENAME_NO_CLOBBER
        if os.name == "nt"
        else ProjectPublicationMethod.ATOMIC_HARD_LINK_NO_CLOBBER
    )
    assert receipt.durability is ProjectDurability.FILE_DATA_SYNCED
    assert receipt.byte_count == len(target.read_bytes()) == plan.byte_count
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == (
        "movix.project.v0.4"
    )
    assert _temps(target) == []


def test_prepublication_fault_is_definitely_not_published(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    storage = _StandardLibraryPreparedProjectStorage()
    plan = storage.prepare_publication(
        _request(
            _project(),
            target,
            replace_existing=True,
            operation_id="known-fault",
        )
    )

    def reject(*args, **kwargs):
        raise _storage_error(
            ProjectStorageErrorCode.SHARING_VIOLATION,
            "simulated known prepublication rejection",
            ProjectStoragePhase.PUBLISH,
            plan.operation_id,
            path=target,
        )

    monkeypatch.setattr(implementation, "_atomic_publish_target", reject)
    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED
    assert outcome.error is not None
    assert outcome.error.code is ProjectStorageErrorCode.SHARING_VIOLATION
    assert target.read_bytes() == b"old"


def test_replace_then_reported_error_is_never_not_published(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    storage = _StandardLibraryPreparedProjectStorage()
    plan = storage.prepare_publication(
        _request(
            _project(),
            target,
            replace_existing=True,
            operation_id="replace-then-error",
        )
    )

    def replace_then_error(temporary_path: Path, destination: Path, **kwargs):
        os.replace(temporary_path, destination)
        raise _storage_error(
            ProjectStorageErrorCode.REPLACE_FAILED,
            "simulated error after os.replace completed",
            ProjectStoragePhase.PUBLISH,
            plan.operation_id,
            path=destination,
        )

    monkeypatch.setattr(
        implementation,
        "_atomic_publish_target",
        replace_then_error,
    )
    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN
    assert outcome.disposition is not _ProjectPublicationDisposition.NOT_PUBLISHED
    assert outcome.receipt is None
    assert outcome.error is not None
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == (
        "movix.project.v0.4"
    )
    with pytest.raises(ValueError, match="consumed"):
        storage.publish_prepared(plan)
    with pytest.raises(ValueError, match="definitely not-published"):
        storage.discard_prepared(plan)


def test_audited_replace_then_reported_error_can_be_proved_published(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    storage = _StandardLibraryPreparedProjectStorage()
    plan = storage.prepare_publication(
        _request(
            _project(),
            target,
            replace_existing=True,
            operation_id="audited-replace-then-error",
        )
    )
    original = implementation._atomic_publish_target

    def publish_then_error(temporary_path: Path, destination: Path, **kwargs):
        original(temporary_path, destination, **kwargs)
        raise _storage_error(
            ProjectStorageErrorCode.REPLACE_FAILED,
            "simulated report failure after audited replace",
            ProjectStoragePhase.PUBLISH,
            plan.operation_id,
            path=destination,
        )

    monkeypatch.setattr(
        implementation,
        "_atomic_publish_target",
        publish_then_error,
    )
    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.PUBLISHED
    assert outcome.receipt is not None
    assert outcome.error is None
    assert [item.code for item in outcome.receipt.diagnostics] == [
        "document_publication_reported_error"
    ]
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == (
        "movix.project.v0.4"
    )


def test_competitor_after_precheck_is_audited_as_unknown_and_quarantined(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    storage = _StandardLibraryPreparedProjectStorage()
    plan = storage.prepare_publication(
        _request(
            _project(),
            target,
            replace_existing=True,
            operation_id="replace-competitor-window",
        )
    )
    original = implementation._atomic_publish_target
    competitor_bytes = b"competitor-after-prepublication-check"

    def race_before_atomic(temporary_path: Path, destination: Path, **kwargs):
        destination.unlink()
        destination.write_bytes(competitor_bytes)
        return original(temporary_path, destination, **kwargs)

    monkeypatch.setattr(
        implementation,
        "_atomic_publish_target",
        race_before_atomic,
    )
    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN
    assert outcome.receipt is None
    assert outcome.error is not None
    details = dict(outcome.error.details)
    quarantined = Path(details["quarantined_artifact"])
    assert quarantined.read_bytes() == competitor_bytes
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == (
        "movix.project.v0.4"
    )
    with pytest.raises(ValueError, match="consumed"):
        storage.publish_prepared(plan)
    with pytest.raises(ValueError, match="definitely not-published"):
        storage.discard_prepared(plan)


class _FailPostpublicationIdentityPort:
    def __init__(self) -> None:
        self._delegate = _StandardLibraryProjectPathIdentityPort()

    def inspect(self, path: Path, purpose: _ProjectPathInspectionPurpose):
        if purpose is _ProjectPathInspectionPurpose.POSTPUBLICATION:
            raise OSError(errno.EIO, "postpublication identity unavailable")
        return self._delegate.inspect(path, purpose)


def test_postpublication_identity_fault_is_outcome_unknown_not_failure(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    storage = _StandardLibraryPreparedProjectStorage(
        identity_port=_FailPostpublicationIdentityPort()
    )
    plan = storage.prepare_publication(
        _request(
            _project(),
            target,
            replace_existing=True,
            operation_id="unknown-after-cutover",
        )
    )

    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN
    assert outcome.receipt is None
    assert outcome.actual_target_identity is None
    assert outcome.error is not None
    assert outcome.error.operation_id == plan.operation_id
    assert json.loads(target.read_text(encoding="utf-8"))["schema"] == (
        "movix.project.v0.4"
    )
    with pytest.raises(ValueError, match="consumed"):
        storage.publish_prepared(plan)
    with pytest.raises(ValueError, match="definitely not-published"):
        storage.discard_prepared(plan)


def test_identity_resolves_symlink_to_actual_publication_target(
    tmp_path: Path,
) -> None:
    real_target = tmp_path / "real.movix"
    real_target.write_bytes(b"old")
    link_target = tmp_path / "alias.movix"
    try:
        link_target.symlink_to(real_target)
    except OSError as error:
        pytest.skip(f"symlink creation is unavailable: {error}")
    identity_port = _StandardLibraryProjectPathIdentityPort()

    alias_identity = identity_port.inspect(
        link_target,
        _ProjectPathInspectionPurpose.PREPARE,
    )
    real_identity = identity_port.inspect(
        real_target,
        _ProjectPathInspectionPurpose.PREPARE,
    )

    assert alias_identity.publication_path == real_target.resolve()
    assert alias_identity.location_key == real_identity.location_key
    assert alias_identity.object_key == real_identity.object_key
    storage = _StandardLibraryPreparedProjectStorage(identity_port=identity_port)
    plan = storage.prepare_publication(
        _request(
            _project(),
            link_target,
            replace_existing=True,
            operation_id="symlink-final-target",
        )
    )
    assert plan.target == real_target.resolve()
    assert real_target.read_bytes() == b"old"
    assert link_target.is_symlink()
    storage.discard_prepared(plan)


def test_unavailable_directory_case_rule_is_typed_rejected_before_temp(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    target.write_bytes(b"old")

    def unavailable(path: Path) -> bool:
        raise OSError(
            getattr(errno, "ENOTSUP", errno.EINVAL),
            "case rule unavailable",
        )

    identity_port = _StandardLibraryProjectPathIdentityPort(
        case_sensitivity_resolver=unavailable
    )
    storage = _StandardLibraryPreparedProjectStorage(identity_port=identity_port)

    with pytest.raises(ProjectStorageError) as raised:
        storage.prepare_publication(
            _request(
                _project(),
                target,
                replace_existing=True,
                operation_id="case-rule-unavailable",
            )
        )

    assert raised.value.code is ProjectStorageErrorCode.ATOMIC_PUBLISH_UNSUPPORTED
    assert raised.value.phase is ProjectStoragePhase.TEMP_CREATE
    assert target.read_bytes() == b"old"
    assert _temps(target) == []
    source = inspect.getsource(_StandardLibraryProjectPathIdentityPort.inspect)
    assert "normcase" not in source
    assert ".lstat(" not in source


def test_identity_inspection_exposes_only_stable_case_rule_reason(
    tmp_path: Path,
) -> None:
    def unavailable(_path: Path) -> bool:
        raise OSError(errno.EACCES, "RAW_OS_PATH_AND_MESSAGE")

    identity_port = _StandardLibraryProjectPathIdentityPort(
        case_sensitivity_resolver=unavailable
    )

    with pytest.raises(_ProjectPathIdentityInspectionError) as raised:
        identity_port.inspect(
            tmp_path / "project.movix",
            _ProjectPathInspectionPurpose.PREPARE,
        )

    assert raised.value.reason_code == "directory_case_rule_unavailable"
    assert "RAW_OS_PATH_AND_MESSAGE" not in str(raised.value)


def test_windows_case_rule_uses_pointer_sized_close_handle_signature(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import ctypes
    from ctypes import wintypes

    if not hasattr(ctypes, "WinDLL"):
        pytest.skip("Win32 ctypes API is unavailable")

    class _Function:
        def __init__(self, result: int) -> None:
            self.result = result
            self.argtypes = None
            self.restype = None
            self.calls: list[tuple[object, ...]] = []

        def __call__(self, *args: object) -> int:
            self.calls.append(args)
            return self.result

    class _Kernel32:
        def __init__(self) -> None:
            self.CreateFileW = _Function(123)
            self.GetFileInformationByHandleEx = _Function(1)
            self.CloseHandle = _Function(1)

    kernel32 = _Kernel32()
    monkeypatch.setattr(ctypes, "WinDLL", lambda *_args, **_kwargs: kernel32)

    assert not _windows_directory_is_case_sensitive(tmp_path)
    assert kernel32.CloseHandle.argtypes == (wintypes.HANDLE,)
    assert kernel32.CloseHandle.restype is wintypes.BOOL
    assert kernel32.CloseHandle.calls == [(123,)]


def test_exact_plan_single_use_and_operation_correlation_are_enforced(
    tmp_path: Path,
) -> None:
    storage = _StandardLibraryPreparedProjectStorage()
    first = storage.prepare_publication(
        _request(
            _project(name="First"),
            tmp_path / "first.movix",
            replace_existing=False,
            operation_id="operation-first",
        )
    )
    second = storage.prepare_publication(
        _request(
            _project(name="Second"),
            tmp_path / "second.movix",
            replace_existing=False,
            operation_id="operation-second",
        )
    )

    for forged in (
        replace(first),
        replace(first, operation_id="operation-second"),
        replace(first, plan_id=second.plan_id),
    ):
        with pytest.raises(ValueError, match="exact live"):
            storage.publish_prepared(forged)

    assert storage.publish_prepared(first).receipt is not None
    with pytest.raises(ValueError, match="consumed"):
        storage.publish_prepared(first)
    with pytest.raises(ValueError, match="definitely not-published"):
        storage.discard_prepared(first)

    storage.discard_prepared(second)
    with pytest.raises(ValueError, match="definitely not-published"):
        storage.discard_prepared(second)
    with pytest.raises(ValueError, match="consumed"):
        storage.publish_prepared(second)


def test_cleanup_failure_is_only_a_not_published_diagnostic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    storage = _StandardLibraryPreparedProjectStorage()
    plan = storage.prepare_publication(
        _request(
            _project(),
            target,
            replace_existing=False,
            operation_id="cleanup-diagnostic",
        )
    )
    target.write_bytes(b"racing-owner")
    temporary = _temps(target)[0]
    diagnostic = ProjectStorageDiagnostic(
        code="document_cleanup_failed",
        message="simulated cleanup failure",
        phase=ProjectStoragePhase.CLEANUP,
        path=temporary,
    )
    monkeypatch.setattr(
        implementation,
        "_cleanup_owned_temp",
        lambda path, operation_id: (diagnostic,),
    )

    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.NOT_PUBLISHED
    assert outcome.receipt is None
    assert outcome.error is not None
    assert outcome.error.diagnostics == (diagnostic,)
    assert target.read_bytes() == b"racing-owner"


@pytest.mark.parametrize(
    "disposition",
    (
        _ProjectPublicationDisposition.NOT_PUBLISHED,
        _ProjectPublicationDisposition.PUBLISHED,
        _ProjectPublicationDisposition.OUTCOME_UNKNOWN,
    ),
)
def test_private_fake_strictly_models_all_three_outcomes(
    tmp_path: Path,
    disposition: _ProjectPublicationDisposition,
) -> None:
    target = tmp_path / f"fake-{disposition.value}.movix"
    old_bytes = b"old"
    storage = _FakePreparedProjectPublicationStorage({target: old_bytes})
    plan = storage.prepare_publication(
        _request(
            _project(name=disposition.name),
            target,
            replace_existing=True,
            operation_id=f"fake-{disposition.value}",
        )
    )
    storage.queue_outcome(
        disposition,
        publish_on_unknown=(
            disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN
        ),
    )

    outcome = storage.publish_prepared(plan)

    assert outcome.plan_id == plan.plan_id
    if outcome.error is not None:
        assert outcome.error.operation_id == plan.operation_id
    if disposition is _ProjectPublicationDisposition.NOT_PUBLISHED:
        assert outcome.receipt is None
        assert outcome.actual_target_identity is None
        assert outcome.error is not None
        assert storage.read_file(target) == old_bytes
        storage.discard_prepared(plan)
    elif disposition is _ProjectPublicationDisposition.PUBLISHED:
        assert outcome.receipt is not None
        assert outcome.actual_target_identity is not None
        assert outcome.error is None
        assert outcome.receipt.operation_id == plan.operation_id
        assert outcome.receipt.published_sha256 == plan.snapshot_sha256
    else:
        assert outcome.receipt is None
        assert outcome.actual_target_identity is not None
        assert outcome.error is not None
        assert storage.read_file(target) != old_bytes
        with pytest.raises(ValueError, match="definitely not-published"):
            storage.discard_prepared(plan)


def test_private_fake_rejects_cross_storage_and_reconstructed_plans(
    tmp_path: Path,
) -> None:
    left = _FakePreparedProjectPublicationStorage()
    right = _FakePreparedProjectPublicationStorage()
    plan = left.prepare_publication(
        _request(
            _project(),
            tmp_path / "project.movix",
            replace_existing=False,
            operation_id="fake-correlation",
        )
    )

    with pytest.raises(ValueError, match="exact live"):
        right.publish_prepared(plan)
    with pytest.raises(ValueError, match="exact live"):
        left.publish_prepared(replace(plan))


def test_private_fake_deterministically_audits_postcheck_replace_race(
    tmp_path: Path,
) -> None:
    target = tmp_path / "fake-race.movix"
    storage = _FakePreparedProjectPublicationStorage({target: b"old"})
    plan = storage.prepare_publication(
        _request(
            _project(),
            target,
            replace_existing=True,
            operation_id="fake-postcheck-race",
        )
    )
    storage.replace_target_after_prepublication_once(b"fake-competitor")

    outcome = storage.publish_prepared(plan)

    assert outcome.disposition is _ProjectPublicationDisposition.OUTCOME_UNKNOWN
    assert outcome.receipt is None
    assert outcome.error is not None
    with pytest.raises(ValueError, match="consumed"):
        storage.publish_prepared(plan)
    with pytest.raises(ValueError, match="definitely not-published"):
        storage.discard_prepared(plan)


@pytest.mark.parametrize(
    ("disposition", "receipt", "actual", "error"),
    (
        (_ProjectPublicationDisposition.NOT_PUBLISHED, object(), None, object()),
        (_ProjectPublicationDisposition.PUBLISHED, None, None, None),
        (_ProjectPublicationDisposition.OUTCOME_UNKNOWN, object(), None, object()),
    ),
)
def test_outcome_value_rejects_invalid_field_matrices(
    disposition,
    receipt,
    actual,
    error,
) -> None:
    with pytest.raises((TypeError, ValueError)):
        _ProjectPublicationOutcome(
            plan_id="plan",
            disposition=disposition,
            receipt=receipt,
            actual_target_identity=actual,
            error=error,
        )


def test_prepared_v04_storage_is_referenced_only_by_workspace_product_owner() -> None:
    repository = Path(__file__).resolve().parents[2]
    private_names = (
        "_StandardLibraryPreparedProjectStorage",
        "_FakePreparedProjectPublicationStorage",
        "_PrepareProjectPublicationRequest",
        "_PreparedProjectPublicationPlan",
    )
    allowed = {
        repository / "src/movix/app/project_storage.py",
        repository / "src/movix/app/project_storage_fakes.py",
        repository / "src/movix/app/workspace.py",
    }
    candidates = (
        *repository.glob("src/movix/**/*.py"),
        *repository.glob("examples/**/*.py"),
    )

    for candidate in candidates:
        if candidate in allowed:
            continue
        content = candidate.read_text(encoding="utf-8")
        assert all(name not in content for name in private_names), candidate


def test_public_api_and_schema_are_on_the_native_product_route() -> None:
    private_names = {
        "_PrepareProjectPublicationRequest",
        "_PreparedProjectPublicationPlan",
        "_ProjectPublicationDisposition",
        "_ProjectPublicationOutcome",
        "_PreparedProjectPublicationPort",
        "_StandardLibraryPreparedProjectStorage",
        "_FakePreparedProjectPublicationStorage",
    }

    assert len(core.__all__) == len(set(core.__all__)) == 68
    assert len(editing.__all__) == len(set(editing.__all__)) == 46
    assert "RenameTrackEdit" in editing.__all__
    assert editing.RenameTrackEdit is RenameTrackEdit
    assert "ReorderTrackEdit" in editing.__all__
    assert editing.ReorderTrackEdit is ReorderTrackEdit
    assert len(app.__all__) == len(set(app.__all__)) == 175
    assert private_names.isdisjoint(app.__all__)
    assert core.PROJECT_JSON_SCHEMA == "movix.project.v0.4"
    project = core.Project.create(
        name="Public",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=core.ProgramSettings(
            core.FrameRate(25),
            core.ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    assert target_project_to_v04_dict(
        project,
        target_context=ProjectDocumentContext(
            MediaPathFlavor.WINDOWS,
            "C:/projects/Public.movix",
        ),
    )["schema"] == "movix.project.v0.4"
