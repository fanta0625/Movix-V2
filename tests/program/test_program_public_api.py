from __future__ import annotations

import movix.program as program
import movix.program.evaluation as evaluation
import movix.program.execution_window as execution_window
import movix.program.models as models


EXPECTED_PROGRAM_PUBLIC_API = (
    "PROGRAM_SEMANTICS_VERSION",
    "evaluate_full_program",
    "evaluate_program_at",
    "evaluate_program_range",
    "compile_program_execution_window",
    "ProgramExecutionWindow",
    "ProgramExecutionWindowVideo",
    "ProgramExecutionWindowVideoSample",
    "ProgramExecutionWindowAudio",
    "ProgramExecutionWindowAudioSegment",
    "ProgramInputCorrelation",
    "FullProgramQuery",
    "ProgramTimeQuery",
    "ProgramRangeRequest",
    "ProgramEvaluationQuery",
    "ProgramEvaluationMode",
    "ProgramEvaluationStatus",
    "ProgramTimeState",
    "ProgramContentKind",
    "ProgramFitMode",
    "ProgramAlignment",
    "ProgramBackground",
    "ProgramCanvasIntent",
    "ProgramHeader",
    "ProgramSourceKey",
    "ProgramVideoSpan",
    "ProgramAudioSpan",
    "ProgramSegment",
    "ProgramInstantVideo",
    "ProgramInstantAudio",
    "ProgramInstantSemantics",
    "ProgramFullSemantics",
    "ProgramRangeSemantics",
    "ProgramSemantics",
    "ProgramResourceFact",
    "ProgramMediaRevisionConstraint",
    "ProgramSourceDependency",
    "ProgramCapabilityKind",
    "ProgramCapabilityRequirement",
    "ProgramInvalidCode",
    "ProgramUnsupportedCode",
    "ProgramUnknownCode",
    "ProgramEvaluationIssue",
    "ProgramEvaluationSuccess",
    "ProgramEvaluationInvalid",
    "ProgramEvaluationUnsupported",
    "ProgramEvaluationUnknown",
    "ProgramEvaluationResult",
)


def test_program_package_root_has_exact_contract_public_api() -> None:
    assert program.__all__ == EXPECTED_PROGRAM_PUBLIC_API
    assert len(program.__all__) == 48
    assert len(set(program.__all__)) == 48
    for name in EXPECTED_PROGRAM_PUBLIC_API:
        assert getattr(program, name) is not None


def test_program_package_root_exports_each_name_from_its_exact_owner() -> None:
    evaluator_names = {
        "evaluate_full_program",
        "evaluate_program_at",
        "evaluate_program_range",
    }
    window_names = {
        "compile_program_execution_window",
        "ProgramExecutionWindow",
        "ProgramExecutionWindowVideo",
        "ProgramExecutionWindowVideoSample",
        "ProgramExecutionWindowAudio",
        "ProgramExecutionWindowAudioSegment",
    }

    for name in EXPECTED_PROGRAM_PUBLIC_API:
        if name in evaluator_names:
            owner = evaluation
        elif name in window_names:
            owner = execution_window
        else:
            owner = models
        assert name in vars(program)
        assert getattr(program, name) is getattr(owner, name)


def test_program_package_root_does_not_publish_helpers_or_test_seams() -> None:
    for name in (
        "_admit_program_evaluation",
        "_build_instant_program_semantics",
        "_collect_source_dependencies",
        "_collect_capability_requirements",
        "_append_unknown_enum",
        "_V0_1_TRACK_KINDS",
        "_V0_1_STREAM_KINDS",
        "_V0_1_VIDEO_FRAME_RATE_MODES",
        "_V0_1_CONFORM_POLICIES",
        "forward_unknown",
        "core_corruption",
        "consumer_projection",
    ):
        assert name not in program.__all__
        assert not hasattr(program, name)
