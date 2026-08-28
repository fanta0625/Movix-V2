from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import textwrap
from fractions import Fraction
from pathlib import Path

import pytest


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


def _rendered_envelope():
    from movix.ui.viewmodel import TimelineViewModel
    from movix.ui.viewmodel._timeline_render_projection import (
        _TimelineRenderProjectionOwner,
    )
    from tests.core.support import make_linked_av_scenario

    scenario = make_linked_av_scenario()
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


def _process_events(application: object) -> None:
    application.processEvents()
    application.processEvents()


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


def test_qquickview_container_consumes_the_complete_visual_envelope(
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

    assert isinstance(adapter._quick_view, QQuickView)
    assert isinstance(adapter._container, QWidget)
    assert adapter._container.parentWidget() is adapter
    root = adapter._quick_view.rootObject()
    assert root is not None
    assert root.objectName() == "timelineQuickLeaf"
    assert adapter._set_render_envelope(envelope)
    _process_events(qt_application)

    assert adapter._accepted_envelope is envelope
    assert root.property("renderedCardCount") == len(envelope.snapshot.cards)
    assert root.property("renderedTrackCount") == len(envelope.snapshot.tracks)
    assert root.property("renderedTickCount") == len(envelope.snapshot.ticks)
    assert root.property("renderedSelectionKeys") == (
        "clip-00000000:primary+selected"
    )
    assert root.property("renderedResourceTokenSummary") == (
        "clip-00000000:V:pending|clip-00000001:A:pending"
    )
    assert root.property("renderedViewportScale") == 1.0
    assert root.property("renderedViewportScrollX") == 0.0
    assert root.property("renderedViewportScrollY") == 0.0
    assert root.property("renderedViewportDpr") == 1.0
    assert root.property("renderedVisibleSceneX") == 0.0
    assert root.property("renderedPlayheadX") == 0.0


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
        "clip-00000000:V:match|clip-00000001:A:unverified"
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

    owner, envelope = _rendered_envelope()
    adapter = _TimelineQuickAdapter(owner)
    adapter.resize(640, 360)
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)
    frame_token = adapter._pending_frame_token
    assert frame_token is not None

    adapter._on_frame_watchdog(frame_token)
    assert adapter._renderer_state == "renderer_failed"
    assert adapter._renderer_failure_code == "frame_lifecycle"
    assert adapter._renderer_capability == "degraded"
    assert adapter._accepted_envelope is None
    adapter._on_frame_watchdog(frame_token)
    assert adapter._renderer_state == "renderer_failed"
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
    owner_epoch = owner.renderer_epoch
    owner_generation = owner.render_generation
    old_renderer_generation = adapter._renderer_generation
    old_frame_token = adapter._pending_frame_token
    assert old_frame_token is not None

    adapter._revoke_acceptance(clear_projection=True)
    assert not adapter._acceptance_active
    assert adapter._accepted_envelope is None
    assert adapter._pending_frame_token is None
    assert owner.envelope is envelope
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
        QPointF(7, center_y), envelope
    ).edge is _PointerMode.TRIM_START
    assert adapter._hit_test_at(QPointF(8, center_y), envelope).edge is None
    assert adapter._hit_test_at(
        QPointF(float(card.geometry.width) - 7, center_y), envelope
    ).edge is _PointerMode.TRIM_END
    assert adapter._hit_test_at(
        QPointF(float(card.geometry.width) - 8, center_y), envelope
    ).edge is None

    assert adapter.handle_mouse_press(QPointF(0, center_y))
    assert adapter.selected_clip_id == "clip-video-left"
    assert adapter._pointer_state is not None
    assert adapter._pointer_state.mode is _PointerMode.TRIM_START
    root = quick_view.rootObject()
    assert root is not None
    assert root.property("renderedPointerSummary") == (
        "clip-00000000:trim_start:pressed"
    )
    assert adapter.handle_mouse_release(QPointF(0, center_y)) is None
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

    left_hit = adapter._hit_test_at(QPointF(seam_x - 3, center_y), envelope)
    assert left_hit is not None
    assert left_hit.visual_key == left.visual_key
    assert left_hit.edge is _PointerMode.TRIM_END
    right_hit = adapter._hit_test_at(QPointF(seam_x + 3, center_y), envelope)
    assert right_hit is not None
    assert right_hit.visual_key == right.visual_key
    assert right_hit.edge is _PointerMode.TRIM_START

    adapter._clear_shared_seam_state()
    no_entry_hit = adapter._hit_test_at(QPointF(seam_x, center_y), envelope)
    assert no_entry_hit is not None
    assert no_entry_hit.edge is None

    adapter._clear_shared_seam_state()
    assert adapter.handle_mouse_move(QPointF(seam_x - 3, center_y))
    assert adapter.handle_mouse_press(QPointF(seam_x, center_y))
    state = adapter._pointer_state
    assert state is not None
    assert state.visual_key == left.visual_key
    assert state.mode is _PointerMode.TRIM_END
    assert adapter.handle_mouse_move(QPointF(seam_x + 40, center_y))
    intent = adapter.handle_mouse_release(QPointF(seam_x + 40, center_y))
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
    assert adapter.handle_mouse_press(QPointF(120, center_y))
    assert adapter._pointer_capture_active
    assert adapter._pointer_capture_target == "quick_window"
    assert adapter.handle_mouse_move(QPointF(140, center_y))
    intent = adapter.handle_mouse_release(QPointF(140, center_y))
    assert isinstance(intent, MoveClipIntent)
    assert emitted == [intent]
    assert adapter.handle_mouse_release(QPointF(140, center_y)) is None
    assert adapter._pointer_capture_active is False
    assert adapter._accepted_envelope is not None
    assert not adapter._accepted_envelope.drag_overlay.clips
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
    assert adapter.handle_mouse_press(QPointF(120, center_y))
    assert adapter.handle_mouse_move(QPointF(145, center_y))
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
    assert adapter.handle_mouse_release(QPointF(145, center_y)) is None

    assert adapter.handle_mouse_press(QPointF(120, center_y))
    assert adapter.handle_mouse_move(QPointF(150, center_y))
    old_generation = adapter._renderer_generation
    old_frame_token = adapter._pending_frame_token
    adapter._revoke_acceptance(clear_projection=True)
    assert adapter._pointer_state is None
    assert adapter._pointer_capture_active is False
    assert adapter.handle_mouse_release(QPointF(150, center_y)) is None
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
    assert adapter.handle_mouse_press(QPointF(120, center_y))
    assert adapter.handle_mouse_move(QPointF(145, center_y))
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
    assert adapter.handle_mouse_release(QPointF(145, center_y)) is None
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
    adapter.resize(QSize(200, 100))
    adapter.show()
    _process_events(qt_application)
    assert adapter._set_render_envelope(envelope)

    proposals: list[_TimelineViewportProposal] = []
    adapter.viewport_proposal.connect(proposals.append)
    assert adapter._request_viewport_proposal()
    proposal = proposals[-1]
    assert proposal.tab_id == "tab-quick"
    assert proposal.payload.logical_viewport_size == (200, 100)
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
        anchor_x=100,
    )
    zoom = proposals[-1]
    assert zoom.payload.horizontal_scale == 2
    assert zoom.payload.offset_x == 50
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
