"""Pure admission checks for the strict Media Relink product command."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import (
    Asset,
    AudioStream,
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    Project,
    StreamKind,
    VideoStream,
)
from movix.media import (
    AssetObservedMedia,
    ExpectedAssetMediaBaselineView,
    ExpectedMediaLocation,
    MediaBaselineChanged,
    MediaBaselineComparison,
    MediaBaselineMismatchCode,
    MediaBaselineMatch,
    MediaBaselineUnverified,
    MediaComparisonPurpose,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationLifecycle,
    MediaObservationScope,
    MediaUriKind,
    compare_media_revision_signatures,
)


class MediaRelinkReasonCode(str, Enum):
    """Stable, user-facing admission reasons for one Relink attempt."""

    EVIDENCE_NOT_READY = "evidence_not_ready"
    EVIDENCE_SCOPE_STALE = "evidence_scope_stale"
    CANDIDATE_TARGET_MISMATCH = "candidate_target_mismatch"
    CANDIDATE_OBSERVATION_FAILED = "candidate_observation_failed"
    ASSET_NOT_FOUND = "asset_not_found"
    STREAM_BINDING_MISSING = "stream_binding_missing"
    STREAM_INDEX_MISMATCH = "stream_index_mismatch"
    STREAM_KIND_MISMATCH = "stream_kind_mismatch"
    STREAM_FORMAT_ID_MISMATCH = "stream_format_id_mismatch"
    STREAM_FACT_MISMATCH = "stream_fact_mismatch"
    CLIP_RANGE_MISMATCH = "clip_range_mismatch"
    BASELINE_CONTENT_IDENTITY_CHANGED = "baseline_content_identity_changed"
    BASELINE_FILE_REVISION_CHANGED = "baseline_file_revision_changed"
    BASELINE_STREAM_SET_CHANGED = "baseline_stream_set_changed"
    BASELINE_STREAM_FACT_CHANGED = "baseline_stream_fact_changed"
    LOCATION_DIFFERENCE_REQUIRED = "location_difference_required"


@dataclass(frozen=True, slots=True)
class MediaRelinkCheck:
    """Immutable result bound to one exact owner evidence delivery."""

    asset_id: str
    candidate_target: LocalSemanticMediaTarget
    delivery: MediaObservationBatchDelivery
    accepted: bool
    no_op: bool
    comparison: MediaBaselineComparison | None
    reason_codes: tuple[MediaRelinkReasonCode, ...] = ()
    affected_clip_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id.strip():
            raise ValueError("asset_id must be a non-empty string")
        if not isinstance(self.candidate_target, LocalSemanticMediaTarget):
            raise TypeError(
                "candidate_target must be a LocalSemanticMediaTarget"
            )
        if not isinstance(self.delivery, MediaObservationBatchDelivery):
            raise TypeError(
                "delivery must be a MediaObservationBatchDelivery"
            )
        if not isinstance(self.accepted, bool) or not isinstance(self.no_op, bool):
            raise TypeError("accepted and no_op must be booleans")
        if self.no_op and not self.accepted:
            raise ValueError("no_op checks must be accepted")
        if self.comparison is not None and not isinstance(
            self.comparison,
            (MediaBaselineChanged, MediaBaselineMatch, MediaBaselineUnverified),
        ):
            raise TypeError("comparison must be a MediaBaselineComparison")
        codes = tuple(self.reason_codes)
        if any(not isinstance(code, MediaRelinkReasonCode) for code in codes):
            raise TypeError("reason_codes must contain MediaRelinkReasonCode values")
        if self.accepted and codes:
            raise ValueError("accepted checks cannot carry rejection reasons")
        if not self.accepted and not codes:
            raise ValueError("rejected checks must carry a reason")
        clip_ids = tuple(self.affected_clip_ids)
        if any(not isinstance(value, str) or not value for value in clip_ids):
            raise TypeError("affected_clip_ids must contain non-empty strings")
        if clip_ids != tuple(sorted(clip_ids)) or len(clip_ids) != len(set(clip_ids)):
            raise ValueError("affected_clip_ids must be sorted and unique")


def evaluate_media_relink_candidate(
    project: Project,
    *,
    asset_id: str,
    candidate_target: LocalSemanticMediaTarget,
    delivery: MediaObservationBatchDelivery,
    expected_scope: MediaObservationScope,
) -> MediaRelinkCheck:
    """Evaluate one strict candidate without performing media I/O."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(asset_id, str) or not asset_id.strip():
        raise ValueError("asset_id must be a non-empty string")
    if not isinstance(candidate_target, LocalSemanticMediaTarget):
        raise TypeError("candidate_target must be a LocalSemanticMediaTarget")
    if not isinstance(delivery, MediaObservationBatchDelivery):
        raise TypeError("delivery must be a MediaObservationBatchDelivery")
    if not isinstance(expected_scope, MediaObservationScope):
        raise TypeError("expected_scope must be a MediaObservationScope")

    asset = next((value for value in project.assets if value.id == asset_id), None)
    if asset is None:
        return _rejected(
            asset_id,
            candidate_target,
            delivery,
            MediaRelinkReasonCode.ASSET_NOT_FOUND,
        )

    evidence_reason = _evidence_reason(
        asset_id=asset_id,
        candidate_target=candidate_target,
        delivery=delivery,
        expected_scope=expected_scope,
    )
    if evidence_reason is not None:
        return _rejected(
            asset_id,
            candidate_target,
            delivery,
            evidence_reason,
        )

    member = delivery.members[0]
    observation = member.result
    if not isinstance(observation, AssetObservedMedia):
        return _rejected(
            asset_id,
            candidate_target,
            delivery,
            MediaRelinkReasonCode.CANDIDATE_OBSERVATION_FAILED,
        )

    comparison = compare_media_revision_signatures(
        _baseline_view(asset),
        observation,
        purpose=MediaComparisonPurpose.RELINK_CANDIDATE,
    )
    structural_reasons, clip_ids = _structural_reasons(project, asset, observation)
    baseline_reasons = _baseline_reasons(
        asset,
        candidate_target,
        comparison,
    )
    all_reasons = tuple(dict.fromkeys((*structural_reasons, *baseline_reasons)))
    if all_reasons:
        return _rejected(
            asset_id,
            candidate_target,
            delivery,
            *all_reasons,
            comparison=comparison,
            affected_clip_ids=clip_ids,
        )

    return MediaRelinkCheck(
        asset_id=asset_id,
        candidate_target=candidate_target,
        delivery=delivery,
        accepted=True,
        no_op=candidate_target == asset.semantic_media_target,
        comparison=comparison,
        affected_clip_ids=clip_ids,
    )


def _evidence_reason(
    *,
    asset_id: str,
    candidate_target: LocalSemanticMediaTarget,
    delivery: MediaObservationBatchDelivery,
    expected_scope: MediaObservationScope,
) -> MediaRelinkReasonCode | None:
    if delivery.request.scope != expected_scope:
        return MediaRelinkReasonCode.EVIDENCE_SCOPE_STALE
    if len(delivery.request.requests) != 1 or len(delivery.members) != 1:
        return MediaRelinkReasonCode.EVIDENCE_SCOPE_STALE
    request = delivery.request.requests[0]
    member = delivery.members[0]
    if request.asset_id != asset_id or member.request != request:
        return MediaRelinkReasonCode.EVIDENCE_SCOPE_STALE
    if request.target != candidate_target:
        return MediaRelinkReasonCode.CANDIDATE_TARGET_MISMATCH
    if request.location != _observation_location_for_target(candidate_target):
        return MediaRelinkReasonCode.CANDIDATE_TARGET_MISMATCH
    if delivery.lifecycle is not MediaObservationLifecycle.READY:
        if delivery.lifecycle is MediaObservationLifecycle.FAILED:
            return MediaRelinkReasonCode.CANDIDATE_OBSERVATION_FAILED
        return MediaRelinkReasonCode.EVIDENCE_NOT_READY
    if (
        member.lifecycle is not MediaObservationLifecycle.READY
        or member.evidence_id is None
        or delivery.revision is None
        or member.result is None
    ):
        return MediaRelinkReasonCode.EVIDENCE_NOT_READY
    return None


def _structural_reasons(
    project: Project,
    asset: Asset,
    observation: AssetObservedMedia,
) -> tuple[tuple[MediaRelinkReasonCode, ...], tuple[str, ...]]:
    signatures = {
        value.container_stream_index: value
        for value in observation.revision_signature.physical_streams
    }
    reasons: list[MediaRelinkReasonCode] = []
    for stream in asset.streams:
        binding = stream.binding
        if not isinstance(binding, ContainerStreamBinding):
            _append_once(reasons, MediaRelinkReasonCode.STREAM_BINDING_MISSING)
            continue
        signature = signatures.get(binding.container_stream_index)
        if signature is None:
            _append_once(reasons, MediaRelinkReasonCode.STREAM_INDEX_MISMATCH)
            continue
        if signature.kind is not binding.kind:
            _append_once(reasons, MediaRelinkReasonCode.STREAM_KIND_MISMATCH)
        if (
            binding.format_stream_id is not None
            and signature.format_stream_id != binding.format_stream_id
        ):
            _append_once(reasons, MediaRelinkReasonCode.STREAM_FORMAT_ID_MISMATCH)
        if not _stream_facts_match(stream, signature):
            _append_once(reasons, MediaRelinkReasonCode.STREAM_FACT_MISMATCH)

    clip_ids: list[str] = []
    for clip_id, stream_id, source_range in _iter_asset_media(project, asset):
        clip_ids.append(clip_id)
        stream = next(
            (value for value in asset.streams if value.id == stream_id),
            None,
        )
        binding = None if stream is None else stream.binding
        signature = (
            None
            if not isinstance(binding, ContainerStreamBinding)
            else signatures.get(binding.container_stream_index)
        )
        if signature is None or signature.duration is None:
            _append_once(reasons, MediaRelinkReasonCode.CLIP_RANGE_MISMATCH)
        elif source_range.end > signature.duration:
            _append_once(reasons, MediaRelinkReasonCode.CLIP_RANGE_MISMATCH)
    return tuple(reasons), tuple(sorted(set(clip_ids)))


def _iter_asset_media(project, asset):
    """Yield ``(clip_id, stream_id, source_range)`` for every Element reference."""

    for track in project.timeline.tracks:
        for item in track.items:
            for element in item.elements:
                if getattr(element, "asset_id", None) == asset.id:
                    yield item.id, element.stream_id, element.source_range


def _stream_facts_match(stream: object, signature: object) -> bool:
    if not isinstance(stream, (VideoStream, AudioStream)):
        return False
    if stream.duration is not None and stream.duration != signature.duration:
        return False
    if stream.presentation_offset != signature.presentation_offset:
        return False
    if isinstance(stream, VideoStream):
        return (
            signature.kind is StreamKind.VIDEO
            and stream.frame_rate_mode == signature.frame_rate_mode
            and stream.frame_rate == signature.frame_rate
            and stream.display_transform == signature.display_transform
        )
    return (
        signature.kind is StreamKind.AUDIO
        and stream.sample_rate == signature.sample_rate
    )


def _baseline_view(asset: Asset) -> ExpectedAssetMediaBaselineView | None:
    baseline = asset.expected_media_baseline
    if baseline is None:
        return None
    return ExpectedAssetMediaBaselineView(
        asset.id,
        _location_for_target(asset.semantic_media_target),
        baseline,
    )


def _baseline_reasons(
    asset: Asset,
    candidate_target: LocalSemanticMediaTarget,
    comparison: MediaBaselineComparison | None,
) -> tuple[MediaRelinkReasonCode, ...]:
    if asset.expected_media_baseline is None:
        return () if isinstance(comparison, MediaBaselineUnverified) else (
            MediaRelinkReasonCode.CANDIDATE_OBSERVATION_FAILED,
        )
    if candidate_target == asset.semantic_media_target:
        if isinstance(comparison, MediaBaselineMatch):
            return ()
        return _mismatch_reasons(comparison)
    if isinstance(comparison, MediaBaselineChanged) and comparison.mismatches == (
        MediaBaselineMismatchCode.LOCATION_EXPECTATION_CHANGED,
    ):
        return ()
    if isinstance(comparison, MediaBaselineChanged):
        return _mismatch_reasons(comparison)
    return (MediaRelinkReasonCode.LOCATION_DIFFERENCE_REQUIRED,)


def _mismatch_reasons(
    comparison: MediaBaselineComparison | None,
) -> tuple[MediaRelinkReasonCode, ...]:
    if not isinstance(comparison, MediaBaselineChanged):
        return (MediaRelinkReasonCode.LOCATION_DIFFERENCE_REQUIRED,)
    mapping = {
        "content_identity_changed": (
            MediaRelinkReasonCode.BASELINE_CONTENT_IDENTITY_CHANGED
        ),
        "file_revision_changed": (
            MediaRelinkReasonCode.BASELINE_FILE_REVISION_CHANGED
        ),
        "stream_set_changed": MediaRelinkReasonCode.BASELINE_STREAM_SET_CHANGED,
        "stream_fact_changed": MediaRelinkReasonCode.BASELINE_STREAM_FACT_CHANGED,
    }
    values = tuple(
        mapping[code.value]
        for code in comparison.mismatches
        if code.value in mapping
    )
    return values or (MediaRelinkReasonCode.LOCATION_DIFFERENCE_REQUIRED,)


def _location_for_target(target: LocalSemanticMediaTarget) -> ExpectedMediaLocation:
    return ExpectedMediaLocation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )


def _observation_location_for_target(
    target: LocalSemanticMediaTarget,
) -> MediaLocationObservation:
    return MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )


def _rejected(
    asset_id: str,
    candidate_target: LocalSemanticMediaTarget,
    delivery: MediaObservationBatchDelivery,
    *reason_codes: MediaRelinkReasonCode,
    comparison: MediaBaselineComparison | None = None,
    affected_clip_ids: tuple[str, ...] = (),
) -> MediaRelinkCheck:
    return MediaRelinkCheck(
        asset_id=asset_id,
        candidate_target=candidate_target,
        delivery=delivery,
        accepted=False,
        no_op=False,
        comparison=comparison,
        reason_codes=tuple(dict.fromkeys(reason_codes)),
        affected_clip_ids=tuple(sorted(set(affected_clip_ids))),
    )


def _append_once(
    values: list[MediaRelinkReasonCode],
    value: MediaRelinkReasonCode,
) -> None:
    if value not in values:
        values.append(value)


__all__ = [
    "MediaRelinkCheck",
    "MediaRelinkReasonCode",
    "evaluate_media_relink_candidate",
]
