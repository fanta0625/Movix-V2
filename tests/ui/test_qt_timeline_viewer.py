from __future__ import annotations

import importlib.util
import os
from unittest import TestCase, skipIf

from movix.core import Time, TimeRange
from movix.ui.viewmodel import TimelineViewModel

from tests.core.support import make_scenario


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None


@skipIf(not PYSIDE6_AVAILABLE, "PySide6 is not installed")
class QtTimelineViewerSmokeTests(TestCase):
    def test_scene_and_view_can_render_view_model(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

        from PySide6.QtWidgets import (
            QApplication,
            QGraphicsLineItem,
            QGraphicsRectItem,
            QGraphicsSimpleTextItem,
        )

        from movix.ui.qt import TimelineScene, TimelineView

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)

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
        view_model = TimelineViewModel.from_timeline(scenario.editor.timeline)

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
