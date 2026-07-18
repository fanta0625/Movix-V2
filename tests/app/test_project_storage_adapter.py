from __future__ import annotations

import errno
import hashlib
import json
import os
from pathlib import Path

import pytest

from movix.app import (
    ProjectDurability,
    ProjectLoadRequest,
    ProjectPublicationMethod,
    ProjectPublishRequest,
    ProjectSnapshot,
    ProjectStorageError,
    ProjectStorageErrorCode,
    ProjectStoragePhase,
    StandardLibraryProjectStorage,
    create_project_snapshot,
)

from tests.core.support import make_linked_av_scenario


def test_standard_adapter_publishes_verified_pretty_json_and_loads_it(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    snapshot = create_project_snapshot(_project())
    storage = StandardLibraryProjectStorage()

    receipt = storage.publish(
        ProjectPublishRequest(snapshot, target, False, "adapter-no-clobber")
    )
    candidate = storage.load_candidate(
        ProjectLoadRequest(target, "adapter-load")
    )

    assert candidate.snapshot == snapshot
    assert candidate.operation_id == "adapter-load"
    assert receipt.operation_id == "adapter-no-clobber"
    assert receipt.target == target
    assert receipt.durability is ProjectDurability.FILE_DATA_SYNCED
    assert receipt.publication_method is (
        ProjectPublicationMethod.ATOMIC_RENAME_NO_CLOBBER
        if os.name == "nt"
        else ProjectPublicationMethod.ATOMIC_HARD_LINK_NO_CLOBBER
    )
    payload = target.read_bytes()
    assert receipt.byte_count == len(payload)
    assert b'\n  "schema":' in payload
    assert json.loads(payload.decode("utf-8"))["schema"] == "movix.project.v0.2"
    assert _operation_temps(tmp_path, target) == []


def test_standard_adapter_replace_and_no_clobber_preserve_old_bytes(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    old_bytes = b"old-project-byte-for-byte"
    target.write_bytes(old_bytes)
    storage = StandardLibraryProjectStorage()
    snapshot = create_project_snapshot(_project())

    with pytest.raises(ProjectStorageError) as no_clobber:
        storage.publish(
            ProjectPublishRequest(snapshot, target, False, "adapter-exists")
        )

    assert no_clobber.value.code is ProjectStorageErrorCode.TARGET_EXISTS
    assert target.read_bytes() == old_bytes

    receipt = storage.publish(
        ProjectPublishRequest(snapshot, target, True, "adapter-replace")
    )

    assert receipt.publication_method is ProjectPublicationMethod.ATOMIC_REPLACE
    assert target.read_bytes() != old_bytes
    assert storage.load_candidate(
        ProjectLoadRequest(target, "adapter-reload")
    ).snapshot == snapshot


def test_no_clobber_rechecks_a_target_that_appears_at_publication_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    original_read = implementation._read_temporary_bytes

    def create_racing_target(path: Path) -> bytes:
        target.write_bytes(b"racing-writer")
        return original_read(path)

    monkeypatch.setattr(
        implementation,
        "_read_temporary_bytes",
        create_racing_target,
    )

    with pytest.raises(ProjectStorageError) as raised:
        StandardLibraryProjectStorage().publish(
            ProjectPublishRequest(
                create_project_snapshot(_project()),
                target,
                False,
                "adapter-no-clobber-race",
            )
        )

    assert raised.value.code is ProjectStorageErrorCode.TARGET_EXISTS
    assert raised.value.phase is ProjectStoragePhase.PUBLISH
    assert target.read_bytes() == b"racing-writer"
    assert _operation_temps(tmp_path, target) == []


def test_in_memory_round_trip_rejects_non_normalized_snapshot_before_temp(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project.movix"
    target.write_bytes(b"old")
    non_normalized = json.dumps(
        _project().to_dict(),
        ensure_ascii=False,
        indent=4,
    ).encode("utf-8")
    snapshot = ProjectSnapshot(
        non_normalized,
        hashlib.sha256(non_normalized).hexdigest(),
    )

    with pytest.raises(ProjectStorageError) as raised:
        StandardLibraryProjectStorage().publish(
            ProjectPublishRequest(snapshot, target, True, "bad-normalization")
        )

    assert raised.value.code is ProjectStorageErrorCode.VERIFY_FAILED
    assert raised.value.phase is ProjectStoragePhase.ROUND_TRIP
    assert target.read_bytes() == b"old"
    assert _operation_temps(tmp_path, target) == []


@pytest.mark.parametrize(
    ("hook", "expected_code", "expected_phase"),
    [
        ("write", ProjectStorageErrorCode.WRITE_FAILED, ProjectStoragePhase.WRITE),
        ("flush", ProjectStorageErrorCode.DISK_FULL, ProjectStoragePhase.FLUSH),
        ("verify", ProjectStorageErrorCode.VERIFY_FAILED, ProjectStoragePhase.VERIFY),
        (
            "replace",
            ProjectStorageErrorCode.REPLACE_FAILED,
            ProjectStoragePhase.PUBLISH,
        ),
    ],
)
def test_standard_adapter_stage_failures_keep_existing_target_and_clean_own_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    hook: str,
    expected_code: ProjectStorageErrorCode,
    expected_phase: ProjectStoragePhase,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    old_bytes = b"old-project-byte-for-byte"
    target.write_bytes(old_bytes)
    foreign_temp = tmp_path / ".project.movix.movix-save-foreign.tmp"
    foreign_temp.write_bytes(b"foreign")

    if hook == "write":
        monkeypatch.setattr(
            implementation,
            "_write_bytes",
            lambda handle, payload: (_ for _ in ()).throw(
                OSError(errno.EIO, "simulated write failure")
            ),
        )
    elif hook == "flush":
        monkeypatch.setattr(
            implementation,
            "_flush_file",
            lambda handle: (_ for _ in ()).throw(
                OSError(errno.ENOSPC, "simulated disk full")
            ),
        )
    elif hook == "verify":
        monkeypatch.setattr(
            implementation,
            "_read_temporary_bytes",
            lambda path: b"corrupt",
        )
    elif hook == "replace":
        monkeypatch.setattr(
            implementation.os,
            "replace",
            lambda source, destination: (_ for _ in ()).throw(
                OSError(errno.EIO, "simulated replace failure")
            ),
        )
    else:
        raise AssertionError(hook)

    with pytest.raises(ProjectStorageError) as raised:
        StandardLibraryProjectStorage().publish(
            ProjectPublishRequest(
                create_project_snapshot(_project()),
                target,
                True,
                f"adapter-{hook}-failure",
            )
        )

    assert raised.value.code is expected_code
    assert raised.value.phase is expected_phase
    assert target.read_bytes() == old_bytes
    assert foreign_temp.read_bytes() == b"foreign"
    assert _operation_temps(tmp_path, target) == [foreign_temp]


@pytest.mark.parametrize(
    ("error_factory", "expected_code"),
    [
        (
            lambda: PermissionError(errno.EACCES, "permission denied"),
            ProjectStorageErrorCode.PERMISSION_DENIED,
        ),
        (
            lambda: OSError(errno.ENOSPC, "disk full"),
            ProjectStorageErrorCode.DISK_FULL,
        ),
        (
            lambda: _windows_error(32, "sharing violation"),
            ProjectStorageErrorCode.SHARING_VIOLATION,
        ),
        (
            lambda: OSError(errno.EXDEV, "cross-device publication"),
            ProjectStorageErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
        ),
    ],
)
def test_standard_adapter_maps_platform_publication_errors_without_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_factory,
    expected_code: ProjectStorageErrorCode,
) -> None:
    import movix.app.project_storage as implementation

    target = tmp_path / "project.movix"
    target.write_bytes(b"old")

    def fail_replace(source: Path, destination: Path) -> None:
        raise error_factory()

    monkeypatch.setattr(implementation.os, "replace", fail_replace)

    with pytest.raises(ProjectStorageError) as raised:
        StandardLibraryProjectStorage().publish(
            ProjectPublishRequest(
                create_project_snapshot(_project()),
                target,
                True,
                f"mapping-{expected_code.value}",
            )
        )

    assert raised.value.code is expected_code
    assert raised.value.operation_id == f"mapping-{expected_code.value}"
    assert target.read_bytes() == b"old"
    assert _operation_temps(tmp_path, target) == []


def _project():
    return make_linked_av_scenario().project


def _operation_temps(directory: Path, target: Path) -> list[Path]:
    return sorted(
        directory.glob(f".{target.name}.movix-save-*.tmp"),
        key=str,
    )


def _windows_error(winerror: int, message: str) -> OSError:
    error = OSError(errno.EACCES, message)
    error.winerror = winerror  # type: ignore[attr-defined]
    return error
