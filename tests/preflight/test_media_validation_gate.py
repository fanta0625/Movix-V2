"""Capability gate: provisional or failed media cannot enter a consumer.

A ``FULL_SCAN_PENDING`` Asset is editable on the Timeline but is not complete
evidence, and a ``FULL_SCAN_FAILED`` Asset keeps its edits without ever being
consumed as verified media. Both Preview and Export see the identical typed
blocked reason.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

import movix.preflight as preflight
from movix.core import ContainerStreamBinding, MediaValidationState, StreamKind

from tests.preflight.test_evidence_matrix import (
    _asset,
    _export_request,
    _program,
    _request,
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
def test_incomplete_validation_blocks_every_consumer(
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


def test_export_still_requires_complete_evidence_for_pending_media() -> None:
    """The same provisional Asset never reaches Export or delivery."""

    program = _program(binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11))
    asset = replace(
        _asset(program), validation=MediaValidationState.FULL_SCAN_PENDING
    )
    request = replace(
        _request(program, asset=asset),
        provisional_media_policy=preflight.ProvisionalMediaPolicy.ON_DEMAND_PTS,
    )
    export = _export_request(request)
    result = preflight.evaluate_program_consumer_preflight(export)
    assert isinstance(result, preflight.ProgramPreflightBlocked)
    codes = {
        issue.code
        for issue in result.issues
        if isinstance(issue, preflight.ProgramPreflightAssetStateIssue)
    }
    assert (
        preflight.ProgramPreflightBlockedCode.MEDIA_VALIDATION_PENDING
        in codes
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
