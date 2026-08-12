from __future__ import annotations

from movix.core import create_project_semantic_snapshot

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from movix.core import (
    ConformPolicy,
    CoreError,
    Project,
    ResolvedVideoContent,
    ResolvedVideoGap,
    ResolvedVideoOutsideTimeline,
    Time,
    resolve_video_at,
)
from tests.core.support import load_vector_project_v04, round_trip_project_v04

VECTOR_ROOT = Path(__file__).parents[1] / "vectors" / "media_time" / "v0_1"
VECTOR_SCHEMA = "movix.media_time.vector.v0.1"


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
def test_media_time_vector(path: Path, case: dict[str, Any]) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    project = load_vector_project_v04(deepcopy(document["project"]))
    _apply_corruption(project, case.get("corruption"))
    if case.get("round_trip"):
        project = round_trip_project_v04(project)

    before = create_project_semantic_snapshot(project) if case.get("assert_read_only") else None
    expected = case["expected"]
    query = case["query"]
    try:
        result = resolve_video_at(
            project,
            query["timeline_id"],
            _time_from_json(query["at"]),
        )
    except CoreError as error:
        actual: dict[str, Any] = {
            "kind": "error",
            "code": error.code.value,
        }
        if "path" in expected:
            actual["path"] = error.path
    else:
        actual = _result_to_json(result)

    assert actual == expected
    if before is not None:
        assert create_project_semantic_snapshot(project) == before


def _apply_corruption(project: Project, corruption: dict[str, Any] | None) -> None:
    if corruption is None:
        return
    clip = project.get_timeline(corruption["timeline_id"]).get_item(
        corruption["clip_id"]
    )
    value: object = corruption["value"]
    if corruption.get("as_conform"):
        value = ConformPolicy(value)
    object.__setattr__(clip, corruption["field"], value)


def _time_from_json(data: dict[str, int]) -> Time:
    return Time(data["value"], data["timescale"])


def _time_to_json(value: Time) -> dict[str, int]:
    fraction = value.to_fraction()
    return {"value": fraction.numerator, "timescale": fraction.denominator}


def _result_to_json(result: object) -> dict[str, Any]:
    if isinstance(result, ResolvedVideoContent):
        return {
            "kind": "content",
            "timeline_id": result.timeline_id,
            "timeline_time": _time_to_json(result.timeline_time),
            "layers": [
                {
                    "track_id": layer.track_id,
                    "clip_id": layer.clip_id,
                    "asset_id": layer.asset_id,
                    "stream_id": layer.stream_id,
                    "source_time": _time_to_json(layer.source_time),
                    "sample_time": _time_to_json(layer.sample_time),
                    "source_frame": layer.source_frame,
                    "conform": layer.conform.value,
                }
                for layer in result.layers
            ],
        }
    if isinstance(result, ResolvedVideoGap):
        return {
            "kind": "gap",
            "timeline_id": result.timeline_id,
            "timeline_time": _time_to_json(result.timeline_time),
        }
    if isinstance(result, ResolvedVideoOutsideTimeline):
        return {
            "kind": "outside_timeline",
            "timeline_id": result.timeline_id,
            "timeline_time": _time_to_json(result.timeline_time),
            "timeline_duration": _time_to_json(result.timeline_duration),
        }
    raise AssertionError(f"Unknown result type: {type(result).__name__}")
