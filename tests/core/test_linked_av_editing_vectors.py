from __future__ import annotations

from movix.core import create_project_semantic_snapshot

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from movix.core import CoreError, LinkedAVSplitIds, Project, Time
from tests.core.support import load_vector_project_v04


VECTOR_ROOT = Path(__file__).parents[1] / "vectors" / "linked_av_editing" / "v0_1"
VECTOR_SCHEMA = "movix.linked_av_editing.vector.v0.1"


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
def test_linked_av_editing_vector(path: Path, case: dict[str, Any]) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["vector_schema"] == VECTOR_SCHEMA
    project = load_vector_project_v04(deepcopy(case["project"]))
    before = create_project_semantic_snapshot(project)
    editor = project.edit_timeline(case["timeline_id"])

    if "expected_error" in case:
        with pytest.raises(CoreError) as raised:
            _apply(editor, case["operation"])
        assert raised.value.code.value == case["expected_error"]["code"]
        assert create_project_semantic_snapshot(project) == before
        return

    _apply(editor, case["operation"])
    assert create_project_semantic_snapshot(project) == create_project_semantic_snapshot(
        load_vector_project_v04(deepcopy(case["expected"]["project"]))
    )


def _apply(editor: object, operation: dict[str, Any]) -> None:
    operation_type = operation["type"]
    if operation_type == "move_linked_av":
        editor.move_linked_av(  # type: ignore[union-attr]
            operation["link_id"],
            new_start=_time(operation["new_start"]),
            target_video_track_id=operation.get("target_video_track_id"),
            target_audio_track_id=operation.get("target_audio_track_id"),
        )
    elif operation_type == "trim_linked_av_start":
        editor.trim_linked_av_start(  # type: ignore[union-attr]
            operation["link_id"],
            _time(operation["new_start"]),
        )
    elif operation_type == "trim_linked_av_end":
        editor.trim_linked_av_end(  # type: ignore[union-attr]
            operation["link_id"],
            _time(operation["new_end"]),
        )
    elif operation_type == "split_linked_av":
        raw_ids = operation.get("right_ids")
        right_ids = (
            None
            if raw_ids is None
            else LinkedAVSplitIds(
                right_video_clip_id=raw_ids["video_clip_id"],
                right_audio_clip_id=raw_ids["audio_clip_id"],
                right_link_id=raw_ids["link_id"],
            )
        )
        editor.split_linked_av(  # type: ignore[union-attr]
            operation["link_id"],
            _time(operation["at"]),
            right_ids=right_ids,
        )
    elif operation_type == "merge_linked_av_split":
        editor.merge_linked_av_split(  # type: ignore[union-attr]
            operation["left_link_id"],
            operation["right_link_id"],
        )
    elif operation_type == "delete_linked_av":
        editor.delete_linked_av(operation["link_id"])  # type: ignore[union-attr]
    elif operation_type == "move_clip":
        editor.move(  # type: ignore[union-attr]
            operation["clip_id"],
            new_start=_time(operation["new_start"]),
        )
    else:
        raise AssertionError(f"unsupported linked A/V vector operation: {operation_type}")


def _time(value: dict[str, int]) -> Time:
    return Time(value["value"], value["timescale"])
