"""Background full verification of provisional media Assets.

The pipeline under test is the product one: a real quick PyAV index commits a
provisional Asset, the shared observation owner performs the full scan, and the
app layer decides whether the delivery may still publish its evidence. The
committed update is one ProjectSession transaction.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.app import (
    MediaValidationDecisionCode,
    apply_media_validation_update,
    build_media_validation_requests,
    evaluate_media_validation_delivery,
)
from movix.core import (
    MediaValidationFailure,
    MediaValidationState,
    ProjectDocumentContext,
)
from movix.core import MediaPathFlavor
from movix.editing import ProjectEditRequest, ProjectEditStatus, RelinkMediaAssetEdit
from movix.media import (
    AssetObservedMedia,
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationBatchRequest,
    MediaObservationLifecycle,
    MediaObservationOwner,
    MediaObservationScope,
    MediaUriKind,
    import_probed_asset,
    local_media_target,
    observe_media_target,
    probe_local_media,
)

from tests.app.test_track_add_remove import stage_session
from tests.core.support import insert_media_clip, make_empty_project


FIXTURE = Path(__file__).parents[1] / "fixtures" / "media" / "preview_25fps.mp4"


def _scope(revision: int = 1) -> MediaObservationScope:
    return MediaObservationScope(
        tab_id="tab-1",
        session_id="session-1",
        runtime_id="runtime-1",
        runtime_generation=1,
        project_id="project-validation",
        project_revision=revision,
        source_context_id="source-context-1",
        source_context_revision=1,
    )


def _provisional_project():
    quick = probe_local_media(FIXTURE, cadence_probe_mode=CadenceProbeMode.NONE)
    project = make_empty_project(
        name="Validation", project_id="project-validation"
    )
    import_probed_asset(
        project,
        quick,
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target(FIXTURE),
    )
    return project


def _session(project=None):
    _, session = stage_session(project=project or _provisional_project())
    return session


def _observe(project, *, mode=CadenceProbeMode.FULL_SCAN):
    asset = project.get_asset("asset-1")
    target = asset.semantic_media_target
    return observe_media_target(
        "asset-1",
        target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        cadence_probe_mode=mode,
    )


def _delivery(request, observation):
    lifecycle = (
        MediaObservationLifecycle.READY
        if isinstance(observation, AssetObservedMedia)
        else MediaObservationLifecycle.FAILED
    )
    from movix.media import (
        MediaObservationDelivery,
        MediaObservationFailure,
        MediaObservationFailureReason,
    )

    failure = None
    if not isinstance(observation, AssetObservedMedia):
        failure = MediaObservationFailure(
            MediaObservationFailureReason(observation.reason.value),
            observation.reason.value,
        )
    return MediaObservationDelivery(
        subscription_id="subscription-1",
        request=request,
        work_key=request.work_key,
        lifecycle=lifecycle,
        evidence_id="evidence-1",
        evidence_set_id="evidence-set-1",
        revision=1,
        result=observation,
        failure=failure,
    )


def test_quick_import_commits_pending_and_plans_full_verification() -> None:
    project = _provisional_project()
    asset = project.get_asset("asset-1")
    assert asset.validation.state is MediaValidationState.FULL_SCAN_PENDING
    assert all(
        stream.frame_rate is None
        for stream in asset.streams
        if hasattr(stream, "frame_rate")
    )
    requests = build_media_validation_requests(project, _scope())
    assert tuple(request.asset_id for request in requests) == ("asset-1",)
    assert requests[0].cadence_probe_mode is CadenceProbeMode.FULL_SCAN


def test_full_scan_finalizes_the_asset_in_one_transaction() -> None:
    project = _provisional_project()
    request = build_media_validation_requests(project, _scope())[0]
    observation = _observe(project)
    decision = evaluate_media_validation_delivery(
        project,
        asset_id="asset-1",
        expected_baseline=project.get_asset("asset-1").expected_media_baseline,
        delivery=_delivery(request, observation),
    )
    assert decision.code is MediaValidationDecisionCode.APPLY
    update = decision.update
    assert update is not None
    assert update.validation.state is MediaValidationState.FULL_SCAN_READY

    session = _session(project)
    before = session.observe()
    result = apply_media_validation_update(session, update)
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    asset = after.project.get_asset("asset-1")
    assert asset.validation.state is MediaValidationState.FULL_SCAN_READY
    assert asset.streams[0].frame_rate is not None
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1
    session.editing.undo(expected=after.editing.version)
    assert (
        session.observe().project.get_asset("asset-1").validation.state
        is MediaValidationState.FULL_SCAN_PENDING
    )


def test_missing_file_records_a_typed_failure_and_keeps_clips() -> None:
    project = _provisional_project()
    request = build_media_validation_requests(project, _scope())[0]
    asset = project.get_asset("asset-1")
    missing_target = type(asset.semantic_media_target)(
        asset.semantic_media_target.path_flavor,
        str(FIXTURE.parent / "missing-media.mp4").replace("\\", "/"),
    )
    observation = observe_media_target(
        "asset-1",
        missing_target,
        location=MediaLocationObservation(
            missing_target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            missing_target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    decision = evaluate_media_validation_delivery(
        project,
        asset_id="asset-1",
        expected_baseline=asset.expected_media_baseline,
        delivery=_delivery(request, observation),
    )
    assert decision.code is MediaValidationDecisionCode.APPLY
    assert decision.update is not None
    assert decision.update.validation.failure in frozenset(
        MediaValidationFailure
    )
    session = _session(project)
    result = apply_media_validation_update(session, decision.update)
    assert result.status is ProjectEditStatus.COMMITTED
    failed = session.observe().project.get_asset("asset-1")
    assert failed.validation.state is MediaValidationState.FULL_SCAN_FAILED
    assert failed.streams == asset.streams
    assert failed.expected_media_baseline == asset.expected_media_baseline


def test_relinked_asset_makes_the_late_delivery_stale() -> None:
    project = _provisional_project()
    request = build_media_validation_requests(project, _scope())[0]
    captured = project.get_asset("asset-1").expected_media_baseline
    observation = _observe(project)
    session = _session(project)
    result = session.editing.execute(
        ProjectEditRequest(
            expected=session.observe().editing.version,
            operations=(
                RelinkMediaAssetEdit(
                    "asset-1",
                    local_media_target(
                        FIXTURE.parent / "preview_anamorphic_2to1.mp4"
                    ),
                ),
            ),
            name="Relink",
        )
    )
    assert result.status is ProjectEditStatus.COMMITTED
    relinked = session.observe().project
    decision = evaluate_media_validation_delivery(
        relinked,
        asset_id="asset-1",
        expected_baseline=captured,
        delivery=_delivery(request, observation),
    )
    assert decision.code is MediaValidationDecisionCode.STALE
    assert decision.update is None


def test_verified_asset_has_no_verification_request() -> None:
    session = _session()
    project = session.observe().project
    request = build_media_validation_requests(project, _scope())[0]
    decision = evaluate_media_validation_delivery(
        project,
        asset_id="asset-1",
        expected_baseline=project.get_asset("asset-1").expected_media_baseline,
        delivery=_delivery(request, _observe(project)),
    )
    apply_media_validation_update(session, decision.update)
    verified = session.observe().project
    assert build_media_validation_requests(verified, _scope()) == ()


def test_observation_owner_shares_one_work_per_mode() -> None:
    project = _provisional_project()
    quick_request = build_media_validation_requests(project, _scope())[0]
    scope = _scope()
    owner = MediaObservationOwner(max_workers=1)
    try:
        batch = MediaObservationBatchRequest((quick_request,))
        subscription = owner.subscribe_batch(batch, lambda delivery: None)
        pending = owner.observe_batch(subscription)
        assert pending.lifecycle is MediaObservationLifecycle.PENDING
        assert owner.active_work_count == 1
        owner.cancel_batch(subscription)
        assert scope.session_id == "session-1"
    finally:
        owner.close()


def test_quick_and_full_requests_are_distinct_work() -> None:
    project = _provisional_project()
    full = build_media_validation_requests(project, _scope())[0]
    asset = project.get_asset("asset-1")
    quick = type(full)(
        asset_id="asset-1",
        target=asset.semantic_media_target,
        location=MediaLocationObservation(
            asset.semantic_media_target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            asset.semantic_media_target.resolved_location_key,
        ),
        scope=_scope(),
        cadence_probe_mode=CadenceProbeMode.NONE,
    )
    assert quick.work_key != full.work_key


def test_document_round_trip_keeps_pending_evidence() -> None:
    project = _provisional_project()
    document = ProjectDocumentContext(
        MediaPathFlavor.POSIX, "/projects/provisional.movix"
    )
    from movix.core._project_codec import project_from_bytes, project_to_bytes

    payload = project_to_bytes(project, target_context=document)
    reopened = project_from_bytes(payload, source_context=document)
    asset = reopened.get_asset("asset-1")
    assert asset.validation.state is MediaValidationState.FULL_SCAN_PENDING
    assert build_media_validation_requests(reopened, _scope())


def _incompatible_project():
    """A provisional Asset whose Clip only admitted unknown cadence.

    The source is a proven 25 fps file in a 30 fps Sequence, and the provisional
    record carries no declared header rate, so placement left ``conform=None``
    and a source window aligned to the 30 fps edit grid. That window is not
    representable on the proven 25 fps source grid.
    """

    from movix.core import (
        ConformPolicy,
        FrameRate,
        MediaValidationRecord,
        Time,
        TimeRange,
        TrackKind,
    )
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        local_media_target,
        probe_local_media,
    )
    from tests.core.support import make_empty_project as _empty

    quick = probe_local_media(FIXTURE, cadence_probe_mode=CadenceProbeMode.NONE)
    project = _empty(
        name="Incompatible", project_id="project-incompatible", edit_rate=FrameRate(30, 1)
    )
    asset = import_probed_asset(
        project,
        quick,
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target(FIXTURE),
    )
    from movix.core import Asset

    project._replace_asset(
        asset_id="asset-1",
        replacement=Asset(
            id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=asset.streams,
            expected_media_baseline=asset.expected_media_baseline,
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
            validation=MediaValidationRecord.pending(None),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id="track-v1",
        clip_id="clip-1",
        asset_id="asset-1",
        stream_id=asset.streams[0].id,
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time(4, 30)),
        conform=ConformPolicy.NONE,
    )
    return project


def test_incompatible_full_facts_are_a_typed_failure_not_a_partial_write() -> None:
    from movix.app import (
        MediaValidationDecisionCode,
        media_validation_failure_update,
    )
    from movix.core import MediaValidationFailure

    project = _incompatible_project()
    request = build_media_validation_requests(project, _scope())[0]
    before_asset = project.get_asset("asset-1")
    before_clip = project.timeline.tracks[0].items[0]
    decision = evaluate_media_validation_delivery(
        project,
        asset_id="asset-1",
        expected_baseline=before_asset.expected_media_baseline,
        delivery=_delivery(request, _observe(project)),
    )
    assert decision.code is MediaValidationDecisionCode.APPLY
    update = decision.update
    assert update is not None
    assert update.validation.state is MediaValidationState.FULL_SCAN_FAILED
    assert update.validation.failure is (
        MediaValidationFailure.VALIDATION_INCOMPATIBLE_WITH_EDITS
    )
    assert update.streams is None and update.expected_media_baseline is None

    session = _session(project)
    before = session.observe()
    result = apply_media_validation_update(session, update)
    assert result.status is ProjectEditStatus.COMMITTED
    after = session.observe()
    asset = after.project.get_asset("asset-1")
    assert asset.validation.state is MediaValidationState.FULL_SCAN_FAILED
    assert asset.validation.failure is (
        MediaValidationFailure.VALIDATION_INCOMPATIBLE_WITH_EDITS
    )
    # No partial write: Streams, baseline and the Clip are exactly as before.
    assert asset.streams == before_asset.streams
    assert asset.expected_media_baseline == before_asset.expected_media_baseline
    assert after.project.timeline.tracks[0].items[0] == before_clip
    assert after.state.project_revision == before.state.project_revision + 1
    assert after.editing.history.entry_count == before.editing.history.entry_count + 1


def test_incompatible_failure_keeps_the_same_failure_idempotent() -> None:
    from movix.app import media_validation_failure_update
    from movix.core import MediaValidationFailure

    project = _incompatible_project()
    request = build_media_validation_requests(project, _scope())[0]
    decision = evaluate_media_validation_delivery(
        project,
        asset_id="asset-1",
        expected_baseline=project.get_asset("asset-1").expected_media_baseline,
        delivery=_delivery(request, _observe(project)),
    )
    session = _session(project)
    apply_media_validation_update(session, decision.update)
    failed = session.observe().project
    assert media_validation_failure_update(
        failed,
        "asset-1",
        MediaValidationFailure.VALIDATION_INCOMPATIBLE_WITH_EDITS,
    ) is None
    # A verified Asset is never downgraded by a late rejection.
    verified = _provisional_project()
    verified._replace_asset(
        asset_id="asset-1",
        replacement=__import__("movix.core", fromlist=["Asset"]).Asset(
            id="asset-1",
            name="Camera",
            semantic_media_target=verified.get_asset("asset-1").semantic_media_target,
            streams=verified.get_asset("asset-1").streams,
            expected_media_baseline=verified.get_asset("asset-1").expected_media_baseline,
            confirmed_stream_ids=verified.get_asset("asset-1").confirmed_stream_ids,
            metadata=verified.get_asset("asset-1").metadata,
            validation=__import__(
                "movix.core", fromlist=["MediaValidationRecord"]
            ).MediaValidationRecord(),
        ),
    )
    assert media_validation_failure_update(
        verified,
        "asset-1",
        MediaValidationFailure.VALIDATION_INCOMPATIBLE_WITH_EDITS,
    ) is None


def test_retry_work_is_a_forced_full_scan_for_pending_and_failed() -> None:
    """Media Panel Retry is the only route that re-verifies failed media."""

    from movix.app import media_validation_retry_work
    from movix.core import Asset, MediaValidationFailure, MediaValidationRecord

    project = _provisional_project()
    pending = media_validation_retry_work(project, "asset-1", _scope())
    assert pending is not None
    assert pending.request.cadence_probe_mode is CadenceProbeMode.FULL_SCAN
    # An explicit Recheck must never reuse retained evidence or join a scan
    # that started before the user asked for it.
    assert pending.request.force_refresh is True

    # Automatic refresh only ever starts work for still-pending Assets.
    automatic = build_media_validation_requests(project, _scope())
    assert len(automatic) == 1
    assert automatic[0].force_refresh is False

    asset = project.get_asset("asset-1")
    project._replace_asset(
        asset_id="asset-1",
        replacement=Asset(
            id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=asset.streams,
            expected_media_baseline=asset.expected_media_baseline,
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
            validation=MediaValidationRecord.failed(
                MediaValidationFailure.CADENCE_EVIDENCE_INCOMPLETE,
                declared_frame_rate=None,
            ),
        ),
    )
    # A failed Asset is never rescanned automatically, but an explicit Retry
    # still re-runs the full verification from a forced physical scan.
    assert build_media_validation_requests(project, _scope()) == ()
    failed = media_validation_retry_work(project, "asset-1", _scope())
    assert failed is not None
    assert failed.request.force_refresh is True
    project._replace_asset(
        asset_id="asset-1",
        replacement=Asset(
            id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=asset.streams,
            expected_media_baseline=asset.expected_media_baseline,
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
            validation=MediaValidationRecord(),
        ),
    )
    assert media_validation_retry_work(project, "asset-1", _scope()) is None
