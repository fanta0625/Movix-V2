"""Typed publication and cleanup report for one frozen Export target.

The report is the single machine-readable truth for what happened to the
temporary output, the target and any publication sibling artifact. Consumers
must project from these typed fields rather than parse an English message or
guess from free-form diagnostic strings.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ExportArtifactKind(str, Enum):
    """Closed set of publication artifacts Export can leave on disk."""

    TEMPORARY_OUTPUT = "temporary_output"
    PUBLICATION_SIBLING = "publication_sibling"
    DISPLACED_TARGET = "displaced_target"


class ExportCleanupCode(str, Enum):
    """Stable cleanup failure codes for a retained artifact."""

    TEMPORARY_OUTPUT_CLEANUP_FAILED = "export_temporary_output_cleanup_failed"
    PUBLICATION_SIBLING_CLEANUP_FAILED = (
        "export_publication_sibling_cleanup_failed"
    )
    DISPLACED_TARGET_CLEANUP_FAILED = "export_displaced_target_cleanup_failed"


@dataclass(frozen=True, slots=True)
class ExportArtifact:
    """One real publication artifact and whether it was removed."""

    kind: ExportArtifactKind
    path: str
    cleaned: bool
    cleanup_code: ExportCleanupCode | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ExportArtifactKind):
            raise TypeError("ExportArtifact kind must be an ExportArtifactKind")
        if not isinstance(self.path, str) or not self.path:
            raise ValueError("ExportArtifact path must be non-empty")
        if not isinstance(self.cleaned, bool):
            raise TypeError("ExportArtifact cleaned must be bool")
        if self.cleaned and self.cleanup_code is not None:
            raise ValueError(
                "a cleaned ExportArtifact cannot carry a cleanup code"
            )
        if not self.cleaned and self.cleanup_code is None:
            raise ValueError(
                "a retained ExportArtifact must carry a cleanup code"
            )


@dataclass(frozen=True, slots=True)
class ExportPublicationReport:
    """Accurate publication/cleanup state for one Export target attempt."""

    target_path: str
    target_preserved: bool
    temporary_cleaned: bool
    unpublished_output_path: str | None = None
    artifacts: tuple[ExportArtifact, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.target_path, str) or not self.target_path:
            raise ValueError(
                "ExportPublicationReport target_path must be non-empty"
            )
        if not isinstance(self.target_preserved, bool):
            raise TypeError(
                "ExportPublicationReport target_preserved must be bool"
            )
        if not isinstance(self.temporary_cleaned, bool):
            raise TypeError(
                "ExportPublicationReport temporary_cleaned must be bool"
            )
        if self.unpublished_output_path is not None and (
            not isinstance(self.unpublished_output_path, str)
            or not self.unpublished_output_path
        ):
            raise ValueError(
                "ExportPublicationReport unpublished_output_path must be "
                "None or non-empty"
            )
        artifacts = tuple(self.artifacts)
        if any(not isinstance(item, ExportArtifact) for item in artifacts):
            raise TypeError(
                "ExportPublicationReport artifacts must contain "
                "ExportArtifact values"
            )
        if self.temporary_cleaned and self.unpublished_output_path is not None:
            raise ValueError(
                "a report cannot both clean the temporary output and leave "
                "it unpublished"
            )
        object.__setattr__(self, "artifacts", artifacts)

    @property
    def cleanup_failures(self) -> tuple[ExportArtifact, ...]:
        return tuple(item for item in self.artifacts if not item.cleaned)

    @property
    def has_cleanup_failure(self) -> bool:
        return bool(self.cleanup_failures)


__all__ = [
    "ExportArtifact",
    "ExportArtifactKind",
    "ExportCleanupCode",
    "ExportPublicationReport",
]
