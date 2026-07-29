from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from ._project_json_v03 import (
    _TARGET_PROJECT_JSON_SCHEMA,
    _target_project_semantic_document,
)
from ._target_project import _TargetProject


@dataclass(frozen=True, slots=True)
class ProjectSemanticSnapshot:
    schema: str
    normalized_bytes: bytes
    sha256: str

    def __post_init__(self) -> None:
        if self.schema != _TARGET_PROJECT_JSON_SCHEMA:
            raise ValueError("schema must be movix.project.v0.3")
        if not isinstance(self.normalized_bytes, bytes):
            raise TypeError("normalized_bytes must be bytes")
        if not isinstance(self.sha256, str):
            raise TypeError("sha256 must be a string")
        expected = hashlib.sha256(self.normalized_bytes).hexdigest()
        if self.sha256 != expected:
            raise ValueError("sha256 must match normalized_bytes")


def create_project_semantic_snapshot(
    project: _TargetProject,
) -> ProjectSemanticSnapshot:
    document = _target_project_semantic_document(project)
    normalized_bytes = json.dumps(
        document,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return ProjectSemanticSnapshot(
        schema=_TARGET_PROJECT_JSON_SCHEMA,
        normalized_bytes=normalized_bytes,
        sha256=hashlib.sha256(normalized_bytes).hexdigest(),
    )
