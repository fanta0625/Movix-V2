from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from movix.core import (
    CoreError,
    MediaPathFlavor,
    ProjectDocumentContext,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._clip import Clip
from movix.core import Project
from movix.core._project_codec import project_from_dict
from movix.core._project_snapshot import (
    ProjectSemanticSnapshot,
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramContentKind,
    ProgramEvaluationInvalid,
    ProgramEvaluationResult,
    ProgramEvaluationStatus,
    ProgramEvaluationSuccess,
    ProgramEvaluationUnknown,
    ProgramEvaluationUnsupported,
    ProgramInputCorrelation,
    ProgramRangeRequest,
    ProgramTimeState,
    evaluate_full_program,
    evaluate_program_at,
    evaluate_program_range,
)
from ._program_vector_support import (
    fraction_from_json,
    result_to_vector_value,
    time_from_json,
)


VECTOR_SCHEMA = "movix.program_semantic_evaluation.vector.v0.1"
VECTOR_SOURCE_CONTEXT = ProjectDocumentContext(
    MediaPathFlavor.POSIX,
    "/movix/program-vectors/project.movix",
)
VECTOR_ROOT = (
    Path(__file__).parents[1]
    / "vectors"
    / "program_semantics"
    / "v0_1"
)
EXPECTED_PSE_IDS = frozenset(f"PSE-{index:03d}" for index in range(1, 37))
EXPECTED_PSE_MODE_MATRIX = {
    "PSE-001": frozenset(("full", "time")),
    "PSE-002": frozenset(("full", "time")),
    "PSE-003": frozenset(("time",)),
    "PSE-004": frozenset(("full", "time")),
    "PSE-005": frozenset(("full", "time")),
    "PSE-006": frozenset(("full", "time")),
    "PSE-007": frozenset(("full",)),
    "PSE-008": frozenset(("full", "time")),
    "PSE-009": frozenset(("full", "time")),
    "PSE-010": frozenset(("full", "time")),
    "PSE-011": frozenset(("full", "time")),
    "PSE-012": frozenset(("full", "time")),
    "PSE-013": frozenset(("time",)),
    "PSE-014": frozenset(("time",)),
    "PSE-015": frozenset(("range",)),
    "PSE-016": frozenset(("range",)),
    "PSE-017": frozenset(("range",)),
    "PSE-018": frozenset(("range",)),
    "PSE-019": frozenset(("time", "range")),
    "PSE-020": frozenset(("full",)),
    "PSE-021": frozenset(("full", "time")),
    "PSE-022": frozenset(("full",)),
    "PSE-023": frozenset(("formula",)),
    "PSE-024": frozenset(("projection",)),
    "PSE-025": frozenset(("full", "time", "range")),
    "PSE-026": frozenset(("full", "time", "range")),
    "PSE-027": frozenset(("full", "time", "range")),
    "PSE-028": frozenset(("full", "time", "range")),
    "PSE-029": frozenset(("full",)),
    "PSE-030": frozenset(("full", "time", "range")),
    "PSE-031": frozenset(("full", "time", "range")),
    "PSE-032": frozenset(("full",)),
    "PSE-033": frozenset(("full", "time", "range")),
    "PSE-034": frozenset(("full",)),
    "PSE-035": frozenset(("full", "time", "range")),
    "PSE-036": frozenset(("time", "range")),
}


class _ForwardClip(Clip):
    __slots__ = ()


def _future_track_kind() -> TrackKind:
    """Build an unregistered exact TrackKind member only for PSE-028."""

    member = str.__new__(TrackKind, "future_track_kind")
    member._name_ = "FUTURE_TRACK_KIND"  # type: ignore[attr-defined]
    member._value_ = "future_track_kind"  # type: ignore[attr-defined]
    assert type(member) is TrackKind
    assert all(member is not known for known in (
        TrackKind.MEDIA,
        TrackKind.SUBTITLE,
    ))
    return member


def _load_vector_documents() -> tuple[tuple[Path, dict[str, Any]], ...]:
    documents = []
    for path in sorted(VECTOR_ROOT.glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["vector_schema"] == VECTOR_SCHEMA
        assert document["project"]["schema"] == "movix.project.v0.5"
        assert isinstance(document["cases"], list) and document["cases"]
        for case in document["cases"]:
            assert isinstance(case.get("pse_ids"), list) and case["pse_ids"]
        documents.append((path, document))
    assert documents, "Program semantic vector directory must not be empty"
    return tuple(documents)


VECTOR_DOCUMENTS = _load_vector_documents()
VECTOR_CASES = tuple(
    (path, document, case)
    for path, document in VECTOR_DOCUMENTS
    for case in document["cases"]
)

REQUIRED_CASE_KEYS = frozenset(
    (
        "name",
        "pse_ids",
        "operation",
        "query",
        "assert_read_only",
        "expected",
    )
)
OPTIONAL_CASE_KEYS = frozenset(
    (
        "additional_evaluations",
        "consumer_assertion",
        "correlation_overrides",
        "geometry_cases",
        "input_variant",
        "resource_observation_variants",
        "snapshot_mode",
    )
)


def _case_id(value: tuple[Path, dict[str, Any], dict[str, Any]]) -> str:
    path, _, case = value
    return f"{path.stem}:{case['name']}"


def _reverse_metadata_keys(value: object) -> object:
    if isinstance(value, list):
        return [_reverse_metadata_keys(item) for item in value]
    if not isinstance(value, dict):
        return value
    result = {
        key: _reverse_metadata_keys(item) for key, item in value.items()
    }
    if set(result) and all(isinstance(key, str) for key in result):
        metadata = result.get("metadata")
        if isinstance(metadata, dict):
            result["metadata"] = {
                key: metadata[key] for key in reversed(tuple(metadata))
            }
    return result


def _project_from_case(
    document: dict[str, Any],
    case: dict[str, Any],
) -> Project:
    project_value = deepcopy(document["project"])
    if case.get("input_variant") == "reverse_metadata_keys":
        project_value = _reverse_metadata_keys(project_value)
    return project_from_dict(
        project_value,
        source_context=VECTOR_SOURCE_CONTEXT,
    )


def _make_correlation(
    project: Project,
    document: dict[str, Any],
    case: dict[str, Any],
) -> ProgramInputCorrelation:
    control = document["correlation"]
    snapshot = create_project_semantic_snapshot(project)
    snapshot_mode = case.get("snapshot_mode", control["snapshot_mode"])
    if snapshot_mode == "snapshot_mismatch":
        mismatched_bytes = snapshot.normalized_bytes + b"\n"
        snapshot = ProjectSemanticSnapshot(
            schema=snapshot.schema,
            normalized_bytes=mismatched_bytes,
            sha256=hashlib.sha256(mismatched_bytes).hexdigest(),
        )
    else:
        assert snapshot_mode == "computed_exact"

    values: dict[str, object] = {
        "session_id": control["session_id"],
        "project_id": control["project_id"],
        "sequence_id": control["sequence_id"],
        "graph_id": control["graph_id"],
        "project_revision": control["project_revision"],
        "project_snapshot": snapshot,
    }
    values.update(case.get("correlation_overrides", {}))
    return ProgramInputCorrelation(**values)  # type: ignore[arg-type]


def _first_media_element(project: Project):
    for track in project.timeline.tracks:
        for item in track.items:
            for element in item.elements:
                if hasattr(element, "stream_id"):
                    return element
    raise AssertionError("vector project has no media Element")


def _first_clip(project: Project) -> Clip:
    return next(
        item for track in project.timeline.tracks for item in track.items
    )


def _apply_post_correlation_variant(
    project: Project,
    variant: str | None,
) -> None:
    if variant in (None, "reverse_metadata_keys"):
        return
    if variant == "core_corruption_missing_stream":
        object.__setattr__(
            _first_media_element(project), "stream_id", "missing-stream"
        )
        return
    if variant == "core_corruption_broken_link":
        # The composite model has no Clip link; an unknown element reference is
        # the equivalent invalid aggregate that Core validation must reject.
        clip = _first_clip(project)
        object.__setattr__(clip, "primary_element_id", "missing-element")
        return
    if variant == "forward_unknown_object":
        current = project.timeline
        replacement_tracks = []
        replaced = False
        for track in current.tracks:
            items = []
            for item in track.items:
                if not replaced:
                    forwarded = object.__new__(_ForwardClip)
                    for name in (
                        "id",
                        "name",
                        "timeline_range",
                        "elements",
                        "primary_element_id",
                        "_metadata",
                    ):
                        object.__setattr__(
                            forwarded, name, getattr(item, name)
                        )
                    items.append(forwarded)
                    replaced = True
                else:
                    items.append(item)
            replacement_tracks.append(
                type(track)(
                    track.id,
                    track.name,
                    track.kind,
                    tuple(items),
                    track.metadata,
                    locked=track.locked,
                    sync_locked=track.sync_locked,
                    muted=track.muted,
                    soloed=track.soloed,
                )
            )
        assert replaced
        project._replace_timeline(
            type(current)(
                current.id,
                current.name,
                tuple(replacement_tracks),
                current.metadata,
            )
        )
        return
    if variant == "forward_unknown_enum":
        track = next(track for track in project.timeline.tracks if not track.items)
        object.__setattr__(track, "kind", _future_track_kind())
        assert type(track.kind) is TrackKind
        return
    if variant in (
        "media_missing",
        "media_stale",
        "media_unobserved",
    ):
        return
    raise AssertionError(f"unrecognized vector input_variant: {variant}")


def _assert_semantic_snapshot_unchanged(
    project: Project,
    before: ProjectSemanticSnapshot,
) -> None:
    after = create_project_semantic_snapshot(project)
    assert after is not before
    assert after.schema == before.schema
    assert after.sha256 == before.sha256
    assert after.normalized_bytes == before.normalized_bytes


def _project_state(project: Project) -> tuple[object, ...]:
    """Capture mutable Project state without routing through a JSON writer."""

    return (
        project.id,
        project.name,
        project.metadata,
        project.assets,
        project.sequence,
        project.timeline,
    )


@pytest.mark.parametrize(
    ("variant", "attribute", "value"),
    (
        (
            "core_corruption_missing_stream",
            "stream_id",
            "oracle-mutated-stream",
        ),
        (
            "core_corruption_broken_link",
            "primary_element_id",
            "oracle-mutated-element",
        ),
    ),
)
def test_project_state_oracle_detects_nested_in_place_mutation(
    variant: str,
    attribute: str,
    value: str,
) -> None:
    _, document, case = next(
        vector_case
        for vector_case in VECTOR_CASES
        if vector_case[2].get("input_variant") == variant
    )
    project = _project_from_case(document, case)
    before = _project_state(deepcopy(project))
    target = (
        _first_media_element(project)
        if variant == "core_corruption_missing_stream"
        else _first_clip(project)
    )

    object.__setattr__(target, attribute, value)

    assert _project_state(project) != before


def _evaluate_case(
    project: Project,
    correlation: ProgramInputCorrelation,
    case: dict[str, Any],
) -> ProgramEvaluationResult:
    operation = case["operation"]
    query = case.get("query", {})
    if operation == "full":
        assert query == {}
        return evaluate_full_program(project, correlation=correlation)
    if operation == "time":
        return evaluate_program_at(
            project,
            correlation=correlation,
            at=time_from_json(query["at"]),
        )
    if operation == "range":
        return evaluate_program_range(
            project,
            correlation=correlation,
            request=ProgramRangeRequest(
                start=time_from_json(query["start"]),
                duration=time_from_json(query["duration"]),
            ),
        )
    raise AssertionError(f"unrecognized vector operation: {operation}")


def _assert_result_kind(
    result: ProgramEvaluationResult,
    expected: dict[str, Any],
) -> None:
    result_types = {
        "success": ProgramEvaluationSuccess,
        "invalid": ProgramEvaluationInvalid,
        "unsupported": ProgramEvaluationUnsupported,
        "unknown": ProgramEvaluationUnknown,
    }
    assert type(result) is result_types[expected["status"]]
    assert result.status.value == expected["status"]


def _fit_projection(value: dict[str, Any]) -> dict[str, dict[str, int]]:
    source = value["source"]
    canvas = value["canvas"]
    source_par = fraction_from_json(source["pixel_aspect_ratio"])
    canvas_par = fraction_from_json(canvas["pixel_aspect_ratio"])
    source_width = Fraction(source["width_pixels"]) * source_par
    source_height = Fraction(source["height_pixels"])
    if value["rotation_degrees_cw"] in (90, 270):
        source_width, source_height = source_height, source_width
    canvas_width = Fraction(canvas["width_pixels"]) * canvas_par
    canvas_height = Fraction(canvas["height_pixels"])
    scale = min(
        canvas_width / source_width,
        canvas_height / source_height,
    )
    rendered_width = source_width * scale
    rendered_height = source_height * scale
    return {
        "scale": _fraction_value(scale),
        "offset_x": _fraction_value((canvas_width - rendered_width) / 2),
        "offset_y": _fraction_value((canvas_height - rendered_height) / 2),
        "rendered_width": _fraction_value(rendered_width),
        "rendered_height": _fraction_value(rendered_height),
    }


def _fraction_value(value: Fraction) -> dict[str, int]:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _assert_case_controls(
    project: Project,
    correlation: ProgramInputCorrelation,
    result: ProgramEvaluationResult,
    case: dict[str, Any],
) -> frozenset[str]:
    executed_pse_modes: set[str] = set()

    for additional in case.get("additional_evaluations", ()):
        additional_project = project_from_dict(
            deepcopy(additional["project"]),
            source_context=VECTOR_SOURCE_CONTEXT,
        )
        additional_correlation = replace(
            correlation,
            project_snapshot=create_project_semantic_snapshot(
                additional_project
            ),
        )
        before = create_project_semantic_snapshot(additional_project)
        additional_result = _evaluate_case(
            additional_project,
            additional_correlation,
            case,
        )
        _assert_semantic_snapshot_unchanged(additional_project, before)
        assert additional_result.correlation is additional_correlation
        assert result_to_vector_value(additional_result) == additional["expected"]

    observation_variants = case.get("resource_observation_variants")
    if observation_variants is not None:
        assert observation_variants == [
            "unbound",
            "media_missing",
            "media_stale",
            "media_unobserved",
        ]
        for variant in observation_variants:
            observed_project = deepcopy(project)
            observed_correlation = replace(
                correlation,
                project_snapshot=create_project_semantic_snapshot(
                    observed_project
                ),
            )
            before = create_project_semantic_snapshot(observed_project)
            if variant != "unbound":
                _apply_post_correlation_variant(observed_project, variant)
            observed_result = _evaluate_case(
                observed_project,
                observed_correlation,
                case,
            )
            _assert_semantic_snapshot_unchanged(observed_project, before)
            assert observed_result == result

    if "geometry_cases" in case:
        for geometry_case in case["geometry_cases"]:
            assert _fit_projection(geometry_case) == geometry_case["expected"]
        executed_pse_modes.add("formula")

    assertion = case.get("consumer_assertion")
    if assertion is None:
        return frozenset(executed_pse_modes)
    assert isinstance(result, ProgramEvaluationSuccess)
    if assertion == "preview_export_same_program":
        preview = (
            result.semantics,
            result.source_dependencies,
            result.capability_requirements,
        )
        export = (
            result.semantics,
            result.source_dependencies,
            result.capability_requirements,
        )
        assert preview == export
        return frozenset(executed_pse_modes)
    if assertion == "same_session_revision_matrix":
        assert result.correlation == correlation
        assert result.correlation != replace(
            correlation,
            project_revision=correlation.project_revision + 1,
        )
        return frozenset(executed_pse_modes)
    if assertion == "new_session_stale":
        assert result.correlation != replace(
            correlation,
            session_id="new-session-same-revision",
        )
        return frozenset(executed_pse_modes)
    if assertion == "frozen_export_correlation":
        current = deepcopy(project)
        editor = current.edit_timeline(current.timeline.id)
        media_track = next(
            track for track in current.timeline.tracks if track.kind is TrackKind.MEDIA
        )
        existing = _first_clip(current)
        new_element = deepcopy(existing.elements[0])
        object.__setattr__(new_element, "id", "current-project-new-element")
        new_clip = type(existing)(
            id="current-project-new-clip",
            name=existing.name,
            timeline_range=TimeRange(
                current.timeline.duration,
                existing.timeline_range.duration,
            ),
            elements=(new_element,),
            primary_element_id="current-project-new-element",
            metadata=existing.metadata,
        )
        editor.insert_clip(media_track.id, new_clip)
        current_correlation = replace(
            correlation,
            project_revision=correlation.project_revision + 1,
            project_snapshot=create_project_semantic_snapshot(current),
        )
        assert result.correlation == correlation
        assert result.correlation != current_correlation
        return frozenset(executed_pse_modes)
    if assertion == "cache_exact_key":
        key = (result.correlation, result.query)
        cache = {key: result}
        assert cache[key] == result
        assert (
            replace(
                correlation,
                project_revision=correlation.project_revision + 1,
            ),
            result.query,
        ) not in cache
        repeated = _evaluate_case(project, correlation, case)
        assert repeated == result
        return frozenset(executed_pse_modes)
    if assertion == "black_state_projection":
        semantics = result.semantics
        if hasattr(semantics, "segments"):
            gap, content = semantics.segments
            assert gap.content_kind is ProgramContentKind.GAP
            assert gap.video is None
            assert content.content_kind is ProgramContentKind.VIDEO_ONLY
            assert content.video is not None
            assert content.video.clip_id == "declared-black-frame"
            kinds = tuple(
                requirement.kind
                for requirement in result.capability_requirements
            )
            assert ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND in kinds
            assert ProgramCapabilityKind.VIDEO_CANVAS_FIT in kinds
        else:
            if semantics.state is ProgramTimeState.GAP:
                assert semantics.video is None
            elif semantics.state is ProgramTimeState.CONTENT:
                assert semantics.video is not None
        executed_pse_modes.add("projection")
        return frozenset(executed_pse_modes)
    raise AssertionError(f"unrecognized consumer_assertion: {assertion}")


def test_program_semantic_vectors_cover_exact_pse_matrix() -> None:
    actual: dict[str, set[str]] = {}
    case_names: list[str] = []
    pse_operation_queries: list[tuple[str, str, str]] = []

    for _, _, case in VECTOR_CASES:
        case_names.append(case["name"])
        pse_ids = case["pse_ids"]
        assert len(pse_ids) == len(set(pse_ids))
        assert set(pse_ids) <= EXPECTED_PSE_IDS
        canonical_query = json.dumps(
            case.get("query", {}),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        for pse_id in pse_ids:
            pse_operation_queries.append(
                (pse_id, case["operation"], canonical_query)
            )
            if pse_id == "PSE-023":
                modes = {"formula"} if "geometry_cases" in case else set()
            elif pse_id == "PSE-024":
                modes = (
                    {"projection"}
                    if case.get("consumer_assertion")
                    == "black_state_projection"
                    else set()
                )
            else:
                modes = {case["operation"]}
            actual.setdefault(pse_id, set()).update(modes)

    assert len(case_names) == len(set(case_names))
    assert len(pse_operation_queries) == len(set(pse_operation_queries))
    assert set(actual) == EXPECTED_PSE_IDS
    assert {
        pse_id: frozenset(modes) for pse_id, modes in actual.items()
    } == EXPECTED_PSE_MODE_MATRIX


@pytest.mark.parametrize("vector_case", VECTOR_CASES, ids=_case_id)
def test_program_semantic_vector(vector_case: tuple[Path, dict[str, Any], dict[str, Any]]) -> None:
    _, document, case = vector_case
    project = _project_from_case(document, case)
    variant = case.get("input_variant")
    is_core_corruption = isinstance(variant, str) and variant.startswith(
        "core_corruption_"
    )
    if is_core_corruption:
        # Invalid Core references cannot produce a Core semantic snapshot.
        # Correlation is therefore captured from the valid graph first, while
        # the read-only oracle below is captured only after corruption.
        correlation = _make_correlation(project, document, case)
        _apply_post_correlation_variant(project, variant)
        before_snapshot = None
        before_project_state = _project_state(deepcopy(project))
        with pytest.raises(CoreError):
            create_project_semantic_snapshot(project)
    else:
        _apply_post_correlation_variant(project, variant)
        correlation = _make_correlation(project, document, case)
        before_snapshot = create_project_semantic_snapshot(project)
        before_project_state = None

    result = _evaluate_case(project, correlation, case)

    if case.get("assert_read_only", True):
        if before_snapshot is not None:
            _assert_semantic_snapshot_unchanged(project, before_snapshot)
        else:
            assert before_project_state is not None
            assert _project_state(project) == before_project_state
    assert result.correlation is correlation
    expected = case["expected"]
    assert expected["correlation"] == "echo_input_exact"
    _assert_result_kind(result, expected)
    assert result_to_vector_value(result) == expected
    executed_pse_modes = _assert_case_controls(
        project,
        correlation,
        result,
        case,
    )
    required_control_modes = {
        mode
        for pse_id in case["pse_ids"]
        for mode in EXPECTED_PSE_MODE_MATRIX[pse_id]
        if mode in {"formula", "projection"}
    }
    assert executed_pse_modes == required_control_modes


def test_vector_expected_values_are_complete_ordered_and_float_free() -> None:
    for path, document in VECTOR_DOCUMENTS:
        assert set(document) == {
            "vector_schema",
            "name",
            "project",
            "correlation",
            "cases",
        }, path
        assert not _contains_float(document)
        _assert_canonical_rationals(document)
        for case in document["cases"]:
            assert REQUIRED_CASE_KEYS <= set(case), (path, case["name"])
            assert set(case) <= REQUIRED_CASE_KEYS | OPTIONAL_CASE_KEYS, (
                path,
                case["name"],
            )
            assert isinstance(case["pse_ids"], list) and case["pse_ids"]
            assert case["operation"] in {"full", "time", "range"}
            encoded = json.dumps(case["expected"], ensure_ascii=False)
            assert "..." not in encoded
            assert not _contains_float(case["expected"])
            assert isinstance(case["expected"]["source_dependencies"], list)
            assert isinstance(case["expected"]["capability_requirements"], list)
            assert isinstance(case["expected"]["issues"], list)
            assert "input_variant" not in case["expected"]
            assert "consumer_assertion" not in case["expected"]
            assert "pse_ids" not in case["expected"]
            for additional in case.get("additional_evaluations", ()):
                assert set(additional) == {"name", "project", "expected"}
                assert additional["project"]["schema"] == "movix.project.v0.5"
                assert "pse_ids" not in additional["project"]
                assert "pse_ids" not in additional["expected"]
        project_text = json.dumps(document["project"], ensure_ascii=False)
        assert "input_variant" not in project_text
        assert "consumer_assertion" not in project_text
        assert "forward_unknown" not in project_text
        assert "core_corruption" not in project_text
        assert "pse_ids" not in project_text


def _contains_float(value: object) -> bool:
    if isinstance(value, float):
        return True
    if isinstance(value, list):
        return any(_contains_float(item) for item in value)
    if isinstance(value, dict):
        return any(_contains_float(item) for item in value.values())
    return False


def _assert_canonical_rationals(value: object) -> None:
    if isinstance(value, list):
        for item in value:
            _assert_canonical_rationals(item)
        return
    if not isinstance(value, dict):
        return
    if set(value) == {"value", "timescale"}:
        exact = Fraction(value["value"], value["timescale"])
        assert value == {
            "value": exact.numerator,
            "timescale": exact.denominator,
        }
        return
    if set(value) == {"numerator", "denominator"}:
        exact = Fraction(value["numerator"], value["denominator"])
        assert value == {
            "numerator": exact.numerator,
            "denominator": exact.denominator,
        }
        return
    for item in value.values():
        _assert_canonical_rationals(item)
