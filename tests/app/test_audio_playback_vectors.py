from __future__ import annotations

from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)

import json
from array import array
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from movix.app import (
    ResolvedPreviewAudioContent,
    ResolvedPreviewAudioMix,
    ResolvedPreviewAudioSilence,
    ResolvedPreviewOutsideTimeline,
    resolve_preview_audio_at,
)
from movix.core import ContainerStreamBinding, CoreError, Project, Time, TimeRange
from movix.media import (
    AudioOutputSpec,
    AudioSampleFormat,
    AudioSampleWindow,
    MediaError,
    audio_sample_index_at_or_after,
    map_audio_physical_time_to_timeline,
    mix_pcm_payloads,
    resolve_audio_sample_window,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from tests.core.support import load_vector_project


VECTOR_ROOT = Path(__file__).parents[1] / "vectors" / "audio_playback" / "v0_1"
VECTOR_SCHEMA = "movix.audio_playback.vector.v0.1"
PURE_OPERATIONS = frozenset(
    {
        "resolve_preview_audio",
        "sample_index",
        "sample_window",
        "physical_time_to_timeline",
        "partition",
        "mix_pcm",
    }
)
PROVIDER_REFERENCE_OPERATIONS = frozenset({"decode_exact_audio_stream"})


def _documents() -> list[tuple[Path, dict[str, Any]]]:
    documents: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(VECTOR_ROOT.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["vector_schema"] == VECTOR_SCHEMA
        documents.append((path, document))
    return documents


def _vectors() -> list[tuple[Path, dict[str, Any], dict[str, Any]]]:
    vectors: list[tuple[Path, dict[str, Any], dict[str, Any]]] = []
    for path, document in _documents():
        if document.get("evidence", "contract_exact") != "contract_exact":
            continue
        for case in document["cases"]:
            vectors.append((path, document, case))
    return vectors


def test_audio_playback_vector_documents_are_well_formed() -> None:
    seen: set[str] = set()
    for path, document in _documents():
        evidence = document.get("evidence", "contract_exact")
        assert evidence in {"contract_exact", "provider_reference"}
        assert document["cases"], path
        for case in document["cases"]:
            assert case["name"] not in seen, case["name"]
            seen.add(case["name"])
            assert "expected" in case and "kind" in case["expected"]
            if evidence == "contract_exact":
                assert case["operation"] in PURE_OPERATIONS
            else:
                assert case["operation"] in PROVIDER_REFERENCE_OPERATIONS


@pytest.mark.parametrize(
    ("path", "document", "case"),
    _vectors(),
    ids=lambda value: value.name if isinstance(value, Path) else None,
)
def test_audio_playback_vector(
    path: Path,
    document: dict[str, Any],
    case: dict[str, Any],
) -> None:
    del path
    project = (
        None
        if "project" not in document
        else load_vector_project(deepcopy(document["project"]))
    )
    before = (
        create_project_semantic_snapshot(project)
        if project is not None and case.get("assert_read_only")
        else None
    )

    try:
        actual = _execute(document, case, project)
    except CoreError as error:
        actual = {"kind": "error", "code": error.code.value}
    except MediaError as error:
        actual = {"kind": "error", "code": error.code}

    assert actual == case["expected"], case["name"]
    if before is not None:
        assert project is not None
        assert create_project_semantic_snapshot(project) == before


def _execute(
    document: dict[str, Any],
    case: dict[str, Any],
    project: Project | None,
) -> dict[str, Any]:
    operation = case["operation"]
    if operation == "resolve_preview_audio":
        assert project is not None
        query = case["query"]
        program = evaluate_full_program(
            project,
            correlation=ProgramInputCorrelation(
                "audio-vector",
                project.id,
                project.sequence.id,
                query["timeline_id"],
                0,
                create_project_semantic_snapshot(project),
            ),
        )
        assert isinstance(program, ProgramEvaluationSuccess)
        return _resolution_to_json(
            resolve_preview_audio_at(
                program,
                _time(query["at"]),
            )
        )
    if operation == "sample_index":
        request = case["input"]
        return {
            "kind": "sample_index",
            "index": audio_sample_index_at_or_after(
                _time(request["at"]),
                request["sample_rate"],
            ),
        }
    if operation == "sample_window":
        window = _window(case["input"])
        return _window_to_json(window, case["input"])
    if operation == "physical_time_to_timeline":
        request = case["input"]
        return {
            "kind": "physical_time_to_timeline",
            "timeline_time": _time_to_json(
                map_audio_physical_time_to_timeline(
                    physical_time=_time(request["physical_time"]),
                    physical_first_presentation_time=_time(
                        request["physical_first_presentation_time"]
                    ),
                    timeline_range=_range(request["timeline_range"]),
                    source_range=_range(request["source_range"]),
                )
            ),
        }
    if operation == "partition":
        return _partition_to_json(case["input"])
    if operation == "mix_pcm":
        request = case["input"]
        payloads = tuple(
            bytes.fromhex(contribution["float32_le_hex"])
            for contribution in request["contributions"]
        )
        mixed = mix_pcm_payloads(
            payloads,
            frame_count=request["frame_count"],
            output_spec=_output_spec(request["output_spec"]),
        )
        return {
            "kind": "mixed_pcm",
            "payload_hex": mixed.hex(),
            "values": _decode_values(
                mixed,
                request["output_spec"]["sample_format"],
            ),
        }
    raise AssertionError(f"Unsupported vector operation: {operation}")


def _decode_values(payload: bytes, sample_format: str) -> list[Any]:
    typecode = {
        "float32": "f",
        "int16": "h",
        "int32": "i",
        "uint8": "B",
    }[sample_format]
    values = array(typecode)
    values.frombytes(payload)
    return list(values)


def _window(value: dict[str, Any]) -> AudioSampleWindow:
    return resolve_audio_sample_window(
        timeline_range=_range(value["timeline_range"]),
        source_range=_range(value["source_range"]),
        source_sample_rate=value["source_sample_rate"],
        output_spec=_output_spec(value["output_spec"]),
    )


def _output_spec(value: dict[str, Any]) -> AudioOutputSpec:
    return AudioOutputSpec(
        sample_rate=value["sample_rate"],
        channel_count=value["channel_count"],
        sample_format=AudioSampleFormat(value["sample_format"]),
    )


def _window_to_json(
    window: AudioSampleWindow,
    request: dict[str, Any],
) -> dict[str, Any]:
    physical_first_data = request.get("physical_first_presentation_time")
    physical_first = (
        None if physical_first_data is None else _time(physical_first_data)
    )
    samples = []
    for output_frame in request.get("inspect_output_frames", []):
        sample = {
            "output_frame": output_frame,
            "timeline_time": _time_to_json(
                window.timeline_time_for_output_frame(output_frame)
            ),
            "source_time": _time_to_json(
                window.source_time_for_output_frame(output_frame)
            ),
        }
        if physical_first is not None:
            sample["physical_phase_time"] = _time_to_json(
                window.physical_phase_time_for_output_frame(
                    output_frame,
                    physical_first_presentation_time=physical_first,
                )
            )
        samples.append(sample)

    first_output_source_time = (
        None
        if window.output_frame_count == 0
        else window.source_time_for_output_frame(window.output_start_frame)
    )
    selected_source_start_time = Time(
        window.source_start_sample,
        window.source_sample_rate,
    )
    return {
        "kind": "sample_window",
        "source_sample_range": {
            "start": window.source_start_sample,
            "end": window.source_end_sample,
            "count": window.source_sample_count,
        },
        "output_frame_range": {
            "start": window.output_start_frame,
            "end": window.output_end_frame,
            "count": window.output_frame_count,
        },
        "selected_source_start_time": _time_to_json(selected_source_start_time),
        "first_output_source_time": (
            None
            if first_output_source_time is None
            else _time_to_json(first_output_source_time)
        ),
        "selected_start_matches_first_output_phase": (
            first_output_source_time == selected_source_start_time
        ),
        "samples": samples,
    }


def _partition_to_json(request: dict[str, Any]) -> dict[str, Any]:
    left = _window(request["left"])
    right = _window(request["right"])
    physical_first = _time(request["physical_first_presentation_time"])
    continuous = resolve_audio_sample_window(
        timeline_range=TimeRange(
            left.timeline_range.start,
            left.timeline_range.duration + right.timeline_range.duration,
        ),
        source_range=TimeRange(
            left.source_range.start,
            left.source_range.duration + right.source_range.duration,
        ),
        source_sample_rate=left.source_sample_rate,
        output_spec=left.output_spec,
    )
    boundary_frame = right.output_start_frame
    right_source_time = right.source_time_for_output_frame(boundary_frame)
    continuous_source_time = continuous.source_time_for_output_frame(boundary_frame)
    right_physical_time = right.physical_phase_time_for_output_frame(
        boundary_frame,
        physical_first_presentation_time=physical_first,
    )
    continuous_physical_time = continuous.physical_phase_time_for_output_frame(
        boundary_frame,
        physical_first_presentation_time=physical_first,
    )
    return {
        "kind": "partition",
        "left_source_sample_range": _index_range(
            left.source_start_sample,
            left.source_end_sample,
        ),
        "right_source_sample_range": _index_range(
            right.source_start_sample,
            right.source_end_sample,
        ),
        "left_output_frame_range": _index_range(
            left.output_start_frame,
            left.output_end_frame,
        ),
        "right_output_frame_range": _index_range(
            right.output_start_frame,
            right.output_end_frame,
        ),
        "source_boundary_equal": left.source_end_sample
        == right.source_start_sample,
        "output_boundary_equal": left.output_end_frame
        == right.output_start_frame,
        "boundary_output_frame": boundary_frame,
        "right_source_time": _time_to_json(right_source_time),
        "continuous_source_time": _time_to_json(continuous_source_time),
        "source_phase_equal": right_source_time == continuous_source_time,
        "right_physical_phase_time": _time_to_json(right_physical_time),
        "continuous_physical_phase_time": _time_to_json(continuous_physical_time),
        "physical_phase_equal": right_physical_time == continuous_physical_time,
    }


def _index_range(start: int, end: int) -> dict[str, int]:
    return {"start": start, "end": end, "count": end - start}


def _resolution_to_json(result: object) -> dict[str, Any]:
    if isinstance(result, ResolvedPreviewAudioContent):
        return _content_to_json(result)
    if isinstance(result, ResolvedPreviewAudioMix):
        return {
            "kind": "mix",
            "timeline_id": result.timeline_id,
            "timeline_range": _range_to_json(result.timeline_range),
            "contributions": [
                _content_to_json(contribution)
                for contribution in result.contributions
            ],
        }
    if isinstance(result, ResolvedPreviewAudioSilence):
        return {
            "kind": "silence",
            "timeline_id": result.timeline_id,
            "timeline_range": _range_to_json(result.timeline_range),
            "reason": result.reason.value,
        }
    if isinstance(result, ResolvedPreviewOutsideTimeline):
        return {
            "kind": "outside_timeline",
            "timeline_id": result.timeline_id,
            "timeline_time": _time_to_json(result.timeline_time),
            "timeline_duration": _time_to_json(result.timeline_duration),
        }
    raise AssertionError(f"Unknown resolution: {type(result).__name__}")


def _content_to_json(result: ResolvedPreviewAudioContent) -> dict[str, Any]:
    return {
        "kind": "content",
        "timeline_id": result.timeline_id,
        "timeline_range": _range_to_json(result.timeline_range),
        "track_id": result.track_id,
        "clip_id": result.clip_id,
        "asset_id": result.asset_id,
        "stream_id": result.stream_id,
        "media_target": result.media_target.normalized_absolute_path,
        "source_range": _range_to_json(result.source_range),
        "asset_presentation_range": _range_to_json(
            result.asset_presentation_range
        ),
        "source_sample_rate": result.source_sample_rate,
        "binding": _binding_to_json(result.binding),
        "physical_first_presentation_time": _time_to_json(
            result.physical_first_presentation_time
        ),
    }


def _binding_to_json(
    binding: ContainerStreamBinding | None,
) -> dict[str, Any] | None:
    if binding is None:
        return None
    return {
        "container_stream_index": binding.container_stream_index,
        "kind": binding.kind.value,
        "format_stream_id": binding.format_stream_id,
    }


def _time(value: dict[str, int]) -> Time:
    return Time(value["value"], value["timescale"])


def _range(value: dict[str, Any]) -> TimeRange:
    return TimeRange(
        start=_time(value["start"]),
        duration=_time(value["duration"]),
    )


def _time_to_json(value: Time) -> dict[str, int]:
    fraction = value.to_fraction()
    return {"value": fraction.numerator, "timescale": fraction.denominator}


def _range_to_json(value: TimeRange) -> dict[str, dict[str, int]]:
    return {
        "start": _time_to_json(value.start),
        "duration": _time_to_json(value.duration),
    }
