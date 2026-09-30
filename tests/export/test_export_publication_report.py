"""Typed publication/cleanup report model and its propagation."""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.core import Time
from movix.export import (
    ExportArtifact,
    ExportArtifactKind,
    ExportBackendError,
    ExportBackendErrorCode,
    ExportCleanupCode,
    ExportPublicationReport,
    ExportPhase,
    export_with_pyav,
)
from movix.export.coordinator import _from_backend_error

from tests.export.backend_support import make_backend_project, make_backend_request


def _temporary_artifact() -> ExportArtifact:
    return ExportArtifact(
        ExportArtifactKind.TEMPORARY_OUTPUT,
        "C:/out/.target.tmp.mp4",
        cleaned=False,
        cleanup_code=ExportCleanupCode.TEMPORARY_OUTPUT_CLEANUP_FAILED,
    )


def test_cleaned_artifact_cannot_carry_cleanup_code() -> None:
    with pytest.raises(ValueError):
        ExportArtifact(
            ExportArtifactKind.TEMPORARY_OUTPUT,
            "C:/out/tmp.mp4",
            cleaned=True,
            cleanup_code=ExportCleanupCode.TEMPORARY_OUTPUT_CLEANUP_FAILED,
        )


def test_retained_artifact_requires_cleanup_code() -> None:
    with pytest.raises(ValueError):
        ExportArtifact(
            ExportArtifactKind.TEMPORARY_OUTPUT,
            "C:/out/tmp.mp4",
            cleaned=False,
        )


def test_report_rejects_temporary_cleaned_with_unpublished_path() -> None:
    with pytest.raises(ValueError):
        ExportPublicationReport(
            target_path="C:/out/target.mp4",
            target_preserved=True,
            temporary_cleaned=True,
            unpublished_output_path="C:/out/tmp.mp4",
        )


def test_report_exposes_typed_cleanup_failures() -> None:
    report = ExportPublicationReport(
        target_path="C:/out/target.mp4",
        target_preserved=True,
        temporary_cleaned=False,
        unpublished_output_path="C:/out/.target.tmp.mp4",
        artifacts=(_temporary_artifact(),),
    )
    assert report.has_cleanup_failure
    assert report.cleanup_failures == (_temporary_artifact(),)
    assert report.cleanup_failures[0].kind is ExportArtifactKind.TEMPORARY_OUTPUT
    assert report.cleanup_failures[0].path == "C:/out/.target.tmp.mp4"


def test_publication_module_has_no_quiet_cleanup_helper() -> None:
    import movix.export._publication as publication

    assert not hasattr(publication, "_unlink_quietly")


def test_backend_error_publication_survives_coordinator_conversion() -> None:
    report = ExportPublicationReport(
        target_path="C:/out/target.mp4",
        target_preserved=False,
        temporary_cleaned=False,
        unpublished_output_path="C:/out/.target.tmp.mp4",
        artifacts=(_temporary_artifact(),),
    )
    error = ExportBackendError(
        ExportBackendErrorCode.TARGET_STALE,
        "RAW PROVIDER TEXT",
        ExportPhase.PUBLISH,
        path="C:/out/target.mp4",
        publication=report,
    )

    export_error = _from_backend_error(error)

    assert export_error.publication is report
    assert export_error.publication.cleanup_failures[0].cleanup_code is (
        ExportCleanupCode.TEMPORARY_OUTPUT_CLEANUP_FAILED
    )
    assert export_error.message == "RAW PROVIDER TEXT"


def test_panel_projection_preserves_typed_publication() -> None:
    from movix.export import ExportError, ExportStatus
    from movix.export.coordinator import ExportState
    from movix.ui.qt._workspace_export import _panel_export_state

    report = ExportPublicationReport(
        target_path="C:/out/target.mp4",
        target_preserved=True,
        temporary_cleaned=False,
        unpublished_output_path="C:/out/.target.tmp.mp4",
        artifacts=(_temporary_artifact(),),
    )
    state = ExportState(
        "job-1",
        ExportStatus.ERROR,
        None,
        "C:/out/target.mp4",
        ExportError(
            code="export_target_stale",
            message="raw",
            phase="publish",
            publication=report,
        ),
    )

    projected = _panel_export_state(state)

    assert projected.error is not None
    assert projected.error.publication is report


def test_success_receipt_keeps_typed_cleanup_warning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._publication as publication

    original = publication.build_success_report

    def with_sibling_warning(target, *, temporary_cleaned, artifacts=()):
        sibling = ExportArtifact(
            ExportArtifactKind.PUBLICATION_SIBLING,
            str(target.parent / "residual.sibling.mp4"),
            cleaned=False,
            cleanup_code=(
                ExportCleanupCode.PUBLICATION_SIBLING_CLEANUP_FAILED
            ),
        )
        return original(
            target,
            temporary_cleaned=temporary_cleaned,
            artifacts=artifacts + (sibling,),
        )

    monkeypatch.setattr(publication, "build_success_report", with_sibling_warning)
    project, timeline_id = make_backend_project(duration=Time(1, 5))
    target = tmp_path / "cleanup-warning.mp4"
    request = make_backend_request(project, timeline_id, target)

    receipt = export_with_pyav(request)

    assert target.is_file()
    assert receipt.publication is not None
    assert receipt.publication.temporary_cleaned
    failures = receipt.publication.cleanup_failures
    assert failures
    assert failures[0].kind is ExportArtifactKind.PUBLICATION_SIBLING
    assert failures[0].path == str(tmp_path / "residual.sibling.mp4")


def test_failure_report_records_retained_temporary_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.export._publication as publication

    target = tmp_path / "failure.mp4"
    temporary = tmp_path / ".failure.tmp.mp4"
    temporary.write_bytes(b"unpublished")

    real_unlink = Path.unlink

    def refuse_unlink(self, *args, **kwargs):
        if self == temporary:
            raise PermissionError("locked")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", refuse_unlink)

    report = publication.build_failure_report(target, temporary)

    assert not report.temporary_cleaned
    assert report.unpublished_output_path == str(temporary)
    failures = report.cleanup_failures
    assert failures
    assert failures[0].cleanup_code is (
        ExportCleanupCode.TEMPORARY_OUTPUT_CLEANUP_FAILED
    )
    assert failures[0].path == str(temporary)
