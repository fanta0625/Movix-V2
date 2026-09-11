"""Pure-Python projection tests for Sequence point markers."""

from __future__ import annotations

from fractions import Fraction

from movix.core import MarkerColor, SequenceMarker, Time, TimeRange
from movix.ui.viewmodel import TimelineViewModel
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderProjection,
    _TimelineViewportPayload,
)
from tests.core.support import make_empty_project, make_scenario


def _empty_view_model():
    project = make_empty_project(name="P", project_id="project-1")
    return TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        pixels_per_second=100,
    )


def _marker(marker_id: str, seconds: Fraction, color=MarkerColor.DEFAULT):
    return SequenceMarker(
        id=marker_id,
        time=Time(seconds.numerator, seconds.denominator),
        name=marker_id,
        color=color,
    )


def test_markers_project_to_content_x_and_color_tokens() -> None:
    view_model = _empty_view_model()
    projection = _TimelineRenderProjection(
        view_model,
        markers=(
            _marker("m-a", Fraction(1, 1), MarkerColor.RED),
            _marker("m-b", Fraction(3, 1), MarkerColor.BLUE),
        ),
    )
    markers = projection.snapshot.markers
    assert [marker.marker_id for marker in markers] == ["m-a", "m-b"]
    assert markers[0].content_x == Fraction(100, 1)
    assert markers[1].content_x == Fraction(300, 1)
    assert markers[0].time == Time.seconds(1)
    assert markers[0].color_token == "error"
    assert markers[1].color_token == "brand_blue"


def test_navigation_extent_covers_trailing_marker() -> None:
    view_model = _empty_view_model()
    # The empty Sequence has zero content width, so the trailing marker alone
    # must extend the navigation/ruler extent without becoming content EOS.
    projection = _TimelineRenderProjection(
        view_model,
        markers=(_marker("tail", Fraction(4, 1)),),
    )
    assert projection.snapshot.content_width == Fraction(400, 1)
    # Playhead temporal classification is still defined by content EOS.
    assert projection.snapshot.playhead.temporal_token == "at_eos"


def test_markers_survive_playhead_and_viewport_reprojection() -> None:
    view_model = _empty_view_model()
    projection = _TimelineRenderProjection(
        view_model,
        markers=(_marker("m", Fraction(2, 1), MarkerColor.GREEN),),
    )
    with_playhead = projection._with_playhead(Time.seconds(2))
    assert with_playhead.snapshot.markers == projection.snapshot.markers
    payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(1, 1),
        offset=(Fraction(0), Fraction(0)),
        logical_viewport_size=(Fraction(800), Fraction(400)),
        normalized_dpr=Fraction(1),
        visible_time_range=TimeRange(Time.zero(), Time.seconds(5)),
    )
    with_viewport = projection._with_viewport(payload)
    assert with_viewport.snapshot.markers == projection.snapshot.markers


def test_marker_projection_preserves_scenario_content() -> None:
    scenario = make_scenario()
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    projection = _TimelineRenderProjection(
        view_model,
        markers=(_marker("m", Fraction(0, 1)),),
    )
    assert len(projection.snapshot.markers) == 1
    assert projection.snapshot.content_width >= Fraction(
        view_model.content_width
    )
