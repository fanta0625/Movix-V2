"""Pure planning for consumer-owned media observation batches."""

from __future__ import annotations

from dataclasses import dataclass

from movix.core import LocalSemanticMediaTarget, Project, create_project_semantic_snapshot
from movix.media import (
    MediaLocationObservation,
    MediaObservationBatchRequest,
    MediaObservationRequest,
    MediaObservationScope,
    MediaUriKind,
)
from movix.program import (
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
        return MediaObservationBatchPlan(
            None,
            scope,
            MediaObservationBatchRequest(()),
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
    return MediaObservationBatchPlan(
        program_result,
        scope,
        MediaObservationBatchRequest(tuple(requests)),
    )


__all__ = ["MediaObservationBatchPlan", "build_media_observation_batch_plan"]
