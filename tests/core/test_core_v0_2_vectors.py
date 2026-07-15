from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from movix.core import Project

VECTOR_ROOT = Path(__file__).parents[1] / "vectors" / "core_v0_2" / "v0_1"
VECTOR_SCHEMA = "movix.core_v0_2.vector.v0.1"


def _vectors() -> list[tuple[Path, dict[str, Any]]]:
    vectors: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(VECTOR_ROOT.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["vector_schema"] == VECTOR_SCHEMA
        for case in document["cases"]:
            vectors.append((path, case))
    return vectors


@pytest.mark.parametrize(
    ("path", "case"),
    _vectors(),
    ids=lambda value: value.name if isinstance(value, Path) else value["name"],
)
def test_core_v0_2_vector(path: Path, case: dict[str, Any]) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["vector_schema"] == VECTOR_SCHEMA

    project = Project.from_dict(deepcopy(case["input_project"]))

    assert project.to_dict() == case["expected_project"]
