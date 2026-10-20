"""Program canvas (caption-only) Preview demands from the execution window.

``_ProgramPreviewProjection.resolve_video_request`` must keep a real Program gap
a gap, and must turn an in-range frame that has no video contribution but a
visible main-Caption-Track cue into a layer-less ``PreviewRequest``. Such a
demand is the Program canvas frame: the shared compositor supplies the canonical
black canvas and the shared caption stage paints the cue, with no video source,
no media admission and no decoder involvement.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.app._program_preview import _ProgramPreviewProjection
from movix.core import (
    CaptionCue,
    CaptionLanguage,
    CaptionStyle,
    CaptionTrack,
    Time,
    TimeRange,
    TrackKind,
)
from movix.program import (
    ProgramEvaluationSuccess,
    compile_program_execution_window,
    evaluate_full_program,
)
from movix.ui import PreviewCaptionRequest, PreviewRequest
from tests.program._evaluation_support import (
    add_asset,
    add_track,
    insert_video,
    make_correlation,
    make_project,
    video_binding,
)

_BINDING = video_binding(0, 0)
_FAMILY = "Inter"


def _program(project) -> ProgramEvaluationSuccess:
    result = evaluate_full_program(
        project,
        correlation=make_correlation(project),
    )
    assert isinstance(result, ProgramEvaluationSuccess)
    return result


def _projection(project) -> _ProgramPreviewProjection:
    program = _program(project)
    window = compile_program_execution_window(
        program,
        source_revisions={"a": 1},
    )
    return _ProgramPreviewProjection(program, window)


def _add_caption_track(project, cues: tuple[CaptionCue, ...]) -> None:
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="c1",
        name="C1",
        kind=TrackKind.CAPTION,
        caption=CaptionTrack(
            CaptionLanguage("en-US"),
            CaptionStyle.default(font_family=_FAMILY),
            cues,
        ),
    )
    editor.set_main_caption_track("c1")


def _gap_project(*, with_caption: bool):
    """Video on [0, 1s), a real Program gap on [1s, 2s), video again after."""

    project = make_project()
    add_asset(project, asset_id="a", video_id="v-a", video_binding=_BINDING)
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-a",
        at=Time.zero(),
        duration=Time.seconds(1),
    )
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-b",
        at=Time.seconds(2),
        duration=Time.seconds(1),
    )
    if with_caption:
        _add_caption_track(
            project,
            (
                CaptionCue(
                    "cue-gap",
                    "GAP CAPTION",
                    TimeRange(Time.seconds(1), Time.seconds(1)),
                ),
            ),
        )
    return project


def test_gap_frame_with_a_visible_cue_resolves_a_layerless_demand() -> None:
    projection = _projection(_gap_project(with_caption=True))

    request = projection.resolve_video_request(Time.seconds(1), generation=7)

    assert isinstance(request, PreviewRequest)
    assert request.generation == 7
    assert request.has_video_layers is False
    assert request.layers == ()
    assert request.caption is not None
    assert isinstance(request.caption, PreviewCaptionRequest)
    assert request.caption.cue_id == "cue-gap"
    assert request.caption.text == "GAP CAPTION"
    assert request.timeline_time == Time.frames(25, projection.edit_rate)
    assert request.presentation_id == projection.timeline_id
    assert request.clip_id == projection.timeline_id
    assert request.canvas == projection.window.canvas_intent.canvas


def test_gap_frame_without_a_cue_stays_a_gap() -> None:
    projection = _projection(_gap_project(with_caption=False))

    assert (
        projection.resolve_video_request(Time.seconds(1), generation=3) is None
    )


def test_cue_outside_its_range_does_not_make_a_program_canvas_frame() -> None:
    projection = _projection(_gap_project(with_caption=True))

    # The gap cue covers only [1s, 2s); 2.5s has video again and 0.5s predates
    # the cue, so neither becomes a caption-only demand.
    after = projection.resolve_video_request(
        Time.frames(62, projection.edit_rate), generation=4
    )
    before = projection.resolve_video_request(
        Time.frames(12, projection.edit_rate), generation=5
    )
    assert after is not None and after.has_video_layers is True
    assert before is not None and before.has_video_layers is True


def test_video_frame_keeps_its_layers_and_carries_the_cue() -> None:
    project = make_project()
    add_asset(project, asset_id="a", video_id="v-a", video_binding=_BINDING)
    add_track(project, "v1", TrackKind.MEDIA)
    insert_video(
        project,
        track_id="v1",
        asset_id="a",
        stream_id="v-a",
        clip_id="clip-a",
        at=Time.zero(),
        duration=Time.seconds(2),
    )
    _add_caption_track(
        project,
        (
            CaptionCue(
                "cue-over-video",
                "OVER VIDEO",
                TimeRange(Time.zero(), Time.seconds(2)),
            ),
        ),
    )
    projection = _projection(project)

    request = projection.resolve_video_request(Time.zero(), generation=9)

    assert request is not None
    assert request.has_video_layers is True
    assert len(request.layers) == 1
    assert request.caption is not None
    assert request.caption.cue_id == "cue-over-video"
    assert request.presentation_id == "clip-a"


def test_caption_only_demand_time_floors_to_the_edit_rate_grid() -> None:
    projection = _projection(_gap_project(with_caption=True))

    request = projection.resolve_video_request(
        Time.seconds(Fraction(31, 25)),
        generation=1,
    )

    assert request is not None
    assert request.timeline_time == Time.frames(31, projection.edit_rate)
    assert request.caption is not None
    assert request.caption.frame_time == Time.frames(31, projection.edit_rate)


def test_frame_demand_requires_layers_or_a_caption() -> None:
    caption = PreviewCaptionRequest(
        track_id="c1",
        cue_id="cue-1",
        language=CaptionLanguage("en-US"),
        text="TEXT",
        style=CaptionStyle.default(font_family=_FAMILY),
        timeline_range=TimeRange(Time.zero(), Time.seconds(1)),
        frame_time=Time.zero(),
    )
    from movix.core import ProgramCanvas

    canvas = ProgramCanvas(1_920, 1_080, Fraction(1, 1))
    with pytest.raises(ValueError):
        PreviewRequest(
            generation=0,
            timeline_id="timeline-1",
            timeline_time=Time.zero(),
            canvas=canvas,
            layers=(),
        )
    request = PreviewRequest(
        generation=0,
        timeline_id="timeline-1",
        timeline_time=Time.zero(),
        canvas=canvas,
        layers=(),
        caption=caption,
    )
    assert request.has_video_layers is False
    assert request.presentation_id == "timeline-1"
    with pytest.raises(IndexError):
        request.top_layer
