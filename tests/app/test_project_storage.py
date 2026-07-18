from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

import pytest

from movix.app import (
    FakeProjectStorage,
    ProjectDurability,
    ProjectLoadRequest,
    ProjectPublicationMethod,
    ProjectPublishRequest,
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
    create_project_snapshot,
)
from movix.core import PROJECT_JSON_SCHEMA

from tests.core.support import make_linked_av_scenario


def test_fake_load_normalizes_key_order_and_pretty_whitespace(
    tmp_path: Path,
) -> None:
    project = _project()
    document = project.to_dict()
    reversed_document = _reverse_object_keys(deepcopy(document))
    compact_path = tmp_path / "compact.movix"
    pretty_path = tmp_path / "pretty.movix"
    storage = FakeProjectStorage(
        {
            compact_path: json.dumps(
                document,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8"),
            pretty_path: json.dumps(
                reversed_document,
                ensure_ascii=False,
                indent=7,
            ).encode("utf-8"),
        }
    )

    compact = storage.load_candidate(ProjectLoadRequest(compact_path, "load-1"))
    pretty = storage.load_candidate(ProjectLoadRequest(pretty_path, "load-2"))

    assert compact.observed_schema == PROJECT_JSON_SCHEMA
    assert pretty.observed_schema == PROJECT_JSON_SCHEMA
    assert compact.snapshot == pretty.snapshot == create_project_snapshot(project)
    assert compact.operation_id == "load-1"
    assert pretty.operation_id == "load-2"


def test_fake_publish_runs_round_trip_then_write_flush_verify_and_publish(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    storage = FakeProjectStorage()
    snapshot = create_project_snapshot(_project())
    request = ProjectPublishRequest(snapshot, target, False, "save-stable-1")

    receipt = storage.publish(request)
    loaded = storage.load_candidate(ProjectLoadRequest(target, "load-stable-1"))

    assert loaded.snapshot == snapshot
    assert receipt.operation_id == request.operation_id
    assert receipt.target == target
    assert receipt.published_sha256 == snapshot.sha256
    assert receipt.publication_method is (
        ProjectPublicationMethod.FAKE_ATOMIC_NO_CLOBBER
    )
    assert receipt.durability is ProjectDurability.SIMULATED
    assert receipt.byte_count == len(storage.read_file(target))
    assert storage.effects[:6] == (
        ("save-stable-1", ProjectStoragePhase.ROUND_TRIP),
        ("save-stable-1", ProjectStoragePhase.TEMP_CREATE),
        ("save-stable-1", ProjectStoragePhase.WRITE),
        ("save-stable-1", ProjectStoragePhase.FLUSH),
        ("save-stable-1", ProjectStoragePhase.VERIFY),
        ("save-stable-1", ProjectStoragePhase.PUBLISH),
    )
    assert storage.remaining_temporaries == ()


def test_fake_replace_and_no_clobber_are_explicit_and_atomic(tmp_path: Path) -> None:
    target = tmp_path / "project.movix"
    old_bytes = b"existing-project-bytes"
    storage = FakeProjectStorage({target: old_bytes})
    snapshot = create_project_snapshot(_project())

    with pytest.raises(ProjectStorageError) as no_clobber:
        storage.publish(ProjectPublishRequest(snapshot, target, False, "save-new"))

    assert no_clobber.value.code is ProjectStorageErrorCode.TARGET_EXISTS
    assert storage.read_file(target) == old_bytes

    receipt = storage.publish(
        ProjectPublishRequest(snapshot, target, True, "save-replace")
    )

    assert receipt.publication_method is ProjectPublicationMethod.FAKE_ATOMIC_REPLACE
    assert storage.read_file(target) != old_bytes
    assert storage.load_candidate(
        ProjectLoadRequest(target, "load-replaced")
    ).snapshot == snapshot


@pytest.mark.parametrize(
    ("phase", "expected_code"),
    [
        (ProjectStoragePhase.ROUND_TRIP, ProjectStorageErrorCode.VERIFY_FAILED),
        (
            ProjectStoragePhase.TEMP_CREATE,
            ProjectStorageErrorCode.TEMP_CREATE_FAILED,
        ),
        (ProjectStoragePhase.WRITE, ProjectStorageErrorCode.WRITE_FAILED),
        (ProjectStoragePhase.FLUSH, ProjectStorageErrorCode.WRITE_FAILED),
        (ProjectStoragePhase.VERIFY, ProjectStorageErrorCode.VERIFY_FAILED),
        (ProjectStoragePhase.PUBLISH, ProjectStorageErrorCode.REPLACE_FAILED),
    ],
)
def test_fake_stage_failures_keep_existing_target_byte_for_byte(
    tmp_path: Path,
    phase: ProjectStoragePhase,
    expected_code: ProjectStorageErrorCode,
) -> None:
    target = tmp_path / "project.movix"
    old_bytes = b"existing-project-byte-for-byte"
    storage = FakeProjectStorage({target: old_bytes})
    storage.fail_next(phase)

    with pytest.raises(ProjectStorageError) as raised:
        storage.publish(
            ProjectPublishRequest(
                create_project_snapshot(_project()),
                target,
                True,
                f"failure-{phase.value}",
            )
        )

    assert raised.value.code is expected_code
    assert raised.value.phase is phase
    assert storage.read_file(target) == old_bytes
    assert storage.remaining_temporaries == ()


@pytest.mark.parametrize(
    ("phase", "code"),
    [
        (ProjectStoragePhase.WRITE, ProjectStorageErrorCode.PERMISSION_DENIED),
        (ProjectStoragePhase.FLUSH, ProjectStorageErrorCode.DISK_FULL),
        (
            ProjectStoragePhase.PUBLISH,
            ProjectStorageErrorCode.SHARING_VIOLATION,
        ),
        (
            ProjectStoragePhase.PUBLISH,
            ProjectStorageErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
        ),
    ],
)
def test_fake_structured_platform_failures_never_create_a_false_receipt(
    tmp_path: Path,
    phase: ProjectStoragePhase,
    code: ProjectStorageErrorCode,
) -> None:
    target = tmp_path / "project.movix"
    old_bytes = b"old"
    storage = FakeProjectStorage({target: old_bytes})
    storage.fail_next(phase, code=code)

    with pytest.raises(ProjectStorageError) as raised:
        storage.publish(
            ProjectPublishRequest(
                create_project_snapshot(_project()),
                target,
                True,
                f"structured-{code.value}",
            )
        )

    assert raised.value.code is code
    assert raised.value.operation_id == f"structured-{code.value}"
    assert storage.read_file(target) == old_bytes


def test_cleanup_failure_is_diagnostic_and_only_the_owner_temp_remains(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    foreign_temp = tmp_path / ".project.movix.movix-save-foreign.tmp"
    storage = FakeProjectStorage(
        {target: b"old", foreign_temp: b"foreign-operation"}
    )
    storage.fail_next(ProjectStoragePhase.WRITE)
    storage.fail_next(ProjectStoragePhase.CLEANUP)

    with pytest.raises(ProjectStorageError) as raised:
        storage.publish(
            ProjectPublishRequest(
                create_project_snapshot(_project()),
                target,
                True,
                "owner-operation",
            )
        )

    assert raised.value.code is ProjectStorageErrorCode.WRITE_FAILED
    assert [value.code for value in raised.value.diagnostics] == [
        "document_cleanup_failed"
    ]
    assert storage.read_file(target) == b"old"
    assert storage.read_file(foreign_temp) == b"foreign-operation"
    assert storage.remaining_temporaries[0][0] == "owner-operation"

    previous_owned_temp = storage.remaining_temporaries[0][1]
    receipt = storage.publish(
        ProjectPublishRequest(
            create_project_snapshot(_project()),
            target,
            True,
            "next-operation",
        )
    )

    assert receipt.operation_id == "next-operation"
    assert storage.read_file(previous_owned_temp)
    assert storage.read_file(foreign_temp) == b"foreign-operation"
    assert storage.created_temporaries[0] != storage.created_temporaries[1]


@pytest.mark.parametrize(
    ("payload", "expected_code"),
    [
        (b"not-json", ProjectStorageErrorCode.INVALID_JSON),
        (
            json.dumps({"schema": "movix.project.v999"}).encode("utf-8"),
            ProjectStorageErrorCode.SCHEMA_UNSUPPORTED,
        ),
    ],
)
def test_fake_load_maps_invalid_input_to_structured_error(
    tmp_path: Path,
    payload: bytes,
    expected_code: ProjectStorageErrorCode,
) -> None:
    path = tmp_path / "invalid.movix"
    storage = FakeProjectStorage({path: payload})

    with pytest.raises(ProjectStorageError) as raised:
        storage.load_candidate(ProjectLoadRequest(path, "load-invalid"))

    assert raised.value.code is expected_code
    assert raised.value.operation_id == "load-invalid"
    if expected_code is ProjectStorageErrorCode.SCHEMA_UNSUPPORTED:
        assert raised.value.cause_code == "unsupported_operation"
        assert raised.value.cause_path == "schema"


def test_storage_requests_reject_relative_paths_instead_of_using_cwd() -> None:
    snapshot = create_project_snapshot(_project())

    with pytest.raises(ValueError, match="relative paths"):
        ProjectLoadRequest(Path("project.movix"), "load-relative")
    with pytest.raises(ValueError, match="relative paths"):
        ProjectPublishRequest(
            snapshot,
            Path("project.movix"),
            False,
            "save-relative",
        )


def _project():
    return make_linked_av_scenario().project


def _reverse_object_keys(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: _reverse_object_keys(item)
            for key, item in reversed(tuple(value.items()))
        }
    if isinstance(value, list):
        return [_reverse_object_keys(item) for item in value]
    return value
