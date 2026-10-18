"""Program semantics for the ordered Clip effect stack."""

from __future__ import annotations

from fractions import Fraction

from movix.core import (
    BlurEffectParams,
    ClipEffect,
    ClipEffectKind,
    CropEffectParams,
    EffectMask,
    SharpenEffectParams,
    Time,
    TrackKind,
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramCapabilityKind,
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from movix.program.execution_window import compile_program_execution_window
from tests.program._evaluation_support import (
    add_asset,
    insert_video,
    make_project,
)


def _project(effects: tuple[ClipEffect, ...]):
    project = make_project()
    add_asset(project, asset_id="asset-v", video_id="stream-v")
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-v1", name="V1", kind=TrackKind.MEDIA,
    )
    insert_video(
        project,
        track_id="track-v1",
        asset_id="asset-v",
        stream_id="stream-v",
        clip_id="clip-v",
        at=Time.zero(),
        duration=Time.seconds(2),
        effects=effects,
    )
    return project


def _evaluate(project) -> ProgramEvaluationSuccess:
    correlation = ProgramInputCorrelation(
        "session",
        project.id,
        project.sequence.id,
        project.timeline.id,
        0,
        create_project_semantic_snapshot(project),
    )
    result = evaluate_full_program(project, correlation=correlation)
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def test_layer_carries_enabled_effects_in_order() -> None:
    blur = ClipEffect("blur", ClipEffectKind.BLUR, BlurEffectParams(Fraction(4)))
    crop = ClipEffect(
        "crop", ClipEffectKind.CROP, CropEffectParams(left=Fraction(1, 4))
    )
    program = _evaluate(_project((blur, crop)))
    segment = program.semantics.segments[0]
    layer = segment.video_layers[0]
    assert layer.effects == (blur, crop)
    requirements = {
        requirement.kind for requirement in program.capability_requirements
    }
    assert ProgramCapabilityKind.VIDEO_EFFECT_STACK in requirements


def test_disabled_effect_is_preserved_but_not_programmed() -> None:
    enabled = ClipEffect(
        "enabled", ClipEffectKind.BLUR, BlurEffectParams(Fraction(4))
    )
    disabled = ClipEffect(
        "disabled",
        ClipEffectKind.SHARPEN,
        SharpenEffectParams(Fraction(1)),
        enabled=False,
    )
    project = _project((enabled, disabled))
    clip = project.timeline.get_clip("clip-v")
    assert [effect.id for effect in clip.effects] == ["enabled", "disabled"]
    program = _evaluate(project)
    layer = program.semantics.segments[0].video_layers[0]
    assert layer.effects == (enabled,)


def test_execution_window_carries_the_same_effects() -> None:
    blur = ClipEffect(
        "blur",
        ClipEffectKind.BLUR,
        BlurEffectParams(Fraction(3)),
        mask=EffectMask(),
    )
    program = _evaluate(_project((blur,)))
    window = compile_program_execution_window(program)
    video = window.video[0]
    assert video.effects == (blur,)
    sample = window.video_samples_at(Time.zero())[0]
    assert sample.video.effects == (blur,)


def test_effect_free_program_has_no_effect_capability() -> None:
    program = _evaluate(_project(()))
    assert program.semantics.segments[0].video_layers[0].effects == ()
    assert all(
        requirement.kind is not ProgramCapabilityKind.VIDEO_EFFECT_STACK
        for requirement in program.capability_requirements
    )
