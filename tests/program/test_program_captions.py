"""Program caption semantics: exact cue boundaries, main-track visibility."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramContentKind,
    ProgramEvaluationSuccess,
    ProgramTimeQuery,
    ProgramTimeState,
    compile_program_execution_window,
    evaluate_full_program,
    evaluate_program_at,
    evaluate_program_range,
    ProgramRangeRequest,
)
from movix.program.models import ProgramFullSemantics, ProgramRangeSemantics

_rate = FrameRate(25)


def _cue(cue_id: str, start: int, duration: int, text: str) -> CaptionCue:
    return CaptionCue(
        cue_id,
        text,
        TimeRange(Time.frames(start, _rate), Time.frames(duration, _rate)),
    )


def _project(*, main: bool = True) -> Project:
    project = Project.create(
        name="Program captions",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _rate, ProgramCanvas(640, 360, Fraction(1))
        ),
        project_id="project-caption",
        sequence_id="sequence-caption",
        timeline_id="timeline-caption",
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="track-zh",
        name="中文",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("zh-Hans"),
            CaptionStyle.default(font_family="Microsoft YaHei"),
            (
                _cue("cue-1", 0, 25, "边界一"),
                _cue("cue-2", 50, 25, "边界二"),
            ),
        ),
    )
    editor.add_track(
        track_id="track-en",
        name="English",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("en-US"),
            CaptionStyle.default(font_family="Segoe UI"),
            (_cue("cue-en", 0, 50, "English cue"),),
        ),
    )
    if main:
        editor.set_main_caption_track("track-zh")
    return project


def _evaluate(project: Project):
    correlation = type(
        "Correlation",
        (),
        {},
    )
    from movix.program.models import ProgramInputCorrelation

    return evaluate_full_program(
        project,
        correlation=ProgramInputCorrelation(
            "session",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
    )


def _instant(project: Project, at: Time):
    from movix.program.models import ProgramInputCorrelation

    return evaluate_program_at(
        project,
        correlation=ProgramInputCorrelation(
            "session",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
        at=at,
    )


def test_full_semantics_carry_only_the_main_track_lane() -> None:
    result = _evaluate(_project())
    assert isinstance(result, ProgramEvaluationSuccess)
    semantics = result.semantics
    assert isinstance(semantics, ProgramFullSemantics)
    assert tuple(cue.cue_id for cue in semantics.caption_layers) == (
        "cue-1",
        "cue-2",
    )
    assert {cue.language.tag for cue in semantics.caption_layers} == {"zh-Hans"}


def test_instant_boundaries_are_half_open_and_frame_exact() -> None:
    project = _project()
    at_start = _instant(project, Time.zero())
    assert isinstance(at_start, ProgramEvaluationSuccess)
    semantics = at_start.semantics
    assert semantics.caption_layer is not None
    assert semantics.caption_layer.text == "边界一"
    assert semantics.caption_layer.frame_time == Time.zero()
    assert semantics.state is ProgramTimeState.GAP
    assert semantics.content_kind is ProgramContentKind.GAP

    at_end = _instant(project, Time.frames(25, _rate))
    assert isinstance(at_end, ProgramEvaluationSuccess)
    assert at_end.semantics.caption_layer is None

    inside_gap = _instant(project, Time.frames(30, _rate))
    assert isinstance(inside_gap, ProgramEvaluationSuccess)
    assert inside_gap.semantics.caption_layer is None
    assert inside_gap.semantics.state is ProgramTimeState.GAP

    second = _instant(project, Time.frames(50, _rate))
    assert isinstance(second, ProgramEvaluationSuccess)
    assert second.semantics.caption_layer.cue_id == "cue-2"


def test_switching_main_track_changes_program_text_and_language() -> None:
    project = _project()
    project.edit_timeline(project.timeline.id).set_main_caption_track("track-en")
    instant = _instant(project, Time.frames(10, _rate))
    assert isinstance(instant, ProgramEvaluationSuccess)
    assert instant.semantics.caption_layer.text == "English cue"
    assert instant.semantics.caption_layer.language.tag == "en-US"


def test_no_main_selection_means_no_program_caption() -> None:
    instant = _instant(_project(main=False), Time.zero())
    assert isinstance(instant, ProgramEvaluationSuccess)
    assert instant.semantics.caption_layer is None


def test_range_semantics_clip_caption_spans_to_the_request() -> None:
    project = _project()
    from movix.program.models import ProgramInputCorrelation

    result = evaluate_program_range(
        project,
        correlation=ProgramInputCorrelation(
            "session",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
        request=ProgramRangeRequest(
            Time.frames(10, _rate), Time.frames(30, _rate)
        ),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    semantics = result.semantics
    assert isinstance(semantics, ProgramRangeSemantics)
    assert [cue.timeline_range for cue in semantics.caption_layers] == [
        TimeRange(Time.frames(10, _rate), Time.frames(15, _rate))
    ]


def test_execution_window_resolves_caption_at_each_exact_time() -> None:
    result = _evaluate(_project())
    assert isinstance(result, ProgramEvaluationSuccess)
    window = compile_program_execution_window(result)
    caption = window.caption_at(Time.frames(2, _rate))
    assert caption is not None
    assert caption.text == "边界一"
    assert caption.frame_time == Time.frames(2, _rate)
    assert window.caption_at(Time.frames(40, _rate)) is None
