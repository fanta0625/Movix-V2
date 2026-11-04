from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

import pytest

import movix.preflight as preflight
from movix.core import (
    ContainerStreamBinding,
    ConformPolicy,
    ExpectedMediaBaseline,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    MediaValidationState,
    PhysicalStreamSignature,
    StreamKind,
    Time,
    VideoDisplayTransform,
    VideoFrameRateMode,
)
from movix.media import (
    AssetObservedMedia,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    ExpectedAssetMediaBaselineView,
    ExpectedMediaLocation,
    MediaBaselineChanged,
    MediaBaselineMatch,
    MediaBaselineMismatchCode,
    MediaBaselineUnverified,
    MediaComparisonPurpose,
    MediaLocationObservation,
    MediaObservationWorkKey,
    CadenceProbeMode,
    MediaObservationOutcome,
    MediaObservationReason,
    MediaUriKind,
    ObservedVideoStreamColor,
)
from tests.media.support import color_facts
from movix.program import (
    ProgramCapabilityKind,
    ProgramCapabilityRequirement,
    ProgramEvaluationSuccess,
    ProgramMediaRevisionConstraint,
    ProgramResourceFact,
    ProgramSourceDependency,
    ProgramSourceKey,
    evaluate_full_program,
)

from tests.program._evaluation_support import make_correlation, make_project


def _program(*, binding: ContainerStreamBinding | None = None):
    project = make_project()
    empty = evaluate_full_program(
        project,
        correlation=make_correlation(project, project_revision=0),
    )
    source = ProgramSourceKey("asset-1", "video-1", StreamKind.VIDEO)
    dependency = ProgramSourceDependency(
        source,
        LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/program/media/asset-1.mov",
        ),
        binding,
        Time.zero(),
        Time.seconds(30),
        VideoFrameRateMode.CONSTANT,
        FrameRate(25),
        None,
        VideoDisplayTransform(),
        ProgramMediaRevisionConstraint.MATCH_EXPECTED_MEDIA_BASELINE,
        (
            ProgramResourceFact.MEDIA_BYTES,
            ProgramResourceFact.EXACT_STREAM_BINDING,
            ProgramResourceFact.STABLE_MEDIA_REVISION,
            ProgramResourceFact.VIDEO_PRESENTATION_TIMING,
            ProgramResourceFact.VIDEO_CODED_RASTER,
            ProgramResourceFact.VIDEO_PIXEL_ASPECT_RATIO,
        ),
        None,
    )
    requirement = ProgramCapabilityRequirement(
        ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
        source=source,
    )
    return ProgramEvaluationSuccess(
        empty.correlation,
        empty.query,
        empty.semantics,
        (dependency,),
        (requirement,),
    )


def _correlation(program: ProgramEvaluationSuccess) -> preflight.ConsumerPreflightCorrelation:
    return preflight.ConsumerPreflightCorrelation(
        preflight.ConsumerKind.PREVIEW,
        "request-1",
        0,
        "tab-1",
        program.correlation.session_id,
        "runtime-1",
        0,
        0,
        program.correlation,
        program.query,
        "source-context-1",
        0,
        program.correlation.project_id,
        program.correlation.project_revision,
        "media-set-1",
        0,
        "capability-set-1",
        0,
        "policy-1",
        0,
    )


def _baseline() -> ExpectedMediaBaseline:
    stream = PhysicalStreamSignature(
        0,
        11,
        StreamKind.VIDEO,
        Fraction(1, 90_000),
        Time.zero(),
        Time.zero(),
        Time.seconds(30),
        VideoFrameRateMode.CONSTANT,
        FrameRate(25),
        VideoDisplayTransform(),
        1_920,
        1_080,
        Fraction(1, 1),
        None,
    )
    return ExpectedMediaBaseline(
        "lightweight_file_stream.v0.1",
        "inode:1",
        10,
        20,
        (stream,),
    )


def _asset(
    program: ProgramEvaluationSuccess,
    *,
    observation: object | None = None,
    comparison: object | None = None,
    stream_index: int | None = 0,
    asset_id: str = "asset-1",
    dependency_index: int = 0,
) -> preflight.ProgramAssetEvidence:
    baseline = _baseline()
    requested_uri = f"media/{asset_id}.mov"
    location_key = "location-1" if asset_id == "asset-1" else f"location-{asset_id}"
    location = MediaLocationObservation(
        requested_uri,
        MediaUriKind.PROJECT_RELATIVE,
        location_key,
    )
    if observation is None:
        observation = AssetObservedMedia(
            asset_id,
            location,
            baseline,
            (
                ObservedVideoStreamColor(
                    baseline.physical_streams[0].container_stream_index,
                    baseline.physical_streams[0].format_stream_id,
                    color_facts(
                        size_bytes=baseline.size_bytes,
                        modified_time_ns=baseline.modified_time_ns,
                    ),
                ),
            ),
        )
    if comparison is None and isinstance(observation, AssetObservedMedia):
        comparison = MediaBaselineMatch(asset_id, MediaComparisonPurpose.CONSUMPTION)
    expected = None
    if isinstance(comparison, (MediaBaselineMatch, MediaBaselineChanged)):
        expected = ExpectedAssetMediaBaselineView(
            asset_id,
            ExpectedMediaLocation(
                requested_uri,
                MediaUriKind.PROJECT_RELATIVE,
                location_key,
            ),
            baseline,
        )
    dependency = program.source_dependencies[dependency_index]
    if not isinstance(observation, AssetObservedMedia):
        stream_index = None
    return preflight.ProgramAssetEvidence(
        asset_id,
        expected,
        observation,  # type: ignore[arg-type]
        comparison,  # type: ignore[arg-type]
        (
            preflight.ProgramStreamEvidence(
                dependency,
                stream_index,
                (
                    preflight.MediaDecodeStatus.READY
                    if isinstance(observation, AssetObservedMedia)
                    else preflight.MediaDecodeStatus.UNKNOWN
                ),
            ),
        ),
        preflight.ProgramAssetObservationProvenance(
            MediaObservationWorkKey(
                LocalSemanticMediaTarget(
                    MediaPathFlavor.POSIX,
                    f"/project/{asset_id}.mov",
                ),
                location_key,
                CadenceProbeMode.FULL_SCAN,
            ),
            f"evidence-{asset_id}",
            f"work-set-{asset_id}",
            1,
        ),
        MediaValidationState.FULL_SCAN_READY,
    )


def _request(
    program: ProgramEvaluationSuccess,
    *,
    asset: preflight.ProgramAssetEvidence | None = None,
    capability_support: preflight.CapabilitySupport = preflight.CapabilitySupport.SUPPORTED,
    capability_reason: preflight.CapabilityUnknownReason | None = None,
):
    correlation = _correlation(program)
    media = preflight.ProgramMediaEvidenceSet(
        "media-set-1",
        0,
        program.correlation,
        "source-context-1",
        0,
        program.correlation.project_id,
        program.correlation.project_revision,
        () if asset is None else (asset,),
    )
    requirement = program.capability_requirements[0]
    capability = preflight.ProgramCapabilityEvidenceSet(
        "capability-set-1",
        0,
        preflight.ConsumerKind.PREVIEW,
        preflight.CapabilityEvidenceScope.REALTIME,
        program.correlation,
        "media-set-1",
        0,
        (
            preflight.ProgramCapabilityEvidence(
                requirement,
                preflight.CapabilityEvidenceScope.REALTIME,
                "executor-1",
                0,
                capability_support,
                capability_reason,
            ),
        ),
    )
    return preflight.ProgramConsumerPreflightRequest(
        correlation,
        program,
        media,
        capability,
    )


def _export_request(request: preflight.ProgramConsumerPreflightRequest):
    export_correlation = replace(
        request.correlation,
        consumer_kind=preflight.ConsumerKind.EXPORT,
    )
    export_capability = replace(
        request.capability_evidence,
        consumer_kind=preflight.ConsumerKind.EXPORT,
        scope=preflight.CapabilityEvidenceScope.OFFLINE,
        requirements=tuple(
            replace(
                evidence,
                scope=preflight.CapabilityEvidenceScope.OFFLINE,
            )
            for evidence in request.capability_evidence.requirements
        ),
    )
    return replace(
        request,
        correlation=export_correlation,
        capability_evidence=export_capability,
    )


def _with_capability_support(
    request: preflight.ProgramConsumerPreflightRequest,
    support: preflight.CapabilitySupport,
    reason: preflight.CapabilityUnknownReason | None = None,
) -> preflight.ProgramConsumerPreflightRequest:
    capability = replace(
        request.capability_evidence,
        requirements=tuple(
            replace(
                evidence,
                support=support,
                unknown_reason=reason,
            )
            for evidence in request.capability_evidence.requirements
        ),
    )
    return replace(request, capability_evidence=capability)


def _changed_observation(asset_id: str = "asset-1") -> AssetObservedMedia:
    baseline = _baseline()
    return AssetObservedMedia(
        asset_id,
        MediaLocationObservation(
            f"media/{asset_id}.mov",
            MediaUriKind.PROJECT_RELATIVE,
            "location-1" if asset_id == "asset-1" else f"location-{asset_id}",
        ),
        replace(baseline, size_bytes=baseline.size_bytes + 1),
    )


@pytest.mark.parametrize(
    ("observation", "comparison", "expected_code"),
    (
        (
            AssetUnavailableMedia(
                "asset-1",
                None,
                MediaObservationOutcome.MISSING,
                MediaObservationReason.MEDIA_FILE_MISSING,
            ),
            None,
            preflight.ProgramPreflightBlockedCode.MEDIA_MISSING,
        ),
        (
            AssetUnavailableMedia(
                "asset-1",
                None,
                MediaObservationOutcome.OFFLINE,
                MediaObservationReason.MEDIA_ACCESS_DENIED,
            ),
            None,
            preflight.ProgramPreflightBlockedCode.MEDIA_OFFLINE,
        ),
        (
            AssetObservedMedia(
                "asset-1",
                MediaLocationObservation(
                    "media/asset-1.mov",
                    MediaUriKind.PROJECT_RELATIVE,
                    "location-1",
                ),
                replace(_baseline(), size_bytes=11),
            ),
            MediaBaselineChanged(
                "asset-1",
                MediaComparisonPurpose.CONSUMPTION,
                (MediaBaselineMismatchCode.FILE_REVISION_CHANGED,),
            ),
            preflight.ProgramPreflightBlockedCode.MEDIA_CHANGED,
        ),
    ),
)
def test_media_observation_states_are_typed_blocked_results(
    observation: object,
    comparison: object,
    expected_code: preflight.ProgramPreflightBlockedCode,
) -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    result = preflight.evaluate_program_consumer_preflight(
        _request(
            program,
            asset=_asset(program, observation=observation, comparison=comparison),
        )
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.program is program
    assert result.issues[0].code is expected_code


@pytest.mark.parametrize(
    "comparison",
    (
        MediaBaselineUnverified(
            "asset-1",
            MediaComparisonPurpose.CONSUMPTION,
        ),
        MediaBaselineMatch(
            "asset-1",
            MediaComparisonPurpose.CONSUMPTION,
        ),
    ),
    ids=("unverified", "match"),
)
def test_complete_observed_unverified_and_match_are_ready(
    comparison: MediaBaselineUnverified | MediaBaselineMatch,
) -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    result = preflight.evaluate_program_consumer_preflight(
        _request(program, asset=_asset(program, comparison=comparison))
    )

    assert isinstance(result, preflight.ProgramPreflightReady)
    assert result.program is program


@pytest.mark.parametrize(
    ("outcome", "reason", "expected_code"),
    (
        (
            MediaObservationOutcome.UNKNOWN,
            MediaObservationReason.MEDIA_DEPENDENCY_MISSING,
            preflight.ProgramPreflightBlockedCode.MEDIA_OBSERVATION_UNKNOWN,
        ),
        (
            MediaObservationOutcome.FAILED,
            MediaObservationReason.CADENCE_EVIDENCE_INCOMPLETE,
            preflight.ProgramPreflightBlockedCode.MEDIA_OBSERVATION_FAILED,
        ),
    ),
)
def test_unsupported_or_incomplete_observation_is_typed_blocked(
    outcome: MediaObservationOutcome,
    reason: MediaObservationReason,
    expected_code: preflight.ProgramPreflightBlockedCode,
) -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    observation = AssetUnresolvedMedia("asset-1", None, outcome, reason)
    result = preflight.evaluate_program_consumer_preflight(
        _request(
            program,
            asset=_asset(program, observation=observation, comparison=None),
        )
    )

    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert result.issues[0].code is expected_code


@pytest.mark.parametrize(
    ("observation", "comparison"),
    (
        (
            AssetObservedMedia(
                "asset-1",
                MediaLocationObservation(
                    "media/asset-1.mov",
                    MediaUriKind.PROJECT_RELATIVE,
                    "location-asset-1",
                ),
                _baseline(),
            ),
            MediaBaselineChanged(
                "asset-1",
                MediaComparisonPurpose.CONSUMPTION,
                (MediaBaselineMismatchCode.FILE_REVISION_CHANGED,),
            ),
        ),
        (
            _changed_observation(),
            MediaBaselineMatch("asset-1", MediaComparisonPurpose.CONSUMPTION),
        ),
        (
            _changed_observation(),
            MediaBaselineChanged(
                "asset-1",
                MediaComparisonPurpose.CONSUMPTION,
                (MediaBaselineMismatchCode.CONTENT_IDENTITY_CHANGED,),
            ),
        ),
    ),
)
def test_false_media_comparison_is_contradictory_invalid(
    observation: AssetObservedMedia,
    comparison: object,
) -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    result = preflight.evaluate_program_consumer_preflight(
        _request(
            program,
            asset=_asset(program, observation=observation, comparison=comparison),
        )
    )
    assert isinstance(result, preflight.ProgramPreflightInvalid)
    assert result.program is program
    assert result.issues == (
        preflight.ProgramPreflightAssetSetIssue(
            preflight.ProgramPreflightInvalidCode.CONTRADICTORY_ASSET_EVIDENCE,
            "asset-1",
        ),
    )


def test_pse_029_media_states_keep_exact_program() -> None:
    cases = (
        (
            _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11)),
            lambda program: _asset(
                program,
                observation=AssetUnavailableMedia(
                    "asset-1",
                    None,
                    MediaObservationOutcome.MISSING,
                    MediaObservationReason.MEDIA_FILE_MISSING,
                ),
                comparison=None,
            ),
            preflight.ProgramPreflightBlockedCode.MEDIA_MISSING,
        ),
        (
            _program(binding=None),
            lambda program: _asset(program, stream_index=None),
            preflight.ProgramPreflightBlockedCode.BINDING_MISSING,
        ),
        (
            _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11)),
            lambda program: _asset(
                program,
                observation=_changed_observation(),
                comparison=MediaBaselineChanged(
                    "asset-1",
                    MediaComparisonPurpose.CONSUMPTION,
                    (MediaBaselineMismatchCode.FILE_REVISION_CHANGED,),
                ),
            ),
            preflight.ProgramPreflightBlockedCode.MEDIA_CHANGED,
        ),
    )
    for program, asset_factory, expected_code in cases:
        result = preflight.evaluate_program_consumer_preflight(
            _request(program, asset=asset_factory(program))
        )
        assert isinstance(result, preflight.ProgramPreflightBlocked)
        assert result.status is preflight.ConsumerPreflightStatus.BLOCKED
        assert result.program is program
        assert any(issue.code is expected_code for issue in result.issues)


def test_pse_029_stale_keeps_exact_program_without_rerunning_program() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    request = _request(program, asset=_asset(program))
    ready = preflight.evaluate_program_consumer_preflight(request)
    changed_correlation = replace(
        request.correlation,
        media_observation_revision=request.correlation.media_observation_revision + 1,
    )
    stale = preflight.accept_program_preflight_result(
        ready,
        expected_correlation=changed_correlation,
    )
    assert isinstance(stale, preflight.ProgramPreflightStale)
    assert stale.program is program
    assert stale.issues == (
        preflight.ProgramPreflightStaleIssue(
            preflight.ProgramPreflightStaleCode.MEDIA_OBSERVATION_CHANGED,
        ),
    )


def test_pse_035_nonempty_preview_export_vector_has_common_result() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    preview_request = _request(program, asset=_asset(program))
    export_request = _export_request(preview_request)
    preview_result = preflight.evaluate_program_consumer_preflight(preview_request)
    export_result = preflight.evaluate_program_consumer_preflight(export_request)
    assert isinstance(preview_result, preflight.ProgramPreflightReady)
    assert isinstance(export_result, preflight.ProgramPreflightReady)
    assert preview_result.program is export_result.program is program
    assert preview_result.program.semantics == export_result.program.semantics
    assert preview_result.program.source_dependencies == export_result.program.source_dependencies
    assert preview_result.program.capability_requirements == export_result.program.capability_requirements
    assert preview_result.issues == export_result.issues == ()


def test_pse_035_preview_export_capability_unsupported_has_common_conclusion() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    preview_request = _request(
        program,
        asset=_asset(program),
        capability_support=preflight.CapabilitySupport.UNSUPPORTED,
    )
    export_request = _export_request(preview_request)
    preview_result = preflight.evaluate_program_consumer_preflight(preview_request)
    export_result = preflight.evaluate_program_consumer_preflight(export_request)

    assert isinstance(preview_result, preflight.ProgramPreflightBlocked)
    assert isinstance(export_result, preflight.ProgramPreflightBlocked)
    assert preview_result.program is export_result.program is program
    assert preview_result.program.semantics == export_result.program.semantics
    assert preview_result.program.source_dependencies == export_result.program.source_dependencies
    assert preview_result.program.capability_requirements == export_result.program.capability_requirements

    preview_issue = preview_result.issues[0]
    export_issue = export_result.issues[0]
    assert isinstance(
        preview_issue,
        preflight.ProgramPreflightCapabilityUnsupportedIssue,
    )
    assert isinstance(
        export_issue,
        preflight.ProgramPreflightCapabilityUnsupportedIssue,
    )
    assert preview_issue.code is export_issue.code is (
        preflight.ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED
    )
    assert preview_issue.requirement == export_issue.requirement == (
        program.capability_requirements[0]
    )
    assert preview_issue.executor_id == export_issue.executor_id == "executor-1"
    assert preview_issue.executor_revision == export_issue.executor_revision == 0
    assert preview_issue.scope is preflight.CapabilityEvidenceScope.REALTIME
    assert export_issue.scope is preflight.CapabilityEvidenceScope.OFFLINE
    assert preview_result.recovery_actions == export_result.recovery_actions == ()


def test_pse_035_preview_export_capability_unknown_preserves_typed_reason() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    reason = preflight.CapabilityUnknownReason.OBSERVATION_FAILED
    preview_request = _request(
        program,
        asset=_asset(program),
        capability_support=preflight.CapabilitySupport.UNKNOWN,
        capability_reason=reason,
    )
    export_request = _export_request(preview_request)
    preview_result = preflight.evaluate_program_consumer_preflight(preview_request)
    export_result = preflight.evaluate_program_consumer_preflight(export_request)

    assert isinstance(preview_result, preflight.ProgramPreflightBlocked)
    assert isinstance(export_result, preflight.ProgramPreflightBlocked)
    assert preview_result.program is export_result.program is program
    preview_issue = preview_result.issues[0]
    export_issue = export_result.issues[0]
    assert isinstance(preview_issue, preflight.ProgramPreflightCapabilityUnknownIssue)
    assert isinstance(export_issue, preflight.ProgramPreflightCapabilityUnknownIssue)
    assert preview_issue.code is export_issue.code is (
        preflight.ProgramPreflightBlockedCode.CAPABILITY_UNKNOWN
    )
    assert preview_issue.requirement == export_issue.requirement == (
        program.capability_requirements[0]
    )
    assert preview_issue.reason is export_issue.reason is reason
    assert preview_issue.unknown_reason is export_issue.unknown_reason is reason
    assert preview_issue.scope is preflight.CapabilityEvidenceScope.REALTIME
    assert export_issue.scope is preflight.CapabilityEvidenceScope.OFFLINE


@pytest.mark.parametrize(
    ("preview_support", "export_support", "expected_preview", "expected_export"),
    (
        (
            preflight.CapabilitySupport.UNSUPPORTED,
            preflight.CapabilitySupport.SUPPORTED,
            preflight.ProgramPreflightBlocked,
            preflight.ProgramPreflightReady,
        ),
        (
            preflight.CapabilitySupport.SUPPORTED,
            preflight.CapabilitySupport.UNSUPPORTED,
            preflight.ProgramPreflightReady,
            preflight.ProgramPreflightBlocked,
        ),
    ),
    ids=("realtime-unsupported-offline-supported", "realtime-supported-offline-unsupported"),
)
def test_pse_035_scope_specific_capability_support_only_changes_that_consumer(
    preview_support: preflight.CapabilitySupport,
    export_support: preflight.CapabilitySupport,
    expected_preview: type,
    expected_export: type,
) -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    preview_request = _request(
        program,
        asset=_asset(program),
        capability_support=preview_support,
    )
    export_request = _with_capability_support(
        _export_request(preview_request),
        export_support,
    )
    preview_result = preflight.evaluate_program_consumer_preflight(preview_request)
    export_result = preflight.evaluate_program_consumer_preflight(export_request)

    assert isinstance(preview_result, expected_preview)
    assert isinstance(export_result, expected_export)
    assert preview_result.program is export_result.program is program
    assert preview_result.program.semantics == export_result.program.semantics
    assert preview_result.program.source_dependencies == export_result.program.source_dependencies
    assert preview_result.program.capability_requirements == export_result.program.capability_requirements
    if expected_preview is preflight.ProgramPreflightBlocked:
        assert preview_result.issues[0].code is (
            preflight.ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED
        )
        assert export_result.issues == ()
    else:
        assert preview_result.issues == ()
        assert export_result.issues[0].code is (
            preflight.ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED
        )


def test_preview_export_common_media_block_is_identical() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = _asset(
        program,
        observation=_changed_observation(),
        comparison=MediaBaselineChanged(
            "asset-1",
            MediaComparisonPurpose.CONSUMPTION,
            (MediaBaselineMismatchCode.FILE_REVISION_CHANGED,),
        ),
    )
    preview_request = _request(program, asset=asset)
    preview_result = preflight.evaluate_program_consumer_preflight(preview_request)
    export_result = preflight.evaluate_program_consumer_preflight(
        _export_request(preview_request)
    )
    assert isinstance(preview_result, preflight.ProgramPreflightBlocked)
    assert isinstance(export_result, preflight.ProgramPreflightBlocked)
    assert preview_result.status is export_result.status
    assert preview_result.issues == export_result.issues
    assert preview_result.recovery_actions == export_result.recovery_actions


def test_capability_blocked_results_keep_exact_typed_reason() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    unsupported = preflight.evaluate_program_consumer_preflight(
        _request(
            program,
            asset=_asset(program),
            capability_support=preflight.CapabilitySupport.UNSUPPORTED,
        )
    )
    unknown = preflight.evaluate_program_consumer_preflight(
        _request(
            program,
            asset=_asset(program),
            capability_support=preflight.CapabilitySupport.UNKNOWN,
            capability_reason=preflight.CapabilityUnknownReason.INDETERMINATE,
        )
    )
    assert isinstance(unsupported, preflight.ProgramPreflightBlocked)
    assert isinstance(unknown, preflight.ProgramPreflightBlocked)
    assert any(
        issue.code is preflight.ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED
        and issue.scope is preflight.CapabilityEvidenceScope.REALTIME
        for issue in unsupported.issues
    )
    assert any(
        issue.code is preflight.ProgramPreflightBlockedCode.CAPABILITY_UNKNOWN
        and issue.reason is preflight.CapabilityUnknownReason.INDETERMINATE
        for issue in unknown.issues
    )


def test_multiple_media_binding_and_capability_issues_are_canonical() -> None:
    base = _program(binding=None)
    source_one = base.source_dependencies[0].source
    source_two = ProgramSourceKey("asset-2", "video-2", StreamKind.VIDEO)
    dependency_two = replace(
        base.source_dependencies[0],
        source=source_two,
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/program/media/asset-2.mov",
        ),
        binding=None,
    )
    requirement_one = ProgramCapabilityRequirement(
        ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
        source=source_one,
    )
    requirement_two = ProgramCapabilityRequirement(
        ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
        source=source_two,
    )
    requirement_three = ProgramCapabilityRequirement(
        ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM,
        source=source_one,
        conform=ConformPolicy.NEAREST_FRAME,
    )
    requirement_four = ProgramCapabilityRequirement(
        ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM,
        source=source_one,
        display_transform=VideoDisplayTransform(90, True),
    )
    program = ProgramEvaluationSuccess(
        base.correlation,
        base.query,
        base.semantics,
        (base.source_dependencies[0], dependency_two),
        (requirement_one, requirement_two, requirement_three, requirement_four),
    )
    request = _request(
        program,
        asset=_asset(
            program,
            observation=_changed_observation(),
            comparison=MediaBaselineChanged(
                "asset-1",
                MediaComparisonPurpose.CONSUMPTION,
                (MediaBaselineMismatchCode.FILE_REVISION_CHANGED,),
            ),
            stream_index=None,
            asset_id="asset-1",
            dependency_index=0,
        ),
    )
    asset_two = _asset(
        program,
        observation=_changed_observation("asset-2"),
        comparison=MediaBaselineChanged(
            "asset-2",
            MediaComparisonPurpose.CONSUMPTION,
            (MediaBaselineMismatchCode.FILE_REVISION_CHANGED,),
        ),
        stream_index=None,
        asset_id="asset-2",
        dependency_index=1,
    )
    capability_requirements = tuple(
        preflight.ProgramCapabilityEvidence(
            requirement,
            preflight.CapabilityEvidenceScope.REALTIME,
            "executor-1",
            0,
            preflight.CapabilitySupport.UNSUPPORTED,
        )
        for requirement in program.capability_requirements
    )
    request = replace(
        request,
        media_evidence=replace(
            request.media_evidence,
            assets=(asset_two, request.media_evidence.assets[0]),
        ),
        capability_evidence=replace(
            request.capability_evidence,
            requirements=capability_requirements,
        ),
    )
    result = preflight.evaluate_program_consumer_preflight(request)
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    assert [issue.code for issue in result.issues] == [
        preflight.ProgramPreflightBlockedCode.MEDIA_CHANGED,
        preflight.ProgramPreflightBlockedCode.MEDIA_CHANGED,
        preflight.ProgramPreflightBlockedCode.BINDING_MISSING,
        preflight.ProgramPreflightBlockedCode.BINDING_MISSING,
        preflight.ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED,
        preflight.ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED,
        preflight.ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED,
        preflight.ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED,
    ]
    assert [issue.asset_id for issue in result.issues[:2]] == ["asset-1", "asset-2"]
    assert [issue.source for issue in result.issues[2:4]] == [source_one, source_two]
    assert [issue.requirement.kind for issue in result.issues[4:]] == [
        ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
        ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
        ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM,
        ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM,
    ]


@pytest.mark.parametrize(
    ("support", "reason", "expected"),
    (
        (
            preflight.CapabilitySupport.SUPPORTED,
            None,
            preflight.ProgramPreflightReady,
        ),
        (
            preflight.CapabilitySupport.UNSUPPORTED,
            None,
            preflight.ProgramPreflightBlocked,
        ),
        (
            preflight.CapabilitySupport.UNKNOWN,
            preflight.CapabilityUnknownReason.OBSERVATION_FAILED,
            preflight.ProgramPreflightBlocked,
        ),
    ),
)
def test_capability_support_matrix_is_closed(
    support: preflight.CapabilitySupport,
    reason: preflight.CapabilityUnknownReason | None,
    expected: type,
) -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    result = preflight.evaluate_program_consumer_preflight(
        _request(
            program,
            asset=_asset(program),
            capability_support=support,
            capability_reason=reason,
        )
    )
    assert isinstance(result, expected)
    if support is not preflight.CapabilitySupport.SUPPORTED:
        assert result.issues[-1].code in (
            preflight.ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED,
            preflight.ProgramPreflightBlockedCode.CAPABILITY_UNKNOWN,
        )


def test_exact_dependency_join_rejects_missing_and_duplicate_assets() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    request = _request(program, asset=None)
    result = preflight.evaluate_program_consumer_preflight(request)
    assert isinstance(result, preflight.ProgramPreflightInvalid)
    assert result.issues[0] == preflight.ProgramPreflightAssetSetIssue(
        preflight.ProgramPreflightInvalidCode.MISSING_ASSET_EVIDENCE,
        "asset-1",
    )
    duplicate = replace(
        request,
        media_evidence=replace(
            request.media_evidence,
            assets=(_asset(program), _asset(program)),
        ),
    )
    duplicate_result = preflight.evaluate_program_consumer_preflight(duplicate)
    assert isinstance(duplicate_result, preflight.ProgramPreflightInvalid)
    assert any(
        issue.code is preflight.ProgramPreflightInvalidCode.DUPLICATE_ASSET_EVIDENCE
        for issue in duplicate_result.issues
    )
