"""Private ProjectSession recovery operations for expected media evidence.

This module accepts already-frozen Core/media values.  It never observes the
filesystem; every successful mutation is submitted as one complete AssetChange
through ProjectSession's existing editing commit gate.
"""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from enum import Enum
from typing import TypeAlias
from uuid import uuid4

from movix.core import (
    Asset,
    EntityId,
    ExpectedMediaBaseline,
    LocalSemanticMediaTarget,
    OpaqueLegacyMediaTarget,
    SemanticMediaTarget,
)
from movix.core._validation import validate_entity_id
from movix.editing._project_history import (
    AssetAbsentState,
    AssetChange,
    AssetPresentState,
    ProjectChangeSet,
    ProjectMutationOrigin,
    ProjectMutationTransaction,
)
from movix.editing.project_result import (
    ProjectEditingError,
    ProjectEditingErrorCode,
    ProjectEditStatus,
)
from movix.editing.project_session import ProjectEditVersion
from movix.editing._snapshots import FrozenJSONDict, freeze_json, thaw_json
from movix.media import (
    AssetMediaObservation,
    AssetObservedMedia,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    ExpectedAssetMediaBaselineView,
    ExpectedMediaLocation,
    MediaLocationObservation,
    MediaBaselineChanged,
    MediaBaselineMatch,
    MediaComparisonPurpose,
    MediaUriKind,
    MediaObservationReason,
    compare_media_revision_signatures,
)

from .project_session import ProjectSession, ProjectSessionStatus


class ExpectedMediaOperation(str, Enum):
    IMPORT = "import"
    REPLACE = "replace"
    ACCEPT_CURRENT = "accept_current"
    RELINK = "relink"


class ExpectedMediaMutationStatus(str, Enum):
    COMMITTED = "committed"
    NO_OP = "no_op"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    STALE = "stale"
    FAILED = "failed"


class ExpectedMediaMutationReason(str, Enum):
    EXACT_STATE_UNCHANGED = "exact_state_unchanged"
    BASELINE_ALREADY_PRESENT = "baseline_already_present"
    BASELINE_REQUIRED = "baseline_required"
    OBSERVATION_NOT_FRESH = "observation_not_fresh"
    OBSERVATION_UNAVAILABLE = "observation_unavailable"
    BINDING_MISMATCH = "binding_mismatch"
    STREAM_STRUCTURE_MISMATCH = "stream_structure_mismatch"
    MEDIA_REVISION_MISMATCH = "media_revision_mismatch"
    INVALID_LOCATION = "invalid_location"
    UNSUPPORTED_LOCATOR = "unsupported_locator"
    TARGET_NOT_ADDRESSABLE_ON_HOST = "target_not_addressable_on_host"
    USER_CANCELLED = "user_cancelled"
    PROJECT_REVISION_CHANGED = "project_revision_changed"
    SOURCE_CONTEXT_CHANGED = "source_context_changed"
    OBSERVATION_CHANGED = "observation_changed"
    INVALID_REQUEST = "invalid_request"
    TRANSACTION_FAILED = "transaction_failed"


def _default_transaction_id(operation: ExpectedMediaOperation) -> EntityId:
    return f"expected-media-{operation.value}-{uuid4()}"


@dataclass(frozen=True, slots=True)
class ExpectedMediaAssetState:
    """A complete Asset or the explicit absent state for one Asset identity."""

    asset_id: EntityId
    asset: Asset | None

    def __post_init__(self) -> None:
        object.__setattr__(self, "asset_id", validate_entity_id(self.asset_id))
        if self.asset is not None:
            if type(self.asset) is not Asset:
                raise TypeError("asset must be an exact Asset or None")
            if self.asset.id != self.asset_id:
                raise ValueError("asset identity must match asset_id")
            object.__setattr__(self, "asset", _copy_asset(self.asset))


@dataclass(frozen=True, slots=True)
class ExpectedMediaRecoveryCorrelation:
    """Private correlation captured together with one observation."""

    edit_version: ProjectEditVersion
    source_context_id: EntityId
    source_context_revision: int
    asset_id: EntityId
    target: SemanticMediaTarget | None
    location: MediaLocationObservation | None

    def __post_init__(self) -> None:
        if not isinstance(self.edit_version, ProjectEditVersion):
            raise TypeError("edit_version must be a ProjectEditVersion")
        object.__setattr__(
            self,
            "source_context_id",
            validate_entity_id(self.source_context_id),
        )
        if (
            isinstance(self.source_context_revision, bool)
            or not isinstance(self.source_context_revision, int)
            or self.source_context_revision < 0
        ):
            raise ValueError(
                "source_context_revision must be a non-bool non-negative integer"
            )
        object.__setattr__(self, "asset_id", validate_entity_id(self.asset_id))
        if self.target is not None and not isinstance(
            self.target,
            (LocalSemanticMediaTarget, OpaqueLegacyMediaTarget),
        ):
            raise TypeError("target must be a SemanticMediaTarget or None")
        if self.location is not None and not isinstance(
            self.location,
            MediaLocationObservation,
        ):
            raise TypeError(
                "location must be a MediaLocationObservation or None"
            )


@dataclass(frozen=True, slots=True)
class ExpectedMediaCommitted:
    operation: ExpectedMediaOperation
    asset_id: EntityId
    before: ExpectedMediaAssetState
    after: ExpectedMediaAssetState
    project_revision_before: int
    project_revision_after: int
    transaction_id: EntityId
    entry_id: EntityId

    def __post_init__(self) -> None:
        _validate_result_common(
            self.operation,
            self.asset_id,
            self.before,
            self.after,
            self.project_revision_before,
            self.project_revision_after,
            self.transaction_id,
        )
        if self.project_revision_after != self.project_revision_before + 1:
            raise ValueError("committed result must advance Project revision once")
        object.__setattr__(self, "entry_id", validate_entity_id(self.entry_id))

    @property
    def status(self) -> ExpectedMediaMutationStatus:
        return ExpectedMediaMutationStatus.COMMITTED

    @property
    def reason(self) -> None:
        return None


@dataclass(frozen=True, slots=True)
class ExpectedMediaNoOp:
    operation: ExpectedMediaOperation
    asset_id: EntityId
    state: ExpectedMediaAssetState
    project_revision: int
    transaction_id: EntityId

    def __post_init__(self) -> None:
        _validate_state_result(
            self.operation,
            self.asset_id,
            self.state,
            self.project_revision,
            self.transaction_id,
        )

    @property
    def status(self) -> ExpectedMediaMutationStatus:
        return ExpectedMediaMutationStatus.NO_OP

    @property
    def reason(self) -> ExpectedMediaMutationReason:
        return ExpectedMediaMutationReason.EXACT_STATE_UNCHANGED

    @property
    def before(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def after(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def project_revision_before(self) -> int:
        return self.project_revision

    @property
    def project_revision_after(self) -> int:
        return self.project_revision

    @property
    def entry_id(self) -> None:
        return None


@dataclass(frozen=True, slots=True)
class ExpectedMediaRejected:
    operation: ExpectedMediaOperation
    asset_id: EntityId
    state: ExpectedMediaAssetState
    project_revision: int
    transaction_id: EntityId
    reason: ExpectedMediaMutationReason
    details: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        _validate_state_result(
            self.operation,
            self.asset_id,
            self.state,
            self.project_revision,
            self.transaction_id,
        )
        if not isinstance(self.reason, ExpectedMediaMutationReason):
            raise TypeError("reason must be an ExpectedMediaMutationReason")
        _validate_text_details(self.details)

    @property
    def status(self) -> ExpectedMediaMutationStatus:
        return ExpectedMediaMutationStatus.REJECTED

    @property
    def before(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def after(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def project_revision_before(self) -> int:
        return self.project_revision

    @property
    def project_revision_after(self) -> int:
        return self.project_revision

    @property
    def entry_id(self) -> None:
        return None


@dataclass(frozen=True, slots=True)
class ExpectedMediaCancelled:
    operation: ExpectedMediaOperation
    asset_id: EntityId
    state: ExpectedMediaAssetState
    project_revision: int
    transaction_id: EntityId

    def __post_init__(self) -> None:
        _validate_state_result(
            self.operation,
            self.asset_id,
            self.state,
            self.project_revision,
            self.transaction_id,
        )

    @property
    def status(self) -> ExpectedMediaMutationStatus:
        return ExpectedMediaMutationStatus.CANCELLED

    @property
    def reason(self) -> ExpectedMediaMutationReason:
        return ExpectedMediaMutationReason.USER_CANCELLED

    @property
    def before(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def after(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def project_revision_before(self) -> int:
        return self.project_revision

    @property
    def project_revision_after(self) -> int:
        return self.project_revision

    @property
    def entry_id(self) -> None:
        return None


@dataclass(frozen=True, slots=True)
class ExpectedMediaStale:
    operation: ExpectedMediaOperation
    asset_id: EntityId
    state: ExpectedMediaAssetState
    transaction_id: EntityId
    reason: ExpectedMediaMutationReason
    expected: ExpectedMediaRecoveryCorrelation
    actual: ExpectedMediaRecoveryCorrelation

    def __post_init__(self) -> None:
        _validate_state_common(self.operation, self.asset_id, self.state)
        object.__setattr__(
            self,
            "transaction_id",
            validate_entity_id(self.transaction_id),
        )
        if self.reason not in (
            ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED,
            ExpectedMediaMutationReason.SOURCE_CONTEXT_CHANGED,
        ):
            raise ValueError("stale result requires a correlation reason")
        if not isinstance(self.expected, ExpectedMediaRecoveryCorrelation):
            raise TypeError("expected must be an ExpectedMediaRecoveryCorrelation")
        if not isinstance(self.actual, ExpectedMediaRecoveryCorrelation):
            raise TypeError("actual must be an ExpectedMediaRecoveryCorrelation")
        if (
            self.expected.asset_id != self.asset_id
            or self.actual.asset_id != self.asset_id
        ):
            raise ValueError("stale correlations must match the result asset identity")
        source_context_differs = (
            self.expected.source_context_id != self.actual.source_context_id
            or self.expected.source_context_revision
            != self.actual.source_context_revision
        )
        edit_identity_or_revision_differs = (
            self.expected.edit_version.session_id
            != self.actual.edit_version.session_id
            or self.expected.edit_version.project_id
            != self.actual.edit_version.project_id
            or self.expected.edit_version.project_revision
            != self.actual.edit_version.project_revision
            or self.expected.edit_version.sequence_id
            != self.actual.edit_version.sequence_id
            or self.expected.edit_version.graph_id != self.actual.edit_version.graph_id
        )
        if (
            self.reason is ExpectedMediaMutationReason.SOURCE_CONTEXT_CHANGED
            and not source_context_differs
        ):
            raise ValueError(
                "SOURCE_CONTEXT_CHANGED requires a source-context correlation difference"
            )
        if (
            self.reason is ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED
            and not edit_identity_or_revision_differs
        ):
            raise ValueError(
                "PROJECT_REVISION_CHANGED requires an edit correlation difference"
            )

    @property
    def status(self) -> ExpectedMediaMutationStatus:
        return ExpectedMediaMutationStatus.STALE

    @property
    def before(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def after(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def project_revision_before(self) -> int:
        return self.actual.edit_version.project_revision

    @property
    def project_revision_after(self) -> int:
        return self.actual.edit_version.project_revision

    @property
    def entry_id(self) -> None:
        return None


@dataclass(frozen=True, slots=True)
class ExpectedMediaObservationFailure:
    reason: ExpectedMediaMutationReason
    details: tuple[tuple[str, str], ...]

    def __post_init__(self) -> None:
        if not isinstance(self.reason, ExpectedMediaMutationReason):
            raise TypeError("reason must be an ExpectedMediaMutationReason")
        if self.reason in (
            ExpectedMediaMutationReason.EXACT_STATE_UNCHANGED,
            ExpectedMediaMutationReason.USER_CANCELLED,
            ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED,
            ExpectedMediaMutationReason.SOURCE_CONTEXT_CHANGED,
            ExpectedMediaMutationReason.TRANSACTION_FAILED,
        ):
            raise ValueError("reason is not legal for an observation failure")
        _validate_text_details(self.details)


@dataclass(frozen=True, slots=True, init=False)
class ExpectedMediaEditingFailure:
    editing_error_code: ProjectEditingErrorCode
    cause_code: str | None
    cause_path: str | None
    _details: FrozenJSONDict

    def __init__(
        self,
        editing_error_code: ProjectEditingErrorCode,
        cause_code: str | None,
        cause_path: str | None,
        details: Mapping[str, object],
    ) -> None:
        if not isinstance(editing_error_code, ProjectEditingErrorCode):
            raise TypeError(
                "editing_error_code must be a ProjectEditingErrorCode"
            )
        if cause_code is not None and not isinstance(cause_code, str):
            raise TypeError("cause_code must be a string or None")
        if cause_path is not None and not isinstance(cause_path, str):
            raise TypeError("cause_path must be a string or None")
        frozen_details = freeze_json(details)
        if not isinstance(frozen_details, FrozenJSONDict):
            raise TypeError("details must be a JSON object")
        object.__setattr__(self, "editing_error_code", editing_error_code)
        object.__setattr__(self, "cause_code", cause_code)
        object.__setattr__(self, "cause_path", cause_path)
        object.__setattr__(self, "_details", frozen_details)

    @property
    def details(self) -> Mapping[str, object]:
        details = thaw_json(self._details)
        if not isinstance(details, dict):
            raise AssertionError("frozen failure details must thaw to a mapping")
        return details


ExpectedMediaFailureCause: TypeAlias = (
    ExpectedMediaObservationFailure | ExpectedMediaEditingFailure
)


@dataclass(frozen=True, slots=True)
class ExpectedMediaFailed:
    operation: ExpectedMediaOperation
    asset_id: EntityId
    state: ExpectedMediaAssetState
    project_revision: int
    transaction_id: EntityId
    failure: ExpectedMediaFailureCause

    def __post_init__(self) -> None:
        _validate_state_result(
            self.operation,
            self.asset_id,
            self.state,
            self.project_revision,
            self.transaction_id,
        )
        if not isinstance(
            self.failure,
            (ExpectedMediaObservationFailure, ExpectedMediaEditingFailure),
        ):
            raise TypeError("failure must be a closed ExpectedMedia failure cause")

    @property
    def status(self) -> ExpectedMediaMutationStatus:
        return ExpectedMediaMutationStatus.FAILED

    @property
    def reason(self) -> ExpectedMediaMutationReason:
        if isinstance(self.failure, ExpectedMediaObservationFailure):
            return self.failure.reason
        return ExpectedMediaMutationReason.TRANSACTION_FAILED

    @property
    def editing_error_code(self) -> ProjectEditingErrorCode | None:
        if isinstance(self.failure, ExpectedMediaEditingFailure):
            return self.failure.editing_error_code
        return None

    @property
    def cause_code(self) -> str | None:
        if isinstance(self.failure, ExpectedMediaEditingFailure):
            return self.failure.cause_code
        return None

    @property
    def cause_path(self) -> str | None:
        if isinstance(self.failure, ExpectedMediaEditingFailure):
            return self.failure.cause_path
        return None

    @property
    def before(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def after(self) -> ExpectedMediaAssetState:
        return self.state

    @property
    def project_revision_before(self) -> int:
        return self.project_revision

    @property
    def project_revision_after(self) -> int:
        return self.project_revision

    @property
    def entry_id(self) -> None:
        return None

    @property
    def details(self) -> Mapping[str, object]:
        if isinstance(self.failure, ExpectedMediaEditingFailure):
            return self.failure.details
        return dict(self.failure.details)


ExpectedMediaMutationResult: TypeAlias = (
    ExpectedMediaCommitted
    | ExpectedMediaNoOp
    | ExpectedMediaRejected
    | ExpectedMediaCancelled
    | ExpectedMediaStale
    | ExpectedMediaFailed
)


def _validate_state_common(
    operation: ExpectedMediaOperation,
    asset_id: EntityId,
    state: ExpectedMediaAssetState,
) -> None:
    if not isinstance(operation, ExpectedMediaOperation):
        raise TypeError("operation must be an ExpectedMediaOperation")
    if not isinstance(state, ExpectedMediaAssetState):
        raise TypeError("state must be an ExpectedMediaAssetState")
    if state.asset_id != validate_entity_id(asset_id):
        raise ValueError("result state identity must match asset_id")


def _validate_state_result(
    operation: ExpectedMediaOperation,
    asset_id: EntityId,
    state: ExpectedMediaAssetState,
    project_revision: int,
    transaction_id: EntityId,
) -> None:
    _validate_state_common(operation, asset_id, state)
    if isinstance(project_revision, bool) or not isinstance(project_revision, int) or project_revision < 0:
        raise ValueError("project_revision must be a non-bool non-negative integer")
    validate_entity_id(transaction_id)


def _validate_result_common(
    operation: ExpectedMediaOperation,
    asset_id: EntityId,
    before: ExpectedMediaAssetState,
    after: ExpectedMediaAssetState,
    project_revision_before: int,
    project_revision_after: int,
    transaction_id: EntityId,
) -> None:
    _validate_state_common(operation, asset_id, before)
    if not isinstance(after, ExpectedMediaAssetState):
        raise TypeError("after must be an ExpectedMediaAssetState")
    if after.asset_id != asset_id:
        raise ValueError("result state identity must match asset_id")
    for name, value in (
        ("project_revision_before", project_revision_before),
        ("project_revision_after", project_revision_after),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a non-bool non-negative integer")
    validate_entity_id(transaction_id)


def _validate_text_details(details: tuple[tuple[str, str], ...]) -> None:
    if not isinstance(details, tuple) or any(
        not isinstance(item, tuple)
        or len(item) != 2
        or not all(isinstance(value, str) for value in item)
        for item in details
    ):
        raise TypeError("details must be tuple[tuple[str, str], ...]")


@dataclass(frozen=True, slots=True)
class ExpectedMediaImportRequest:
    correlation: ExpectedMediaRecoveryCorrelation
    candidate: Asset
    observation: AssetMediaObservation
    confirmed: bool = True
    transaction_id: EntityId = field(
        default_factory=lambda: _default_transaction_id(ExpectedMediaOperation.IMPORT)
    )

    @property
    def operation(self) -> ExpectedMediaOperation:
        return ExpectedMediaOperation.IMPORT

    def __post_init__(self) -> None:
        _validate_request_common(
            self.correlation,
            self.observation,
            self.confirmed,
            self.transaction_id,
        )
        if type(self.candidate) is not Asset:
            raise TypeError("candidate must be an exact Asset")
        _validate_request_asset_correlation(self.correlation, self.candidate.id)
        object.__setattr__(self, "candidate", _copy_asset(self.candidate))

    @property
    def expected(self) -> ProjectEditVersion:
        return self.correlation.edit_version


@dataclass(frozen=True, slots=True)
class ExpectedMediaReplaceRequest:
    correlation: ExpectedMediaRecoveryCorrelation
    asset_id: EntityId
    candidate: Asset
    observation: AssetMediaObservation
    confirmed: bool = True
    transaction_id: EntityId = field(
        default_factory=lambda: _default_transaction_id(ExpectedMediaOperation.REPLACE)
    )

    @property
    def operation(self) -> ExpectedMediaOperation:
        return ExpectedMediaOperation.REPLACE

    def __post_init__(self) -> None:
        _validate_request_common(
            self.correlation,
            self.observation,
            self.confirmed,
            self.transaction_id,
        )
        object.__setattr__(self, "asset_id", validate_entity_id(self.asset_id))
        _validate_request_asset_correlation(self.correlation, self.asset_id)
        if type(self.candidate) is not Asset:
            raise TypeError("candidate must be an exact Asset")
        object.__setattr__(self, "candidate", _copy_asset(self.candidate))

    @property
    def expected(self) -> ProjectEditVersion:
        return self.correlation.edit_version


@dataclass(frozen=True, slots=True)
class ExpectedMediaAcceptCurrentRequest:
    correlation: ExpectedMediaRecoveryCorrelation
    asset_id: EntityId
    observation: AssetMediaObservation
    confirmed: bool = True
    transaction_id: EntityId = field(
        default_factory=lambda: _default_transaction_id(
            ExpectedMediaOperation.ACCEPT_CURRENT
        )
    )

    @property
    def operation(self) -> ExpectedMediaOperation:
        return ExpectedMediaOperation.ACCEPT_CURRENT

    def __post_init__(self) -> None:
        _validate_request_common(
            self.correlation,
            self.observation,
            self.confirmed,
            self.transaction_id,
        )
        object.__setattr__(self, "asset_id", validate_entity_id(self.asset_id))
        _validate_request_asset_correlation(self.correlation, self.asset_id)

    @property
    def expected(self) -> ProjectEditVersion:
        return self.correlation.edit_version


@dataclass(frozen=True, slots=True)
class ExpectedMediaRelinkRequest:
    correlation: ExpectedMediaRecoveryCorrelation
    asset_id: EntityId
    candidate: Asset
    observation: AssetMediaObservation
    confirmed: bool = True
    transaction_id: EntityId = field(
        default_factory=lambda: _default_transaction_id(ExpectedMediaOperation.RELINK)
    )

    @property
    def operation(self) -> ExpectedMediaOperation:
        return ExpectedMediaOperation.RELINK

    def __post_init__(self) -> None:
        _validate_request_common(
            self.correlation,
            self.observation,
            self.confirmed,
            self.transaction_id,
        )
        object.__setattr__(self, "asset_id", validate_entity_id(self.asset_id))
        _validate_request_asset_correlation(self.correlation, self.asset_id)
        if type(self.candidate) is not Asset:
            raise TypeError("candidate must be an exact Asset")
        object.__setattr__(self, "candidate", _copy_asset(self.candidate))

    @property
    def expected(self) -> ProjectEditVersion:
        return self.correlation.edit_version


ExpectedMediaRecoveryRequest: TypeAlias = (
    ExpectedMediaImportRequest
    | ExpectedMediaReplaceRequest
    | ExpectedMediaAcceptCurrentRequest
    | ExpectedMediaRelinkRequest
)


def _capture_expected_media_recovery_correlation(
    session: ProjectSession,
    *,
    asset_id: EntityId,
    target: SemanticMediaTarget,
    observation: AssetMediaObservation,
) -> ExpectedMediaRecoveryCorrelation:
    """Capture the private request correlation at observation completion."""
    if not isinstance(session, ProjectSession):
        raise TypeError("session must be a ProjectSession")
    if not isinstance(target, (LocalSemanticMediaTarget, OpaqueLegacyMediaTarget)):
        raise TypeError("target must be a SemanticMediaTarget")
    if not isinstance(
        observation,
        (AssetObservedMedia, AssetUnavailableMedia, AssetUnresolvedMedia),
    ):
        raise TypeError("observation must be a closed AssetMediaObservation")
    asset_id = validate_entity_id(asset_id)
    if observation.asset_id != asset_id:
        raise ValueError("observation asset identity must match asset_id")
    context = session._observe_source_context()
    return ExpectedMediaRecoveryCorrelation(
        edit_version=session.editing.observe().version,
        source_context_id=context.source_context_id,
        source_context_revision=context.source_context_revision,
        asset_id=asset_id,
        target=target,
        location=_observation_location(observation),
    )


def import_expected_media_asset(
    session: ProjectSession,
    request: ExpectedMediaImportRequest,
) -> ExpectedMediaMutationResult:
    return _execute(session, request)


def replace_expected_media_asset(
    session: ProjectSession,
    request: ExpectedMediaReplaceRequest,
) -> ExpectedMediaMutationResult:
    return _execute(session, request)


def accept_current_media(
    session: ProjectSession,
    request: ExpectedMediaAcceptCurrentRequest,
) -> ExpectedMediaMutationResult:
    return _execute(session, request)


def relink_expected_media_asset(
    session: ProjectSession,
    request: ExpectedMediaRelinkRequest,
) -> ExpectedMediaMutationResult:
    return _execute(session, request)


def execute_expected_media_recovery(
    session: ProjectSession,
    request: ExpectedMediaRecoveryRequest,
) -> ExpectedMediaMutationResult:
    return _execute(session, request)


def _validate_request_common(
    correlation: ExpectedMediaRecoveryCorrelation,
    observation: AssetMediaObservation,
    confirmed: bool,
    transaction_id: EntityId,
) -> None:
    if not isinstance(correlation, ExpectedMediaRecoveryCorrelation):
        raise TypeError(
            "correlation must be an ExpectedMediaRecoveryCorrelation"
        )
    if not isinstance(
        observation,
        (AssetObservedMedia, AssetUnavailableMedia, AssetUnresolvedMedia),
    ):
        raise TypeError("observation must be a closed AssetMediaObservation")
    if not isinstance(confirmed, bool):
        raise TypeError("confirmed must be a bool")
    validate_entity_id(transaction_id)


def _validate_request_asset_correlation(
    correlation: ExpectedMediaRecoveryCorrelation,
    asset_id: EntityId,
) -> None:
    if correlation.asset_id != validate_entity_id(asset_id):
        raise ValueError("request correlation asset identity must match request")
    if correlation.target is None:
        raise ValueError("request correlation must carry an observation target")


def _execute(
    session: ProjectSession,
    request: ExpectedMediaRecoveryRequest,
) -> ExpectedMediaMutationResult:
    if not isinstance(session, ProjectSession):
        raise TypeError("session must be a ProjectSession")
    if not isinstance(
        request,
        (
            ExpectedMediaImportRequest,
            ExpectedMediaReplaceRequest,
            ExpectedMediaAcceptCurrentRequest,
            ExpectedMediaRelinkRequest,
        ),
    ):
        raise TypeError("request must be an ExpectedMediaRecoveryRequest")

    observed = session.observe()
    before = _state_from_observation(observed, _request_asset_id(request))
    revision = observed.state.project_revision

    if not request.confirmed:
        return _cancelled(request, before, revision)

    if observed.state.status is ProjectSessionStatus.CLOSED:
        return _failed(
            request,
            before,
            revision,
            ProjectEditingError(
                ProjectEditingErrorCode.SESSION_STALE,
                "Project Session is terminal",
                details={"reason": "session_closed"},
            ),
        )

    context = session._observe_source_context()
    actual = _actual_correlation(session, request, before, context)
    mismatch = _correlation_mismatch(
        request.correlation.edit_version,
        observed.editing.version,
    )
    if mismatch is not None:
        return _stale(
            request,
            before,
            expected=request.correlation,
            actual=actual,
            reason=mismatch,
        )
    if (
        request.correlation.source_context_id != context.source_context_id
        or request.correlation.source_context_revision
        != context.source_context_revision
    ):
        return _stale(
            request,
            before,
            expected=request.correlation,
            actual=actual,
            reason=ExpectedMediaMutationReason.SOURCE_CONTEXT_CHANGED,
        )
    if not _request_observation_correlation_matches(request, before):
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.OBSERVATION_NOT_FRESH,
        )

    if isinstance(request, ExpectedMediaImportRequest):
        return _prepare_import(session, request, before, revision)
    if isinstance(request, ExpectedMediaReplaceRequest):
        return _prepare_replace(session, request, before, revision)
    if isinstance(request, ExpectedMediaAcceptCurrentRequest):
        return _prepare_accept(session, request, before, revision)
    return _prepare_relink(session, request, before, revision)


def _prepare_import(
    session: ProjectSession,
    request: ExpectedMediaImportRequest,
    before: ExpectedMediaAssetState,
    revision: int,
) -> ExpectedMediaMutationResult:
    candidate = request.candidate
    if before.asset is not None:
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.INVALID_REQUEST,
            (("reason", "asset_id_already_exists"),),
        )
    evidence_error = _validate_candidate_evidence(
        candidate,
        request.observation,
        require_baseline=True,
    )
    if evidence_error is not None:
        return _evidence_rejection(request, before, revision, evidence_error)
    after_asset = _copy_asset(candidate)
    return _commit(
        session,
        request,
        before,
        ExpectedMediaAssetState(candidate.id, after_asset),
        revision,
    )


def _prepare_replace(
    session: ProjectSession,
    request: ExpectedMediaReplaceRequest,
    before: ExpectedMediaAssetState,
    revision: int,
) -> ExpectedMediaMutationResult:
    if before.asset is None:
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.INVALID_REQUEST,
            (("reason", "asset_id_not_found"),),
        )
    if request.candidate.id != request.asset_id:
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.INVALID_REQUEST,
            (("reason", "replacement_identity_mismatch"),),
        )
    evidence_error = _validate_candidate_evidence(
        request.candidate,
        request.observation,
        require_baseline=True,
    )
    if evidence_error is not None:
        return _evidence_rejection(request, before, revision, evidence_error)
    return _commit(
        session,
        request,
        before,
        ExpectedMediaAssetState(request.asset_id, _copy_asset(request.candidate)),
        revision,
    )


def _prepare_accept(
    session: ProjectSession,
    request: ExpectedMediaAcceptCurrentRequest,
    before: ExpectedMediaAssetState,
    revision: int,
) -> ExpectedMediaMutationResult:
    if before.asset is None:
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.INVALID_REQUEST,
            (("reason", "asset_id_not_found"),),
        )
    current = before.asset
    if isinstance(current.semantic_media_target, OpaqueLegacyMediaTarget):
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.UNSUPPORTED_LOCATOR,
        )
    if current.expected_media_baseline is not None:
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.BASELINE_ALREADY_PRESENT,
        )
    evidence_error = _validate_asset_evidence(current, request.observation)
    if evidence_error is not None:
        return _evidence_rejection(request, before, revision, evidence_error)
    accepted = Asset(
        id=current.id,
        name=current.name,
        semantic_media_target=current.semantic_media_target,
        expected_media_baseline=request.observation.revision_signature,
        streams=current.streams,
        metadata=current.metadata,
    )
    return _commit(
        session,
        request,
        before,
        ExpectedMediaAssetState(current.id, accepted),
        revision,
    )


def _prepare_relink(
    session: ProjectSession,
    request: ExpectedMediaRelinkRequest,
    before: ExpectedMediaAssetState,
    revision: int,
) -> ExpectedMediaMutationResult:
    if before.asset is None:
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.INVALID_REQUEST,
            (("reason", "asset_id_not_found"),),
        )
    current = before.asset
    candidate = request.candidate
    if candidate.id != request.asset_id:
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.INVALID_REQUEST,
            (("reason", "relink_identity_mismatch"),),
        )
    if not isinstance(candidate.semantic_media_target, LocalSemanticMediaTarget):
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.INVALID_LOCATION,
        )
    if candidate.streams != current.streams:
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.STREAM_STRUCTURE_MISMATCH,
        )
    if candidate.expected_media_baseline not in (
        None,
        current.expected_media_baseline,
    ):
        return _rejected(
            request,
            before,
            revision,
            ExpectedMediaMutationReason.MEDIA_REVISION_MISMATCH,
        )
    evidence_error = _validate_asset_evidence(candidate, request.observation)
    if evidence_error is not None:
        return _evidence_rejection(request, before, revision, evidence_error)
    if current.expected_media_baseline is not None:
        comparison = compare_media_revision_signatures(
            _expected_view_for_observation(
                current.id,
                current.expected_media_baseline,
                request.observation,
            ),
            request.observation,
            purpose=MediaComparisonPurpose.RELINK_CANDIDATE,
        )
        if isinstance(comparison, MediaBaselineChanged):
            reason = _comparison_reason(comparison)
            return _rejected(request, before, revision, reason)
        if not isinstance(comparison, MediaBaselineMatch):
            return _rejected(
                request,
                before,
                revision,
                ExpectedMediaMutationReason.MEDIA_REVISION_MISMATCH,
            )
    relinked = Asset(
        id=current.id,
        name=current.name,
        semantic_media_target=candidate.semantic_media_target,
        expected_media_baseline=current.expected_media_baseline,
        streams=current.streams,
        metadata=current.metadata,
    )
    return _commit(
        session,
        request,
        before,
        ExpectedMediaAssetState(current.id, relinked),
        revision,
    )


def _commit(
    session: ProjectSession,
    request: ExpectedMediaRecoveryRequest,
    before: ExpectedMediaAssetState,
    after: ExpectedMediaAssetState,
    revision: int,
) -> ExpectedMediaMutationResult:
    if isinstance(request, ExpectedMediaImportRequest):
        before_change = AssetAbsentState(request.candidate.id)
        after_change = AssetPresentState(after.asset)
    else:
        if before.asset is None or after.asset is None:
            raise AssertionError("non-import Asset mutation requires both states")
        before_change = AssetPresentState(before.asset)
        after_change = AssetPresentState(after.asset)
    transaction = ProjectMutationTransaction(
        session_id=request.expected.session_id,
        project_id=request.expected.project_id,
        sequence_id=request.expected.sequence_id,
        graph_id=None,
        expected_project_revision=revision,
        transaction_id=request.transaction_id,
        name=f"Expected media {request.operation.value}",
        impact_summary=("asset", "expected_media"),
        origin=ProjectMutationOrigin.MEDIA,
        changes=ProjectChangeSet((AssetChange(before_change, after_change),)),
    )
    edit = session._execute_asset_transaction(
        transaction,
        expected_source_context_id=request.correlation.source_context_id,
        expected_source_context_revision=request.correlation.source_context_revision,
    )
    current = session.observe()
    current_state = _state_from_observation(current, before.asset_id)
    if edit.status is ProjectEditStatus.COMMITTED:
        return ExpectedMediaCommitted(
            operation=request.operation,
            asset_id=before.asset_id,
            before=before,
            after=current_state,
            project_revision_before=revision,
            project_revision_after=current.state.project_revision,
            transaction_id=request.transaction_id,
            entry_id=edit.entry_id,
        )
    if edit.status is ProjectEditStatus.NO_OP:
        return ExpectedMediaNoOp(
            operation=request.operation,
            asset_id=before.asset_id,
            state=current_state,
            project_revision=current.state.project_revision,
            transaction_id=request.transaction_id,
        )
    if edit.status is ProjectEditStatus.CANCELLED:
        return _cancelled(request, current_state, current.state.project_revision)
    if edit.error is None:
        return _failed(
            request,
            current_state,
            current.state.project_revision,
            None,
        )
    if edit.error.code in (
        ProjectEditingErrorCode.SESSION_STALE,
        ProjectEditingErrorCode.PROJECT_STALE,
        ProjectEditingErrorCode.TARGET_STALE,
    ):
        current_context = session._observe_source_context()
        actual = _actual_correlation(
            session,
            request,
            current_state,
            current_context,
        )
        if _source_context_correlation_differs(request.correlation, actual):
            return _stale(
                request,
                current_state,
                expected=request.correlation,
                actual=actual,
                reason=ExpectedMediaMutationReason.SOURCE_CONTEXT_CHANGED,
            )
        if _edit_correlation_differs(request.correlation, actual):
            return _stale(
                request,
                current_state,
                expected=request.correlation,
                actual=actual,
                reason=ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED,
            )
        return _failed(
            request,
            current_state,
            current.state.project_revision,
            edit.error,
        )
    return _failed(
        request,
        current_state,
        current.state.project_revision,
        edit.error,
    )


def _validate_candidate_evidence(
    candidate: Asset,
    observation: AssetMediaObservation,
    *,
    require_baseline: bool,
) -> ExpectedMediaMutationReason | None:
    if not isinstance(candidate.semantic_media_target, LocalSemanticMediaTarget):
        return ExpectedMediaMutationReason.UNSUPPORTED_LOCATOR
    evidence_error = _validate_asset_evidence(candidate, observation)
    if evidence_error is not None:
        return evidence_error
    if candidate.expected_media_baseline is None:
        return (
            ExpectedMediaMutationReason.BASELINE_REQUIRED
            if require_baseline
            else None
        )
    if not isinstance(observation, AssetObservedMedia):
        return ExpectedMediaMutationReason.OBSERVATION_UNAVAILABLE
    if candidate.expected_media_baseline != observation.revision_signature:
        return ExpectedMediaMutationReason.MEDIA_REVISION_MISMATCH
    return None


def _validate_asset_evidence(
    asset: Asset,
    observation: AssetMediaObservation,
) -> ExpectedMediaMutationReason | None:
    if not isinstance(observation, AssetObservedMedia):
        return _observation_reason(observation)
    if observation.asset_id != asset.id:
        return ExpectedMediaMutationReason.INVALID_LOCATION
    target = asset.semantic_media_target
    if not isinstance(target, LocalSemanticMediaTarget):
        return ExpectedMediaMutationReason.UNSUPPORTED_LOCATOR
    if observation.location.resolved_location_key != target.resolved_location_key:
        return ExpectedMediaMutationReason.INVALID_LOCATION
    physical = {
        stream.container_stream_index: stream
        for stream in observation.revision_signature.physical_streams
    }
    seen_indexes: set[int] = set()
    for stream in asset.streams:
        binding = stream.binding
        if binding is None:
            return ExpectedMediaMutationReason.BINDING_MISMATCH
        physical_stream = physical.get(binding.container_stream_index)
        if physical_stream is None:
            return ExpectedMediaMutationReason.STREAM_STRUCTURE_MISMATCH
        if (
            binding.kind is not stream.kind
            or binding.kind is not physical_stream.kind
            or (
                binding.format_stream_id is not None
                and binding.format_stream_id != physical_stream.format_stream_id
            )
        ):
            return ExpectedMediaMutationReason.BINDING_MISMATCH
        if not _stream_facts_match(stream, physical_stream):
            return ExpectedMediaMutationReason.STREAM_STRUCTURE_MISMATCH
        seen_indexes.add(binding.container_stream_index)
    if seen_indexes != set(physical):
        return ExpectedMediaMutationReason.STREAM_STRUCTURE_MISMATCH
    return None


def _stream_facts_match(stream: object, physical: object) -> bool:
    if stream.duration != physical.duration:  # type: ignore[attr-defined]
        return False
    if stream.presentation_offset != physical.presentation_offset:  # type: ignore[attr-defined]
        return False
    if stream.kind.value == "video":  # type: ignore[attr-defined]
        return (
            stream.frame_rate == physical.frame_rate  # type: ignore[attr-defined]
            and stream.frame_rate_mode == physical.frame_rate_mode  # type: ignore[attr-defined]
            and stream.display_transform == physical.display_transform  # type: ignore[attr-defined]
        )
    return stream.sample_rate == physical.sample_rate  # type: ignore[attr-defined]


def _expected_view_for_observation(
    asset_id: EntityId,
    baseline: ExpectedMediaBaseline,
    observation: AssetObservedMedia,
) -> ExpectedAssetMediaBaselineView:
    return ExpectedAssetMediaBaselineView(
        asset_id=asset_id,
        expected_location=ExpectedMediaLocation(
            uri=observation.location.requested_uri,
            uri_kind=observation.location.uri_kind,
            resolved_location_key=observation.location.resolved_location_key,
        ),
        revision_signature=baseline,
    )


def _comparison_reason(
    comparison: MediaBaselineChanged,
) -> ExpectedMediaMutationReason:
    mismatch_values = {value.value for value in comparison.mismatches}
    if "stream_set_changed" in mismatch_values or "stream_fact_changed" in mismatch_values:
        return ExpectedMediaMutationReason.STREAM_STRUCTURE_MISMATCH
    return ExpectedMediaMutationReason.MEDIA_REVISION_MISMATCH


def _observation_reason(
    observation: AssetMediaObservation,
) -> ExpectedMediaMutationReason:
    if isinstance(observation, AssetUnresolvedMedia):
        if observation.reason is MediaObservationReason.UNSUPPORTED_LOCATOR:
            return ExpectedMediaMutationReason.UNSUPPORTED_LOCATOR
        if observation.reason is MediaObservationReason.INVALID_LOCATION:
            return ExpectedMediaMutationReason.INVALID_LOCATION
        if observation.reason is MediaObservationReason.OBSERVATION_CHANGED:
            return ExpectedMediaMutationReason.OBSERVATION_CHANGED
    if isinstance(observation, AssetUnavailableMedia):
        if (
            observation.reason
            is MediaObservationReason.TARGET_NOT_ADDRESSABLE_ON_HOST
        ):
            return ExpectedMediaMutationReason.TARGET_NOT_ADDRESSABLE_ON_HOST
    return ExpectedMediaMutationReason.OBSERVATION_UNAVAILABLE


def _request_asset_id(request: ExpectedMediaRecoveryRequest) -> EntityId:
    if isinstance(request, ExpectedMediaImportRequest):
        return request.candidate.id
    return request.asset_id


def _state_from_observation(observation: object, asset_id: EntityId) -> ExpectedMediaAssetState:
    if (
        not hasattr(observation, "project")
        or observation.project is None  # type: ignore[attr-defined]
    ):
        return ExpectedMediaAssetState(asset_id, None)
    for asset in observation.project.assets:  # type: ignore[attr-defined]
        if asset.id == asset_id:
            return ExpectedMediaAssetState(asset_id, _copy_asset(asset))
    return ExpectedMediaAssetState(asset_id, None)


def _copy_asset(asset: Asset) -> Asset:
    copied = deepcopy(asset)
    if type(copied) is not Asset:
        raise TypeError("copied Asset must remain an exact Asset")
    return copied


def _correlation_mismatch(
    expected: ProjectEditVersion,
    current: ProjectEditVersion,
) -> ExpectedMediaMutationReason | None:
    if expected.session_id != current.session_id:
        return ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED
    if expected.project_id != current.project_id:
        return ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED
    if expected.project_revision != current.project_revision:
        return ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED
    if expected.sequence_id != current.sequence_id:
        return ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED
    if expected.graph_id != current.graph_id:
        return ExpectedMediaMutationReason.PROJECT_REVISION_CHANGED
    return None


def _observation_location(
    observation: AssetMediaObservation,
) -> MediaLocationObservation | None:
    return observation.location


def _request_observation_target(
    request: ExpectedMediaRecoveryRequest,
    before: ExpectedMediaAssetState,
) -> SemanticMediaTarget | None:
    if isinstance(request, ExpectedMediaImportRequest):
        return request.candidate.semantic_media_target
    if isinstance(request, ExpectedMediaReplaceRequest):
        return request.candidate.semantic_media_target
    if isinstance(request, ExpectedMediaRelinkRequest):
        return request.candidate.semantic_media_target
    return None if before.asset is None else before.asset.semantic_media_target


def _request_observation_correlation_matches(
    request: ExpectedMediaRecoveryRequest,
    before: ExpectedMediaAssetState,
) -> bool:
    correlation = request.correlation
    return (
        correlation.asset_id == _request_asset_id(request)
        and correlation.target == _request_observation_target(request, before)
        and correlation.location == _observation_location(request.observation)
    )


def _actual_correlation(
    session: ProjectSession,
    request: ExpectedMediaRecoveryRequest,
    state: ExpectedMediaAssetState,
    context: object,
) -> ExpectedMediaRecoveryCorrelation:
    if not hasattr(context, "source_context_id"):
        raise TypeError("context must be a ProjectSession source context")
    target = None if state.asset is None else state.asset.semantic_media_target
    return ExpectedMediaRecoveryCorrelation(
        edit_version=session.editing.observe().version,
        source_context_id=context.source_context_id,  # type: ignore[attr-defined]
        source_context_revision=context.source_context_revision,  # type: ignore[attr-defined]
        asset_id=_request_asset_id(request),
        target=target,
        location=_location_for_target(target),
    )


def _location_for_target(
    target: SemanticMediaTarget | None,
) -> MediaLocationObservation | None:
    if not isinstance(target, LocalSemanticMediaTarget):
        return None
    return MediaLocationObservation(
        requested_uri=target.normalized_absolute_path,
        uri_kind=MediaUriKind.ABSOLUTE_LOCAL,
        resolved_location_key=target.resolved_location_key,
    )


def _source_context_correlation_differs(
    expected: ExpectedMediaRecoveryCorrelation,
    actual: ExpectedMediaRecoveryCorrelation,
) -> bool:
    return (
        expected.source_context_id != actual.source_context_id
        or expected.source_context_revision != actual.source_context_revision
    )


def _edit_correlation_differs(
    expected: ExpectedMediaRecoveryCorrelation,
    actual: ExpectedMediaRecoveryCorrelation,
) -> bool:
    return _correlation_mismatch(expected.edit_version, actual.edit_version) is not None


def _cancelled(
    request: ExpectedMediaRecoveryRequest,
    state: ExpectedMediaAssetState,
    revision: int,
) -> ExpectedMediaMutationResult:
    return ExpectedMediaCancelled(
        operation=request.operation,
        asset_id=state.asset_id,
        state=state,
        project_revision=revision,
        transaction_id=request.transaction_id,
    )


def _stale(
    request: ExpectedMediaRecoveryRequest,
    state: ExpectedMediaAssetState,
    *,
    expected: ExpectedMediaRecoveryCorrelation,
    actual: ExpectedMediaRecoveryCorrelation,
    reason: ExpectedMediaMutationReason,
) -> ExpectedMediaMutationResult:
    return ExpectedMediaStale(
        operation=request.operation,
        asset_id=state.asset_id,
        state=state,
        transaction_id=request.transaction_id,
        reason=reason,
        expected=expected,
        actual=actual,
    )


def _rejected(
    request: ExpectedMediaRecoveryRequest,
    state: ExpectedMediaAssetState,
    revision: int,
    reason: ExpectedMediaMutationReason,
    details: tuple[tuple[str, str], ...] = (),
) -> ExpectedMediaMutationResult:
    return ExpectedMediaRejected(
        operation=request.operation,
        asset_id=state.asset_id,
        state=state,
        project_revision=revision,
        transaction_id=request.transaction_id,
        reason=reason,
        details=details,
    )


def _failed(
    request: ExpectedMediaRecoveryRequest,
    state: ExpectedMediaAssetState,
    revision: int,
    error: ProjectEditingError | None,
) -> ExpectedMediaMutationResult:
    if error is None:
        editing_error_code = ProjectEditingErrorCode.TRANSACTION_FAILED
        cause_code = None
        cause_path = None
        details: Mapping[str, object] = {"reason": "editing_error_missing"}
    else:
        editing_error_code = error.code
        cause_code = error.cause_code
        cause_path = error.cause_path
        details = error.details
    failure = ExpectedMediaEditingFailure(
        editing_error_code,
        cause_code,
        cause_path,
        details,
    )
    return ExpectedMediaFailed(
        operation=request.operation,
        asset_id=state.asset_id,
        state=state,
        project_revision=revision,
        transaction_id=request.transaction_id,
        failure=failure,
    )


def _evidence_rejection(
    request: ExpectedMediaRecoveryRequest,
    state: ExpectedMediaAssetState,
    revision: int,
    reason: ExpectedMediaMutationReason,
) -> ExpectedMediaMutationResult:
    if reason in (
        ExpectedMediaMutationReason.OBSERVATION_CHANGED,
        ExpectedMediaMutationReason.OBSERVATION_UNAVAILABLE,
        ExpectedMediaMutationReason.TARGET_NOT_ADDRESSABLE_ON_HOST,
    ):
        return ExpectedMediaFailed(
            operation=request.operation,
            asset_id=state.asset_id,
            state=state,
            project_revision=revision,
            transaction_id=request.transaction_id,
            failure=ExpectedMediaObservationFailure(
                reason,
                (("reason", reason.value),),
            ),
        )
    return _rejected(request, state, revision, reason, (("reason", reason.value),))
