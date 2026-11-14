"""The shared Media evidence association of the strict media commands.

Strict Relink, Strict Replace and Strict Stream Reselect decide the same first
question through one app owner, but each keeps its own public reason codes.
These tests pin that every association problem is reported with the rejecting
command's own code, so one shared rule never merges two different business
failures.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import Enum

import pytest

from movix.app import (
    MediaRelinkReasonCode,
    MediaReplaceReasonCode,
    MediaStreamReselectReasonCode,
    MediaStreamSelection,
    evaluate_media_relink_candidate,
    evaluate_media_replace_candidate,
    evaluate_media_stream_reselect_candidate,
)
from movix.core import Asset, LocalSemanticMediaTarget, MediaPathFlavor
from movix.media import (
    AssetUnavailableMedia,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationLifecycle,
    MediaObservationOutcome,
    MediaObservationReason,
    MediaObservationScope,
    MediaUriKind,
)
from tests.preflight.expected_media_support import (
    expected_media_baseline,
    media_batch,
    media_delivery,
    observed,
    project_with_video,
)

_PROJECT_ID = "project-media-evidence"
_SCOPE = MediaObservationScope(
    "tab",
    "session",
    "runtime",
    0,
    _PROJECT_ID,
    0,
    "source",
    0,
)


@dataclass(frozen=True, slots=True)
class _Command:
    """One strict media command and the evidence target it associates with."""

    evaluate: Callable[..., object]
    codes: type[Enum]
    evidence_target: Callable[[Asset], LocalSemanticMediaTarget]


def _candidate() -> LocalSemanticMediaTarget:
    return LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/candidate.mov",
    )


def _location_of(target: LocalSemanticMediaTarget) -> MediaLocationObservation:
    return MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )


def _relink(project, asset, delivery, *, scope=None):
    return evaluate_media_relink_candidate(
        project,
        asset_id=asset.id,
        candidate_target=_candidate(),
        delivery=delivery,
        expected_scope=_SCOPE if scope is None else scope,
    )


def _replace(project, asset, delivery, *, scope=None):
    return evaluate_media_replace_candidate(
        project,
        asset_id=asset.id,
        candidate_target=_candidate(),
        delivery=delivery,
        expected_scope=_SCOPE if scope is None else scope,
    )


def _reselect(project, asset, delivery, *, scope=None):
    return evaluate_media_stream_reselect_candidate(
        project,
        asset_id=asset.id,
        stream_selections=(MediaStreamSelection(asset.streams[0].id, 0),),
        confirmed_stream_ids=(asset.streams[0].id,),
        delivery=delivery,
        expected_scope=_SCOPE if scope is None else scope,
    )


_RELINK = _Command(_relink, MediaRelinkReasonCode, lambda asset: _candidate())
_REPLACE = _Command(
    _replace,
    MediaReplaceReasonCode,
    lambda asset: _candidate(),
)
_RESELECT = _Command(
    _reselect,
    MediaStreamReselectReasonCode,
    lambda asset: asset.semantic_media_target,
)
_COMMANDS = (_RELINK, _REPLACE, _RESELECT)


def _project_and_asset():
    return project_with_video(
        project_id=_PROJECT_ID,
        expected_baseline=expected_media_baseline(),
    )


def _other_asset(asset: Asset) -> Asset:
    """An Asset value with another id, built through the Core constructor."""

    return Asset(
        id="asset-other",
        name="other",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.POSIX,
            "/media/other-asset.mov",
        ),
        expected_media_baseline=expected_media_baseline(),
        streams=asset.streams,
        confirmed_stream_ids=asset.confirmed_stream_ids,
    )


def _delivery(
    command: _Command,
    asset: Asset,
    *,
    target: LocalSemanticMediaTarget | None = None,
    location: MediaLocationObservation | None = None,
    observation=None,
):
    resolved_target = (
        command.evidence_target(asset) if target is None else target
    )
    return media_delivery(
        asset,
        observed(asset) if observation is None else observation,
        tab_id="tab",
        session_id="session",
        runtime_id="runtime",
        runtime_generation=0,
        project_id=_PROJECT_ID,
        project_revision=0,
        source_context_id="source",
        source_context_revision=0,
        target=resolved_target,
        request_location=(
            _location_of(resolved_target) if location is None else location
        ),
    )


def _batch(
    command: _Command,
    asset: Asset,
    **overrides,
) -> MediaObservationBatchDelivery:
    return media_batch((_delivery(command, asset, **overrides),))


@pytest.mark.parametrize(
    "command", _COMMANDS, ids=lambda value: value.codes.__name__
)
def test_an_associated_ready_delivery_is_attached(command: _Command) -> None:
    project, asset = _project_and_asset()

    check = command.evaluate(project, asset, _batch(command, asset))

    # The association accepts this one delivery; whatever the command then
    # decides about the candidate is its own business rule.
    codes = command.codes
    assert codes.EVIDENCE_SCOPE_STALE not in check.reason_codes
    assert codes.EVIDENCE_NOT_READY not in check.reason_codes
    assert codes.CANDIDATE_OBSERVATION_FAILED not in check.reason_codes


@pytest.mark.parametrize(
    "command", _COMMANDS, ids=lambda value: value.codes.__name__
)
def test_stale_scope_is_reported_by_each_command(command: _Command) -> None:
    project, asset = _project_and_asset()
    stale_scope = replace(_SCOPE, source_context_revision=7)

    check = command.evaluate(
        project,
        asset,
        _batch(command, asset),
        scope=stale_scope,
    )

    assert not check.accepted
    assert check.reason_codes == (command.codes.EVIDENCE_SCOPE_STALE,)


@pytest.mark.parametrize(
    "command", _COMMANDS, ids=lambda value: value.codes.__name__
)
def test_multi_member_batch_is_stale_evidence(command: _Command) -> None:
    project, asset = _project_and_asset()

    check = command.evaluate(
        project,
        asset,
        media_batch(
            (
                _delivery(command, asset),
                _delivery(command, _other_asset(asset)),
            )
        ),
    )

    assert not check.accepted
    assert check.reason_codes == (command.codes.EVIDENCE_SCOPE_STALE,)


@pytest.mark.parametrize(
    "command", _COMMANDS, ids=lambda value: value.codes.__name__
)
def test_evidence_for_another_asset_is_stale(command: _Command) -> None:
    project, asset = _project_and_asset()

    check = command.evaluate(
        project,
        asset,
        media_batch((_delivery(command, _other_asset(asset)),)),
    )

    assert not check.accepted
    assert check.reason_codes == (command.codes.EVIDENCE_SCOPE_STALE,)


@pytest.mark.parametrize(
    "command", _COMMANDS, ids=lambda value: value.codes.__name__
)
def test_evidence_for_another_target_is_a_target_mismatch(
    command: _Command,
) -> None:
    project, asset = _project_and_asset()
    other_target = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/media/other.mov",
    )

    check = command.evaluate(
        project,
        asset,
        _batch(command, asset, target=other_target),
    )

    assert not check.accepted
    assert check.reason_codes == (command.codes.CANDIDATE_TARGET_MISMATCH,)


@pytest.mark.parametrize(
    "command", _COMMANDS, ids=lambda value: value.codes.__name__
)
def test_evidence_from_another_location_is_a_target_mismatch(
    command: _Command,
) -> None:
    project, asset = _project_and_asset()
    other_location = MediaLocationObservation(
        "/media/late.mov",
        MediaUriKind.ABSOLUTE_LOCAL,
        "key-late",
    )

    check = command.evaluate(
        project,
        asset,
        _batch(command, asset, location=other_location),
    )

    assert not check.accepted
    assert check.reason_codes == (command.codes.CANDIDATE_TARGET_MISMATCH,)


@pytest.mark.parametrize(
    "command", _COMMANDS, ids=lambda value: value.codes.__name__
)
def test_failed_observation_is_its_own_problem(command: _Command) -> None:
    project, asset = _project_and_asset()
    unavailable = AssetUnavailableMedia(
        asset.id,
        _location_of(command.evidence_target(asset)),
        MediaObservationOutcome.MISSING,
        MediaObservationReason.MEDIA_FILE_MISSING,
    )

    check = command.evaluate(
        project,
        asset,
        media_batch((_delivery(command, asset, observation=unavailable),)),
    )

    assert not check.accepted
    assert check.reason_codes == (
        command.codes.CANDIDATE_OBSERVATION_FAILED,
    )


@pytest.mark.parametrize(
    "command", _COMMANDS, ids=lambda value: value.codes.__name__
)
def test_pending_evidence_is_not_ready(command: _Command) -> None:
    project, asset = _project_and_asset()
    pending = replace(
        _batch(command, asset),
        lifecycle=MediaObservationLifecycle.PENDING,
        revision=None,
    )

    check = command.evaluate(project, asset, pending)

    assert not check.accepted
    assert check.reason_codes == (command.codes.EVIDENCE_NOT_READY,)
