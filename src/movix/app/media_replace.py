"""Pure admission checks for the strict Media Replace product command."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import (
    Asset,
    AssetStream,
    AudioStream,
    ConformPolicy,
    ContainerStreamBinding,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    MediaClip,
    Project,
    StreamKind,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.media import (
    AssetObservedMedia,
    ExpectedAssetMediaBaselineView,
    ExpectedMediaLocation,
    MediaBaselineChanged,
    MediaBaselineComparison,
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


class MediaReplaceReasonCode(str, Enum):
    """Stable, user-facing admission reasons for one Replace attempt."""

    EVIDENCE_NOT_READY = "evidence_not_ready"
    EVIDENCE_SCOPE_STALE = "evidence_scope_stale"
    CANDIDATE_TARGET_MISMATCH = "candidate_target_mismatch"
    CANDIDATE_OBSERVATION_FAILED = "candidate_observation_failed"
    ASSET_NOT_FOUND = "asset_not_found"
    STREAM_BINDING_MISSING = "stream_binding_missing"
    STREAM_SET_MISMATCH = "stream_set_mismatch"
    STREAM_INDEX_MISMATCH = "stream_index_mismatch"
    STREAM_KIND_MISMATCH = "stream_kind_mismatch"
    STREAM_FORMAT_ID_MISMATCH = "stream_format_id_mismatch"
    CLIP_RANGE_MISMATCH = "clip_range_mismatch"
    AV_LINK_MISMATCH = "av_link_mismatch"


@dataclass(frozen=True, slots=True)
class MediaReplaceCheck:
    """Immutable result bound to one exact owner evidence delivery."""

    asset_id: str
    candidate_target: LocalSemanticMediaTarget
    delivery: MediaObservationBatchDelivery
    accepted: bool
    no_op: bool
    comparison: MediaBaselineComparison | None
    replacement_streams: tuple[AssetStream, ...] = ()
    replacement_baseline: ExpectedMediaBaseline | None = None
    reason_codes: tuple[MediaReplaceReasonCode, ...] = ()
    affected_stream_ids: tuple[str, ...] = ()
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
        if not isinstance(self.accepted, bool) or not isinstance(
            self.no_op,
            bool,
        ):
            raise TypeError("accepted and no_op must be booleans")
        if self.no_op and not self.accepted:
            raise ValueError("no_op checks must be accepted")
        if self.comparison is not None and not isinstance(
            self.comparison,
            (MediaBaselineChanged, MediaBaselineMatch, MediaBaselineUnverified),
        ):
            raise TypeError("comparison must be a MediaBaselineComparison")
        streams = tuple(self.replacement_streams)
        if any(
            not isinstance(value, (VideoStream, AudioStream))
            for value in streams
        ):
            raise TypeError(
                "replacement_streams must contain AssetStream values"
            )
        stream_ids = tuple(value.id for value in streams)
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("replacement_streams must contain unique stream IDs")
        object.__setattr__(self, "replacement_streams", streams)
        if self.replacement_baseline is not None and not isinstance(
            self.replacement_baseline,
            ExpectedMediaBaseline,
        ):
            raise TypeError(
                "replacement_baseline must be an ExpectedMediaBaseline or None"
            )
        if self.accepted:
            if not streams or self.replacement_baseline is None:
                raise ValueError(
                    "accepted checks require replacement streams and baseline"
                )
        elif streams or self.replacement_baseline is not None:
            raise ValueError("rejected checks cannot carry replacement values")
        codes = tuple(self.reason_codes)
        if any(not isinstance(code, MediaReplaceReasonCode) for code in codes):
            raise TypeError(
                "reason_codes must contain MediaReplaceReasonCode values"
            )
        if self.accepted and codes:
            raise ValueError("accepted checks cannot carry rejection reasons")
        if not self.accepted and not codes:
            raise ValueError("rejected checks must carry a reason")
        stream_ids = tuple(self.affected_stream_ids)
        if any(
            not isinstance(value, str) or not value for value in stream_ids
        ):
            raise TypeError("affected_stream_ids must contain non-empty strings")
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("affected_stream_ids must be unique")
        clip_ids = tuple(self.affected_clip_ids)
        if any(not isinstance(value, str) or not value for value in clip_ids):
            raise TypeError("affected_clip_ids must contain non-empty strings")
        if clip_ids != tuple(sorted(clip_ids)) or len(clip_ids) != len(set(clip_ids)):
            raise ValueError("affected_clip_ids must be sorted and unique")

    @property
    def impact_summary(self) -> tuple[str, ...]:
        """Return stable history/display impact tokens for this replacement."""

        return (
            self.asset_id,
            *self.affected_stream_ids,
            *self.affected_clip_ids,
            "preview",
            "export",
        )


def evaluate_media_replace_candidate(
    project: Project,
    *,
    asset_id: str,
    candidate_target: LocalSemanticMediaTarget,
    delivery: MediaObservationBatchDelivery,
    expected_scope: MediaObservationScope,
) -> MediaReplaceCheck:
    """Evaluate one strict replacement candidate without media I/O."""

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
            MediaReplaceReasonCode.ASSET_NOT_FOUND,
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

    observation = delivery.members[0].result
    if not isinstance(observation, AssetObservedMedia):
        return _rejected(
            asset_id,
            candidate_target,
            delivery,
            MediaReplaceReasonCode.CANDIDATE_OBSERVATION_FAILED,
        )

    comparison = compare_media_revision_signatures(
        _baseline_view(asset),
        observation,
        purpose=MediaComparisonPurpose.RELINK_CANDIDATE,
    )
    replacement_streams, structural_reasons = _replacement_streams(
        asset,
        observation.revision_signature,
    )
    clip_reasons, clip_ids = _clip_reasons(
        project,
        asset,
        replacement_streams,
    )
    av_reasons = _av_link_reasons(project, asset, replacement_streams)
    reasons = tuple(
        dict.fromkeys((*structural_reasons, *clip_reasons, *av_reasons))
    )
    affected_stream_ids = tuple(stream.id for stream in asset.streams)
    if reasons:
        return _rejected(
            asset_id,
            candidate_target,
            delivery,
            *reasons,
            comparison=comparison,
            affected_stream_ids=affected_stream_ids,
            affected_clip_ids=clip_ids,
        )

    no_op = (
        candidate_target == asset.semantic_media_target
        and asset.expected_media_baseline == observation.revision_signature
        and tuple(replacement_streams) == asset.streams
    )
    return MediaReplaceCheck(
        asset_id=asset_id,
        candidate_target=candidate_target,
        delivery=delivery,
        accepted=True,
        no_op=no_op,
        comparison=comparison,
        replacement_streams=replacement_streams,
        replacement_baseline=observation.revision_signature,
        affected_stream_ids=affected_stream_ids,
        affected_clip_ids=clip_ids,
    )


def _evidence_reason(
    *,
    asset_id: str,
    candidate_target: LocalSemanticMediaTarget,
    delivery: MediaObservationBatchDelivery,
    expected_scope: MediaObservationScope,
) -> MediaReplaceReasonCode | None:
    if delivery.request.scope != expected_scope:
        return MediaReplaceReasonCode.EVIDENCE_SCOPE_STALE
    if len(delivery.request.requests) != 1 or len(delivery.members) != 1:
        return MediaReplaceReasonCode.EVIDENCE_SCOPE_STALE
    request = delivery.request.requests[0]
    member = delivery.members[0]
    if request.asset_id != asset_id or member.request != request:
        return MediaReplaceReasonCode.EVIDENCE_SCOPE_STALE
    if request.target != candidate_target or request.location != _location(
        candidate_target
    ):
        return MediaReplaceReasonCode.CANDIDATE_TARGET_MISMATCH
    if delivery.lifecycle is not MediaObservationLifecycle.READY:
        if delivery.lifecycle is MediaObservationLifecycle.FAILED:
            return MediaReplaceReasonCode.CANDIDATE_OBSERVATION_FAILED
        return MediaReplaceReasonCode.EVIDENCE_NOT_READY
    if (
        member.lifecycle is not MediaObservationLifecycle.READY
        or member.evidence_id is None
        or delivery.revision is None
        or member.result is None
    ):
        return MediaReplaceReasonCode.EVIDENCE_NOT_READY
    return None


def _replacement_streams(
    asset: Asset,
    baseline: ExpectedMediaBaseline,
) -> tuple[tuple[AssetStream, ...], tuple[MediaReplaceReasonCode, ...]]:
    signatures = {
        value.container_stream_index: value
        for value in baseline.physical_streams
    }
    reasons: list[MediaReplaceReasonCode] = []
    bound_indexes: set[int] = set()
    for stream in asset.streams:
        binding = stream.binding
        if not isinstance(binding, ContainerStreamBinding):
            _append_once(reasons, MediaReplaceReasonCode.STREAM_BINDING_MISSING)
            continue
        bound_indexes.add(binding.container_stream_index)
        signature = signatures.get(binding.container_stream_index)
        if signature is None:
            _append_once(reasons, MediaReplaceReasonCode.STREAM_INDEX_MISMATCH)
            continue
        if signature.kind is not binding.kind:
            _append_once(reasons, MediaReplaceReasonCode.STREAM_KIND_MISMATCH)
        if (
            binding.format_stream_id is not None
            and signature.format_stream_id != binding.format_stream_id
        ):
            _append_once(reasons, MediaReplaceReasonCode.STREAM_FORMAT_ID_MISMATCH)
    if set(signatures) != bound_indexes:
        _append_once(reasons, MediaReplaceReasonCode.STREAM_SET_MISMATCH)
    if reasons:
        return (), tuple(reasons)

    values: list[AssetStream] = []
    for stream in asset.streams:
        binding = stream.binding
        assert isinstance(binding, ContainerStreamBinding)
        signature = signatures[binding.container_stream_index]
        if isinstance(stream, VideoStream):
            values.append(
                VideoStream(
                    id=stream.id,
                    duration=signature.duration,
                    frame_rate=signature.frame_rate,
                    metadata=stream.metadata,
                    presentation_offset=signature.presentation_offset,
                    frame_rate_mode=signature.frame_rate_mode,
                    display_transform=signature.display_transform,
                    binding=binding,
                )
            )
        else:
            values.append(
                AudioStream(
                    id=stream.id,
                    duration=signature.duration,
                    sample_rate=signature.sample_rate,
                    metadata=stream.metadata,
                    presentation_offset=signature.presentation_offset,
                    binding=binding,
                )
            )
    return tuple(values), ()


def _clip_reasons(
    project: Project,
    asset: Asset,
    replacement_streams: tuple[AssetStream, ...],
) -> tuple[tuple[MediaReplaceReasonCode, ...], tuple[str, ...]]:
    streams = {stream.id: stream for stream in replacement_streams}
    reasons: list[MediaReplaceReasonCode] = []
    clip_ids: list[str] = []
    edit_rate = project.sequence.program_settings.edit_rate
    for track in project.timeline.tracks:
        for item in track.items:
            if not isinstance(item, MediaClip) or item.asset_id != asset.id:
                continue
            clip_ids.append(item.id)
            stream = streams.get(item.stream_id)
            if stream is None:
                _append_once(
                    reasons,
                    MediaReplaceReasonCode.CLIP_RANGE_MISMATCH,
                )
                continue
            if isinstance(stream, VideoStream):
                if track.kind is not TrackKind.VIDEO:
                    _append_once(reasons, MediaReplaceReasonCode.CLIP_RANGE_MISMATCH)
                if not edit_rate.is_aligned(
                    item.timeline_range.start
                ) or not edit_rate.is_aligned(item.timeline_range.end):
                    _append_once(reasons, MediaReplaceReasonCode.CLIP_RANGE_MISMATCH)
                if stream.frame_rate is None:
                    if item.conform is not ConformPolicy.NONE:
                        _append_once(
                            reasons,
                            MediaReplaceReasonCode.CLIP_RANGE_MISMATCH,
                        )
                elif item.conform is ConformPolicy.NONE:
                    if not stream.frame_rate.is_compatible_with(edit_rate):
                        _append_once(
                            reasons,
                            MediaReplaceReasonCode.CLIP_RANGE_MISMATCH,
                        )
                    if not stream.frame_rate.is_aligned(
                        item.source_range.start
                    ) or not stream.frame_rate.is_aligned(
                        item.source_range.end
                    ):
                        _append_once(
                            reasons,
                            MediaReplaceReasonCode.CLIP_RANGE_MISMATCH,
                        )
            else:
                if (
                    track.kind is not TrackKind.AUDIO
                    or item.conform is not ConformPolicy.NONE
                ):
                    _append_once(
                        reasons,
                        MediaReplaceReasonCode.CLIP_RANGE_MISMATCH,
                    )
            if stream.duration is None or item.source_range.end > stream.duration:
                _append_once(reasons, MediaReplaceReasonCode.CLIP_RANGE_MISMATCH)
    return tuple(reasons), tuple(sorted(clip_ids))


def _av_link_reasons(
    project: Project,
    asset: Asset,
    replacement_streams: tuple[AssetStream, ...],
) -> tuple[MediaReplaceReasonCode, ...]:
    replacement_by_id = {stream.id: stream for stream in replacement_streams}
    reasons: list[MediaReplaceReasonCode] = []
    for link in project.timeline.av_clip_links:
        video_clip = project.timeline.get_item(link.video_clip_id)
        audio_clip = project.timeline.get_item(link.audio_clip_id)
        if not isinstance(video_clip, MediaClip) or not isinstance(
            audio_clip,
            MediaClip,
        ):
            continue
        if video_clip.asset_id != asset.id and audio_clip.asset_id != asset.id:
            continue
        video_stream = _stream_for_clip(project, video_clip, asset, replacement_by_id)
        audio_stream = _stream_for_clip(project, audio_clip, asset, replacement_by_id)
        if not isinstance(video_stream, VideoStream) or not isinstance(
            audio_stream,
            AudioStream,
        ):
            _append_once(reasons, MediaReplaceReasonCode.AV_LINK_MISMATCH)
            continue
        video_range = TimeRange(
            start=video_stream.presentation_offset + video_clip.source_range.start,
            duration=video_clip.source_range.duration,
        )
        audio_range = TimeRange(
            start=audio_stream.presentation_offset + audio_clip.source_range.start,
            duration=audio_clip.source_range.duration,
        )
        if video_range != audio_range:
            _append_once(reasons, MediaReplaceReasonCode.AV_LINK_MISMATCH)
    return tuple(reasons)


def _stream_for_clip(
    project: Project,
    clip: MediaClip,
    replaced_asset: Asset,
    replacement_by_id: dict[str, AssetStream],
) -> AssetStream:
    if clip.asset_id == replaced_asset.id:
        stream = replacement_by_id.get(clip.stream_id)
        if stream is not None:
            return stream
    asset = next(value for value in project.assets if value.id == clip.asset_id)
    return asset.get_stream(clip.stream_id)


def _baseline_view(asset: Asset) -> ExpectedAssetMediaBaselineView | None:
    baseline = asset.expected_media_baseline
    if baseline is None:
        return None
    return ExpectedAssetMediaBaselineView(
        asset.id,
        _expected_location(asset.semantic_media_target),
        baseline,
    )


def _expected_location(
    target: LocalSemanticMediaTarget,
) -> ExpectedMediaLocation:
    return ExpectedMediaLocation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )


def _location(target: LocalSemanticMediaTarget) -> MediaLocationObservation:
    return MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )


def _rejected(
    asset_id: str,
    candidate_target: LocalSemanticMediaTarget,
    delivery: MediaObservationBatchDelivery,
    *reason_codes: MediaReplaceReasonCode,
    comparison: MediaBaselineComparison | None = None,
    affected_stream_ids: tuple[str, ...] = (),
    affected_clip_ids: tuple[str, ...] = (),
) -> MediaReplaceCheck:
    return MediaReplaceCheck(
        asset_id=asset_id,
        candidate_target=candidate_target,
        delivery=delivery,
        accepted=False,
        no_op=False,
        comparison=comparison,
        reason_codes=tuple(dict.fromkeys(reason_codes)),
        affected_stream_ids=tuple(affected_stream_ids),
        affected_clip_ids=tuple(sorted(set(affected_clip_ids))),
    )


def _append_once(
    values: list[MediaReplaceReasonCode],
    value: MediaReplaceReasonCode,
) -> None:
    if value not in values:
        values.append(value)


__all__ = [
    "MediaReplaceCheck",
    "MediaReplaceReasonCode",
    "evaluate_media_replace_candidate",
]
