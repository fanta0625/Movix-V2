"""Private publication for one frozen Export target.

Core owns the pure local-file observation value. This module turns that frozen
observation into the two publication routes this contract supports:

- an unchanged, confirmed existing regular file is atomically replaced after
  a final observation check; the check and replacement are not a CAS;
- an observation that still matches a missing path is published with a
  provable no-clobber primitive, so an object that appears afterwards keeps its
  bytes and path.

Every cleanup failure is reported through the typed
:class:`~movix.export.report.ExportPublicationReport`; no OSError is swallowed.
"""

from __future__ import annotations

import os
from pathlib import Path

from movix.core import LocalFileObservation

from .errors import (
    ExportBackendErrorCode,
    ExportPhase,
    _export_backend_error,
)
from .report import (
    ExportArtifact,
    ExportArtifactKind,
    ExportCleanupCode,
    ExportPublicationReport,
)
from .target_observation import local_file_publication_issue

_IS_WINDOWS = os.name == "nt"


def _temporary_artifact(path: Path) -> ExportArtifact:
    """Remove one reserved temporary output and report the real result."""
    try:
        path.unlink()
    except FileNotFoundError:
        return ExportArtifact(
            ExportArtifactKind.TEMPORARY_OUTPUT,
            str(path),
            cleaned=True,
        )
    except OSError:
        return ExportArtifact(
            ExportArtifactKind.TEMPORARY_OUTPUT,
            str(path),
            cleaned=False,
            cleanup_code=(
                ExportCleanupCode.TEMPORARY_OUTPUT_CLEANUP_FAILED
            ),
        )
    return ExportArtifact(
        ExportArtifactKind.TEMPORARY_OUTPUT,
        str(path),
        cleaned=True,
    )


def _stale_error(
    target: Path,
    observation: LocalFileObservation,
    reason: str,
) -> Exception:
    return _export_backend_error(
        ExportBackendErrorCode.TARGET_STALE,
        "Export target changed after the overwrite confirmation",
        ExportPhase.PUBLISH,
        path=str(target),
        details={
            "reason": reason,
            "confirmed_existed": observation.existed,
        },
    )


def verify_target_observation(
    target: Path,
    observation: LocalFileObservation,
) -> None:
    """Fail with a structured stale error when the target no longer matches."""
    if observation.canonical_path != str(target):
        raise _stale_error(target, observation, "observation_path_mismatch")
    issue = local_file_publication_issue(observation)
    if issue is None:
        return
    raise _stale_error(target, observation, issue.value)


def build_failure_report(
    target: Path,
    temporary_output: Path | None,
) -> ExportPublicationReport:
    """Build the accurate report for a failed publication attempt."""
    if temporary_output is None:
        return ExportPublicationReport(
            target_path=str(target),
            target_preserved=True,
            temporary_cleaned=True,
        )
    artifact = _temporary_artifact(temporary_output)
    return ExportPublicationReport(
        target_path=str(target),
        target_preserved=True,
        temporary_cleaned=artifact.cleaned,
        unpublished_output_path=None if artifact.cleaned else artifact.path,
        artifacts=(artifact,),
    )


def build_success_report(
    target: Path,
    *,
    temporary_cleaned: bool,
    artifacts: tuple[ExportArtifact, ...] = (),
    target_preserved: bool = True,
) -> ExportPublicationReport:
    return ExportPublicationReport(
        target_path=str(target),
        target_preserved=target_preserved,
        temporary_cleaned=temporary_cleaned,
        artifacts=artifacts,
    )


def publish_target(
    temp: Path,
    target: Path,
    *,
    observation: LocalFileObservation,
) -> ExportPublicationReport:
    """Publish the verified temporary output at the frozen target."""
    verify_target_observation(target, observation)
    if observation.existed:
        if not observation.is_regular_file:
            raise _export_backend_error(
                ExportBackendErrorCode.TARGET_INVALID,
                "Export target exists but is not a regular file",
                ExportPhase.PUBLISH,
                path=str(target),
            )
        return _publish_replace(temp, target)
    return _publish_no_clobber(temp, target)


def _publish_replace(temp: Path, target: Path) -> ExportPublicationReport:
    """Replace a confirmed target after its final check.

    The accepted policy permits an external change in the interval between
    that check and this atomic replacement. No backup/rollback sequence runs.
    """
    try:
        os.replace(temp, target)
    except PermissionError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.PERMISSION_DENIED,
            "Atomic export replacement was denied",
            ExportPhase.PUBLISH,
            path=str(target),
        ) from error
    except OSError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
            "Filesystem cannot provide the requested atomic replacement",
            ExportPhase.PUBLISH,
            path=str(target),
            diagnostics=(str(error),),
        ) from error
    # The rename consumes temp. Do not add filesystem operations after commit.
    return build_success_report(
        target, temporary_cleaned=True, target_preserved=False
    )


def _publish_no_clobber(
    temp: Path,
    target: Path,
) -> ExportPublicationReport:
    try:
        if _IS_WINDOWS:
            temp.rename(target)
        else:
            os.link(temp, target)
    except FileExistsError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.TARGET_EXISTS,
            "Export target appeared before atomic publication",
            ExportPhase.PUBLISH,
            path=str(target),
        ) from error
    except PermissionError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.PERMISSION_DENIED,
            "Atomic export publication was denied",
            ExportPhase.PUBLISH,
            path=str(target),
        ) from error
    except OSError as error:
        raise _export_backend_error(
            ExportBackendErrorCode.ATOMIC_PUBLISH_UNSUPPORTED,
            "Filesystem cannot provide the requested atomic publication",
            ExportPhase.PUBLISH,
            path=str(target),
            diagnostics=(str(error),),
        ) from error
    if _IS_WINDOWS:
        # The no-clobber rename consumes the reserved temporary name.
        return build_success_report(target, temporary_cleaned=True)
    artifact = _temporary_artifact(temp)
    return build_success_report(
        target,
        temporary_cleaned=artifact.cleaned,
        artifacts=(artifact,),
    )


__all__ = [
    "build_failure_report",
    "build_success_report",
    "publish_target",
    "verify_target_observation",
]
