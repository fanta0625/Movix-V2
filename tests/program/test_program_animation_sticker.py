"""Animation sticker Program layers and the single time mapping."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    AnimationPlayback,
    AnimationResource,
    AnimationStickerObject,
    FrameRate,
    GraphicsFade,
    GraphicsKind,
    GraphicsTrack,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramGraphicsLayer,
    ProgramInputCorrelation,
    evaluate_program_at,
)
from movix.program.models import ProgramInstantSemantics
from tests.core.support import local_media_target

_rate = FrameRate(25)
_source_rate = FrameRate(30)


def _time(frames: int) -> Time:
    return Time.frames(frames, _rate)


def _project(playback: AnimationPlayback | None = None) -> Project:
    project = Project.create(
        name="Stickers",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _rate, ProgramCanvas(640, 360, Fraction(1))
        ),
        project_id="project-sticker",
        sequence_id="sequence-sticker",
        timeline_id="timeline-sticker",
    )
    project.add_animation_resource(
        AnimationResource(
            "animation-1",
            "Confetti",
            local_media_target("media/confetti.json"),
            "a" * 64,
            64,
            64,
            60,
            _source_rate,
        )
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-stickers",
        name="Stickers",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(
            (
                AnimationStickerObject(
                    "sticker-1",
                    TimeRange(_time(0), _time(75)),
                    GraphicsFade(),
                    "animation-1",
                    playback or AnimationPlayback(speed=Fraction(1), loop=True),
                    Fraction(1, 10),
                    Fraction(1, 10),
                    Fraction(1, 4),
                    Fraction(1),
                ),
            )
        ),
    )
    return project


def _instant(project: Project, frames: int) -> ProgramInstantSemantics:
    result = evaluate_program_at(
        project,
        correlation=ProgramInputCorrelation(
            "session",
            project.id,
            project.sequence.id,
            project.timeline.id,
            0,
            create_project_semantic_snapshot(project),
        ),
        at=_time(frames),
    )
    assert isinstance(result, ProgramEvaluationSuccess), result
    assert isinstance(result.semantics, ProgramInstantSemantics)
    return result.semantics


def test_layer_carries_resource_and_core_frame_mapping() -> None:
    project = _project()
    for frames, expected in ((0, 0), (25, 30), (50, 0), (74, 28)):
        layer = _instant(project, frames).graphics_layers[0]
        assert isinstance(layer, ProgramGraphicsLayer)
        assert layer.kind is GraphicsKind.ANIMATION_STICKER
        assert layer.animation_resource.id == "animation-1"
        assert layer.animation_frame_at(_time(frames)) == expected


def test_speed_and_clamp_policy_reach_the_layer() -> None:
    fast = _project(AnimationPlayback(speed=Fraction(2), loop=True))
    assert _instant(fast, 25).graphics_layers[0].animation_frame_at(
        _time(25)
    ) == 0
    assert _instant(fast, 13).graphics_layers[0].animation_frame_at(
        _time(13)
    ) == 31

    hold = _project(AnimationPlayback(speed=Fraction(1), loop=False))
    layer = _instant(hold, 74).graphics_layers[0]
    assert layer.animation_frame_at(_time(74)) == 59


def test_non_sticker_layer_has_no_animation_frame() -> None:
    project = _project()
    layer = _instant(project, 0).graphics_layers[0]
    assert layer.animation_resource is not None
    assert layer.animation_frame_at(Time.seconds(-1)) is None
