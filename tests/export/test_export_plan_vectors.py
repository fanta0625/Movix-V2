from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from movix.core import Time, create_project_semantic_snapshot
from movix.export import (
    ExportPlanError,
    ExportPresetId,
    resolve_export_video_frame,
)
from tests.core.support import load_vector_project_v04
from tests.export.support import build_test_export_plan


VECTOR_ROOT = Path(__file__).parents[1] / "vectors" / "export_plan" / "v0_1"
VECTOR_SCHEMA = "movix.export_plan.vector.v0.1"


def _vectors() -> list[tuple[Path, dict[str, Any], dict[str, Any]]]:
    vectors: list[tuple[Path, dict[str, Any], dict[str, Any]]] = []
    for path in sorted(VECTOR_ROOT.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["vector_schema"] == VECTOR_SCHEMA
        for case in document["cases"]:
            vectors.append((path, document["project"], case))
    return vectors


@pytest.mark.parametrize(
    ("path", "project_document", "case"),
    _vectors(),
    ids=lambda value: value.name if isinstance(value, Path) else None,
)
def test_export_plan_vector(
    path: Path,
    project_document: dict[str, Any],
    case: dict[str, Any],
) -> None:
    del path
    project = load_vector_project_v04(deepcopy(project_document))
    before = create_project_semantic_snapshot(project)
    expected = case["expected"]
    try:
        plan = build_test_export_plan(
            project,
            case["timeline_id"],
            ExportPresetId(case["preset_id"]),
        )
        actual = _plan_to_json(plan, case.get("inspect_frames", []))
    except ExportPlanError as error:
        actual = {"kind": "error", "code": error.code.value}

    assert actual == expected
    assert create_project_semantic_snapshot(project) == before


def _plan_to_json(plan: object, inspect_frames: list[int]) -> dict[str, Any]:
    return {
        "kind": "plan",
        "plan_version": plan.plan_version,
        "preset_id": plan.preset.id.value,
        "canvas": [plan.preset.video.width, plan.preset.video.height],
        "output_color_contract": {
            "dynamic_range": plan.preset.video.output_color_contract.dynamic_range.value,
            "primaries": plan.preset.video.output_color_contract.primaries.value,
            "transfer": plan.preset.video.output_color_contract.transfer.value,
            "matrix": plan.preset.video.output_color_contract.matrix.value,
            "range": plan.preset.video.output_color_contract.range.value,
            "sample_aspect_ratio": [
                plan.preset.video.output_color_contract.sample_aspect_ratio_numerator,
                plan.preset.video.output_color_contract.sample_aspect_ratio_denominator,
            ],
            "bit_depth": plan.preset.video.output_color_contract.bit_depth,
            "chroma_subsampling": (
                plan.preset.video.output_color_contract.chroma_subsampling.value
            ),
        },
        "timeline_duration": _time_to_json(plan.timeline_duration),
        "encoded_duration": _time_to_json(plan.encoded_duration),
        "video_frame_count": plan.video_frame_count,
        "timeline_audio_frame_count": plan.timeline_audio_frame_count,
        "audio_frame_count": plan.audio_frame_count,
        "has_audio_stream": plan.has_audio_stream,
        "audio_padding_window": (
            [
                plan.audio_padding_window.start_frame,
                plan.audio_padding_window.end_frame,
            ]
            if plan.audio_padding_window is not None
            else None
        ),
        "segments": [
            {
                "timeline_range": {
                    "start": _time_to_json(segment.timeline_range.start),
                    "duration": _time_to_json(segment.timeline_range.duration),
                },
                "video_clip_id": (
                    segment.video.clip_id if segment.video is not None else None
                ),
                "audio_clip_id": (
                    segment.audio.clip_id if segment.audio is not None else None
                ),
                "audio_silence_reason": (
                    segment.audio_silence_reason.value
                    if segment.audio_silence_reason is not None
                    else None
                ),
                "audio_window": [
                    segment.audio_output_window.start_frame,
                    segment.audio_output_window.end_frame,
                ],
            }
            for segment in plan.segments
        ],
        "frames": [
            {
                "frame_index": frame_index,
                "kind": target.kind.value,
                "timeline_time": _time_to_json(target.timeline_time),
                "source_time": (
                    _time_to_json(target.source_time)
                    if target.source_time is not None
                    else None
                ),
            }
            for frame_index in inspect_frames
            for target in [resolve_export_video_frame(plan, frame_index)]
        ],
    }


def _time_to_json(value: Time) -> dict[str, int]:
    fraction = value.to_fraction()
    return {"value": fraction.numerator, "timescale": fraction.denominator}
