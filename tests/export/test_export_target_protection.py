"""Frozen target observation and fail-closed publication protection."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from movix.core import LocalFileObservation, LocalFileType, Time
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportPhase,
    ExportTargetObservationError,
    ExportTargetObservationErrorCode,
    export_with_pyav,
    local_file_publication_issue,
    local_file_stale_reason,
    observe_local_file,
)

from tests.export.backend_support import make_backend_project, make_backend_request


def _existing_request(tmp_path: Path):
    project, timeline_id = make_backend_project(duration=Time(1, 5))
    target = tmp_path / "guarded.mp4"
    target.write_bytes(b"confirmed-old-output")
    request = make_backend_request(project, timeline_id, target)
    return request, target


def _missing_request(tmp_path: Path):
    project, timeline_id = make_backend_project(duration=Time(1, 5))
    target = tmp_path / "guarded.mp4"
    request = make_backend_request(project, timeline_id, target)
    return request, target


def test_observation_matches_unchanged_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "unchanged.mp4"
    target.write_bytes(b"payload")

    observation = observe_local_file(target)

    assert observation.existed
    assert observation.is_regular_file
    assert observation.identity_key is not None
    assert observation.file_type is LocalFileType.REGULAR_FILE
    assert local_file_stale_reason(observation) is None
    assert local_file_publication_issue(observation) is not None


def test_observation_reports_missing_and_appeared_targets(tmp_path: Path) -> None:
    missing = tmp_path / "missing.mp4"
    observation = observe_local_file(missing)
    assert not observation.existed
    assert observation.file_type is LocalFileType.MISSING
    assert local_file_stale_reason(observation) is None

    missing.write_bytes(b"created")
    assert local_file_stale_reason(observation) == "appeared"

    existing = observe_local_file(missing)
    missing.unlink()
    assert local_file_stale_reason(existing) == "missing"


def test_observation_detects_same_size_replacement_with_restored_timestamp(
    tmp_path: Path,
) -> None:
    target = tmp_path / "replaced.mp4"
    target.write_bytes(b"aaaaaaaa")
    original = observe_local_file(target)
    original_times = target.stat()

    other = tmp_path / "other.mp4"
    other.write_bytes(b"bbbbbbbb")
    os.replace(other, target)
    os.utime(
        target,
        ns=(original_times.st_atime_ns, original_times.st_mtime_ns),
    )

    replaced = target.stat()
    assert replaced.st_size == original.size_bytes
    assert replaced.st_mtime_ns == original.mtime_ns
    assert local_file_stale_reason(original) == "identity_changed"


def test_observation_detects_delete_and_recreate_even_with_same_bytes(
    tmp_path: Path,
) -> None:
    target = tmp_path / "recreated.mp4"
    target.write_bytes(b"identical-bytes")
    original = observe_local_file(target)

    target.unlink()
    target.write_bytes(b"identical-bytes")

    recreated = observe_local_file(target)
    assert recreated.size_bytes == original.size_bytes
    assert local_file_stale_reason(original) in {
        "identity_changed",
        "ctime_changed",
        "mtime_changed",
    }


def test_observation_detects_content_and_type_changes(tmp_path: Path) -> None:
    target = tmp_path / "content.mp4"
    target.write_bytes(b"before")
    original = observe_local_file(target)
    target.write_bytes(b"after-different-size")
    assert local_file_stale_reason(original) in {
        "size_changed",
        "mtime_changed",
        "ctime_changed",
    }

    directory = tmp_path / "as-directory.mp4"
    missing = observe_local_file(directory)
    directory.mkdir()
    assert local_file_stale_reason(missing) == "appeared"
    as_directory = observe_local_file(directory)
    assert as_directory.file_type is LocalFileType.DIRECTORY


def test_missing_observation_carries_no_identity_facts() -> None:
    observation = LocalFileObservation(
        "C:/nowhere/missing.mp4",
        LocalFileType.MISSING,
    )
    assert not observation.existed
    with pytest.raises(ValueError):
        LocalFileObservation(
            "C:/nowhere/missing.mp4",
            LocalFileType.MISSING,
            device=1,
        )


def test_confirmed_existing_target_is_fail_closed_and_untouched(
    tmp_path: Path,
) -> None:
    request, target = _existing_request(tmp_path)
    before = target.read_bytes()
    before_stat = target.stat()

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)

    assert captured.value.code is ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED
    assert captured.value.phase is ExportPhase.PREFLIGHT
    assert target.read_bytes() == before
    after_stat = target.stat()
    assert after_stat.st_ino == before_stat.st_ino
    assert after_stat.st_mtime_ns == before_stat.st_mtime_ns
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))
    assert not tuple(tmp_path.glob(".*.movix-displaced-*.tmp"))


def test_existing_target_replaced_after_confirmation_is_stale(
    tmp_path: Path,
) -> None:
    request, target = _existing_request(tmp_path)
    os.replace(target, tmp_path / "moved-away.mp4")
    target.write_bytes(b"external-replacement-object")

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)

    assert captured.value.code is ExportBackendErrorCode.TARGET_STALE
    assert target.read_bytes() == b"external-replacement-object"
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))


def test_missing_target_that_appears_after_confirmation_is_stale(
    tmp_path: Path,
) -> None:
    request, target = _missing_request(tmp_path)
    target.write_bytes(b"external-new-object")

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)

    assert captured.value.code is ExportBackendErrorCode.TARGET_STALE
    assert target.read_bytes() == b"external-new-object"
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))


def test_missing_target_created_during_render_keeps_no_clobber(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation

    request, target = _missing_request(tmp_path)
    assert not target.exists()
    original = implementation._revalidate_all

    def create_before_publish(request, observer, baselines, *, phase):
        original(request, observer, baselines, phase=phase)
        if phase is ExportPhase.PUBLISH and not target.exists():
            target.write_bytes(b"external-new-target")

    monkeypatch.setattr(implementation, "_revalidate_all", create_before_publish)

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)

    assert captured.value.code is ExportBackendErrorCode.TARGET_STALE
    assert target.read_bytes() == b"external-new-target"
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))
    report = captured.value.publication
    assert report is not None
    assert report.target_preserved
    assert report.temporary_cleaned
    assert report.cleanup_failures == ()


def test_no_clobber_primitive_preserves_existing_object(
    tmp_path: Path,
) -> None:
    from movix.export import _publication

    temp = tmp_path / "staging.tmp.mp4"
    external = tmp_path / "external.mp4"
    temp.write_bytes(b"movix-output")
    external.write_bytes(b"external-object")

    with pytest.raises(ExportBackendError) as captured:
        _publication._publish_no_clobber(temp, external)

    assert captured.value.code is ExportBackendErrorCode.TARGET_EXISTS
    assert external.read_bytes() == b"external-object"
    assert temp.read_bytes() == b"movix-output"


def test_new_target_publishes_without_clobber(tmp_path: Path) -> None:
    request, target = _missing_request(tmp_path)

    receipt = export_with_pyav(request)

    assert target.is_file()
    assert target.stat().st_size == receipt.output_size_bytes
    assert receipt.publication is not None
    assert receipt.publication.target_preserved
    assert receipt.publication.temporary_cleaned
    assert receipt.publication.cleanup_failures == ()


def test_unobservable_target_raises_structured_error_not_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = (tmp_path / "locked.mp4").resolve()
    resolved = str(target)
    real_stat = Path.stat

    def refuse(self: Path, *args: object, **kwargs: object):
        if str(self) == resolved:
            raise PermissionError("access denied")
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", refuse)

    with pytest.raises(ExportTargetObservationError) as captured:
        observe_local_file(target)

    error = captured.value
    assert error.code is ExportTargetObservationErrorCode.UNOBSERVABLE
    assert error.path == resolved
    assert error.diagnostics
    assert "PermissionError" in error.diagnostics


def test_unresolvable_target_raises_structured_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "unresolvable.mp4"
    real_resolve = Path.resolve

    def refuse(self: Path, *args: object, **kwargs: object):
        if self == target:
            raise OSError("cannot resolve")
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", refuse)

    with pytest.raises(ExportTargetObservationError) as captured:
        observe_local_file(target)

    assert captured.value.code is ExportTargetObservationErrorCode.UNOBSERVABLE
    assert captured.value.path == str(target)


def test_missing_target_is_a_real_observation_not_a_capture_failure(
    tmp_path: Path,
) -> None:
    observation = observe_local_file(tmp_path / "absent.mp4")
    assert observation.file_type is LocalFileType.MISSING
    assert not observation.existed


def test_keyboard_interrupt_is_cleaned_but_not_converted_to_business_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation

    request, target = _missing_request(tmp_path)

    def interrupt(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise KeyboardInterrupt

    monkeypatch.setattr(implementation, "_write_output", interrupt)

    with pytest.raises(KeyboardInterrupt):
        export_with_pyav(request)

    assert not target.exists()
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))
