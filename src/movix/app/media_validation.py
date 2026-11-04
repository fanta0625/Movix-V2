"""Background full verification of provisional media Assets.

Owner: ``movix.app``. Import commits quick container facts as
``FULL_SCAN_PENDING``; this module plans the exact verification request for one
Asset, decides whether a delivered observation may still be published, and
builds the single transactional update that finalizes (or fails) the evidence.

It performs no media I/O and never mutates a Project by itself: the consumer
that owns the observation subscription hands the delivery back, and the caller
commits the returned update through the tab's one ``ProjectSession``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from uuid import uuid4

from movix.core import (
    AssetStream,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    MediaValidationFailure,
    MediaValidationRecord,
    MediaValidationState,
    Project,
)
from movix.core import CoreError
from movix.editing import (
    ProjectEditRequest,
    SetAssetMediaValidationEdit,
    build_media_validation_candidate,
)
from movix.media import (
    AssetObservedMedia,
    CadenceProbeMode,
    MediaLocationObservation,
    MediaObservationDelivery,
    MediaObservationLifecycle,
    MediaObservationRequest,
    MediaObservationScope,
    MediaError,
    MediaUriKind,
    binding_mismatch_failure,
    finalize_asset_media,
    media_validation_failure_for,
    quick_evidence_is_consistent,
)

class MediaValidationDecisionCode(str, Enum):
    """Closed outcome of evaluating one verification delivery."""

    APPLY = "apply"
    STALE = "stale"
    NOT_PENDING = "not_pending"
    IGNORED = "ignored"


@dataclass(frozen=True, slots=True)
class MediaValidationWork:
    """One FULL_SCAN request bound to the Asset baseline it verifies."""

    asset_id: str
    request: MediaObservationRequest
    baseline: ExpectedMediaBaseline | None = None

    def __post_init__(self) -> None:
        _require_identity(self.asset_id, "asset_id")
        if not isinstance(self.request, MediaObservationRequest):
            raise TypeError("request must be a MediaObservationRequest")
        if self.request.asset_id != self.asset_id:
            raise ValueError("work request Asset identity must match")
        if self.baseline is not None and not isinstance(
            self.baseline, ExpectedMediaBaseline
        ):
            raise TypeError("baseline must be an ExpectedMediaBaseline or None")


@dataclass(frozen=True, slots=True)
class MediaValidationUpdate:
    """The exact evidence update one verification delivery may publish."""

    asset_id: str
    validation: MediaValidationRecord
    streams: tuple[AssetStream, ...] | None
    expected_media_baseline: ExpectedMediaBaseline | None
    transaction_id: str

    def __post_init__(self) -> None:
        _require_identity(self.asset_id, "asset_id")
        if not isinstance(self.validation, MediaValidationRecord):
            raise TypeError("validation must be a MediaValidationRecord")
        if self.streams is not None and (
            not isinstance(self.streams, tuple) or not self.streams
        ):
            raise TypeError("streams must be a non-empty tuple or None")
        if (self.streams is None) != (self.expected_media_baseline is None):
            raise ValueError(
                "a finalize update carries Streams and their baseline together"
            )
        if self.validation.state is MediaValidationState.FULL_SCAN_READY and (
            self.streams is None
        ):
            raise ValueError("a verified update requires the full-scan facts")
        _require_identity(self.transaction_id, "transaction_id")

    def edit(self) -> SetAssetMediaValidationEdit:
        return SetAssetMediaValidationEdit(
            self.asset_id,
            self.validation,
            streams=self.streams,
            expected_media_baseline=self.expected_media_baseline,
        )

    def request(self, expected: object) -> ProjectEditRequest:
        return ProjectEditRequest(
            expected=expected,  # type: ignore[arg-type]
            operations=(self.edit(),),
            name="Verify Media",
            impact_summary=(self.asset_id,),
            transaction_id=self.transaction_id,
        )


@dataclass(frozen=True, slots=True)
class MediaValidationDecision:
    code: MediaValidationDecisionCode
    update: MediaValidationUpdate | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.code, MediaValidationDecisionCode):
            raise TypeError("code must be a MediaValidationDecisionCode")
        if (self.code is MediaValidationDecisionCode.APPLY) != (
            self.update is not None
        ):
            raise ValueError("only an APPLY decision carries an update")


def build_media_validation_work(
    project: Project,
    scope: MediaObservationScope,
    *,
    asset_ids: tuple[str, ...] | None = None,
) -> tuple[MediaValidationWork, ...]:
    """The exact FULL_SCAN work for every provisional (pending) Asset.

    Each item freezes the baseline the verification must still match, so a
    consumer can decide staleness without re-reading Project internals. A
    ``FULL_SCAN_FAILED`` Asset is not retried automatically: its recorded
    failure stays visible until the user explicitly retries it, which keeps a
    permanently broken file from re-scanning on every Project revision.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(scope, MediaObservationScope):
        raise TypeError("scope must be a MediaObservationScope")
    requested = (
        tuple(sorted({asset.id for asset in project.assets}))
        if asset_ids is None
        else tuple(asset_ids)
    )
    work: list[MediaValidationWork] = []
    for asset_id in requested:
        asset = project.get_asset(asset_id)
        if asset.validation.state is not (
            MediaValidationState.FULL_SCAN_PENDING
        ):
            continue
        target = asset.semantic_media_target
        if not isinstance(target, LocalSemanticMediaTarget):
            continue
        work.append(
            MediaValidationWork(
                asset_id,
                MediaObservationRequest(
                    asset_id=asset_id,
                    target=target,
                    location=MediaLocationObservation(
                        target.normalized_absolute_path,
                        MediaUriKind.ABSOLUTE_LOCAL,
                        target.resolved_location_key,
                    ),
                    scope=scope,
                    cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
                ),
                asset.expected_media_baseline,
            )
        )
    return tuple(work)


def build_media_validation_requests(
    project: Project,
    scope: MediaObservationScope,
    *,
    asset_ids: tuple[str, ...] | None = None,
) -> tuple[MediaObservationRequest, ...]:
    """The exact FULL_SCAN requests for every not-yet-verified Asset."""

    return tuple(
        item.request
        for item in build_media_validation_work(
            project, scope, asset_ids=asset_ids
        )
    )


def media_validation_work(
    project: Project,
    asset_id: str,
    scope: MediaObservationScope,
) -> MediaValidationWork | None:
    work = build_media_validation_work(project, scope, asset_ids=(asset_id,))
    return work[0] if work else None


def media_validation_retry_work(
    project: Project,
    asset_id: str,
    scope: MediaObservationScope,
) -> MediaValidationWork | None:
    """The explicit Media Panel Retry for one not-yet-verified Asset.

    Retry is the only route that re-verifies a ``FULL_SCAN_FAILED`` Asset: an
    automatic refresh never rescans it, so a permanently broken file cannot
    decode on every Project revision. The request is a forced refresh, so it
    can never be answered from retained evidence or joined to an older scan.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(scope, MediaObservationScope):
        raise TypeError("scope must be a MediaObservationScope")
    _require_identity(asset_id, "asset_id")
    asset = project.get_asset(asset_id)
    if asset.validation.state is MediaValidationState.FULL_SCAN_READY:
        return None
    target = asset.semantic_media_target
    if not isinstance(target, LocalSemanticMediaTarget):
        return None
    return MediaValidationWork(
        asset_id,
        MediaObservationRequest(
            asset_id=asset_id,
            target=target,
            location=MediaLocationObservation(
                target.normalized_absolute_path,
                MediaUriKind.ABSOLUTE_LOCAL,
                target.resolved_location_key,
            ),
            scope=scope,
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
            force_refresh=True,
        ),
        asset.expected_media_baseline,
    )


def evaluate_media_validation_delivery(
    project: Project,
    *,
    asset_id: str,
    expected_baseline: ExpectedMediaBaseline | None,
    delivery: MediaObservationDelivery,
) -> MediaValidationDecision:
    """Decide whether one delivery may still publish its evidence.

    The decision is bound to the Asset facts captured when the work started: a
    Relink, Replace, Reselect, removal or any other change to the Asset target
    or baseline makes the late observation stale instead of overwriting the
    current media facts.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(delivery, MediaObservationDelivery):
        raise TypeError("delivery must be a MediaObservationDelivery")
    _require_identity(asset_id, "asset_id")
    request = delivery.request
    if request.asset_id != asset_id:
        return MediaValidationDecision(MediaValidationDecisionCode.STALE)
    if delivery.lifecycle in (
        MediaObservationLifecycle.CANCELLED,
        MediaObservationLifecycle.STALE,
        MediaObservationLifecycle.CLOSED,
        MediaObservationLifecycle.PENDING,
    ):
        return MediaValidationDecision(MediaValidationDecisionCode.IGNORED)
    try:
        asset = project.get_asset(asset_id)
    except Exception:
        return MediaValidationDecision(MediaValidationDecisionCode.STALE)
    if asset.semantic_media_target != request.target:
        return MediaValidationDecision(MediaValidationDecisionCode.STALE)
    if asset.validation.state is MediaValidationState.FULL_SCAN_READY:
        return MediaValidationDecision(MediaValidationDecisionCode.NOT_PENDING)
    if asset.expected_media_baseline != expected_baseline:
        return MediaValidationDecision(MediaValidationDecisionCode.STALE)
    if request.cadence_probe_mode is not CadenceProbeMode.FULL_SCAN:
        return MediaValidationDecision(MediaValidationDecisionCode.IGNORED)

    declared = asset.validation.declared_frame_rate
    if isinstance(delivery.result, AssetObservedMedia) and (
        delivery.lifecycle is MediaObservationLifecycle.READY
    ):
        if not quick_evidence_is_consistent(
            asset.expected_media_baseline,
            delivery.result.revision_signature,
        ):
            return MediaValidationDecision(MediaValidationDecisionCode.STALE)
        try:
            finalized = finalize_asset_media(asset, delivery.result)
        except MediaError as error:
            return MediaValidationDecision(
                MediaValidationDecisionCode.APPLY,
                MediaValidationUpdate(
                    asset_id,
                    MediaValidationRecord.failed(
                        (
                            binding_mismatch_failure()
                            if error.code.startswith("media_binding_")
                            else MediaValidationFailure.CADENCE_EVIDENCE_INCOMPLETE
                        ),
                        declared_frame_rate=declared,
                    ),
                    None,
                    None,
                    f"media-validation-{uuid4().hex}",
                ),
            )
        verified = MediaValidationUpdate(
            asset_id,
            MediaValidationRecord(),
            finalized.streams,
            finalized.expected_media_baseline,
            f"media-validation-{uuid4().hex}",
        )
        if not media_validation_candidate_is_admissible(project, verified):
            # The proven facts cannot coexist with the current edits (for
            # example a Clip whose conform/bounds only admitted unknown
            # cadence). This is a typed failure: the Clip, Streams and baseline
            # stay exactly as they are, and nothing is partially published.
            rejected = media_validation_failure_update(
                project,
                asset_id,
                MediaValidationFailure.VALIDATION_INCOMPATIBLE_WITH_EDITS,
            )
            if rejected is None:
                return MediaValidationDecision(
                    MediaValidationDecisionCode.IGNORED
                )
            return MediaValidationDecision(
                MediaValidationDecisionCode.APPLY,
                rejected,
            )
        return MediaValidationDecision(
            MediaValidationDecisionCode.APPLY,
            verified,
        )
    if delivery.lifecycle is MediaObservationLifecycle.FAILED:
        record = MediaValidationRecord.failed(
            media_validation_failure_for(delivery.result),
            declared_frame_rate=declared,
        )
        if asset.validation == record:
            return MediaValidationDecision(MediaValidationDecisionCode.IGNORED)
        return MediaValidationDecision(
            MediaValidationDecisionCode.APPLY,
            MediaValidationUpdate(
                asset_id,
                record,
                None,
                None,
                f"media-validation-{uuid4().hex}",
            ),
        )
    return MediaValidationDecision(MediaValidationDecisionCode.IGNORED)


def media_validation_candidate_is_admissible(
    project: Project,
    update: MediaValidationUpdate,
) -> bool:
    """Whether Core admits the exact candidate this update would commit."""

    if not isinstance(update, MediaValidationUpdate):
        raise TypeError("update must be a MediaValidationUpdate")
    try:
        build_media_validation_candidate(project, update.edit())
    except CoreError:
        return False
    return True


def media_validation_failure_update(
    project: Project,
    asset_id: str,
    failure: MediaValidationFailure,
) -> MediaValidationUpdate | None:
    """Build the failure update that must replace a rejected finalize.

    Returns ``None`` when the Asset is gone or already verified, so a late
    rejection can never downgrade complete evidence.
    """

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(failure, MediaValidationFailure):
        raise TypeError("failure must be a MediaValidationFailure")
    _require_identity(asset_id, "asset_id")
    try:
        asset = project.get_asset(asset_id)
    except CoreError:
        return None
    if asset.validation.state is MediaValidationState.FULL_SCAN_READY:
        return None
    if asset.validation.state is MediaValidationState.FULL_SCAN_FAILED and (
        asset.validation.failure is failure
    ):
        return None
    return MediaValidationUpdate(
        asset_id,
        MediaValidationRecord.failed(
            failure,
            declared_frame_rate=asset.validation.declared_frame_rate,
        ),
        None,
        None,
        f"media-validation-{uuid4().hex}",
    )


def apply_media_validation_update(session: object, update: MediaValidationUpdate):
    """Commit one evidence update through the tab's single ProjectSession."""

    if not isinstance(update, MediaValidationUpdate):
        raise TypeError("update must be a MediaValidationUpdate")
    editing = getattr(session, "editing", None)
    observe = getattr(session, "observe", None)
    if editing is None or observe is None:
        raise TypeError("session must be a ProjectSession")
    expected = observe().editing.version
    return editing.execute(update.request(expected))


def _require_identity(value: object, name: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


__all__ = [
    "MediaValidationDecision",
    "MediaValidationDecisionCode",
    "MediaValidationUpdate",
    "MediaValidationWork",
    "apply_media_validation_update",
    "media_validation_candidate_is_admissible",
    "media_validation_failure_update",
    "build_media_validation_requests",
    "build_media_validation_work",
    "evaluate_media_validation_delivery",
    "media_validation_retry_work",
    "media_validation_work",
]
