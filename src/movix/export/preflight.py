"""Export admission through Program Semantic Evaluation and shared preflight."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.util import find_spec

from movix.core._project import Project
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.core.time import TimeRange
from movix.media import MediaObservationBatchDelivery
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
    ProgramRangeRequest,
    evaluate_full_program,
    evaluate_program_range,
)


_EXPORT_EXECUTOR_ID = "movix.export.pyav.v0.1"
_EXPORT_EXECUTOR_REVISION = 0
_EXPORT_SUPPORTED_CAPABILITIES = frozenset(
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
class ExportProgramPreflightResult:
    program: ProgramEvaluationSuccess | None
    result: ProgramEvaluationResult | ProgramConsumerPreflightResult

    def __post_init__(self) -> None:
        ready = isinstance(self.result, ProgramPreflightReady)
        if ready and self.program is not self.result.program:
            raise ValueError("Ready Export admission must expose its exact Program")
        if not ready and self.program is not None:
            raise ValueError("Blocked Export admission cannot expose a Program")


def evaluate_export_program_preflight(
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
    timeline_range: TimeRange | None = None,
) -> ExportProgramPreflightResult:
    """Freeze Export admission from Program semantics and fresh media evidence.

    Export declares ``CONSUMED_RANGE_PTS``: admission needs the quick index and
    the persisted Stream facts of every referenced Asset, plus capability, LUT,
    color and output-target evidence, and never waits for (or triggers) a
    whole-file ``FULL_SCAN``. The frames that are actually consumed are proven
    by real presentation time while the single backend renders them.
    """
    correlation = ProgramInputCorrelation(
        session_id,
        project.id,
        project.sequence.id,
        project.timeline.id,
        project_revision,
        create_project_semantic_snapshot(project),
    )
    program = _evaluate_program(project, correlation, timeline_range)
    if not isinstance(program, ProgramEvaluationSuccess):
        return ExportProgramPreflightResult(None, program)
    request = build_program_consumer_preflight_request(
        program,
        project,
        consumer_kind=ConsumerKind.EXPORT,
        request_id=request_id,
        request_revision=request_revision,
        tab_id=tab_id,
        runtime_id=runtime_id,
        runtime_generation=runtime_generation,
        consumer_generation=0,
        source_context_id=source_context_id,
        source_context_revision=source_context_revision,
        batch=batch,
        capability_scope=CapabilityEvidenceScope.OFFLINE,
        executor_id=_EXPORT_EXECUTOR_ID,
        executor_revision=_EXPORT_EXECUTOR_REVISION,
        capability_evidence=_export_capability_evidence(program),
        lut_evidence=build_program_lut_evidence(program, lut_library),
        provisional_media_policy=(
            ProvisionalMediaPolicy.CONSUMED_RANGE_PTS
        ),
    )
    result = evaluate_program_consumer_preflight(request)
    return ExportProgramPreflightResult(
        result.program if isinstance(result, ProgramPreflightReady) else None,
        result,
    )


def _evaluate_program(
    project: Project,
    correlation: ProgramInputCorrelation,
    timeline_range: TimeRange | None,
) -> ProgramEvaluationResult:
    if timeline_range is None:
        return evaluate_full_program(project, correlation=correlation)
    if not isinstance(timeline_range, TimeRange):
        raise TypeError("timeline_range must be a TimeRange or None")
    return evaluate_program_range(
        project,
        correlation=correlation,
        request=ProgramRangeRequest(
            timeline_range.start,
            timeline_range.duration,
        ),
    )


def _export_capability_evidence(
    program: ProgramEvaluationSuccess,
) -> tuple[ProgramCapabilityEvidence, ...]:
    available = _export_backend_available()
    return tuple(
        ProgramCapabilityEvidence(
            requirement,
            CapabilityEvidenceScope.OFFLINE,
            _EXPORT_EXECUTOR_ID,
            _EXPORT_EXECUTOR_REVISION,
            (
                CapabilitySupport.SUPPORTED
                if available
                and requirement.kind in _EXPORT_SUPPORTED_CAPABILITIES
                else CapabilitySupport.UNSUPPORTED
            ),
        )
        for requirement in program.capability_requirements
    )


def _export_backend_available() -> bool:
    """Report whether the real offline execution backend is installed.

    Export encodes/muxes through PyAV and decodes/mixes program audio through
    the shared ``movix._native`` DSP, so a missing either dependency must block
    admission before any job starts.
    """

    return find_spec("av") is not None and native_module_available()


def _export_result_issue_code(result: object) -> str | None:
    """Return the owner-issued first issue code without exposing issue text."""

    issues = getattr(result, "issues", ())
    if not isinstance(issues, tuple) or not issues:
        return None
    code = getattr(issues[0], "code", None)
    value = getattr(code, "value", None)
    return value if isinstance(value, str) and value else None


__all__ = ["ExportProgramPreflightResult", "evaluate_export_program_preflight"]
