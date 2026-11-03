"""Frozen target checks, confirmed replacement and no-clobber publication."""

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


def test_confirmed_target_cannot_replace_source_media(tmp_path: Path) -> None:
    from shutil import copyfile

    from tests.export.backend_support import MEDIA_ROOT

    source = tmp_path / "source.mp4"
    copyfile(MEDIA_ROOT / "export_bt709_multistream.mp4", source)
    original = source.read_bytes()
    project, timeline_id = make_backend_project(
        media_name=str(source), duration=Time(1, 5),
    )
    request = make_backend_request(project, timeline_id, source)

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)

    assert captured.value.code is ExportBackendErrorCode.TARGET_INVALID
    assert dict(captured.value.details)["reason"] == "target_is_source_media"
    assert source.read_bytes() == original
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))


def test_observation_matches_unchanged_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "unchanged.mp4"
    target.write_bytes(b"payload")

    observation = observe_local_file(target)

    assert observation.existed
    assert observation.is_regular_file
    assert observation.identity_key is not None
    assert observation.file_type is LocalFileType.REGULAR_FILE
    assert local_file_stale_reason(observation) is None
    assert local_file_publication_issue(observation) is None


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
    if (
        recreated.device,
        recreated.file_id,
        recreated.mtime_ns,
        recreated.ctime_ns,
    ) == (
        original.device,
        original.file_id,
        original.mtime_ns,
        original.ctime_ns,
    ):
        # A file system that reuses the inode and stamps writes from the timer
        # tick (measured on ext4: 4 ms granularity) returns a byte-identical
        # stat identity for an immediate delete + recreate, so no stat-based
        # observation can tell the two files apart. That is a measured platform
        # capability bound, not a Movix fallback: the comparison stays a
        # pre-publication check, never a CAS.
        pytest.skip(
            "the file system reuses inode and tick-quantized timestamps for an "
            "immediate delete and recreate"
        )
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


def test_confirmed_existing_target_is_atomically_replaced(
    tmp_path: Path,
) -> None:
    request, target = _existing_request(tmp_path)
    before_stat = target.stat()
    receipt = export_with_pyav(request)
    assert target.stat().st_size == receipt.output_size_bytes
    assert target.read_bytes() != b"confirmed-old-output"
    assert receipt.publication is not None
    assert not receipt.publication.target_preserved
    assert receipt.publication.temporary_cleaned
    after_stat = target.stat()
    assert after_stat.st_ino != before_stat.st_ino
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))
    assert not tuple(tmp_path.glob(".*.movix-displaced-*.tmp"))


@pytest.mark.parametrize("phase", (ExportPhase.VERIFY, ExportPhase.PUBLISH))
def test_existing_target_cancellation_before_commit_preserves_original(
    tmp_path: Path,
    phase: ExportPhase,
) -> None:
    request, target = _existing_request(tmp_path)
    current_phase = ExportPhase.RESOLVE

    def observe_phase(value: ExportPhase) -> None:
        nonlocal current_phase
        current_phase = value

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(
            request,
            phase_changed=observe_phase,
            cancelled=lambda: current_phase is phase,
        )

    assert captured.value.code is ExportBackendErrorCode.CANCELLED
    assert target.read_bytes() == b"confirmed-old-output"
    assert captured.value.publication is not None
    assert captured.value.publication.target_preserved
    assert captured.value.publication.temporary_cleaned
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))


def test_cancellation_arriving_after_replace_does_not_undo_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._publication as publication

    request, target = _existing_request(tmp_path)
    replace_file = os.replace
    cancelled = False

    def replace_then_cancel(source, destination) -> None:
        nonlocal cancelled
        replace_file(source, destination)
        cancelled = True

    monkeypatch.setattr(publication.os, "replace", replace_then_cancel)
    receipt = export_with_pyav(request, cancelled=lambda: cancelled)

    assert cancelled
    assert target.stat().st_size == receipt.output_size_bytes
    assert target.read_bytes() != b"confirmed-old-output"
    assert receipt.publication is not None
    assert not receipt.publication.target_preserved
    assert receipt.publication.temporary_cleaned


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


def test_existing_target_changed_during_render_is_not_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import movix.export._pyav_backend as implementation

    request, target = _existing_request(tmp_path)
    original = implementation._revalidate_all

    def change_before_publish(request, observer, baselines, *, phase):
        original(request, observer, baselines, phase=phase)
        if phase is ExportPhase.PUBLISH:
            target.write_bytes(b"external-change-during-render")

    monkeypatch.setattr(
        implementation, "_revalidate_all", change_before_publish
    )
    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)
    assert captured.value.code is ExportBackendErrorCode.TARGET_STALE
    assert target.read_bytes() == b"external-change-during-render"
    assert captured.value.publication.target_preserved
    assert captured.value.publication.temporary_cleaned


def test_confirmed_replace_has_an_explicit_check_to_replace_race_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from movix.export import _publication

    target = tmp_path / "confirmed.mp4"
    temp = tmp_path / "staged.mp4"
    target.write_bytes(b"confirmed")
    temp.write_bytes(b"new-output")
    observation = observe_local_file(target)
    real_replace = os.replace

    def external_change_then_replace(source, destination):
        target.write_bytes(b"external-change-after-final-check")
        real_replace(source, destination)

    monkeypatch.setattr(
        _publication.os, "replace", external_change_then_replace
    )
    report = _publication.publish_target(temp, target, observation=observation)
    assert target.read_bytes() == b"new-output"
    assert not temp.exists()
    assert not report.target_preserved
    assert report.temporary_cleaned


@pytest.mark.parametrize("failure", (PermissionError, OSError))
def test_failed_atomic_replace_keeps_old_target_and_staged_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: type[OSError],
) -> None:
    from movix.export import _publication

    target = tmp_path / "confirmed.mp4"
    temp = tmp_path / "staged.mp4"
    target.write_bytes(b"confirmed")
    temp.write_bytes(b"new-output")
    observation = observe_local_file(target)

    def refuse(source, destination):
        raise failure("forced replacement failure")

    monkeypatch.setattr(_publication.os, "replace", refuse)
    with pytest.raises(ExportBackendError) as captured:
        _publication.publish_target(temp, target, observation=observation)
    expected = (
        ExportBackendErrorCode.PERMISSION_DENIED
        if failure is PermissionError
        else ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED
    )
    assert captured.value.code is expected
    assert target.read_bytes() == b"confirmed"
    assert temp.read_bytes() == b"new-output"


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
