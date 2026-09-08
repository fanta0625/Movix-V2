"""Pure admission checks for strict existing-Asset Stream Reselect."""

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


class MediaStreamReselectReasonCode(str, Enum):
    """Stable admission reasons for one strict Stream Reselect attempt."""

    EVIDENCE_NOT_READY = "evidence_not_ready"
    EVIDENCE_SCOPE_STALE = "evidence_scope_stale"
    CANDIDATE_TARGET_MISMATCH = "candidate_target_mismatch"
    CANDIDATE_OBSERVATION_FAILED = "candidate_observation_failed"
    ASSET_NOT_FOUND = "asset_not_found"
    STREAM_SELECTION_REQUIRED = "stream_selection_required"
    STREAM_SELECTION_UNKNOWN = "stream_selection_unknown"
    STREAM_SELECTION_DUPLICATE = "stream_selection_duplicate"
    STREAM_SET_MISMATCH = "stream_set_mismatch"
    STREAM_KIND_MISMATCH = "stream_kind_mismatch"
    BASELINE_CHANGED = "baseline_changed"
    CLIP_RANGE_MISMATCH = "clip_range_mismatch"
    CONFIRMED_STREAM_REFERENCED = "confirmed_stream_referenced"
    AV_LINK_MISMATCH = "av_link_mismatch"


@dataclass(frozen=True, slots=True)
class MediaStreamSelection:
    """One explicit mapping from a Core Stream to a physical stream index."""

    core_stream_id: str
    container_stream_index: int

    def __post_init__(self) -> None:
        if not isinstance(self.core_stream_id, str) or not self.core_stream_id:
            raise ValueError("core_stream_id must be a non-empty string")
        if (
            isinstance(self.container_stream_index, bool)
            or not isinstance(self.container_stream_index, int)
            or self.container_stream_index < 0
        ):
            raise ValueError(
                "container_stream_index must be a non-negative integer"
            )


@dataclass(frozen=True, slots=True)
class MediaStreamReselectCheck:
    """Immutable result bound to explicit intent and one owner delivery."""

    asset_id: str
    stream_selections: tuple[MediaStreamSelection, ...]
    confirmed_stream_ids: tuple[str, ...]
    delivery: MediaObservationBatchDelivery
    accepted: bool
    no_op: bool
    comparison: MediaBaselineComparison | None
    reselected_streams: tuple[AssetStream, ...] = ()
    updated_expected_media_baseline: ExpectedMediaBaseline | None = None
    reason_codes: tuple[MediaStreamReselectReasonCode, ...] = ()
    affected_stream_ids: tuple[str, ...] = ()
    affected_clip_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.asset_id, str) or not self.asset_id:
            raise ValueError("asset_id must be a non-empty string")
        selections = tuple(self.stream_selections)
        if any(not isinstance(value, MediaStreamSelection) for value in selections):
            raise TypeError(
                "stream_selections must contain MediaStreamSelection values"
            )
        if len({value.core_stream_id for value in selections}) != len(selections):
            raise ValueError("stream_selections must contain unique Core IDs")
        object.__setattr__(self, "stream_selections", selections)
        confirmed = tuple(self.confirmed_stream_ids)
        if not confirmed or any(
            not isinstance(value, str) or not value for value in confirmed
        ):
            raise ValueError(
                "confirmed_stream_ids must contain at least one non-empty ID"
            )
        if len(set(confirmed)) != len(confirmed):
            raise ValueError("confirmed_stream_ids must be unique")
        object.__setattr__(self, "confirmed_stream_ids", confirmed)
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
        streams = tuple(self.reselected_streams)
        if any(
            not isinstance(value, (VideoStream, AudioStream))
            for value in streams
        ):
            raise TypeError(
                "reselected_streams must contain AssetStream values"
            )
        stream_ids = tuple(value.id for value in streams)
        if len(stream_ids) != len(set(stream_ids)):
            raise ValueError("reselected_streams must contain unique stream IDs")
        object.__setattr__(self, "reselected_streams", streams)
        if self.updated_expected_media_baseline is not None and not isinstance(
            self.updated_expected_media_baseline,
            ExpectedMediaBaseline,
        ):
            raise TypeError(
                "updated_expected_media_baseline must be an ExpectedMediaBaseline or None"
            )
        if self.accepted and not streams:
            raise ValueError("accepted checks require reselected streams")
        if not self.accepted and (
            streams or self.updated_expected_media_baseline is not None
        ):
            raise ValueError("rejected checks cannot carry replacement values")
        reasons = tuple(self.reason_codes)
        if any(
            not isinstance(value, MediaStreamReselectReasonCode)
            for value in reasons
        ):
            raise TypeError(
                "reason_codes must contain MediaStreamReselectReasonCode values"
            )
        if self.accepted and reasons:
            raise ValueError("accepted checks cannot carry rejection reasons")
        if not self.accepted and not reasons:
            raise ValueError("rejected checks must carry a reason")
        affected_stream_ids = tuple(self.affected_stream_ids)
        if any(
            not isinstance(value, str) or not value
            for value in affected_stream_ids
        ):
            raise TypeError("affected_stream_ids must contain non-empty strings")
        if len(set(affected_stream_ids)) != len(affected_stream_ids):
            raise ValueError("affected_stream_ids must be unique")
        affected_clip_ids = tuple(self.affected_clip_ids)
        if any(
            not isinstance(value, str) or not value
            for value in affected_clip_ids
        ):
            raise TypeError("affected_clip_ids must contain non-empty strings")
        if affected_clip_ids != tuple(sorted(affected_clip_ids)) or len(
            set(affected_clip_ids)
        ) != len(affected_clip_ids):
            raise ValueError("affected_clip_ids must be sorted and unique")

    @property
    def impact_summary(self) -> tuple[str, ...]:
        """Return stable history/display impact tokens for this reselect."""

        return (
            self.asset_id,
            *self.affected_stream_ids,
            *self.affected_clip_ids,
            "preview",
            "export",
        )


def evaluate_media_stream_reselect_candidate(
    project: Project,
    *,
    asset_id: str,
    stream_selections: tuple[MediaStreamSelection, ...],
    confirmed_stream_ids: tuple[str, ...],
    delivery: MediaObservationBatchDelivery,
    expected_scope: MediaObservationScope,
) -> MediaStreamReselectCheck:
    """Evaluate explicit Stream Reselect intent against fresh full evidence."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(asset_id, str) or not asset_id:
        raise ValueError("asset_id must be a non-empty string")
    if not isinstance(stream_selections, tuple):
        raise TypeError("stream_selections must be a tuple")
    if not isinstance(confirmed_stream_ids, tuple):
        raise TypeError("confirmed_stream_ids must be a tuple")
    if not isinstance(delivery, MediaObservationBatchDelivery):
        raise TypeError("delivery must be a MediaObservationBatchDelivery")
    if not isinstance(expected_scope, MediaObservationScope):
        raise TypeError("expected_scope must be a MediaObservationScope")

    asset = next((value for value in project.assets if value.id == asset_id), None)
    if asset is None:
        return _rejected(
            asset_id,
            stream_selections,
            confirmed_stream_ids,
            delivery,
            MediaStreamReselectReasonCode.ASSET_NOT_FOUND,
        )

    evidence_reason = _evidence_reason(
        asset=asset,
        delivery=delivery,
        expected_scope=expected_scope,
    )
    if evidence_reason is not None:
        return _rejected(
            asset_id,
            stream_selections,
            confirmed_stream_ids,
            delivery,
            evidence_reason,
        )

    observation = delivery.members[0].result
    if not isinstance(observation, AssetObservedMedia):
        return _rejected(
            asset_id,
            stream_selections,
            confirmed_stream_ids,
            delivery,
            MediaStreamReselectReasonCode.CANDIDATE_OBSERVATION_FAILED,
        )

    comparison = compare_media_revision_signatures(
        _baseline_view(asset),
        observation,
        purpose=MediaComparisonPurpose.CONSUMPTION,
    )
    reselected_streams, selection_reasons = _reselected_streams(
        asset,
        stream_selections,
        observation.revision_signature,
    )
    canonical_confirmed, confirmed_reasons = _confirmed_streams(
        asset,
        confirmed_stream_ids,
    )
    clip_reasons, clip_ids = _clip_reasons(
        project,
        asset,
        reselected_streams,
        set(canonical_confirmed),
    )
    av_reasons = _av_link_reasons(project, asset, reselected_streams)
    baseline_reasons = (
        (MediaStreamReselectReasonCode.BASELINE_CHANGED,)
        if isinstance(comparison, MediaBaselineChanged)
        else ()
    )
    reasons = tuple(
        dict.fromkeys(
            (
                *baseline_reasons,
                *selection_reasons,
                *confirmed_reasons,
                *clip_reasons,
                *av_reasons,
            )
        )
    )
    affected_stream_ids = tuple(stream.id for stream in asset.streams)
    updated_baseline = asset.expected_media_baseline
    if reasons:
        return _rejected(
            asset_id,
            stream_selections,
            confirmed_stream_ids,
            delivery,
            *reasons,
            comparison=comparison,
            affected_stream_ids=affected_stream_ids,
            affected_clip_ids=clip_ids,
        )

    no_op = (
        tuple(reselected_streams) == asset.streams
        and canonical_confirmed == asset.confirmed_stream_ids
        and updated_baseline == asset.expected_media_baseline
    )
    return MediaStreamReselectCheck(
        asset_id=asset_id,
        stream_selections=_canonical_selections(asset, stream_selections),
        confirmed_stream_ids=canonical_confirmed,
        delivery=delivery,
        accepted=True,
        no_op=no_op,
        comparison=comparison,
        reselected_streams=reselected_streams,
        updated_expected_media_baseline=updated_baseline,
        affected_stream_ids=affected_stream_ids,
        affected_clip_ids=clip_ids,
    )


def _evidence_reason(
    *,
    asset: Asset,
    delivery: MediaObservationBatchDelivery,
    expected_scope: MediaObservationScope,
) -> MediaStreamReselectReasonCode | None:
    if delivery.request.scope != expected_scope:
        return MediaStreamReselectReasonCode.EVIDENCE_SCOPE_STALE
    if len(delivery.request.requests) != 1 or len(delivery.members) != 1:
        return MediaStreamReselectReasonCode.EVIDENCE_SCOPE_STALE
    request = delivery.request.requests[0]
    member = delivery.members[0]
    if request.asset_id != asset.id or member.request != request:
        return MediaStreamReselectReasonCode.EVIDENCE_SCOPE_STALE
    if request.target != asset.semantic_media_target or request.location != _location(
        asset.semantic_media_target
    ):
        return MediaStreamReselectReasonCode.CANDIDATE_TARGET_MISMATCH
    if delivery.lifecycle is not MediaObservationLifecycle.READY:
        if delivery.lifecycle is MediaObservationLifecycle.FAILED:
            return MediaStreamReselectReasonCode.CANDIDATE_OBSERVATION_FAILED
        return MediaStreamReselectReasonCode.EVIDENCE_NOT_READY
    if (
        member.lifecycle is not MediaObservationLifecycle.READY
        or member.evidence_id is None
        or delivery.revision is None
        or member.result is None
    ):
        return MediaStreamReselectReasonCode.EVIDENCE_NOT_READY
    return None


def _reselected_streams(
    asset: Asset,
    selections: tuple[MediaStreamSelection, ...],
    baseline: ExpectedMediaBaseline,
) -> tuple[tuple[AssetStream, ...], tuple[MediaStreamReselectReasonCode, ...]]:
    signatures = {
        value.container_stream_index: value
        for value in baseline.physical_streams
    }
    by_core_id = {value.core_stream_id: value for value in selections}
    reasons: list[MediaStreamReselectReasonCode] = []
    core_ids = {stream.id for stream in asset.streams}
    if len(selections) != len(asset.streams):
        _append_once(
            reasons,
            MediaStreamReselectReasonCode.STREAM_SELECTION_REQUIRED,
        )
    if set(by_core_id) != core_ids:
        _append_once(
            reasons,
            MediaStreamReselectReasonCode.STREAM_SELECTION_UNKNOWN,
        )
    indexes = tuple(value.container_stream_index for value in selections)
    if len(indexes) != len(set(indexes)):
        _append_once(
            reasons,
            MediaStreamReselectReasonCode.STREAM_SELECTION_DUPLICATE,
        )
    if set(indexes) != set(signatures):
        _append_once(
            reasons,
            MediaStreamReselectReasonCode.STREAM_SET_MISMATCH,
        )
    for stream in asset.streams:
        selection = by_core_id.get(stream.id)
        if selection is None:
            continue
        signature = signatures.get(selection.container_stream_index)
        if signature is None:
            continue
        if signature.kind is not stream.kind:
            _append_once(
                reasons,
                MediaStreamReselectReasonCode.STREAM_KIND_MISMATCH,
            )
    if reasons:
        return (), tuple(reasons)

    values: list[AssetStream] = []
    for stream in asset.streams:
        signature = signatures[by_core_id[stream.id].container_stream_index]
        binding = ContainerStreamBinding(
            signature.container_stream_index,
            signature.kind,
            signature.format_stream_id,
        )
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


def _confirmed_streams(
    asset: Asset,
    confirmed_stream_ids: tuple[str, ...],
) -> tuple[tuple[str, ...], tuple[MediaStreamReselectReasonCode, ...]]:
    current_ids = {stream.id for stream in asset.streams}
    if not confirmed_stream_ids or not set(confirmed_stream_ids).issubset(current_ids):
        return (), (MediaStreamReselectReasonCode.STREAM_SELECTION_REQUIRED,)
    return (
        tuple(stream.id for stream in asset.streams if stream.id in confirmed_stream_ids),
        (),
    )


def _canonical_selections(
    asset: Asset,
    selections: tuple[MediaStreamSelection, ...],
) -> tuple[MediaStreamSelection, ...]:
    by_id = {value.core_stream_id: value for value in selections}
    return tuple(by_id[stream.id] for stream in asset.streams)


def _clip_reasons(
    project: Project,
    asset: Asset,
    streams: tuple[AssetStream, ...],
    confirmed_stream_ids: set[str],
) -> tuple[tuple[MediaStreamReselectReasonCode, ...], tuple[str, ...]]:
    by_id = {stream.id: stream for stream in streams}
    reasons: list[MediaStreamReselectReasonCode] = []
    clip_ids: list[str] = []
    edit_rate = project.sequence.program_settings.edit_rate
    for track in project.timeline.tracks:
        for item in track.items:
            if not isinstance(item, MediaClip) or item.asset_id != asset.id:
                continue
            clip_ids.append(item.id)
            if item.stream_id not in confirmed_stream_ids:
                _append_once(
                    reasons,
                    MediaStreamReselectReasonCode.CONFIRMED_STREAM_REFERENCED,
                )
            stream = by_id.get(item.stream_id)
            if stream is None:
                _append_once(
                    reasons,
                    MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH,
                )
                continue
            if isinstance(stream, VideoStream):
                if track.kind is not TrackKind.VIDEO:
                    _append_once(
                        reasons,
                        MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH,
                    )
                if not edit_rate.is_aligned(
                    item.timeline_range.start
                ) or not edit_rate.is_aligned(item.timeline_range.end):
                    _append_once(
                        reasons,
                        MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH,
                    )
                if stream.frame_rate is None:
                    if item.conform is not ConformPolicy.NONE:
                        _append_once(
                            reasons,
                            MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH,
                        )
                elif item.conform is ConformPolicy.NONE:
                    if not stream.frame_rate.is_compatible_with(edit_rate):
                        _append_once(
                            reasons,
                            MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH,
                        )
                    if not stream.frame_rate.is_aligned(
                        item.source_range.start
                    ) or not stream.frame_rate.is_aligned(item.source_range.end):
                        _append_once(
                            reasons,
                            MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH,
                        )
            elif (
                track.kind is not TrackKind.AUDIO
                or item.conform is not ConformPolicy.NONE
            ):
                _append_once(
                    reasons,
                    MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH,
                )
            if stream.duration is None or item.source_range.end > stream.duration:
                _append_once(
                    reasons,
                    MediaStreamReselectReasonCode.CLIP_RANGE_MISMATCH,
                )
    return tuple(reasons), tuple(sorted(clip_ids))


def _av_link_reasons(
    project: Project,
    asset: Asset,
    streams: tuple[AssetStream, ...],
) -> tuple[MediaStreamReselectReasonCode, ...]:
    replacement_by_id = {stream.id: stream for stream in streams}
    reasons: list[MediaStreamReselectReasonCode] = []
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
        video_stream = _stream_for_clip(
            project,
            video_clip,
            asset,
            replacement_by_id,
        )
        audio_stream = _stream_for_clip(
            project,
            audio_clip,
            asset,
            replacement_by_id,
        )
        if not isinstance(video_stream, VideoStream) or not isinstance(
            audio_stream,
            AudioStream,
        ):
            _append_once(
                reasons,
                MediaStreamReselectReasonCode.AV_LINK_MISMATCH,
            )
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
            _append_once(
                reasons,
                MediaStreamReselectReasonCode.AV_LINK_MISMATCH,
            )
    return tuple(reasons)


def _stream_for_clip(
    project: Project,
    clip: MediaClip,
    reselected_asset: Asset,
    reselected_by_id: dict[str, AssetStream],
) -> AssetStream:
    if clip.asset_id == reselected_asset.id:
        stream = reselected_by_id.get(clip.stream_id)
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


def _expected_location(target: LocalSemanticMediaTarget) -> ExpectedMediaLocation:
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
    stream_selections: tuple[MediaStreamSelection, ...],
    confirmed_stream_ids: tuple[str, ...],
    delivery: MediaObservationBatchDelivery,
    *reason_codes: MediaStreamReselectReasonCode,
    comparison: MediaBaselineComparison | None = None,
    affected_stream_ids: tuple[str, ...] = (),
    affected_clip_ids: tuple[str, ...] = (),
) -> MediaStreamReselectCheck:
    return MediaStreamReselectCheck(
        asset_id=asset_id,
        stream_selections=stream_selections,
        confirmed_stream_ids=confirmed_stream_ids or ("selection-required",),
        delivery=delivery,
        accepted=False,
        no_op=False,
        comparison=comparison,
        reason_codes=tuple(dict.fromkeys(reason_codes)),
        affected_stream_ids=affected_stream_ids,
        affected_clip_ids=tuple(sorted(set(affected_clip_ids))),
    )


def _append_once(
    values: list[MediaStreamReselectReasonCode],
    value: MediaStreamReselectReasonCode,
) -> None:
    if value not in values:
        values.append(value)


__all__ = [
    "MediaStreamReselectCheck",
    "MediaStreamReselectReasonCode",
    "MediaStreamSelection",
    "evaluate_media_stream_reselect_candidate",
]
