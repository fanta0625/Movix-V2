"""Pure assembly of shared Program consumer preflight evidence."""

from __future__ import annotations

from movix.core import LocalSemanticMediaTarget, MediaValidationState
from movix.core._project import Project
from movix.media import (
    AssetMediaObservation,
    AssetObservedMedia,
    CadenceProbeMode,
    ExpectedAssetMediaBaselineView,
    ExpectedMediaLocation,
    MediaLocationObservation,
    MediaObservationBatchDelivery,
    MediaObservationDelivery,
    MediaObservationLifecycle,
    MediaObservationScope,
    MediaComparisonPurpose,
    compare_media_revision_signatures,
)
from movix.program import ProgramEvaluationSuccess

from ._correlation import ConsumerKind, ConsumerPreflightCorrelation
from ._evidence import (
    CapabilityEvidenceScope,
    MediaDecodeStatus,
    ProgramAssetEvidence,
    ProgramAssetObservationProvenance,
    ProgramCapabilityEvidence,
    ProgramCapabilityEvidenceSet,
    ProgramLutEvidence,
    ProgramMediaEvidenceSet,
    ProgramStreamEvidence,
    ProvisionalMediaPolicy,
)
from ._evaluation import ProgramConsumerPreflightRequest


def build_program_consumer_preflight_request(
    program: ProgramEvaluationSuccess,
    project: Project,
    *,
    consumer_kind: ConsumerKind,
    request_id: str,
    request_revision: int,
    tab_id: str,
    runtime_id: str,
    runtime_generation: int,
    consumer_generation: int,
    source_context_id: str,
    source_context_revision: int,
    batch: MediaObservationBatchDelivery,
    capability_scope: CapabilityEvidenceScope,
    executor_id: str,
    executor_revision: int,
    capability_evidence: tuple[ProgramCapabilityEvidence, ...],
    lut_evidence: tuple[ProgramLutEvidence, ...] = (),
    provisional_media_policy: ProvisionalMediaPolicy = (
        ProvisionalMediaPolicy.REQUIRE_FULL_SCAN
    ),
) -> ProgramConsumerPreflightRequest:
    """Assemble frozen evidence without observing media or backend state."""
    if type(program) is not ProgramEvaluationSuccess:
        raise TypeError("program must be an exact ProgramEvaluationSuccess")
    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    if not isinstance(batch, MediaObservationBatchDelivery):
        raise TypeError("batch must be a MediaObservationBatchDelivery")
    if batch.lifecycle not in (
        MediaObservationLifecycle.READY,
        MediaObservationLifecycle.FAILED,
    ):
        raise ValueError("batch must be a final READY or FAILED delivery")
    if batch.revision is None:
        raise ValueError("final batch must carry an owner-issued revision")
    if not isinstance(provisional_media_policy, ProvisionalMediaPolicy):
        raise TypeError(
            "provisional_media_policy must be a ProvisionalMediaPolicy"
        )
    if (provisional_media_policy is ProvisionalMediaPolicy.ON_DEMAND_PTS) and (
        consumer_kind is not ConsumerKind.PREVIEW
    ):
        raise ValueError(
            "on-demand PTS admission is only defined for Preview consumers"
        )
    if (
        provisional_media_policy is ProvisionalMediaPolicy.CONSUMED_RANGE_PTS
    ) and (consumer_kind is not ConsumerKind.EXPORT):
        raise ValueError(
            "consumed-range PTS admission is only defined for Export consumers"
        )
    if not isinstance(capability_evidence, tuple):
        raise TypeError("capability_evidence must be a tuple")
    if any(
        not isinstance(value, ProgramCapabilityEvidence)
        for value in capability_evidence
    ):
        raise TypeError(
            "capability_evidence must contain ProgramCapabilityEvidence values"
        )
    if tuple(value.requirement for value in capability_evidence) != (
        program.capability_requirements
    ):
        raise ValueError(
            "capability_evidence must exactly cover Program capability requirements"
        )
    if any(
        value.scope is not capability_scope
        or value.executor_id != executor_id
        or value.executor_revision != executor_revision
        for value in capability_evidence
    ):
        raise ValueError(
            "capability_evidence must match the exact executor scope and revision"
        )
    by_asset = {delivery.request.asset_id: delivery for delivery in batch.members}
    if len(by_asset) != len(batch.members):
        raise ValueError("batch must contain one member per Asset")
    dependency_asset_ids = tuple(
        sorted({value.source.asset_id for value in program.source_dependencies})
    )
    if set(by_asset) != set(dependency_asset_ids):
        raise ValueError("batch must exactly cover Program Asset dependencies")
    expected_scope = MediaObservationScope(
        tab_id,
        program.correlation.session_id,
        runtime_id,
        runtime_generation,
        program.correlation.project_id,
        program.correlation.project_revision,
        source_context_id,
        source_context_revision,
    )
    media_set_id = batch.evidence_set_id
    media_revision = batch.revision

    capability_set_id = f"{request_id}:capability"
    expected_media_set_id = program.correlation.project_id
    correlation = ConsumerPreflightCorrelation(
        consumer_kind,
        request_id,
        request_revision,
        tab_id,
        program.correlation.session_id,
        runtime_id,
        runtime_generation,
        consumer_generation,
        program.correlation,
        program.query,
        source_context_id,
        source_context_revision,
        expected_media_set_id,
        program.correlation.project_revision,
        media_set_id,
        media_revision,
        capability_set_id,
        executor_revision,
        f"{consumer_kind.value}:expected-media-policy.v0.1",
        0,
    )
    asset_evidence = []
    for asset_id in dependency_asset_ids:
        asset = project.get_asset(asset_id)
        delivery = by_asset[asset_id]
        observation, location = _validated_observation(
            delivery,
            expected_scope=expected_scope,
            expected_target=asset.semantic_media_target,
            asset_validation=asset.validation.state,
            provisional_media_policy=provisional_media_policy,
            consumer_kind=consumer_kind,
        )
        if any(
            dependency.semantic_media_target != asset.semantic_media_target
            for dependency in program.source_dependencies
            if dependency.source.asset_id == asset_id
        ):
            raise ValueError(
                "Program dependency target must match the exact Project Asset target"
            )
        expected = None
        if asset.expected_media_baseline is not None:
            expected = ExpectedAssetMediaBaselineView(
                asset.id,
                ExpectedMediaLocation(
                    location.requested_uri,
                    location.uri_kind,
                    location.resolved_location_key,
                ),
                asset.expected_media_baseline,
            )
        comparison = compare_media_revision_signatures(
            expected,
            observation,
            purpose=MediaComparisonPurpose.CONSUMPTION,
        )
        streams = []
        for dependency in program.source_dependencies:
            if dependency.source.asset_id != asset_id:
                continue
            binding = dependency.binding
            observed_index = None
            if isinstance(observation, AssetObservedMedia) and binding is not None:
                observed = next(
                    (
                        value
                        for value in observation.revision_signature.physical_streams
                        if value.container_stream_index
                        == binding.container_stream_index
                    ),
                    None,
                )
                if observed is not None:
                    observed_index = observed.container_stream_index
            streams.append(
                ProgramStreamEvidence(
                    dependency,
                    observed_index,
                    (
                        MediaDecodeStatus.READY
                        if observed_index is not None
                        else MediaDecodeStatus.UNKNOWN
                    ),
                )
            )
        asset_evidence.append(
            ProgramAssetEvidence(
                asset_id,
                expected,
                observation,
                comparison,
                tuple(streams),
                ProgramAssetObservationProvenance(
                    delivery.work_key,
                    delivery.evidence_id,
                    delivery.evidence_set_id,
                    delivery.revision,
                ),
                asset.validation.state,
                asset.validation.failure,
            )
        )
    media = ProgramMediaEvidenceSet(
        media_set_id,
        media_revision,
        program.correlation,
        source_context_id,
        source_context_revision,
        expected_media_set_id,
        program.correlation.project_revision,
        tuple(asset_evidence),
    )
    capability = ProgramCapabilityEvidenceSet(
        capability_set_id,
        executor_revision,
        consumer_kind,
        capability_scope,
        program.correlation,
        media_set_id,
        media_revision,
        capability_evidence,
    )
    return ProgramConsumerPreflightRequest(
        correlation,
        program,
        media,
        capability,
        tuple(lut_evidence),
        provisional_media_policy,
    )


def _validated_observation(
    delivery: MediaObservationDelivery,
    *,
    expected_scope: MediaObservationScope,
    expected_target: LocalSemanticMediaTarget,
    asset_validation: MediaValidationState,
    provisional_media_policy: ProvisionalMediaPolicy,
    consumer_kind: ConsumerKind,
) -> tuple[AssetMediaObservation, MediaLocationObservation]:
    request = delivery.request
    result = delivery.result
    if result is not None and request.asset_id != result.asset_id:
        raise ValueError("delivery request and result Asset identity must match")
    if request.target != expected_target:
        raise ValueError("delivery target must match the exact Project Asset target")
    if request.scope != expected_scope:
        raise ValueError("delivery scope must match the exact consumer request")
    if request.cadence_probe_mode is not CadenceProbeMode.FULL_SCAN:
        # Quick-index evidence reaches only the consumers that declare it. The
        # realtime Preview may use it for media that is not fully verified yet
        # (a verified Asset keeps requiring the facts Preview consumes), and the
        # offline Export family proves the consumed ranges at real PTS instead
        # of asking for whole-file cadence evidence.
        if not (
            provisional_media_policy is ProvisionalMediaPolicy.ON_DEMAND_PTS
            and consumer_kind is ConsumerKind.PREVIEW
            and asset_validation is not MediaValidationState.FULL_SCAN_READY
        ) and not (
            provisional_media_policy is ProvisionalMediaPolicy.CONSUMED_RANGE_PTS
            and consumer_kind is ConsumerKind.EXPORT
        ):
            raise ValueError("delivery must contain FULL_SCAN evidence")
    location = request.location
    if location is None:
        raise ValueError("delivery request requires a source-context location")
    if location.resolved_location_key != request.target.resolved_location_key:
        raise ValueError("delivery location must resolve to the exact request target")
    if delivery.lifecycle is MediaObservationLifecycle.READY:
        if not isinstance(result, AssetObservedMedia):
            raise ValueError("ready delivery must contain observed media")
    elif delivery.lifecycle is MediaObservationLifecycle.FAILED:
        if result is None:
            raise ValueError("worker failure without closed media evidence cannot admit")
    else:
        raise ValueError("delivery lifecycle cannot enter Program preflight")
    if result.location != location:
        raise ValueError("delivery result location must match its exact request location")
    return result, location


def build_program_lut_evidence(
    program: ProgramEvaluationSuccess,
    library: object | None = None,
) -> tuple[ProgramLutEvidence, ...]:
    """Resolve every creative LUT reference the Program layers record.

    The library lookup is the consumer's own fresh resolution of the exact
    content identity each Clip persists. It never substitutes a same-named
    file, so an unavailable or contradictory LUT reaches preflight as a
    blocking state instead of a silent unfiltered frame.
    """

    from movix.media import LutLibrary, LutResolutionState, default_lut_library

    if type(program) is not ProgramEvaluationSuccess:
        raise TypeError("program must be an exact ProgramEvaluationSuccess")
    if library is None:
        active = default_lut_library()
    elif not isinstance(library, LutLibrary):
        raise TypeError("library must be a LutLibrary or None")
    else:
        active = library
    evidence: list[ProgramLutEvidence] = []
    for layer in _program_video_layers(program):
        reference = layer.lut
        if reference is None:
            continue
        resolution = (
            None
            if reference.intensity == 0
            else active.resolve(reference)
        )
        evidence.append(
            ProgramLutEvidence(
                clip_id=layer.clip_id,
                lut_id=reference.lut_id,
                name=reference.name,
                size=reference.size,
                state=(
                    LutResolutionState.RESOLVED
                    if resolution is None
                    else resolution.state
                ),
            )
        )
    return tuple(evidence)


def _program_video_layers(program: ProgramEvaluationSuccess):
    from movix.program import ProgramInstantSemantics

    semantics = program.semantics
    if isinstance(semantics, ProgramInstantSemantics):
        return tuple(semantics.video_layers)
    return tuple(
        layer
        for segment in semantics.segments
        for layer in segment.video_layers
    )


__all__ = [
    "build_program_consumer_preflight_request",
    "build_program_lut_evidence",
]
