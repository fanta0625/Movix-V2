"""Fresh source checks stay scoped and leave the engineering graph intact."""

from dataclasses import replace
from fractions import Fraction

import pytest

from movix.app._transition_inspection import _CutAlignment
from movix.app._transition_media_inspection import (
    _inspect_transition_media, _transition_media_request,
)
from movix.core import (
    Asset, ContainerStreamBinding, FrameRate, PhysicalStreamSignature,
    Project, StreamKind, Time, VideoStream, create_project_semantic_snapshot,
)
from movix.media import (
    AssetObservedMedia, MediaObservationBatchDelivery,
    MediaObservationDelivery, MediaObservationLifecycle, MediaObservationScope,
)
from tests.app.test_transition_inspection import _cut_project
from tests.preflight.expected_media_support import expected_media_baseline


def _bound_project(**options: object) -> Project:
    project = _cut_project(**options)
    for asset in project.assets:
        stream = asset.get_stream("video")
        project._replace_asset(asset_id=asset.id, replacement=Asset(
            id=asset.id, name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=(VideoStream(
                id=stream.id, duration=stream.duration,
                frame_rate=stream.frame_rate,
                presentation_offset=stream.presentation_offset,
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),),
            confirmed_stream_ids=("video",),
        ))
    return project


def _scope(project: Project) -> MediaObservationScope:
    return MediaObservationScope(
        "tab", "session", "runtime", 0, project.id, 0, "context", 0,
    )


def _delivery(
    project: Project, request: object,
) -> MediaObservationBatchDelivery:
    members = []
    for index, item in enumerate(request.requests):
        stream = project.get_asset(item.asset_id).get_stream("video")
        signature = PhysicalStreamSignature(
            0, 11, StreamKind.VIDEO, Fraction(1, 12800), Time.zero(),
            stream.presentation_offset, stream.duration,
            stream.frame_rate_mode, stream.frame_rate, stream.display_transform,
            32, 24, Fraction(1), None,
        )
        baseline = replace(
            expected_media_baseline(), physical_streams=(signature,),
        )
        observation = AssetObservedMedia(item.asset_id, item.location, baseline)
        members.append(MediaObservationDelivery(
            f"child-{index}", item, item.work_key,
            MediaObservationLifecycle.READY, f"evidence-{index}",
            f"evidence-set-{index}", index, observation,
        ))
    return MediaObservationBatchDelivery(
        "batch", request, MediaObservationLifecycle.READY, "batch-set", 0,
        tuple(members),
    )


def _check(project: Project, delivery: object, *, duration: int = 5):
    return _inspect_transition_media(
        project, ("clip-0",), duration, _CutAlignment.CENTER,
        scope=_scope(project), delivery=delivery,
    )


def test_fresh_unverified_sources_keep_label_and_exact_bounds() -> None:
    project = _bound_project(rate=FrameRate(30000, 1001))
    before = create_project_semantic_snapshot(project)
    request = _transition_media_request(project, ("clip-0",), _scope(project))
    result = _check(project, _delivery(project, request))
    assert result.reason is None and result.unverified
    assert result.inspection.maximum_frames == 41
    assert result.inspection.left_required_frames == 3
    assert create_project_semantic_snapshot(project) == before


@pytest.mark.parametrize(
    ("state", "reason"),
    [
        ("full_scan_pending", "media_validation_pending"),
        ("full_scan_failed", "media_validation_failed"),
    ],
)
def test_provisional_media_blocks_exact_transition_handles(
    state: str, reason: str,
) -> None:
    from movix.core import (
        MediaValidationFailure,
        MediaValidationRecord,
        MediaValidationState,
    )

    project = _bound_project()
    record = (
        MediaValidationRecord(MediaValidationState.FULL_SCAN_PENDING)
        if state == "full_scan_pending"
        else MediaValidationRecord.failed(
            MediaValidationFailure.MEDIA_PROBE_FAILED
        )
    )
    for asset in project.assets:
        stream = asset.get_stream("video")
        project._replace_asset(asset_id=asset.id, replacement=Asset(
            id=asset.id,
            name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=(VideoStream(
                id=stream.id,
                duration=stream.duration,
                presentation_offset=stream.presentation_offset,
                binding=stream.binding,
            ),),
            expected_media_baseline=asset.expected_media_baseline,
            confirmed_stream_ids=asset.confirmed_stream_ids,
            metadata=asset.metadata,
            media_bin_id=asset.media_bin_id,
            user_metadata=asset.user_metadata,
            validation=record,
        ))
    request = _transition_media_request(project, ("clip-0",), _scope(project))
    result = _check(project, _delivery(project, request))
    assert result.reason == reason


def test_fresh_bounds_do_not_shorten_an_excess_request() -> None:
    project = _bound_project()
    request = _transition_media_request(project, ("clip-0",), _scope(project))
    result = _check(project, _delivery(project, request), duration=42)
    assert result.reason == "insufficient_handles"
    assert result.inspection.requested_range.duration == Time.frames(
        42, FrameRate(25),
    )


@pytest.mark.parametrize("field,value,reason", [
    ("format_stream_id", 12, "binding_mismatch"),
    ("container_stream_index", 1, "binding_mismatch"),
    ("duration", Time.seconds(99), "stream_facts_changed"),
    ("duration", None, "stream_facts_changed"),
    ("presentation_offset", Time.seconds(1), "stream_facts_changed"),
    ("frame_rate", FrameRate(24), "stream_facts_changed"),
])
def test_changed_stream_is_rejected(
    field: str, value: object, reason: str,
) -> None:
    project = _bound_project()
    request = _transition_media_request(project, ("clip-0",), _scope(project))
    delivery = _delivery(project, request)
    member = delivery.members[0]
    signature = member.result.revision_signature
    changed = replace(signature.physical_streams[0], **{field: value})
    observation = replace(member.result, revision_signature=replace(
        signature, physical_streams=(changed,),
    ))
    delivery = replace(delivery, members=(
        replace(member, result=observation), delivery.members[1],
    ))
    assert _check(project, delivery).reason == reason


@pytest.mark.parametrize("field,value", [
    ("project_revision", 1), ("source_context_revision", 1),
    ("tab_id", "other-tab"), ("runtime_generation", 1),
])
def test_other_scope_is_rejected(field: str, value: object) -> None:
    project = _bound_project()
    scope = replace(_scope(project), **{field: value})
    request = _transition_media_request(project, ("clip-0",), scope)
    assert _check(project, _delivery(project, request)).reason == "stale"


def test_changed_saved_baseline_blocks_inspection() -> None:
    project = _bound_project()
    request = _transition_media_request(project, ("clip-0",), _scope(project))
    delivery = _delivery(project, request)
    for asset, member in zip(project.assets, delivery.members, strict=True):
        project._replace_asset(asset_id=asset.id, replacement=Asset(
            id=asset.id, name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=asset.streams,
            confirmed_stream_ids=asset.confirmed_stream_ids,
            expected_media_baseline=replace(
                member.result.revision_signature, size_bytes=999,
            ),
        ))
    assert _check(project, delivery).reason == "changed"


def test_checked_baselines_do_not_get_unverified_label() -> None:
    project = _bound_project()
    request = _transition_media_request(project, ("clip-0",), _scope(project))
    delivery = _delivery(project, request)
    for asset, member in zip(project.assets, delivery.members, strict=True):
        project._replace_asset(asset_id=asset.id, replacement=Asset(
            id=asset.id, name=asset.name,
            semantic_media_target=asset.semantic_media_target,
            streams=asset.streams,
            confirmed_stream_ids=asset.confirmed_stream_ids,
            expected_media_baseline=member.result.revision_signature,
        ))
    result = _check(project, delivery)
    assert result.reason is None and not result.unverified


@pytest.mark.parametrize("actual_duration", [Time.seconds(10), None])
def test_unknown_declared_duration_uses_only_current_observed_duration(
    actual_duration: Time | None,
) -> None:
    project = _bound_project(unknown_duration=True)
    before = create_project_semantic_snapshot(project)
    request = _transition_media_request(project, ("clip-0",), _scope(project))
    delivery = _delivery(project, request)
    members = []
    for member in delivery.members:
        baseline = member.result.revision_signature
        signature = replace(
            baseline.physical_streams[0], duration=actual_duration,
        )
        members.append(replace(member, result=replace(
            member.result, revision_signature=replace(
                baseline, physical_streams=(signature,),
            ),
        )))
    result = _check(project, replace(delivery, members=tuple(members)))
    assert result.reason == (
        None if actual_duration is not None else "source_duration_unknown"
    )
    assert create_project_semantic_snapshot(project) == before


def test_member_from_another_scope_does_not_pass_as_fresh() -> None:
    project = _bound_project()
    request = _transition_media_request(project, ("clip-0",), _scope(project))
    delivery = _delivery(project, request)
    first = delivery.members[0]
    first = replace(first, request=replace(
        first.request, scope=replace(first.request.scope, project_revision=1),
    ))
    result = _check(project, replace(
        delivery, members=(first, delivery.members[1]),
    ))
    assert result.reason == "stale"
