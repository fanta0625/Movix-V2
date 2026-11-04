"""Closed shared preflight issue vocabulary and deterministic ordering."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TypeAlias

from movix.core import (
    ContainerStreamBinding,
    PhysicalStreamSignature,
    StreamKind,
)
from movix.media import (
    ColorReadinessState,
    LutResolutionState,
    MediaBaselineChanged,
)
from movix.program import (
    ProgramCapabilityRequirement,
    ProgramSourceDependency,
    ProgramSourceKey,
)

from ._correlation import (
    ConsumerPreflightCorrelationField,
    CorrelationComponentOwnerKind,
    RevisionRelation,
    _require_id,
    _require_revision,
)
from ._evidence import (
    CapabilityEvidenceScope,
    CapabilityUnknownReason,
    CapabilitySupport,
    MediaDecodeStatus,
)


class ProgramSourceFactField(str, Enum):
    FIRST_PRESENTATION_TIME = "first_presentation_time"
    PRESENTATION_OFFSET = "presentation_offset"
    DECLARED_DURATION = "declared_duration"
    FRAME_RATE_MODE = "frame_rate_mode"
    FRAME_RATE = "frame_rate"
    DISPLAY_TRANSFORM = "display_transform"
    DECLARED_SAMPLE_RATE = "declared_sample_rate"
    CODED_WIDTH_PIXELS = "coded_width_pixels"
    CODED_HEIGHT_PIXELS = "coded_height_pixels"
    PIXEL_ASPECT_RATIO = "pixel_aspect_ratio"
    AUDIO_CHANNEL_COUNT = "audio_channel_count"


class ProgramPreflightInvalidCode(str, Enum):
    CONSUMER_KIND_MISMATCH = "consumer_kind_mismatch"
    CORRELATION_COMPONENT_MISMATCH = "correlation_component_mismatch"
    FOREIGN_ORIGIN_COMPONENT = "foreign_origin_component"
    COMPONENT_REVISION_MISMATCH = "component_revision_mismatch"
    MISSING_ASSET_EVIDENCE = "missing_asset_evidence"
    DUPLICATE_ASSET_EVIDENCE = "duplicate_asset_evidence"
    UNEXPECTED_ASSET_EVIDENCE = "unexpected_asset_evidence"
    CONTRADICTORY_ASSET_EVIDENCE = "contradictory_asset_evidence"
    MISSING_STREAM_EVIDENCE = "missing_stream_evidence"
    DUPLICATE_STREAM_EVIDENCE = "duplicate_stream_evidence"
    UNEXPECTED_STREAM_EVIDENCE = "unexpected_stream_evidence"
    CONTRADICTORY_STREAM_EVIDENCE = "contradictory_stream_evidence"
    MISSING_CAPABILITY_EVIDENCE = "missing_capability_evidence"
    DUPLICATE_CAPABILITY_EVIDENCE = "duplicate_capability_evidence"
    UNEXPECTED_CAPABILITY_EVIDENCE = "unexpected_capability_evidence"
    CONTRADICTORY_CAPABILITY_EVIDENCE = "contradictory_capability_evidence"


class ProgramPreflightStaleCode(str, Enum):
    REQUEST_SUPERSEDED = "request_superseded"
    ORIGIN_SUPERSEDED = "origin_superseded"
    RUNTIME_GENERATION_CHANGED = "runtime_generation_changed"
    CONSUMER_GENERATION_CHANGED = "consumer_generation_changed"
    PROGRAM_CORRELATION_CHANGED = "program_correlation_changed"
    SOURCE_CONTEXT_CHANGED = "source_context_changed"
    EXPECTED_MEDIA_CHANGED = "expected_media_changed"
    MEDIA_OBSERVATION_CHANGED = "media_observation_changed"
    CAPABILITY_OBSERVATION_CHANGED = "capability_observation_changed"
    POLICY_CHANGED = "policy_changed"


class ProgramPreflightBlockedCode(str, Enum):
    MEDIA_MISSING = "media_missing"
    MEDIA_OFFLINE = "media_offline"
    MEDIA_CHANGED = "media_changed"
    MEDIA_VALIDATION_PENDING = "media_validation_pending"
    MEDIA_VALIDATION_FAILED = "media_validation_failed"
    MEDIA_OBSERVATION_UNKNOWN = "media_observation_unknown"
    MEDIA_OBSERVATION_FAILED = "media_observation_failed"
    MEDIA_DECODE_FAILED = "media_decode_failed"
    MEDIA_DECODE_UNKNOWN = "media_decode_unknown"
    BINDING_MISSING = "binding_missing"
    BINDING_INDEX_MISMATCH = "binding_index_mismatch"
    BINDING_KIND_MISMATCH = "binding_kind_mismatch"
    BINDING_FORMAT_ID_MISMATCH = "binding_format_id_mismatch"
    SOURCE_PRESENTATION_TIMING_MISSING = "source_presentation_timing_missing"
    SOURCE_DECLARATION_FACT_MISSING = "source_declaration_fact_missing"
    SOURCE_DECLARATION_MISMATCH = "source_declaration_mismatch"
    VIDEO_CODED_RASTER_MISSING = "video_coded_raster_missing"
    VIDEO_PIXEL_ASPECT_RATIO_MISSING = "video_pixel_aspect_ratio_missing"
    MEDIA_AUDIO_LAYOUT_UNSUPPORTED = "media_audio_layout_unsupported"
    MEDIA_AUDIO_LAYOUT_UNKNOWN = "media_audio_layout_unknown"
    CAPABILITY_UNSUPPORTED = "capability_unsupported"
    CAPABILITY_UNKNOWN = "capability_unknown"
    COLOR_CONFIRMATION_REQUIRED = "color_confirmation_required"
    COLOR_CONFLICT = "color_conflict"
    COLOR_UNSUPPORTED = "color_unsupported"
    COLOR_UNKNOWN = "color_unknown"
    COLOR_STALE = "color_stale"
    LUT_MISSING = "lut_missing"
    LUT_SIZE_MISMATCH = "lut_size_mismatch"
    COLOR_BINDING_MISMATCH = "color_binding_mismatch"


class ProgramMediaRecoveryAction(str, Enum):
    RETRY_MEDIA = "retry_media"
    RECHECK_MEDIA = "recheck_media"
    RELINK = "relink"
    REPLACE = "replace"
    RESELECT_STREAM = "reselect_stream"
    SHOW_MEDIA_DETAILS = "show_media_details"
    CHECK_INPUT_COLOR = "check_input_color"


@dataclass(frozen=True, slots=True)
class ProgramPreflightCombinationIssue:
    code: ProgramPreflightInvalidCode
    field: ConsumerPreflightCorrelationField

    def __post_init__(self) -> None:
        if self.code not in (
            ProgramPreflightInvalidCode.CONSUMER_KIND_MISMATCH,
            ProgramPreflightInvalidCode.CORRELATION_COMPONENT_MISMATCH,
        ):
            raise ValueError("invalid code for ProgramPreflightCombinationIssue")
        if not isinstance(self.field, ConsumerPreflightCorrelationField):
            raise TypeError("field must be a ConsumerPreflightCorrelationField")


@dataclass(frozen=True, slots=True)
class ProgramPreflightOriginIssue:
    code: ProgramPreflightInvalidCode
    field: ConsumerPreflightCorrelationField
    expected_owner_id: str
    actual_owner_id: str

    def __post_init__(self) -> None:
        if self.code is not ProgramPreflightInvalidCode.FOREIGN_ORIGIN_COMPONENT:
            raise ValueError("invalid code for ProgramPreflightOriginIssue")
        if not isinstance(self.field, ConsumerPreflightCorrelationField):
            raise TypeError("field must be a ConsumerPreflightCorrelationField")
        _require_id(self.expected_owner_id, "expected_owner_id")
        _require_id(self.actual_owner_id, "actual_owner_id")


@dataclass(frozen=True, slots=True)
class ProgramPreflightRevisionIssue:
    code: ProgramPreflightInvalidCode
    owner_kind: CorrelationComponentOwnerKind
    owner_id: str
    expected_revision: int
    actual_revision: int
    relation: RevisionRelation

    def __post_init__(self) -> None:
        if self.code is not ProgramPreflightInvalidCode.COMPONENT_REVISION_MISMATCH:
            raise ValueError("invalid code for ProgramPreflightRevisionIssue")
        if not isinstance(self.owner_kind, CorrelationComponentOwnerKind):
            raise TypeError("owner_kind must be a CorrelationComponentOwnerKind")
        _require_id(self.owner_id, "owner_id")
        _require_revision(self.expected_revision, "expected_revision")
        _require_revision(self.actual_revision, "actual_revision")
        if not isinstance(self.relation, RevisionRelation):
            raise TypeError("relation must be a RevisionRelation")
        if self.relation is RevisionRelation.OLDER and not (
            self.actual_revision < self.expected_revision
        ):
            raise ValueError("OLDER relation does not match revisions")
        if self.relation is RevisionRelation.AHEAD and not (
            self.actual_revision > self.expected_revision
        ):
            raise ValueError("AHEAD relation does not match revisions")


def _require_asset_id(value: object) -> str:
    return _require_id(value, "asset_id")


@dataclass(frozen=True, slots=True)
class ProgramPreflightAssetSetIssue:
    code: ProgramPreflightInvalidCode
    asset_id: str

    def __post_init__(self) -> None:
        if self.code not in (
            ProgramPreflightInvalidCode.MISSING_ASSET_EVIDENCE,
            ProgramPreflightInvalidCode.DUPLICATE_ASSET_EVIDENCE,
            ProgramPreflightInvalidCode.UNEXPECTED_ASSET_EVIDENCE,
            ProgramPreflightInvalidCode.CONTRADICTORY_ASSET_EVIDENCE,
        ):
            raise ValueError("invalid code for ProgramPreflightAssetSetIssue")
        _require_asset_id(self.asset_id)


@dataclass(frozen=True, slots=True)
class ProgramPreflightStreamSetIssue:
    code: ProgramPreflightInvalidCode
    source: ProgramSourceKey

    def __post_init__(self) -> None:
        if self.code not in (
            ProgramPreflightInvalidCode.MISSING_STREAM_EVIDENCE,
            ProgramPreflightInvalidCode.DUPLICATE_STREAM_EVIDENCE,
            ProgramPreflightInvalidCode.UNEXPECTED_STREAM_EVIDENCE,
            ProgramPreflightInvalidCode.CONTRADICTORY_STREAM_EVIDENCE,
        ):
            raise ValueError("invalid code for ProgramPreflightStreamSetIssue")
        if not isinstance(self.source, ProgramSourceKey):
            raise TypeError("source must be a ProgramSourceKey")


@dataclass(frozen=True, slots=True)
class ProgramPreflightCapabilitySetIssue:
    code: ProgramPreflightInvalidCode
    requirement: ProgramCapabilityRequirement

    def __post_init__(self) -> None:
        if self.code not in (
            ProgramPreflightInvalidCode.MISSING_CAPABILITY_EVIDENCE,
            ProgramPreflightInvalidCode.DUPLICATE_CAPABILITY_EVIDENCE,
            ProgramPreflightInvalidCode.UNEXPECTED_CAPABILITY_EVIDENCE,
            ProgramPreflightInvalidCode.CONTRADICTORY_CAPABILITY_EVIDENCE,
        ):
            raise ValueError("invalid code for ProgramPreflightCapabilitySetIssue")
        if not isinstance(self.requirement, ProgramCapabilityRequirement):
            raise TypeError("requirement must be a ProgramCapabilityRequirement")


ProgramPreflightInvalidIssue: TypeAlias = (
    ProgramPreflightCombinationIssue
    | ProgramPreflightOriginIssue
    | ProgramPreflightRevisionIssue
    | ProgramPreflightAssetSetIssue
    | ProgramPreflightStreamSetIssue
    | ProgramPreflightCapabilitySetIssue
)


_MEDIA_STATE_CODES = (
    ProgramPreflightBlockedCode.MEDIA_MISSING,
    ProgramPreflightBlockedCode.MEDIA_OFFLINE,
    ProgramPreflightBlockedCode.MEDIA_OBSERVATION_UNKNOWN,
    ProgramPreflightBlockedCode.MEDIA_OBSERVATION_FAILED,
    ProgramPreflightBlockedCode.MEDIA_VALIDATION_PENDING,
    ProgramPreflightBlockedCode.MEDIA_VALIDATION_FAILED,
)


@dataclass(frozen=True, slots=True)
class ProgramPreflightAssetStateIssue:
    code: ProgramPreflightBlockedCode
    asset_id: str

    def __post_init__(self) -> None:
        if self.code not in _MEDIA_STATE_CODES:
            raise ValueError("invalid code for ProgramPreflightAssetStateIssue")
        _require_asset_id(self.asset_id)

    @property
    def recovery_actions(self) -> tuple[ProgramMediaRecoveryAction, ...]:
        return _recovery_actions_for_code(self.code)


@dataclass(frozen=True, slots=True)
class ProgramPreflightAssetChangedIssue:
    code: ProgramPreflightBlockedCode
    asset_id: str
    comparison: MediaBaselineChanged

    def __post_init__(self) -> None:
        if self.code is not ProgramPreflightBlockedCode.MEDIA_CHANGED:
            raise ValueError("invalid code for ProgramPreflightAssetChangedIssue")
        _require_asset_id(self.asset_id)
        if not isinstance(self.comparison, MediaBaselineChanged):
            raise TypeError("comparison must be a MediaBaselineChanged")

    @property
    def recovery_actions(self) -> tuple[ProgramMediaRecoveryAction, ...]:
        return _recovery_actions_for_code(self.code)


@dataclass(frozen=True, slots=True)
class ProgramPreflightDecodeIssue:
    code: ProgramPreflightBlockedCode
    source: ProgramSourceKey
    observed_container_stream_index: int
    decode_status: MediaDecodeStatus

    def __post_init__(self) -> None:
        if self.code not in (
            ProgramPreflightBlockedCode.MEDIA_DECODE_FAILED,
            ProgramPreflightBlockedCode.MEDIA_DECODE_UNKNOWN,
        ):
            raise ValueError("invalid code for ProgramPreflightDecodeIssue")
        if not isinstance(self.source, ProgramSourceKey):
            raise TypeError("source must be a ProgramSourceKey")
        if (
            isinstance(self.observed_container_stream_index, bool)
            or not isinstance(self.observed_container_stream_index, int)
            or self.observed_container_stream_index < 0
        ):
            raise ValueError("observed_container_stream_index must be non-negative")
        if not isinstance(self.decode_status, MediaDecodeStatus):
            raise TypeError("decode_status must be a MediaDecodeStatus")
        expected = (
            MediaDecodeStatus.FAILED
            if self.code is ProgramPreflightBlockedCode.MEDIA_DECODE_FAILED
            else MediaDecodeStatus.UNKNOWN
        )
        if self.decode_status is not expected:
            raise ValueError("decode_status does not match issue code")

    @property
    def recovery_actions(self) -> tuple[ProgramMediaRecoveryAction, ...]:
        return _recovery_actions_for_code(self.code)


@dataclass(frozen=True, slots=True)
class ProgramPreflightColorIssue:
    """One video source whose fresh color decision is not reliable."""

    code: ProgramPreflightBlockedCode
    source: ProgramSourceKey
    state: ColorReadinessState | None

    def __post_init__(self) -> None:
        expected_state = {
            ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED: (
                ColorReadinessState.CONFIRMATION_REQUIRED
            ),
            ProgramPreflightBlockedCode.COLOR_CONFLICT: (
                ColorReadinessState.CONFLICT_BLOCKED
            ),
            ProgramPreflightBlockedCode.COLOR_UNSUPPORTED: (
                ColorReadinessState.UNSUPPORTED_BLOCKED
            ),
            ProgramPreflightBlockedCode.COLOR_UNKNOWN: (
                ColorReadinessState.UNKNOWN_BLOCKED
            ),
            ProgramPreflightBlockedCode.COLOR_STALE: ColorReadinessState.STALE,
            ProgramPreflightBlockedCode.COLOR_BINDING_MISMATCH: None,
        }.get(self.code)
        if self.code not in {
            ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED,
            ProgramPreflightBlockedCode.COLOR_CONFLICT,
            ProgramPreflightBlockedCode.COLOR_UNSUPPORTED,
            ProgramPreflightBlockedCode.COLOR_UNKNOWN,
            ProgramPreflightBlockedCode.COLOR_STALE,
            ProgramPreflightBlockedCode.COLOR_BINDING_MISMATCH,
        }:
            raise ValueError("invalid code for ProgramPreflightColorIssue")
        if not isinstance(self.source, ProgramSourceKey):
            raise TypeError("source must be a ProgramSourceKey")
        if self.source.kind is not StreamKind.VIDEO:
            raise ValueError("color issues apply only to video sources")
        if self.state is not expected_state:
            raise ValueError("color issue state must match its code")

    @property
    def recovery_actions(self) -> tuple[ProgramMediaRecoveryAction, ...]:
        return _recovery_actions_for_code(self.code)


@dataclass(frozen=True, slots=True)
class ProgramPreflightLutIssue:
    """One Program video Clip whose creative LUT content is not usable.

    A creative LUT is content-addressed, so a deleted, replaced or edited file
    all mean the applied content is unavailable; a recorded grid size that the
    resolved content does not match is the only other blocking shape. Both stop
    Program Preview and Export instead of rendering without the LUT.
    """

    code: ProgramPreflightBlockedCode
    clip_id: str
    lut_id: str
    state: LutResolutionState

    def __post_init__(self) -> None:
        expected_state = {
            ProgramPreflightBlockedCode.LUT_MISSING: (
                LutResolutionState.MISSING
            ),
            ProgramPreflightBlockedCode.LUT_SIZE_MISMATCH: (
                LutResolutionState.SIZE_MISMATCH
            ),
        }.get(self.code)
        if expected_state is None:
            raise ValueError("invalid code for ProgramPreflightLutIssue")
        if not isinstance(self.clip_id, str) or not self.clip_id:
            raise ValueError("clip_id must be a non-empty identity")
        if not isinstance(self.lut_id, str) or not self.lut_id:
            raise ValueError("lut_id must be a non-empty identity")
        if self.state is not expected_state:
            raise ValueError("creative LUT issue state must match its code")


@dataclass(frozen=True, slots=True)
class ProgramPreflightBindingMissingIssue:
    code: ProgramPreflightBlockedCode
    source: ProgramSourceKey
    dependency: ProgramSourceDependency

    def __post_init__(self) -> None:
        if self.code is not ProgramPreflightBlockedCode.BINDING_MISSING:
            raise ValueError("invalid code for ProgramPreflightBindingMissingIssue")
        if not isinstance(self.source, ProgramSourceKey):
            raise TypeError("source must be a ProgramSourceKey")
        if not isinstance(self.dependency, ProgramSourceDependency):
            raise TypeError("dependency must be a ProgramSourceDependency")
        if self.dependency.binding is not None:
            raise ValueError("binding-missing issue requires an unbound dependency")

    @property
    def recovery_actions(self) -> tuple[ProgramMediaRecoveryAction, ...]:
        return _recovery_actions_for_code(self.code)


@dataclass(frozen=True, slots=True)
class ProgramPreflightBindingMismatchIssue:
    code: ProgramPreflightBlockedCode
    source: ProgramSourceKey
    expected_binding: ContainerStreamBinding
    actual_stream: PhysicalStreamSignature | None

    def __post_init__(self) -> None:
        if self.code not in (
            ProgramPreflightBlockedCode.BINDING_INDEX_MISMATCH,
            ProgramPreflightBlockedCode.BINDING_KIND_MISMATCH,
            ProgramPreflightBlockedCode.BINDING_FORMAT_ID_MISMATCH,
        ):
            raise ValueError("invalid code for ProgramPreflightBindingMismatchIssue")
        if not isinstance(self.source, ProgramSourceKey):
            raise TypeError("source must be a ProgramSourceKey")
        if not isinstance(self.expected_binding, ContainerStreamBinding):
            raise TypeError("expected_binding must be a ContainerStreamBinding")
        if self.actual_stream is not None and not isinstance(
            self.actual_stream,
            PhysicalStreamSignature,
        ):
            raise TypeError("actual_stream must be a PhysicalStreamSignature or None")
        if self.code is ProgramPreflightBlockedCode.BINDING_INDEX_MISMATCH:
            if self.actual_stream is not None:
                raise ValueError("index mismatch requires actual_stream=None")
        elif self.actual_stream is None:
            raise ValueError("kind/format mismatch requires an actual stream")

    @property
    def recovery_actions(self) -> tuple[ProgramMediaRecoveryAction, ...]:
        return _recovery_actions_for_code(self.code)


_SOURCE_CODE_FIELDS = {
    ProgramPreflightBlockedCode.SOURCE_PRESENTATION_TIMING_MISSING: frozenset(
        (
            ProgramSourceFactField.FIRST_PRESENTATION_TIME,
            ProgramSourceFactField.PRESENTATION_OFFSET,
            ProgramSourceFactField.DECLARED_DURATION,
        )
    ),
    ProgramPreflightBlockedCode.SOURCE_DECLARATION_FACT_MISSING: frozenset(
        (
            ProgramSourceFactField.FRAME_RATE_MODE,
            ProgramSourceFactField.FRAME_RATE,
            ProgramSourceFactField.DISPLAY_TRANSFORM,
            ProgramSourceFactField.DECLARED_SAMPLE_RATE,
        )
    ),
    ProgramPreflightBlockedCode.SOURCE_DECLARATION_MISMATCH: frozenset(
        ProgramSourceFactField
    ),
    ProgramPreflightBlockedCode.VIDEO_CODED_RASTER_MISSING: frozenset(
        (
            ProgramSourceFactField.CODED_WIDTH_PIXELS,
            ProgramSourceFactField.CODED_HEIGHT_PIXELS,
        )
    ),
    ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNSUPPORTED: frozenset(
        (ProgramSourceFactField.AUDIO_CHANNEL_COUNT,)
    ),
    ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNKNOWN: frozenset(
        (ProgramSourceFactField.AUDIO_CHANNEL_COUNT,)
    ),
    ProgramPreflightBlockedCode.VIDEO_PIXEL_ASPECT_RATIO_MISSING: frozenset(
        (ProgramSourceFactField.PIXEL_ASPECT_RATIO,)
    ),
}


@dataclass(frozen=True, slots=True)
class ProgramPreflightSourceFactIssue:
    code: ProgramPreflightBlockedCode
    dependency: ProgramSourceDependency
    actual_stream: PhysicalStreamSignature
    field: ProgramSourceFactField

    def __post_init__(self) -> None:
        if self.code not in _SOURCE_CODE_FIELDS:
            raise ValueError("invalid code for ProgramPreflightSourceFactIssue")
        if not isinstance(self.dependency, ProgramSourceDependency):
            raise TypeError("dependency must be a ProgramSourceDependency")
        if not isinstance(self.actual_stream, PhysicalStreamSignature):
            raise TypeError("actual_stream must be a PhysicalStreamSignature")
        if not isinstance(self.field, ProgramSourceFactField):
            raise TypeError("field must be a ProgramSourceFactField")
        if self.field not in _SOURCE_CODE_FIELDS[self.code]:
            raise ValueError("source fact field does not match issue code")

    @property
    def recovery_actions(self) -> tuple[ProgramMediaRecoveryAction, ...]:
        return _recovery_actions_for_code(self.code)


@dataclass(frozen=True, slots=True)
class ProgramPreflightCapabilityUnsupportedIssue:
    code: ProgramPreflightBlockedCode
    requirement: ProgramCapabilityRequirement
    scope: CapabilityEvidenceScope
    executor_id: str
    executor_revision: int

    def __post_init__(self) -> None:
        if self.code is not ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED:
            raise ValueError(
                "invalid code for ProgramPreflightCapabilityUnsupportedIssue"
            )
        if not isinstance(self.requirement, ProgramCapabilityRequirement):
            raise TypeError("requirement must be a ProgramCapabilityRequirement")
        if not isinstance(self.scope, CapabilityEvidenceScope):
            raise TypeError("scope must be a CapabilityEvidenceScope")
        _require_id(self.executor_id, "executor_id")
        _require_revision(self.executor_revision, "executor_revision")

    @property
    def recovery_actions(self) -> tuple[ProgramMediaRecoveryAction, ...]:
        return ()


@dataclass(frozen=True, slots=True)
class ProgramPreflightCapabilityUnknownIssue:
    code: ProgramPreflightBlockedCode
    requirement: ProgramCapabilityRequirement
    scope: CapabilityEvidenceScope
    executor_id: str
    executor_revision: int
    reason: CapabilityUnknownReason

    def __post_init__(self) -> None:
        if self.code is not ProgramPreflightBlockedCode.CAPABILITY_UNKNOWN:
            raise ValueError("invalid code for ProgramPreflightCapabilityUnknownIssue")
        if not isinstance(self.requirement, ProgramCapabilityRequirement):
            raise TypeError("requirement must be a ProgramCapabilityRequirement")
        if not isinstance(self.scope, CapabilityEvidenceScope):
            raise TypeError("scope must be a CapabilityEvidenceScope")
        _require_id(self.executor_id, "executor_id")
        _require_revision(self.executor_revision, "executor_revision")
        if not isinstance(self.reason, CapabilityUnknownReason):
            raise TypeError("reason must be a CapabilityUnknownReason")

    @property
    def recovery_actions(self) -> tuple[ProgramMediaRecoveryAction, ...]:
        return ()

    @property
    def unknown_reason(self) -> CapabilityUnknownReason:
        return self.reason


ProgramPreflightBlockedIssue: TypeAlias = (
    ProgramPreflightAssetStateIssue
    | ProgramPreflightAssetChangedIssue
    | ProgramPreflightDecodeIssue
    | ProgramPreflightBindingMissingIssue
    | ProgramPreflightBindingMismatchIssue
    | ProgramPreflightSourceFactIssue
    | ProgramPreflightCapabilityUnsupportedIssue
    | ProgramPreflightCapabilityUnknownIssue
)


@dataclass(frozen=True, slots=True)
class ProgramPreflightStaleIssue:
    code: ProgramPreflightStaleCode

    def __post_init__(self) -> None:
        if not isinstance(self.code, ProgramPreflightStaleCode):
            raise TypeError("code must be a ProgramPreflightStaleCode")


def _recovery_actions_for_code(
    code: ProgramPreflightBlockedCode,
) -> tuple[ProgramMediaRecoveryAction, ...]:
    if code is ProgramPreflightBlockedCode.MEDIA_VALIDATION_PENDING:
        return (
            ProgramMediaRecoveryAction.RETRY_MEDIA,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code is ProgramPreflightBlockedCode.MEDIA_VALIDATION_FAILED:
        return (
            ProgramMediaRecoveryAction.RETRY_MEDIA,
            ProgramMediaRecoveryAction.RECHECK_MEDIA,
            ProgramMediaRecoveryAction.RELINK,
            ProgramMediaRecoveryAction.REPLACE,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code is ProgramPreflightBlockedCode.MEDIA_MISSING:
        return (
            ProgramMediaRecoveryAction.RECHECK_MEDIA,
            ProgramMediaRecoveryAction.RELINK,
            ProgramMediaRecoveryAction.REPLACE,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code is ProgramPreflightBlockedCode.MEDIA_OFFLINE:
        return (
            ProgramMediaRecoveryAction.RETRY_MEDIA,
            ProgramMediaRecoveryAction.RECHECK_MEDIA,
            ProgramMediaRecoveryAction.RELINK,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code is ProgramPreflightBlockedCode.MEDIA_CHANGED:
        return (
            ProgramMediaRecoveryAction.RECHECK_MEDIA,
            ProgramMediaRecoveryAction.RELINK,
            ProgramMediaRecoveryAction.REPLACE,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code in (
        ProgramPreflightBlockedCode.MEDIA_OBSERVATION_UNKNOWN,
        ProgramPreflightBlockedCode.MEDIA_OBSERVATION_FAILED,
        ProgramPreflightBlockedCode.MEDIA_DECODE_UNKNOWN,
    ):
        return (
            ProgramMediaRecoveryAction.RECHECK_MEDIA,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code is ProgramPreflightBlockedCode.MEDIA_DECODE_FAILED:
        return (
            ProgramMediaRecoveryAction.RETRY_MEDIA,
            ProgramMediaRecoveryAction.RECHECK_MEDIA,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code is ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNSUPPORTED:
        return (
            ProgramMediaRecoveryAction.RESELECT_STREAM,
            ProgramMediaRecoveryAction.REPLACE,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code is ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNKNOWN:
        return (
            ProgramMediaRecoveryAction.RECHECK_MEDIA,
            ProgramMediaRecoveryAction.RESELECT_STREAM,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code is ProgramPreflightBlockedCode.BINDING_MISSING:
        return (
            ProgramMediaRecoveryAction.RESELECT_STREAM,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code in (
        ProgramPreflightBlockedCode.BINDING_INDEX_MISMATCH,
        ProgramPreflightBlockedCode.BINDING_KIND_MISMATCH,
        ProgramPreflightBlockedCode.BINDING_FORMAT_ID_MISMATCH,
    ):
        return (
            ProgramMediaRecoveryAction.RECHECK_MEDIA,
            ProgramMediaRecoveryAction.RELINK,
            ProgramMediaRecoveryAction.RESELECT_STREAM,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code is ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED:
        return (
            ProgramMediaRecoveryAction.CHECK_INPUT_COLOR,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code in (
        ProgramPreflightBlockedCode.COLOR_STALE,
        ProgramPreflightBlockedCode.COLOR_UNKNOWN,
    ):
        return (
            ProgramMediaRecoveryAction.CHECK_INPUT_COLOR,
            ProgramMediaRecoveryAction.RECHECK_MEDIA,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    if code in (
        ProgramPreflightBlockedCode.COLOR_CONFLICT,
        ProgramPreflightBlockedCode.COLOR_UNSUPPORTED,
        ProgramPreflightBlockedCode.COLOR_BINDING_MISMATCH,
    ):
        return (
            ProgramMediaRecoveryAction.RELINK,
            ProgramMediaRecoveryAction.REPLACE,
            ProgramMediaRecoveryAction.RESELECT_STREAM,
            ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
        )
    return (
        ProgramMediaRecoveryAction.RECHECK_MEDIA,
        ProgramMediaRecoveryAction.RELINK,
        ProgramMediaRecoveryAction.REPLACE,
        ProgramMediaRecoveryAction.SHOW_MEDIA_DETAILS,
    )
