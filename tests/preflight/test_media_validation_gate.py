"""Media evidence-level gate: which consumer may consume which evidence.

``FULL_SCAN_PENDING`` media is editable on the Timeline but has no whole-file
cadence proof. The realtime Preview and the offline Export family may consume it
only through the exact declaration they own (``ON_DEMAND_PTS`` and
``CONSUMED_RANGE_PTS``); every other consumer keeps requiring complete evidence.
A durable ``FULL_SCAN_FAILED`` record still blocks by default, and only the
failure tokens that never reported an unreadable or differently bound source
are admissible to a consumed-range consumer.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

import movix.preflight as preflight
from movix.core import (
    ContainerStreamBinding,
    MediaValidationFailure,
    MediaValidationState,
    StreamKind,
    VideoFrameRateMode,
)

from tests.preflight.test_evidence_matrix import (
    _asset,
    _export_request,
    _program,
    _request,
)


def _bounded_export_request(request):
    return replace(
        _export_request(request),
        provisional_media_policy=(
            preflight.ProvisionalMediaPolicy.CONSUMED_RANGE_PTS
        ),
    )


@pytest.mark.parametrize(
    ("validation", "expected_code"),
    [
        (
            MediaValidationState.FULL_SCAN_PENDING,
            preflight.ProgramPreflightBlockedCode.MEDIA_VALIDATION_PENDING,
        ),
        (
            MediaValidationState.FULL_SCAN_FAILED,
            preflight.ProgramPreflightBlockedCode.MEDIA_VALIDATION_FAILED,
        ),
    ],
)
@pytest.mark.parametrize("consumer", ["preview", "export"])
def test_incomplete_validation_blocks_the_default_policy(
    validation: MediaValidationState,
    expected_code: preflight.ProgramPreflightBlockedCode,
    consumer: str,
) -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(_asset(program), validation=validation)
    request = _request(program, asset=asset)
    if consumer == "export":
        request = _export_request(request)
    result = preflight.evaluate_program_consumer_preflight(request)
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    codes = {
        issue.code
        for issue in result.issues
        if isinstance(issue, preflight.ProgramPreflightAssetStateIssue)
    }
    assert expected_code in codes
    assert result.recovery_actions


def test_verified_asset_passes_the_gate() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(
        _asset(program), validation=MediaValidationState.FULL_SCAN_READY
    )
    result = preflight.evaluate_program_consumer_preflight(
        _request(program, asset=asset)
    )
    assert isinstance(result, preflight.ProgramPreflightReady)


def test_pending_gate_is_identical_for_preview_and_export() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(
        _asset(program), validation=MediaValidationState.FULL_SCAN_PENDING
    )
    request = _request(program, asset=asset)
    preview = preflight.evaluate_program_consumer_preflight(request)
    export = preflight.evaluate_program_consumer_preflight(
        _export_request(request)
    )
    assert isinstance(preview, preflight.ProgramPreflightBlocked)
    assert isinstance(export, preflight.ProgramPreflightBlocked)
    preview_state = tuple(
        issue
        for issue in preview.issues
        if isinstance(issue, preflight.ProgramPreflightAssetStateIssue)
    )
    export_state = tuple(
        issue
        for issue in export.issues
        if isinstance(issue, preflight.ProgramPreflightAssetStateIssue)
    )
    assert preview_state == export_state


def test_preview_may_admit_pending_media_through_on_demand_pts() -> None:
    """The realtime Preview declaration admits provisional media only."""

    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(
        _asset(program), validation=MediaValidationState.FULL_SCAN_PENDING
    )
    request = replace(
        _request(program, asset=asset),
        provisional_media_policy=preflight.ProvisionalMediaPolicy.ON_DEMAND_PTS,
    )
    result = preflight.evaluate_program_consumer_preflight(request)
    assert isinstance(result, preflight.ProgramPreflightReady)


def test_export_admits_pending_media_through_consumed_range_pts() -> None:
    """The offline declaration admits provisional media without a full scan."""

    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(
        _asset(program), validation=MediaValidationState.FULL_SCAN_PENDING
    )
    result = preflight.evaluate_program_consumer_preflight(
        _bounded_export_request(_request(program, asset=asset))
    )
    assert isinstance(result, preflight.ProgramPreflightReady)


@pytest.mark.parametrize(
    "failure",
    [
        MediaValidationFailure.OBSERVATION_CHANGED,
        MediaValidationFailure.CADENCE_EVIDENCE_INCOMPLETE,
        MediaValidationFailure.VALIDATION_INCOMPATIBLE_WITH_EDITS,
    ],
)
def test_export_admits_failures_that_only_report_missing_full_scan_evidence(
    failure: MediaValidationFailure,
) -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(
        _asset(program),
        validation=MediaValidationState.FULL_SCAN_FAILED,
        validation_failure=failure,
    )
    result = preflight.evaluate_program_consumer_preflight(
        _bounded_export_request(_request(program, asset=asset))
    )
    assert isinstance(result, preflight.ProgramPreflightReady)


@pytest.mark.parametrize(
    "failure",
    [
        MediaValidationFailure.LOCATION_UNSUPPORTED,
        MediaValidationFailure.MEDIA_FILE_MISSING,
        MediaValidationFailure.MEDIA_ACCESS_DENIED,
        MediaValidationFailure.MEDIA_NOT_FILE,
        MediaValidationFailure.MEDIA_OPEN_FAILED,
        MediaValidationFailure.MEDIA_PROBE_FAILED,
        MediaValidationFailure.MEDIA_DEPENDENCY_MISSING,
        MediaValidationFailure.BINDING_MISMATCH,
    ],
)
def test_export_still_rejects_unconsumable_failures(
    failure: MediaValidationFailure,
) -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(
        _asset(program),
        validation=MediaValidationState.FULL_SCAN_FAILED,
        validation_failure=failure,
    )
    result = preflight.evaluate_program_consumer_preflight(
        _bounded_export_request(_request(program, asset=asset))
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    codes = {
        issue.code
        for issue in result.issues
        if isinstance(issue, preflight.ProgramPreflightAssetStateIssue)
    }
    assert (
        preflight.ProgramPreflightBlockedCode.MEDIA_VALIDATION_FAILED
        in codes
    )


def test_failed_media_without_a_token_blocks_bounded_export() -> None:
    """An unclassified durable failure is never admitted by a declaration."""

    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(
        _asset(program), validation=MediaValidationState.FULL_SCAN_FAILED
    )
    assert asset.validation_failure is None
    result = preflight.evaluate_program_consumer_preflight(
        _bounded_export_request(_request(program, asset=asset))
    )
    assert isinstance(result, preflight.ProgramPreflightBlocked)


def test_consumed_range_policy_is_only_declared_by_export() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    request = _request(program, asset=_asset(program))
    with pytest.raises(ValueError, match="consumed-range"):
        replace(
            request,
            provisional_media_policy=(
                preflight.ProvisionalMediaPolicy.CONSUMED_RANGE_PTS
            ),
        )


def test_on_demand_pts_policy_is_only_declared_by_preview() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    export = _export_request(_request(program, asset=_asset(program)))
    with pytest.raises(ValueError, match="on-demand"):
        replace(
            export,
            provisional_media_policy=(
                preflight.ProvisionalMediaPolicy.ON_DEMAND_PTS
            ),
        )


def test_failed_media_blocks_preview_even_with_on_demand_pts() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(
        _asset(program), validation=MediaValidationState.FULL_SCAN_FAILED
    )
    request = replace(
        _request(program, asset=asset),
        provisional_media_policy=preflight.ProvisionalMediaPolicy.ON_DEMAND_PTS,
    )
    result = preflight.evaluate_program_consumer_preflight(request)
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    codes = {
        issue.code
        for issue in result.issues
        if isinstance(issue, preflight.ProgramPreflightAssetStateIssue)
    }
    assert (
        preflight.ProgramPreflightBlockedCode.MEDIA_VALIDATION_FAILED
        in codes
    )


def test_preflight_request_rejects_an_unknown_provisional_policy() -> None:
    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    request = _request(program, asset=_asset(program))
    with pytest.raises(TypeError, match="provisional_media_policy"):
        replace(request, provisional_media_policy="on_demand_pts")


def _container_index_asset(
    program,
    *,
    validation: MediaValidationState = MediaValidationState.FULL_SCAN_READY,
):
    """Return the same Asset evidence with no proven cadence (quick index)."""

    from movix.media import CadenceProbeMode

    asset = _asset(program)
    signature = asset.observation.revision_signature
    observation = replace(
        asset.observation,
        revision_signature=replace(
            signature,
            physical_streams=tuple(
                replace(
                    stream,
                    frame_rate_mode=VideoFrameRateMode.UNKNOWN,
                    frame_rate=None,
                )
                if stream.kind is StreamKind.VIDEO
                else stream
                for stream in signature.physical_streams
            ),
        ),
    )
    return replace(
        asset,
        observation=observation,
        observation_provenance=replace(
            asset.observation_provenance,
            work_key=replace(
                asset.observation_provenance.work_key,
                cadence_probe_mode=CadenceProbeMode.NONE,
            ),
        ),
        validation=validation,
    )


def test_on_demand_preview_admits_a_verified_asset_from_the_container_index() -> None:
    """The persisted record is the cadence proof; Preview never re-scans.

    A verified Asset is re-proved from the fresh container index for every
    consuming fact except cadence. ``ON_DEMAND_PTS`` Preview resolves frames
    from real presentation time, so the missing cadence in that index is not a
    contradiction it must refuse; every other consumer keeps requiring the
    proven cadence facts.
    """

    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = _container_index_asset(program)
    request = _request(program, asset=asset)

    complete_required = preflight.evaluate_program_consumer_preflight(request)
    assert isinstance(complete_required, preflight.ProgramPreflightBlocked)
    assert {
        issue.code
        for issue in complete_required.issues
        if isinstance(issue, preflight.ProgramPreflightSourceFactIssue)
    } >= {
        preflight.ProgramPreflightBlockedCode.SOURCE_DECLARATION_MISMATCH,
        preflight.ProgramPreflightBlockedCode.SOURCE_DECLARATION_FACT_MISSING,
    }

    on_demand = preflight.evaluate_program_consumer_preflight(
        replace(
            request,
            provisional_media_policy=(
                preflight.ProvisionalMediaPolicy.ON_DEMAND_PTS
            ),
        )
    )
    assert isinstance(on_demand, preflight.ProgramPreflightReady)
