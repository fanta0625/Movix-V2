from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterator

import pytest

from movix.core import (
    MediaPathFlavor,
    Project,
    ProjectDocumentContext,
    create_project_semantic_snapshot,
)
from tests.core.support import project_document_context


ROOT = Path(__file__).parents[2]
ARTIFACT_ROOTS = (ROOT / "tests" / "fixtures", ROOT / "tests" / "vectors")
PROJECT_SCHEMA_PREFIX = "movix.project.v"
PROJECT_SCHEMA = "movix.project.v0.4"
PROJECT_FIELDS = {
    "schema",
    "id",
    "name",
    "metadata",
    "assets",
    "sequence",
    "timeline",
}


def _nested_project_documents(value: object) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        schema = value.get("schema")
        if isinstance(schema, str) and schema.startswith(PROJECT_SCHEMA_PREFIX):
            yield value
            return
        for child in value.values():
            yield from _nested_project_documents(child)
    elif isinstance(value, list):
        for child in value:
            yield from _nested_project_documents(child)


def _artifact_cases() -> list[tuple[Path, int, dict[str, Any], bool]]:
    cases = []
    for root in ARTIFACT_ROOTS:
        for path in sorted(root.rglob("*.json")):
            top_level = json.loads(path.read_text(encoding="utf-8"))
            projects = list(_nested_project_documents(top_level))
            for index, project_document in enumerate(projects):
                cases.append((path, index, project_document, project_document is top_level))
    return cases


@pytest.mark.parametrize(
    ("path", "index", "document", "is_standalone"),
    _artifact_cases(),
    ids=lambda value: value.name if isinstance(value, Path) else None,
)
def test_current_project_artifact_is_canonical_v04(
    path: Path,
    index: int,
    document: dict[str, Any],
    is_standalone: bool,
) -> None:
    assert document["schema"] == PROJECT_SCHEMA
    assert set(document) == PROJECT_FIELDS
    assert "main_timeline_id" not in document
    assert "timelines" not in document
    for asset in document["assets"]:
        assert "uri_kind" in asset
        assert "expected_media_baseline" in asset
        assert "confirmed_stream_ids" in asset

    if is_standalone:
        project = Project.load_json(path)
        context = project_document_context(path)
    else:
        context = ProjectDocumentContext(
            MediaPathFlavor.POSIX,
            f"/artifacts/{path.stem}-{index}.movix",
        )
        project = Project.from_dict(deepcopy(document), source_context=context)

    canonical = project.to_dict(target_context=context)
    assert canonical == document
    reloaded = Project.from_dict(deepcopy(canonical), source_context=context)
    assert create_project_semantic_snapshot(reloaded) == create_project_semantic_snapshot(
        project
    )
    assert reloaded.to_dict(target_context=context) == canonical
