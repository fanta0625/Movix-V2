"""Program Title / Graphics layers: stacking, gaps, boundary and Fade frames."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    FrameRate,
    GraphicObject,
    GraphicsColor,
    GraphicsFade,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextBlock,
    GraphicsTextStyle,
    GraphicsTrack,
    LowerThirdObject,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TitleObject,
    TrackKind,
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramContentKind,
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    ProgramTimeState,
    evaluate_full_program,
    evaluate_program_at,
)
from movix.program.models import ProgramFullSemantics, ProgramInstantSemantics

_rate = FrameRate(25)


def _time(frames: int) -> Time:
    return Time.frames(frames, _rate)


def _range(start: int, duration: int) -> TimeRange:
    return TimeRange(_time(start), _time(duration))


def _style(family: str = "Segoe UI") -> GraphicsTextStyle:
    return GraphicsTextStyle.default(font_family=family)


def _title(object_id: str, start: int, duration: int, text: str) -> TitleObject:
    return TitleObject(
        object_id,
        _range(start, duration),
        GraphicsFade(),
        GraphicsTextBlock(text, _style()),
    )


def _correlation(project: Project) -> ProgramInputCorrelation:
    return ProgramInputCorrelation(
        "session",
        project.id,
        project.sequence.id,
        project.timeline.id,
        0,
        create_project_semantic_snapshot(project),
    )


def _base_project() -> Project:
    project = Project.create(
        name="Program graphics",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _rate, ProgramCanvas(640, 360, Fraction(1))
        ),
        project_id="project-program-graphics",
        sequence_id="sequence-program-graphics",
        timeline_id="timeline-program-graphics",
    )
    return project


def _stacked_project() -> Project:
    project = _base_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="track-lower",
        name="Lower",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((_title("lower-title", 0, 50, "底部"),)),
    )
    editor.add_track(
        track_id="track-upper",
        name="Upper",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(
            (
                LowerThirdObject(
                    "upper-lower-third",
                    _range(10, 30),
                    GraphicsFade(_time(5), _time(5)),
                    GraphicsTextBlock("张三", _style()),
                    GraphicsTextBlock("导演", _style()),
                ),
                GraphicObject(
                    "upper-graphic",
                    _range(60, 20),
                    GraphicsFade(),
                    GraphicsShapeStyle.solid(GraphicsColor(0, 0, 0, 255)),
                ),
            )
        ),
    )
    return project


def _instant(project: Project, frames: int) -> ProgramInstantSemantics:
    result = evaluate_program_at(
        project,
        correlation=_correlation(project),
        at=_time(frames),
    )
    assert isinstance(result, ProgramEvaluationSuccess), result
    assert isinstance(result.semantics, ProgramInstantSemantics)
    return result.semantics


def test_track_order_is_the_program_stacking_order() -> None:
    semantics = _instant(_stacked_project(), 20)
    assert tuple(layer.object_id for layer in semantics.graphics_layers) == (
        "lower-title",
        "upper-lower-third",
    )
    assert tuple(layer.track_index for layer in semantics.graphics_layers) == (
        0,
        1,
    )


def test_object_boundaries_are_exact_program_frames() -> None:
    project = _stacked_project()
    assert _instant(project, 0).graphics_layers[0].object_id == "lower-title"
    assert _instant(project, 9).graphics_layers[0].object_id == "lower-title"
    inside = _instant(project, 10)
    assert tuple(layer.object_id for layer in inside.graphics_layers) == (
        "lower-title",
        "upper-lower-third",
    )
    assert _instant(project, 40).graphics_layers[0].object_id == "lower-title"
    assert tuple(layer.object_id for layer in _instant(project, 40).graphics_layers) == (
        "lower-title",
    )


def test_gap_frames_still_carry_graphics() -> None:
    project = _base_project()
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-only",
        name="Titles",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((_title("only-title", 0, 25, "只有图文"),)),
    )
    semantics = _instant(project, 5)
    assert semantics.state is ProgramTimeState.GAP
    assert semantics.content_kind is ProgramContentKind.GAP
    assert tuple(layer.object_id for layer in semantics.graphics_layers) == (
        "only-title",
    )


def test_eos_and_after_eos_carry_no_graphics() -> None:
    project = _base_project()
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-only",
        name="Titles",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((_title("only-title", 0, 25, "只有图文"),)),
    )
    assert _instant(project, 25).state is ProgramTimeState.EOS
    assert _instant(project, 25).graphics_layers == ()
    assert _instant(project, 30).state is ProgramTimeState.AFTER_EOS
    assert _instant(project, 30).graphics_layers == ()


def test_fade_alpha_is_resolved_per_frame_by_the_core_policy() -> None:
    project = _stacked_project()
    for frames, expected in ((10, Fraction(0)), (13, Fraction(3, 5)), (20, Fraction(1)), (37, Fraction(3, 5))):
        layer = _instant(project, frames).graphics_layers[1]
        assert layer.alpha_at(_time(frames)) == expected, frames


def test_full_semantics_carry_graphics_layers_and_captions_together() -> None:
    project = _stacked_project()
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-caption",
        name="Captions",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("zh-Hans"),
            CaptionStyle.default(font_family="Microsoft YaHei"),
            (
                CaptionCue(
                    "cue-1",
                    "字幕",
                    _range(0, 25),
                ),
            ),
        ),
    )
    project.edit_timeline(project.timeline.id).set_main_caption_track(
        "track-caption"
    )
    result = evaluate_full_program(project, correlation=_correlation(project))
    assert isinstance(result, ProgramEvaluationSuccess), result
    semantics = result.semantics
    assert isinstance(semantics, ProgramFullSemantics)
    assert tuple(layer.object_id for layer in semantics.graphics_layers) == (
        "lower-title",
        "upper-lower-third",
        "upper-graphic",
    )
    assert tuple(layer.cue_id for layer in semantics.caption_layers) == ("cue-1",)


def test_instant_caption_and_graphics_coexist() -> None:
    project = _stacked_project()
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-caption",
        name="Captions",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("en-US"),
            CaptionStyle.default(font_family="Segoe UI"),
            (CaptionCue("cue-1", "English", _range(0, 25)),),
        ),
    )
    project.edit_timeline(project.timeline.id).set_main_caption_track(
        "track-caption"
    )
    semantics = _instant(project, 15)
    assert semantics.caption_layer is not None
    assert semantics.caption_layer.cue_id == "cue-1"
    assert tuple(layer.object_id for layer in semantics.graphics_layers) == (
        "lower-title",
        "upper-lower-third",
    )


def test_graphics_track_does_not_become_a_media_layer() -> None:
    semantics = _instant(_stacked_project(), 20)
    assert semantics.video_layers == ()
    assert semantics.audio_contributions == ()


def test_reveal_elapsed_is_resolved_from_the_object_start_per_frame() -> None:
    from movix.core import (
        GraphicsTextAnimation,
        GraphicsTextAnimationPreset,
    )

    project = _base_project()
    animation = GraphicsTextAnimation(
        GraphicsTextAnimationPreset.FADE, _time(10)
    )
    animated = TitleObject(
        "animated-title",
        _range(5, 25),
        GraphicsFade(),
        GraphicsTextBlock("逐字", _style()),
        None,
        animation,
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-animated",
        name="Titles",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((animated,)),
    )
    layer = _instant(project, 5).graphics_layers[0]
    assert layer.reveal_elapsed_at(_time(5)) == Time.zero()
    assert layer.reveal_elapsed_at(_time(8)) == _time(3)
    assert layer.reveal_elapsed_at(_time(20)) == _time(15)
    assert layer.reveal_elapsed_at(_time(4)) == Time.zero()

    static = _instant(_stacked_project(), 20).graphics_layers[0]
    assert static.reveal_elapsed_at(_time(20)) is None
