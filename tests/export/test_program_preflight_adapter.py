from __future__ import annotations

from dataclasses import replace

import pytest

import movix.export.preflight as export_preflight
from movix.core import ClipBlendMode
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.core import (
    ColorInterpretationOrigin,
    ColorMetadataField,
    VideoColorInterpretation,
)
from movix.media import (
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    ColorFieldState,
    MediaObservationOutcome,
    MediaObservationReason,
    ObservedVideoStreamColor,
    VideoColorFacts,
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


def _missing_facts() -> VideoColorFacts:
    return VideoColorFacts(
        primaries=None,
        transfer=None,
        matrix=None,
        range=None,
        primaries_state=ColorFieldState.UNSPECIFIED,
        transfer_state=ColorFieldState.UNSPECIFIED,
        matrix_state=ColorFieldState.UNSPECIFIED,
        range_state=ColorFieldState.UNSPECIFIED,
        bit_depth=8,
        pixel_format="yuv420p",
        raw_primaries=2,
        raw_transfer=2,
        raw_matrix=2,
        raw_range=0,
        media_size_bytes=10,
        media_modified_time_ns=20,
    )


def _with_facts(observation, facts):
    return replace(
        observation,
        video_color=(ObservedVideoStreamColor(0, 11, facts),),
    )


def _confirmed(asset) -> VideoColorInterpretation:
    return VideoColorInterpretation(
        asset.id,
        "video-1",
        origin=ColorInterpretationOrigin.CONFIRMED,
        confirmed_fields=(
            ColorMetadataField.PRIMARIES,
            ColorMetadataField.TRANSFER,
            ColorMetadataField.MATRIX,
            ColorMetadataField.RANGE,
        ),
        source_size_bytes=10,
        source_modified_time_ns=20,
    )


def _derived(asset) -> VideoColorInterpretation:
    return VideoColorInterpretation(
        asset.id,
        "video-1",
        origin=ColorInterpretationOrigin.DERIVED,
        source_size_bytes=10,
        source_modified_time_ns=20,
    )


def _partial(asset) -> VideoColorInterpretation:
    return VideoColorInterpretation(
        asset.id,
        "video-1",
        origin=ColorInterpretationOrigin.CONFIRMED,
        confirmed_fields=(ColorMetadataField.PRIMARIES,),
        source_size_bytes=10,
        source_modified_time_ns=20,
    )


def test_derived_and_partial_interpretations_cannot_authorize_export() -> None:
    project, asset = project_with_video(
        project_id="project-export-color-coverage",
        expected_baseline=expected_media_baseline(),
    )
    missing = _with_facts(observed(asset), _missing_facts())
    for interpretation in (_derived(asset), _partial(asset)):
        project.set_color_interpretation(interpretation)
        blocked = _evaluate(project, missing)
        assert isinstance(blocked.result, ProgramPreflightBlocked)
        assert blocked.result.issues[0].code is (
            ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED
        )

    project.set_color_interpretation(_confirmed(asset))
    ready = _evaluate(project, missing)
    assert isinstance(ready.result, ProgramPreflightReady)


def test_missing_color_blocks_export_until_confirmation() -> None:
    project, asset = project_with_video(
        project_id="project-export-color",
        expected_baseline=expected_media_baseline(),
    )
    missing = _with_facts(observed(asset), _missing_facts())

    blocked = _evaluate(project, missing)
    assert isinstance(blocked.result, ProgramPreflightBlocked)
    assert blocked.result.issues[0].code is (
        ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED
    )

    project.set_color_interpretation(_confirmed(asset))
    ready = _evaluate(project, missing)
    assert isinstance(ready.result, ProgramPreflightReady)


def test_confirmation_cannot_override_conflict_or_unsupported_export() -> None:
    project, asset = project_with_video(
        project_id="project-export-color-invalid",
        expected_baseline=expected_media_baseline(),
    )
    project.set_color_interpretation(_confirmed(asset))
    base = _with_facts(observed(asset), _missing_facts())

    conflict_facts = replace(
        _missing_facts(),
        primaries_state=ColorFieldState.CONFLICTING,
    )
    conflict = _evaluate(project, replace(
        base, video_color=(ObservedVideoStreamColor(0, 11, conflict_facts),)
    ))
    assert isinstance(conflict.result, ProgramPreflightBlocked)
    assert conflict.result.issues[0].code is ProgramPreflightBlockedCode.COLOR_CONFLICT

    unsupported_facts = replace(
        _missing_facts(),
        primaries="bt2020",
        primaries_state=ColorFieldState.TARGET,
        raw_primaries=9,
    )
    unsupported = _evaluate(project, replace(
        base, video_color=(ObservedVideoStreamColor(0, 11, unsupported_facts),)
    ))
    assert isinstance(unsupported.result, ProgramPreflightBlocked)
    assert unsupported.result.issues[0].code is (
        ProgramPreflightBlockedCode.COLOR_UNSUPPORTED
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
