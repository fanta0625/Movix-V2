from __future__ import annotations

from movix.core import Time, TrackKind
from movix.program import (
    ProgramContentKind,
    ProgramEvaluationInvalid,
    ProgramEvaluationSuccess,
    ProgramRangeRequest,
    ProgramTimeState,
    evaluate_full_program,
    evaluate_program_at,
    evaluate_program_range,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    insert_audio,
    make_correlation,
    make_project,
)


def test_public_evaluators_return_exact_audio_only_semantics_for_all_scopes() -> None:
    project = make_project()
    add_asset(project, asset_id="audio", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="stream",
        clip_id="clip",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    correlation = make_correlation(project)

    full = evaluate_full_program(project, correlation=correlation)
    instant = evaluate_program_at(project, correlation=correlation, at=Time(1, 2))
    ranged = evaluate_program_range(
        project,
        correlation=correlation,
        request=ProgramRangeRequest(Time(1, 2), Time(1, 2)),
    )
    assert isinstance(full, ProgramEvaluationSuccess)
    assert isinstance(instant, ProgramEvaluationSuccess)
    assert isinstance(ranged, ProgramEvaluationSuccess)
    assert full.semantics.segments[0].content_kind is ProgramContentKind.AUDIO_ONLY
    assert instant.semantics.content_kind is ProgramContentKind.AUDIO_ONLY
    assert ranged.semantics.segments[0].content_kind is ProgramContentKind.AUDIO_ONLY


def test_public_time_evaluator_keeps_gap_and_eos_distinct_from_audio_only() -> None:
    project = make_project()
    add_asset(project, asset_id="audio", audio_id="stream")
    add_track(project, "a1", TrackKind.MEDIA)
    insert_audio(
        project,
        track_id="a1",
        asset_id="audio",
        stream_id="stream",
        clip_id="clip",
        at=Time.seconds(1),
        duration=Time.seconds(1),
    )
    correlation = make_correlation(project)
    gap = evaluate_program_at(project, correlation=correlation, at=Time(1, 2))
    eos = evaluate_program_at(project, correlation=correlation, at=Time.seconds(2))
    content = evaluate_program_at(project, correlation=correlation, at=Time(3, 2))
    assert isinstance(gap, ProgramEvaluationSuccess)
    assert isinstance(eos, ProgramEvaluationSuccess)
    assert isinstance(content, ProgramEvaluationSuccess)
    assert gap.semantics.state is ProgramTimeState.GAP
    assert eos.semantics.state is ProgramTimeState.EOS
    assert content.semantics.content_kind is ProgramContentKind.AUDIO_ONLY


def test_public_evaluator_rejects_empty_range_before_program_selection() -> None:
    project = make_project()
    result = evaluate_program_range(
        project,
        correlation=make_correlation(project),
        request=ProgramRangeRequest(Time.zero(), Time.zero()),
    )
    assert isinstance(result, ProgramEvaluationInvalid)
