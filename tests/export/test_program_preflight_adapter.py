from __future__ import annotations

from dataclasses import replace

import pytest

import movix.export.preflight as export_preflight
from movix.core import ClipBlendMode
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.media import (
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    MediaObservationOutcome,
    MediaObservationReason,
)
from movix.preflight import (
    ProgramPreflightBlocked,
    ProgramPreflightBlockedCode,
    ProgramPreflightReady,
)
from movix.program import ProgramCapabilityKind

from tests.preflight.expected_media_support import (
    expected_media_baseline,
    media_batch,
    media_delivery,
    observed,
    project_with_video,
)


def _evaluate(project, observation):
    delivery = media_delivery(
        project.get_asset("asset-1"),
        observation,
        tab_id="tab-export-gate",
        session_id="session-export-gate",
        runtime_id="runtime-export-gate",
        runtime_generation=0,
        project_id=project.id,
        project_revision=0,
        source_context_id="source-export-gate",
        source_context_revision=0,
    )
    return export_preflight.evaluate_export_program_preflight(
        project,
        session_id="session-export-gate",
        project_revision=0,
        tab_id="tab-export-gate",
        runtime_id="runtime-export-gate",
        runtime_generation=0,
        source_context_id="source-export-gate",
        source_context_revision=0,
        request_id="request-export-gate",
        batch=media_batch((delivery,)),
    )


@pytest.mark.parametrize("has_expected_baseline", (False, True), ids=("unverified", "match"))
def test_complete_observation_is_ready_without_mutating_project(
    has_expected_baseline: bool,
) -> None:
    project, asset = project_with_video(
        project_id="project-export-gate",
        expected_baseline=(
            expected_media_baseline() if has_expected_baseline else None
        ),
    )
    before = create_project_semantic_snapshot(project)

    result = _evaluate(project, observed(asset))

    assert isinstance(result.result, ProgramPreflightReady)
    assert result.program is result.result.program
    assert result.program.correlation.project_id == project.id
    assert create_project_semantic_snapshot(project) == before


def _with_blend_mode(project, mode: ClipBlendMode) -> None:
    from movix.core._clip import Clip

    clip = project.timeline.get_clip("video-clip-1")
    track = project.timeline.find_track_for_clip(clip.id)
    updated = Clip(
        clip.id,
        clip.name,
        clip.timeline_range,
        clip.elements,
        primary_element_id=clip.primary_element_id,
        metadata=clip.metadata,
        compositing=replace(clip.compositing, blend_mode=mode),
        effects=clip.effects,
    )
    project.edit_timeline(project.timeline.id)._replace_item(track, updated)


def test_single_non_normal_layer_requires_and_accepts_layer_composite() -> None:
    project, asset = project_with_video(
        project_id="project-export-blend",
        expected_baseline=None,
    )
    _with_blend_mode(project, ClipBlendMode.MULTIPLY)

    result = _evaluate(project, observed(asset))

    assert isinstance(result.result, ProgramPreflightReady)
    kinds = {
        requirement.kind for requirement in result.program.capability_requirements
    }
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE in kinds


def test_single_layer_emits_clip_transform_not_layer_composite() -> None:
    project, asset = project_with_video(
        project_id="project-export-capability",
        expected_baseline=None,
    )

    result = _evaluate(project, observed(asset))

    assert isinstance(result.result, ProgramPreflightReady)
    kinds = {requirement.kind for requirement in result.program.capability_requirements}
    assert ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM in kinds
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE not in kinds
    assert not hasattr(ProgramCapabilityKind, "VIDEO_CANVAS_FIT")


def test_export_advertises_both_compositor_capabilities() -> None:
    assert {
        ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM,
        ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE,
    } <= export_preflight._EXPORT_SUPPORTED_CAPABILITIES


def test_unadvertised_export_capability_is_typed_blocked_without_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unsupported = ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM
    monkeypatch.setattr(
        export_preflight,
        "_EXPORT_SUPPORTED_CAPABILITIES",
        frozenset(
            export_preflight._EXPORT_SUPPORTED_CAPABILITIES - {unsupported}
        ),
    )
    project, asset = project_with_video(
        project_id="project-export-capability",
        expected_baseline=None,
    )

    result = _evaluate(project, observed(asset))

    assert isinstance(result.result, ProgramPreflightBlocked)
    assert result.program is None
    assert any(
        issue.code is ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED
        and issue.requirement.kind is unsupported
        for issue in result.result.issues
    )


@pytest.mark.parametrize(
    ("state", "code"),
    (
        ("changed", ProgramPreflightBlockedCode.MEDIA_CHANGED),
        ("missing", ProgramPreflightBlockedCode.MEDIA_MISSING),
        ("unsupported", ProgramPreflightBlockedCode.MEDIA_OBSERVATION_UNKNOWN),
    ),
)
def test_non_consumable_media_state_is_typed_blocked_without_mutating_project(
    state: str,
    code: ProgramPreflightBlockedCode,
) -> None:
    baseline = expected_media_baseline()
    project, asset = project_with_video(
        project_id="project-export-gate",
        expected_baseline=baseline,
    )
    observation = observed(asset)
    if state == "changed":
        observation = observed(
            asset,
            signature=replace(baseline, size_bytes=baseline.size_bytes + 1),
        )
    elif state == "missing":
        observation = AssetUnavailableMedia(
            asset.id,
            observation.location,
            MediaObservationOutcome.MISSING,
            MediaObservationReason.MEDIA_FILE_MISSING,
        )
    else:
        assert state == "unsupported"
        observation = AssetUnresolvedMedia(
            asset.id,
            observation.location,
            MediaObservationOutcome.UNKNOWN,
            MediaObservationReason.MEDIA_DEPENDENCY_MISSING,
        )
    before = create_project_semantic_snapshot(project)

    result = _evaluate(project, observation)

    assert isinstance(result.result, ProgramPreflightBlocked)
    assert result.program is None
    assert code in {issue.code for issue in result.result.issues}
    assert create_project_semantic_snapshot(project) == before


def test_export_adapter_consumes_owner_deliveries_without_media_io() -> None:
    assert not hasattr(export_preflight, "observe_media_target")
