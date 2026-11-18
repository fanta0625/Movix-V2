"""Pure shared Program/media/capability preflight evaluation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TypeAlias

from movix.core import (
    ContainerStreamBinding,
    MediaValidationFailure,
    MediaValidationState,
    PhysicalStreamSignature,
    StreamKind,
    VideoFrameRateMode,
)
from movix.media import (
    AssetObservedMedia,
    ColorReadinessState,
    LutResolutionState,
    resolve_color_readiness,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    compare_media_revision_signatures,
    MediaBaselineChanged,
    MediaBaselineMatch,
    MediaBaselineUnverified,
    MediaComparisonPurpose,
    MediaObservationOutcome,
    SUPPORTED_AUDIO_CHANNEL_COUNTS,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramCapabilityRequirement,
    ProgramEvaluationSuccess,
    ProgramInstantSemantics,
    ProgramSourceDependency,
    ProgramSourceKey,
)

from ._correlation import (
    ConsumerKind,
    ConsumerPreflightCorrelation,
    ConsumerPreflightCorrelationField,
    ConsumerPreflightStatus,
    CorrelationComponentOwnerKind,
    RevisionRelation,
    changed_correlation_fields,
    is_program_query,
    stale_code_for_field,
)
from ._evidence import (
    CapabilityEvidenceScope,
    CapabilitySupport,
    MediaDecodeStatus,
    ProvisionalMediaPolicy,
    ProgramAssetEvidence,
    ProgramCapabilityEvidence,
    ProgramCapabilityEvidenceSet,
    ProgramLutEvidence,
    ProgramMediaEvidenceSet,
    ProgramStreamEvidence,
)
from ._issues import (
    ProgramPreflightAssetChangedIssue,
    ProgramPreflightAssetSetIssue,
    ProgramPreflightAssetStateIssue,
    ProgramPreflightBindingMismatchIssue,
    ProgramPreflightBindingMissingIssue,
    ProgramPreflightBlockedCode,
    ProgramPreflightBlockedIssue,
    ProgramPreflightCapabilitySetIssue,
    ProgramPreflightCapabilityUnknownIssue,
    ProgramPreflightCapabilityUnsupportedIssue,
    ProgramPreflightColorIssue,
    ProgramPreflightCombinationIssue,
    ProgramPreflightDecodeIssue,
    ProgramPreflightInvalidCode,
    ProgramPreflightInvalidIssue,
    ProgramPreflightLutIssue,
    ProgramPreflightOriginIssue,
    ProgramPreflightRevisionIssue,
    ProgramPreflightSourceFactIssue,
    ProgramPreflightStaleCode,
    ProgramPreflightStaleIssue,
    ProgramPreflightStreamSetIssue,
    ProgramMediaRecoveryAction,
    ProgramSourceFactField,
)


_BOUNDED_MEDIA_UNCONSUMABLE_FAILURES = frozenset(
    {
        MediaValidationFailure.LOCATION_UNSUPPORTED,
        MediaValidationFailure.MEDIA_FILE_MISSING,
        MediaValidationFailure.MEDIA_ACCESS_DENIED,
        MediaValidationFailure.MEDIA_NOT_FILE,
        MediaValidationFailure.MEDIA_OPEN_FAILED,
        MediaValidationFailure.MEDIA_PROBE_FAILED,
        MediaValidationFailure.MEDIA_DEPENDENCY_MISSING,
        MediaValidationFailure.BINDING_MISMATCH,
    }
)
"""Full-verification failures that also make a bounded consumer impossible.

The complement (``OBSERVATION_CHANGED``, ``CADENCE_EVIDENCE_INCOMPLETE`` and
``VALIDATION_INCOMPATIBLE_WITH_EDITS``) reports the missing whole-file cadence
proof, a raced scan or a full-scan cadence that cannot coexist with the existing
Clip bounds. None of them says the frames a bounded consumer actually reads are
unusable, so ``CONSUMED_RANGE_PTS`` consumers decide from their own fresh
observation and runtime PTS validation instead.
"""


@dataclass(frozen=True, slots=True)
class ProgramConsumerPreflightRequest:
    correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    media_evidence: ProgramMediaEvidenceSet
    capability_evidence: ProgramCapabilityEvidenceSet
    lut_evidence: tuple[ProgramLutEvidence, ...] = ()
    provisional_media_policy: ProvisionalMediaPolicy = (
        ProvisionalMediaPolicy.REQUIRE_FULL_SCAN
    )

    def __post_init__(self) -> None:
        if not isinstance(self.correlation, ConsumerPreflightCorrelation):
            raise TypeError("correlation must be a ConsumerPreflightCorrelation")
        if type(self.program) is not ProgramEvaluationSuccess:
            raise TypeError("program must be the exact ProgramEvaluationSuccess type")
        if not isinstance(self.media_evidence, ProgramMediaEvidenceSet):
            raise TypeError("media_evidence must be a ProgramMediaEvidenceSet")
        if not isinstance(
            self.capability_evidence,
            ProgramCapabilityEvidenceSet,
        ):
            raise TypeError(
                "capability_evidence must be a ProgramCapabilityEvidenceSet"
            )
        evidence = tuple(self.lut_evidence)
        if any(not isinstance(value, ProgramLutEvidence) for value in evidence):
            raise TypeError(
                "lut_evidence must contain ProgramLutEvidence values"
            )
        if not isinstance(
            self.provisional_media_policy,
            ProvisionalMediaPolicy,
        ):
            raise TypeError(
                "provisional_media_policy must be a ProvisionalMediaPolicy"
            )
        consumer_kind = self.correlation.consumer_kind
        if (
            self.provisional_media_policy
            is ProvisionalMediaPolicy.ON_DEMAND_PTS
            and consumer_kind is not ConsumerKind.PREVIEW
        ):
            raise ValueError(
                "on-demand PTS admission is only defined for Preview consumers"
            )
        if (
            self.provisional_media_policy
            is ProvisionalMediaPolicy.CONSUMED_RANGE_PTS
            and consumer_kind is not ConsumerKind.EXPORT
        ):
            raise ValueError(
                "consumed-range PTS admission is only defined for Export "
                "consumers"
            )
        if len({value.clip_id for value in evidence}) != len(evidence):
            raise ValueError("lut_evidence must not repeat one Clip identity")
        required = {
            layer.clip_id
            for layer in _program_video_layers(self.program)
            if layer.lut is not None
        }
        if {value.clip_id for value in evidence} != required:
            raise ValueError(
                "lut_evidence must exactly cover the Program creative LUTs"
            )
        object.__setattr__(self, "lut_evidence", evidence)


def _same_requirement_identity(
    left: ProgramCapabilityRequirement,
    right: ProgramCapabilityRequirement,
) -> bool:
    left_source = left.source
    right_source = right.source
    return (
        left.kind == right.kind
        and left_source is not None
        and right_source is not None
        and left_source == right_source
    ) or (
        left.kind == right.kind
        and left.source is None
        and right.source is None
    )


def _source_key(source: ProgramSourceKey) -> tuple[str, str, str]:
    return source.kind.value, source.asset_id, source.stream_id


_CAPABILITY_REQUIREMENT_RANK = (
    ProgramCapabilityKind.VIDEO_DECODE_EXACT_STREAM,
    ProgramCapabilityKind.VIDEO_SAMPLE_CONFORM,
    ProgramCapabilityKind.VIDEO_DISPLAY_TRANSFORM,
    ProgramCapabilityKind.VIDEO_CLIP_TRANSFORM,
    ProgramCapabilityKind.VIDEO_LAYER_COMPOSITE,
    ProgramCapabilityKind.VIDEO_TRANSITION,
    ProgramCapabilityKind.VIDEO_EFFECT_STACK,
    ProgramCapabilityKind.VIDEO_CLIP_COLOR_GRADE,
    ProgramCapabilityKind.VIDEO_CLIP_CREATIVE_LUT,
    ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND,
    ProgramCapabilityKind.VIDEO_HARD_CUT,
    ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM,
    ProgramCapabilityKind.AUDIO_CONTRIBUTION_MIX,
    ProgramCapabilityKind.CANONICAL_SILENCE,
)


def _capability_requirement_key(
    requirement: ProgramCapabilityRequirement,
) -> tuple[object, ...]:
    source = requirement.source
    source_key = ("", "", "") if source is None else _source_key(source)
    transform = requirement.display_transform
    transform_key = (
        (-1, -1)
        if transform is None
        else (
            transform.rotation_degrees_cw,
            int(transform.mirrored_horizontally),
        )
    )
    return (
        _CAPABILITY_REQUIREMENT_RANK.index(requirement.kind) + 1,
        source_key[0],
        source_key[1],
        source_key[2],
        "" if requirement.conform is None else requirement.conform.value,
        transform_key[0],
        transform_key[1],
    )


def _issue_key(issue: object) -> tuple[object, ...]:
    if isinstance(issue, (ProgramPreflightAssetSetIssue, ProgramPreflightAssetStateIssue)):
        return (1, issue.asset_id, issue.code.value, repr(issue))
    if isinstance(issue, ProgramPreflightAssetChangedIssue):
        return (
            1,
            issue.asset_id,
            issue.code.value,
            tuple(value.value for value in issue.comparison.mismatches),
            repr(issue),
        )
    if isinstance(
        issue,
        (
            ProgramPreflightStreamSetIssue,
            ProgramPreflightBindingMissingIssue,
            ProgramPreflightBindingMismatchIssue,
            ProgramPreflightDecodeIssue,
        ),
    ):
        return (2, _source_key(issue.source), issue.code.value, repr(issue))
    if isinstance(issue, ProgramPreflightLutIssue):
        return (6, issue.clip_id, issue.lut_id, issue.code.value, repr(issue))
    if isinstance(issue, ProgramPreflightColorIssue):
        return (
            5,
            _source_key(issue.source),
            issue.code.value,
            "" if issue.state is None else issue.state.value,
            repr(issue),
        )
    if isinstance(issue, ProgramPreflightSourceFactIssue):
        return (
            3,
            _source_key(issue.dependency.source),
            issue.code.value,
            issue.field.value,
            repr(issue),
        )
    if isinstance(
        issue,
        (
            ProgramPreflightCapabilitySetIssue,
            ProgramPreflightCapabilityUnsupportedIssue,
            ProgramPreflightCapabilityUnknownIssue,
        ),
    ):
        requirement = issue.requirement
        requirement_key = _capability_requirement_key(requirement)
        return (
            4,
            *requirement_key,
            issue.code.value,
            issue.scope.value if hasattr(issue, "scope") else "",
            issue.executor_id if hasattr(issue, "executor_id") else "",
            issue.executor_revision if hasattr(issue, "executor_revision") else -1,
            (
                issue.reason.value
                if isinstance(issue, ProgramPreflightCapabilityUnknownIssue)
                else ""
            ),
            repr(issue),
        )
    if isinstance(issue, ProgramPreflightStaleIssue):
        return (0, issue.code.value, repr(issue))
    if isinstance(issue, ProgramPreflightCombinationIssue):
        return (0, issue.field.value, issue.code.value, repr(issue))
    if isinstance(issue, ProgramPreflightOriginIssue):
        return (
            0,
            issue.field.value,
            issue.expected_owner_id,
            issue.actual_owner_id,
            issue.code.value,
            repr(issue),
        )
    if isinstance(issue, ProgramPreflightRevisionIssue):
        return (
            0,
            issue.owner_kind.value,
            issue.owner_id,
            issue.expected_revision,
            issue.actual_revision,
            issue.relation.value,
            issue.code.value,
            repr(issue),
        )
    return (9, type(issue).__name__, repr(issue))


def _canonical_issues(values: list[object]) -> tuple[object, ...]:
    unique: list[object] = []
    for value in values:
        if value not in unique:
            unique.append(value)
    return tuple(sorted(unique, key=_issue_key))


def _append(value: object, values: list[object]) -> None:
    if value not in values:
        values.append(value)


def _revision_issue(
    *,
    owner_kind: CorrelationComponentOwnerKind,
    owner_id: str,
    expected: int,
    actual: int,
) -> ProgramPreflightRevisionIssue | None:
    if actual == expected:
        return None
    relation = RevisionRelation.OLDER if actual < expected else RevisionRelation.AHEAD
    return ProgramPreflightRevisionIssue(
        ProgramPreflightInvalidCode.COMPONENT_REVISION_MISMATCH,
        owner_kind,
        owner_id,
        expected,
        actual,
        relation,
    )


def _correlation_issues(
    request: ProgramConsumerPreflightRequest,
) -> list[ProgramPreflightInvalidIssue]:
    correlation = request.correlation
    program = request.program
    media = request.media_evidence
    capability = request.capability_evidence
    issues: list[ProgramPreflightInvalidIssue] = []

    if correlation.consumer_kind is not capability.consumer_kind:
        _append(
            ProgramPreflightCombinationIssue(
                ProgramPreflightInvalidCode.CONSUMER_KIND_MISMATCH,
                ConsumerPreflightCorrelationField.CONSUMER_KIND,
            ),
            issues,
        )
    if correlation.session_id != program.correlation.session_id:
        _append(
            ProgramPreflightOriginIssue(
                ProgramPreflightInvalidCode.FOREIGN_ORIGIN_COMPONENT,
                ConsumerPreflightCorrelationField.PROGRAM_CORRELATION,
                correlation.session_id,
                program.correlation.session_id,
            ),
            issues,
        )
    if correlation.program_correlation != program.correlation:
        if correlation.program_correlation.project_revision != program.correlation.project_revision:
            revision_issue = _revision_issue(
                owner_kind=CorrelationComponentOwnerKind.PROGRAM,
                owner_id=correlation.program_correlation.project_id,
                expected=correlation.program_correlation.project_revision,
                actual=program.correlation.project_revision,
            )
            if revision_issue is not None:
                _append(revision_issue, issues)
        if (
            correlation.program_correlation.session_id != program.correlation.session_id
            or correlation.program_correlation.project_id != program.correlation.project_id
            or correlation.program_correlation.sequence_id != program.correlation.sequence_id
            or correlation.program_correlation.graph_id != program.correlation.graph_id
            or correlation.program_correlation.project_snapshot
            != program.correlation.project_snapshot
        ):
            _append(
                ProgramPreflightCombinationIssue(
                    ProgramPreflightInvalidCode.CORRELATION_COMPONENT_MISMATCH,
                    ConsumerPreflightCorrelationField.PROGRAM_CORRELATION,
                ),
                issues,
            )
    if correlation.program_query != program.query:
        _append(
            ProgramPreflightCombinationIssue(
                ProgramPreflightInvalidCode.CORRELATION_COMPONENT_MISMATCH,
                ConsumerPreflightCorrelationField.PROGRAM_QUERY,
            ),
            issues,
        )
    if correlation.expected_media_set_id != program.correlation.project_id:
        _append(
            ProgramPreflightOriginIssue(
                ProgramPreflightInvalidCode.FOREIGN_ORIGIN_COMPONENT,
                ConsumerPreflightCorrelationField.EXPECTED_MEDIA_SET_ID,
                correlation.expected_media_set_id,
                program.correlation.project_id,
            ),
            issues,
        )
    revision_issue = _revision_issue(
        owner_kind=CorrelationComponentOwnerKind.EXPECTED_MEDIA,
        owner_id=correlation.expected_media_set_id,
        expected=correlation.expected_media_revision,
        actual=program.correlation.project_revision,
    )
    if revision_issue is not None:
        _append(revision_issue, issues)

    if media.set_id != correlation.media_observation_set_id:
        _append(
            ProgramPreflightCombinationIssue(
                ProgramPreflightInvalidCode.CORRELATION_COMPONENT_MISMATCH,
                ConsumerPreflightCorrelationField.MEDIA_OBSERVATION_SET_ID,
            ),
            issues,
        )
    else:
        revision_issue = _revision_issue(
            owner_kind=CorrelationComponentOwnerKind.MEDIA_OBSERVATION,
            owner_id=media.set_id,
            expected=correlation.media_observation_revision,
            actual=media.revision,
        )
        if revision_issue is not None:
            _append(revision_issue, issues)
    if media.program_correlation != correlation.program_correlation:
        _append(
            ProgramPreflightCombinationIssue(
                ProgramPreflightInvalidCode.CORRELATION_COMPONENT_MISMATCH,
                ConsumerPreflightCorrelationField.PROGRAM_CORRELATION,
            ),
            issues,
        )
    if media.source_context_id != correlation.source_context_id:
        _append(
            ProgramPreflightOriginIssue(
                ProgramPreflightInvalidCode.FOREIGN_ORIGIN_COMPONENT,
                ConsumerPreflightCorrelationField.SOURCE_CONTEXT_ID,
                correlation.source_context_id,
                media.source_context_id,
            ),
            issues,
        )
    else:
        revision_issue = _revision_issue(
            owner_kind=CorrelationComponentOwnerKind.SOURCE_CONTEXT,
            owner_id=media.source_context_id,
            expected=correlation.source_context_revision,
            actual=media.source_context_revision,
        )
        if revision_issue is not None:
            _append(revision_issue, issues)
    if media.expected_media_set_id != correlation.expected_media_set_id:
        _append(
            ProgramPreflightCombinationIssue(
                ProgramPreflightInvalidCode.CORRELATION_COMPONENT_MISMATCH,
                ConsumerPreflightCorrelationField.EXPECTED_MEDIA_SET_ID,
            ),
            issues,
        )
    else:
        revision_issue = _revision_issue(
            owner_kind=CorrelationComponentOwnerKind.EXPECTED_MEDIA,
            owner_id=media.expected_media_set_id,
            expected=correlation.expected_media_revision,
            actual=media.expected_media_revision,
        )
        if revision_issue is not None:
            _append(revision_issue, issues)

    if capability.set_id != correlation.capability_observation_set_id:
        _append(
            ProgramPreflightCombinationIssue(
                ProgramPreflightInvalidCode.CORRELATION_COMPONENT_MISMATCH,
                ConsumerPreflightCorrelationField.CAPABILITY_OBSERVATION_SET_ID,
            ),
            issues,
        )
    else:
        revision_issue = _revision_issue(
            owner_kind=CorrelationComponentOwnerKind.CAPABILITY_OBSERVATION,
            owner_id=capability.set_id,
            expected=correlation.capability_observation_revision,
            actual=capability.revision,
        )
        if revision_issue is not None:
            _append(revision_issue, issues)
    if capability.consumer_kind is not correlation.consumer_kind:
        _append(
            ProgramPreflightCombinationIssue(
                ProgramPreflightInvalidCode.CONSUMER_KIND_MISMATCH,
                ConsumerPreflightCorrelationField.CONSUMER_KIND,
            ),
            issues,
        )
    if capability.program_correlation != correlation.program_correlation:
        _append(
            ProgramPreflightCombinationIssue(
                ProgramPreflightInvalidCode.CORRELATION_COMPONENT_MISMATCH,
                ConsumerPreflightCorrelationField.PROGRAM_CORRELATION,
            ),
            issues,
        )
    if capability.media_observation_set_id != correlation.media_observation_set_id:
        _append(
            ProgramPreflightCombinationIssue(
                ProgramPreflightInvalidCode.CORRELATION_COMPONENT_MISMATCH,
                ConsumerPreflightCorrelationField.MEDIA_OBSERVATION_SET_ID,
            ),
            issues,
        )
    else:
        revision_issue = _revision_issue(
            owner_kind=CorrelationComponentOwnerKind.MEDIA_OBSERVATION,
            owner_id=capability.media_observation_set_id,
            expected=correlation.media_observation_revision,
            actual=capability.media_observation_revision,
        )
        if revision_issue is not None:
            _append(revision_issue, issues)
    expected_scope = (
        CapabilityEvidenceScope.REALTIME
        if correlation.consumer_kind is ConsumerKind.PREVIEW
        else CapabilityEvidenceScope.OFFLINE
    )
    if capability.scope is not expected_scope:
        for evidence in capability.requirements:
            _append(
                ProgramPreflightCapabilitySetIssue(
                    ProgramPreflightInvalidCode.CONTRADICTORY_CAPABILITY_EVIDENCE,
                    evidence.requirement,
                ),
                issues,
            )

    return issues


_COLOR_BLOCKED_CODES = {
    ColorReadinessState.CONFIRMATION_REQUIRED: (
        ProgramPreflightBlockedCode.COLOR_CONFIRMATION_REQUIRED
    ),
    ColorReadinessState.CONFLICT_BLOCKED: (
        ProgramPreflightBlockedCode.COLOR_CONFLICT
    ),
    ColorReadinessState.UNSUPPORTED_BLOCKED: (
        ProgramPreflightBlockedCode.COLOR_UNSUPPORTED
    ),
    ColorReadinessState.UNKNOWN_BLOCKED: (
        ProgramPreflightBlockedCode.COLOR_UNKNOWN
    ),
    ColorReadinessState.STALE: ProgramPreflightBlockedCode.COLOR_STALE,
}


def _color_issues(
    program: ProgramEvaluationSuccess,
    media: ProgramMediaEvidenceSet,
) -> list[ProgramPreflightBlockedIssue]:
    """Require fresh, revision-bound color readiness for every video source."""

    by_asset: dict[str, ProgramAssetEvidence] = {}
    for evidence in media.assets:
        by_asset.setdefault(evidence.asset_id, evidence)
    issues: list[ProgramPreflightBlockedIssue] = []
    for dependency in program.source_dependencies:
        if dependency.source.kind is not StreamKind.VIDEO:
            continue
        evidence = by_asset.get(dependency.source.asset_id)
        if evidence is None or not isinstance(
            evidence.observation, AssetObservedMedia
        ):
            continue
        if isinstance(evidence.comparison, MediaBaselineChanged):
            continue
        if dependency.binding is None:
            continue
        observed = next(
            (
                item
                for item in evidence.observation.video_color
                if item.container_stream_index
                == dependency.binding.container_stream_index
            ),
            None,
        )
        if observed is None:
            issues.append(
                ProgramPreflightColorIssue(
                    ProgramPreflightBlockedCode.COLOR_UNKNOWN,
                    dependency.source,
                    ColorReadinessState.UNKNOWN_BLOCKED,
                )
            )
            continue
        if observed.format_stream_id != dependency.binding.format_stream_id:
            issues.append(
                ProgramPreflightColorIssue(
                    ProgramPreflightBlockedCode.COLOR_BINDING_MISMATCH,
                    dependency.source,
                    None,
                )
            )
            continue
        revision = evidence.observation.revision_signature
        facts = observed.facts
        if (
            facts.media_size_bytes,
            facts.media_modified_time_ns,
        ) != (revision.size_bytes, revision.modified_time_ns):
            issues.append(
                ProgramPreflightColorIssue(
                    ProgramPreflightBlockedCode.COLOR_STALE,
                    dependency.source,
                    ColorReadinessState.STALE,
                )
            )
            continue
        readiness = resolve_color_readiness(
            facts,
            dependency.color_interpretation,
        )
        code = _COLOR_BLOCKED_CODES.get(readiness.state)
        if code is not None:
            issues.append(
                ProgramPreflightColorIssue(
                    code,
                    dependency.source,
                    readiness.state,
                )
            )
    return issues


def _lut_issues(
    program: ProgramEvaluationSuccess,
    evidence: tuple[ProgramLutEvidence, ...],
) -> list[ProgramPreflightBlockedIssue]:
    """Require usable creative LUT content for every Program video layer.

    A layer without a creative LUT needs no evidence. A layer with one needs
    exactly one resolution for that Clip identity, and it must be RESOLVED:
    missing content or a grid that contradicts the recorded size blocks the
    consumer instead of rendering an unfiltered or substituted picture.
    """

    by_clip = {value.clip_id: value for value in evidence}
    issues: list[ProgramPreflightBlockedIssue] = []
    for layer in _program_video_layers(program):
        reference = layer.lut
        if reference is None:
            continue
        resolved = by_clip.get(layer.clip_id)
        if resolved is None or resolved.state is not LutResolutionState.RESOLVED:
            issues.append(
                ProgramPreflightLutIssue(
                    (
                        ProgramPreflightBlockedCode.LUT_SIZE_MISMATCH
                        if resolved is not None
                        and resolved.state is LutResolutionState.SIZE_MISMATCH
                        else ProgramPreflightBlockedCode.LUT_MISSING
                    ),
                    layer.clip_id,
                    reference.lut_id,
                    (
                        LutResolutionState.SIZE_MISMATCH
                        if resolved is not None
                        and resolved.state is LutResolutionState.SIZE_MISMATCH
                        else LutResolutionState.MISSING
                    ),
                )
            )
    return issues


def _program_video_layers(program: ProgramEvaluationSuccess):
    """Yield every Program video layer of any semantics shape."""

    semantics = program.semantics
    if isinstance(semantics, ProgramInstantSemantics):
        return tuple(semantics.video_layers)
    return tuple(
        layer
        for segment in semantics.segments
        for layer in segment.video_layers
    )


def _media_issues(
    program: ProgramEvaluationSuccess,
    media: ProgramMediaEvidenceSet,
    *,
    correlation: ConsumerPreflightCorrelation,
    provisional_media_policy: ProvisionalMediaPolicy,
) -> tuple[list[ProgramPreflightInvalidIssue], list[ProgramPreflightBlockedIssue]]:
    invalid: list[ProgramPreflightInvalidIssue] = []
    blocked: list[ProgramPreflightBlockedIssue] = []
    dependencies = program.source_dependencies
    expected_assets = tuple(sorted({dependency.source.asset_id for dependency in dependencies}))
    by_asset: dict[str, list[ProgramAssetEvidence]] = {}
    for evidence in media.assets:
        by_asset.setdefault(evidence.asset_id, []).append(evidence)

    expected_asset_set = set(expected_assets)
    for asset_id in expected_assets:
        count = len(by_asset.get(asset_id, ()))
        if count == 0:
            _append(
                ProgramPreflightAssetSetIssue(
                    ProgramPreflightInvalidCode.MISSING_ASSET_EVIDENCE,
                    asset_id,
                ),
                invalid,
            )
        elif count > 1:
            _append(
                ProgramPreflightAssetSetIssue(
                    ProgramPreflightInvalidCode.DUPLICATE_ASSET_EVIDENCE,
                    asset_id,
                ),
                invalid,
            )
    for asset_id in sorted(set(by_asset) - expected_asset_set):
        _append(
            ProgramPreflightAssetSetIssue(
                ProgramPreflightInvalidCode.UNEXPECTED_ASSET_EVIDENCE,
                asset_id,
            ),
            invalid,
        )

    for asset_id in expected_assets:
        entries = by_asset.get(asset_id, ())
        if len(entries) != 1:
            continue
        asset = entries[0]
        asset_dependencies = tuple(
            dependency
            for dependency in dependencies
            if dependency.source.asset_id == asset_id
        )
        _validate_asset_identity(asset, invalid)
        _append_validation_gate(
            asset,
            blocked,
            consumer_kind=correlation.consumer_kind,
            provisional_media_policy=provisional_media_policy,
        )
        expected_streams = {dependency.source: dependency for dependency in asset_dependencies}
        stream_by_source: dict[ProgramSourceKey, list[ProgramStreamEvidence]] = {}
        for stream in asset.streams:
            stream_by_source.setdefault(stream.dependency.source, []).append(stream)
            if stream.dependency.source.asset_id != asset_id:
                _append(
                    ProgramPreflightStreamSetIssue(
                        ProgramPreflightInvalidCode.CONTRADICTORY_STREAM_EVIDENCE,
                        stream.dependency.source,
                    ),
                    invalid,
                )
        for source in sorted(expected_streams, key=_source_key):
            candidates = stream_by_source.get(source, ())
            expected_dependency = expected_streams[source]
            if not candidates:
                _append(
                    ProgramPreflightStreamSetIssue(
                        ProgramPreflightInvalidCode.MISSING_STREAM_EVIDENCE,
                        source,
                    ),
                    invalid,
                )
                continue
            if len(candidates) > 1:
                _append(
                    ProgramPreflightStreamSetIssue(
                        ProgramPreflightInvalidCode.DUPLICATE_STREAM_EVIDENCE,
                        source,
                    ),
                    invalid,
                )
                continue
            if candidates[0].dependency != expected_dependency:
                _append(
                    ProgramPreflightStreamSetIssue(
                        ProgramPreflightInvalidCode.CONTRADICTORY_STREAM_EVIDENCE,
                        source,
                    ),
                    invalid,
                )
        for source in sorted(set(stream_by_source) - set(expected_streams), key=_source_key):
            if source.asset_id != asset_id:
                continue
            _append(
                ProgramPreflightStreamSetIssue(
                    ProgramPreflightInvalidCode.UNEXPECTED_STREAM_EVIDENCE,
                    source,
                ),
                invalid,
            )
        if any(
            isinstance(issue, ProgramPreflightAssetSetIssue)
            and issue.asset_id == asset_id
            for issue in invalid
        ):
            continue
        if not _observation_is_observed(asset):
            _append_asset_state_issue(asset, blocked)
            continue
        _validate_observed_asset(asset, invalid, blocked)
        if any(
            isinstance(issue, ProgramPreflightAssetSetIssue)
            and issue.asset_id == asset_id
            for issue in invalid
        ):
            continue
        actual_streams = _actual_streams(asset)
        for dependency in asset_dependencies:
            stream_entries = stream_by_source.get(dependency.source, ())
            if len(stream_entries) != 1 or stream_entries[0].dependency != dependency:
                continue
            stream_evidence = stream_entries[0]
            expected_index = (
                None
                if dependency.binding is None
                else dependency.binding.container_stream_index
            )
            if stream_evidence.observed_container_stream_index != expected_index:
                _append(
                    ProgramPreflightStreamSetIssue(
                        ProgramPreflightInvalidCode.CONTRADICTORY_STREAM_EVIDENCE,
                        dependency.source,
                    ),
                    invalid,
                )
                continue
            _validate_dependency(
                dependency,
                stream_evidence,
                actual_streams,
                blocked,
                tuple(
                    contribution.channels
                    for segment in getattr(
                        program.semantics, "segments", (program.semantics,),
                    )
                    for contribution in segment.audio_contributions
                    if contribution.source == dependency.source
                ),
                allow_unproven_cadence=(
                    (
                        provisional_media_policy
                        is ProvisionalMediaPolicy.ON_DEMAND_PTS
                        and correlation.consumer_kind is ConsumerKind.PREVIEW
                    )
                    or (
                        provisional_media_policy
                        is ProvisionalMediaPolicy.CONSUMED_RANGE_PTS
                        and correlation.consumer_kind is ConsumerKind.EXPORT
                    )
                ),
            )
    return invalid, blocked


def _validate_asset_identity(
    asset: ProgramAssetEvidence,
    invalid: list[ProgramPreflightInvalidIssue],
) -> None:
    contradictions = (
        asset.observation.asset_id != asset.asset_id,
        asset.expected_baseline is not None
        and asset.expected_baseline.asset_id != asset.asset_id,
        asset.comparison is not None
        and asset.comparison.asset_id != asset.asset_id,
        isinstance(asset.observation, AssetObservedMedia)
        and asset.comparison is None,
        not isinstance(asset.observation, AssetObservedMedia)
        and asset.comparison is not None,
        isinstance(asset.comparison, MediaBaselineUnverified)
        and asset.expected_baseline is not None,
        isinstance(asset.comparison, (MediaBaselineMatch, MediaBaselineChanged))
        and asset.expected_baseline is None,
        asset.comparison is not None
        and asset.comparison.purpose is not MediaComparisonPurpose.CONSUMPTION,
    )
    if any(contradictions):
        _append(
            ProgramPreflightAssetSetIssue(
                ProgramPreflightInvalidCode.CONTRADICTORY_ASSET_EVIDENCE,
                asset.asset_id,
            ),
            invalid,
        )
    if not isinstance(asset.observation, AssetObservedMedia) and any(
        stream.observed_container_stream_index is not None
        or stream.decode_status is not MediaDecodeStatus.UNKNOWN
        for stream in asset.streams
    ):
        _append(
            ProgramPreflightAssetSetIssue(
                ProgramPreflightInvalidCode.CONTRADICTORY_ASSET_EVIDENCE,
                asset.asset_id,
            ),
            invalid,
        )


def _observation_is_observed(asset: ProgramAssetEvidence) -> bool:
    return isinstance(asset.observation, AssetObservedMedia)


def _append_validation_gate(
    asset: ProgramAssetEvidence,
    blocked: list[ProgramPreflightBlockedIssue],
    *,
    consumer_kind: ConsumerKind,
    provisional_media_policy: ProvisionalMediaPolicy,
) -> None:
    """Apply the consumer's media evidence-level policy.

    Provisional media reaches a consumer only through the policy it declares:
    the realtime Preview decodes exact on-demand PTS and the offline Export
    family proves the consumed source ranges while rendering. Transition handle
    precision and every other consumer keep requiring complete evidence.

    A failed full verification is not one fact: tokens that report an
    unreadable, unreachable or differently bound source also invalidate the
    bounded consumer, while tokens that only report the missing whole-file
    cadence proof (or a raced/incompatible full-scan result) say nothing about
    the frames a bounded consumer actually reads. Only the latter are admitted
    under ``CONSUMED_RANGE_PTS``, and the persisted failure record is never
    rewritten by this decision.
    """

    if asset.validation is MediaValidationState.FULL_SCAN_PENDING:
        if _provisional_media_is_admissible(
            consumer_kind=consumer_kind,
            provisional_media_policy=provisional_media_policy,
        ):
            return
        _append(
            ProgramPreflightAssetStateIssue(
                ProgramPreflightBlockedCode.MEDIA_VALIDATION_PENDING,
                asset.asset_id,
            ),
            blocked,
        )
    elif asset.validation is MediaValidationState.FULL_SCAN_FAILED:
        if (
            provisional_media_policy is ProvisionalMediaPolicy.CONSUMED_RANGE_PTS
            and consumer_kind is ConsumerKind.EXPORT
            and asset.validation_failure is not None
            and asset.validation_failure
            not in _BOUNDED_MEDIA_UNCONSUMABLE_FAILURES
        ):
            return
        _append(
            ProgramPreflightAssetStateIssue(
                ProgramPreflightBlockedCode.MEDIA_VALIDATION_FAILED,
                asset.asset_id,
            ),
            blocked,
        )


def _provisional_media_is_admissible(
    *,
    consumer_kind: ConsumerKind,
    provisional_media_policy: ProvisionalMediaPolicy,
) -> bool:
    if provisional_media_policy is ProvisionalMediaPolicy.ON_DEMAND_PTS:
        return consumer_kind is ConsumerKind.PREVIEW
    if provisional_media_policy is ProvisionalMediaPolicy.CONSUMED_RANGE_PTS:
        return consumer_kind is ConsumerKind.EXPORT
    return False


def _append_asset_state_issue(
    asset: ProgramAssetEvidence,
    blocked: list[ProgramPreflightBlockedIssue],
) -> None:
    observation = asset.observation
    if isinstance(observation, AssetUnavailableMedia):
        code = (
            ProgramPreflightBlockedCode.MEDIA_MISSING
            if observation.outcome is MediaObservationOutcome.MISSING
            else ProgramPreflightBlockedCode.MEDIA_OFFLINE
        )
    elif isinstance(observation, AssetUnresolvedMedia):
        code = (
            ProgramPreflightBlockedCode.MEDIA_OBSERVATION_UNKNOWN
            if observation.outcome is MediaObservationOutcome.UNKNOWN
            else ProgramPreflightBlockedCode.MEDIA_OBSERVATION_FAILED
        )
    else:
        return
    _append(ProgramPreflightAssetStateIssue(code, asset.asset_id), blocked)


def _validate_observed_asset(
    asset: ProgramAssetEvidence,
    invalid: list[ProgramPreflightInvalidIssue],
    blocked: list[ProgramPreflightBlockedIssue],
) -> None:
    observation = asset.observation
    comparison = asset.comparison
    if not isinstance(observation, AssetObservedMedia):
        return
    computed_comparison = compare_media_revision_signatures(
        asset.expected_baseline,
        observation,
        purpose=MediaComparisonPurpose.CONSUMPTION,
    )
    if comparison != computed_comparison:
        _append(
            ProgramPreflightAssetSetIssue(
                ProgramPreflightInvalidCode.CONTRADICTORY_ASSET_EVIDENCE,
                asset.asset_id,
            ),
            invalid,
        )
        return
    comparison = computed_comparison
    if isinstance(comparison, MediaBaselineChanged):
        _append(
            ProgramPreflightAssetChangedIssue(
                ProgramPreflightBlockedCode.MEDIA_CHANGED,
                asset.asset_id,
                comparison,
            ),
            blocked,
        )
    elif not isinstance(
        comparison,
        (MediaBaselineMatch, MediaBaselineUnverified),
    ):
        _append(
            ProgramPreflightAssetStateIssue(
                ProgramPreflightBlockedCode.MEDIA_OBSERVATION_UNKNOWN,
                asset.asset_id,
            ),
            blocked,
        )


def _actual_streams(asset: ProgramAssetEvidence) -> dict[int, PhysicalStreamSignature]:
    observation = asset.observation
    if not isinstance(observation, AssetObservedMedia):
        return {}
    return {
        stream.container_stream_index: stream
        for stream in observation.revision_signature.physical_streams
    }


def _validate_dependency(
    dependency: ProgramSourceDependency,
    evidence: ProgramStreamEvidence,
    actual_streams: dict[int, PhysicalStreamSignature],
    blocked: list[ProgramPreflightBlockedIssue],
    channel_selections: tuple[tuple[int, int] | None, ...] = (),
    *,
    allow_unproven_cadence: bool = False,
) -> None:
    binding = dependency.binding
    if binding is None:
        _append(
            ProgramPreflightBindingMissingIssue(
                ProgramPreflightBlockedCode.BINDING_MISSING,
                dependency.source,
                dependency,
            ),
            blocked,
        )
        return
    actual = actual_streams.get(binding.container_stream_index)
    if actual is None:
        _append(
            ProgramPreflightBindingMismatchIssue(
                ProgramPreflightBlockedCode.BINDING_INDEX_MISMATCH,
                dependency.source,
                binding,
                None,
            ),
            blocked,
        )
        return
    if actual.kind is not binding.kind:
        _append(
            ProgramPreflightBindingMismatchIssue(
                ProgramPreflightBlockedCode.BINDING_KIND_MISMATCH,
                dependency.source,
                binding,
                actual,
            ),
            blocked,
        )
    if actual.format_stream_id != binding.format_stream_id:
        _append(
            ProgramPreflightBindingMismatchIssue(
                ProgramPreflightBlockedCode.BINDING_FORMAT_ID_MISMATCH,
                dependency.source,
                binding,
                actual,
            ),
            blocked,
        )
    if actual.kind is not binding.kind:
        return
    _validate_audio_layout(dependency, actual, blocked, channel_selections)
    _validate_source_facts(
        dependency,
        actual,
        blocked,
        allow_unproven_cadence=allow_unproven_cadence,
    )
    if evidence.decode_status is MediaDecodeStatus.FAILED:
        _append(
            ProgramPreflightDecodeIssue(
                ProgramPreflightBlockedCode.MEDIA_DECODE_FAILED,
                dependency.source,
                binding.container_stream_index,
                evidence.decode_status,
            ),
            blocked,
        )
    elif evidence.decode_status is MediaDecodeStatus.UNKNOWN:
        _append(
            ProgramPreflightDecodeIssue(
                ProgramPreflightBlockedCode.MEDIA_DECODE_UNKNOWN,
                dependency.source,
                binding.container_stream_index,
                evidence.decode_status,
            ),
            blocked,
        )


def _validate_audio_layout(
    dependency: ProgramSourceDependency,
    actual: PhysicalStreamSignature,
    blocked: list[ProgramPreflightBlockedIssue],
    channel_selections: tuple[tuple[int, int] | None, ...] = (),
) -> None:
    if dependency.source.kind is not StreamKind.AUDIO:
        return
    channel_count = actual.channel_count
    if channel_count is None:
        _append(
            ProgramPreflightSourceFactIssue(
                ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNKNOWN,
                dependency,
                actual,
                ProgramSourceFactField.AUDIO_CHANNEL_COUNT,
            ),
            blocked,
        )
        return
    selections = channel_selections or (None,)
    if 0 < channel_count <= 64 and all(
        (channel_count in SUPPORTED_AUDIO_CHANNEL_COUNTS if selection is None
         else all(0 <= channel < channel_count for channel in selection))
        for selection in selections
    ):
        return
    _append(
        ProgramPreflightSourceFactIssue(
            ProgramPreflightBlockedCode.MEDIA_AUDIO_LAYOUT_UNSUPPORTED,
            dependency,
            actual,
            ProgramSourceFactField.AUDIO_CHANNEL_COUNT,
        ),
        blocked,
    )


def _source_issue(
    code: ProgramPreflightBlockedCode,
    dependency: ProgramSourceDependency,
    actual: PhysicalStreamSignature,
    field: ProgramSourceFactField,
    blocked: list[ProgramPreflightBlockedIssue],
) -> None:
    _append(ProgramPreflightSourceFactIssue(code, dependency, actual, field), blocked)


def _validate_source_facts(
    dependency: ProgramSourceDependency,
    actual: PhysicalStreamSignature,
    blocked: list[ProgramPreflightBlockedIssue],
    *,
    allow_unproven_cadence: bool = False,
) -> None:
    """Compare the observed source facts with the declared Program facts.

    ``allow_unproven_cadence`` is set only by consumers that declare bounded
    on-demand sampling (``ON_DEMAND_PTS`` Preview and ``CONSUMED_RANGE_PTS``
    Export). Their quick-index observation proves no cadence, so the exact
    cadence declaration is not contradicted by its absence; a quick index that
    reports different proven facts still blocks.
    """
    if actual.first_presentation_time is None:
        _source_issue(
            ProgramPreflightBlockedCode.SOURCE_PRESENTATION_TIMING_MISSING,
            dependency,
            actual,
            ProgramSourceFactField.FIRST_PRESENTATION_TIME,
            blocked,
        )
    if actual.presentation_offset != dependency.presentation_offset:
        code = (
            ProgramPreflightBlockedCode.SOURCE_PRESENTATION_TIMING_MISSING
            if actual.presentation_offset is None
            else ProgramPreflightBlockedCode.SOURCE_DECLARATION_MISMATCH
        )
        _source_issue(
            code,
            dependency,
            actual,
            ProgramSourceFactField.PRESENTATION_OFFSET,
            blocked,
        )
    if dependency.declared_duration is not None:
        if actual.duration is None:
            _source_issue(
                ProgramPreflightBlockedCode.SOURCE_PRESENTATION_TIMING_MISSING,
                dependency,
                actual,
                ProgramSourceFactField.DECLARED_DURATION,
                blocked,
            )
        elif actual.duration != dependency.declared_duration:
            _source_issue(
                ProgramPreflightBlockedCode.SOURCE_DECLARATION_MISMATCH,
                dependency,
                actual,
                ProgramSourceFactField.DECLARED_DURATION,
                blocked,
            )
    if dependency.source.kind is StreamKind.VIDEO:
        unproven_cadence = (
            actual.frame_rate_mode is VideoFrameRateMode.UNKNOWN
            or (actual.frame_rate_mode is None and actual.frame_rate is None)
        )
        if actual.frame_rate_mode is None:
            _source_issue(
                ProgramPreflightBlockedCode.SOURCE_DECLARATION_FACT_MISSING,
                dependency,
                actual,
                ProgramSourceFactField.FRAME_RATE_MODE,
                blocked,
            )
        elif (
            actual.frame_rate_mode != dependency.frame_rate_mode
            and not (
                allow_unproven_cadence
                and actual.frame_rate_mode is VideoFrameRateMode.UNKNOWN
            )
        ):
            _source_issue(
                ProgramPreflightBlockedCode.SOURCE_DECLARATION_MISMATCH,
                dependency,
                actual,
                ProgramSourceFactField.FRAME_RATE_MODE,
                blocked,
            )
        if dependency.frame_rate is not None:
            if actual.frame_rate is None:
                # An index-only observation proves no cadence at all. A bounded
                # consumer (Export/Delivery) never uses it, so the absence is
                # not a contradiction it must refuse.
                if not (allow_unproven_cadence and unproven_cadence):
                    _source_issue(
                        ProgramPreflightBlockedCode.SOURCE_DECLARATION_FACT_MISSING,
                        dependency,
                        actual,
                        ProgramSourceFactField.FRAME_RATE,
                        blocked,
                    )
            elif actual.frame_rate != dependency.frame_rate:
                _source_issue(
                    ProgramPreflightBlockedCode.SOURCE_DECLARATION_MISMATCH,
                    dependency,
                    actual,
                    ProgramSourceFactField.FRAME_RATE,
                    blocked,
                )
        if actual.display_transform is None:
            _source_issue(
                ProgramPreflightBlockedCode.SOURCE_DECLARATION_FACT_MISSING,
                dependency,
                actual,
                ProgramSourceFactField.DISPLAY_TRANSFORM,
                blocked,
            )
        elif actual.display_transform != dependency.display_transform:
            _source_issue(
                ProgramPreflightBlockedCode.SOURCE_DECLARATION_MISMATCH,
                dependency,
                actual,
                ProgramSourceFactField.DISPLAY_TRANSFORM,
                blocked,
            )
        if actual.coded_width_pixels is None:
            _source_issue(
                ProgramPreflightBlockedCode.VIDEO_CODED_RASTER_MISSING,
                dependency,
                actual,
                ProgramSourceFactField.CODED_WIDTH_PIXELS,
                blocked,
            )
        if actual.coded_height_pixels is None:
            _source_issue(
                ProgramPreflightBlockedCode.VIDEO_CODED_RASTER_MISSING,
                dependency,
                actual,
                ProgramSourceFactField.CODED_HEIGHT_PIXELS,
                blocked,
            )
        if actual.pixel_aspect_ratio is None:
            _source_issue(
                ProgramPreflightBlockedCode.VIDEO_PIXEL_ASPECT_RATIO_MISSING,
                dependency,
                actual,
                ProgramSourceFactField.PIXEL_ASPECT_RATIO,
                blocked,
            )
    else:
        if dependency.declared_sample_rate is None:
            _source_issue(
                ProgramPreflightBlockedCode.SOURCE_DECLARATION_FACT_MISSING,
                dependency,
                actual,
                ProgramSourceFactField.DECLARED_SAMPLE_RATE,
                blocked,
            )
        elif actual.sample_rate is None:
            _source_issue(
                ProgramPreflightBlockedCode.SOURCE_DECLARATION_FACT_MISSING,
                dependency,
                actual,
                ProgramSourceFactField.DECLARED_SAMPLE_RATE,
                blocked,
            )
        elif actual.sample_rate != dependency.declared_sample_rate:
            _source_issue(
                ProgramPreflightBlockedCode.SOURCE_DECLARATION_MISMATCH,
                dependency,
                actual,
                ProgramSourceFactField.DECLARED_SAMPLE_RATE,
                blocked,
            )


def _capability_issues(
    program: ProgramEvaluationSuccess,
    capability: ProgramCapabilityEvidenceSet,
) -> tuple[list[ProgramPreflightInvalidIssue], list[ProgramPreflightBlockedIssue]]:
    invalid: list[ProgramPreflightInvalidIssue] = []
    blocked: list[ProgramPreflightBlockedIssue] = []
    expected = program.capability_requirements
    by_exact: dict[ProgramCapabilityRequirement, list[ProgramCapabilityEvidence]] = {}
    for evidence in capability.requirements:
        by_exact.setdefault(evidence.requirement, []).append(evidence)
    for requirement in expected:
        count = len(by_exact.get(requirement, ()))
        if count == 0:
            _append(
                ProgramPreflightCapabilitySetIssue(
                    ProgramPreflightInvalidCode.MISSING_CAPABILITY_EVIDENCE,
                    requirement,
                ),
                invalid,
            )
        elif count > 1:
            _append(
                ProgramPreflightCapabilitySetIssue(
                    ProgramPreflightInvalidCode.DUPLICATE_CAPABILITY_EVIDENCE,
                    requirement,
                ),
                invalid,
            )
    for evidence in capability.requirements:
        if not any(evidence.requirement == requirement for requirement in expected):
            if any(
                _same_requirement_identity(evidence.requirement, requirement)
                for requirement in expected
            ):
                code = ProgramPreflightInvalidCode.CONTRADICTORY_CAPABILITY_EVIDENCE
            else:
                code = ProgramPreflightInvalidCode.UNEXPECTED_CAPABILITY_EVIDENCE
            _append(ProgramPreflightCapabilitySetIssue(code, evidence.requirement), invalid)
    for requirement in expected:
        entries = by_exact.get(requirement, ())
        if len(entries) != 1:
            continue
        evidence = entries[0]
        if evidence.scope is not capability.scope:
            _append(
                ProgramPreflightCapabilitySetIssue(
                    ProgramPreflightInvalidCode.CONTRADICTORY_CAPABILITY_EVIDENCE,
                    requirement,
                ),
                invalid,
            )
            continue
        if evidence.support is CapabilitySupport.UNSUPPORTED:
            _append(
                ProgramPreflightCapabilityUnsupportedIssue(
                    ProgramPreflightBlockedCode.CAPABILITY_UNSUPPORTED,
                    requirement,
                    evidence.scope,
                    evidence.executor_id,
                    evidence.executor_revision,
                ),
                blocked,
            )
        elif evidence.support is CapabilitySupport.UNKNOWN:
            _append(
                ProgramPreflightCapabilityUnknownIssue(
                    ProgramPreflightBlockedCode.CAPABILITY_UNKNOWN,
                    requirement,
                    evidence.scope,
                    evidence.executor_id,
                    evidence.executor_revision,
                    evidence.unknown_reason,
                ),
                blocked,
            )
    return invalid, blocked


@dataclass(frozen=True, slots=True)
class ProgramPreflightReady:
    correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    issues: tuple[()] = ()
    status: ConsumerPreflightStatus = field(
        init=False,
        default=ConsumerPreflightStatus.READY,
    )

    def __post_init__(self) -> None:
        _validate_result_root(self.correlation, self.program)
        if self.issues != ():
            raise ValueError("ready result cannot contain issues")


@dataclass(frozen=True, slots=True)
class ProgramPreflightBlocked:
    correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    issues: tuple[ProgramPreflightBlockedIssue, ...]
    status: ConsumerPreflightStatus = field(
        init=False,
        default=ConsumerPreflightStatus.BLOCKED,
    )

    def __post_init__(self) -> None:
        _validate_result_root(self.correlation, self.program)
        if not isinstance(self.issues, tuple) or not self.issues:
            raise ValueError("blocked result requires non-empty issues")
        if any(not isinstance(issue, _BLOCKED_ISSUE_TYPES) for issue in self.issues):
            raise TypeError("blocked issues must belong to the closed blocked union")
        canonical = _canonical_issues(list(self.issues))
        object.__setattr__(self, "issues", canonical)

    @property
    def recovery_actions(self) -> tuple[object, ...]:
        actions: list[object] = []
        for issue in self.issues:
            for action in getattr(issue, "recovery_actions", ()):
                if action not in actions:
                    actions.append(action)
        return tuple(action for action in ProgramMediaRecoveryAction if action in actions)


@dataclass(frozen=True, slots=True)
class ProgramPreflightStale:
    correlation: ConsumerPreflightCorrelation
    expected_correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    issues: tuple[ProgramPreflightStaleIssue, ...]
    status: ConsumerPreflightStatus = field(
        init=False,
        default=ConsumerPreflightStatus.STALE,
    )

    def __post_init__(self) -> None:
        _validate_result_root(self.correlation, self.program)
        if not isinstance(self.expected_correlation, ConsumerPreflightCorrelation):
            raise TypeError("expected_correlation must be a ConsumerPreflightCorrelation")
        if not isinstance(self.issues, tuple) or not self.issues:
            raise ValueError("stale result requires non-empty issues")
        if any(not isinstance(issue, ProgramPreflightStaleIssue) for issue in self.issues):
            raise TypeError("stale issues must belong to the closed stale union")
        object.__setattr__(self, "issues", _canonical_issues(list(self.issues)))


@dataclass(frozen=True, slots=True)
class ProgramPreflightInvalid:
    correlation: ConsumerPreflightCorrelation
    program: ProgramEvaluationSuccess
    issues: tuple[ProgramPreflightInvalidIssue, ...]
    status: ConsumerPreflightStatus = field(
        init=False,
        default=ConsumerPreflightStatus.INVALID,
    )

    def __post_init__(self) -> None:
        _validate_result_root(self.correlation, self.program)
        if not isinstance(self.issues, tuple) or not self.issues:
            raise ValueError("invalid result requires non-empty issues")
        if any(not isinstance(issue, _INVALID_ISSUE_TYPES) for issue in self.issues):
            raise TypeError("invalid issues must belong to the closed invalid union")
        object.__setattr__(self, "issues", _canonical_issues(list(self.issues)))


ProgramConsumerPreflightResult: TypeAlias = (
    ProgramPreflightReady
    | ProgramPreflightBlocked
    | ProgramPreflightStale
    | ProgramPreflightInvalid
)


_INVALID_ISSUE_TYPES = (
    ProgramPreflightCombinationIssue,
    ProgramPreflightOriginIssue,
    ProgramPreflightRevisionIssue,
    ProgramPreflightAssetSetIssue,
    ProgramPreflightStreamSetIssue,
    ProgramPreflightCapabilitySetIssue,
)
_BLOCKED_ISSUE_TYPES = (
    ProgramPreflightAssetStateIssue,
    ProgramPreflightAssetChangedIssue,
    ProgramPreflightDecodeIssue,
    ProgramPreflightBindingMissingIssue,
    ProgramPreflightBindingMismatchIssue,
    ProgramPreflightSourceFactIssue,
    ProgramPreflightCapabilityUnsupportedIssue,
    ProgramPreflightCapabilityUnknownIssue,
    ProgramPreflightColorIssue,
    ProgramPreflightLutIssue,
)


def _validate_result_root(
    correlation: object,
    program: object,
) -> None:
    if not isinstance(correlation, ConsumerPreflightCorrelation):
        raise TypeError("correlation must be a ConsumerPreflightCorrelation")
    if type(program) is not ProgramEvaluationSuccess:
        raise TypeError("program must be the exact ProgramEvaluationSuccess type")


def evaluate_program_consumer_preflight(
    request: ProgramConsumerPreflightRequest,
) -> ProgramPreflightReady | ProgramPreflightBlocked | ProgramPreflightInvalid:
    if type(request) is not ProgramConsumerPreflightRequest:
        raise TypeError("request must be the exact ProgramConsumerPreflightRequest type")
    invalid = _correlation_issues(request)
    media_invalid, media_blocked = _media_issues(
        request.program,
        request.media_evidence,
        correlation=request.correlation,
        provisional_media_policy=request.provisional_media_policy,
    )
    capability_invalid, capability_blocked = _capability_issues(
        request.program,
        request.capability_evidence,
    )
    invalid.extend(media_invalid)
    invalid.extend(capability_invalid)
    if invalid:
        return ProgramPreflightInvalid(
            request.correlation,
            request.program,
            tuple(_canonical_issues(invalid)),
        )
    blocked = (
        media_blocked
        + capability_blocked
        + _color_issues(request.program, request.media_evidence)
        + _lut_issues(request.program, request.lut_evidence)
    )
    if blocked:
        return ProgramPreflightBlocked(
            request.correlation,
            request.program,
            tuple(_canonical_issues(blocked)),
        )
    return ProgramPreflightReady(request.correlation, request.program)


def accept_program_preflight_result(
    result: ProgramConsumerPreflightResult,
    *,
    expected_correlation: ConsumerPreflightCorrelation,
) -> ProgramConsumerPreflightResult:
    if not isinstance(result, _RESULT_TYPES):
        raise TypeError("result must be a shared Program preflight result")
    if not isinstance(expected_correlation, ConsumerPreflightCorrelation):
        raise TypeError("expected_correlation must be a ConsumerPreflightCorrelation")
    fields = changed_correlation_fields(result.correlation, expected_correlation)
    if not fields:
        return result
    codes: list[ProgramPreflightStaleCode] = []
    for field_name in fields:
        code = ProgramPreflightStaleCode(stale_code_for_field(field_name))
        if code not in codes:
            codes.append(code)
    issues = tuple(ProgramPreflightStaleIssue(code) for code in codes)
    return ProgramPreflightStale(
        result.correlation,
        expected_correlation,
        result.program,
        issues,
    )


_RESULT_TYPES = (
    ProgramPreflightReady,
    ProgramPreflightBlocked,
    ProgramPreflightStale,
    ProgramPreflightInvalid,
)
