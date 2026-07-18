from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from movix.core import Project


@dataclass(frozen=True, slots=True)
class ProjectSnapshot:
    """A complete normalized snapshot of persistent Core Project semantics."""

    normalized_bytes: bytes
    sha256: str

    def __post_init__(self) -> None:
        if not isinstance(self.normalized_bytes, bytes):
            raise TypeError("ProjectSnapshot normalized_bytes must be bytes")
        if not self.normalized_bytes:
            raise ValueError("ProjectSnapshot normalized_bytes must not be empty")
        if not isinstance(self.sha256, str):
            raise TypeError("ProjectSnapshot sha256 must be a string")
        expected = hashlib.sha256(self.normalized_bytes).hexdigest()
        if self.sha256 != expected:
            raise ValueError("ProjectSnapshot sha256 does not match normalized_bytes")

    def matches(self, other: ProjectSnapshot) -> bool:
        """Compare the fast signature first, then the complete normalized bytes."""

        if not isinstance(other, ProjectSnapshot):
            return False
        return (
            self.sha256 == other.sha256
            and self.normalized_bytes == other.normalized_bytes
        )


def create_project_snapshot(project: Project) -> ProjectSnapshot:
    """Validate and normalize every persistent Project JSON v0.2 field."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    project.validate()
    normalized_bytes = json.dumps(
        project.to_dict(),
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return ProjectSnapshot(
        normalized_bytes=normalized_bytes,
        sha256=hashlib.sha256(normalized_bytes).hexdigest(),
    )


__all__ = ["ProjectSnapshot", "create_project_snapshot"]
