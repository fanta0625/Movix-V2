"""Capture and comparison for one frozen local-file observation.

Core owns the pure :class:`~movix.core.LocalFileObservation` value. This module
owns the real filesystem capture, the stable staleness classification and the
Export overwrite-authorization interpretation that depends on it. No other
package may re-derive these rules.
"""

from __future__ import annotations

import stat
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from movix.core import LocalFileObservation, LocalFileType


class LocalFilePublicationIssue(str, Enum):
    """Closed reasons a frozen observation cannot authorize publication."""

    MISSING = "missing"
    APPEARED = "appeared"
    TYPE_CHANGED = "type_changed"
    IDENTITY_CHANGED = "identity_changed"
    SIZE_CHANGED = "size_changed"
    MTIME_CHANGED = "mtime_changed"
    CTIME_CHANGED = "ctime_changed"
    UNREADABLE = "unreadable"
    OVERWRITE_UNSUPPORTED = "overwrite_unsupported"


class ExportTargetObservationErrorCode(str, Enum):
    """Stable code for an Export-owned capture failure."""

    UNOBSERVABLE = "export_target_unobservable"


@dataclass(frozen=True, slots=True)
class ExportTargetObservationError(Exception):
    """Export-owned structured failure to observe one local target.

    An unobservable target is not a missing target: the caller must not invent
    a ``LocalFileObservation`` for it. The exact path and a stable code travel
    with the error so the formal Start/Retry command path can surface it.
    """

    code: ExportTargetObservationErrorCode
    message: str
    path: str | None = None
    diagnostics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.code, ExportTargetObservationErrorCode):
            raise TypeError(
                "ExportTargetObservationError code must be an "
                "ExportTargetObservationErrorCode"
            )
        if not isinstance(self.message, str):
            raise TypeError(
                "ExportTargetObservationError message must be a string"
            )
        if self.path is not None and (
            not isinstance(self.path, str) or not self.path
        ):
            raise ValueError(
                "ExportTargetObservationError path must be None or non-empty"
            )
        diagnostics = tuple(self.diagnostics)
        if any(not isinstance(value, str) for value in diagnostics):
            raise TypeError(
                "ExportTargetObservationError diagnostics must contain strings"
            )
        object.__setattr__(self, "diagnostics", diagnostics)
        Exception.__init__(self, self.message)

    def __str__(self) -> str:
        return self.message


def _unobservable_error(
    message: str,
    *,
    path: str,
    diagnostics: tuple[str, ...],
) -> ExportTargetObservationError:
    return ExportTargetObservationError(
        code=ExportTargetObservationErrorCode.UNOBSERVABLE,
        message=message,
        path=path,
        diagnostics=diagnostics,
    )


def _current_file_type(status: object) -> LocalFileType:
    mode = status.st_mode  # type: ignore[attr-defined]
    if stat.S_ISREG(mode):
        return LocalFileType.REGULAR_FILE
    if stat.S_ISDIR(mode):
        return LocalFileType.DIRECTORY
    return LocalFileType.OTHER


def observe_local_file(target_path: str | Path) -> LocalFileObservation:
    """Capture the current facts of one local path without creating data.

    A path that cannot be observed raises an Export-owned structured error
    instead of fabricating an existing observation. A missing path is a real
    observation (``LocalFileType.MISSING``), not a failure.
    """
    requested = str(target_path)
    try:
        resolved = Path(target_path).resolve()
    except (OSError, RuntimeError) as error:
        raise _unobservable_error(
            "The Export target path could not be resolved",
            path=requested,
            diagnostics=(type(error).__name__, str(error)),
        ) from error
    try:
        status = resolved.stat()
    except FileNotFoundError:
        return LocalFileObservation(str(resolved), LocalFileType.MISSING)
    except OSError as error:
        raise _unobservable_error(
            "The Export target could not be observed",
            path=str(resolved),
            diagnostics=(type(error).__name__, str(error)),
        ) from error
    return LocalFileObservation(
        canonical_path=str(resolved),
        file_type=_current_file_type(status),
        device=status.st_dev,
        file_id=status.st_ino,
        size_bytes=status.st_size,
        mtime_ns=status.st_mtime_ns,
        ctime_ns=status.st_ctime_ns,
    )


def local_file_publication_issue(
    observation: LocalFileObservation,
) -> LocalFilePublicationIssue | None:
    """Return the stable blocking issue, or None when publication may proceed.

    Stale issues mean the path no longer matches the frozen observation.
    ``OVERWRITE_UNSUPPORTED`` means the observation still matches an existing
    object, which this contract never overwrites.
    """
    if not isinstance(observation, LocalFileObservation):
        raise TypeError(
            "observation must be a LocalFileObservation"
        )
    resolved = Path(observation.canonical_path)
    try:
        status = resolved.stat()
    except FileNotFoundError:
        if observation.existed:
            return LocalFilePublicationIssue.MISSING
    except OSError:
        return LocalFilePublicationIssue.UNREADABLE
    else:
        if not observation.existed:
            return LocalFilePublicationIssue.APPEARED
        if _current_file_type(status) is not observation.file_type:
            return LocalFilePublicationIssue.TYPE_CHANGED
        if (
            observation.device != status.st_dev
            or observation.file_id != status.st_ino
        ):
            return LocalFilePublicationIssue.IDENTITY_CHANGED
        if observation.size_bytes != status.st_size:
            return LocalFilePublicationIssue.SIZE_CHANGED
        if observation.mtime_ns != status.st_mtime_ns:
            return LocalFilePublicationIssue.MTIME_CHANGED
        if observation.ctime_ns != status.st_ctime_ns:
            return LocalFilePublicationIssue.CTIME_CHANGED
    if observation.existed:
        return LocalFilePublicationIssue.OVERWRITE_UNSUPPORTED
    return None


def local_file_stale_reason(
    observation: LocalFileObservation,
) -> str | None:
    """Return the stable stale reason, or None when the target still matches."""
    issue = local_file_publication_issue(observation)
    if issue is None or issue is LocalFilePublicationIssue.OVERWRITE_UNSUPPORTED:
        return None
    return issue.value


def local_file_matches_current(observation: LocalFileObservation) -> bool:
    return local_file_stale_reason(observation) is None


def is_overwrite_unsupported(issue: LocalFilePublicationIssue | None) -> bool:
    return issue is LocalFilePublicationIssue.OVERWRITE_UNSUPPORTED


__all__ = [
    "ExportTargetObservationError",
    "ExportTargetObservationErrorCode",
    "LocalFilePublicationIssue",
    "is_overwrite_unsupported",
    "local_file_matches_current",
    "local_file_publication_issue",
    "local_file_stale_reason",
    "observe_local_file",
]
