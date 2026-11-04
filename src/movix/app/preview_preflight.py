"""Preview admission through Program Semantic Evaluation and shared preflight."""

from __future__ import annotations

from dataclasses import dataclass

from movix.core._project import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.media import (
    MediaObservationBatchDelivery,
)
from movix.media._native import native_module_available
from movix.preflight import (
    CapabilityEvidenceScope,
    CapabilitySupport,
    ConsumerKind,
    ProgramCapabilityEvidence,
    ProgramConsumerPreflightResult,
    ProgramPreflightReady,
    ProvisionalMediaPolicy,
    build_program_consumer_preflight_request,
    build_program_lut_evidence,
    evaluate_program_consumer_preflight,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramEvaluationResult,
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)


_PREVIEW_EXECUTOR_ID = "movix.qt.pyav-preview.v0.1"
_PREVIEW_EXECUTOR_REVISION = 0
_PREVIEW_SUPPORTED_CAPABILITIES = frozenset(
    (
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
)


@dataclass(frozen=True, slots=True)
class PreviewProgramPreflightResult:
    program: ProgramEvaluationSuccess | None
    result: ProgramEvaluationResult | ProgramConsumerPreflightResult

    def __post_init__(self) -> None:
        ready = isinstance(self.result, ProgramPreflightReady)
        if ready and self.program is not self.result.program:
            raise ValueError("Ready Preview admission must expose its exact Program")
        if not ready and self.program is not None:
            raise ValueError("Blocked Preview admission cannot expose a Program")


def evaluate_preview_program_preflight(
    project: Project,
    *,
    session_id: str,
    project_revision: int,
    tab_id: str,
    runtime_id: str,
    runtime_generation: int,
    source_context_id: str,
    source_context_revision: int,
    request_id: str,
    batch: MediaObservationBatchDelivery,
    request_revision: int = 0,
    lut_library: object | None = None,
) -> PreviewProgramPreflightResult:
    correlation = ProgramInputCorrelation(
        session_id,
        project.id,
        project.sequence.id,
        project.timeline.id,
        project_revision,
        create_project_semantic_snapshot(project),
    )
    program = evaluate_full_program(project, correlation=correlation)
    if not isinstance(program, ProgramEvaluationSuccess):
        return PreviewProgramPreflightResult(None, program)
    request = build_program_consumer_preflight_request(
        program,
        project,
        consumer_kind=ConsumerKind.PREVIEW,
        request_id=request_id,
        request_revision=request_revision,
        tab_id=tab_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        consumer_generation=0,
        source_context_id=source_context_id,
        source_context_revision=source_context_revision,
        batch=batch,
        capability_scope=CapabilityEvidenceScope.REALTIME,
        executor_id=_PREVIEW_EXECUTOR_ID,
        executor_revision=_PREVIEW_EXECUTOR_REVISION,
        capability_evidence=_preview_capability_evidence(program),
        lut_evidence=build_program_lut_evidence(program, lut_library),
        provisional_media_policy=ProvisionalMediaPolicy.ON_DEMAND_PTS,
    )
    result = evaluate_program_consumer_preflight(request)
    return PreviewProgramPreflightResult(
        result.program if isinstance(result, ProgramPreflightReady) else None,
        result,
    )


def _preview_capability_evidence(
    program: ProgramEvaluationSuccess,
) -> tuple[ProgramCapabilityEvidence, ...]:
    available = _preview_backend_available()
    return tuple(
        ProgramCapabilityEvidence(
            requirement,
            CapabilityEvidenceScope.REALTIME,
            _PREVIEW_EXECUTOR_ID,
            _PREVIEW_EXECUTOR_REVISION,
            (
                CapabilitySupport.SUPPORTED
                if available
                and requirement.kind in _PREVIEW_SUPPORTED_CAPABILITIES
                else CapabilitySupport.UNSUPPORTED
            ),
        )
        for requirement in program.capability_requirements
    )


def _preview_backend_available() -> bool:
    """Report whether the realtime native execution backend is built.

    Program Preview decodes video and audio and mixes audio through
    ``movix._native``; PyAV is only used for import-time media observation and
    is not a Preview execution dependency.
    """

    return native_module_available()


__all__ = ["PreviewProgramPreflightResult", "evaluate_preview_program_preflight"]
