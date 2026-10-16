from __future__ import annotations

from fractions import Fraction

from movix.core import FrameRate, Time, TrackKind
from movix.program import (
    ProgramContentKind,
    ProgramEvaluationSuccess,
    ProgramInstantSemantics,
    ProgramTimeState,
    evaluate_program_at,
)

from ._evaluation_support import (
    add_asset,
    add_track,
    insert_audio,
    insert_video,
    make_correlation,
    make_project,
)


def _instant(result: object) -> ProgramInstantSemantics:
    assert isinstance(result, ProgramEvaluationSuccess)
    assert isinstance(result.semantics, ProgramInstantSemantics)
    return result.semantics


def test_instant_matrix_uses_empty_contributions_for_gap_and_terminal_states() -> None:
    project = make_project()
    add_asset(project, asset_id="video", video_id="stream")
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="video",
        stream_id="stream",
        clip_id="clip",
        at=Time.seconds(1),
        duration=Time.seconds(2),
    )
    correlation = make_correlation(project)
    values = tuple(
        _instant(evaluate_program_at(project, correlation=correlation, at=at))
        for at in (Time.zero(), Time.seconds(1), Time.seconds(3), Time.seconds(4))
    )
    assert tuple(value.state for value in values) == (
        ProgramTimeState.GAP,
        ProgramTimeState.CONTENT,
        ProgramTimeState.EOS,
        ProgramTimeState.AFTER_EOS,
    )
    assert values[0].content_kind is ProgramContentKind.GAP
    assert values[0].audio_contributions == ()
    assert values[1].content_kind is ProgramContentKind.VIDEO_ONLY
    assert values[1].audio_contributions == ()
    assert values[2].content_kind is None
    assert values[2].audio_contributions == ()


def test_instant_audio_uses_exact_query_time_and_audio_only_content() -> None:
    project = make_project(edit_rate=FrameRate(24, 1))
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
        source_start=Time(3, 4),
    )
    at = Time.seconds(Fraction(13, 24) + Fraction(1, 100))
    semantics = _instant(
        evaluate_program_at(project, correlation=make_correlation(project), at=at)
    )
    assert semantics.state is ProgramTimeState.CONTENT
    assert semantics.content_kind is ProgramContentKind.AUDIO_ONLY
    assert semantics.video_layers == ()
    assert len(semantics.audio_contributions) == 1
    contribution = semantics.audio_contributions[0]
    assert contribution.program_time == at
    assert contribution.source_time == Time.seconds(Fraction(3, 4)) + at
