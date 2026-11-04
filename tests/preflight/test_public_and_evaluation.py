from __future__ import annotations

from dataclasses import fields, replace

import pytest

import movix.preflight as preflight
from movix.core import Time
from movix.program import ProgramEvaluationInvalid, evaluate_full_program, evaluate_program_at

from tests.program._evaluation_support import make_correlation, make_project


EXPECTED_PUBLIC = (
    "ConsumerKind",
    "ConsumerPreflightStatus",
    "ConsumerPreflightCorrelation",
    "ConsumerPreflightCorrelationField",
    "CorrelationComponentOwnerKind",
    "CapabilityEvidenceScope",
    "CapabilitySupport",
    "CapabilityUnknownReason",
    "ProgramCapabilityEvidence",
    "ProgramCapabilityEvidenceSet",
    "MediaDecodeStatus",
    "ProvisionalMediaPolicy",
    "ProgramStreamEvidence",
    "ProgramAssetEvidence",
    "ProgramAssetObservationProvenance",
    "ProgramLutEvidence",
    "ProgramMediaEvidenceSet",
    "ProgramSourceFactField",
    "ProgramPreflightInvalidCode",
    "ProgramPreflightStaleCode",
    "ProgramPreflightBlockedCode",
    "RevisionRelation",
    "ProgramPreflightCombinationIssue",
    "ProgramPreflightOriginIssue",
    "ProgramPreflightRevisionIssue",
    "ProgramPreflightAssetSetIssue",
    "ProgramPreflightStreamSetIssue",
    "ProgramPreflightCapabilitySetIssue",
    "ProgramPreflightInvalidIssue",
    "ProgramPreflightAssetStateIssue",
    "ProgramPreflightAssetChangedIssue",
    "ProgramPreflightDecodeIssue",
    "ProgramPreflightBindingMissingIssue",
    "ProgramPreflightBindingMismatchIssue",
    "ProgramPreflightSourceFactIssue",
    "ProgramPreflightCapabilityUnsupportedIssue",
    "ProgramPreflightCapabilityUnknownIssue",
    "ProgramPreflightColorIssue",
    "ProgramPreflightLutIssue",
    "ProgramPreflightBlockedIssue",
    "ProgramPreflightStaleIssue",
    "ProgramMediaRecoveryAction",
    "ProgramConsumerPreflightRequest",
    "ProgramPreflightReady",
    "ProgramPreflightBlocked",
    "ProgramPreflightStale",
    "ProgramPreflightInvalid",
    "ProgramConsumerPreflightResult",
    "evaluate_program_consumer_preflight",
    "accept_program_preflight_result",
    "build_program_consumer_preflight_request",
    "build_program_lut_evidence",
)


def _request(*, request_id: str = "request-1"):
    project = make_project()
    program = evaluate_full_program(
        project,
        correlation=make_correlation(project, project_revision=0),
    )
    assert not isinstance(program, ProgramEvaluationInvalid)
    correlation = preflight.ConsumerPreflightCorrelation(
        preflight.ConsumerKind.PREVIEW,
        request_id,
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
        "media-observation-1",
        0,
        "capability-observation-1",
        0,
        "policy-1",
        0,
    )
    media = preflight.ProgramMediaEvidenceSet(
        "media-observation-1",
        0,
        program.correlation,
        "source-context-1",
        0,
        program.correlation.project_id,
        program.correlation.project_revision,
        (),
    )
    capability = preflight.ProgramCapabilityEvidenceSet(
        "capability-observation-1",
        0,
        preflight.ConsumerKind.PREVIEW,
        preflight.CapabilityEvidenceScope.REALTIME,
        program.correlation,
        "media-observation-1",
        0,
        tuple(
            preflight.ProgramCapabilityEvidence(
                requirement,
                preflight.CapabilityEvidenceScope.REALTIME,
                "executor-1",
                0,
                preflight.CapabilitySupport.SUPPORTED,
            )
            for requirement in program.capability_requirements
        ),
    )
    return (
        preflight.ProgramConsumerPreflightRequest(
            correlation,
            program,
            media,
            capability,
        ),
        correlation,
    )


def test_root_public_surface_is_exact_and_owner_bound() -> None:
    assert preflight.__all__ == EXPECTED_PUBLIC
    assert len(preflight.__all__) == 52
    assert len(set(preflight.__all__)) == 52
    assert all(getattr(preflight, name) is not None for name in preflight.__all__)


def test_expected_media_dto_and_enum_names_are_the_only_public_model() -> None:
    correlation_fields = tuple(
        field.name for field in fields(preflight.ConsumerPreflightCorrelation)
    )
    evidence_fields = tuple(
        field.name for field in fields(preflight.ProgramMediaEvidenceSet)
    )

    assert "expected_media_set_id" in correlation_fields
    assert "expected_media_revision" in correlation_fields
    assert "expected_media_set_id" in evidence_fields
    assert "expected_media_revision" in evidence_fields
    assert not any("accepted" in name for name in correlation_fields)
    assert not any("accepted" in name for name in evidence_fields)
    assert tuple(preflight.CorrelationComponentOwnerKind) == (
        preflight.CorrelationComponentOwnerKind.PROGRAM,
        preflight.CorrelationComponentOwnerKind.SOURCE_CONTEXT,
        preflight.CorrelationComponentOwnerKind.EXPECTED_MEDIA,
        preflight.CorrelationComponentOwnerKind.MEDIA_OBSERVATION,
        preflight.CorrelationComponentOwnerKind.CAPABILITY_OBSERVATION,
        preflight.CorrelationComponentOwnerKind.POLICY,
    )
    assert not any(
        "UNVERIFIED" in member.name
        for member in preflight.ProgramPreflightBlockedCode
    )
    assert not any(
        member.name.startswith("ACCEPT_")
        for member in preflight.ProgramMediaRecoveryAction
    )


def test_empty_success_is_ready_and_program_is_returned_exactly() -> None:
    request, correlation = _request()
    result = preflight.evaluate_program_consumer_preflight(request)
    assert isinstance(result, preflight.ProgramPreflightReady)
    assert result.status is preflight.ConsumerPreflightStatus.READY
    assert result.program is request.program
    assert result.correlation == correlation


def test_pse_035_same_success_has_equal_common_program_projection() -> None:
    preview_request, _ = _request()
    export_correlation = replace(
        preview_request.correlation,
        consumer_kind=preflight.ConsumerKind.EXPORT,
    )
    export_capability = replace(
        preview_request.capability_evidence,
        consumer_kind=preflight.ConsumerKind.EXPORT,
        scope=preflight.CapabilityEvidenceScope.OFFLINE,
        requirements=tuple(
            replace(
                evidence,
                scope=preflight.CapabilityEvidenceScope.OFFLINE,
            )
            for evidence in preview_request.capability_evidence.requirements
        ),
    )
    export_request = replace(
        preview_request,
        correlation=export_correlation,
        capability_evidence=export_capability,
    )
    preview_result = preflight.evaluate_program_consumer_preflight(preview_request)
    export_result = preflight.evaluate_program_consumer_preflight(export_request)
    assert isinstance(preview_result, preflight.ProgramPreflightReady)
    assert isinstance(export_result, preflight.ProgramPreflightReady)
    assert preview_result.program is export_result.program
    assert preview_result.program.semantics == export_result.program.semantics
    assert preview_result.program.source_dependencies == export_result.program.source_dependencies
    assert preview_result.program.capability_requirements == export_result.program.capability_requirements


def test_accept_compares_every_correlation_field_without_rerunning_program() -> None:
    request, correlation = _request()
    result = preflight.evaluate_program_consumer_preflight(request)
    changed = replace(correlation, policy_revision=1)
    accepted = preflight.accept_program_preflight_result(
        result,
        expected_correlation=changed,
    )
    assert isinstance(accepted, preflight.ProgramPreflightStale)
    assert accepted.correlation == correlation
    assert accepted.expected_correlation == changed
    assert accepted.issues == (
        preflight.ProgramPreflightStaleIssue(
            preflight.ProgramPreflightStaleCode.POLICY_CHANGED,
        ),
    )
    assert accepted.program is request.program


def test_expected_media_revision_change_is_typed_stale() -> None:
    request, correlation = _request()
    result = preflight.evaluate_program_consumer_preflight(request)
    changed = replace(
        correlation,
        expected_media_revision=correlation.expected_media_revision + 1,
    )

    stale = preflight.accept_program_preflight_result(
        result,
        expected_correlation=changed,
    )

    assert isinstance(stale, preflight.ProgramPreflightStale)
    assert stale.issues == (
        preflight.ProgramPreflightStaleIssue(
            preflight.ProgramPreflightStaleCode.EXPECTED_MEDIA_CHANGED,
        ),
    )


def test_capability_unknown_is_typed_and_reason_is_required() -> None:
    requirement = object()
    with pytest.raises(TypeError):
        preflight.ProgramCapabilityEvidence(
            requirement,  # type: ignore[arg-type]
            preflight.CapabilityEvidenceScope.REALTIME,
            "executor-1",
            0,
            preflight.CapabilitySupport.UNKNOWN,
        )


def test_program_failure_cannot_enter_request() -> None:
    project = make_project()
    failure = evaluate_program_at(
        project,
        correlation=make_correlation(project),
        at=Time.seconds(-1),
    )
    assert isinstance(failure, ProgramEvaluationInvalid)
    request, correlation = _request()
    with pytest.raises(TypeError):
        preflight.ProgramConsumerPreflightRequest(
            correlation,
            failure,  # type: ignore[arg-type]
            request.media_evidence,
            request.capability_evidence,
        )
