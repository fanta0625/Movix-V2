"""Composite Clip multi-audio waveform layout at the real Qt Quick leaf.

One composite Clip is always one card. A card that owns a Video Element keeps
the upper ~65% for the filmstrip and the fixed lower band for every Audio
Element; an audio-only card uses the whole card. Every Audio Element is an
independent, stable lane (Clip.elements order) and never a separate card or
hit target. When the region cannot give every lane a visible minimum height
the leaf draws the compressed lanes plus the audio count.
"""

from __future__ import annotations

from fractions import Fraction

import pytest

from movix.core import (
    AudioStream,
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core._clip import AudioElement, Clip, ClipCompositing, VideoElement
from movix.core import Project
from movix.ui.viewmodel import TimelineViewModel

from tests.core.support import local_media_target


pytestmark = pytest.mark.skipif(
    __import__("importlib").util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

_EDIT_RATE = FrameRate(25)


def _project() -> Project:
    project = Project.create(
        name="Composite Waveform",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE, ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-1",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    project.add_asset(
        asset_id="asset-1",
        name="Camera",
        semantic_media_target=local_media_target("media/camera.mov"),
        streams=(
            VideoStream("stream-v", Time.seconds(20), frame_rate=_EDIT_RATE),
            AudioStream("stream-a1", Time.seconds(20), sample_rate=48_000),
            AudioStream("stream-a2", Time.seconds(20), sample_rate=48_000),
        ),
        confirmed_stream_ids=("stream-v", "stream-a1", "stream-a2"),
    )
    editor = project.edit_timeline("timeline-1")
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.add_track(track_id="track-m2", name="M2", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")
    editor.insert_clip(
        "track-m1",
        Clip(
            id="clip-av",
            name="A/V Shot",
            timeline_range=TimeRange(Time.zero(), Time.seconds(2)),
            elements=(
                VideoElement(
                    "el-video",
                    "asset-1",
                    "stream-v",
                    TimeRange(Time.zero(), Time.seconds(2)),
                    TimeRange(Time.zero(), Time.seconds(2)),
                ),
                AudioElement(
                    "el-audio-1",
                    "asset-1",
                    "stream-a1",
                    TimeRange(Time.zero(), Time.seconds(2)),
                    TimeRange(Time.zero(), Time.seconds(2)),
                ),
                AudioElement(
                    "el-audio-2",
                    "asset-1",
                    "stream-a2",
                    TimeRange(Time.zero(), Time.seconds(2)),
                    TimeRange(Time.zero(), Time.seconds(2)),
                ),
            ),
            primary_element_id="el-video",
            compositing=ClipCompositing(),
        ),
    )
    editor.insert_clip(
        "track-m2",
        Clip(
            id="clip-audio-only",
            name="VO",
            timeline_range=TimeRange(Time.seconds(3), Time.seconds(1)),
            elements=(
                AudioElement(
                    "el-vo-1",
                    "asset-1",
                    "stream-a1",
                    TimeRange(Time.zero(), Time.seconds(1)),
                    TimeRange(Time.zero(), Time.seconds(1)),
                ),
                AudioElement(
                    "el-vo-2",
                    "asset-1",
                    "stream-a2",
                    TimeRange(Time.zero(), Time.seconds(1)),
                    TimeRange(Time.zero(), Time.seconds(1)),
                ),
            ),
            primary_element_id="el-vo-1",
        ),
    )
    return project


def _view_model(project: Project, *, track_height: int) -> TimelineViewModel:
    return TimelineViewModel.from_timeline(
        project.timeline,
        edit_rate=project.sequence.program_settings.edit_rate,
        pixels_per_second=100,
        track_height=track_height,
        main_media_track_id=project.sequence.main_media_track_id,
    )


def _publish(owner, adapter, project: Project, *, track_height: int = 64):
    from movix.core import Time, TimeRange
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
    )

    envelope = owner.publish_view_model(
        _view_model(project, track_height=track_height),
        tab_id="tab-composite",
        session_id="session-composite",
        runtime_id="runtime-composite",
        runtime_generation=1,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=0,
        selection_correlation="selection-composite",
        selected_clip_ids=(),
        primary_clip_id=None,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None, "view model publication failed"
    envelope = owner.publish_viewport(
        _TimelineViewportPayload(
            horizontal_scale=Fraction(1, 1),
            offset=(Fraction(0, 1), Fraction(0, 1)),
            logical_viewport_size=(Fraction(900, 1), Fraction(360, 1)),
            normalized_dpr=Fraction(1, 1),
            visible_time_range=TimeRange(Time.zero(), Time.seconds(5)),
        ),
        tab_id="tab-composite",
        session_id="session-composite",
        runtime_id="runtime-composite",
        runtime_generation=1,
        current_tab_id="tab-composite",
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None, "viewport publication failed"
    assert adapter._set_render_envelope(envelope)
    return envelope


def _synthetic_visuals(projection, *, minimum: float, maximum: float):
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineWaveformSample,
        _TimelineWaveformVisual,
    )

    visuals = []
    for card_key, plan in sorted(projection._waveform_plans.items()):
        samples = []
        for lane in plan.lanes:
            for cell in lane.cells:
                samples.append(
                    _TimelineWaveformSample(
                        state="ready",
                        local_x=cell.local_x,
                        local_width=cell.local_width,
                        minimum=minimum,
                        maximum=maximum,
                        sample_key=cell.sample_key,
                        lane_index=lane.lane_index,
                        lane_count=plan.lane_count,
                    )
                )
        visuals.append(
            _TimelineWaveformVisual(
                card_visual_key=card_key,
                samples=tuple(samples),
                layout=plan.layout,
                mode=plan.mode,
                lane_count=plan.lane_count,
            )
        )
    return tuple(visuals)


def _card_item(root, visual_key: str):
    from PySide6.QtQuick import QQuickItem

    layer = root.findChild(QQuickItem, "timelineLayer")
    assert layer is not None
    return next(
        (
            child
            for child in layer.childItems()
            if child.objectName() == "timelineCard-" + visual_key
        ),
        None,
    )


def _find_item_by_name(parent_item, name):
    if parent_item.objectName() == name:
        return parent_item
    for child in parent_item.childItems():
        found = _find_item_by_name(child, name)
        if found is not None:
            return found
    return None


def _items_named(parent_item, name):
    found = []
    if parent_item.objectName() == name:
        found.append(parent_item)
    for child in parent_item.childItems():
        found.extend(_items_named(child, name))
    return found


def _rendered(project: Project, *, track_height: int = 64):
    from PySide6.QtWidgets import QApplication

    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )

    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-composite",
        session_id="session-composite",
        runtime_id="runtime-composite",
        runtime_generation=1,
    )
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(900, 360)
    adapter.show()
    _publish(owner, adapter, project, track_height=track_height)
    application = QApplication.instance()
    assert application is not None
    application.processEvents()
    return owner, adapter


def _pump(application, adapter, *, frames: int = 40) -> None:
    for _ in range(frames):
        application.processEvents()
        adapter._quick_view.grabWindow()


def _card_key(projection, clip_id: str) -> str:
    return next(
        card.visual_key
        for card in projection.snapshot.cards
        if projection._resolve_clip_id(card.visual_key) == clip_id
    )


def test_video_card_draws_one_band_lane_per_audio_element(
    qt_application: object,
) -> None:
    project = _project()
    owner, adapter = _rendered(project)
    try:
        projection = owner.projection
        assert projection is not None
        key = _card_key(projection, "clip-av")
        plan = projection._waveform_plans[key]
        assert plan.layout == "band"
        assert plan.lane_count == 2
        assert [lane.element_id for lane in plan.lanes] == [
            "el-audio-1",
            "el-audio-2",
        ]

        published = owner.publish_waveform(
            _synthetic_visuals(projection, minimum=-0.8, maximum=0.8),
            expected_renderer_epoch=owner.renderer_epoch,
            expected_render_generation=owner.render_generation,
        )
        assert published is not None
        assert adapter._set_render_envelope(published)
        _pump(qt_application, adapter)

        root = adapter._quick_view.rootObject()
        assert root is not None
        card_item = _card_item(root, key)
        assert card_item is not None

        layer = _find_item_by_name(card_item, "timelineWaveformLayer")
        assert layer is not None
        assert int(layer.property("laneCount")) == 2
        assert bool(layer.property("fullLayout")) is False
        # clip-av sits on the main Media Track, so the lane is 80px tall and
        # the filmstrip keeps the upper 65% (52px), leaving a 28px wave band.
        assert float(layer.property("waveRegionHeight")) == pytest.approx(28.0)
        assert float(layer.property("waveRegionY")) == pytest.approx(52.0)

        # The filmstrip keeps only the upper 65% of the card.
        assert float(card_item.property("filmstripRegionHeight")) == pytest.approx(
            52.0
        )

        # Every Element is a distinct lane; there is still exactly one card.
        delegates = _items_named(layer, "timelineWaveformSample")
        assert delegates, "no waveform sample delegates were created"
        lane_indices = {
            child.property("sampleLaneIndex") for child in delegates
        }
        assert lane_indices == {0, 1}
    finally:
        adapter._close_renderer()


def test_audio_only_card_uses_the_whole_card_for_all_lanes(
    qt_application: object,
) -> None:
    project = _project()
    owner, adapter = _rendered(project)
    try:
        projection = owner.projection
        assert projection is not None
        key = _card_key(projection, "clip-audio-only")
        plan = projection._waveform_plans[key]
        assert plan.layout == "full"
        assert plan.lane_count == 2

        published = owner.publish_waveform(
            _synthetic_visuals(projection, minimum=-0.5, maximum=0.5),
            expected_renderer_epoch=owner.renderer_epoch,
            expected_render_generation=owner.render_generation,
        )
        assert published is not None
        assert adapter._set_render_envelope(published)
        _pump(qt_application, adapter)

        root = adapter._quick_view.rootObject()
        card_item = _card_item(root, key)
        assert card_item is not None
        layer = _find_item_by_name(card_item, "timelineWaveformLayer")
        assert layer is not None
        assert int(layer.property("laneCount")) == 2
        assert bool(layer.property("fullLayout")) is True
        # An audio-only secondary Media Track is 56px tall and uses the whole
        # card for every lane.
        assert float(layer.property("waveRegionHeight")) == pytest.approx(56.0)
        assert float(layer.property("waveRegionY")) == pytest.approx(0.0)
        # Audio-only cards keep the full height for the filmstrip region too.
        assert float(card_item.property("filmstripRegionHeight")) == pytest.approx(
            56.0
        )
    finally:
        adapter._close_renderer()


def test_compact_waveform_shows_the_audio_lane_count(
    qt_application: object,
) -> None:
    project = _project()
    owner, adapter = _rendered(project, track_height=16)
    try:
        projection = owner.projection
        assert projection is not None
        key = _card_key(projection, "clip-av")
        plan = projection._waveform_plans[key]
        assert plan.mode == "compact"

        published = owner.publish_waveform(
            _synthetic_visuals(projection, minimum=-0.5, maximum=0.5),
            expected_renderer_epoch=owner.renderer_epoch,
            expected_render_generation=owner.render_generation,
        )
        assert published is not None
        assert adapter._set_render_envelope(published)
        _pump(qt_application, adapter)

        root = adapter._quick_view.rootObject()
        card_item = _card_item(root, key)
        assert card_item is not None
        layer = _find_item_by_name(card_item, "timelineWaveformLayer")
        assert layer is not None
        assert bool(layer.property("compactMode")) is True
        count_label = _find_item_by_name(card_item, "timelineWaveformLaneCount")
        assert count_label is not None
        assert bool(count_label.property("visible")) is True
        assert "2" in str(count_label.property("text"))
    finally:
        adapter._close_renderer()
