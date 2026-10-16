from movix.app import PreviewCoordinator
from movix.core import Time, TimeRange
from movix.core._project_snapshot import (
    create_project_semantic_snapshot,
)
from movix.program import (
    ProgramEvaluationSuccess,
    ProgramInputCorrelation,
    evaluate_full_program,
)
from movix.ui import PreviewStatus

from tests.core.support import make_composite_scenario


def _scenario_with_video(*, duration: Time = Time.seconds(2)):
    scenario = make_composite_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-video",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), duration),
    )
    return scenario


def _program(scenario):
    result = evaluate_full_program(
        scenario.project,
        correlation=ProgramInputCorrelation(
            "preview-coordinator-test",
            scenario.project.id,
            scenario.project.sequence.id,
            scenario.timeline.id,
            0,
            create_project_semantic_snapshot(scenario.project),
        ),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def _coordinator(scenario) -> PreviewCoordinator:
    program = _program(scenario)
    return PreviewCoordinator(
        program=program,
        source_revisions={
            dependency.source.asset_id: 1
            for dependency in program.source_dependencies
        },
    )


def test_content_and_outside_use_native_project_rate() -> None:
    scenario = _scenario_with_video()
    coordinator = _coordinator(scenario)

    content = coordinator.state
    outside = coordinator.seek(Time.seconds(3))

    assert coordinator.edit_rate == scenario.project.sequence.program_settings.edit_rate
    assert content.status is PreviewStatus.LOADING
    assert content.request is not None
    assert outside.status is PreviewStatus.OUTSIDE


def test_play_pause_seek_and_advance_use_exact_program_edit_rate() -> None:
    scenario = _scenario_with_video()
    coordinator = _coordinator(scenario)
    rate = scenario.project.sequence.program_settings.edit_rate

    sought = coordinator.seek(Time(3, 100))
    coordinator.play()
    advanced = coordinator.advance()
    paused = coordinator.pause()

    assert sought.playhead == Time.frames(1, rate)
    assert advanced.playhead == Time.frames(2, rate)
    assert not paused.is_playing


def test_close_invalidates_preview_without_mutating_project() -> None:
    scenario = _scenario_with_video()
    coordinator = _coordinator(scenario)
    before = create_project_semantic_snapshot(scenario.project)
    generation = coordinator.state.generation

    closed = coordinator.close()

    assert closed.generation > generation
    assert not closed.is_playing
    assert create_project_semantic_snapshot(scenario.project) == before



def test_request_carries_program_canvas_and_admitted_source_pixel_aspect() -> None:
    from fractions import Fraction

    from tests.core.support import make_av_clip_scenario

    scenario = make_av_clip_scenario(video_bound=True)
    program = _program(scenario)
    coordinator = PreviewCoordinator(
        program=program,
        source_revisions={
            dependency.source.asset_id: 1
            for dependency in program.source_dependencies
        },
        source_pixel_aspect_ratios={
            (dependency.source.asset_id, dependency.binding.container_stream_index): (
                Fraction(4, 3)
            )
            for dependency in program.source_dependencies
            if dependency.binding is not None
            and dependency.source.kind.value == "video"
        },
    )
    request = coordinator.state.request
    assert request is not None
    assert request.canvas == scenario.project.sequence.program_settings.canvas
    assert request.top_layer.source_pixel_aspect_ratio == Fraction(4, 3)
