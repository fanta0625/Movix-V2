from __future__ import annotations

import importlib.util
import math
import os
import subprocess
import sys
import textwrap
from fractions import Fraction
from pathlib import Path

import pytest

from movix.ui.viewmodel._timeline_render_projection import TIMELINE_GUTTER_WIDTH


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="The formal movix entry smoke is Windows-specific",
)
def test_windows_formal_entry_reaches_visible_window_and_closes() -> None:
    repository_root = Path(__file__).resolve().parents[2]
    source_root = repository_root / "src"
    project_path = (
        repository_root
        / "tests"
        / "fixtures"
        / "media"
        / "linked_av_project.movix.json"
    )
    script = textwrap.dedent(
        """
        import sys

        from PySide6.QtCore import QTimer

        from movix.ui.qt import application as application_module
        from movix.ui.qt.product_shell import WorkspaceWindow


        original_show = WorkspaceWindow.show


        def show_and_close(self, *args, **kwargs):
            result = original_show(self, *args, **kwargs)
            print(
                f"show_reached visible={self.isVisible()} "
                f"handle={int(self.winId())}",
                flush=True,
            )
            QTimer.singleShot(250, self.close)
            return result


        WorkspaceWindow.show = show_and_close
        application_return = application_module.main(
            [sys.argv[1]],
            _application_version="formal-test",
        )
        print(f"application_return={application_return}", flush=True)
        raise SystemExit(application_return)
        """
    )
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(source_root)
    environment.pop("QT_QPA_PLATFORM", None)
    completed = subprocess.run(
        [
            sys.executable,
            "-u",
            "-c",
            script,
            str(project_path),
        ],
        cwd=repository_root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )

    output = completed.stdout + completed.stderr
    assert completed.returncode == 0, output
    assert "show_reached visible=True" in completed.stdout, output
    assert "application_return=0" in completed.stdout, output


def _rendered_envelope(*, playhead=None, two_video_tracks: bool = False):
    from dataclasses import replace

    from movix.core import TrackKind
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel.timeline import TrackView
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )
    from tests.core.support import make_av_clip_scenario, insert_av_clip, move_av_clip

    scenario = make_av_clip_scenario()
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    if two_video_tracks:
        video_track = view_model.tracks[0]
        view_model = replace(
            view_model,
            tracks=(
                video_track,
                TrackView(
                    id="track-video-two",
                    name="Second video",
                    kind=TrackKind.MEDIA,
                    index=2,
                    y=Fraction(168),
                    height=video_track.height,
                locked=False,
                sync_locked=True,
                    persistent_index=1,
                    lane_group="video",
                ),
            ),
            content_height=Fraction(232),
        )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
    )
    envelope = owner.publish_view_model(
        view_model,
        playhead=playhead,
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=0,
        selection_correlation="selection-quick",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    return owner, envelope


def _adjacent_rendered_envelope():
    from movix.core import Time, TimeRange
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )
    from tests.core.support import make_scenario

    scenario = make_scenario()
    scenario.editor.insert_media_clip(
        clip_id="clip-adjacent-left",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.zero(),
        source_range=TimeRange(Time.zero(), Time.seconds(2)),
        name="Adjacent left",
    )
    scenario.editor.insert_media_clip(
        clip_id="clip-adjacent-right",
        track_id=scenario.video_track.id,
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(2),
        source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
        name="Adjacent right",
    )
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
    )
    envelope = owner.publish_view_model(
        view_model,
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=0,
        selection_correlation="selection-quick",
        selected_clip_ids=("clip-adjacent-left",),
        primary_clip_id="clip-adjacent-left",
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    return owner, envelope


def _snap_rendered_envelope():
    from dataclasses import replace

    from movix.core import Time, TimeRange
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )
    from tests.core.support import make_av_clip_scenario

    scenario = make_av_clip_scenario(duration=Time.seconds(1))
    scenario.editor.move_av_clip(
        scenario.pair.id,
        new_start=Time.seconds(1),
    )
    scenario.editor.insert_av_clip(
        video_track_id=scenario.video_track.id,
        audio_track_id=scenario.audio_track.id,
        asset_id=scenario.asset.id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(3),
        asset_source_range=TimeRange(Time.seconds(2), Time.seconds(1)),
        video_clip_id="clip-snap-target-video",
        audio_clip_id="clip-snap-target-audio",
        link_id="link-snap-target",
    )
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
    )
    envelope = owner.publish_view_model(
        view_model,
        playhead=Time.seconds(5),
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=0,
        selection_correlation="selection-quick",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    viewport_envelope = owner.publish_viewport(
        replace(
            envelope.viewport,
            logical_viewport_size=(Fraction(640), Fraction(360)),
            visible_time_range=TimeRange(
                Time.zero(),
                Time.seconds(Fraction(32, 5)),
            ),
        ),
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert viewport_envelope is not None
    return owner, viewport_envelope


def _snap_trim_envelope():
    from dataclasses import replace

    from movix.core import SequenceMarker, Time, TimeRange, TrackKind
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )
    from tests.core.support import make_av_clip_scenario

    scenario = make_av_clip_scenario(duration=Time.seconds(1))
    scenario.editor.move_av_clip(
        scenario.pair.id,
        new_start=Time.seconds(1),
    )
    scenario.editor.add_track(
        track_id="track-v2",
        name="V2",
        kind=TrackKind.MEDIA,
    )
    scenario.editor.insert_media_clip(
        track_id="track-v2",
        asset_id=scenario.asset.id,
        stream_id="video-0",
        at=Time.seconds(4),
        source_range=TimeRange(Time.seconds(3), Time.seconds(1)),
        clip_id="clip-v2",
    )
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    marker = SequenceMarker(
        id="marker-snap",
        time=Time.seconds(Fraction(38, 25)),
        name="Snap marker",
    )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
    )
    envelope = owner.publish_view_model(
        view_model,
        markers=(marker,),
        playhead=Time.seconds(Fraction(88, 25)),
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=0,
        selection_correlation="selection-quick",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    viewport_envelope = owner.publish_viewport(
        replace(
            envelope.viewport,
            logical_viewport_size=(Fraction(640), Fraction(360)),
            visible_time_range=TimeRange(
                Time.zero(),
                Time.seconds(Fraction(32, 5)),
            ),
        ),
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert viewport_envelope is not None
    return owner, viewport_envelope


def _process_events(application: object) -> None:
    application.processEvents()
    application.processEvents()


def _click_snap_toggle(adapter: object, application: object):
    adapter.set_snap_enabled(not adapter.snap_enabled)
    _process_events(application)
    quick_view = adapter._quick_view
    assert quick_view is not None
    root = quick_view.rootObject()
    assert root is not None
    return root


def _timeline_body_width(
    viewport_width: int,
    *,
    framing_inset: int = 32,
) -> Fraction:
    return Fraction(
        viewport_width - TIMELINE_GUTTER_WIDTH - 2 * framing_inset
    )


def _publish_new_selection(owner: object, *, runtime_revision: int):
    return owner.publish_selection(
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=runtime_revision,
        selection_correlation=f"selection-{runtime_revision}",
        selected_clip_ids=(),
        primary_clip_id=None,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )


def _publish_equivalent_selection(
    owner: object,
    envelope: object,
    *,
    runtime_revision: int,
):
    return owner.publish_selection(
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        tab_revision=envelope.tab_revision,
        session_revision=envelope.session_revision,
        project_revision=envelope.project_revision,
        runtime_revision=runtime_revision,
        selection_correlation=f"selection-equivalent-{runtime_revision}",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )


def _accept_viewport_proposal(owner: object, adapter: object, proposal: object):
    accepted = owner.publish_viewport(
        proposal.payload,
        tab_id=proposal.tab_id,
        session_id=proposal.session_id,
        runtime_id=proposal.runtime_id,
        runtime_generation=proposal.runtime_generation,
        current_tab_id=proposal.tab_id,
        base_viewport_revision=proposal.base_viewport_revision,
        expected_renderer_epoch=proposal.renderer_epoch,
        expected_render_generation=proposal.render_generation,
    )
    assert accepted is not None
    assert adapter._set_render_envelope(accepted)
    return accepted


def _ready_scrollbar_adapter(qt_application: object):
    from PySide6.QtCore import QSize
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(QSize(256, 100))
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    proposals: list[object] = []

    def accept(proposal: object) -> None:
        proposals.append(proposal)
        _accept_viewport_proposal(owner, adapter, proposal)

    adapter.viewport_proposal.connect(accept)
    assert adapter._request_viewport_proposal()
    proposals.clear()
    return owner, adapter, proposals, accept


def _scrollbar_subcontrol_center(bar: object, subcontrol: object) -> object:
    from PySide6.QtWidgets import QStyle, QStyleOptionSlider

    option = QStyleOptionSlider()
    bar.initStyleOption(option)
    rect = bar.style().subControlRect(
        QStyle.ComplexControl.CC_ScrollBar,
        option,
        subcontrol,
        bar,
    )
    assert rect.isValid()
    assert rect.width() > 0
    assert rect.height() > 0
    return rect.center()


def test_qquickview_container_consumes_the_complete_visual_envelope(
    qt_application: object,
) -> None:
    from dataclasses import replace

    from PySide6.QtCore import (
        Q_ARG,
        QMetaObject,
        QObject,
        Q_RETURN_ARG,
        Qt,
    )
    from PySide6.QtQuick import QQuickItem, QQuickView
    from PySide6.QtWidgets import QWidget
    from movix.core import Time, TimeRange
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)

    assert isinstance(adapter._quick_view, QQuickView)
    assert isinstance(adapter._container, QWidget)
    assert adapter._container.parentWidget() is adapter
    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.objectName() == "timelineQuickLeaf"
    assert adapter._set_render_envelope(envelope)
    _process_events(qt_application)

    viewport_payload = replace(
        envelope.viewport,
        logical_viewport_size=(Fraction(640), Fraction(360)),
        visible_time_range=TimeRange(Time.zero(), Time.seconds(6)),
        framing_inset_x=Fraction(32),
    )
    accepted = owner.publish_viewport(
        viewport_payload,
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert accepted is not None
    assert adapter._set_render_envelope(accepted)
    _process_events(qt_application)
    envelope = accepted

    assert adapter._accepted_envelope is envelope
    assert root.property("renderedTimelineGutterWidth") == float(
        TIMELINE_GUTTER_WIDTH
    )
    assert root.property("renderedCardCount") == len(envelope.snapshot.cards)
    assert root.property("renderedTrackCount") == len(envelope.snapshot.tracks)
    assert root.property("renderedTickCount") == len(envelope.snapshot.ticks)
    assert root.property("renderedSelectionKeys") == (
        "clip-00000000:primary+selected"
    )
    assert root.property("renderedResourceTokenSummary") == (
        "clip-00000000:V:pending"
    )
    assert root.property("renderedViewportScale") == 1.0
    assert root.property("renderedViewportScrollX") == 0.0
    assert root.property("renderedViewportScrollY") == 0.0
    assert root.property("renderedViewportDpr") == 1.0
    assert root.property("renderedVisibleSceneX") == 0.0
    assert root.property("renderedPlayheadX") == 0.0

    body_viewport = root.findChild(QObject, "timelineBodyViewport")
    ruler_layer = root.findChild(QObject, "timelineRulerLayer")
    ruler_content = root.findChild(QObject, "timelineRulerContent")
    ruler_header = root.findChild(QObject, "timelineRulerHeader")
    header_scene = root.findChild(QObject, "timelineTrackHeaderScene")
    body_divider = root.findChild(QObject, "timelineBodyGutterDivider")
    scene = root.findChild(QObject, "timelineLayer")
    playhead_line = root.findChild(QObject, "timelinePlayheadLine")
    playhead_handle = root.findChild(QObject, "timelinePlayheadHandle")
    cards = root.findChild(QObject, "timelineCards")
    assert ruler_header is not None
    assert body_viewport is not None
    assert ruler_layer is not None
    assert ruler_content is not None
    assert header_scene is not None
    assert body_divider is not None
    assert scene is not None
    assert playhead_line is not None
    assert playhead_handle is not None
    assert cards is not None
    assert ruler_header.width() == pytest.approx(float(TIMELINE_GUTTER_WIDTH))
    assert body_divider.x() == pytest.approx(float(TIMELINE_GUTTER_WIDTH))
    viewport_bounds = body_viewport.parent()
    assert viewport_bounds is not None
    assert viewport_bounds.parent() is root
    assert body_viewport.parent() is viewport_bounds
    assert ruler_layer.parent() is viewport_bounds
    assert scene.parent() is body_viewport
    assert header_scene.parent() is root.findChild(
        QObject,
        "timelineTrackHeaderViewport",
    )
    assert body_divider.parent() is body_viewport
    assert playhead_handle.parent() is ruler_layer
    assert playhead_line.parent() is root.findChild(
        QObject,
        "timelinePlayheadBodyOverlay",
    )

    assert len(envelope.snapshot.tracks) == 1
    track = envelope.snapshot.tracks[0]
    lanes = root.findChild(QObject, "timelineTrackLanes")
    headers = root.findChild(QObject, "timelineTrackHeaders")
    assert lanes is not None
    assert headers is not None
    lane = QMetaObject.invokeMethod(
        lanes,
        "itemAt",
        Qt.ConnectionType.DirectConnection,
        Q_RETURN_ARG(QQuickItem),
        Q_ARG(int, 0),
    )
    card = QMetaObject.invokeMethod(
        cards,
        "itemAt",
        Qt.ConnectionType.DirectConnection,
        Q_RETURN_ARG(QQuickItem),
        Q_ARG(int, 0),
    )
    header = QMetaObject.invokeMethod(
        headers,
        "itemAt",
        Qt.ConnectionType.DirectConnection,
        Q_RETURN_ARG(QQuickItem),
        Q_ARG(int, 0),
    )
    label = header.findChild(
        QObject,
        f"timelineTrackHeaderLabel-{track.visual_key}",
    )
    kind = header.findChild(
        QObject,
        f"timelineTrackHeaderKind-{track.visual_key}",
    )
    assert lane is not None
    assert header is not None
    assert label is not None
    assert kind is not None
    assert lane.parentItem() is scene
    assert (
        ruler_content.x() + ruler_content.width()
        >= ruler_layer.width() - 1e-6
    )
    assert (
        scene.x() + lane.width() >= body_viewport.width() - 1e-6
    )
    assert header.parentItem() is header_scene
    assert card.parentItem() is scene
    assert card.isVisible()
    assert card.width() > 0
    assert card.height() > 0
    assert lane.z() < card.z() < playhead_line.z()
    assert header.y() == pytest.approx(lane.y())
    assert header.height() == pytest.approx(lane.height())
    assert header.width() == pytest.approx(float(TIMELINE_GUTTER_WIDTH))
    assert label.property("text") == "V1"
    assert kind.property("text") == "MEDIA 1"

    image = adapter._quick_view.grabWindow()
    assert image.width() == 640
    assert image.height() == 360
    card_x = round(scene.x() + card.x() + card.width() - 3)
    card_y = round(
        body_viewport.y()
        + scene.y()
        + card.y()
        + card.height() / 2
    )
    assert 0 <= card_x < image.width()
    assert 0 <= card_y < image.height()
    assert image.pixelColor(card_x, card_y).rgba() != image.pixelColor(
        4,
        card_y,
    ).rgba()


def test_track_header_intents_resolve_only_from_current_opaque_envelope(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QObject
    from movix.ui.qt._timeline_quick_adapter import (
        _TimelineQuickAdapter,
        _TrackHeaderAction,
        _qml_track,
    )

    owner, envelope = _rendered_envelope(two_video_tracks=True)
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    _process_events(qt_application)

    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.findChild(QObject, "timelineTrackActionsMenu") is not None
    first, second = envelope.snapshot.tracks[0], envelope.snapshot.tracks[1]
    first_qml = _qml_track(first)
    assert first_qml["canMoveUp"] is False
    assert first_qml["canMoveDown"] is True
    assert "trackId" not in first_qml
    assert "projectRevision" not in first_qml
    assert "sessionId" not in first_qml
    assert first.visual_key != "track-video-left"

    intents: list[object] = []
    adapter.track_header_intent_created.connect(intents.append)
    adapter._on_track_header_action_requested(first.visual_key, "move_up")
    adapter._on_track_header_action_requested("track-stale", "rename")
    assert intents == []

    adapter._on_track_header_action_requested(first.visual_key, "rename")
    assert len(intents) == 1
    rename_intent = intents[-1]
    assert rename_intent.action is _TrackHeaderAction.RENAME
    assert rename_intent.track_id == "track-v1"
    assert rename_intent.target_ordinal is None
    assert adapter._track_header_intent_is_current(rename_intent)

    adapter._on_track_header_action_requested(first.visual_key, "move_down")
    assert len(intents) == 2
    assert intents[-1].action is _TrackHeaderAction.MOVE_DOWN
    assert intents[-1].target_ordinal == 1
    adapter._on_track_header_action_requested(second.visual_key, "move_down")
    assert len(intents) == 2

    changed = _publish_new_selection(owner, runtime_revision=1)
    assert changed is not None
    assert adapter._set_render_envelope(changed)
    assert not adapter._track_header_intent_is_current(rename_intent)

    before_revoke = len(intents)
    owner.revoke()
    adapter._on_track_header_action_requested(first.visual_key, "rename")
    assert len(intents) == before_revoke
    adapter.close()


def test_track_header_intent_survives_async_resource_publish(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import (
        _TimelineQuickAdapter,
        _TrackHeaderAction,
    )
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )

    owner, envelope = _rendered_envelope(two_video_tracks=True)
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    _process_events(qt_application)

    first = envelope.snapshot.tracks[0]
    intents: list[object] = []
    adapter.track_header_intent_created.connect(intents.append)
    adapter._on_track_header_action_requested(first.visual_key, "rename")
    assert len(intents) == 1
    rename_intent = intents[-1]
    assert rename_intent.action is _TrackHeaderAction.RENAME
    assert adapter._track_header_intent_is_current(rename_intent)

    # A filmstrip/waveform/status resource publish advances the accepted
    # envelope generation without changing content or selection, exactly as
    # it does while a modal Rename dialog pumps events. It must not invalidate
    # the pending intent.
    resources = tuple(
        _make_timeline_resource_visual(
            visual.visual_key,
            token="match",
            status_text="Media verified",
        )
        for visual in envelope.snapshot.resource_visuals
    )
    refreshed = owner.publish_resource_visuals(
        resources,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert refreshed is not None and refreshed is not envelope
    assert refreshed.project_revision == envelope.project_revision
    assert refreshed.runtime_revision == envelope.runtime_revision
    assert adapter._set_render_envelope(refreshed)
    assert adapter._track_header_intent_is_current(rename_intent)

    adapter.close()
    _process_events(qt_application)


def test_track_header_action_menu_accepts_real_mouse_clicks(
    qt_application: object,
) -> None:
    from dataclasses import replace

    from PySide6.QtCore import (
        Q_ARG,
        Q_RETURN_ARG,
        QMetaObject,
        QObject,
        QPoint,
        QPointF,
        Qt,
    )
    from PySide6.QtQuick import QQuickItem
    from PySide6.QtTest import QTest
    from movix.core import Time, TimeRange
    from movix.ui.qt._timeline_quick_adapter import (
        _TimelineQuickAdapter,
        _TrackHeaderAction,
    )

    owner, envelope = _rendered_envelope(two_video_tracks=True)
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    viewport_envelope = owner.publish_viewport(
        replace(
            envelope.viewport,
            logical_viewport_size=(Fraction(640), Fraction(360)),
            visible_time_range=TimeRange(
                Time.zero(),
                Time.seconds(6),
            ),
        ),
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert viewport_envelope is not None
    assert adapter._set_render_envelope(viewport_envelope)
    _process_events(qt_application)

    root = adapter._quick_view.rootObject()
    assert isinstance(root, QQuickItem)
    first = envelope.snapshot.tracks[0]
    headers = root.findChild(QObject, "timelineTrackHeaders")
    assert headers is not None
    header = QMetaObject.invokeMethod(
        headers,
        "itemAt",
        Qt.ConnectionType.DirectConnection,
        Q_RETURN_ARG(QQuickItem),
        Q_ARG(int, 0),
    )
    assert isinstance(header, QQuickItem)
    button = header.findChild(
        QObject,
        f"timelineTrackActions-{first.visual_key}",
    )
    assert isinstance(button, QQuickItem)
    button_center = button.mapToItem(
        root,
        QPointF(button.width() / 2, button.height() / 2),
    )
    QTest.mouseClick(
        adapter._quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(round(button_center.x()), round(button_center.y())),
    )
    _process_events(qt_application)
    assert root.property("trackActionMenuKey") == first.visual_key

    intents: list[object] = []
    adapter.track_header_intent_created.connect(intents.append)
    menu = root.findChild(QObject, "timelineTrackActionsMenu")
    assert isinstance(menu, QQuickItem)
    rename_center = menu.mapToItem(root, QPointF(20, 15))
    QTest.mouseClick(
        adapter._quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(round(rename_center.x()), round(rename_center.y())),
    )
    _process_events(qt_application)
    assert root.property("trackActionMenuKey") == ""
    assert len(intents) == 1
    assert intents[0].action is _TrackHeaderAction.RENAME
    assert intents[0].track_id == "track-v1"
    adapter.close()


def test_qml_places_ticks_only_in_the_ruler_layer() -> None:
    qml_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "ui"
        / "qt"
        / "resources"
        / "timeline"
        / "timeline_leaf.qml"
    )
    source = qml_path.read_text(encoding="utf-8")
    ruler_ticks = 'objectName: "timelineRulerTicks"'
    body_start = source.index("id: bodyViewport")
    body_source = source[body_start:]

    assert source.count("model: root.projectionTicks") == 1
    assert ruler_ticks in source[:body_start]
    assert "root.projectionTicks" not in body_source
    assert "timeline_grid" not in body_source
    assert 'objectName: "timelineTrackLanes"' in body_source


def test_qquickview_frame_watchdog_stops_after_successful_first_frame_idle(
    qt_application: object,
) -> None:
    from PySide6.QtTest import QTest
    from movix.ui.qt import _timeline_quick_adapter as adapter_module
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    try:
        adapter.resize(640, 360)
        adapter.show()
        _process_events(qt_application)

        assert adapter._accepted_envelope is envelope
        assert adapter._frame_request_token is None
        assert adapter._pending_frame_token is None
        QTest.qWait(adapter_module._FRAME_WATCHDOG_MILLISECONDS + 150)
        _process_events(qt_application)

        assert adapter._renderer_state in {"ready", "degraded"}
        assert adapter._renderer_failure_code is None
        assert adapter._accepted_envelope is envelope
        assert adapter._pending_frame_token is None
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_frame_watchdog_ignores_equivalent_envelope(
    qt_application: object,
) -> None:
    from PySide6.QtTest import QTest
    from movix.ui.qt import _timeline_quick_adapter as adapter_module
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    try:
        adapter.resize(640, 360)
        adapter.show()
        _process_events(qt_application)
        assert adapter._set_render_envelope(envelope)
        assert adapter._frame_request_token is None

        equivalent = _publish_equivalent_selection(
            owner,
            envelope,
            runtime_revision=1,
        )
        assert equivalent is not None
        assert equivalent is not envelope
        assert equivalent.snapshot == envelope.snapshot
        assert equivalent.selection_visual == envelope.selection_visual
        assert equivalent.viewport_visual == envelope.viewport_visual
        assert adapter._set_render_envelope(equivalent)
        assert adapter._frame_request_token is None
        assert adapter._pending_frame_token is None

        QTest.qWait(adapter_module._FRAME_WATCHDOG_MILLISECONDS + 150)
        _process_events(qt_application)
        assert adapter._renderer_state in {"ready", "degraded"}
        assert adapter._renderer_failure_code is None
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_frame_watchdog_keeps_latest_request_after_merge(
    qt_application: object,
) -> None:
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    try:
        adapter.resize(640, 360)
        adapter.show()
        _process_events(qt_application)
        assert adapter._set_render_envelope(envelope)

        first = _publish_new_selection(owner, runtime_revision=1)
        assert first is not None
        assert adapter._set_render_envelope(first)
        old_timer = adapter._pending_frame_token
        assert old_timer is not None
        generation = adapter._renderer_generation
        adapter._on_after_synchronizing(generation)

        resources = tuple(
            _make_timeline_resource_visual(
                visual.visual_key,
                token="match",
                status_text="Media verified",
            )
            for visual in first.snapshot.resource_visuals
        )
        merged = owner.publish_resource_visuals(
            resources,
            expected_renderer_epoch=owner.renderer_epoch,
            expected_render_generation=owner.render_generation,
        )
        assert merged is not None
        assert adapter._set_render_envelope(merged)
        new_timer = adapter._pending_frame_token
        assert new_timer is not None
        assert new_timer != old_timer

        adapter._on_after_frame_end(generation)
        assert adapter._pending_frame_token is new_timer
        adapter._on_frame_watchdog(old_timer)
        assert adapter._renderer_state in {"ready", "degraded"}
        assert adapter._accepted_envelope is merged
        assert adapter._pending_frame_token is new_timer

        adapter._on_after_synchronizing(generation)
        adapter._on_after_frame_end(generation)
        assert adapter._frame_request_token is None
        assert adapter._pending_frame_token is None
        adapter._on_frame_watchdog(old_timer)
        assert adapter._renderer_state in {"ready", "degraded"}
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_frame_watchdog_defers_hidden_unexposed_and_minimized(
    qt_application: object,
) -> None:
    from PySide6.QtTest import QTest
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )
    from movix.ui.qt import _timeline_quick_adapter as adapter_module
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    try:
        adapter.resize(640, 360)
        adapter.show()
        _process_events(qt_application)
        assert adapter._set_render_envelope(envelope)

        adapter.hide()
        _process_events(qt_application)
        assert not adapter._frame_watchdog_surface_is_eligible()
        hidden = _publish_new_selection(owner, runtime_revision=1)
        assert hidden is not None
        assert adapter._set_render_envelope(hidden)
        assert adapter._frame_request_token is not None
        assert adapter._pending_frame_token is None
        QTest.qWait(adapter_module._FRAME_WATCHDOG_MILLISECONDS + 150)
        _process_events(qt_application)
        assert adapter._renderer_state in {"ready", "degraded"}
        assert adapter._renderer_failure_code is None

        adapter.show()
        _process_events(qt_application)
        assert adapter._accepted_envelope is hidden
        if adapter._frame_request_token is not None:
            generation = adapter._renderer_generation
            adapter._on_after_synchronizing(generation)
            adapter._on_after_frame_end(generation)

        quick_view = adapter._quick_view
        assert quick_view is not None
        quick_view.hide()
        _process_events(qt_application)
        assert not quick_view.isExposed()
        resources = tuple(
            _make_timeline_resource_visual(
                visual.visual_key,
                token="match",
                status_text="Media verified",
            )
            for visual in hidden.snapshot.resource_visuals
        )
        unexposed = owner.publish_resource_visuals(
            resources,
            expected_renderer_epoch=owner.renderer_epoch,
            expected_render_generation=owner.render_generation,
        )
        assert unexposed is not None
        assert adapter._set_render_envelope(unexposed)
        assert adapter._pending_frame_token is None
        QTest.qWait(adapter_module._FRAME_WATCHDOG_MILLISECONDS + 150)
        _process_events(qt_application)
        assert adapter._renderer_state in {"ready", "degraded"}
        assert adapter._renderer_failure_code is None

        quick_view.show()
        _process_events(qt_application)
        assert adapter._accepted_envelope is unexposed

        adapter.showMinimized()
        _process_events(qt_application)
        assert adapter._qt_window_is_minimized(adapter.window())
        minimized_resources = tuple(
            _make_timeline_resource_visual(
                visual.visual_key,
                token="unverified",
                status_text="Media pending",
            )
            for visual in unexposed.snapshot.resource_visuals
        )
        minimized = owner.publish_resource_visuals(
            minimized_resources,
            expected_renderer_epoch=owner.renderer_epoch,
            expected_render_generation=owner.render_generation,
        )
        assert minimized is not None
        assert adapter._set_render_envelope(minimized)
        assert adapter._frame_request_token is not None
        assert adapter._pending_frame_token is None
        QTest.qWait(adapter_module._FRAME_WATCHDOG_MILLISECONDS + 150)
        _process_events(qt_application)
        assert adapter._renderer_state in {"ready", "degraded"}
        assert adapter._renderer_failure_code is None

        adapter.showNormal()
        adapter.show()
        _process_events(qt_application)
        assert adapter._accepted_envelope is minimized
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_leaf_consumes_owner_resource_drag_and_viewport_updates(
    qt_application: object,
) -> None:
    from movix.ui.viewmodel._timeline_render_projection import (
        _PixelGeometry,
        _TimelineDragOverlay,
        _TimelineDragOverlayVisual,
        _TimelineViewportPayload,
        _make_timeline_resource_visual,
    )
    from movix.core import Time, TimeRange
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, initial = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(initial)

    resources = tuple(
        _make_timeline_resource_visual(
            visual.visual_key,
            token=("match" if index == 0 else "unverified"),
            status_text=("Media verified" if index == 0 else "Media pending"),
        )
        for index, visual in enumerate(initial.snapshot.resource_visuals)
    )
    resource_envelope = owner.publish_resource_visuals(
        resources,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert resource_envelope is not None
    assert adapter._set_render_envelope(resource_envelope)

    overlay = _TimelineDragOverlay(
        (
            _TimelineDragOverlayVisual(
                visual_key="clip-00000000",
                geometry=_PixelGeometry(
                    Fraction(12),
                    Fraction(20),
                    Fraction(180),
                    Fraction(48),
                ),
                mode="move",
                state="active",
                z_order=25,
            ),
        )
    )
    drag_envelope = owner.publish_drag_overlay(
        overlay,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert drag_envelope is not None
    assert adapter._set_render_envelope(drag_envelope)

    viewport_payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(3, 2),
        offset=(Fraction(12), Fraction(8)),
        logical_viewport_size=(Fraction(640), Fraction(360)),
        normalized_dpr=Fraction(5, 4),
        visible_time_range=TimeRange(
            Time.seconds(Fraction(1, 2)),
            Time.seconds(Fraction(4)),
        ),
    )
    viewport_envelope = owner.publish_viewport(
        viewport_payload,
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
        current_tab_id="tab-quick",
        base_viewport_revision=drag_envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert viewport_envelope is not None
    assert adapter._set_render_envelope(viewport_envelope)
    _process_events(qt_application)

    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.property("renderedResourceTokenSummary") == (
        "clip-00000000:V:match"
    )
    assert root.property("renderedDragSummary") == (
        "clip-00000000:move:active"
    )
    assert root.property("renderedViewportScale") == 1.5
    assert root.property("renderedViewportScrollX") == 18.0
    assert root.property("renderedViewportScrollY") == 8.0
    assert root.property("renderedViewportDpr") == 1.25
    assert root.property("renderedVisibleSceneX") == 12.0

    image = adapter._quick_view.grabWindow()
    assert not image.isNull()
    assert image.width() > 0
    assert image.height() > 0
    sampled_colors = {
        image.pixelColor(x, y).rgba()
        for x in range(0, image.width(), max(1, image.width() // 24))
        for y in range(0, image.height(), max(1, image.height() // 24))
    }
    assert len(sampled_colors) >= 4


def test_qquickview_leaf_rejects_stale_owner_envelopes(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    newer = owner.publish_selection(
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=1,
        selection_correlation="selection-newer",
        selected_clip_ids=(),
        primary_clip_id=None,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert newer is not None
    assert not adapter._set_render_envelope(envelope)
    assert adapter._accepted_envelope is envelope


def test_qquickview_qml_failure_is_typed_and_rebuilds_same_owner(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt._timeline_quick_adapter as adapter_module
    from PySide6.QtQuick import QQuickView
    from PySide6.QtWidgets import QWidget
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    original_qml_path = adapter_module._QML_PATH
    invalid_qml_path = tmp_path / "invalid_timeline_leaf.qml"
    invalid_qml_path.write_text(
        "import QtQuick 2.15\nItem {\n",
        encoding="ascii",
    )
    monkeypatch.setattr(adapter_module, "_QML_PATH", invalid_qml_path)

    adapter = _TimelineQuickAdapter(owner)
    assert adapter._renderer_state == "renderer_unavailable"
    assert adapter._renderer_failure_code == "qml_load"
    assert adapter._renderer_capability == "unavailable"
    assert not adapter._set_render_envelope(envelope)

    monkeypatch.setattr(adapter_module, "_QML_PATH", original_qml_path)
    assert adapter._rebuild_renderer()
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)

    assert isinstance(adapter._quick_view, QQuickView)
    assert isinstance(adapter._container, QWidget)
    assert adapter._accepted_envelope is envelope
    assert adapter._renderer_state in {"ready", "degraded"}
    adapter.close()
    _process_events(qt_application)


def test_qquickview_scenegraph_failure_discards_late_private_payloads(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    class _SecretRendererError:
        name = "ContextNotAvailable"

        def __str__(self) -> str:
            return "C:/private/media-secret.mp4"

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    requested = _publish_new_selection(owner, runtime_revision=1)
    assert requested is not None
    assert adapter._set_render_envelope(requested)
    old_generation = adapter._renderer_generation
    old_frame_token = adapter._pending_frame_token
    assert old_frame_token is not None

    adapter._on_scene_graph_error(old_generation, _SecretRendererError())
    assert adapter._renderer_state == "renderer_failed"
    assert adapter._renderer_failure_code == "rhi"
    assert adapter._renderer_capability == "degraded"
    assert adapter._accepted_envelope is None
    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.property("rendererState") == "renderer_failed"
    assert root.property("rendererCapability") == "degraded"
    assert root.property("rendererFailureCode") is None

    newer = _publish_new_selection(owner, runtime_revision=1)
    assert newer is not None
    assert not adapter._set_render_envelope(newer)
    adapter._on_after_frame_end(old_generation)
    adapter._on_frame_watchdog(old_frame_token)
    assert adapter._renderer_state == "renderer_failed"

    _process_events(qt_application)
    assert adapter._quick_view is None
    assert adapter._container is None
    adapter.close()


def test_qquickview_frame_watchdog_reports_closed_failure_state(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    records: list[dict[str, object]] = []

    class _Observer:
        def _observe_timeline_renderer_runtime_observation(
            self,
            **kwargs: object,
        ) -> bool:
            records.append(kwargs)
            return True

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(
        owner,
        diagnostics_observer=_Observer(),
    )
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    requested = _publish_new_selection(owner, runtime_revision=1)
    assert requested is not None
    assert adapter._set_render_envelope(requested)
    frame_token = adapter._pending_frame_token
    assert frame_token is not None

    adapter._on_frame_watchdog(frame_token)
    assert adapter._renderer_state == "renderer_failed"
    assert adapter._renderer_failure_code == "frame_lifecycle"
    assert adapter._renderer_capability == "degraded"
    assert adapter._accepted_envelope is None
    adapter._on_frame_watchdog(frame_token)
    assert adapter._renderer_state == "renderer_failed"
    _process_events(qt_application)
    lifecycle = [record["lifecycle"] for record in records]
    assert lifecycle.count("typed_failure") == 1
    assert lifecycle.count("release") == 1
    adapter.close()


def test_qquickview_revoke_discards_late_envelope_resource_frame_and_callback(
    qt_application: object,
) -> None:
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    requested = _publish_new_selection(owner, runtime_revision=1)
    assert requested is not None
    assert adapter._set_render_envelope(requested)
    owner_epoch = owner.renderer_epoch
    owner_generation = owner.render_generation
    old_renderer_generation = adapter._renderer_generation
    old_frame_token = adapter._pending_frame_token
    assert old_frame_token is not None

    adapter._revoke_acceptance(clear_projection=True)
    assert not adapter._acceptance_active
    assert adapter._accepted_envelope is None
    assert adapter._pending_frame_token is None
    assert owner.envelope is requested
    assert owner.renderer_epoch == owner_epoch
    assert owner.render_generation == owner_generation
    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.property("renderedCardCount") == 0

    newer = _publish_new_selection(owner, runtime_revision=1)
    assert newer is not None
    resources = tuple(
        _make_timeline_resource_visual(
            visual.visual_key,
            token="match",
            status_text="Media verified",
        )
        for visual in newer.snapshot.resource_visuals
    )
    resource_envelope = owner.publish_resource_visuals(
        resources,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert resource_envelope is not None
    assert not adapter._set_render_envelope(newer)
    assert not adapter._set_render_envelope(resource_envelope)
    adapter._on_after_frame_end(old_renderer_generation)
    adapter._on_frame_watchdog(old_frame_token)
    assert adapter._renderer_state in {"ready", "degraded"}

    adapter.close()
    assert adapter._closed
    assert adapter._renderer_state == "closed"
    assert adapter._quick_view is None
    assert adapter._container is None
    assert not adapter._set_render_envelope(resource_envelope)
    adapter._on_after_frame_end(old_renderer_generation)
    adapter._on_frame_watchdog(old_frame_token)
    assert adapter._renderer_state == "closed"
    assert not adapter._rebuild_renderer()


def test_qquickview_rebuild_replaces_one_embedding_and_reapplies_latest(
    qt_application: object,
) -> None:
    from PySide6.QtQuick import QQuickView
    from PySide6.QtWidgets import QWidget
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, initial = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(initial)
    latest = _publish_new_selection(owner, runtime_revision=1)
    assert latest is not None
    assert adapter._set_render_envelope(latest)
    old_view = adapter._quick_view
    old_container = adapter._container
    old_generation = adapter._renderer_generation

    assert adapter._rebuild_renderer()
    _process_events(qt_application)

    assert adapter._renderer_generation > old_generation
    assert isinstance(adapter._quick_view, QQuickView)
    assert isinstance(adapter._container, QWidget)
    assert adapter._quick_view is not old_view
    assert adapter._container is not old_container
    assert adapter._container.parentWidget() is adapter
    assert owner.accepts(latest)
    assert adapter._accepted_envelope is latest
    assert adapter._renderer_state in {"ready", "degraded"}
    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.property("renderedCardCount") == len(latest.snapshot.cards)
    assert root.property("renderedSelectionKeys") == ""
    adapter.close()


def test_qquickview_degraded_capability_keeps_the_same_qquick_embedding(
    qt_application: object,
) -> None:
    from PySide6.QtQuick import QQuickView
    from PySide6.QtWidgets import QWidget
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    adapter._set_renderer_capability("degraded")
    assert adapter._renderer_state == "degraded"
    assert adapter._renderer_capability == "degraded"
    assert isinstance(adapter._quick_view, QQuickView)
    assert isinstance(adapter._container, QWidget)
    assert adapter._set_render_envelope(envelope)
    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.property("rendererState") == "degraded"
    assert root.property("rendererCapability") == "degraded"

    adapter._set_renderer_capability("unknown")
    assert adapter._renderer_state == "ready"
    assert adapter._renderer_capability == "unknown"
    adapter.close()


def test_qquickview_adapter_maps_container_coordinates_and_edge_lanes(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPoint, QPointF
    from movix.ui.qt._timeline_quick_adapter import (
        _PointerMode,
        _TimelineQuickAdapter,
    )

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    container = adapter._container
    quick_view = adapter._quick_view
    assert container is not None
    assert quick_view is not None
    local_position = QPointF(17.5, 44.25)
    quick_position = adapter._widgets_to_quick_window(local_position)
    expected_offset = container.mapToGlobal(QPoint(0, 0))
    expected_window = quick_view.mapToGlobal(QPoint(0, 0))
    assert quick_position == QPointF(
        local_position.x() + expected_offset.x() - expected_window.x(),
        local_position.y() + expected_offset.y() - expected_window.y(),
    )
    assert adapter._quick_window_to_widgets(quick_position) == local_position

    card = envelope.snapshot.cards[0]
    center_y = float(card.geometry.y + card.geometry.height / 2)
    assert adapter._hit_test_at(
        QPointF(TIMELINE_GUTTER_WIDTH + 7, center_y), envelope
    ).edge is _PointerMode.TRIM_START
    assert adapter._hit_test_at(
        QPointF(TIMELINE_GUTTER_WIDTH + 8, center_y), envelope
    ).edge is None
    assert adapter._hit_test_at(
        QPointF(
            TIMELINE_GUTTER_WIDTH + float(card.geometry.width) - 7,
            center_y,
        ),
        envelope,
    ).edge is _PointerMode.TRIM_END
    assert adapter._hit_test_at(
        QPointF(
            TIMELINE_GUTTER_WIDTH + float(card.geometry.width) - 8,
            center_y,
        ),
        envelope,
    ).edge is None

    assert adapter.handle_mouse_press(
        QPointF(TIMELINE_GUTTER_WIDTH, center_y)
    )
    assert adapter.selected_clip_id == "clip-video-left"
    assert adapter._pointer_state is not None
    assert adapter._pointer_state.mode is _PointerMode.TRIM_START
    root = quick_view.rootObject()
    assert root is not None
    assert root.property("renderedPointerSummary") == (
        "clip-00000000:trim_start:pressed"
    )
    assert adapter.handle_mouse_release(
        QPointF(TIMELINE_GUTTER_WIDTH, center_y)
    ) is None
    adapter.close()


def test_qquickview_adapter_freezes_adjacent_seam_press_target(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui import TrimClipEndIntent
    from movix.ui.qt._timeline_quick_adapter import (
        _PointerMode,
        _TimelineQuickAdapter,
    )

    owner, envelope = _adjacent_rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    left, right = sorted(
        envelope.snapshot.cards,
        key=lambda card: card.geometry.x,
    )
    assert left.geometry.x + left.geometry.width == right.geometry.x
    seam_x = float(left.geometry.x + left.geometry.width)
    center_y = float(left.geometry.y + left.geometry.height / 2)

    window_seam_x = TIMELINE_GUTTER_WIDTH + seam_x
    left_hit = adapter._hit_test_at(
        QPointF(window_seam_x - 3, center_y),
        envelope,
    )
    assert left_hit is not None
    assert left_hit.visual_key == left.visual_key
    assert left_hit.edge is _PointerMode.TRIM_END
    right_hit = adapter._hit_test_at(
        QPointF(window_seam_x + 3, center_y),
        envelope,
    )
    assert right_hit is not None
    assert right_hit.visual_key == right.visual_key
    assert right_hit.edge is _PointerMode.TRIM_START

    adapter._clear_shared_seam_state()
    no_entry_hit = adapter._hit_test_at(
        QPointF(window_seam_x, center_y),
        envelope,
    )
    assert no_entry_hit is not None
    assert no_entry_hit.edge is None

    adapter._clear_shared_seam_state()
    assert adapter.handle_mouse_move(QPointF(window_seam_x - 3, center_y))
    assert adapter.handle_mouse_press(QPointF(window_seam_x, center_y))
    state = adapter._pointer_state
    assert state is not None
    assert state.visual_key == left.visual_key
    assert state.mode is _PointerMode.TRIM_END
    assert adapter.handle_mouse_move(QPointF(window_seam_x + 40, center_y))
    intent = adapter.handle_mouse_release(
        QPointF(window_seam_x + 40, center_y)
    )
    assert isinstance(intent, TrimClipEndIntent)
    assert intent.clip_id == "clip-adjacent-left"
    assert adapter._pointer_state is None
    adapter.close()


def test_qquickview_adapter_releases_capture_and_emits_one_release_intent(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui import MoveClipIntent
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    card = envelope.snapshot.cards[0]
    center_y = float(card.geometry.y + card.geometry.height / 2)
    emitted: list[MoveClipIntent] = []
    adapter.move_intent_created.connect(emitted.append)
    assert adapter.handle_mouse_press(
        QPointF(TIMELINE_GUTTER_WIDTH + 120, center_y)
    )
    assert adapter._pointer_capture_active
    assert adapter._pointer_capture_target == "quick_window"
    assert adapter.handle_mouse_move(
        QPointF(TIMELINE_GUTTER_WIDTH + 140, center_y)
    )
    intent = adapter.handle_mouse_release(
        QPointF(TIMELINE_GUTTER_WIDTH + 140, center_y)
    )
    assert isinstance(intent, MoveClipIntent)
    assert emitted == [intent]
    assert adapter.handle_mouse_release(
        QPointF(TIMELINE_GUTTER_WIDTH + 140, center_y)
    ) is None
    assert adapter._pointer_capture_active is False
    assert adapter._accepted_envelope is not None
    assert not adapter._accepted_envelope.drag_overlay.clips
    adapter.close()


def test_qquickview_snap_state_stays_private_without_editing_state(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    _process_events(qt_application)

    root = adapter._quick_view.rootObject()
    assert root is not None
    accepted_before = adapter._accepted_envelope
    assert accepted_before is envelope
    envelope_state_before = (
        accepted_before.tab_revision,
        accepted_before.session_revision,
        accepted_before.project_revision,
        accepted_before.runtime_revision,
        accepted_before.viewport_revision,
        owner.viewport_revision,
    )
    selection_before = (adapter._selected_clip_ids, adapter.selected_clip_id)
    notifications: list[object] = []
    adapter.move_intent_created.connect(notifications.append)
    adapter.trim_start_intent_created.connect(notifications.append)
    adapter.trim_end_intent_created.connect(notifications.append)
    adapter.selection_changed.connect(notifications.append)
    intents: list[object] = []
    adapter.move_intent_created.connect(intents.append)

    _click_snap_toggle(adapter, qt_application)
    assert adapter.snap_enabled is True
    assert root.property("snapEnabled") is True
    assert selection_before == (
        adapter._selected_clip_ids,
        adapter.selected_clip_id,
    )
    assert notifications == []
    assert not adapter.has_active_drag
    accepted_after = adapter._accepted_envelope
    assert accepted_after is accepted_before
    assert (
        accepted_after.tab_revision,
        accepted_after.session_revision,
        accepted_after.project_revision,
        accepted_after.runtime_revision,
        accepted_after.viewport_revision,
        owner.viewport_revision,
    ) == envelope_state_before

    _click_snap_toggle(adapter, qt_application)
    assert adapter.snap_enabled is False
    assert root.property("snapEnabled") is False
    assert selection_before == (
        adapter._selected_clip_ids,
        adapter.selected_clip_id,
    )
    assert notifications == []
    assert not adapter.has_active_drag
    assert adapter._accepted_envelope is accepted_before

    projection = owner.projection
    assert projection is not None
    active_key = projection._resolve_visual_key("clip-video-left")
    active = next(
        card
        for card in envelope.snapshot.cards
        if card.visual_key == active_key
    )
    x, y, width, height = adapter._card_window_geometry(active, envelope)
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    press_position = QPoint(
        round(float(x + width / 2)),
        round(float(y + height / 2)),
    )
    release_position = QPoint(press_position.x() + 96, press_position.y())
    QTest.mousePress(
        adapter._quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        press_position,
    )
    QTest.mouseMove(
        adapter._quick_view,
        release_position,
        delay=20,
    )
    _process_events(qt_application)
    assert root.property("snapFeedback") == {}
    active_envelope = owner.envelope
    assert active_envelope is not None
    assert active_envelope.drag_overlay.clips[0].geometry.x == (
        active.geometry.x + Fraction(96)
    )
    QTest.mouseRelease(
        adapter._quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        release_position,
    )
    _process_events(qt_application)
    assert len(intents) == 1
    assert not adapter.has_active_drag
    adapter.close()


def test_qquickview_snap_toggle_preserves_project_session_state(
    qt_application: object,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.core import create_project_semantic_snapshot
    from movix.ui.qt import WorkspaceWindow

    project_path = (
        Path(__file__).resolve().parents[2]
        / "tests"
        / "fixtures"
        / "media"
        / "linked_av_project.movix.json"
    )
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_path)
        assert opened is not None and opened.status.value == "committed"
        tab = window.workspace.observe().tabs[0]
        runtime = window._tabs_by_id[tab.tab_id]
        window.show()
        _process_events(qt_application)
        assert runtime.timeline._publish_selection(
            ("clip-video-1",),
            primary_clip_id="clip-video-1",
        )
        _process_events(qt_application)

        session = window.workspace.get_project_session(
            tab_id=tab.tab_id,
            session_id=tab.session_id,
        )
        before = session.observe()
        assert before.project is not None
        before_project = create_project_semantic_snapshot(before.project)
        before_history = before.editing.history
        before_dirty = before.state.is_dirty
        before_revision = before.state.project_revision
        before_selection = runtime.timeline.selected_clip_id
        notifications: list[object] = []
        runtime.timeline.move_intent_created.connect(notifications.append)
        runtime.timeline.trim_start_intent_created.connect(
            notifications.append
        )
        runtime.timeline.trim_end_intent_created.connect(notifications.append)
        runtime.timeline.selection_changed.connect(notifications.append)

        snap_button = runtime.workspace_layout.timeline_snap_button
        QTest.mouseClick(
            snap_button,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        _process_events(qt_application)

        after = session.observe()
        assert after.project is not None
        assert create_project_semantic_snapshot(after.project) == before_project
        assert after.editing.history == before_history
        assert after.state.is_dirty is before_dirty
        assert after.state.project_revision == before_revision
        assert runtime.timeline.selected_clip_id == before_selection
        assert notifications == []
        assert runtime.timeline.snap_enabled is True
        assert snap_button.isChecked()
    finally:
        window.hide()
        window.deleteLater()
        _process_events(qt_application)


@pytest.mark.parametrize(
    (
        "target_kind",
        "pointer_delta",
        "expected_start_seconds",
        "expected_target_seconds",
    ),
    (
        ("sequence_start", -96, 0, 0),
        ("clip_edge", 96, 2, 3),
        ("content_eos", 196, 3, 4),
        ("playhead", 396, 5, 5),
    ),
)
def test_qquickview_adapter_snaps_body_move_to_visible_target(
    qt_application: object,
    target_kind: str,
    pointer_delta: int,
    expected_start_seconds: int,
    expected_target_seconds: int,
) -> None:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest
    from movix.core import Time
    from movix.ui import MoveClipIntent
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    # Wide enough that the far playhead snap target stays inside the real
    # editing canvas; a drop outside the window is not a drop lane.
    adapter.resize(800, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    projection = owner.projection
    assert projection is not None
    active_key = projection._resolve_visual_key("clip-video-left")
    active = next(
        card
        for card in envelope.snapshot.cards
        if card.visual_key == active_key
    )
    # A composite Clip is one card: there is no second Audio member card.
    assert active.visual_key == active_key
    x, y, width, height = adapter._card_window_geometry(active, envelope)
    point = QPointF(float(x + width / 2), float(y + height / 2))
    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.property("snapEnabled") is False
    _click_snap_toggle(adapter, qt_application)
    assert adapter.snap_enabled is True
    assert root.property("snapEnabled") is True
    emitted: list[MoveClipIntent] = []
    adapter.move_intent_created.connect(emitted.append)

    press_position = QPoint(round(point.x()), round(point.y()))
    release_position = QPoint(
        press_position.x() + pointer_delta,
        press_position.y(),
    )
    QTest.mousePress(
        adapter._quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        press_position,
    )
    _process_events(qt_application)
    state = adapter._pointer_state
    assert state is not None
    targets = adapter._visible_snap_targets(state, envelope)
    assert {
        target.content_x
        for target in targets
        if target.kind == "clip_edge"
    } == {Fraction(300), Fraction(400)}
    QTest.mouseMove(
        adapter._quick_view,
        release_position,
        delay=20,
    )
    _process_events(qt_application)

    feedback = root.property("snapFeedback")
    assert feedback["kind"] == target_kind
    assert feedback["time"] == f"{expected_target_seconds}s"
    assert root.property("renderedSnapFeedback") == (
        f"{target_kind}:{expected_target_seconds}s"
    )
    active_envelope = owner.envelope
    assert active_envelope is not None
    overlay = active_envelope.drag_overlay.clips[0]
    assert overlay.geometry.x == active.geometry.x + pointer_delta

    QTest.mouseRelease(
        adapter._quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        release_position,
    )
    _process_events(qt_application)
    assert len(emitted) == 1
    intent = emitted[0]
    assert isinstance(intent, MoveClipIntent)
    assert intent.target_track_id is None
    assert intent.new_start == Time.seconds(expected_start_seconds)
    assert root.property("snapFeedback") == {}
    assert not adapter.has_active_drag
    adapter.close()


def test_qquickview_adapter_snap_uses_screen_threshold_and_snap_off_regression(
    qt_application: object,
) -> None:
    from dataclasses import replace

    from PySide6.QtCore import QPointF
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_rendered_envelope()
    zoomed = owner.publish_viewport(
        replace(
            envelope.viewport,
            horizontal_scale=Fraction(2),
            logical_viewport_size=(Fraction(800), Fraction(360)),
        ),
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert zoomed is not None
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(800, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(zoomed)

    projection = owner.projection
    assert projection is not None
    active_key = projection._resolve_visual_key("clip-video-left")
    active = next(
        card
        for card in zoomed.snapshot.cards
        if card.visual_key == active_key
    )
    x, y, width, height = adapter._card_window_geometry(active, zoomed)
    point = QPointF(float(x + width / 2), float(y + height / 2))
    assert adapter.handle_mouse_press(point)
    state = adapter._pointer_state
    assert state is not None
    assert state.press_scale == Fraction(2)

    adapter.set_snap_enabled(True)
    snapped_delta, target = adapter._snap_move_delta(
        state,
        Fraction(96),
        zoomed,
    )
    assert snapped_delta == Fraction(100)
    assert target is not None and target.kind == "clip_edge"
    unsnapped_delta, target = adapter._snap_move_delta(
        state,
        Fraction(95),
        zoomed,
    )
    assert unsnapped_delta == Fraction(95)
    assert target is None

    adapter.set_snap_enabled(False)
    assert adapter.handle_mouse_move(QPointF(point.x() + 192, point.y()))
    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.property("snapEnabled") is False
    assert root.property("snapFeedback") == {}
    overlay = owner.envelope.drag_overlay.clips[0]
    assert overlay.geometry.x == active.geometry.x + Fraction(96)
    adapter.cancel_active_drag()
    adapter.close()


def test_qquickview_adapter_snap_feedback_clears_on_escape_and_stale(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtTest import QTest
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    _click_snap_toggle(adapter, qt_application)
    projection = owner.projection
    assert projection is not None
    active_key = projection._resolve_visual_key("clip-video-left")
    active = next(
        card for card in envelope.snapshot.cards if card.visual_key == active_key
    )
    x, y, width, height = adapter._card_window_geometry(active, envelope)
    point = QPointF(float(x + width / 2), float(y + height / 2))
    root = adapter._quick_view.rootObject()
    assert root is not None

    press_position = QPoint(round(point.x()), round(point.y()))
    feedback_position = QPoint(press_position.x() + 396, press_position.y())
    QTest.mousePress(
        adapter._quick_view,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        press_position,
    )
    QTest.mouseMove(
        adapter._quick_view,
        feedback_position,
        delay=20,
    )
    _process_events(qt_application)
    assert root.property("snapFeedback")["kind"] == "playhead"
    QTest.keyClick(
        adapter._quick_view,
        Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier,
    )
    _process_events(qt_application)
    assert root.property("snapFeedback") == {}

    assert adapter.handle_mouse_press(point)
    assert adapter.handle_mouse_move(QPointF(point.x() + 396, point.y()))
    resources = tuple(
        _make_timeline_resource_visual(
            visual.visual_key,
            token="match",
            status_text="Media verified",
        )
        for visual in envelope.snapshot.resource_visuals
    )
    stale = owner.publish_resource_visuals(
        resources,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert stale is not None
    assert adapter._set_render_envelope(stale)
    assert not adapter.has_active_drag
    assert root.property("snapFeedback") == {}
    assert adapter.handle_mouse_press(point)
    assert adapter.handle_mouse_move(QPointF(point.x() + 396, point.y()))
    assert root.property("snapFeedback")["kind"] == "playhead"
    adapter.cancel_active_drag()
    assert not adapter.has_active_drag
    assert root.property("snapFeedback") == {}
    adapter.close()


def _snap_trim_card(adapter: object, owner: object, clip_id: str):
    projection = owner.projection
    assert projection is not None
    envelope = owner.envelope
    assert envelope is not None
    visual_key = projection._resolve_visual_key(clip_id)
    card = next(
        item for item in envelope.snapshot.cards if item.visual_key == visual_key
    )
    return envelope, card


def _snap_trim_edge_point(
    adapter: object,
    envelope: object,
    card: object,
    edge: str,
):
    from PySide6.QtCore import QPointF

    x, y, width, height = adapter._card_window_geometry(card, envelope)
    if edge == "start":
        px = float(x) + 1.0
    else:
        px = float(x + width) - 1.0
    return QPointF(px, float(y + height / 2))


def test_qquickview_adapter_snap_targets_cover_all_five_p0_kinds(
    qt_application: object,
) -> None:
    from movix.core import Time
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_trim_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    adapter.set_snap_enabled(True)

    _, card = _snap_trim_card(adapter, owner, "clip-video-left")
    point = _snap_trim_edge_point(adapter, envelope, card, "end")
    assert adapter.handle_mouse_press(point)
    state = adapter._pointer_state
    assert state is not None
    targets = adapter._visible_snap_targets(state, envelope)
    kinds = {target.kind for target in targets}
    assert kinds == {
        "playhead",
        "sequence_start",
        "marker",
        "content_eos",
        "clip_edge",
    }
    marker = next(target for target in targets if target.kind == "marker")
    assert marker.time == Time.seconds(Fraction(38, 25))
    adapter.cancel_active_drag()
    assert not adapter.has_active_drag
    adapter.close()


@pytest.mark.parametrize(
    ("edge", "pointer_delta", "target_kind", "expected_seconds"),
    (
        ("start", -97, "sequence_start", Fraction(0)),
        ("start", 45, "marker", Fraction(38, 25)),
        ("end", -45, "marker", Fraction(38, 25)),
        ("end", 197, "clip_edge", Fraction(4)),
        ("end", 297, "content_eos", Fraction(5)),
        ("end", 147, "playhead", Fraction(88, 25)),
    ),
)
def test_qquickview_adapter_snaps_trim_edge_to_visible_target(
    qt_application: object,
    edge: str,
    pointer_delta: int,
    target_kind: str,
    expected_seconds: Fraction,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.core import Time
    from movix.ui import TrimClipEndIntent, TrimClipStartIntent
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_trim_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    adapter.set_snap_enabled(True)
    root = adapter._quick_view.rootObject()
    assert root is not None

    emitted: list[object] = []
    adapter.trim_start_intent_created.connect(emitted.append)
    adapter.trim_end_intent_created.connect(emitted.append)

    _, card = _snap_trim_card(adapter, owner, "clip-video-left")
    press = _snap_trim_edge_point(adapter, envelope, card, edge)
    assert adapter.handle_mouse_press(press)
    move = QPointF(press.x() + pointer_delta, press.y())
    assert adapter.handle_mouse_move(move)

    feedback = root.property("snapFeedback")
    assert feedback["active"] is True
    assert feedback["kind"] == target_kind
    assert feedback["edge"] == f"trim_{edge}"
    assert root.property("renderedSnapEdge") == f"trim_{edge}"
    overlay = owner.envelope.drag_overlay.clips[0]
    expected_x = expected_seconds * 100
    if edge == "start":
        assert overlay.geometry.x == expected_x
        assert overlay.geometry.width == card.geometry.width + (
            card.geometry.x - expected_x
        )
    else:
        assert overlay.geometry.x + overlay.geometry.width == expected_x

    assert adapter.handle_mouse_release(move) is not None
    _process_events(qt_application)
    assert len(emitted) == 1
    intent = emitted[0]
    if edge == "start":
        assert isinstance(intent, TrimClipStartIntent)
        assert intent.new_start == Time.seconds(expected_seconds)
    else:
        assert isinstance(intent, TrimClipEndIntent)
        assert intent.new_end == Time.seconds(expected_seconds)
    assert root.property("snapFeedback") == {}
    assert not adapter.has_active_drag
    adapter.close()


def test_qquickview_adapter_trim_snap_off_never_follows_target(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.core import Time
    from movix.ui import TrimClipEndIntent
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_trim_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    assert adapter.snap_enabled is False
    root = adapter._quick_view.rootObject()
    assert root is not None

    emitted: list[object] = []
    adapter.trim_end_intent_created.connect(emitted.append)
    _, card = _snap_trim_card(adapter, owner, "clip-video-left")
    press = _snap_trim_edge_point(adapter, envelope, card, "end")
    assert adapter.handle_mouse_press(press)
    move = QPointF(press.x() - 45, press.y())
    assert adapter.handle_mouse_move(move)
    assert root.property("snapFeedback") == {}
    overlay = owner.envelope.drag_overlay.clips[0]
    assert overlay.geometry.x + overlay.geometry.width == Fraction(155)
    assert adapter.handle_mouse_release(move) is not None
    _process_events(qt_application)
    assert len(emitted) == 1
    intent = emitted[0]
    assert isinstance(intent, TrimClipEndIntent)
    # Without snap the edge follows the pointer instead of the marker.
    assert intent.new_end != Time.seconds(Fraction(38, 25))
    adapter.close()


def test_qquickview_adapter_snap_modifier_inverts_and_releases(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from movix.core import Time
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_trim_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    root = adapter._quick_view.rootObject()
    assert root is not None
    _, card = _snap_trim_card(adapter, owner, "clip-video-left")
    press = _snap_trim_edge_point(adapter, envelope, card, "end")
    move = QPointF(press.x() - 45, press.y())

    # Snap off: holding the modifier inverts it on for this gesture only.
    QTest.keyPress(adapter, Qt.Key.Key_Alt)
    _process_events(qt_application)
    assert adapter.snap_inverted is True
    assert adapter.snap_enabled is False
    assert adapter._snap_active() is True
    assert adapter.handle_mouse_press(press)
    assert adapter.handle_mouse_move(move)
    assert root.property("snapFeedback")["kind"] == "marker"
    adapter.cancel_active_drag()
    assert adapter.snap_inverted is True
    assert adapter.snap_enabled is False

    QTest.keyRelease(adapter, Qt.Key.Key_Alt)
    _process_events(qt_application)
    assert adapter.snap_inverted is False
    assert adapter._snap_active() is False
    assert adapter.handle_mouse_press(press)
    assert adapter.handle_mouse_move(move)
    assert root.property("snapFeedback") == {}
    adapter.cancel_active_drag()

    # Snap on: holding the modifier inverts it off for this gesture only.
    adapter.set_snap_enabled(True)
    QTest.keyPress(adapter, Qt.Key.Key_Alt)
    _process_events(qt_application)
    assert adapter._snap_active() is False
    assert adapter.handle_mouse_press(press)
    assert adapter.handle_mouse_move(move)
    assert root.property("snapFeedback") == {}
    adapter.cancel_active_drag()

    QTest.keyRelease(adapter, Qt.Key.Key_Alt)
    _process_events(qt_application)
    assert adapter._snap_active() is True
    assert adapter.snap_enabled is True
    assert adapter.handle_mouse_press(press)
    assert adapter.handle_mouse_move(move)
    assert root.property("snapFeedback")["kind"] == "marker"
    adapter.cancel_active_drag()
    assert adapter.snap_enabled is True
    adapter.close()


def test_qquickview_adapter_trim_snap_noop_emits_no_intent(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_trim_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    adapter.set_snap_enabled(True)

    emitted: list[object] = []
    adapter.trim_start_intent_created.connect(emitted.append)
    adapter.trim_end_intent_created.connect(emitted.append)
    _, card = _snap_trim_card(adapter, owner, "clip-video-left")
    press = _snap_trim_edge_point(adapter, envelope, card, "start")
    # The start edge already sits on its own position and the pointer does not
    # move, so a snapped release must not create any transaction intent.
    assert adapter.handle_mouse_press(press)
    assert adapter.handle_mouse_move(QPointF(press.x(), press.y()))
    assert adapter.handle_mouse_release(QPointF(press.x(), press.y())) is None
    _process_events(qt_application)
    assert emitted == []
    assert not adapter.has_active_drag
    adapter.close()


def test_qquickview_adapter_trim_snap_feedback_clears_on_renderer_failure(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _snap_trim_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    adapter.set_snap_enabled(True)
    root = adapter._quick_view.rootObject()
    assert root is not None
    _, card = _snap_trim_card(adapter, owner, "clip-video-left")
    press = _snap_trim_edge_point(adapter, envelope, card, "end")
    assert adapter.handle_mouse_press(press)
    assert adapter.handle_mouse_move(QPointF(press.x() - 45, press.y()))
    assert root.property("snapFeedback")["kind"] == "marker"

    generation = adapter._renderer_generation
    adapter._mark_renderer_failure(
        "qml_load",
        generation=generation,
        unavailable=True,
    )
    _process_events(qt_application)
    assert adapter.snap_enabled is True
    assert adapter.snap_inverted is False
    assert adapter._snap_feedback is None
    assert not adapter.has_active_drag
    adapter.close()


def test_qquickview_adapter_blade_emits_typed_intent_and_clears_on_revoke(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    emitted: list[object] = []
    adapter.split_intent_created.connect(emitted.append)
    adapter.set_blade_enabled(True)
    assert adapter.blade_enabled is True

    card = envelope.snapshot.cards[0]
    left, top, width, height = adapter._card_window_geometry(card, envelope)
    press = QPointF(float(left + width / 2), float(top + height / 2))
    assert adapter.handle_mouse_press(press) is True
    assert adapter.has_active_blade is True
    assert adapter._blade_visual is not None

    # A renderer failure before release discards the armed razor with no intent.
    adapter._revoke_acceptance(clear_projection=True)
    _process_events(qt_application)
    assert adapter.has_active_blade is False
    assert adapter._blade_visual is None
    assert adapter.last_split_intent is None
    assert emitted == []
    adapter.close()


def _multi_companion_envelope():
    """Build V1 with two hidden linked audio companions A1 and A2."""

    from movix.core import Time, TimeRange, TrackKind
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )
    from tests.core.support import make_av_clip_scenario

    scenario = make_av_clip_scenario()
    audio_two = scenario.editor.add_track(
        track_id="track-a2",
        name="A2",
        kind=TrackKind.MEDIA,
    )
    scenario.editor.insert_av_clip(
        video_track_id=audio_two.id,
        audio_track_id=audio_two.id,
        asset_id=scenario.asset.id,
        video_stream_id="video-0",
        audio_stream_id="audio-0",
        at=Time.seconds(6),
        asset_source_range=TimeRange(Time.seconds(2), Time.seconds(2)),
        video_clip_id="clip-video-right",
        audio_clip_id="clip-audio-right",
        link_id="link-right",
    )
    scenario.editor.set_track_locked(audio_two.id, True)
    view_model = TimelineViewModel.from_timeline(
        scenario.editor.timeline,
        edit_rate=scenario.project.sequence.program_settings.edit_rate,
    )
    owner = _TimelineRenderProjectionOwner(
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
    )
    envelope = owner.publish_view_model(
        view_model,
        tab_id="tab-quick",
        session_id="session-quick",
        runtime_id="runtime-quick",
        runtime_generation=0,
        tab_revision=0,
        session_revision=0,
        project_revision=0,
        runtime_revision=0,
        selection_correlation="selection-quick",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    return owner, envelope


def test_qquickview_adapter_blade_release_emits_one_split_intent(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui import SplitClipIntent
    from movix.ui.qt._timeline_quick_adapter import (
        _BladeSplitRequest,
        _TimelineQuickAdapter,
    )

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    emitted: list[object] = []
    adapter.split_intent_created.connect(emitted.append)
    adapter.set_blade_enabled(True)
    card = envelope.snapshot.cards[0]
    left, top, width, height = adapter._card_window_geometry(card, envelope)
    press = QPointF(float(left + width / 2), float(top + height / 2))
    assert adapter.handle_mouse_press(press) is True
    released = adapter.handle_mouse_release(press)
    assert isinstance(released, _BladeSplitRequest)
    assert isinstance(released.intent, SplitClipIntent)
    assert released.correlation == adapter.last_blade_request.correlation
    assert adapter.last_split_intent == released.intent
    assert adapter.take_split_intent() == released.intent
    assert adapter.last_split_intent is None
    assert emitted == [released]
    adapter.close()


def test_qquickview_adapter_blade_correlation_invalidated_by_new_revision(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    emitted: list[object] = []
    adapter.split_intent_created.connect(emitted.append)
    adapter.set_blade_enabled(True)
    card = envelope.snapshot.cards[0]
    left, top, width, height = adapter._card_window_geometry(card, envelope)
    press = QPointF(float(left + width / 2), float(top + height / 2))
    assert adapter.handle_mouse_press(press) is True
    correlation = adapter._blade_pending.correlation

    # A newer Project revision republishes the same card under a stale
    # correlation; the release must not create an intent.
    stale = owner.publish_selection(
        tab_id=correlation.tab_id,
        session_id=correlation.session_id,
        runtime_id=correlation.runtime_id,
        runtime_generation=correlation.runtime_generation,
        tab_revision=correlation.tab_revision,
        session_revision=correlation.session_revision + 1,
        project_revision=correlation.project_revision + 1,
        runtime_revision=correlation.runtime_revision + 1,
        selection_correlation=envelope.selection_correlation,
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert stale is not None
    assert adapter._set_render_envelope(stale)
    assert adapter.handle_mouse_release(press) is None
    assert adapter.has_active_blade is False
    assert adapter.last_split_intent is None
    assert emitted == []
    adapter.close()


def test_qquickview_adapter_blade_resolves_each_member_track_lock(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _multi_companion_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    adapter.set_blade_enabled(True)

    projection = owner.projection
    assert projection is not None
    # A1 is unlocked while A2 is locked; the second companion card must be a
    # razor no-op even though it is not the first companion track.
    first_card = next(
        card
        for card in envelope.snapshot.cards
        if card.visual_key
        == projection._resolve_visual_key("clip-video-left")
    )
    second_card = next(
        card
        for card in envelope.snapshot.cards
        if card.visual_key
        == projection._resolve_visual_key("clip-video-right")
    )
    assert adapter._card_tracks_locked(envelope, first_card) is False
    assert adapter._card_tracks_locked(envelope, second_card) is True

    emitted: list[object] = []
    adapter.split_intent_created.connect(emitted.append)

    def press_card(card: object) -> None:
        left, top, width, height = adapter._card_window_geometry(card, envelope)
        adapter.handle_mouse_press(
            QPointF(float(left + width / 2), float(top + height / 2))
        )

    press_card(second_card)
    assert adapter.has_active_blade is False
    assert adapter.handle_mouse_release(
        QPointF(0.0, 0.0)
    ) is None
    press_card(first_card)
    assert adapter.has_active_blade is True
    adapter._cancel_blade_gesture()
    assert emitted == []
    adapter.close()


def test_qquickview_adapter_esc_and_revoke_discard_late_release(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QKeyEvent
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    card = envelope.snapshot.cards[0]
    center_y = float(card.geometry.y + card.geometry.height / 2)
    emitted: list[object] = []
    adapter.move_intent_created.connect(emitted.append)
    adapter.trim_start_intent_created.connect(emitted.append)
    adapter.trim_end_intent_created.connect(emitted.append)
    assert adapter.handle_mouse_press(
        QPointF(TIMELINE_GUTTER_WIDTH + 120, center_y)
    )
    assert adapter.handle_mouse_move(
        QPointF(TIMELINE_GUTTER_WIDTH + 145, center_y)
    )
    key_event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_Escape,
        Qt.KeyboardModifier.NoModifier,
    )
    adapter.keyPressEvent(key_event)
    assert key_event.isAccepted()
    assert adapter._pointer_state is None
    assert adapter._pointer_capture_active is False
    assert emitted == []
    assert adapter.handle_mouse_release(
        QPointF(TIMELINE_GUTTER_WIDTH + 145, center_y)
    ) is None

    assert adapter.handle_mouse_press(
        QPointF(TIMELINE_GUTTER_WIDTH + 120, center_y)
    )
    assert adapter.handle_mouse_move(
        QPointF(TIMELINE_GUTTER_WIDTH + 150, center_y)
    )
    old_generation = adapter._renderer_generation
    old_frame_token = adapter._pending_frame_token
    adapter._revoke_acceptance(clear_projection=True)
    assert adapter._pointer_state is None
    assert adapter._pointer_capture_active is False
    assert adapter.handle_mouse_release(
        QPointF(TIMELINE_GUTTER_WIDTH + 150, center_y)
    ) is None
    if old_frame_token is not None:
        adapter._on_after_frame_end(old_generation)
        adapter._on_frame_watchdog(old_frame_token)
    assert emitted == []
    assert adapter._accepted_envelope is None
    adapter.close()


def test_qquickview_adapter_discards_external_overlay_when_owner_revision_changes(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui.viewmodel._timeline_render_projection import (
        _make_timeline_resource_visual,
    )
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    card = envelope.snapshot.cards[0]
    center_y = float(card.geometry.y + card.geometry.height / 2)
    assert adapter.handle_mouse_press(
        QPointF(TIMELINE_GUTTER_WIDTH + 120, center_y)
    )
    assert adapter.handle_mouse_move(
        QPointF(TIMELINE_GUTTER_WIDTH + 145, center_y)
    )
    assert adapter._accepted_envelope is not None
    assert adapter._accepted_envelope.drag_overlay.clips

    resources = tuple(
        _make_timeline_resource_visual(
            visual.visual_key,
            token="match",
            status_text="Media verified",
        )
        for visual in envelope.snapshot.resource_visuals
    )
    newer = owner.publish_resource_visuals(
        resources,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert newer is not None
    assert newer.drag_overlay.clips
    assert adapter._set_render_envelope(newer)
    assert adapter._pointer_state is None
    assert adapter._accepted_envelope is not None
    assert not adapter._accepted_envelope.drag_overlay.clips
    assert adapter.handle_mouse_release(
        QPointF(TIMELINE_GUTTER_WIDTH + 145, center_y)
    ) is None
    adapter.close()


def test_qquickview_adapter_viewport_proposal_is_current_tab_gated(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QSize
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportProposal,
    )
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(QSize(256, 100))
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    proposals: list[_TimelineViewportProposal] = []
    adapter.viewport_proposal.connect(proposals.append)
    assert adapter._request_viewport_proposal()
    proposal = proposals[-1]
    assert proposal.tab_id == "tab-quick"
    assert adapter._scrollbar_layout is not None
    assert proposal.payload.logical_viewport_size == tuple(
        Fraction(value) for value in adapter._scrollbar_layout.inner_size
    )
    assert owner.publish_viewport(
        proposal.payload,
        tab_id=proposal.tab_id,
        session_id=proposal.session_id,
        runtime_id=proposal.runtime_id,
        runtime_generation=proposal.runtime_generation,
        current_tab_id="tab-other",
        base_viewport_revision=proposal.base_viewport_revision,
        expected_renderer_epoch=proposal.renderer_epoch,
        expected_render_generation=proposal.render_generation,
    ) is None
    accepted = owner.publish_viewport(
        proposal.payload,
        tab_id=proposal.tab_id,
        session_id=proposal.session_id,
        runtime_id=proposal.runtime_id,
        runtime_generation=proposal.runtime_generation,
        current_tab_id=proposal.tab_id,
        base_viewport_revision=proposal.base_viewport_revision,
        expected_renderer_epoch=proposal.renderer_epoch,
        expected_render_generation=proposal.render_generation,
    )
    assert accepted is not None
    assert adapter._set_render_envelope(accepted)

    proposals.clear()
    assert adapter._propose_horizontal_scale(
        2,
        anchor_x=TIMELINE_GUTTER_WIDTH + 40,
    )
    zoom = proposals[-1]
    assert zoom.payload.horizontal_scale == 2
    assert zoom.payload.offset_x == 4
    adapter._schedule_viewport_proposal()
    late_token = (
        adapter._renderer_generation,
        adapter._acceptance_generation,
        adapter._viewport_schedule_serial,
    )
    adapter._revoke_acceptance(clear_projection=True)
    adapter._emit_scheduled_viewport(late_token)
    assert len(proposals) == 1
    adapter.close()


def test_qquickview_adapter_initial_layout_accepts_framing_and_retries_stale(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui.qt._timeline_quick_adapter import (
        _FIT_PADDING,
        _TimelineQuickAdapter,
    )

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    try:
        proposals: list[object] = []
        adapter.viewport_proposal.connect(proposals.append)
        adapter.resize(640, 360)
        adapter.show()
        _process_events(qt_application)

        assert proposals
        initial = proposals[-1]
        assert initial.payload.framing_inset_x == _FIT_PADDING
        assert adapter._initial_framing_pending
        assert owner.viewport_revision == envelope.viewport_revision

        assert owner.publish_viewport(
            initial.payload,
            tab_id=initial.tab_id,
            session_id=initial.session_id,
            runtime_id=initial.runtime_id,
            runtime_generation=initial.runtime_generation,
            current_tab_id="tab-other",
            base_viewport_revision=initial.base_viewport_revision,
            expected_renderer_epoch=initial.renderer_epoch,
            expected_render_generation=initial.render_generation,
        ) is None
        assert adapter._initial_framing_pending

        proposals.clear()
        assert adapter._request_viewport_proposal()
        retry = proposals[-1]
        assert retry.payload.framing_inset_x == _FIT_PADDING
        accepted = _accept_viewport_proposal(owner, adapter, retry)
        assert accepted.viewport.framing_inset_x == _FIT_PADDING
        assert not adapter._initial_framing_pending

        root = adapter._quick_view.rootObject()
        assert root is not None
        assert root.property("renderedViewportFramingInsetX") == 32.0
        card = accepted.snapshot.cards[0]
        left, top, _width, height = adapter._card_window_geometry(
            card,
            accepted,
        )
        assert left == TIMELINE_GUTTER_WIDTH + _FIT_PADDING
        assert adapter._hit_test_at(
            QPointF(float(left + 1), float(top + height / 2)),
            accepted,
        ) is not None

        proposals.clear()
        assert adapter._propose_horizontal_scale(
            2,
            anchor_x=TIMELINE_GUTTER_WIDTH + 100,
        )
        assert proposals[-1].payload.framing_inset_x == _FIT_PADDING
        proposals.clear()
        assert adapter.fit_sequence()
        assert proposals[-1].payload.framing_inset_x == _FIT_PADDING
        proposals.clear()
        assert adapter.fit_selection()
        assert proposals[-1].payload.framing_inset_x == _FIT_PADDING
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_adapter_recomputes_horizon_after_viewport_actions(
    qt_application: object,
) -> None:
    from PySide6.QtCore import (
        Q_ARG,
        QMetaObject,
        QObject,
        Q_RETURN_ARG,
        QSize,
        Qt,
    )
    from PySide6.QtQuick import QQuickItem

    owner, adapter, _proposals, _accept = _ready_scrollbar_adapter(
        qt_application,
    )

    def settle() -> None:
        _process_events(qt_application)

    def assert_horizon(expected_bar_set: tuple[bool, bool]):
        envelope = owner.envelope
        assert envelope is not None
        visible = envelope.viewport_visual.visible_scene_geometry
        presentation_width = visible.width + (
            envelope.viewport_visual.framing_inset_x
            / envelope.viewport_visual.scale_x
        )
        expected_width = max(
            envelope.snapshot.content_width + Fraction(TIMELINE_GUTTER_WIDTH),
            Fraction(TIMELINE_GUTTER_WIDTH) + visible.x + presentation_width,
        )
        assert envelope.snapshot.ruler.geometry.width == expected_width
        assert envelope.snapshot.tracks
        assert all(
            track.geometry.width == envelope.snapshot.ruler.geometry.width
            for track in envelope.snapshot.tracks
        )
        layout = adapter._scrollbar_layout
        assert layout is not None
        assert layout.visible_bar_set == expected_bar_set
        assert layout.horizontal_max_offset == max(
            Fraction(0),
            layout.navigation_end_scene_x - visible.width,
        )
        quick_view = adapter._quick_view
        assert quick_view is not None
        root = quick_view.rootObject()
        assert root is not None
        body_viewport = root.findChild(QObject, "timelineBodyViewport")
        ruler_layer = root.findChild(QObject, "timelineRulerLayer")
        ruler_content = root.findChild(QObject, "timelineRulerContent")
        scene = root.findChild(QObject, "timelineLayer")
        lanes = root.findChild(QObject, "timelineTrackLanes")
        assert body_viewport is not None
        assert ruler_layer is not None
        assert ruler_content is not None
        assert scene is not None
        assert lanes is not None
        lane = QMetaObject.invokeMethod(
            lanes,
            "itemAt",
            Qt.ConnectionType.DirectConnection,
            Q_RETURN_ARG(QQuickItem),
            Q_ARG(int, 0),
        )
        assert lane is not None
        assert (
            ruler_content.x() + ruler_content.width()
            >= ruler_layer.width() - 1e-6
        )
        assert (
            scene.x() + lane.width() >= body_viewport.width() - 1e-6
        )
        assert max(
            ruler_content.x()
            + float(tick.geometry.x)
            * float(envelope.viewport.horizontal_scale)
            for tick in envelope.snapshot.ticks
        ) >= ruler_content.x() + ruler_content.width() - 1e-6
        assert tuple(
            Fraction(value) for value in envelope.viewport.logical_viewport_size
        ) == tuple(Fraction(value) for value in layout.inner_size)
        assert root.width() == pytest.approx(
            float(envelope.viewport.logical_width)
        )
        assert root.height() == pytest.approx(
            float(envelope.viewport.logical_height)
        )
        assert adapter._container is not None
        assert adapter._container.size().toTuple() == layout.inner_size
        assert quick_view.size().toTuple() == layout.inner_size
        return envelope

    try:
        initial = assert_horizon((True, True))

        adapter.resize(QSize(640, 360))
        settle()
        resized = assert_horizon((False, False))
        assert resized.viewport.logical_width > initial.viewport.logical_width

        assert adapter._propose_horizontal_scale(
            Fraction(4),
            requires_focus=False,
        )
        settle()
        zoomed = assert_horizon((True, False))

        horizontal = adapter._horizontal_scrollbar
        horizontal.setValue(horizontal.maximum())
        settle()
        scrolled = assert_horizon((True, False))
        assert scrolled.viewport.offset_x >= zoomed.viewport.offset_x

        assert adapter.fit_sequence()
        settle()
        assert_horizon((False, False))

        assert adapter.fit_selection()
        settle()
        assert_horizon((False, False))
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_adapter_owns_stable_two_axis_scrollbars(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QApplication, QScrollBar
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    try:
        adapter.resize(QSize(256, 100))
        adapter.show()
        _process_events(qt_application)
        assert adapter._set_render_envelope(envelope)
        _process_events(qt_application)

        horizontal = adapter._horizontal_scrollbar
        vertical = adapter._vertical_scrollbar
        layout = adapter._scrollbar_layout
        assert isinstance(horizontal, QScrollBar)
        assert isinstance(vertical, QScrollBar)
        assert layout is not None
        assert layout.visible_bar_set == (True, True)
        assert horizontal.isVisible() and horizontal.isEnabled()
        assert vertical.isVisible() and vertical.isEnabled()
        assert horizontal.geometry().getRect() == (
            0,
            layout.inner_height,
            layout.inner_width,
            layout.horizontal_extent,
        )
        assert vertical.geometry().getRect() == (
            layout.inner_width,
            0,
            layout.vertical_extent,
            layout.inner_height,
        )
        assert adapter._container is not None
        assert adapter._container.size().toTuple() == layout.inner_size
        assert horizontal.maximum() > horizontal.minimum()
        assert vertical.maximum() > vertical.minimum()

        accepted_proposals: list[object] = []

        def accept(proposal: object) -> None:
            accepted_proposals.append(proposal)
            _accept_viewport_proposal(owner, adapter, proposal)

        adapter.viewport_proposal.connect(accept)
        horizontal.setValue(horizontal.maximum())
        assert accepted_proposals
        accepted = adapter._accepted_envelope
        assert accepted is not None
        assert accepted.viewport.offset_x == layout.horizontal_max_offset
        assert accepted.viewport.logical_viewport_size == tuple(
            Fraction(value) for value in layout.inner_size
        )
        assert horizontal.value() == horizontal.maximum()

        vertical.setValue(vertical.maximum())
        accepted = adapter._accepted_envelope
        assert accepted is not None
        assert accepted.viewport.offset_y == layout.vertical_max_offset
        assert vertical.value() == vertical.maximum()
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_adapter_restores_rejected_scrollbar_value_immediately(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QSize
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    try:
        adapter.resize(QSize(256, 100))
        adapter.show()
        _process_events(qt_application)
        assert adapter._set_render_envelope(envelope)
        _process_events(qt_application)
        horizontal = adapter._horizontal_scrollbar
        previous_value = horizontal.value()

        def reject_as_stale(proposal: object) -> None:
            owner.publish_viewport(
                proposal.payload,
                tab_id=proposal.tab_id,
                session_id=proposal.session_id,
                runtime_id=proposal.runtime_id,
                runtime_generation=proposal.runtime_generation,
                current_tab_id="tab-other",
                base_viewport_revision=proposal.base_viewport_revision,
                expected_renderer_epoch=proposal.renderer_epoch,
                expected_render_generation=proposal.render_generation,
            )

        adapter.viewport_proposal.connect(reject_as_stale)
        horizontal.setValue(horizontal.maximum())
        assert horizontal.value() == previous_value
        assert adapter._accepted_envelope is envelope
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_adapter_endpoint_single_step_add_extends_tail_once_per_press(
    qt_application: object,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QAbstractSlider, QStyle

    owner, adapter, proposals, _accept = _ready_scrollbar_adapter(
        qt_application
    )
    try:
        horizontal = adapter._horizontal_scrollbar
        layout = adapter._scrollbar_layout
        assert layout is not None
        horizontal.setValue(horizontal.maximum())
        proposals.clear()
        before = adapter._accepted_envelope
        before_tail = adapter.navigation_tail_high_water
        before_revision = owner.viewport_revision
        assert before is not None
        assert before.viewport.offset_x == layout.horizontal_max_offset

        actions: list[object] = []
        horizontal.actionTriggered.connect(actions.append)
        single_step_add = (
            QAbstractSlider.SliderAction.SliderSingleStepAdd
        )
        press_position = _scrollbar_subcontrol_center(
            horizontal,
            QStyle.SubControl.SC_ScrollBarAddLine,
        )
        QTest.mousePress(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=press_position,
        )
        assert adapter._scrollbar_pointer_axis == "horizontal"
        assert actions == [single_step_add.value]
        assert len(proposals) == 1
        after = adapter._accepted_envelope
        after_tail = adapter.navigation_tail_high_water
        assert after is not None
        assert after_tail is not None
        assert before_tail is not None
        assert after_tail > before_tail
        assert after.viewport.offset_x > before.viewport.offset_x
        assert owner.viewport_revision == before_revision + 1
        QTest.mouseRelease(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=press_position,
        )
        assert adapter._scrollbar_pointer_axis is None

        focus_widget = QApplication.focusWidget()
        focus_owners = []
        while focus_widget is not None:
            focus_owners.append(focus_widget)
            focus_widget = focus_widget.parentWidget()
        assert adapter in focus_owners

        horizontal.setValue(horizontal.maximum())
        proposals.clear()
        second_before = adapter._accepted_envelope
        second_before_tail = adapter.navigation_tail_high_water
        assert second_before is not None
        assert second_before_tail == after_tail
        second_position = _scrollbar_subcontrol_center(
            horizontal,
            QStyle.SubControl.SC_ScrollBarAddLine,
        )
        QTest.mousePress(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=second_position,
        )
        QTest.mouseRelease(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=second_position,
        )
        assert actions[-1] == single_step_add.value
        assert len(proposals) == 1
        second_after = adapter._accepted_envelope
        second_after_tail = adapter.navigation_tail_high_water
        assert second_after is not None
        assert second_after_tail is not None
        assert second_after_tail > second_before_tail
        assert second_after.viewport.offset_x > second_before.viewport.offset_x
        assert adapter._scrollbar_pointer_axis is None
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_adapter_endpoint_single_step_add_autorepeat_extends_once(
    qt_application: object,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractSlider, QStyle

    _owner, adapter, _proposals, _accept = _ready_scrollbar_adapter(
        qt_application
    )
    try:
        horizontal = adapter._horizontal_scrollbar
        horizontal.setValue(horizontal.maximum())
        before_tail = adapter.navigation_tail_high_water
        assert before_tail is not None
        single_step_add = (
            QAbstractSlider.SliderAction.SliderSingleStepAdd
        )
        actions: list[object] = []
        tail_observations: list[object] = []

        def observe_action(action: object) -> None:
            if action == single_step_add.value:
                actions.append(action)
                tail_observations.append(
                    adapter.navigation_tail_high_water
                )

        horizontal.actionTriggered.connect(observe_action)
        press_position = _scrollbar_subcontrol_center(
            horizontal,
            QStyle.SubControl.SC_ScrollBarAddLine,
        )
        QTest.mousePress(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=press_position,
        )
        horizontal.setRepeatAction(
            single_step_add,
            thresholdTime=60,
            repeatTime=20,
        )
        QTest.qWait(260)
        QTest.mouseRelease(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=press_position,
        )
        _process_events(qt_application)

        assert len(actions) >= 2
        extended_tails = {
            tail
            for tail in tail_observations
            if tail is not None and tail > before_tail
        }
        assert len(extended_tails) == 1
        assert adapter.navigation_tail_high_water is not None
        assert adapter.navigation_tail_high_water > before_tail
        assert adapter._scrollbar_pointer_axis is None
        assert not adapter._scrollbar_tail_extension_consumed
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_adapter_scrollbar_page_step_add_is_normal_page_step(
    qt_application: object,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractSlider, QStyle

    owner, adapter, proposals, _accept = _ready_scrollbar_adapter(
        qt_application
    )
    try:
        horizontal = adapter._horizontal_scrollbar
        assert horizontal.value() == horizontal.minimum()
        before = adapter._accepted_envelope
        before_tail = adapter.navigation_tail_high_water
        before_revision = owner.viewport_revision
        assert before is not None
        assert before_tail is not None

        actions: list[object] = []
        horizontal.actionTriggered.connect(actions.append)
        page_step_add = QAbstractSlider.SliderAction.SliderPageStepAdd
        press_position = _scrollbar_subcontrol_center(
            horizontal,
            QStyle.SubControl.SC_ScrollBarAddPage,
        )
        QTest.mousePress(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=press_position,
        )
        QTest.mouseRelease(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=press_position,
        )

        after = adapter._accepted_envelope
        assert actions[-1] == page_step_add.value
        assert len(proposals) == 1
        assert after is not None
        assert after.viewport.offset_x > before.viewport.offset_x
        assert adapter.navigation_tail_high_water == before_tail
        assert owner.viewport_revision == before_revision + 1
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_adapter_non_forward_scrollbar_actions_do_not_extend_tail(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QAbstractSlider, QStyle

    owner, adapter, _proposals, accept = _ready_scrollbar_adapter(
        qt_application
    )
    try:
        horizontal = adapter._horizontal_scrollbar
        vertical = adapter._vertical_scrollbar
        before_tail = adapter.navigation_tail_high_water
        assert before_tail is not None

        actions: list[object] = []
        horizontal.actionTriggered.connect(actions.append)
        vertical.actionTriggered.connect(actions.append)

        vertical_position = _scrollbar_subcontrol_center(
            vertical,
            QStyle.SubControl.SC_ScrollBarAddLine,
        )
        QTest.mousePress(
            vertical,
            Qt.MouseButton.LeftButton,
            pos=vertical_position,
        )
        QTest.mouseRelease(
            vertical,
            Qt.MouseButton.LeftButton,
            pos=vertical_position,
        )
        assert actions[-1] == (
            QAbstractSlider.SliderAction.SliderSingleStepAdd.value
        )
        assert adapter.navigation_tail_high_water == before_tail

        horizontal.setValue(horizontal.maximum())
        backward_position = _scrollbar_subcontrol_center(
            horizontal,
            QStyle.SubControl.SC_ScrollBarSubLine,
        )
        QTest.mousePress(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=backward_position,
        )
        QTest.mouseRelease(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=backward_position,
        )
        assert actions[-1] == (
            QAbstractSlider.SliderAction.SliderSingleStepSub.value
        )
        assert adapter.navigation_tail_high_water == before_tail

        horizontal.setValue(horizontal.maximum())
        slider_position = _scrollbar_subcontrol_center(
            horizontal,
            QStyle.SubControl.SC_ScrollBarSlider,
        )
        drag_position = QPoint(slider_position.x() - 20, slider_position.y())
        QTest.mousePress(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=slider_position,
        )
        QTest.mouseMove(horizontal, drag_position, delay=20)
        QTest.mouseRelease(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=drag_position,
        )
        assert QAbstractSlider.SliderAction.SliderMove.value in actions
        assert adapter.navigation_tail_high_water == before_tail

        horizontal.setValue(horizontal.maximum())
        adapter.viewport_proposal.disconnect(accept)
        horizontal.triggerAction(
            QAbstractSlider.SliderAction.SliderSingleStepAdd
        )
        assert adapter.navigation_tail_high_water == before_tail
    finally:
        adapter.close()
        _process_events(qt_application)


@pytest.mark.parametrize("rejection", ["stale", "revoke"])
def test_qquickview_adapter_endpoint_single_step_add_rejection_rolls_back(
    qt_application: object,
    rejection: str,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QStyle

    owner, adapter, proposals, accept = _ready_scrollbar_adapter(
        qt_application
    )
    try:
        horizontal = adapter._horizontal_scrollbar
        horizontal.setValue(horizontal.maximum())
        proposals.clear()
        previous_adapter_envelope = adapter._accepted_envelope
        previous_owner_envelope = owner.envelope
        previous_high_water = adapter.navigation_tail_high_water
        previous_revision = owner.viewport_revision
        previous_value = horizontal.value()
        previous_feedback = adapter.last_viewport_feedback
        assert previous_adapter_envelope is not None
        assert previous_owner_envelope is not None

        adapter.viewport_proposal.disconnect(accept)

        def reject(proposal: object) -> None:
            proposals.append(proposal)
            if rejection == "revoke":
                adapter._revoke_acceptance(clear_projection=True)
                return
            assert owner.publish_viewport(
                proposal.payload,
                tab_id=proposal.tab_id,
                session_id=proposal.session_id,
                runtime_id=proposal.runtime_id,
                runtime_generation=proposal.runtime_generation,
                current_tab_id="tab-other",
                base_viewport_revision=proposal.base_viewport_revision,
                expected_renderer_epoch=proposal.renderer_epoch,
                expected_render_generation=proposal.render_generation,
            ) is None

        adapter.viewport_proposal.connect(reject)
        press_position = _scrollbar_subcontrol_center(
            horizontal,
            QStyle.SubControl.SC_ScrollBarAddLine,
        )
        QTest.mousePress(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=press_position,
        )
        assert len(proposals) == 1
        assert adapter.navigation_tail_high_water == previous_high_water
        assert adapter._pending_navigation_tail_high_water is None
        assert adapter.last_viewport_feedback == previous_feedback
        assert owner.viewport_revision == previous_revision
        assert owner.envelope is previous_owner_envelope
        QTest.mouseRelease(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=press_position,
        )

        assert len(proposals) == 1
        assert adapter.navigation_tail_high_water == previous_high_water
        assert adapter._pending_navigation_tail_high_water is None
        assert adapter.last_viewport_feedback == previous_feedback
        assert owner.viewport_revision == previous_revision
        assert owner.envelope is previous_owner_envelope
        assert owner.envelope.selection_visual == (
            previous_owner_envelope.selection_visual
        )
        if rejection == "stale":
            assert adapter._accepted_envelope is previous_adapter_envelope
            assert horizontal.value() == previous_value
        else:
            assert adapter._accepted_envelope is None
            assert adapter._scrollbar_layout is None
            assert horizontal.isHidden()
            assert not horizontal.isEnabled()
        assert adapter._scrollbar_pointer_axis is None
        assert not adapter._scrollbar_tail_extension_consumed
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_leaf_keeps_ruler_fixed_while_body_scrolls(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QObject, QSize, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    try:
        adapter.resize(QSize(256, 100))
        adapter.show()
        _process_events(qt_application)
        assert adapter._set_render_envelope(envelope)
        _process_events(qt_application)

        def accept(proposal: object) -> None:
            _accept_viewport_proposal(owner, adapter, proposal)

        adapter.viewport_proposal.connect(accept)
        assert adapter._request_viewport_proposal()
        _process_events(qt_application)
        root = adapter._quick_view.rootObject()
        assert root is not None
        body = root.findChild(QObject, "timelineBodyViewport")
        layer = root.findChild(QObject, "timelineLayer")
        assert body is not None
        assert layer is not None
        assert body.height() == 54.0
        # The scene layer is the content minus the ruler, which now includes the
        # reserved new-Track band above the video band (``TE-REQ-156``).
        assert layer.height() == 92.0
        assert root.property("renderedRulerY") == 0.0
        assert root.property("renderedBodyY") == 32.0
        assert root.property("renderedBodyHeight") == 54.0

        horizontal = adapter._horizontal_scrollbar
        vertical = adapter._vertical_scrollbar
        QTest.mousePress(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=horizontal.rect().center(),
        )
        focus_widget = QApplication.focusWidget()
        focus_owners = []
        while focus_widget is not None:
            focus_owners.append(focus_widget)
            focus_widget = focus_widget.parentWidget()
        assert adapter in focus_owners
        QTest.mouseRelease(
            horizontal,
            Qt.MouseButton.LeftButton,
            pos=horizontal.rect().center(),
        )

        horizontal.setValue(horizontal.maximum())
        vertical.setValue(vertical.maximum())
        _process_events(qt_application)
        assert root.property("renderedRulerY") == 0.0
        accepted = adapter._accepted_envelope
        assert accepted is not None
        expected_content_origin = (
            TIMELINE_GUTTER_WIDTH + accepted.viewport.framing_inset_x
        )
        expected_ruler_x = (
            expected_content_origin
            - accepted.viewport.offset_x * accepted.viewport.horizontal_scale
        )
        assert root.property("renderedRulerScrollX") == pytest.approx(
            float(expected_ruler_x)
        )
        assert root.property("renderedBodyY") == 32.0
        # The scene layer follows the accepted vertical offset exactly; the
        # content bottom now includes the reserved new-Track band above the
        # video band (``TE-REQ-156``).
        assert root.property("renderedBodyScrollY") == pytest.approx(
            -float(accepted.viewport.offset_y)
        )
    finally:
        adapter.close()
        _process_events(qt_application)


@pytest.mark.parametrize(
    "scale",
    (
        pytest.param(Fraction(1, 2), id="manual-min"),
        pytest.param(Fraction(1), id="default"),
        pytest.param(Fraction(2), id="manual-zoom"),
        pytest.param(Fraction(16), id="manual-max"),
        pytest.param(Fraction(36, 125), id="route2-fit-below-min"),
        pytest.param(Fraction(288, 5), id="route2-fit-above-max"),
    ),
)
def test_qquickview_leaf_keeps_playhead_geometry_logical_across_zoom_and_fit(
    qt_application: object,
    scale: Fraction,
) -> None:
    from PySide6.QtCore import QObject, QSize
    from movix.core import Time, TimeRange
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
    )

    owner, envelope = _rendered_envelope(playhead=Time.seconds(1))
    adapter = _TimelineQuickAdapter(owner)
    try:
        adapter.resize(QSize(640, 360))
        adapter.show()
        _process_events(qt_application)
        assert adapter._set_render_envelope(envelope)

        framing_inset = Fraction(32)
        target_window_x = Fraction(TIMELINE_GUTTER_WIDTH + 56)
        playhead_x = envelope.snapshot.playhead.line_geometry.x
        content_origin = Fraction(TIMELINE_GUTTER_WIDTH) + framing_inset
        offset_x = playhead_x - (target_window_x - content_origin) / scale
        assert offset_x > 0
        payload = _TimelineViewportPayload(
            horizontal_scale=scale,
            offset=(offset_x, Fraction(0)),
            logical_viewport_size=(Fraction(640), Fraction(360)),
            normalized_dpr=Fraction(2),
            visible_time_range=TimeRange(Time.zero(), Time.seconds(10)),
            framing_inset_x=framing_inset,
        )
        accepted = owner.publish_viewport(
            payload,
            tab_id=envelope.tab_id,
            session_id=envelope.session_id,
            runtime_id=envelope.runtime_id,
            runtime_generation=envelope.runtime_generation,
            current_tab_id=envelope.tab_id,
            base_viewport_revision=envelope.viewport_revision,
            expected_renderer_epoch=owner.renderer_epoch,
            expected_render_generation=owner.render_generation,
        )
        assert accepted is not None
        assert adapter._set_render_envelope(accepted)
        _process_events(qt_application)

        root = adapter._quick_view.rootObject()
        assert root is not None
        line = root.findChild(QObject, "timelinePlayheadLine")
        handle = root.findChild(QObject, "timelinePlayheadHandle")
        scene = root.findChild(QObject, "timelineLayer")
        ruler_content = root.findChild(QObject, "timelineRulerContent")
        ruler_layer = root.findChild(QObject, "timelineRulerLayer")
        assert line is not None
        assert handle is not None
        assert scene is not None
        assert ruler_content is not None
        assert ruler_layer is not None

        mapped_x = float(playhead_x * scale)
        parent_x = float(
            content_origin
            - accepted.viewport.offset_x * accepted.viewport.horizontal_scale
        )
        expected_window_x = float(target_window_x)
        assert root.property("renderedViewportScale") == pytest.approx(
            float(scale)
        )
        assert root.property("renderedViewportFramingInsetX") == 32.0
        assert root.property("renderedViewportDpr") == 2.0
        overlay = root.findChild(QObject, "timelinePlayheadBodyOverlay")
        body_viewport = root.findChild(QObject, "timelineBodyViewport")
        assert overlay is not None
        assert body_viewport is not None
        assert line.parent() is overlay
        assert overlay.x() + line.x() == pytest.approx(expected_window_x)
        assert line.width() == pytest.approx(2.0)
        assert line.height() == pytest.approx(float(body_viewport.height()))
        assert handle.width() == pytest.approx(12.0)
        assert handle.height() == pytest.approx(12.0)
        assert handle.parent() is ruler_layer
        assert handle.x() + handle.width() / 2 == pytest.approx(
            expected_window_x
        )
        assert handle.x() >= 0
        assert handle.x() + handle.width() <= ruler_layer.width()
        assert scene.x() == pytest.approx(parent_x)
        assert ruler_content.x() == pytest.approx(parent_x)
    finally:
        adapter.close()
        _process_events(qt_application)


@pytest.mark.parametrize(
    "playhead_frame",
    (
        pytest.param(0, id="timeline-start"),
        pytest.param(50, id="viewport-middle"),
        pytest.param(112, id="viewport-right-edge"),
    ),
)
def test_qquickview_playhead_handle_stays_complete_at_viewport_edges(
    qt_application: object,
    playhead_frame: int,
) -> None:
    from PySide6.QtCore import QObject, QSize
    from movix.core import FrameRate, Time, TimeRange
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
    )

    edit_rate = FrameRate(25, 1)
    playhead = Time.frames(playhead_frame, edit_rate)
    owner, envelope = _rendered_envelope(playhead=playhead)
    adapter = _TimelineQuickAdapter(owner)
    try:
        adapter.resize(QSize(640, 360))
        adapter.show()
        _process_events(qt_application)
        assert adapter._set_render_envelope(envelope)

        payload = _TimelineViewportPayload(
            horizontal_scale=Fraction(1),
            offset=(Fraction(0), Fraction(0)),
            logical_viewport_size=(Fraction(640), Fraction(360)),
            normalized_dpr=Fraction(1),
            visible_time_range=TimeRange(Time.zero(), Time.seconds(6)),
            framing_inset_x=Fraction(32),
        )
        accepted = owner.publish_viewport(
            payload,
            tab_id=envelope.tab_id,
            session_id=envelope.session_id,
            runtime_id=envelope.runtime_id,
            runtime_generation=envelope.runtime_generation,
            current_tab_id=envelope.tab_id,
            base_viewport_revision=envelope.viewport_revision,
            expected_renderer_epoch=owner.renderer_epoch,
            expected_render_generation=owner.render_generation,
        )
        assert accepted is not None
        assert adapter._set_render_envelope(accepted)
        _process_events(qt_application)

        root = adapter._quick_view.rootObject()
        assert root is not None
        ruler_layer = root.findChild(QObject, "timelineRulerLayer")
        handle = root.findChild(QObject, "timelinePlayheadHandle")
        line = root.findChild(QObject, "timelinePlayheadLine")
        scene = root.findChild(QObject, "timelineLayer")
        assert ruler_layer is not None
        assert handle is not None
        assert line is not None
        assert scene is not None

        expected_x = float(
            TIMELINE_GUTTER_WIDTH
            + 32
            + Fraction(playhead_frame * 4)
        )
        assert handle.parent() is ruler_layer
        assert handle.width() == pytest.approx(12.0)
        assert handle.height() == pytest.approx(12.0)
        assert handle.x() >= 0
        assert handle.x() + handle.width() <= ruler_layer.width()
        overlay = root.findChild(QObject, "timelinePlayheadBodyOverlay")
        assert overlay is not None
        assert handle.x() + handle.width() / 2 == pytest.approx(expected_x)
        assert overlay.x() + line.x() == pytest.approx(expected_x)
        assert line.parent() is overlay
    finally:
        adapter.close()
        _process_events(qt_application)


def test_qquickview_adapter_maps_continuous_zoom_and_three_level_anchors(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineViewportPayload,
    )
    from movix.core import Time, TimeRange

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    assert adapter._continuous_scale_factor(120) == Fraction(6, 5)
    assert adapter._continuous_scale_factor(-120) == Fraction(5, 6)
    assert adapter._continuous_scale_factor(12) > 1

    proposals = []
    adapter.viewport_proposal.connect(proposals.append)
    assert adapter._resolve_anchor_x(
        Fraction(TIMELINE_GUTTER_WIDTH + 17)
    ) == Fraction(TIMELINE_GUTTER_WIDTH + 17)
    adapter._last_pointer_window_x = Fraction(TIMELINE_GUTTER_WIDTH + 80)
    assert adapter._propose_horizontal_scale(Fraction(2))
    assert proposals[-1].payload.horizontal_scale == 2
    assert proposals[-1].payload.offset_x == 24

    centered_payload = _TimelineViewportPayload(
        horizontal_scale=Fraction(1),
        offset=(Fraction(100), Fraction(0)),
        logical_viewport_size=(Fraction(640), Fraction(360)),
        normalized_dpr=Fraction(1),
        visible_time_range=TimeRange(
            Time.seconds(1),
            Time.seconds(7),
        ),
    )
    centered = owner.publish_viewport(
        centered_payload,
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert centered is not None
    assert adapter._set_render_envelope(centered)
    adapter._last_pointer_window_x = None
    assert adapter._resolve_anchor_x(None) == Fraction(320)

    proposals.clear()

    class _Wheel:
        def modifiers(self):
            from PySide6.QtCore import Qt

            return Qt.KeyboardModifier.ControlModifier

        def angleDelta(self):
            from PySide6.QtCore import QPoint

            return QPoint(0, 120)

        def pixelDelta(self):
            from PySide6.QtCore import QPoint

            return QPoint(0, 0)

    assert adapter._handle_wheel(
        _Wheel(), QPointF(TIMELINE_GUTTER_WIDTH + 100, 40)
    )
    assert proposals[-1].payload.horizontal_scale == Fraction(6, 5)
    adapter.close()


def test_qquickview_adapter_fit_selection_sequence_and_manual_bounds(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter
    from movix.core import Time

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    selection_bounds = adapter._selection_fit_bounds(envelope)
    assert selection_bounds is not None
    selected_card = next(
        card
        for card in envelope.snapshot.cards
        if card.visual_key == "clip-00000000"
    )
    assert selection_bounds == (
        selected_card.geometry.x,
        selected_card.geometry.x + selected_card.geometry.width,
    )

    proposals = []
    adapter.viewport_proposal.connect(proposals.append)
    assert adapter.fit_selection()
    selection_fit = proposals[-1]
    assert selection_fit.payload.logical_viewport_size == (640, 360)
    assert selection_fit.payload.framing_inset_x == 32
    selection_span = selection_bounds[1] - selection_bounds[0]
    body_width = _timeline_body_width(640)
    assert selection_fit.payload.horizontal_scale == body_width / selection_span
    assert selection_fit.payload.offset_x == selection_bounds[0]
    assert selection_fit.payload.visible_time_range.start.to_fraction() == (
        selection_bounds[0] / 100
    )
    assert selection_fit.payload.visible_time_range.end.to_fraction() == (
        selection_bounds[1] / 100
    )
    assert (
        TIMELINE_GUTTER_WIDTH
        + selection_fit.payload.framing_inset_x
        + (selection_bounds[0] - selection_fit.payload.offset_x)
        * selection_fit.payload.horizontal_scale
        == TIMELINE_GUTTER_WIDTH + 32
    )
    assert (
        TIMELINE_GUTTER_WIDTH
        + selection_fit.payload.framing_inset_x
        + (selection_bounds[1] - selection_fit.payload.offset_x)
        * selection_fit.payload.horizontal_scale
        == TIMELINE_GUTTER_WIDTH + 32 + body_width
    )

    proposals.clear()
    assert adapter.fit_sequence()
    sequence_fit = proposals[-1]
    assert sequence_fit.payload.offset_x == 0
    assert sequence_fit.payload.framing_inset_x == 32
    assert sequence_fit.payload.visible_time_range.start == Time.zero()
    navigation_end = adapter._current_navigation_end_scene_x()
    assert sequence_fit.payload.horizontal_scale == body_width / navigation_end
    assert (
        TIMELINE_GUTTER_WIDTH
        + sequence_fit.payload.framing_inset_x
        + navigation_end * sequence_fit.payload.horizontal_scale
        == TIMELINE_GUTTER_WIDTH + 32 + body_width
    )

    assert adapter._resolve_manual_scale(Fraction(1, 200)) == (
        Fraction(1, 100),
        "Timeline zoom minimum",
    )
    assert adapter._resolve_manual_scale(Fraction(32)) == (
        Fraction(16),
        "Timeline zoom maximum",
    )
    assert not hasattr(adapter, "_resolve_fit_scale")
    adapter.close()


def test_qquickview_adapter_fit_exact_extremes_and_unavailable_zero_state(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    pixels_per_second = Fraction(owner.projection._pixels_per_second)
    short_end = Fraction(1, 10**100)
    short_fit = adapter._fit_payload(start=Fraction(0), end=short_end)
    assert short_fit is not None
    body_width = _timeline_body_width(640)
    assert short_fit.horizontal_scale == body_width / short_end
    assert short_fit.visible_time_range.start.to_fraction() == 0
    assert short_fit.visible_time_range.end.to_fraction() == (
        short_end / pixels_per_second
    )

    long_end = Fraction(10**100, 1)
    adapter._navigation_tail_high_water = long_end / pixels_per_second
    long_fit = adapter._fit_payload(start=Fraction(0), end=long_end)
    assert long_fit is not None
    assert long_fit.horizontal_scale == body_width / long_end
    assert long_fit.visible_time_range.start.to_fraction() == 0
    assert long_fit.visible_time_range.end.to_fraction() == (
        long_end / pixels_per_second
    )

    proposals = []
    adapter.viewport_proposal.connect(proposals.append)
    before_envelope = owner.envelope
    before_revision = owner.viewport_revision
    before_high_water = adapter.navigation_tail_high_water
    assert adapter._fit_payload(
        start=Fraction(0),
        end=Fraction(1, 10**1000),
    ) is None
    assert adapter.last_viewport_feedback == "Timeline fit unavailable"
    assert proposals == []
    assert owner.envelope is before_envelope
    assert owner.viewport_revision == before_revision
    assert adapter.navigation_tail_high_water == before_high_water

    adapter.resize(40, 360)
    _process_events(qt_application)
    proposals.clear()
    before_envelope = owner.envelope
    before_revision = owner.viewport_revision
    before_high_water = adapter.navigation_tail_high_water
    assert not adapter.fit_sequence()
    assert adapter.last_viewport_feedback == "Timeline fit unavailable"
    assert proposals == []
    assert owner.envelope is before_envelope
    assert owner.viewport_revision == before_revision
    assert adapter.navigation_tail_high_water == before_high_water
    adapter.close()


def test_qquickview_adapter_rejects_nonzero_unexpressible_fit_before_proposal(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    start = Fraction(10**200, 1)
    requested_scale = Fraction(10**200, 1)
    fit_width = _timeline_body_width(640)
    end = start + fit_width / 10**200
    assert all(
        math.isfinite(float(value))
        for value in (start, end, requested_scale)
    )
    assert fit_width / (end - start) == requested_scale

    proposals = []
    adapter.viewport_proposal.connect(proposals.append)
    before_envelope = owner.envelope
    before_revision = owner.viewport_revision
    before_high_water = adapter.navigation_tail_high_water
    before_renderer_state = adapter._renderer_state
    assert adapter._fit_payload(start=start, end=end) is None
    assert proposals == []
    assert owner.envelope is before_envelope
    assert adapter._accepted_envelope is envelope
    assert owner.viewport_revision == before_revision
    assert adapter.navigation_tail_high_water == before_high_water
    assert adapter._renderer_state == before_renderer_state
    assert adapter._renderer_state in {"ready", "degraded"}
    assert adapter._renderer_failure_code is None
    adapter.close()


@pytest.mark.parametrize("outside_side", ("low", "high"))
def test_qquickview_adapter_route_two_manual_zoom_returns_inward_and_rejects_outward(
    qt_application: object,
    outside_side: str,
) -> None:
    from movix.app import CommandId
    from movix.ui.qt._timeline_quick_adapter import (
        _MAX_HORIZONTAL_SCALE,
        _MIN_HORIZONTAL_SCALE,
        _TimelineQuickAdapter,
    )

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    pixels_per_second = Fraction(owner.projection._pixels_per_second)
    fit_end = Fraction(100_000) if outside_side == "low" else Fraction(10)
    if outside_side == "low":
        adapter._navigation_tail_high_water = fit_end / pixels_per_second
    fit_payload = adapter._fit_payload(start=Fraction(0), end=fit_end)
    assert fit_payload is not None
    fit_envelope = owner.publish_viewport(
        fit_payload,
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert fit_envelope is not None
    assert adapter._set_render_envelope(fit_envelope)
    current = adapter._accepted_envelope
    assert current is not None
    assert (
        current.viewport.horizontal_scale < _MIN_HORIZONTAL_SCALE
        if outside_side == "low"
        else current.viewport.horizontal_scale > _MAX_HORIZONTAL_SCALE
    )

    if outside_side == "low":
        outward_command = CommandId.VIEW_TIMELINE_ZOOM_OUT
        inward_factor = Fraction(6, 5)
        outward_factor = Fraction(5, 6)
        boundary_feedback = "Timeline zoom minimum"
    else:
        outward_command = CommandId.VIEW_TIMELINE_ZOOM_IN
        inward_factor = Fraction(5, 6)
        outward_factor = Fraction(6, 5)
        boundary_feedback = "Timeline zoom maximum"

    proposals = []
    adapter.viewport_proposal.connect(proposals.append)
    before_envelope = owner.envelope
    before_revision = owner.viewport_revision
    before_high_water = adapter.navigation_tail_high_water
    no_op_command_proposal = adapter._viewport_proposal_for_command(
        outward_command
    )
    assert no_op_command_proposal is not None
    assert no_op_command_proposal.payload is before_envelope.viewport
    assert adapter.last_viewport_feedback == boundary_feedback
    assert _accept_viewport_proposal(
        owner,
        adapter,
        no_op_command_proposal,
    ) is before_envelope
    assert owner.viewport_revision == before_revision
    assert adapter.navigation_tail_high_water == before_high_water

    outward_scale = current.viewport.horizontal_scale * outward_factor
    assert adapter._propose_horizontal_scale(outward_scale)
    assert proposals == []
    assert adapter.last_viewport_feedback == boundary_feedback
    assert owner.envelope is before_envelope
    assert owner.viewport_revision == before_revision
    assert adapter.navigation_tail_high_water == before_high_water

    steps = 0
    while True:
        current = adapter._accepted_envelope
        assert current is not None
        current_scale = current.viewport.horizontal_scale
        if (
            _MIN_HORIZONTAL_SCALE <= current_scale <= _MAX_HORIZONTAL_SCALE
        ):
            break
        expected_scale = current_scale * inward_factor
        assert adapter._propose_horizontal_scale(expected_scale)
        assert len(proposals) == steps + 1
        proposal = proposals[-1]
        assert proposal.payload.horizontal_scale == expected_scale
        _accept_viewport_proposal(owner, adapter, proposal)
        steps += 1
        assert steps <= 16

    assert steps > 0
    current = adapter._accepted_envelope
    assert current is not None
    assert _MIN_HORIZONTAL_SCALE <= current.viewport.horizontal_scale <= (
        _MAX_HORIZONTAL_SCALE
    )
    adapter.close()


def test_qquickview_adapter_fit_sequence_covers_playhead_after_eos(
    qt_application: object,
) -> None:
    from movix.core import Time
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    projection = owner.projection
    assert projection is not None
    playhead = projection._duration + Time.seconds(9)
    after_eos = owner.publish_selection(
        playhead=playhead,
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        tab_revision=envelope.tab_revision,
        session_revision=envelope.session_revision,
        project_revision=envelope.project_revision,
        runtime_revision=envelope.runtime_revision + 1,
        selection_correlation="selection-after-eos",
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert after_eos is not None
    assert adapter._set_render_envelope(after_eos)

    pixels_per_second = Fraction(projection._pixels_per_second)
    navigation_end = playhead.to_fraction() * pixels_per_second
    assert adapter._base_navigation_end_seconds() == playhead.to_fraction()

    proposals = []
    adapter.viewport_proposal.connect(proposals.append)
    assert adapter.fit_sequence()
    payload = proposals[-1].payload
    assert payload.offset_x == 0
    assert payload.framing_inset_x == 32
    assert payload.visible_time_range.start == Time.zero()
    assert payload.visible_time_range.end == playhead
    body_width = _timeline_body_width(640)
    assert payload.horizontal_scale == body_width / navigation_end
    assert (
        TIMELINE_GUTTER_WIDTH
        + payload.framing_inset_x
        + navigation_end * payload.horizontal_scale
        == TIMELINE_GUTTER_WIDTH + 32 + body_width
    )
    adapter.close()


def test_qquickview_adapter_fit_nonzero_selection_maps_to_framed_edges(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _adjacent_rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    assert adapter._publish_selection(
        ("clip-adjacent-right",),
        primary_clip_id="clip-adjacent-right",
    )

    selected_envelope = adapter._input_envelope()
    assert selected_envelope is not None
    bounds = adapter._selection_fit_bounds(selected_envelope)
    assert bounds is not None
    assert bounds[0] > 0

    proposals = []
    adapter.viewport_proposal.connect(proposals.append)
    assert adapter.fit_selection()
    payload = proposals[-1].payload
    span = bounds[1] - bounds[0]
    assert payload.offset_x == bounds[0]
    assert payload.framing_inset_x == 32
    body_width = _timeline_body_width(640)
    assert payload.horizontal_scale == body_width / span
    assert (
        TIMELINE_GUTTER_WIDTH
        + payload.framing_inset_x
        + (bounds[0] - payload.offset_x) * payload.horizontal_scale
        == TIMELINE_GUTTER_WIDTH + 32
    )
    assert (
        TIMELINE_GUTTER_WIDTH
        + payload.framing_inset_x
        + (bounds[1] - payload.offset_x) * payload.horizontal_scale
        == TIMELINE_GUTTER_WIDTH + 32 + body_width
    )
    adapter.close()


def test_qquickview_adapter_framing_inset_preserves_hit_anchor_and_resize_mapping(
    qt_application: object,
) -> None:
    from PySide6.QtCore import QPointF
    from movix.ui.qt._timeline_quick_adapter import (
        _PointerMode,
        _TimelineQuickAdapter,
    )

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    inset_payload = adapter._viewport_payload_from_qt(
        horizontal_scale=Fraction(2),
        offset=(Fraction(0), Fraction(0)),
        framing_inset_x=Fraction(32),
    )
    assert inset_payload is not None
    accepted = owner.publish_viewport(
        inset_payload,
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=envelope.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert accepted is not None
    assert adapter._set_render_envelope(accepted)

    card = accepted.snapshot.cards[0]
    commands = []
    adapter.command_requested.connect(lambda *args: commands.append(args))
    left, top, width, height = adapter._card_window_geometry(card, accepted)
    assert left == TIMELINE_GUTTER_WIDTH + 32
    center_y = float(top + height / 2)
    left_hit = adapter._hit_test_at(QPointF(float(left + 1), center_y), accepted)
    assert left_hit is not None and left_hit.edge is _PointerMode.TRIM_START
    body_hit = adapter._hit_test_at(QPointF(float(left + 8), center_y), accepted)
    assert body_hit is not None and body_hit.edge is None

    anchor = Fraction(200)
    anchored = adapter._viewport_payload_for_scale(
        Fraction(3),
        anchor_x=anchor,
    )
    assert anchored is not None
    assert anchored.framing_inset_x == 32
    scene_at_anchor = accepted.viewport.offset_x + (
        anchor
        - TIMELINE_GUTTER_WIDTH
        - accepted.viewport.framing_inset_x
    ) / accepted.viewport.horizontal_scale
    assert (
        TIMELINE_GUTTER_WIDTH
        + anchored.framing_inset_x
        + (scene_at_anchor - anchored.offset_x) * anchored.horizontal_scale
        == anchor
    )

    anchored_envelope = owner.publish_viewport(
        anchored,
        tab_id=envelope.tab_id,
        session_id=envelope.session_id,
        runtime_id=envelope.runtime_id,
        runtime_generation=envelope.runtime_generation,
        current_tab_id=envelope.tab_id,
        base_viewport_revision=accepted.viewport_revision,
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert anchored_envelope is not None
    assert adapter._set_render_envelope(anchored_envelope)

    proposals = []
    adapter.viewport_proposal.connect(proposals.append)
    adapter.resize(800, 360)
    _process_events(qt_application)
    proposals.clear()
    assert adapter._request_viewport_proposal()
    resized = proposals[-1].payload
    assert resized.framing_inset_x == 32
    assert resized.offset_x == anchored.offset_x
    assert resized.visible_time_range.start == anchored.visible_time_range.start
    assert commands == []
    assert not hasattr(adapter, "_viewport_command_id")
    adapter.close()


def test_qquickview_adapter_scroll_tail_feedback_and_session_reset(
    qt_application: object,
) -> None:
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    proposals = []
    adapter.viewport_proposal.connect(proposals.append)
    assert adapter._request_viewport_proposal()
    initial_size = proposals.pop()
    accepted_size = owner.publish_viewport(
        initial_size.payload,
        tab_id=initial_size.tab_id,
        session_id=initial_size.session_id,
        runtime_id=initial_size.runtime_id,
        runtime_generation=initial_size.runtime_generation,
        current_tab_id=initial_size.tab_id,
        base_viewport_revision=initial_size.base_viewport_revision,
        expected_renderer_epoch=initial_size.renderer_epoch,
        expected_render_generation=initial_size.render_generation,
    )
    assert accepted_size is not None
    assert adapter._set_render_envelope(accepted_size)

    commands = []
    adapter.command_requested.connect(lambda *args: commands.append(args))
    revision_before = owner.viewport_revision
    assert adapter._propose_scroll(Fraction(-1), Fraction(0))
    assert adapter.last_viewport_feedback == "Timeline start boundary"
    assert owner.viewport_revision == revision_before
    assert proposals == []

    base_end = adapter._base_navigation_end_seconds()
    assert adapter._propose_scroll(Fraction(640), Fraction(0))
    first_tail = adapter.navigation_tail_high_water
    assert first_tail is not None
    viewport_time_width = _timeline_body_width(640) / 100
    assert adapter.last_viewport_feedback == "Timeline navigation tail extended"
    assert len(proposals) == 1

    proposal = proposals[-1]
    assert first_tail == base_end
    expected_first_tail = base_end + max(viewport_time_width, Fraction(10))
    assert adapter._pending_navigation_tail_high_water is not None
    assert adapter._pending_navigation_tail_high_water[1] == expected_first_tail
    accepted = owner.publish_viewport(
        proposal.payload,
        tab_id=proposal.tab_id,
        session_id=proposal.session_id,
        runtime_id=proposal.runtime_id,
        runtime_generation=proposal.runtime_generation,
        current_tab_id=proposal.tab_id,
        base_viewport_revision=proposal.base_viewport_revision,
        expected_renderer_epoch=proposal.renderer_epoch,
        expected_render_generation=proposal.render_generation,
    )
    assert accepted is not None
    assert adapter._set_render_envelope(accepted)
    first_tail = adapter.navigation_tail_high_water
    assert first_tail == expected_first_tail
    proposals.clear()
    assert adapter._propose_scroll(Fraction(2_000), Fraction(0))
    second_proposal = proposals[-1]
    second_tail = adapter.navigation_tail_high_water
    assert second_tail == first_tail
    expected_second_tail = first_tail + max(
        viewport_time_width,
        Fraction(10),
    )
    assert adapter._pending_navigation_tail_high_water is not None
    assert adapter._pending_navigation_tail_high_water[1] == expected_second_tail
    accepted = owner.publish_viewport(
        second_proposal.payload,
        tab_id=second_proposal.tab_id,
        session_id=second_proposal.session_id,
        runtime_id=second_proposal.runtime_id,
        runtime_generation=second_proposal.runtime_generation,
        current_tab_id=second_proposal.tab_id,
        base_viewport_revision=second_proposal.base_viewport_revision,
        expected_renderer_epoch=second_proposal.renderer_epoch,
        expected_render_generation=second_proposal.render_generation,
    )
    assert accepted is not None
    assert adapter._set_render_envelope(accepted)
    second_tail = adapter.navigation_tail_high_water
    assert second_tail == expected_second_tail
    assert second_proposal.payload.offset_x == (
        second_tail * 100 - _timeline_body_width(640)
    )
    assert commands == []

    adapter._last_pointer_window_x = Fraction(20)
    adapter._revoke_acceptance(clear_projection=True)
    assert adapter.last_viewport_feedback is None
    assert adapter._last_pointer_window_x is None
    assert adapter._viewport_proposal_requires_focus is True
    assert adapter.navigation_tail_high_water == second_tail

    replacement = _TimelineQuickAdapter(owner)
    replacement.resize(640, 360)
    replacement.show()
    _process_events(qt_application)
    assert replacement._set_render_envelope(accepted)
    assert replacement.navigation_tail_high_water == base_end
    adapter.close()
    replacement.close()


def test_timeline_renderer_observation_gate_is_bounded_and_generation_scoped(
    qt_application: object,
    monkeypatch,
) -> None:
    from movix.ui.qt import _timeline_quick_adapter as adapter_module
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    owner, _envelope = _rendered_envelope()
    records: list[dict[str, object]] = []

    class _Observer:
        def _observe_timeline_renderer_runtime_observation(
            self,
            **kwargs: object,
        ) -> bool:
            records.append(kwargs)
            return True

    monkeypatch.setattr(
        _TimelineQuickAdapter,
        "_build_renderer",
        lambda _self: True,
    )
    adapter = _TimelineQuickAdapter(
        owner,
        diagnostics_observer=_Observer(),
    )
    adapter._renderer_generation = 1
    backend = "vulkan"
    device_state = "present"
    for lifecycle in (
        "initialization",
        "scenegraph",
        "after_synchronizing",
        "after_frame_end",
    ):
        adapter._deliver_renderer_observation(
            1,
            lifecycle,
            "-",
            backend,
            device_state,
        )
    adapter._deliver_renderer_observation(
        1,
        "after_frame_end",
        "-",
        backend,
        device_state,
    )
    adapter._deliver_renderer_observation(
        1,
        "typed_failure",
        "rhi",
        backend,
        device_state,
    )
    adapter._deliver_renderer_observation(
        1,
        "typed_failure",
        "scenegraph",
        backend,
        device_state,
    )
    adapter._deliver_renderer_observation(
        1,
        "release",
        "-",
        backend,
        device_state,
    )
    adapter._deliver_renderer_observation(
        1,
        "release",
        "-",
        backend,
        device_state,
    )

    assert [record["lifecycle"] for record in records] == [
        "initialization",
        "scenegraph",
        "after_synchronizing",
        "after_frame_end",
        "typed_failure",
        "release",
    ]
    assert records[4]["failure_code"] == "rhi"
    assert all(
        record["embedding"] == "qquickview_window_container"
        and record["category"] == "timeline_renderer_runtime_observation"
        for record in records
    )

    before_stale = len(records)
    adapter._renderer_generation = 2
    adapter._deliver_renderer_observation(
        1,
        "scenegraph",
        "-",
        backend,
        device_state,
    )
    assert len(records) == before_stale

    for generation in range(2, 34):
        adapter._renderer_generation = generation
        adapter._deliver_renderer_observation(
            generation,
            "initialization",
            "-",
            backend,
            device_state,
        )
    assert len(adapter._timeline_observation_gates) == 32
    assert {record["generation"] for record in records} == set(range(1, 33))
    adapter._renderer_generation = 33
    adapter._deliver_renderer_observation(
        33,
        "initialization",
        "-",
        backend,
        device_state,
    )
    assert len(adapter._timeline_observation_gates) == 32
    adapter.close()


def test_timeline_renderer_backend_and_device_use_closed_tokens() -> None:
    from movix.ui.qt import _timeline_quick_adapter as adapter_module

    class _Api:
        def __init__(self, name: object) -> None:
            self.name = name

    class _Interface:
        def __init__(self, api: object) -> None:
            self._api = api

        def graphicsApi(self) -> object:
            return self._api

    class _Device:
        def __init__(self, value: object) -> None:
            self._value = value

        def isNull(self) -> object:
            return self._value

    class _View:
        def __init__(self, api: object, device: object) -> None:
            self._interface = _Interface(api)
            self._device = _Device(device)

        def rendererInterface(self) -> object:
            return self._interface

        def graphicsDevice(self) -> object:
            return self._device

    for name, expected in (
        ("OpenGL", "opengl"),
        ("OpenGLRhi", "opengl"),
        ("OpenVG", "openvg"),
        ("Direct3D11", "direct3d11"),
        ("Direct3D11Rhi", "direct3d11"),
        ("Direct3D12", "direct3d12"),
        ("Vulkan", "vulkan"),
        ("VulkanRhi", "vulkan"),
        ("Metal", "metal"),
        ("MetalRhi", "metal"),
        ("Software", "software"),
        ("Null", "null"),
        ("NullRhi", "null"),
    ):
        assert (
            adapter_module._TimelineQuickAdapter._timeline_renderer_backend(
                _View(_Api(name), False)
            )
            == expected
        )
    assert (
        adapter_module._TimelineQuickAdapter._timeline_renderer_backend(
            _View(_Api("Unknown"), False)
        )
        == "unavailable"
    )
    assert (
        adapter_module._TimelineQuickAdapter._timeline_renderer_backend(
            _View(object(), False)
        )
        == "unavailable"
    )
    assert (
        adapter_module._TimelineQuickAdapter._timeline_renderer_device_state(
            _View(_Api("Vulkan"), False)
        )
        == "present"
    )
    assert (
        adapter_module._TimelineQuickAdapter._timeline_renderer_device_state(
            _View(_Api("Vulkan"), True)
        )
        == "null"
    )
    assert (
        adapter_module._TimelineQuickAdapter._timeline_renderer_device_state(
            _View(_Api("Vulkan"), 1)
        )
        == "unavailable"
    )


def test_qquickview_runtime_observations_use_the_injected_runtime_observer(
    qt_application: object,
    monkeypatch,
    tmp_path: Path,
) -> None:
    from movix.app import _local_diagnostics as diagnostics_module
    from movix.ui.qt._timeline_quick_adapter import _TimelineQuickAdapter

    monkeypatch.setattr(
        diagnostics_module,
        "_resolve_local_app_data_root",
        lambda: tmp_path / "local-app-data",
    )
    runtime = diagnostics_module.create_local_diagnostics_runtime()
    owner, _envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(
        owner,
        diagnostics_observer=runtime._workspace_observer(),
    )
    try:
        adapter.resize(640, 360)
        adapter.show()
        _process_events(qt_application)

        assert runtime._timeline_observation_count >= 1
        log_text = runtime.active_log_path.read_text(encoding="ascii")
        assert "category=timeline_renderer_runtime_observation" in log_text
        assert "embedding=qquickview_window_container" in log_text
    finally:
        adapter.close()
        _process_events(qt_application)
        runtime.close()


def _publish_playhead(owner: object, adapter: object, playhead: object):
    """Publish one accepted selection envelope carrying an exact playhead."""

    current = adapter._accepted_render_envelope
    assert current is not None
    envelope = owner.publish_selection(
        playhead=playhead,
        tab_id=current.tab_id,
        session_id=current.session_id,
        runtime_id=current.runtime_id,
        runtime_generation=current.runtime_generation,
        tab_revision=current.tab_revision,
        session_revision=current.session_revision,
        project_revision=current.project_revision,
        runtime_revision=current.runtime_revision + 1,
        selection_correlation=current.selection_correlation,
        selected_clip_ids=("clip-video-left",),
        primary_clip_id="clip-video-left",
        expected_renderer_epoch=owner.renderer_epoch,
        expected_render_generation=owner.render_generation,
    )
    assert envelope is not None
    assert adapter._set_render_envelope(envelope)
    return envelope


def _playhead_fraction(adapter: object) -> float:
    envelope = adapter._accepted_render_envelope
    layout = adapter._scrollbar_layout
    inset = float(adapter._viewport_framing_inset(envelope))
    body_left = float(TIMELINE_GUTTER_WIDTH) + inset
    canvas = (
        float(layout.inner_width) - float(TIMELINE_GUTTER_WIDTH) - 2 * inset
    )
    center = float(adapter._playhead_window_x(envelope))
    return (center - body_left) / canvas


def _follow_trigger_time(owner: object, adapter: object, *, fraction):
    from movix.core import Time

    envelope = adapter._accepted_render_envelope
    layout = adapter._scrollbar_layout
    inset = adapter._viewport_framing_inset(envelope)
    canvas = (
        layout.inner_width - TIMELINE_GUTTER_WIDTH - 2 * inset
    )
    visible = canvas / envelope.viewport.horizontal_scale
    pps = owner.projection._pixels_per_second
    return Time.seconds(
        (envelope.viewport.offset_x + fraction * visible) / pps
    )


def _run_follow_animation(adapter: object, application: object) -> None:
    """Pump Qt events until the smoothed follow pan settles."""

    import time

    deadline = time.monotonic() + 5.0
    while adapter.playhead_follow_animating:
        if time.monotonic() >= deadline:
            raise AssertionError("playhead follow animation did not settle")
        _process_events(application)
        time.sleep(0.005)
    _process_events(application)


def test_playhead_update_does_not_reconvert_media_samples(
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import _timeline_quick_adapter as module

    owner, adapter, _proposals, _accept = _ready_scrollbar_adapter(
        qt_application
    )
    calls = []

    def unexpected_conversion(value):
        calls.append(value)
        return []

    try:
        monkeypatch.setattr(
            module, "_qml_card_filmstrip", unexpected_conversion
        )
        monkeypatch.setattr(
            module, "_qml_card_waveform", unexpected_conversion
        )
        _publish_playhead(
            owner,
            adapter,
            _follow_trigger_time(owner, adapter, fraction=Fraction(1, 2)),
        )
        assert calls == []
        assert abs(_playhead_fraction(adapter) - 0.5) < 0.02
    finally:
        adapter.close()
        adapter.deleteLater()
        _process_events(qt_application)


def test_playhead_follow_pan_returns_past_trigger_to_reset_fraction(
    qt_application: object,
) -> None:
    owner, adapter, proposals, accept = _ready_scrollbar_adapter(qt_application)
    try:
        initial = adapter._accepted_render_envelope
        assert initial is not None
        _publish_playhead(
            owner,
            adapter,
            _follow_trigger_time(owner, adapter, fraction=Fraction(4, 5)),
        )
        assert _playhead_fraction(adapter) > 0.75
        adapter.arm_playhead_follow()
        assert adapter.playhead_follow_armed is True
        proposals.clear()

        assert adapter.apply_playhead_follow() is True
        assert adapter.playhead_follow_animating is True
        _run_follow_animation(adapter, qt_application)
        # The offset moves through a bounded sequence of exact proposals
        # instead of a single jump, monotonically toward the target.
        assert len(proposals) >= 2
        offsets = [proposal.payload.offset_x for proposal in proposals]
        assert offsets == sorted(offsets)
        updated = adapter._accepted_render_envelope
        assert updated is not None
        # Only the horizontal offset moved: zoom, vertical offset and the
        # navigation tail stay untouched.
        assert updated.viewport.offset_x > initial.viewport.offset_x
        assert updated.viewport.offset_y == initial.viewport.offset_y
        assert (
            updated.viewport.horizontal_scale
            == initial.viewport.horizontal_scale
        )
        assert abs(_playhead_fraction(adapter) - 0.35) < 0.02
        # A second evaluation at 35% is a no-op.
        proposals.clear()
        assert adapter.apply_playhead_follow() is False
        assert proposals == []
    finally:
        adapter.close()
        _process_events(qt_application)


def test_playhead_follow_is_noop_below_trigger(qt_application: object) -> None:
    owner, adapter, proposals, accept = _ready_scrollbar_adapter(qt_application)
    try:
        _publish_playhead(
            owner,
            adapter,
            _follow_trigger_time(owner, adapter, fraction=Fraction(1, 2)),
        )
        assert 0.45 < _playhead_fraction(adapter) < 0.55
        adapter.arm_playhead_follow()
        proposals.clear()
        assert adapter.apply_playhead_follow() is False
        assert proposals == []
    finally:
        adapter.close()
        _process_events(qt_application)


def test_playhead_follow_uses_current_zoom_and_reset_fraction(
    qt_application: object,
) -> None:
    owner, adapter, proposals, accept = _ready_scrollbar_adapter(qt_application)
    try:
        # Manual zoom leaves follow-ready, so re-arm after the accepted zoom.
        assert adapter._propose_horizontal_scale(Fraction(2, 1))
        assert adapter.playhead_follow_armed is False
        _publish_playhead(
            owner,
            adapter,
            _follow_trigger_time(owner, adapter, fraction=Fraction(4, 5)),
        )
        adapter.arm_playhead_follow()
        proposals.clear()
        assert adapter.apply_playhead_follow() is True
        _run_follow_animation(adapter, qt_application)
        assert len(proposals) >= 2
        assert abs(_playhead_fraction(adapter) - 0.35) < 0.02
    finally:
        adapter.close()
        _process_events(qt_application)


def test_manual_navigation_mid_pan_stops_the_follow_animation(
    qt_application: object,
) -> None:
    import time

    owner, adapter, proposals, accept = _ready_scrollbar_adapter(qt_application)
    try:
        _publish_playhead(
            owner,
            adapter,
            _follow_trigger_time(owner, adapter, fraction=Fraction(4, 5)),
        )
        adapter.arm_playhead_follow()
        proposals.clear()
        assert adapter.apply_playhead_follow() is True
        deadline = time.monotonic() + 5.0
        while not proposals and adapter.playhead_follow_animating:
            assert time.monotonic() < deadline
            _process_events(qt_application)
            time.sleep(0.005)
        assert proposals
        offset_after_first = (
            adapter._accepted_render_envelope.viewport.offset_x
        )
        # Manual navigation disarms and stops the remaining pan immediately.
        adapter.disarm_playhead_follow()
        assert adapter.playhead_follow_animating is False
        settled = len(proposals)
        for _ in range(20):
            _process_events(qt_application)
            time.sleep(0.005)
        assert len(proposals) == settled
        assert (
            adapter._accepted_render_envelope.viewport.offset_x
            == offset_after_first
        )
    finally:
        adapter.close()
        _process_events(qt_application)


def test_manual_navigation_disarms_playhead_follow(qt_application: object) -> None:
    owner, adapter, proposals, accept = _ready_scrollbar_adapter(qt_application)
    try:
        adapter.arm_playhead_follow()
        assert adapter.playhead_follow_armed is True
        assert adapter._propose_scroll(Fraction(40, 1), Fraction(0))
        assert adapter.playhead_follow_armed is False
        _publish_playhead(
            owner,
            adapter,
            _follow_trigger_time(owner, adapter, fraction=Fraction(4, 5)),
        )
        proposals.clear()
        assert adapter.apply_playhead_follow() is False
        assert proposals == []
    finally:
        adapter.close()
        _process_events(qt_application)


def test_explicit_arm_restores_playhead_follow_ready(
    qt_application: object,
) -> None:
    owner, adapter, proposals, accept = _ready_scrollbar_adapter(qt_application)
    try:
        assert adapter.playhead_follow_armed is False
        adapter.arm_playhead_follow()
        assert adapter.playhead_follow_armed is True
        adapter.disarm_playhead_follow()
        assert adapter.playhead_follow_armed is False
        adapter.arm_playhead_follow()
        assert adapter.playhead_follow_armed is True
    finally:
        adapter.close()
        _process_events(qt_application)
