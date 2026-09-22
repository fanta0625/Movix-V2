from __future__ import annotations

from dataclasses import replace
from inspect import signature
from threading import Event

import pytest

import movix.media.observation_owner as owner_module
import movix.preflight._assembly as assembly_module
from movix.core import (
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    Time,
    TimeRange,
)
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.media import (
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    MediaLocationObservation,
    MediaObservationBatchRequest,
    MediaObservationDelivery,
    MediaObservationFailure,
    MediaObservationFailureReason,
    MediaObservationLifecycle,
    MediaObservationOwner,
    MediaObservationRequest,
    MediaObservationScope,
    MediaObservationOutcome,
    MediaObservationReason,
    MediaUriKind,
)
from movix.preflight import (
    CapabilityEvidenceScope,
    CapabilitySupport,
    ConsumerKind,
    ProgramCapabilityEvidence,
    ProgramPreflightBlocked,
    ProgramPreflightBlockedCode,
    ProgramPreflightReady,
    build_program_consumer_preflight_request,
    evaluate_program_consumer_preflight,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)

from tests.core.support import insert_media_clip, local_media_target
from tests.preflight.expected_media_support import (
    expected_media_baseline,
    media_batch,
    media_delivery,
    observed,
    project_with_video,
)


_TAB_ID = "tab-provenance"
_SESSION_ID = "session-provenance"
_RUNTIME_ID = "runtime-provenance"
_RUNTIME_GENERATION = 5
_PROJECT_REVISION = 7
_SOURCE_CONTEXT_ID = "source-provenance"
_SOURCE_CONTEXT_REVISION = 11
_REQUEST_ID = "request-provenance"
_REQUEST_REVISION = 13
_EXECUTOR_ID = "executor-provenance"
_EXECUTOR_REVISION = 3


def _program(project) -> ProgramEvaluationSuccess:
    result = evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            _SESSION_ID,
            project.id,
            project.sequence.id,
            project.timeline.id,
            _PROJECT_REVISION,
            create_project_semantic_snapshot(project),
        ),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def _assemble(project, batch):
    program = _program(project)
    request = build_program_consumer_preflight_request(
        program,
        project,
        consumer_kind=ConsumerKind.PREVIEW,
        request_id=_REQUEST_ID,
        request_revision=_REQUEST_REVISION,
        tab_id=_TAB_ID,
        runtime_id=_RUNTIME_ID,
        runtime_generation=_RUNTIME_GENERATION,
        consumer_generation=2,
        source_context_id=_SOURCE_CONTEXT_ID,
        source_context_revision=_SOURCE_CONTEXT_REVISION,
        batch=batch,
        capability_scope=CapabilityEvidenceScope.REALTIME,
        executor_id=_EXECUTOR_ID,
        executor_revision=_EXECUTOR_REVISION,
        capability_evidence=tuple(
            ProgramCapabilityEvidence(
                requirement,
                CapabilityEvidenceScope.REALTIME,
                _EXECUTOR_ID,
                _EXECUTOR_REVISION,
                CapabilitySupport.SUPPORTED,
            )
            for requirement in program.capability_requirements
        ),
    )
    return program, request


def _delivery(project, asset, observation, **overrides) -> MediaObservationDelivery:
    values = {
        "tab_id": _TAB_ID,
        "session_id": _SESSION_ID,
        "runtime_id": _RUNTIME_ID,
        "runtime_generation": _RUNTIME_GENERATION,
        "project_id": project.id,
        "project_revision": _PROJECT_REVISION,
        "source_context_id": _SOURCE_CONTEXT_ID,
        "source_context_revision": _SOURCE_CONTEXT_REVISION,
    }
    values.update(overrides)
    return media_delivery(asset, observation, **values)


@pytest.mark.parametrize("has_expected_baseline", (False, True), ids=("unverified", "match"))
def test_owner_delivery_provenance_is_preserved_and_ready_is_read_only(
    monkeypatch: pytest.MonkeyPatch,
    has_expected_baseline: bool,
) -> None:
    project, asset = project_with_video(
        project_id="project-provenance",
        expected_baseline=(
            expected_media_baseline() if has_expected_baseline else None
        ),
    )
    observation = observed(asset)
    monkeypatch.setattr(
        owner_module,
        "observe_media_target",
        lambda *_args, **_kwargs: observation,
    )
    scope = MediaObservationScope(
        _TAB_ID,
        _SESSION_ID,
        _RUNTIME_ID,
        _RUNTIME_GENERATION,
        project.id,
        _PROJECT_REVISION,
        _SOURCE_CONTEXT_ID,
        _SOURCE_CONTEXT_REVISION,
    )
    owner = MediaObservationOwner(max_workers=1)
    batches = []
    completed = Event()

    def receive(batch) -> None:
        batches.append(batch)
        completed.set()

    subscription = owner.subscribe_batch(
        MediaObservationBatchRequest((MediaObservationRequest(
            asset.id,
            asset.semantic_media_target,
            observation.location,
            scope,
        ),)),
        receive,
    )
    try:
        assert completed.wait(1.0)
        batch = batches[0]
        delivery = batch.members[0]
        assert batch.subscription_id == subscription.subscription_id
        assert batch.evidence_set_id != f"{_REQUEST_ID}:media"
        assert batch.revision == owner.batch_revision
        before = create_project_semantic_snapshot(project)

        program, request = _assemble(project, batch)
        result = evaluate_program_consumer_preflight(request)

        assert isinstance(result, ProgramPreflightReady)
        assert result.program is program
        assert request.correlation.request_revision == _REQUEST_REVISION
        assert (
            request.correlation.media_observation_set_id
            == batch.evidence_set_id
        )
        assert request.correlation.media_observation_revision == batch.revision
        assert request.media_evidence.set_id == batch.evidence_set_id
        assert request.media_evidence.revision == batch.revision
        assert (
            request.capability_evidence.media_observation_set_id
            == batch.evidence_set_id
        )
        assert (
            request.capability_evidence.media_observation_revision
            == batch.revision
        )
        assert create_project_semantic_snapshot(project) == before
    finally:
        owner.close()


def test_bare_observations_are_not_an_assembly_input() -> None:
    parameters = signature(build_program_consumer_preflight_request).parameters
    assert "batch" in parameters
    assert "deliveries" not in parameters
    assert "observations" not in parameters
    assert not hasattr(assembly_module, "observe_media_target")


@pytest.mark.parametrize("has_expected_baseline", (False, True), ids=("unverified", "baseline"))
@pytest.mark.parametrize("mismatch", ("target", "location"))
def test_foreign_target_or_location_cannot_reach_ready(
    has_expected_baseline: bool,
    mismatch: str,
) -> None:
    project, asset = project_with_video(
        project_id="project-foreign-media",
        expected_baseline=(
            expected_media_baseline() if has_expected_baseline else None
        ),
    )
    foreign_target = LocalSemanticMediaTarget(
        MediaPathFlavor.POSIX,
        "/foreign/media/camera.mov",
    )
    foreign_location = MediaLocationObservation(
        foreign_target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        foreign_target.resolved_location_key,
    )
    foreign_observation = replace(observed(asset), location=foreign_location)
    delivery = _delivery(
        project,
        asset,
        foreign_observation,
        target=(
            foreign_target
            if mismatch == "target"
            else asset.semantic_media_target
        ),
        request_location=foreign_location,
    )

    with pytest.raises(ValueError):
        _assemble(project, media_batch((delivery,)))


@pytest.mark.parametrize(
    ("field_name", "foreign_value"),
    (
        ("tab_id", "foreign-tab"),
        ("session_id", "foreign-session"),
        ("runtime_id", "foreign-runtime"),
        ("runtime_generation", _RUNTIME_GENERATION + 1),
        ("project_id", "foreign-project"),
        ("project_revision", _PROJECT_REVISION + 1),
        ("source_context_id", "foreign-source"),
        ("source_context_revision", _SOURCE_CONTEXT_REVISION + 1),
    ),
)
def test_wrong_owner_scope_cannot_reach_ready(
    field_name: str,
    foreign_value: object,
) -> None:
    project, asset = project_with_video(
        project_id="project-wrong-scope",
        expected_baseline=None,
    )
    delivery = _delivery(project, asset, observed(asset))
    request = replace(
        delivery.request,
        scope=replace(delivery.request.scope, **{field_name: foreign_value}),
    )
    delivery = replace(delivery, request=request, work_key=request.work_key)

    with pytest.raises(ValueError):
        _assemble(project, media_batch((delivery,)))


@pytest.mark.parametrize(
    ("outcome", "reason", "code"),
    (
        (
            MediaObservationOutcome.MISSING,
            MediaObservationReason.MEDIA_FILE_MISSING,
            ProgramPreflightBlockedCode.MEDIA_MISSING,
        ),
        (
            MediaObservationOutcome.OFFLINE,
            MediaObservationReason.MEDIA_ACCESS_DENIED,
            ProgramPreflightBlockedCode.MEDIA_OFFLINE,
        ),
        (
            MediaObservationOutcome.UNKNOWN,
            MediaObservationReason.MEDIA_DEPENDENCY_MISSING,
            ProgramPreflightBlockedCode.MEDIA_OBSERVATION_UNKNOWN,
        ),
        (
            MediaObservationOutcome.FAILED,
            MediaObservationReason.CADENCE_EVIDENCE_INCOMPLETE,
            ProgramPreflightBlockedCode.MEDIA_OBSERVATION_FAILED,
        ),
    ),
)
def test_failed_delivery_with_closed_result_keeps_typed_blocker(
    outcome: MediaObservationOutcome,
    reason: MediaObservationReason,
    code: ProgramPreflightBlockedCode,
) -> None:
    project, asset = project_with_video(
        project_id="project-closed-failure",
        expected_baseline=expected_media_baseline(),
    )
    location = observed(asset).location
    observation = (
        AssetUnavailableMedia(asset.id, location, outcome, reason)
        if outcome in (MediaObservationOutcome.MISSING, MediaObservationOutcome.OFFLINE)
        else AssetUnresolvedMedia(asset.id, location, outcome, reason)
    )
    delivery = _delivery(project, asset, observation)

    program, request = _assemble(project, media_batch((delivery,)))
    result = evaluate_program_consumer_preflight(request)

    assert isinstance(result, ProgramPreflightBlocked)
    assert result.program is program
    assert code in {issue.code for issue in result.issues}


@pytest.mark.parametrize(
    "lifecycle",
    (
        MediaObservationLifecycle.PENDING,
        MediaObservationLifecycle.CANCELLED,
        MediaObservationLifecycle.STALE,
        MediaObservationLifecycle.CLOSED,
    ),
)
def test_non_evidence_lifecycle_cannot_enter_preflight(
    lifecycle: MediaObservationLifecycle,
) -> None:
    project, asset = project_with_video(
        project_id="project-terminal-delivery",
        expected_baseline=None,
    )
    ready = _delivery(project, asset, observed(asset))
    failure = None
    if lifecycle is not MediaObservationLifecycle.PENDING:
        failure = MediaObservationFailure(
            MediaObservationFailureReason(lifecycle.value),
            lifecycle.value,
        )
    delivery = MediaObservationDelivery(
        ready.subscription_id,
        ready.request,
        ready.work_key,
        lifecycle,
        None,
        ready.evidence_set_id,
        ready.revision,
        None,
        failure,
    )

    with pytest.raises(ValueError):
        _assemble(
            project,
            media_batch((delivery,), lifecycle=lifecycle, revision=None),
        )


def test_worker_failed_without_closed_result_cannot_enter_preflight() -> None:
    project, asset = project_with_video(
        project_id="project-worker-failure",
        expected_baseline=None,
    )
    ready = _delivery(project, asset, observed(asset))
    delivery = MediaObservationDelivery(
        ready.subscription_id,
        ready.request,
        ready.work_key,
        MediaObservationLifecycle.FAILED,
        ready.evidence_id,
        ready.evidence_set_id,
        ready.revision,
        None,
        MediaObservationFailure(
            MediaObservationFailureReason.WORKER_FAILED,
            "worker failed",
        ),
    )

    with pytest.raises(ValueError):
        _assemble(project, media_batch((delivery,), lifecycle=MediaObservationLifecycle.FAILED))


def test_delivery_result_location_must_match_exact_request_location() -> None:
    project, asset = project_with_video(
        project_id="project-result-location",
        expected_baseline=None,
    )
    observation = observed(asset)
    request_location = replace(
        observation.location,
        requested_uri="file:///different-spelling.mov",
    )
    delivery = _delivery(
        project,
        asset,
        observation,
        request_location=request_location,
    )

    with pytest.raises(ValueError):
        _assemble(project, media_batch((delivery,)))


def test_batch_preserves_independent_work_provenance() -> None:
    project, asset = project_with_video(
        project_id="project-mixed-owner-revision",
        expected_baseline=None,
    )
    second = project.add_asset(
        asset_id="asset-2",
        name="Second camera",
        semantic_media_target=local_media_target("media/camera-2.mov"),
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
    first_delivery = _delivery(project, asset, observed(asset))
    second_delivery = _delivery(
        project,
        second,
        observed(second),
        evidence_set_id="owner-media-set-2",
        revision=first_delivery.revision + 1,
    )

    batch = media_batch(
        (first_delivery, second_delivery),
        evidence_set_id="owner-batch-set-1",
        revision=23,
    )
    program, request = _assemble(project, batch)

    assert request.media_evidence.set_id == "owner-batch-set-1"
    assert request.media_evidence.revision == 23
    provenance = {
        evidence.asset_id: evidence.observation_provenance
        for evidence in request.media_evidence.assets
    }
    assert provenance[asset.id].evidence_set_id != provenance[second.id].evidence_set_id
    assert provenance[asset.id].revision != provenance[second.id].revision
    assert isinstance(program, ProgramEvaluationSuccess)
