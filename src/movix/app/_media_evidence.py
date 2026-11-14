"""Shared Media evidence association checks of the strict media commands.

Strict Relink, Strict Replace and Strict Stream Reselect all decide the same
first question: is this one owner evidence delivery *about* this asset, this
target and this attempt, and is it ready?  That association is owned here once,
so the three commands cannot drift into accepting differently correlated
evidence.

The functions return a neutral :class:`MediaEvidenceProblem`; every command
maps it onto its own public reason codes and keeps its own business admission,
acceptable media differences, transaction, failure policy and error surface.  A
missing, unready, mis-targeted or failed evidence is never silently merged into
another business failure, and nothing here performs media I/O or mutates state.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import Asset, LocalSemanticMediaTarget
from movix.media import (
    AssetObservedMedia,
    ExpectedAssetMediaBaselineView,
    ExpectedMediaLocation,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationLifecycle,
    MediaObservationScope,
    MediaUriKind,
)


class MediaEvidenceProblem(str, Enum):
    """Why one evidence delivery cannot describe one strict media attempt."""

    EVIDENCE_SCOPE_STALE = "evidence_scope_stale"
    CANDIDATE_TARGET_MISMATCH = "candidate_target_mismatch"
    CANDIDATE_OBSERVATION_FAILED = "candidate_observation_failed"
    EVIDENCE_NOT_READY = "evidence_not_ready"


@dataclass(frozen=True, slots=True)
class MediaEvidenceAssociation:
    """The correlated, ready observation of one strict media attempt."""

    observation: AssetObservedMedia

    def __post_init__(self) -> None:
        if not isinstance(self.observation, AssetObservedMedia):
            raise TypeError("observation must be an AssetObservedMedia")


def associate_media_evidence(
    *,
    asset_id: str,
    candidate_target: LocalSemanticMediaTarget,
    delivery: MediaObservationBatchDelivery,
    expected_scope: MediaObservationScope,
) -> MediaEvidenceProblem | MediaEvidenceAssociation:
    """Correlate one evidence delivery with one strict media attempt.

    The delivery must be the single-member batch the caller requested, for the
    same scope, asset, semantic target and physical location, in a ready
    lifecycle with a published evidence identity and an accepted observation.
    Anything else is reported as the neutral problem the caller maps onto its
    own public reason code.
    """

    if not isinstance(asset_id, str) or not asset_id.strip():
        raise ValueError("asset_id must be a non-empty string")
    if not isinstance(candidate_target, LocalSemanticMediaTarget):
        raise TypeError("candidate_target must be a LocalSemanticMediaTarget")
    if not isinstance(delivery, MediaObservationBatchDelivery):
        raise TypeError("delivery must be a MediaObservationBatchDelivery")
    if not isinstance(expected_scope, MediaObservationScope):
        raise TypeError("expected_scope must be a MediaObservationScope")

    if delivery.request.scope != expected_scope:
        return MediaEvidenceProblem.EVIDENCE_SCOPE_STALE
    if len(delivery.request.requests) != 1 or len(delivery.members) != 1:
        return MediaEvidenceProblem.EVIDENCE_SCOPE_STALE
    request = delivery.request.requests[0]
    member = delivery.members[0]
    if request.asset_id != asset_id or member.request != request:
        return MediaEvidenceProblem.EVIDENCE_SCOPE_STALE
    if (
        request.target != candidate_target
        or request.location != observation_location(candidate_target)
    ):
        return MediaEvidenceProblem.CANDIDATE_TARGET_MISMATCH
    if delivery.lifecycle is not MediaObservationLifecycle.READY:
        if delivery.lifecycle is MediaObservationLifecycle.FAILED:
            return MediaEvidenceProblem.CANDIDATE_OBSERVATION_FAILED
        return MediaEvidenceProblem.EVIDENCE_NOT_READY
    if (
        member.lifecycle is not MediaObservationLifecycle.READY
        or member.evidence_id is None
        or delivery.revision is None
        or member.result is None
    ):
        return MediaEvidenceProblem.EVIDENCE_NOT_READY
    observation = member.result
    if not isinstance(observation, AssetObservedMedia):
        return MediaEvidenceProblem.CANDIDATE_OBSERVATION_FAILED
    return MediaEvidenceAssociation(observation)


def media_baseline_view(asset: Asset) -> ExpectedAssetMediaBaselineView | None:
    """Return the baseline comparison view of one Asset, when it has one."""

    if not isinstance(asset, Asset):
        raise TypeError("asset must be an Asset")
    baseline = asset.expected_media_baseline
    if baseline is None:
        return None
    return ExpectedAssetMediaBaselineView(
        asset.id,
        expected_media_location(asset.semantic_media_target),
        baseline,
    )


def expected_media_location(
    target: LocalSemanticMediaTarget,
) -> ExpectedMediaLocation:
    """Return the expected location one target projects into a baseline."""

    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("target must be a LocalSemanticMediaTarget")
    return ExpectedMediaLocation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )


def observation_location(
    target: LocalSemanticMediaTarget,
) -> MediaLocationObservation:
    """Return the location an observation request must carry for one target."""

    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("target must be a LocalSemanticMediaTarget")
    return MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )


__all__: list[str] = []
