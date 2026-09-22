from __future__ import annotations

from movix.core import StreamKind, Time, TrackKind
from movix.program import (
    ProgramCapabilityKind,
    ProgramEvaluationSuccess,
    ProgramResourceFact,
    evaluate_full_program,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    audio_binding,
    insert_audio,
    make_correlation,
    make_project,
)


def test_independent_audio_dependency_has_exact_audio_facts_and_no_link_fields() -> None:
    project = make_project()
    add_asset(
        project,
        asset_id="audio",
        audio_id="stream",
        audio_binding=audio_binding(1, 7),
    )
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

    result = evaluate_full_program(project, correlation=make_correlation(project))
    assert isinstance(result, ProgramEvaluationSuccess)
    assert len(result.source_dependencies) == 1
    dependency = result.source_dependencies[0]
    assert dependency.source.kind is StreamKind.AUDIO
    assert dependency.binding == audio_binding(1, 7)
    assert dependency.required_facts == (
        ProgramResourceFact.MEDIA_BYTES,
        ProgramResourceFact.EXACT_STREAM_BINDING,
        ProgramResourceFact.STABLE_MEDIA_REVISION,
        ProgramResourceFact.AUDIO_PRESENTATION_TIMING,
    )
    assert tuple(
        requirement.kind for requirement in result.capability_requirements
    ) == (
        ProgramCapabilityKind.BLACK_CANVAS_BACKGROUND,
        ProgramCapabilityKind.AUDIO_DECODE_EXACT_STREAM,
    )


def test_zero_audio_contributions_require_canonical_silence_without_decode() -> None:
    project = make_project()
    add_track(project, "v1", TrackKind.MEDIA)
    result = evaluate_full_program(project, correlation=make_correlation(project))
    assert isinstance(result, ProgramEvaluationSuccess)
    assert result.semantics.is_empty is True
    assert result.source_dependencies == ()
