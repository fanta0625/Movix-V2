from __future__ import annotations

import importlib.util
import os
from typing import Any
from unittest import TestCase, skipIf

from movix.core import Time, TimeRange
from movix.ui.viewmodel import TimelineViewModel

from tests.core.support import Scenario, make_scenario


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None


@skipIf(not PYSIDE6_AVAILABLE, "PySide6 is not installed")
class QtTimelineViewerSmokeTests(TestCase):
    def test_scene_and_view_can_render_view_model(self) -> None:
        app = self._ensure_app()
        self.assertIsNotNone(app)

        _, view_model = self._make_view_model_with_clips()

        from PySide6.QtWidgets import (
            QGraphicsLineItem,
            QGraphicsRectItem,
            QGraphicsSimpleTextItem,
        )

        from movix.ui.qt import TimelineScene, TimelineView

        scene = TimelineScene(view_model)
        rect_items = [item for item in scene.items() if isinstance(item, QGraphicsRectItem)]
        line_items = [item for item in scene.items() if isinstance(item, QGraphicsLineItem)]
        text_items = [
            item for item in scene.items() if isinstance(item, QGraphicsSimpleTextItem)
        ]

        self.assertGreaterEqual(len(rect_items), len(view_model.tracks) + len(view_model.clips))
        self.assertGreaterEqual(len(line_items), len(view_model.ticks))
        self.assertTrue(any(item.text() == "Hero shot" for item in text_items))
        self.assertTrue(any(item.text() == "Opening subtitle" for item in text_items))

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
        self.assertTrue(video_item.isSelected())
        self.assertFalse(subtitle_item.isSelected())
        self.assertGreater(video_item.pen().widthF(), normal_video_pen_width)

        scene.select_at(subtitle_item.sceneBoundingRect().center())

        self.assertEqual(scene.selected_clip_id, "clip-subtitle")
        self.assertFalse(video_item.isSelected())
        self.assertTrue(subtitle_item.isSelected())
        self.assertLess(video_item.pen().widthF(), subtitle_item.pen().widthF())

        cleared = scene.select_at(QPointF(1, 1))

        self.assertIsNone(cleared)
        self.assertIsNone(scene.selected_clip_id)
        self.assertFalse(video_item.isSelected())
        self.assertFalse(subtitle_item.isSelected())
        self.assertEqual(scenario.project.to_dict(), before_project)

    def test_view_left_click_selects_clip_and_blank_click_clears(self) -> None:
        app = self._ensure_app()

        from PySide6.QtCore import QPointF, Qt
        from PySide6.QtTest import QTest

        from movix.ui.qt import TimelineView

        _, view_model = self._make_view_model_with_clips()
        view = TimelineView(view_model)
        view.resize(800, 320)
        view.show()
        app.processEvents()

        clip_items = _clip_items_by_id(view.timeline_scene)
        video_center = view.mapFromScene(
            clip_items["clip-video"].sceneBoundingRect().center()
        )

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
        view.close()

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
