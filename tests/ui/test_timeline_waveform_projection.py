"""Pure projection tests for the Timeline waveform plan and leaf visuals."""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    FrameRate,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.ui.viewmodel import TimelineViewModel
from movix.ui.viewmodel._timeline_render_projection import (
    _TimelineRenderProjection,
    _TimelineViewportPayload,
    _TimelineWaveformSample,
    _TimelineWaveformVisual,
)

from tests.core.support import local_media_target, make_empty_project, insert_av_clip, insert_media_clip


pytestmark = pytest.mark.skipif(
    __import__("importlib").util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _waveform_project():
    project = make_empty_project(
        name="Waveform",
        project_id="waveform-project",
        edit_rate=FrameRate(25, 1),
    )
    project.add_asset(
        asset_id="asset-av",
        name="asset-av",
        semantic_media_target=local_media_target("media/asset-av.mov"),
        streams=(
            VideoStream(
                id="video-a",
                duration=Time.seconds(20),
                frame_rate=FrameRate(25, 1),
            ),
            AudioStream(
                id="audio-a",
                duration=Time.seconds(20),
                sample_rate=48_000,
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    video = editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    audio = editor.add_track(track_id="track-a1", name="A1", kind=TrackKind.MEDIA)
    second_audio = editor.add_track(
        track_id="track-a2", name="A2", kind=TrackKind.MEDIA
    )
    insert_av_clip(editor,
        video_track_id=video.id,
        audio_track_id=audio.id,
        asset_id="asset-av",
        video_stream_id="video-a",
        audio_stream_id="audio-a",
        at=Time.seconds(1),
        asset_source_range=TimeRange(Time.seconds(2), Time.seconds(4)),
        video_clip_id="clip-linked-v",
        audio_clip_id="clip-linked-v",
        link_id="link-1",
    )
    insert_media_clip(editor, editor.project,
        clip_id="clip-audio",
        track_id=second_audio.id,
        asset_id="asset-av",
        stream_id="audio-a",
        at=Time.seconds(7),
        source_range=TimeRange(Time.seconds(3), Time.seconds(5)),
    )
    return project


def _view_model(project) -> TimelineViewModel:
    return TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        pixels_per_second=100,
    )


def _projection(
    project,
    *,
    scale: Fraction = Fraction(1, 1),
    offset_x: Fraction = Fraction(0, 1),
    viewport_width: Fraction = Fraction(800, 1),
) -> _TimelineRenderProjection:
    projection = _TimelineRenderProjection(_view_model(project))
    payload = _TimelineViewportPayload(
        horizontal_scale=scale,
        offset=(offset_x, Fraction(0, 1)),
        logical_viewport_size=(viewport_width, Fraction(360, 1)),
        normalized_dpr=Fraction(1, 1),
        visible_time_range=TimeRange(
            Time.seconds(offset_x / 100),
            Time.seconds((offset_x + viewport_width) / 100),
        ),
    )
    return projection._with_viewport(payload)


def _card_key_for(projection, label: str) -> str:
    return next(
        card.visual_key
        for card in projection.snapshot.cards
        if card.label == label
    )


def test_waveform_pan_reuses_bounded_horizon_and_zoom_rebuilds() -> None:
    from dataclasses import replace

    projection = _projection(
        _waveform_project(), scale=Fraction(4), offset_x=Fraction(150),
        viewport_width=Fraction(400),
    )
    payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(4),
        offset=(Fraction(151), Fraction(0)),
        logical_viewport_size=(Fraction(400), Fraction(360)),
        normalized_dpr=Fraction(1),
        visible_time_range=TimeRange(Time.seconds(1), Time.seconds(2)),
    )
    panned = projection._with_viewport(payload)
    key = next(key for key, plan in projection._waveform_plans.items()
               if plan.linked)
    before = projection._waveform_plans[key].lanes[0].cells
    after = panned._waveform_plans[key].lanes[0].cells
    assert before
    assert len(after) == len(before) <= 1024
    assert all(a is b for a, b in zip(before, after))
    assert (
        panned.snapshot.waveform_visuals
        == projection.snapshot.waveform_visuals
    )
    zoomed = panned._with_viewport(
        replace(payload, horizontal_scale=Fraction(8))
    )
    assert not set(cell.sample_key for cell in before).intersection(
        cell.sample_key for cell in zoomed._waveform_plans[key].lanes[0].cells
    )
    far = panned._with_viewport(
        replace(payload, offset=(Fraction(350), Fraction(0)))
    )
    cells = far._waveform_plans[key].lanes[0].cells
    assert 0 < len(cells) <= 1024
    assert cells != before
    assert all(Time.seconds(2) <= cell.source_start < cell.source_end
               <= Time.seconds(6) for cell in cells)


def test_waveform_plan_covers_linked_card_and_independent_audio_card() -> None:
    projection = _projection(_waveform_project())
    plans = projection._waveform_plans
    assert len(plans) == 2
    linked_key = next(
        key for key, plan in plans.items() if plan.linked
    )
    audio_key = next(
        key for key, plan in plans.items() if not plan.linked
    )
    assert plans[linked_key].audio_clip_id == "clip-linked-v"
    assert plans[linked_key].stream_id == "audio-a"
    assert plans[audio_key].audio_clip_id == "clip-audio"
    assert plans[linked_key].asset_id == "asset-av"
    # Both appearances read the same Asset/Stream, so they can share peaks.
    assert plans[linked_key].stream_id == plans[audio_key].stream_id
    visuals = projection.snapshot.waveform_visuals
    assert tuple(value.card_visual_key for value in visuals) == tuple(sorted(plans))
    assert all(
        sample.state == "pending"
        for value in visuals
        for sample in value.samples
    )


def test_waveform_cells_stay_inside_audio_source_range() -> None:
    projection = _projection(_waveform_project(), scale=Fraction(4, 1))
    plans = projection._waveform_plans
    for plan in plans.values():
        clip_start = Time.seconds(2) if plan.audio_clip_id == "clip-linked-v" else Time.seconds(3)
        clip_end = clip_start + Time.seconds(4 if plan.audio_clip_id == "clip-linked-v" else 5)
        for cell in plan.cells:
            assert clip_start <= cell.source_start < cell.source_end <= clip_end
            assert cell.local_x >= 0
            assert cell.local_width > 0


def test_boundary_cell_width_matches_clamped_source_range() -> None:
    projection = _projection(_waveform_project(), scale=Fraction(4, 1))
    pixels_per_second = 100
    widths: list[Fraction] = []
    for plan in projection._waveform_plans.values():
        for cell in plan.cells:
            expected = (
                cell.source_end - cell.source_start
            ).to_fraction() * pixels_per_second
            # The drawn width must match the clamped source window rather than
            # a full zoom step that reaches outside the Clip source range.
            assert cell.local_width == expected
            widths.append(cell.local_width)
    assert widths
    # A cell clipped by the Clip boundary is honestly narrower than an
    # interior cell's full grid step.
    assert min(widths) < max(widths)


def test_scroll_keeps_same_source_windows_at_same_zoom() -> None:
    project = _waveform_project()
    first = _projection(project, offset_x=Fraction(0, 1))
    second = _projection(project, offset_x=Fraction(120, 1))
    key = next(key for key, plan in first._waveform_plans.items() if plan.linked)
    first_cells = {
        cell.sample_key: cell for cell in first._waveform_plans[key].cells
    }
    second_cells = {
        cell.sample_key: cell for cell in second._waveform_plans[key].cells
    }
    shared = set(first_cells) & set(second_cells)
    assert shared
    for sample_key in shared:
        assert (
            first_cells[sample_key].source_start
            == second_cells[sample_key].source_start
        )
        assert (
            first_cells[sample_key].source_end
            == second_cells[sample_key].source_end
        )


def test_zoom_changes_cell_windows_but_keeps_them_source_anchored() -> None:
    project = _waveform_project()
    dense = _projection(project, scale=Fraction(2, 1))
    sparse = _projection(project, scale=Fraction(1, 2))
    key = next(key for key, plan in dense._waveform_plans.items() if plan.linked)
    dense_cells = dense._waveform_plans[key].cells
    sparse_cells = sparse._waveform_plans[key].cells
    assert len(dense_cells) > len(sparse_cells)
    assert dense_cells[0].local_width < sparse_cells[0].local_width
    assert dense_cells[0].sample_key != sparse_cells[0].sample_key


def _ready_visuals(projection):
    visuals = []
    for plan in projection._waveform_plans.values():
        visuals.append(
            _TimelineWaveformVisual(
                card_visual_key=plan.card_visual_key,
                samples=tuple(
                    _TimelineWaveformSample(
                        state="ready",
                        local_x=cell.local_x,
                        local_width=cell.local_width,
                        minimum=-0.4,
                        maximum=0.6,
                        sample_key=cell.sample_key,
                    )
                    for cell in plan.cells
                ),
            )
        )
    return tuple(visuals)


def test_publish_waveform_accepts_plan_matching_geometry() -> None:
    projection = _projection(_waveform_project())
    visuals = _ready_visuals(projection)
    published = projection._with_waveform_visuals(visuals)
    assert published.snapshot.waveform_visuals == visuals


def test_publish_waveform_rejects_drifted_geometry() -> None:
    projection = _projection(_waveform_project())
    visuals = _ready_visuals(projection)
    drifted = tuple(
        _TimelineWaveformVisual(
            card_visual_key=visual.card_visual_key,
            samples=tuple(
                _TimelineWaveformSample(
                    state=sample.state,
                    local_x=sample.local_x + 1,
                    local_width=sample.local_width,
                    minimum=sample.minimum,
                    maximum=sample.maximum,
                    sample_key=sample.sample_key,
                )
                for sample in visual.samples
            ),
        )
        for visual in visuals
    )
    with pytest.raises(ValueError):
        projection._with_waveform_visuals(drifted)


def test_scroll_carries_over_only_unchanged_source_windows() -> None:
    project = _waveform_project()
    first = _projection(project, offset_x=Fraction(0, 1))
    published = first._with_waveform_visuals(_ready_visuals(first))
    second = published._with_viewport(
        _TimelineViewportPayload(
            horizontal_scale=Fraction(1, 1),
            offset=(Fraction(60, 1), Fraction(0, 1)),
            logical_viewport_size=(Fraction(800, 1), Fraction(360, 1)),
            normalized_dpr=Fraction(1, 1),
            visible_time_range=TimeRange(Time(3, 5), Time(43, 5)),
        )
    )
    previous = {
        sample.sample_key: sample
        for visual in published.snapshot.waveform_visuals
        for sample in visual.samples
    }
    for visual in second.snapshot.waveform_visuals:
        plan = second._waveform_plans[visual.card_visual_key]
        for cell, sample in zip(plan.cells, visual.samples):
            carried = previous.get(cell.sample_key)
            if carried is not None:
                assert sample.state == carried.state
                assert sample.minimum == carried.minimum
            else:
                assert sample.state == "pending"
                assert sample.minimum == 0.0
                assert sample.maximum == 0.0


def test_leaf_rejects_non_ready_peak_values() -> None:
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineWaveformSample,
    )

    with pytest.raises(ValueError):
        _TimelineWaveformSample(
            state="pending",
            local_x=Fraction(0),
            local_width=Fraction(1),
            minimum=-0.5,
            maximum=0.5,
            sample_key="k",
        )
    with pytest.raises(ValueError):
        _TimelineWaveformSample(
            state="ready",
            local_x=Fraction(0),
            local_width=Fraction(1),
            minimum=0.6,
            maximum=0.4,
            sample_key="k",
        )
