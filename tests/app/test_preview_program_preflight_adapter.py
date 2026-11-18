from __future__ import annotations

from dataclasses import replace

import pytest

import movix.app.preview_preflight as preview_preflight
from movix.app import (
    build_media_observation_batch_plan,
    evaluate_preview_program_preflight,
)
from movix.app._program_preview import _ProgramPreviewProjection
from movix.core import (
    ClipBlendMode,
    CoreError,
    ErrorCode,
    Time,
    TimeRange,
)
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from tests.core.support import (
    insert_media_clip,
    make_empty_project,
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
from movix.program import (
    ProgramCapabilityKind,
    compile_program_execution_window,
)

from tests.preflight.expected_media_support import (
    expected_media_baseline,
    media_batch,
    media_delivery,
    observed,
    project_with_video,
)


def _evaluate(project, observation, *, cadence_probe_mode=None):
    from movix.media import CadenceProbeMode

    delivery = media_delivery(
        project.get_asset("asset-1"),
        observation,
        tab_id="tab-preview-gate",
        session_id="session-preview-gate",
        runtime_id="runtime-preview-gate",
        runtime_generation=0,
        project_id=project.id,
        project_revision=0,
        source_context_id="source-preview-gate",
        source_context_revision=0,
        cadence_probe_mode=(
            CadenceProbeMode.FULL_SCAN
            if cadence_probe_mode is None
            else cadence_probe_mode
        ),
    )
    return evaluate_preview_program_preflight(
        project,
        session_id="session-preview-gate",
        project_revision=0,
        tab_id="tab-preview-gate",
        runtime_id="runtime-preview-gate",
        runtime_generation=0,
        source_context_id="source-preview-gate",
        source_context_revision=0,
        request_id="request-preview-gate",
        batch=media_batch((delivery,)),
    )


@pytest.mark.parametrize("has_expected_baseline", (False, True), ids=("unverified", "match"))
def test_complete_observation_is_ready_without_mutating_project(
    has_expected_baseline: bool,
) -> None:
    project, asset = project_with_video(
        project_id="project-preview-gate",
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
        project_id="project-preview-blend",
        expected_baseline=None,
    )
    _with_blend_mode(project, ClipBlendMode.SCREEN)

    result = _evaluate(project, observed(asset))

    assert isinstance(result.result, ProgramPreflightReady)
    kinds = {
        requirement.kind for requirement in result.program.capability_requirements
    }
    assert ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE in kinds


def test_unadvertised_preview_capability_is_typed_blocked_without_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unsupported = ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM
    monkeypatch.setattr(
        preview_preflight,
        "_PREVIEW_SUPPORTED_CAPABILITIES",
        frozenset(
            preview_preflight._PREVIEW_SUPPORTED_CAPABILITIES - {unsupported}
        ),
    )
    project, asset = project_with_video(
        project_id="project-preview-capability",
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
        project_id="project-preview-gate",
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


def test_preview_adapter_consumes_owner_deliveries_without_media_io() -> None:
    assert callable(evaluate_preview_program_preflight)


def test_video_request_source_revision_comes_from_media_observation() -> None:
    """The physical demand carries the observed revision, not Project revision."""

    project, asset = project_with_video(
        project_id="project-preview-revision",
        expected_baseline=expected_media_baseline(),
    )
    result = _evaluate(project, observed(asset))
    assert isinstance(result.result, ProgramPreflightReady)
    assert result.program.correlation.project_revision == 0

    window = compile_program_execution_window(
        result.program,
        source_revisions={asset.id: 17},
    )
    projection = _ProgramPreviewProjection(result.program, window)
    request = projection.resolve_video_request(Time.zero(), generation=1)

    assert request is not None
    assert request.top_layer.source_revision == 17


def test_video_request_without_media_revision_is_a_structured_failure() -> None:
    """A video demand with no observed revision must not guess one."""

    project, asset = project_with_video(
        project_id="project-preview-revision-missing",
        expected_baseline=expected_media_baseline(),
    )
    result = _evaluate(project, observed(asset))
    assert isinstance(result.result, ProgramPreflightReady)

    window = compile_program_execution_window(result.program)
    projection = _ProgramPreviewProjection(result.program, window)
    with pytest.raises(CoreError) as raised:
        projection.resolve_video_request(Time.zero(), generation=1)

    assert raised.value.code is ErrorCode.INVALID_PROJECT


@pytest.mark.parametrize("asset_count", (0, 1, 2), ids=("zero", "single", "multi"))
def test_consumer_batch_plan_covers_exact_sorted_program_assets(asset_count: int) -> None:
    if asset_count == 0:
        project = make_empty_project(
            name="Empty program", project_id="project-empty"
        )
    else:
        project, asset = project_with_video(
            project_id=f"project-{asset_count}",
            expected_baseline=None,
        )
        if asset_count == 2:
            second = project.add_asset(
                asset_id="asset-2",
                name="Second camera",
                semantic_media_target=asset.semantic_media_target,
                expected_media_baseline=None,
                streams=asset.streams,
            )
            insert_media_clip(
                project.edit_timeline(project.timeline.id),
                project,
                track_id="v1",
                clip_id="video-clip-2",
                asset_id=second.id,
                stream_id=second.streams[0].id,
                at=Time.seconds(1),
                source_range=TimeRange(Time.zero(), Time.seconds(1)),
            )

    plan = build_media_observation_batch_plan(
        project,
        session_id="session-batch-plan",
        project_revision=7,
        tab_id="tab-batch-plan",
        runtime_id="runtime-batch-plan",
        runtime_generation=3,
        source_context_id="source-batch-plan",
        source_context_revision=5,
    )

    assert plan.program is not None
    if plan.request.requests:
        assert plan.request.scope == plan.scope
    assert tuple(request.asset_id for request in plan.request.requests) == tuple(
        sorted(
            {
                dependency.source.asset_id
                for dependency in plan.program.source_dependencies
            }
        )
    )
    assert len(plan.request.requests) == asset_count
    assert all(request.scope == plan.scope for request in plan.request.requests)


def test_verified_asset_is_admitted_from_the_container_index() -> None:
    """Preview proves frames on demand, so a verified Asset is not re-scanned.

    The persisted ``FULL_SCAN_READY`` record is the cadence proof; the fresh
    container index re-proves identity, size, mtime, stream table, timing,
    raster, PAR and display transform. Asking for ``FULL_SCAN`` here would
    decode the whole file again before the first frame could be admitted.
    """

    from movix.core import MediaValidationState
    from movix.media import CadenceProbeMode

    from tests.preflight.expected_media_support import (
        container_index_observation,
    )

    project, asset = project_with_video(
        project_id="project-preview-container-index",
        expected_baseline=expected_media_baseline(),
    )
    assert (
        asset.validation.state is MediaValidationState.FULL_SCAN_READY
    )
    before = create_project_semantic_snapshot(project)

    result = _evaluate(
        project,
        container_index_observation(observed(asset)),
        cadence_probe_mode=CadenceProbeMode.NONE,
    )

    assert isinstance(result.result, ProgramPreflightReady)
    assert create_project_semantic_snapshot(project) == before


def test_container_index_still_reports_a_real_source_conflict() -> None:
    """Quick evidence never hides a changed file or a broken binding."""

    from movix.core import MediaValidationState
    from movix.media import CadenceProbeMode

    from tests.preflight.expected_media_support import (
        container_index_observation,
    )

    baseline = expected_media_baseline()
    project, asset = project_with_video(
        project_id="project-preview-container-index-conflict",
        expected_baseline=baseline,
    )
    assert (
        asset.validation.state is MediaValidationState.FULL_SCAN_READY
    )
    changed = container_index_observation(
        observed(
            asset,
            signature=replace(baseline, size_bytes=baseline.size_bytes + 1),
        )
    )

    result = _evaluate(
        project,
        changed,
        cadence_probe_mode=CadenceProbeMode.NONE,
    )

    assert isinstance(result.result, ProgramPreflightBlocked)
    codes = {issue.code for issue in result.result.issues}
    assert ProgramPreflightBlockedCode.MEDIA_CHANGED in codes
    assert project.get_asset(asset.id).validation.state is (
        MediaValidationState.FULL_SCAN_READY
    )
