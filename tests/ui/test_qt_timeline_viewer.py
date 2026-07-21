from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any
from unittest import TestCase, skipIf

from movix.core import Time, TimeRange
from movix.ui.viewmodel import TimelineViewModel

from tests.core.support import Scenario, make_linked_av_scenario, make_scenario


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None


@skipIf(not PYSIDE6_AVAILABLE, "PySide6 is not installed")
class QtTimelineViewerSmokeTests(TestCase):
    def test_linked_members_share_selection_feedback_and_emit_pure_split_intent(
        self,
    ) -> None:
        self._ensure_app()
        scenario = make_linked_av_scenario()
        view_model = TimelineViewModel.from_timeline(
            scenario.project.get_timeline("timeline-1")
        )
        from movix.ui import SplitClipIntent
        from movix.ui.qt import TimelineView

        view = TimelineView(view_model)
        items = _clip_items_by_id(view.timeline_scene)
        view.timeline_scene.select_clip("clip-video-left")

        self.assertEqual(view.timeline_scene.selected_clip_id, "clip-video-left")
        self.assertTrue(items["clip-video-left"].is_clip_selected)
        self.assertTrue(items["clip-audio-left"].is_clip_selected)

        intents: list[object] = []
        view.split_intent_created.connect(intents.append)
        view.timeline_scene.select_clip("clip-audio-left")
        emitted = view.request_split(Time.seconds(2))

        self.assertTrue(emitted)
        self.assertEqual(
            intents,
            [SplitClipIntent("clip-audio-left", Time.seconds(2))],
        )

    def test_scene_and_view_can_render_view_model(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        _, view_model = self._make_view_model_with_clips()

        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QGraphicsSimpleTextItem

        from movix.ui.qt import TimelineScene, TimelineView

        scene = TimelineScene(view_model)
        scene_items = scene.items()

        self.assertEqual(len(_clip_items_by_id(scene)), len(view_model.clips))
        self.assertEqual(len(scene_items), len(view_model.clips) + 1)
        self.assertFalse(
            any(isinstance(item, QGraphicsSimpleTextItem) for item in scene_items)
        )
        self.assertTrue(
            all(
                item.acceptedMouseButtons() == Qt.MouseButton.NoButton
                for item in scene_items
            )
        )

        view = TimelineView(view_model)
        self.assertIs(view.timeline_scene.view_model, view_model)

    def test_clip_items_bind_ids_and_scene_selection_is_single(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import QPointF

        from movix.ui.qt import TimelineScene

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        scene = TimelineScene(view_model)
        clip_items = _clip_items_by_id(scene)

        self.assertEqual(set(clip_items), {"clip-video", "clip-subtitle"})
        video_item = clip_items["clip-video"]
        subtitle_item = clip_items["clip-subtitle"]
        normal_video_pen_width = video_item.pen().widthF()

        selected = scene.select_at(video_item.sceneBoundingRect().center())

        self.assertEqual(selected, "clip-video")
        self.assertEqual(scene.selected_clip_id, "clip-video")
        self.assertTrue(video_item.is_clip_selected)
        self.assertFalse(video_item.isSelected())
        self.assertFalse(subtitle_item.is_clip_selected)
        self.assertFalse(subtitle_item.isSelected())
        self.assertGreater(video_item.pen().widthF(), normal_video_pen_width)

        scene.select_at(subtitle_item.sceneBoundingRect().center())

        self.assertEqual(scene.selected_clip_id, "clip-subtitle")
        self.assertFalse(video_item.is_clip_selected)
        self.assertFalse(video_item.isSelected())
        self.assertTrue(subtitle_item.is_clip_selected)
        self.assertFalse(subtitle_item.isSelected())
        self.assertLess(video_item.pen().widthF(), subtitle_item.pen().widthF())

        cleared = scene.select_at(QPointF(1, 1))

        self.assertIsNone(cleared)
        self.assertIsNone(scene.selected_clip_id)
        self.assertFalse(video_item.is_clip_selected)
        self.assertFalse(video_item.isSelected())
        self.assertFalse(subtitle_item.is_clip_selected)
        self.assertFalse(subtitle_item.isSelected())
        self.assertEqual(scenario.project.to_dict(), before_project)

    def test_scene_selection_signal_emits_only_primary_changes_after_feedback(
        self,
    ) -> None:
        self._ensure_app()

        from PySide6.QtCore import QPointF

        from movix.ui.qt import TimelineScene

        _, view_model = self._make_view_model_with_clips()
        scene = TimelineScene(view_model)
        items = _clip_items_by_id(scene)
        observed: list[tuple[object, object, bool, bool]] = []
        scene.selected_clip_id_changed.connect(
            lambda clip_id: observed.append(
                (
                    clip_id,
                    scene.selected_clip_id,
                    items["clip-video"].is_clip_selected,
                    items["clip-subtitle"].is_clip_selected,
                )
            )
        )

        scene.select_clip("clip-video")
        scene.select_clip("clip-video")
        scene.select_at(items["clip-subtitle"].sceneBoundingRect().center())
        scene.select_at(QPointF(1, 1))
        scene.clear_clip_selection()

        self.assertEqual(
            observed,
            [
                ("clip-video", "clip-video", True, False),
                ("clip-subtitle", "clip-subtitle", False, True),
                (None, None, False, False),
            ],
        )
        self.assertTrue(
            all(clip_id is None or type(clip_id) is str for clip_id, *_ in observed)
        )

    def test_linked_selection_signal_retains_clicked_primary_clip_id(self) -> None:
        self._ensure_app()

        from movix.ui.qt import TimelineScene

        scenario = make_linked_av_scenario()
        view_model = TimelineViewModel.from_timeline(
            scenario.project.get_timeline("timeline-1")
        )
        scene = TimelineScene(view_model)
        items = _clip_items_by_id(scene)
        observed: list[tuple[object, object, bool, bool]] = []
        scene.selected_clip_id_changed.connect(
            lambda clip_id: observed.append(
                (
                    clip_id,
                    scene.selected_clip_id,
                    items["clip-video-left"].is_clip_selected,
                    items["clip-audio-left"].is_clip_selected,
                )
            )
        )

        scene.select_clip("clip-video-left")
        scene.select_clip("clip-audio-left")

        self.assertEqual(
            observed,
            [
                ("clip-video-left", "clip-video-left", True, True),
                ("clip-audio-left", "clip-audio-left", True, True),
            ],
        )

    def test_drag_active_signal_emits_once_per_drag_and_zero_delta_release(
        self,
    ) -> None:
        self._ensure_app()

        from movix.ui.qt import TimelineScene

        _, view_model = self._make_view_model_with_clips()
        scene = TimelineScene(view_model)
        clip_item = _clip_items_by_id(scene)["clip-video"]
        center = clip_item.sceneBoundingRect().center()
        observed: list[tuple[bool, bool]] = []
        intents: list[object] = []
        scene.drag_active_changed.connect(
            lambda active: observed.append((active, scene.has_active_drag))
        )
        scene.move_intent_created.connect(intents.append)
        scene.trim_start_intent_created.connect(intents.append)
        scene.trim_end_intent_created.connect(intents.append)

        self.assertTrue(scene.handle_mouse_press(center))
        self.assertTrue(scene.handle_mouse_move(center))
        self.assertTrue(scene.handle_mouse_move(center))
        self.assertIsNone(scene.handle_mouse_release(center))

        self.assertEqual(observed, [(True, True), (False, False)])
        self.assertTrue(all(type(active) is bool for active, _ in observed))
        self.assertEqual(intents, [])

    def test_drag_inactive_signal_precedes_move_and_trim_intents(self) -> None:
        self._ensure_app()

        from PySide6.QtCore import QPointF

        from movix.ui.qt import TimelineScene

        _, view_model = self._make_view_model_with_clips()
        for intent_kind in ("move", "trim_start", "trim_end"):
            scene = TimelineScene(view_model)
            scene.select_clip("clip-video")
            clip_item = _clip_items_by_id(scene)["clip-video"]
            rect = clip_item.sceneBoundingRect()
            if intent_kind == "move":
                press_pos = rect.center()
                release_pos = _offset(press_pos, 40)
            elif intent_kind == "trim_start":
                press_pos = QPointF(rect.left() + 1, rect.center().y())
                release_pos = _offset(press_pos, 40)
            else:
                press_pos = QPointF(rect.right() - 1, rect.center().y())
                release_pos = _offset(press_pos, -40)

            order: list[tuple[object, ...]] = []
            scene.drag_active_changed.connect(
                lambda active, current_scene=scene: order.append(
                    ("drag", active, current_scene.has_active_drag)
                )
            )
            scene.move_intent_created.connect(
                lambda intent: order.append(("move", intent))
            )
            scene.trim_start_intent_created.connect(
                lambda intent: order.append(("trim_start", intent))
            )
            scene.trim_end_intent_created.connect(
                lambda intent: order.append(("trim_end", intent))
            )

            self.assertTrue(scene.handle_mouse_press(press_pos))
            self.assertTrue(scene.handle_mouse_move(release_pos))
            self.assertIsNotNone(scene.handle_mouse_release(release_pos))

            self.assertEqual(order[0], ("drag", True, True))
            self.assertEqual(order[1], ("drag", False, False))
            self.assertEqual(
                [event[0] for event in order],
                ["drag", "drag", intent_kind],
            )

    def test_clear_selection_cancels_drag_before_primary_clear_without_intent(
        self,
    ) -> None:
        self._ensure_app()

        from movix.ui.qt import TimelineScene

        _, view_model = self._make_view_model_with_clips()
        scene = TimelineScene(view_model)
        clip_item = _clip_items_by_id(scene)["clip-video"]
        center = clip_item.sceneBoundingRect().center()
        order: list[tuple[object, ...]] = []
        intents: list[object] = []
        scene.drag_active_changed.connect(
            lambda active: order.append(("drag", active, scene.has_active_drag))
        )
        scene.selected_clip_id_changed.connect(
            lambda clip_id: order.append(
                (
                    "selection",
                    clip_id,
                    scene.selected_clip_id,
                    clip_item.is_clip_selected,
                )
            )
        )
        scene.move_intent_created.connect(intents.append)
        scene.trim_start_intent_created.connect(intents.append)
        scene.trim_end_intent_created.connect(intents.append)

        scene.select_clip("clip-video")
        order.clear()
        self.assertTrue(scene.handle_mouse_press(center))
        self.assertTrue(scene.handle_mouse_move(_offset(center, 40)))
        order.clear()

        scene.clear_clip_selection()

        self.assertEqual(
            order,
            [
                ("drag", False, False),
                ("selection", None, None, False),
            ],
        )
        self.assertEqual(intents, [])

    def test_render_clears_observations_once_and_idle_render_is_silent(self) -> None:
        self._ensure_app()

        from movix.ui.qt import TimelineScene

        _, view_model = self._make_view_model_with_clips()
        scene = TimelineScene(view_model)
        clip_item = _clip_items_by_id(scene)["clip-video"]
        center = clip_item.sceneBoundingRect().center()
        observed: list[tuple[object, ...]] = []
        intents: list[object] = []
        scene.drag_active_changed.connect(
            lambda active: observed.append(("drag", active, scene.has_active_drag))
        )
        scene.selected_clip_id_changed.connect(
            lambda clip_id: observed.append(
                ("selection", clip_id, scene.selected_clip_id)
            )
        )
        scene.move_intent_created.connect(intents.append)
        scene.trim_start_intent_created.connect(intents.append)
        scene.trim_end_intent_created.connect(intents.append)

        scene.select_clip("clip-video")
        self.assertTrue(scene.handle_mouse_press(center))
        observed.clear()

        scene.set_view_model(view_model)

        self.assertEqual(
            observed,
            [
                ("drag", False, False),
                ("selection", None, None),
            ],
        )
        self.assertEqual(intents, [])
        self.assertFalse(scene.has_active_drag)
        self.assertIsNone(scene.selected_clip_id)

        scene.set_view_model(view_model)

        self.assertEqual(
            observed,
            [
                ("drag", False, False),
                ("selection", None, None),
            ],
        )

    def test_view_forwards_scene_observation_signals_once(self) -> None:
        self._ensure_app()

        from movix.ui.qt import TimelineView

        _, view_model = self._make_view_model_with_clips()
        view = TimelineView(view_model)
        scene = view.timeline_scene
        scene_selected: list[object] = []
        scene_drag: list[bool] = []
        view_selected: list[tuple[object, object]] = []
        view_drag: list[tuple[bool, bool]] = []
        scene.selected_clip_id_changed.connect(scene_selected.append)
        scene.drag_active_changed.connect(scene_drag.append)
        view.selected_clip_id_changed.connect(
            lambda clip_id: view_selected.append(
                (clip_id, view.timeline_scene.selected_clip_id)
            )
        )
        view.drag_active_changed.connect(
            lambda active: view_drag.append(
                (active, view.timeline_scene.has_active_drag)
            )
        )

        scene.select_clip("clip-video")
        clip_item = _clip_items_by_id(scene)["clip-video"]
        center = clip_item.sceneBoundingRect().center()
        self.assertTrue(scene.handle_mouse_press(center))
        self.assertTrue(scene.handle_mouse_move(_offset(center, 40)))
        self.assertIsNotNone(scene.handle_mouse_release(_offset(center, 40)))
        scene.clear_clip_selection()

        self.assertEqual(scene_selected, ["clip-video", None])
        self.assertEqual(view_selected, [("clip-video", "clip-video"), (None, None)])
        self.assertEqual(scene_drag, [True, False])
        self.assertEqual(view_drag, [(True, True), (False, False)])
        self.assertTrue(
            all(clip_id is None or type(clip_id) is str for clip_id in scene_selected)
        )
        self.assertTrue(all(type(active) is bool for active in scene_drag))

        view.set_view_model(view_model)
        view.timeline_scene.select_clip("clip-video")

        self.assertEqual(scene_selected, ["clip-video", None, "clip-video"])
        self.assertEqual(
            view_selected,
            [
                ("clip-video", "clip-video"),
                (None, None),
                ("clip-video", "clip-video"),
            ],
        )
        view.close()

    def test_unselected_clip_press_can_select_and_drag_same_gesture(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from movix.ui.qt import MoveClipIntent, TimelineScene

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        scene = TimelineScene(view_model)
        video_item = _clip_items_by_id(scene)["clip-video"]
        center = video_item.sceneBoundingRect().center()

        handled = scene.handle_mouse_press(center)
        moved = scene.handle_mouse_move(_offset(center, 40))
        intent = scene.handle_mouse_release(_offset(center, 40))
        expected = MoveClipIntent(
            clip_id="clip-video",
            new_start=Time.frames(10, view_model.edit_rate),
            target_track_id=None,
        )

        self.assertTrue(handled)
        self.assertTrue(moved)
        self.assertEqual(intent, expected)
        self.assertEqual(scene.last_move_intent, expected)
        self.assertEqual(scene.selected_clip_id, "clip-video")
        self.assertFalse(scene.has_active_drag)
        self.assertAlmostEqual(video_item.pos().x(), 0.0)
        self.assertEqual(scenario.project.to_dict(), before_project)
        self.assertIs(scene.view_model, view_model)

    def test_unselected_clip_click_without_movement_selects_without_intent(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from movix.ui.qt import TimelineScene

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        scene = TimelineScene(view_model)
        video_item = _clip_items_by_id(scene)["clip-video"]
        center = video_item.sceneBoundingRect().center()

        handled = scene.handle_mouse_press(center)
        intent = scene.handle_mouse_release(center)

        self.assertTrue(handled)
        self.assertIsNone(intent)
        self.assertIsNone(scene.last_move_intent)
        self.assertEqual(scene.selected_clip_id, "clip-video")
        self.assertFalse(scene.has_active_drag)
        self.assertAlmostEqual(video_item.pos().x(), 0.0)
        self.assertEqual(scenario.project.to_dict(), before_project)
        self.assertIs(scene.view_model, view_model)

    def test_selected_clip_drag_is_visual_feedback_and_generates_intent(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from movix.ui.qt import MoveClipIntent, TimelineScene

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        scene = TimelineScene(view_model)
        video_item = _clip_items_by_id(scene)["clip-video"]
        center = video_item.sceneBoundingRect().center()
        scene.select_clip("clip-video")

        handled = scene.handle_mouse_press(center)
        moved = scene.handle_mouse_move(_offset(center, 40))

        self.assertTrue(handled)
        self.assertTrue(moved)
        self.assertTrue(scene.has_active_drag)
        self.assertAlmostEqual(video_item.pos().x(), 40.0)
        self.assertIsNone(scene.last_move_intent)
        self.assertEqual(scenario.project.to_dict(), before_project)

        intent = scene.handle_mouse_release(_offset(center, 40))
        expected = MoveClipIntent(
            clip_id="clip-video",
            new_start=Time.frames(10, view_model.edit_rate),
            target_track_id=None,
        )

        self.assertEqual(intent, expected)
        self.assertEqual(scene.last_move_intent, expected)
        self.assertEqual(scene.take_move_intent(), expected)
        self.assertIsNone(scene.last_move_intent)
        self.assertFalse(scene.has_active_drag)
        self.assertAlmostEqual(video_item.pos().x(), 0.0)
        self.assertEqual(scenario.project.to_dict(), before_project)
        self.assertIs(scene.view_model, view_model)

    def test_selected_clip_drag_clamps_left_to_timeline_start(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from movix.ui.qt import MoveClipIntent, TimelineScene

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        scene = TimelineScene(view_model)
        subtitle_item = _clip_items_by_id(scene)["clip-subtitle"]
        center = subtitle_item.sceneBoundingRect().center()
        scene.select_clip("clip-subtitle")

        handled = scene.handle_mouse_press(center)
        moved = scene.handle_mouse_move(_offset(center, -200))

        self.assertTrue(handled)
        self.assertTrue(moved)
        self.assertTrue(scene.has_active_drag)
        self.assertAlmostEqual(subtitle_item.pos().x(), -100.0)

        intent = scene.handle_mouse_release(_offset(center, -200))
        expected = MoveClipIntent(
            clip_id="clip-subtitle",
            new_start=Time.zero(),
            target_track_id=None,
        )

        self.assertEqual(intent, expected)
        self.assertEqual(scene.last_move_intent, expected)
        self.assertFalse(scene.has_active_drag)
        self.assertAlmostEqual(subtitle_item.pos().x(), 0.0)
        self.assertEqual(scenario.project.to_dict(), before_project)

    def test_selected_clip_release_without_movement_does_not_generate_intent(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from movix.ui.qt import TimelineScene

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        scene = TimelineScene(view_model)
        video_item = _clip_items_by_id(scene)["clip-video"]
        center = video_item.sceneBoundingRect().center()
        scene.select_clip("clip-video")

        scene.handle_mouse_press(center)
        intent = scene.handle_mouse_release(center)

        self.assertIsNone(intent)
        self.assertIsNone(scene.last_move_intent)
        self.assertFalse(scene.has_active_drag)
        self.assertAlmostEqual(video_item.pos().x(), 0.0)
        self.assertEqual(scenario.project.to_dict(), before_project)

    def test_view_left_click_selects_clip_and_blank_click_clears(self) -> None:
        app = self._ensure_app()

        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtTest import QTest

        from movix.ui.qt import TimelineView
        from movix.ui.qt.timeline_scene import GUTTER_WIDTH, SCENE_MARGIN

        _, view_model = self._make_view_model_with_clips()
        view = TimelineView(view_model)
        view.resize(800, 320)
        view.show()
        app.processEvents()

        selected_payloads: list[object] = []
        view.selected_clip_id_changed.connect(selected_payloads.append)
        clip_items = _clip_items_by_id(view.timeline_scene)
        video_center = view.mapFromScene(
            clip_items["clip-video"].sceneBoundingRect().center()
        )

        view.timeline_scene.select_clip("clip-video")
        view.timeline_scene.clear_clip_selection()

        QTest.mouseClick(
            view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            video_center,
        )

        self.assertEqual(view.timeline_scene.selected_clip_id, "clip-video")

        QTest.mouseClick(
            view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            view.mapFromScene(QPointF(1, 1)),
        )

        self.assertIsNone(view.timeline_scene.selected_clip_id)
        self.assertEqual(
            selected_payloads,
            ["clip-video", None, "clip-video", None],
        )
        view.close()

    def test_gutter_click_jitter_does_not_pan_or_hide_track_items(self) -> None:
        app = self._ensure_app()

        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QGraphicsView

        from movix.ui.qt import TimelineView
        from movix.ui.qt.timeline_scene import SCENE_MARGIN

        _, view_model = self._make_view_model_with_clips()
        view = TimelineView(view_model)
        view.resize(320, 180)
        view.show()
        app.processEvents()

        self.assertEqual(view.dragMode(), QGraphicsView.DragMode.NoDrag)
        self.assertEqual(
            view.viewportUpdateMode(),
            QGraphicsView.ViewportUpdateMode.FullViewportUpdate,
        )

        scene = view.timeline_scene
        item_count_before = len(scene.items())
        video_track = next(
            track for track in view_model.tracks if track.kind.value == "video"
        )
        video_label_pos = QPointF(
            SCENE_MARGIN + 44,
            SCENE_MARGIN + float(video_track.y) + 40,
        )
        press_pos = view.mapFromScene(video_label_pos)
        release_pos = press_pos - QPoint(12, 0)
        horizontal_before = view.horizontalScrollBar().value()
        vertical_before = view.verticalScrollBar().value()

        for _ in range(8):
            QTest.mousePress(
                view.viewport(),
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                press_pos,
            )
            QTest.mouseMove(view.viewport(), release_pos)
            QTest.mouseRelease(
                view.viewport(),
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                release_pos,
            )

        app.processEvents()

        self.assertEqual(view.horizontalScrollBar().value(), horizontal_before)
        self.assertEqual(view.verticalScrollBar().value(), vertical_before)
        self.assertEqual(len(scene.items()), item_count_before)
        self.assertIsNone(scene.selected_clip_id)
        self.assertIsNone(scene.last_move_intent)
        self.assertFalse(scene.has_active_drag)
        view.close()

    def test_track_label_and_blank_clicks_preserve_rendered_pixels(self) -> None:
        app = self._ensure_app()

        from PySide6.QtCore import QPointF, QRectF, Qt
        from PySide6.QtTest import QTest

        from movix.ui.qt import TimelineView
        from movix.ui.qt.timeline_scene import GUTTER_WIDTH, SCENE_MARGIN

        _, view_model = self._make_view_model_with_clips()
        view = TimelineView(view_model)
        view.resize(800, 320)
        view.show()
        app.processEvents()

        scene = view.timeline_scene
        video_track = next(
            track for track in view_model.tracks if track.kind.value == "video"
        )
        audio_track = next(
            track for track in view_model.tracks if track.kind.value == "audio"
        )
        video_label_rect = QRectF(
            SCENE_MARGIN + 8,
            SCENE_MARGIN + float(video_track.y) + 28,
            GUTTER_WIDTH - 16,
            22,
        )
        audio_center_y = SCENE_MARGIN + float(audio_track.y) + audio_track.height / 2
        label_pixels_before = _view_region_signature(view, video_label_rect)

        for scene_pos in (
            video_label_rect.center(),
            QPointF(SCENE_MARGIN + GUTTER_WIDTH + 36, audio_center_y),
        ):
            QTest.mouseClick(
                view.viewport(),
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                view.mapFromScene(scene_pos),
            )
            app.processEvents()

        label_pixels_after = _view_region_signature(view, video_label_rect)
        audio_background = _view_pixel_at_scene(
            view,
            QPointF(SCENE_MARGIN + 40, audio_center_y),
        )
        audio_divider = _view_pixel_at_scene(
            view,
            QPointF(SCENE_MARGIN + GUTTER_WIDTH, audio_center_y),
        )

        self.assertEqual(label_pixels_after, label_pixels_before)
        self.assertNotEqual(audio_background, 0xFFFFFFFF)
        self.assertNotEqual(audio_divider, audio_background)
        self.assertIsNone(scene.selected_clip_id)
        self.assertEqual(scene.selectedItems(), [])
        view.close()

    def test_view_drag_unselected_clip_generates_move_intent(self) -> None:
        app = self._ensure_app()

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QGraphicsView

        from movix.ui.qt import MoveClipIntent, TimelineView

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        view = TimelineView(view_model)
        view.resize(800, 320)
        view.show()
        app.processEvents()

        self.assertEqual(view.dragMode(), QGraphicsView.DragMode.NoDrag)
        self.assertEqual(
            view.viewportUpdateMode(),
            QGraphicsView.ViewportUpdateMode.FullViewportUpdate,
        )

        scene = view.timeline_scene
        video_item = _clip_items_by_id(scene)["clip-video"]
        video_center = view.mapFromScene(video_item.sceneBoundingRect().center())
        release_pos = video_center + QPoint(40, 0)

        QTest.mousePress(
            view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            video_center,
        )
        QTest.mouseMove(view.viewport(), release_pos)
        app.processEvents()
        self.assertAlmostEqual(video_item.pos().x(), 40.0)

        QTest.mouseRelease(
            view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            release_pos,
        )

        self.assertEqual(
            scene.last_move_intent,
            MoveClipIntent(
                clip_id="clip-video",
                new_start=Time.frames(10, view_model.edit_rate),
                target_track_id=None,
            ),
        )
        self.assertAlmostEqual(video_item.pos().x(), 0.0)
        self.assertEqual(scenario.project.to_dict(), before_project)
        self.assertIs(scene.view_model, view_model)
        view.close()

    def test_view_drag_unselected_clip_can_apply_app_coordinator_and_refresh_scene(self) -> None:
        app = self._ensure_app()

        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        from movix.app import TimelineEditCoordinator
        from movix.ui.qt import TimelineView

        scenario, view_model = self._make_view_model_with_clips()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
        )
        view = TimelineView(view_model)
        view.resize(800, 320)
        view.show()
        app.processEvents()
        results = []

        def apply_move_intent(intent: object) -> None:
            result = coordinator.apply_move_intent(intent)
            results.append(result)
            view.set_view_model(result.view_model)

        view.timeline_scene.move_intent_created.connect(apply_move_intent)
        scene = view.timeline_scene
        video_item = _clip_items_by_id(scene)["clip-video"]
        video_center = view.mapFromScene(video_item.sceneBoundingRect().center())
        release_pos = video_center + QPoint(40, 0)

        QTest.mousePress(
            view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            video_center,
        )
        QTest.mouseMove(view.viewport(), release_pos)
        app.processEvents()
        QTest.mouseRelease(
            view.viewport(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            release_pos,
        )
        app.processEvents()

        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].accepted)
        moved = scenario.project.get_timeline("timeline-1").get_item("clip-video")
        self.assertEqual(
            moved.timeline_range.start,
            Time.frames(10, view_model.edit_rate),
        )
        self.assertIs(view.timeline_scene.view_model, results[0].view_model)
        clips_by_id = {clip.id: clip for clip in results[0].view_model.clips}
        refreshed_item = _clip_items_by_id(view.timeline_scene)["clip-video"]
        self.assertEqual(refreshed_item.timeline_x, clips_by_id["clip-video"].x)
        view.close()


    def test_selected_left_handle_shows_trim_feedback_and_emits_start_intent(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import QPointF

        from movix.ui.qt import TimelineScene, TrimClipStartIntent

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        scene = TimelineScene(view_model)
        video_item = _clip_items_by_id(scene)["clip-video"]
        scene.select_clip("clip-video")
        original_rect = video_item.sceneBoundingRect()
        left_handle = QPointF(original_rect.left() + 1, original_rect.center().y())
        emitted: list[TrimClipStartIntent] = []
        scene.trim_start_intent_created.connect(emitted.append)

        handled = scene.handle_mouse_press(left_handle)
        moved = scene.handle_mouse_move(_offset(left_handle, 40))

        self.assertTrue(handled)
        self.assertTrue(moved)
        self.assertTrue(scene.has_active_drag)
        self.assertAlmostEqual(video_item.sceneBoundingRect().left(), original_rect.left() + 40)
        self.assertAlmostEqual(video_item.sceneBoundingRect().right(), original_rect.right())

        intent = scene.handle_mouse_release(_offset(left_handle, 40))
        expected = TrimClipStartIntent(
            clip_id="clip-video",
            new_start=Time.frames(10, view_model.edit_rate),
        )

        self.assertEqual(intent, expected)
        self.assertEqual(emitted, [expected])
        self.assertEqual(scene.last_trim_start_intent, expected)
        self.assertEqual(scene.take_trim_start_intent(), expected)
        self.assertIsNone(scene.last_trim_start_intent)
        self.assertIsNone(scene.last_move_intent)
        self.assertFalse(scene.has_active_drag)
        self.assertAlmostEqual(video_item.sceneBoundingRect().left(), original_rect.left())
        self.assertAlmostEqual(video_item.sceneBoundingRect().right(), original_rect.right())
        self.assertEqual(scenario.project.to_dict(), before_project)

    def test_selected_right_handle_shows_trim_feedback_and_emits_end_intent(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import QPointF

        from movix.ui.qt import TimelineScene, TrimClipEndIntent

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        scene = TimelineScene(view_model)
        video_item = _clip_items_by_id(scene)["clip-video"]
        scene.select_clip("clip-video")
        original_rect = video_item.sceneBoundingRect()
        right_handle = QPointF(original_rect.right() - 1, original_rect.center().y())
        emitted: list[TrimClipEndIntent] = []
        scene.trim_end_intent_created.connect(emitted.append)

        handled = scene.handle_mouse_press(right_handle)
        moved = scene.handle_mouse_move(_offset(right_handle, -40))

        self.assertTrue(handled)
        self.assertTrue(moved)
        self.assertTrue(scene.has_active_drag)
        self.assertAlmostEqual(video_item.sceneBoundingRect().left(), original_rect.left())
        self.assertAlmostEqual(video_item.sceneBoundingRect().right(), original_rect.right() - 40)

        intent = scene.handle_mouse_release(_offset(right_handle, -40))
        expected = TrimClipEndIntent(
            clip_id="clip-video",
            new_end=Time.frames(40, view_model.edit_rate),
        )

        self.assertEqual(intent, expected)
        self.assertEqual(emitted, [expected])
        self.assertEqual(scene.last_trim_end_intent, expected)
        self.assertEqual(scene.take_trim_end_intent(), expected)
        self.assertIsNone(scene.last_trim_end_intent)
        self.assertIsNone(scene.last_move_intent)
        self.assertFalse(scene.has_active_drag)
        self.assertAlmostEqual(video_item.sceneBoundingRect().left(), original_rect.left())
        self.assertAlmostEqual(video_item.sceneBoundingRect().right(), original_rect.right())
        self.assertEqual(scenario.project.to_dict(), before_project)

    def test_trim_intent_can_apply_coordinator_and_refresh_scene_from_core(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import QPointF

        from movix.app import TimelineEditCoordinator
        from movix.ui.qt import TimelineView

        scenario, view_model = self._make_view_model_with_clips()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
        )
        view = TimelineView(view_model)
        view.resize(800, 320)
        view.show()
        app.processEvents()
        results = []

        def apply_trim_start_intent(intent: object) -> None:
            result = coordinator.apply_trim_start_intent(intent)
            results.append(result)
            view.set_view_model(result.view_model)
            view.timeline_scene.select_clip(intent.clip_id)

        view.timeline_scene.trim_start_intent_created.connect(apply_trim_start_intent)
        view.timeline_scene.select_clip("clip-video")
        item = _clip_items_by_id(view.timeline_scene)["clip-video"]
        original_rect = item.sceneBoundingRect()
        left_handle = QPointF(original_rect.left() + 1, original_rect.center().y())

        view.timeline_scene.handle_mouse_press(left_handle)
        view.timeline_scene.handle_mouse_move(_offset(left_handle, 40))
        view.timeline_scene.handle_mouse_release(_offset(left_handle, 40))
        app.processEvents()

        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].accepted)
        trimmed = scenario.project.get_timeline("timeline-1").get_item("clip-video")
        self.assertEqual(trimmed.timeline_range.start, Time.frames(10, view_model.edit_rate))
        refreshed_item = _clip_items_by_id(view.timeline_scene)["clip-video"]
        self.assertGreater(refreshed_item.sceneBoundingRect().left(), original_rect.left())
        self.assertLess(refreshed_item.sceneBoundingRect().width(), original_rect.width())
        view.close()
    def test_selected_right_handle_can_extend_and_refresh_from_core(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import QPointF

        from movix.app import TimelineEditCoordinator
        from movix.ui.qt import TimelineView, TrimClipEndIntent

        scenario, view_model = self._make_view_model_with_clips()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.editor.timeline.id,
        )
        view = TimelineView(view_model)
        view.resize(800, 320)
        view.show()
        app.processEvents()
        results = []

        def apply_trim_end_intent(intent: object) -> None:
            result = coordinator.apply_trim_end_intent(intent)
            results.append(result)
            view.set_view_model(result.view_model)
            view.timeline_scene.select_clip(intent.clip_id)

        scene = view.timeline_scene
        scene.trim_end_intent_created.connect(apply_trim_end_intent)
        scene.select_clip("clip-video")
        item = _clip_items_by_id(scene)["clip-video"]
        original_rect = item.sceneBoundingRect()
        right_handle = QPointF(original_rect.right() - 1, original_rect.center().y())

        scene.handle_mouse_press(right_handle)
        scene.handle_mouse_move(_offset(right_handle, 40))
        self.assertAlmostEqual(
            item.sceneBoundingRect().right(), original_rect.right() + 40
        )
        intent = scene.handle_mouse_release(_offset(right_handle, 40))
        app.processEvents()

        expected = TrimClipEndIntent(
            clip_id="clip-video",
            new_end=Time.frames(60, view_model.edit_rate),
        )
        self.assertEqual(intent, expected)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0].accepted)
        extended = scenario.project.get_timeline("timeline-1").get_item("clip-video")
        self.assertEqual(extended.timeline_range.end, expected.new_end)
        self.assertEqual(extended.source_range.end, expected.new_end)
        refreshed_item = _clip_items_by_id(scene)["clip-video"]
        self.assertGreater(refreshed_item.sceneBoundingRect().width(), original_rect.width())
        view.close()

    def test_upper_track_trim_can_restore_and_overdrag_clamps_to_source_end(
        self,
    ) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtTest import QTest

        from movix.app import TimelineEditCoordinator
        from movix.core import Project
        from movix.ui.qt import TimelineView

        project = Project.load_json(
            Path(__file__).resolve().parents[1]
            / "fixtures"
            / "media"
            / "preview_project.movix.json"
        )
        coordinator = TimelineEditCoordinator(
            project=project,
            timeline_id="timeline-main",
        )
        edit_rate = project.get_timeline("timeline-main").edit_rate
        view = TimelineView(coordinator.build_view_model())
        view.resize(800, 320)
        view.show()
        app.processEvents()
        scene = view.timeline_scene
        results = []

        def apply_trim_end_intent(intent: Any) -> None:
            result = coordinator.apply_trim_end_intent(intent)
            results.append(result)
            view.set_view_model(result.view_model)
            scene.select_clip(intent.clip_id)

        def drag_right_handle(delta_x: int) -> None:
            item = _clip_items_by_id(scene)["clip-overlay"]
            rect = item.sceneBoundingRect()
            press_pos = view.mapFromScene(
                QPointF(rect.right() - 1, rect.center().y())
            )
            release_pos = QPoint(press_pos.x() + delta_x, press_pos.y())
            QTest.mousePress(
                view.viewport(),
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                press_pos,
            )
            QTest.mouseMove(view.viewport(), release_pos)
            QTest.mouseRelease(
                view.viewport(),
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
                release_pos,
            )
            app.processEvents()

        scene.trim_end_intent_created.connect(apply_trim_end_intent)
        scene.select_clip("clip-overlay")
        original_width = _clip_items_by_id(scene)[
            "clip-overlay"
        ].sceneBoundingRect().width()

        drag_right_handle(-8)
        inward_width = _clip_items_by_id(scene)[
            "clip-overlay"
        ].sceneBoundingRect().width()
        drag_right_handle(8)
        restored_width = _clip_items_by_id(scene)[
            "clip-overlay"
        ].sceneBoundingRect().width()
        drag_right_handle(-8)
        drag_right_handle(100)

        clip = project.get_timeline("timeline-main").get_item("clip-overlay")
        self.assertLess(inward_width, original_width)
        self.assertAlmostEqual(restored_width, original_width)
        self.assertTrue(all(result.accepted for result in results))
        self.assertEqual(clip.source_range.end, Time.seconds(2))
        self.assertGreater(
            _clip_items_by_id(scene)["clip-overlay"].sceneBoundingRect().width(),
            original_width,
        )
        undone = coordinator.undo()
        self.assertTrue(undone.accepted)
        clip = project.get_timeline("timeline-main").get_item("clip-overlay")
        self.assertEqual(clip.timeline_range.end, Time.frames(11, edit_rate))
        view.close()

    def test_selected_left_handle_can_extend_text_clip_and_emit_existing_intent(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import QPointF

        from movix.ui.qt import TimelineScene, TrimClipStartIntent

        scenario, view_model = self._make_view_model_with_clips()
        scene = TimelineScene(view_model)
        scene.select_clip("clip-subtitle")
        item = _clip_items_by_id(scene)["clip-subtitle"]
        original_rect = item.sceneBoundingRect()
        left_handle = QPointF(original_rect.left() + 1, original_rect.center().y())

        scene.handle_mouse_press(left_handle)
        scene.handle_mouse_move(_offset(left_handle, -40))
        self.assertAlmostEqual(item.sceneBoundingRect().left(), original_rect.left() - 40)
        intent = scene.handle_mouse_release(_offset(left_handle, -40))

        self.assertEqual(
            intent,
            TrimClipStartIntent(
                clip_id="clip-subtitle",
                new_start=Time.frames(15, view_model.edit_rate),
            ),
        )

    def test_delete_key_emits_intent_for_selected_clip_without_mutating_project(
        self,
    ) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from movix.ui import DeleteClipIntent
        from movix.ui.qt import TimelineView

        scenario, view_model = self._make_view_model_with_clips()
        before_project = scenario.project.to_dict()
        view = TimelineView(view_model)
        emitted: list[DeleteClipIntent] = []
        view.delete_intent_created.connect(emitted.append)
        view.resize(800, 320)
        view.show()
        view.setFocus()
        app.processEvents()
        view.timeline_scene.select_clip("clip-video")

        QTest.keyClick(view, Qt.Key.Key_Delete)
        app.processEvents()

        self.assertEqual(emitted, [DeleteClipIntent(clip_id="clip-video")])
        self.assertEqual(scenario.project.to_dict(), before_project)
        self.assertEqual(view.timeline_scene.selected_clip_id, "clip-video")
        view.close()

    def test_delete_key_ignores_empty_selection_and_active_drag(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from movix.ui import DeleteClipIntent
        from movix.ui.qt import TimelineView

        _, view_model = self._make_view_model_with_clips()
        view = TimelineView(view_model)
        emitted: list[DeleteClipIntent] = []
        view.delete_intent_created.connect(emitted.append)
        view.resize(800, 320)
        view.show()
        view.setFocus()
        app.processEvents()

        QTest.keyClick(view, Qt.Key.Key_Delete)
        self.assertEqual(emitted, [])

        scene = view.timeline_scene
        scene.select_clip("clip-video")
        clip_item = _clip_items_by_id(scene)["clip-video"]
        center = clip_item.sceneBoundingRect().center()
        self.assertTrue(scene.handle_mouse_press(center))
        self.assertTrue(scene.has_active_drag)

        QTest.keyClick(view, Qt.Key.Key_Delete)
        app.processEvents()

        self.assertEqual(emitted, [])
        scene.handle_mouse_release(center)
        view.close()

    def test_delete_intent_can_apply_coordinator_and_refresh_media_and_text_clips(
        self,
    ) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        from movix.app import TimelineEditCoordinator
        from movix.ui.qt import TimelineView

        scenario, view_model = self._make_view_model_with_clips()
        coordinator = TimelineEditCoordinator(
            project=scenario.project,
            timeline_id=scenario.timeline.id,
        )
        view = TimelineView(view_model)
        results = []

        def apply_delete_intent(intent: object) -> None:
            result = coordinator.apply_delete_intent(intent)
            results.append(result)
            view.set_view_model(result.view_model)
            if not result.accepted:
                try:
                    view.timeline_scene.select_clip(intent.clip_id)
                except ValueError:
                    pass

        view.delete_intent_created.connect(apply_delete_intent)
        view.resize(800, 320)
        view.show()
        view.setFocus()
        app.processEvents()

        for clip_id in ("clip-video", "clip-subtitle"):
            view.timeline_scene.select_clip(clip_id)
            QTest.keyClick(view, Qt.Key.Key_Delete)
            app.processEvents()

        self.assertEqual(len(results), 2)
        self.assertTrue(all(result.accepted for result in results))
        self.assertEqual(_clip_items_by_id(view.timeline_scene), {})
        self.assertIsNone(view.timeline_scene.selected_clip_id)
        self.assertTrue(coordinator.is_dirty)

        undone = coordinator.undo()
        view.set_view_model(undone.view_model)
        self.assertTrue(undone.accepted)
        self.assertEqual(set(_clip_items_by_id(view.timeline_scene)), {"clip-subtitle"})
        self.assertIsNone(view.timeline_scene.selected_clip_id)

        redone = coordinator.redo()
        view.set_view_model(redone.view_model)
        self.assertTrue(redone.accepted)
        self.assertEqual(_clip_items_by_id(view.timeline_scene), {})
        self.assertIsNone(view.timeline_scene.selected_clip_id)
        view.close()

    def test_qt_layer_does_not_bypass_intents_for_delete(self) -> None:
        qt_root = Path(__file__).resolve().parents[2] / "src" / "movix" / "ui" / "qt"
        source = "\n".join(
            path.read_text(encoding="utf-8") for path in qt_root.glob("*.py")
        )

        self.assertNotIn("TimelineEditor", source)
        self.assertNotIn("TimelineEditSession", source)
        self.assertNotIn(".delete_clip(", source)

    def _ensure_app(self) -> Any:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from PySide6.QtWidgets import QApplication

        return QApplication.instance() or QApplication([])

    def _make_view_model_with_clips(self) -> tuple[Scenario, TimelineViewModel]:
        scenario = make_scenario()
        scenario.editor.insert_media_clip(
            clip_id="clip-video",
            track_id=scenario.video_track.id,
            asset_id=scenario.asset.id,
            stream_id="video-0",
            at=Time.seconds(0),
            source_range=TimeRange(Time.seconds(0), Time.seconds(2)),
            name="Hero shot",
        )
        scenario.editor.insert_text_clip(
            clip_id="clip-subtitle",
            track_id=scenario.subtitle_track.id,
            text="Movix v2",
            timeline_range=TimeRange(Time.seconds(1), Time.seconds(2)),
            name="Opening subtitle",
        )
        return scenario, TimelineViewModel.from_timeline(scenario.editor.timeline)


def _clip_items_by_id(scene: Any) -> dict[str, Any]:
    return {
        item.clip_id: item
        for item in scene.items()
        if isinstance(getattr(item, "clip_id", None), str)
    }


def _text_item(scene: Any, text: str) -> Any:
    from PySide6.QtWidgets import QGraphicsSimpleTextItem

    for item in scene.items():
        if isinstance(item, QGraphicsSimpleTextItem) and item.text() == text:
            return item
    raise AssertionError(f"Text item not found: {text}")


def _texts(scene: Any) -> set[str]:
    from PySide6.QtWidgets import QGraphicsSimpleTextItem

    return {
        item.text()
        for item in scene.items()
        if isinstance(item, QGraphicsSimpleTextItem)
    }


def _item_count(scene: Any, item_type: type[Any]) -> int:
    return sum(1 for item in scene.items() if isinstance(item, item_type))

def _background_z_at(scene: Any, item: Any) -> float:
    from PySide6.QtWidgets import QGraphicsRectItem

    candidates = [
        value.zValue()
        for value in scene.items(item.sceneBoundingRect().center())
        if isinstance(value, QGraphicsRectItem)
    ]
    if not candidates:
        raise AssertionError("Background item not found")
    return max(candidates)


def _max_line_z(scene: Any) -> float:
    from PySide6.QtWidgets import QGraphicsLineItem

    values = [
        item.zValue()
        for item in scene.items()
        if isinstance(item, QGraphicsLineItem)
    ]
    if not values:
        raise AssertionError("Line item not found")
    return max(values)


def _view_pixel_at_scene(view: Any, scene_pos: Any) -> int:
    image = view.viewport().grab().toImage()
    point = view.mapFromScene(scene_pos)
    return image.pixel(point.x(), point.y())


def _view_region_signature(view: Any, scene_rect: Any) -> tuple[int, ...]:
    image = view.viewport().grab().toImage()
    top_left = view.mapFromScene(scene_rect.topLeft())
    bottom_right = view.mapFromScene(scene_rect.bottomRight())
    x0 = max(0, min(top_left.x(), bottom_right.x()))
    x1 = min(image.width() - 1, max(top_left.x(), bottom_right.x()))
    y0 = max(0, min(top_left.y(), bottom_right.y()))
    y1 = min(image.height() - 1, max(top_left.y(), bottom_right.y()))
    return tuple(
        image.pixel(x, y)
        for y in range(y0, y1 + 1)
        for x in range(x0, x1 + 1)
    )

def _offset(point: Any, dx: int, dy: int = 0) -> Any:
    from PySide6.QtCore import QPointF

    return QPointF(point.x() + dx, point.y() + dy)
