"""Fresh source-fact checks for the read-only transition inspector.

The Workspace consumes owner-issued FULL_SCAN deliveries. A successful check
establishes current stream facts, not a persisted transition or per-sample
handle execution guarantee.
"""

from dataclasses import dataclass

from movix.core import Project, Time, TransitionKind
from movix.media import (
    AssetObservedMedia,
    CadenceProbeMode,
    MediaObservationBatchDelivery,
    MediaObservationBatchRequest,
    MediaObservationLifecycle,
    MediaObservationScope,
)

from ._transition_inspection import (
    _CutAlignment,
    _TransitionInspection,
    _inspect_cross_dissolve,
    _inspect_fade,
    _selected_cut,
    _selected_fade_clip,
)
from .media_observation_planning import (
    _classify_timeline_media_against_asset,
    _timeline_media_observation_request,
)
from .media_relink import _stream_facts_match


@dataclass(frozen=True, slots=True)
class _TransitionMediaInspection:
    """A scoped source check; never usable as transition admission evidence."""

    reason: str | None
    inspection: _TransitionInspection | None = None
    unverified: bool = False


def _transition_media_request(
    project: Project,
    selected: tuple[str, ...],
    scope: MediaObservationScope,
    *,
    kind: TransitionKind = TransitionKind.CROSS_DISSOLVE,
) -> MediaObservationBatchRequest:
    """Request only the participating video assets, deduplicating sources."""
    if kind is TransitionKind.CROSS_DISSOLVE:
        pair = _selected_cut(project, selected)
        if pair is None or any(not clip.video_elements for clip in pair):
            raise ValueError("A touching video cut is required")
        clips = pair
    else:
        clip = _selected_fade_clip(project, selected)
        if clip is None or not clip.video_elements:
            raise ValueError("A video Clip edge is required")
        clips = (clip,)
    asset_ids = sorted({clip.video_elements[0].asset_id for clip in clips})
    return MediaObservationBatchRequest(tuple(
        _timeline_media_observation_request(
            project,
            asset_id,
            scope,
            # Exact transition handles need the proven cadence facts of a
            # verified Asset; the interactive card projection does not.
            ready_cadence_mode=CadenceProbeMode.FULL_SCAN,
        )
        for asset_id in asset_ids
    ))


def _inspect_transition_media(
    project: Project,
    selected: tuple[str, ...],
    duration_frames: int,
    alignment: _CutAlignment,
    *,
    scope: MediaObservationScope,
    delivery: MediaObservationBatchDelivery,
    kind: TransitionKind = TransitionKind.CROSS_DISSOLVE,
    offset_frames: int = 0,
) -> _TransitionMediaInspection:
    """Reject stale, incomplete, changed and mismatched source evidence."""
    request = _transition_media_request(
        project, selected, scope, kind=kind
    )
    if (
        scope.project_id != project.id or delivery.request != request
        or delivery.lifecycle not in (
            MediaObservationLifecycle.READY, MediaObservationLifecycle.FAILED,
        )
        or delivery.revision is None
        or any(member.request != expected for member, expected in zip(
            delivery.members, request.requests, strict=True,
        ))
    ):
        return _TransitionMediaInspection("stale")
    members = {member.request.asset_id: member for member in delivery.members}
    durations: dict[str, Time] = {}
    unverified = False
    if kind is TransitionKind.CROSS_DISSOLVE:
        pair = _selected_cut(project, selected)
        assert pair is not None  # Validated by the request builder above.
        clips = pair
    else:
        clip = _selected_fade_clip(project, selected)
        assert clip is not None  # Validated by the request builder above.
        clips = (clip,)
    for clip in clips:
        video = clip.video_elements[0]
        asset = project.get_asset(video.asset_id)
        if not asset.validation.is_full_scan_ready:
            # Exact transition handles need the proven source cadence; a
            # provisional or failed Asset is a typed refusal, never a
            # best-effort timeline-space approximation.
            return _TransitionMediaInspection(
                "media_validation_pending"
                if asset.validation.state.value == "full_scan_pending"
                else "media_validation_failed"
            )
        stream = asset.get_stream(video.stream_id)
        member = members[asset.id]
        observation = member.result
        classification = _classify_timeline_media_against_asset(
            asset_baseline=asset.expected_media_baseline,
            observation=observation, failure=member.failure,
            expected_asset_id=asset.id, expected_binding=stream.binding,
        )
        if classification.token not in ("match", "unverified"):
            return _TransitionMediaInspection(classification.token)
        if (
            member.lifecycle is not MediaObservationLifecycle.READY
            or member.evidence_id is None
            or not isinstance(observation, AssetObservedMedia)
            or observation.location != member.request.location
        ):
            return _TransitionMediaInspection("observation_failed")
        signature = next(
            value for value in observation.revision_signature.physical_streams
            if value.container_stream_index
            == stream.binding.container_stream_index
        )
        if not _stream_facts_match(stream, signature):
            return _TransitionMediaInspection("stream_facts_changed")
        if signature.duration is None:
            return _TransitionMediaInspection("source_duration_unknown")
        durations[video.id] = signature.duration
        unverified |= classification.token == "unverified"
    if kind is TransitionKind.CROSS_DISSOLVE:
        inspection = _inspect_cross_dissolve(
            project,
            selected,
            duration_frames,
            alignment,
            _source_durations=durations,
            offset_frames=offset_frames,
        )
    else:
        inspection = _inspect_fade(
            project, selected, duration_frames, kind
        )
    return _TransitionMediaInspection(
        inspection.reason, inspection, unverified,
    )
