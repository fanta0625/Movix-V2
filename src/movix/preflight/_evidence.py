"""Pure evidence DTOs consumed by shared Program preflight."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from movix.core import MediaValidationFailure, MediaValidationState
from movix.media import (
    AssetMediaObservation,
    AssetObservedMedia,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    ExpectedAssetMediaBaselineView,
    LutResolutionState,
    MediaBaselineChanged,
    MediaBaselineComparison,
    MediaObservationWorkKey,
)
from movix.program import (
    ProgramCapabilityRequirement,
    ProgramInputCorrelation,
    ProgramSourceDependency,
)

from ._correlation import ConsumerKind, _require_id, _require_revision


class CapabilityEvidenceScope(str, Enum):
    REALTIME = "realtime"
    OFFLINE = "offline"


class ProvisionalMediaPolicy(str, Enum):
    """How one consumer treats media whose full verification is pending.

    ``REQUIRE_FULL_SCAN`` only admits media whose complete facts are proven;
    transition handle precision keeps this policy.

    ``ON_DEMAND_PTS`` is the realtime Preview declaration: the consumer decodes
    the confirmed binding through the single production session and resolves
    every frame from its actual presentation time, so provisional media can be
    shown without ever claiming verified cadence. A decode that contradicts the
    quick facts is reported as a typed decode failure instead of being hidden.

    ``CONSUMED_RANGE_PTS`` is the offline Export/Delivery/Burn-in declaration:
    the consumer builds its plan from the quick index and the persisted Stream
    facts, and proves only the source intervals it actually consumes by real
    presentation time while rendering (Preview uses the same rule per demand
    window). It never asks for whole-file cadence, never fabricates
    ``FULL_SCAN_READY``, and a decode that cannot back the requested range is a
    typed failure that publishes nothing.
    """

    REQUIRE_FULL_SCAN = "require_full_scan"
    ON_DEMAND_PTS = "on_demand_pts"
    CONSUMED_RANGE_PTS = "consumed_range_pts"


class CapabilitySupport(str, Enum):
    SUPPORTED = "supported"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class CapabilityUnknownReason(str, Enum):
    NOT_OBSERVED = "not_observed"
    OBSERVATION_FAILED = "observation_failed"
    INDETERMINATE = "indeterminate"


@dataclass(frozen=True, slots=True)
class ProgramCapabilityEvidence:
    requirement: ProgramCapabilityRequirement
    scope: CapabilityEvidenceScope
    executor_id: str
    executor_revision: int
    support: CapabilitySupport
    unknown_reason: CapabilityUnknownReason | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.requirement, ProgramCapabilityRequirement):
            raise TypeError("requirement must be a ProgramCapabilityRequirement")
        if not isinstance(self.scope, CapabilityEvidenceScope):
            raise TypeError("scope must be a CapabilityEvidenceScope")
        _require_id(self.executor_id, "executor_id")
        _require_revision(self.executor_revision, "executor_revision")
        if not isinstance(self.support, CapabilitySupport):
            raise TypeError("support must be a CapabilitySupport")
        if self.support is CapabilitySupport.UNKNOWN:
            if not isinstance(self.unknown_reason, CapabilityUnknownReason):
                raise TypeError(
                    "unknown support requires a CapabilityUnknownReason"
                )
        elif self.unknown_reason is not None:
            raise ValueError("supported and unsupported evidence cannot have a reason")


@dataclass(frozen=True, slots=True)
class ProgramCapabilityEvidenceSet:
    set_id: str
    revision: int
    consumer_kind: ConsumerKind
    scope: CapabilityEvidenceScope
    program_correlation: ProgramInputCorrelation
    media_observation_set_id: str
    media_observation_revision: int
    requirements: tuple[ProgramCapabilityEvidence, ...]

    def __post_init__(self) -> None:
        _require_id(self.set_id, "set_id")
        _require_revision(self.revision, "revision")
        if not isinstance(self.consumer_kind, ConsumerKind):
            raise TypeError("consumer_kind must be a ConsumerKind")
        if not isinstance(self.scope, CapabilityEvidenceScope):
            raise TypeError("scope must be a CapabilityEvidenceScope")
        if not isinstance(self.program_correlation, ProgramInputCorrelation):
            raise TypeError("program_correlation must be a ProgramInputCorrelation")
        _require_id(self.media_observation_set_id, "media_observation_set_id")
        _require_revision(
            self.media_observation_revision,
            "media_observation_revision",
        )
        if not isinstance(self.requirements, tuple):
            raise TypeError("requirements must be a tuple")
        if any(not isinstance(value, ProgramCapabilityEvidence) for value in self.requirements):
            raise TypeError("requirements must contain ProgramCapabilityEvidence values")


class MediaDecodeStatus(str, Enum):
    READY = "ready"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ProgramStreamEvidence:
    dependency: ProgramSourceDependency
    observed_container_stream_index: int | None
    decode_status: MediaDecodeStatus

    def __post_init__(self) -> None:
        if not isinstance(self.dependency, ProgramSourceDependency):
            raise TypeError("dependency must be a ProgramSourceDependency")
        if self.observed_container_stream_index is not None and (
            isinstance(self.observed_container_stream_index, bool)
            or not isinstance(self.observed_container_stream_index, int)
            or self.observed_container_stream_index < 0
        ):
            raise ValueError(
                "observed_container_stream_index must be a non-negative integer or None"
            )
        if not isinstance(self.decode_status, MediaDecodeStatus):
            raise TypeError("decode_status must be a MediaDecodeStatus")


@dataclass(frozen=True, slots=True)
class ProgramLutEvidence:
    """One fresh creative LUT resolution for one Program video Clip.

    The persistent reference is Core truth; this value records what the
    consumer's own library lookup observed for it at admission time. It carries
    no grid, so preflight stays a metadata decision: the pixels are resolved
    again by the consumer that renders, from the same content identity.
    """

    clip_id: str
    lut_id: str
    name: str
    size: int
    state: LutResolutionState

    def __post_init__(self) -> None:
        _require_id(self.clip_id, "clip_id")
        _require_id(self.lut_id, "lut_id")
        if not isinstance(self.name, str):
            raise TypeError("name must be a string")
        if isinstance(self.size, bool) or not isinstance(self.size, int):
            raise ValueError("size must be an integer")
        if not isinstance(self.state, LutResolutionState):
            raise TypeError("state must be a LutResolutionState")


@dataclass(frozen=True, slots=True)
class ProgramAssetObservationProvenance:
    work_key: MediaObservationWorkKey
    evidence_id: str
    evidence_set_id: str
    revision: int

    def __post_init__(self) -> None:
        if not isinstance(self.work_key, MediaObservationWorkKey):
            raise TypeError("work_key must be a MediaObservationWorkKey")
        _require_id(self.evidence_id, "evidence_id")
        _require_id(self.evidence_set_id, "evidence_set_id")
        _require_revision(self.revision, "revision")


@dataclass(frozen=True, slots=True)
class ProgramAssetEvidence:
    asset_id: str
    expected_baseline: ExpectedAssetMediaBaselineView | None
    observation: AssetMediaObservation
    comparison: MediaBaselineComparison | None
    streams: tuple[ProgramStreamEvidence, ...]
    observation_provenance: ProgramAssetObservationProvenance
    validation: MediaValidationState
    validation_failure: MediaValidationFailure | None = None

    def __post_init__(self) -> None:
        _require_id(self.asset_id, "asset_id")
        if not isinstance(self.validation, MediaValidationState):
            raise TypeError("validation must be a MediaValidationState")
        if self.validation_failure is not None and not isinstance(
            self.validation_failure,
            MediaValidationFailure,
        ):
            raise TypeError(
                "validation_failure must be a MediaValidationFailure or None"
            )
        if (
            self.validation_failure is not None
            and self.validation is not MediaValidationState.FULL_SCAN_FAILED
        ):
            raise ValueError(
                "only a failed media validation carries a failure token"
            )
        if not isinstance(
            self.observation,
            (AssetObservedMedia, AssetUnavailableMedia, AssetUnresolvedMedia),
        ):
            raise TypeError("observation must be a public AssetMediaObservation")
        if self.expected_baseline is not None and not isinstance(
            self.expected_baseline,
            ExpectedAssetMediaBaselineView,
        ):
            raise TypeError(
                "expected_baseline must be an ExpectedAssetMediaBaselineView or None"
            )
        if self.comparison is not None and not isinstance(
            self.comparison,
            (MediaBaselineChanged,)
            + _MEDIA_COMPARISON_TYPES,
        ):
            raise TypeError("comparison must be a public MediaBaselineComparison or None")
        if not isinstance(
            self.observation_provenance,
            ProgramAssetObservationProvenance,
        ):
            raise TypeError(
                "observation_provenance must be a ProgramAssetObservationProvenance"
            )
        if not isinstance(self.streams, tuple):
            raise TypeError("streams must be a tuple")
        if any(not isinstance(value, ProgramStreamEvidence) for value in self.streams):
            raise TypeError("streams must contain ProgramStreamEvidence values")


# Kept as a tuple so isinstance never depends on typing.TypeAlias behavior.
from movix.media import MediaBaselineMatch, MediaBaselineUnverified

_MEDIA_COMPARISON_TYPES = (MediaBaselineMatch, MediaBaselineUnverified)


@dataclass(frozen=True, slots=True)
class ProgramMediaEvidenceSet:
    set_id: str
    revision: int
    program_correlation: ProgramInputCorrelation
    source_context_id: str
    source_context_revision: int
    expected_media_set_id: str
    expected_media_revision: int
    assets: tuple[ProgramAssetEvidence, ...]

    def __post_init__(self) -> None:
        _require_id(self.set_id, "set_id")
        _require_revision(self.revision, "revision")
        if not isinstance(self.program_correlation, ProgramInputCorrelation):
            raise TypeError("program_correlation must be a ProgramInputCorrelation")
        _require_id(self.source_context_id, "source_context_id")
        _require_revision(self.source_context_revision, "source_context_revision")
        _require_id(self.expected_media_set_id, "expected_media_set_id")
        _require_revision(
            self.expected_media_revision,
            "expected_media_revision",
        )
        if not isinstance(self.assets, tuple):
            raise TypeError("assets must be a tuple")
        if any(not isinstance(value, ProgramAssetEvidence) for value in self.assets):
            raise TypeError("assets must contain ProgramAssetEvidence values")
