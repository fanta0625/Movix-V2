"""Pure planning for consumer-owned media observation batches."""

from __future__ import annotations

from dataclasses import dataclass

from movix.core import (
    ContainerStreamBinding,
    LocalSemanticMediaTarget,
    MediaClip,
    Project,
    create_project_semantic_snapshot,
)
from movix.media import (
    MediaLocationObservation,
    MediaObservationBatchRequest,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
    AssetMediaObservation,
    AssetObservedMedia,
    AssetUnavailableMedia,
    AssetUnresolvedMedia,
    ExpectedAssetMediaBaselineView,
    ExpectedMediaLocation,
    MediaBaselineChanged,
    MediaBaselineMatch,
    MediaComparisonPurpose,
    MediaObservationFailure,
    MediaObservationFailureReason,
    MediaObservationReason,
    compare_media_revision_signatures,
)
from movix.program import (
    ProgramEvaluationResult,
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)


@dataclass(frozen=True, slots=True)
class MediaObservationBatchPlan:
    """Immutable pure plan for one exact consumer observation batch."""

    program: ProgramEvaluationSuccess | None
    scope: MediaObservationScope
    request: MediaObservationBatchRequest


@dataclass(frozen=True, slots=True)
class _MediaObservationBatchPlanningResult:
    plan: MediaObservationBatchPlan
    issue_code: str | None


@dataclass(frozen=True, slots=True)
class _TimelineMediaClipBinding:
    """Private Clip-to-Stream identity retained by the Timeline gate."""

    clip_id: str
    asset_id: str
    stream_id: str
    binding: ContainerStreamBinding | None

    def __post_init__(self) -> None:
        for name, value in (
            ("clip_id", self.clip_id),
            ("asset_id", self.asset_id),
            ("stream_id", self.stream_id),
        ):
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty string")
        if self.binding is not None and not isinstance(
            self.binding,
            ContainerStreamBinding,
        ):
            raise TypeError(
                "binding must be a ContainerStreamBinding or None"
            )


@dataclass(frozen=True, slots=True)
class _TimelineMediaObservationPlan:
    """Private exact observation scope for one Timeline label."""

    sequence_id: str
    timeline_id: str
    scope: MediaObservationScope
    request: MediaObservationBatchRequest
    clip_asset_ids: tuple[tuple[str, str], ...]
    clip_bindings: tuple[_TimelineMediaClipBinding, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.sequence_id, str) or not self.sequence_id:
            raise ValueError("sequence_id must be a non-empty string")
        if not isinstance(self.timeline_id, str) or not self.timeline_id:
            raise ValueError("timeline_id must be a non-empty string")
        if not isinstance(self.scope, MediaObservationScope):
            raise TypeError("scope must be a MediaObservationScope")
        if not isinstance(self.request, MediaObservationBatchRequest):
            raise TypeError("request must be a MediaObservationBatchRequest")
        pairs = tuple(self.clip_asset_ids)
        if any(
            not isinstance(pair, tuple)
            or len(pair) != 2
            or any(not isinstance(value, str) or not value for value in pair)
            for pair in pairs
        ):
            raise TypeError("clip_asset_ids must contain (Clip, Asset) identities")
        if pairs != tuple(sorted(pairs)):
            raise ValueError("clip_asset_ids must be sorted by Clip identity")
        if len({clip_id for clip_id, _ in pairs}) != len(pairs):
            raise ValueError("clip_asset_ids must contain unique Clip identities")
        bindings = tuple(self.clip_bindings)
        if any(
            not isinstance(binding, _TimelineMediaClipBinding)
            for binding in bindings
        ):
            raise TypeError(
                "clip_bindings must contain Timeline Clip binding identities"
            )
        if tuple(binding.clip_id for binding in bindings) != tuple(
            sorted(binding.clip_id for binding in bindings)
        ):
            raise ValueError("clip_bindings must be sorted by Clip identity")
        if len({binding.clip_id for binding in bindings}) != len(bindings):
            raise ValueError("clip_bindings must contain unique Clip identities")
        if tuple(
            (binding.clip_id, binding.asset_id) for binding in bindings
        ) != pairs:
            raise ValueError(
                "clip_bindings must preserve the Clip-to-Asset scope"
            )
        if self.request.scope is not None and self.request.scope != self.scope:
            raise ValueError("Timeline request scope must match its plan scope")

    @property
    def asset_ids(self) -> tuple[str, ...]:
        return tuple(request.asset_id for request in self.request.requests)

    @property
    def asset_ids_by_clip_id(self) -> tuple[tuple[str, str], ...]:
        return self.clip_asset_ids


@dataclass(frozen=True, slots=True)
class _TimelineMediaResourceClassification:
    """Private leaf vocabulary from typed owner observation values."""

    token: str
    status_text: str

    def __post_init__(self) -> None:
        if self.token not in {
            "pending",
            "match",
            "unverified",
            "changed",
            "missing",
            "offline",
            "unsupported",
            "observation_failed",
            "unbound",
            "binding_mismatch",
        }:
            raise ValueError("Timeline resource token is not supported")
        if not isinstance(self.status_text, str) or not self.status_text.strip():
            raise ValueError("Timeline resource status text must be non-empty")
        if len(self.status_text) > 80:
            raise ValueError("Timeline resource status text is too long")


def _build_timeline_media_observation_plan(
    project: Project,
    *,
    session_id: str,
    project_revision: int,
    tab_id: str,
    runtime_id: str,
    runtime_generation: int,
    source_context_id: str,
    source_context_revision: int,
) -> _TimelineMediaObservationPlan:
    """Build the current Sequence MediaClip scope without Program evaluation."""

    if not isinstance(project, Project):
        raise TypeError("project must be a Project")
    scope = MediaObservationScope(
        tab_id=tab_id,
        session_id=session_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        project_id=project.id,
        project_revision=project_revision,
        source_context_id=source_context_id,
        source_context_revision=source_context_revision,
    )
    timeline = project.get_timeline(project.sequence.timeline_id)
    clip_bindings = tuple(
        sorted(
            (
                _TimelineMediaClipBinding(
                    item.id,
                    item.asset_id,
                    item.stream_id,
                    project.get_asset(item.asset_id).get_stream(
                        item.stream_id
                    ).binding,
                )
                for track in timeline.tracks
                for item in track.items
                if isinstance(item, MediaClip)
            ),
            key=lambda binding: binding.clip_id,
        )
    )
    clip_asset_ids = tuple(
        (binding.clip_id, binding.asset_id) for binding in clip_bindings
    )
    asset_ids = tuple(sorted({asset_id for _, asset_id in clip_asset_ids}))
    requests = tuple(
        _timeline_media_observation_request(project, asset_id, scope)
        for asset_id in asset_ids
    )
    return _TimelineMediaObservationPlan(
        sequence_id=project.sequence.id,
        timeline_id=timeline.id,
        scope=scope,
        request=MediaObservationBatchRequest(requests),
        clip_asset_ids=clip_asset_ids,
        clip_bindings=clip_bindings,
    )


def _timeline_media_observation_request(
    project: Project,
    asset_id: str,
    scope: MediaObservationScope,
) -> MediaObservationRequest:
    asset = project.get_asset(asset_id)
    target = asset.semantic_media_target
    if not isinstance(target, LocalSemanticMediaTarget):
        raise TypeError("Timeline observation requires a local semantic target")
    return MediaObservationRequest(
        asset_id=asset_id,
        target=target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        scope=scope,
    )


def _classify_timeline_media_observation(
    *,
    expected_asset_id: str,
    observation: AssetMediaObservation | None,
    failure: MediaObservationFailure | None = None,
) -> _TimelineMediaResourceClassification:
    """Map only typed owner/source evidence to the private leaf vocabulary."""

    if not isinstance(expected_asset_id, str) or not expected_asset_id:
        raise ValueError("expected_asset_id must be a non-empty string")
    if observation is not None and observation.asset_id != expected_asset_id:
        return _TimelineMediaResourceClassification(
            "binding_mismatch",
            "Media binding mismatch",
        )
    if isinstance(observation, AssetObservedMedia):
        return _TimelineMediaResourceClassification(
            "unverified",
            "Media unverified",
        )
    if isinstance(observation, AssetUnavailableMedia):
        if observation.outcome.value == "missing":
            return _TimelineMediaResourceClassification("missing", "Media missing")
        return _TimelineMediaResourceClassification("offline", "Media offline")
    if isinstance(observation, AssetUnresolvedMedia):
        if observation.reason is MediaObservationReason.UNSUPPORTED_LOCATOR:
            return _TimelineMediaResourceClassification(
                "unsupported",
                "Media unsupported",
            )
        return _TimelineMediaResourceClassification(
            "observation_failed",
            "Media observation failed",
        )
    if (
        failure is not None
        and failure.reason is MediaObservationFailureReason.UNSUPPORTED_LOCATOR
    ):
        return _TimelineMediaResourceClassification(
            "unsupported",
            "Media unsupported",
        )
    return _TimelineMediaResourceClassification(
        "observation_failed",
        "Media observation failed",
    )


def _classify_timeline_media_against_asset(
    *,
    asset_baseline: object,
    observation: AssetMediaObservation | None,
    failure: MediaObservationFailure | None = None,
    expected_asset_id: str,
    expected_binding: ContainerStreamBinding | None = None,
) -> _TimelineMediaResourceClassification:
    """Classify a result using the exact Asset baseline without mutation."""

    if expected_binding is not None and not isinstance(
        expected_binding,
        ContainerStreamBinding,
    ):
        raise TypeError(
            "expected_binding must be a ContainerStreamBinding or None"
        )
    if expected_binding is None:
        return _TimelineMediaResourceClassification(
            "unbound",
            "Media unbound",
        )
    if isinstance(observation, AssetObservedMedia):
        if observation.asset_id != expected_asset_id or not (
            _timeline_binding_matches_observation(
                expected_binding,
                observation,
            )
        ):
            return _TimelineMediaResourceClassification(
                "binding_mismatch",
                "Media binding mismatch",
            )

    classification = _classify_timeline_media_observation(
        expected_asset_id=expected_asset_id,
        observation=observation,
        failure=failure,
    )
    if not isinstance(observation, AssetObservedMedia) or asset_baseline is None:
        return classification
    expected = ExpectedAssetMediaBaselineView(
        expected_asset_id,
        ExpectedMediaLocation(
            observation.location.requested_uri,
            observation.location.uri_kind,
            observation.location.resolved_location_key,
        ),
        asset_baseline,
    )
    comparison = compare_media_revision_signatures(
        expected,
        observation,
        purpose=MediaComparisonPurpose.CONSUMPTION,
    )
    if isinstance(comparison, MediaBaselineMatch):
        return _TimelineMediaResourceClassification("match", "Media verified")
    if isinstance(comparison, MediaBaselineChanged):
        return _TimelineMediaResourceClassification("changed", "Media changed")
    return classification


def _timeline_binding_matches_observation(
    binding: ContainerStreamBinding,
    observation: AssetObservedMedia,
) -> bool:
    """Match an accepted physical stream by its explicit binding identity."""

    for stream in observation.revision_signature.physical_streams:
        if stream.container_stream_index != binding.container_stream_index:
            continue
        return (
            stream.kind is binding.kind
            and (
                binding.format_stream_id is None
                or stream.format_stream_id == binding.format_stream_id
            )
        )
    return False


def build_media_observation_batch_plan(
    project: Project,
    *,
    session_id: str,
    project_revision: int,
    tab_id: str,
    runtime_id: str,
    runtime_generation: int,
    source_context_id: str,
    source_context_revision: int,
) -> MediaObservationBatchPlan:
    """Build the exact owner request set without performing media I/O."""

    return _build_media_observation_batch_plan_with_result(
        project,
        session_id=session_id,
        project_revision=project_revision,
        tab_id=tab_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        source_context_id=source_context_id,
        source_context_revision=source_context_revision,
    ).plan


def _build_media_observation_batch_plan_with_result(
    project: Project,
    *,
    session_id: str,
    project_revision: int,
    tab_id: str,
    runtime_id: str,
    runtime_generation: int,
    source_context_id: str,
    source_context_revision: int,
) -> _MediaObservationBatchPlanningResult:
    """Build a private consumer result without exposing Program DTOs to Qt."""

    correlation = ProgramInputCorrelation(
        session_id,
        project.id,
        project.sequence.id,
        project.timeline.id,
        project_revision,
        create_project_semantic_snapshot(project),
    )
    program_result = evaluate_full_program(project, correlation=correlation)
    scope = MediaObservationScope(
        tab_id=tab_id,
        session_id=session_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        project_id=project.id,
        project_revision=project_revision,
        source_context_id=source_context_id,
        source_context_revision=source_context_revision,
    )
    if not isinstance(program_result, ProgramEvaluationSuccess):
        return _MediaObservationBatchPlanningResult(
            MediaObservationBatchPlan(
                None,
                scope,
                MediaObservationBatchRequest(()),
            ),
            _program_result_issue_code(program_result),
        )

    asset_ids = tuple(
        sorted(
            {
                dependency.source.asset_id
                for dependency in program_result.source_dependencies
            }
        )
    )
    requests: list[MediaObservationRequest] = []
    for asset_id in asset_ids:
        asset = project.get_asset(asset_id)
        target = asset.semantic_media_target
        if not isinstance(target, LocalSemanticMediaTarget):
            raise TypeError("v0.4 consumer batch requires a local semantic media target")
        requests.append(
            MediaObservationRequest(
                asset_id=asset_id,
                target=target,
                location=MediaLocationObservation(
                    target.normalized_absolute_path,
                    MediaUriKind.ABSOLUTE_LOCAL,
                    target.resolved_location_key,
                ),
                scope=scope,
            )
        )
    return _MediaObservationBatchPlanningResult(
        MediaObservationBatchPlan(
            program_result,
            scope,
            MediaObservationBatchRequest(tuple(requests)),
        ),
        None,
    )


def _program_result_issue_code(result: ProgramEvaluationResult) -> str:
    """Project the first required Program failure issue to its stable code."""

    if isinstance(result, ProgramEvaluationSuccess):
        raise ValueError("successful Program evaluation has no failure issue")
    code = result.issues[0].code.value
    if not isinstance(code, str) or not code:
        raise ValueError("Program evaluation issue code must be a non-empty string")
    return code


__all__ = ["MediaObservationBatchPlan", "build_media_observation_batch_plan"]
