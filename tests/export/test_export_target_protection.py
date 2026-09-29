"""Overwrite-confirmation target observation and conditional publication."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from movix.core import Time
from movix.export import (
    ExportBackendError,
    ExportBackendErrorCode,
    ExportPhase,
    ExportTargetObservation,
    export_with_pyav,
)

from tests.export.backend_support import make_backend_project, make_backend_request


def _backend_request(
    tmp_path: Path,
    *,
    replace_existing: bool = True,
    duration: Time = Time(1, 5),
):
    project, timeline_id = make_backend_project(duration=duration)
    target = tmp_path / "guarded.mp4"
    if replace_existing and not target.exists():
        target.write_bytes(b"confirmed-old-output")
    request = make_backend_request(
        project,
        timeline_id,
        target,
        replace_existing=replace_existing,
    )
    return request, target


def test_observation_matches_unchanged_existing_target(tmp_path: Path) -> None:
    target = tmp_path / "unchanged.mp4"
    target.write_bytes(b"payload")

    observation = ExportTargetObservation.observe(target)

    assert observation.existed
    assert observation.is_file
    assert observation.identity_key is not None
    assert observation.matches_current()
    assert observation.stale_reason() is None


def test_observation_reports_missing_and_appeared_targets(tmp_path: Path) -> None:
    missing = tmp_path / "missing.mp4"
    observation = ExportTargetObservation.observe(missing)
    assert not observation.existed
    assert observation.matches_current()

    missing.write_bytes(b"created")
    assert observation.stale_reason() == "appeared"

    existing = ExportTargetObservation.observe(missing)
    missing.unlink()
    assert existing.stale_reason() == "missing"


def test_observation_detects_same_size_replacement_with_restored_timestamp(
    tmp_path: Path,
) -> None:
    target = tmp_path / "replaced.mp4"
    target.write_bytes(b"aaaaaaaa")
    original = ExportTargetObservation.observe(target)
    original_times = target.stat()

    other = tmp_path / "other.mp4"
    other.write_bytes(b"bbbbbbbb")
    os.replace(other, target)
    os.utime(
        target,
        ns=(original_times.st_atime_ns, original_times.st_mtime_ns),
    )

    replaced = target.stat()
    assert replaced.st_size == original.size
    assert replaced.st_mtime_ns == original.mtime_ns
    assert original.stale_reason() == "identity_changed"


def test_observation_detects_delete_and_recreate_even_with_same_bytes(
    tmp_path: Path,
) -> None:
    target = tmp_path / "recreated.mp4"
    target.write_bytes(b"identical-bytes")
    original = ExportTargetObservation.observe(target)

    target.unlink()
    target.write_bytes(b"identical-bytes")

    recreated = ExportTargetObservation.observe(target)
    assert recreated.size == original.size
    assert original.stale_reason() in {
        "identity_changed",
        "ctime_changed",
        "mtime_changed",
    }


def test_observation_detects_content_change_and_type_change(tmp_path: Path) -> None:
    target = tmp_path / "content.mp4"
    target.write_bytes(b"before")
    original = ExportTargetObservation.observe(target)
    target.write_bytes(b"after-different-size")
    assert original.stale_reason() in {"size_changed", "mtime_changed", "ctime_changed"}

    directory = tmp_path / "as-directory.mp4"
    file_observation = ExportTargetObservation.observe(directory)
    assert not file_observation.existed
    directory.mkdir()
    assert file_observation.stale_reason() == "appeared"

    as_directory = ExportTargetObservation.observe(directory)
    directory.rmdir()
    directory.write_bytes(b"now-a-file")
    assert as_directory.stale_reason() in {"type_changed", "identity_changed"}


def test_confirmed_existing_target_is_atomically_replaced(tmp_path: Path) -> None:
    request, target = _backend_request(tmp_path)

    receipt = export_with_pyav(request)

    assert receipt.output_size_bytes > 0
    assert target.read_bytes() != b"old-confirmed-output"
    assert not tuple(tmp_path.glob(".*.movix-displaced-*.tmp"))


def test_stale_target_after_verify_preserves_external_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation

    request, target = _backend_request(tmp_path)
    original = implementation._revalidate_all

    def mutate_before_publish(request, observer, baselines, *, phase):
        original(request, observer, baselines, phase=phase)
        if phase is ExportPhase.PUBLISH:
            target.write_bytes(b"external-after-confirmation")

    monkeypatch.setattr(implementation, "_revalidate_all", mutate_before_publish)

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)

    assert captured.value.code is ExportBackendErrorCode.TARGET_STALE
    assert captured.value.phase is ExportPhase.PUBLISH
    assert target.read_bytes() == b"external-after-confirmation"
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))
    assert not tuple(tmp_path.glob(".*.movix-displaced-*.tmp"))


def test_conditional_replace_restores_external_object_winning_the_race(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._publication as publication

    request, target = _backend_request(tmp_path)
    original_verify = publication.verify_target_observation
    raced = False

    def racing_verify(path, observation, *, phase):
        nonlocal raced
        original_verify(path, observation, phase=phase)
        if phase is ExportPhase.PUBLISH and not raced:
            raced = True
            # Delete recreate is the one external mutation a deny-write handle
            # cannot block; the publication must notice and restore it.
            os.unlink(path)
            path.write_bytes(b"external-race-winner")

    monkeypatch.setattr(publication, "verify_target_observation", racing_verify)

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)

    assert raced
    assert captured.value.code is ExportBackendErrorCode.TARGET_STALE
    assert target.read_bytes() == b"external-race-winner"
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))
    assert not tuple(tmp_path.glob(".*.movix-displaced-*.tmp"))


def test_new_target_created_during_render_keeps_no_clobber(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._pyav_backend as implementation

    request, target = _backend_request(tmp_path, replace_existing=False)
    assert not target.exists()
    original = implementation._revalidate_all

    def create_before_publish(request, observer, baselines, *, phase):
        original(request, observer, baselines, phase=phase)
        if phase is ExportPhase.PUBLISH and not target.exists():
            target.write_bytes(b"external-new-target")

    monkeypatch.setattr(implementation, "_revalidate_all", create_before_publish)

    with pytest.raises(ExportBackendError) as captured:
        export_with_pyav(request)

    assert captured.value.code is ExportBackendErrorCode.TARGET_EXISTS
    assert target.read_bytes() == b"external-new-target"
    assert not tuple(tmp_path.glob(".*.tmp.mp4"))
