"""Real Workspace controls for controlled animation stickers (TGC-UC-003)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6 and the native media module are required",
)

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "media"
_ANIMATION = _FIXTURES / "animation"


def _project(tmp_path: Path) -> Path:
    data = json.loads(
        (_FIXTURES / "preview_project.movix.json").read_text(encoding="utf-8")
    )
    data["schema"] = "movix.project.v0.19"
    data["animation_resources"] = []
    target = tmp_path / "sticker_project.movix.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return target


def _open(window: Any, application: Any, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)
    driver.open_inspector_page("text")
    panel = driver.find_child(
        __import__(
            "PySide6.QtWidgets", fromlist=["QWidget"]
        ).QWidget,
        "movix-animation-sticker-panel",
        semantic="animation sticker panel",
    )
    return driver, panel


def _session(window: Any) -> Any:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _project_value(window: Any) -> Any:
    return _session(window).observe().project


def test_import_preview_add_and_apply(monkeypatch, qt_application, tmp_path) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QFileDialog, QLineEdit

    from movix.core import AnimationStickerObject
    from movix.ui.qt import WorkspaceWindow

    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *_a, **_k: (str(_ANIMATION / "mover.json"), "")),
    )
    window = WorkspaceWindow()
    try:
        driver, panel = _open(window, qt_application, _project(tmp_path))
        import_button = driver.find_child(
            __import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton,
            "movix-animation-import",
            semantic="import animation",
        )
        driver._click_widget(import_button, description="import animation")
        driver.wait_for(
            lambda: len(_project_value(window).animation_resources) == 1,
            description="the animation resource to be imported",
        )
        resource = _project_value(window).animation_resources[0]
        assert resource.frame_count == 60
        resource_list = panel.findChild(
            __import__("PySide6.QtWidgets", fromlist=["QListWidget"]).QListWidget,
            "movix-animation-resources",
        )
        assert resource_list.count() == 1

        # Hover the card: the preview must show a real rasterized frame.
        item = resource_list.item(0)
        rect = resource_list.visualItemRect(item)
        QTest.mouseMove(resource_list.viewport(), rect.center())
        driver.wait_for(
            lambda: not panel.findChild(
                __import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel,
                "movix-animation-preview",
            ).pixmap().isNull(),
            description="a real animation preview frame",
        )

        add_button = panel.findChild(
            __import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton,
            "movix-animation-add",
        )
        driver._click_widget(add_button, description="add sticker")
        driver.wait_for(
            lambda: any(
                isinstance(item, AnimationStickerObject)
                for track in _project_value(window).timeline.graphics_tracks
                for item in track.graphics_objects
            ),
            description="the animation sticker to be added",
        )
        sticker = next(
            item
            for track in _project_value(window).timeline.graphics_tracks
            for item in track.graphics_objects
            if isinstance(item, AnimationStickerObject)
        )
        assert sticker.resource_id == resource.id

        driver.wait_for(
            lambda: panel.findChild(
                __import__("PySide6.QtWidgets", fromlist=["QLineEdit"]).QLineEdit,
                "movix-animation-speed",
            ).isVisible(),
            description="the sticker editor to appear",
        )
        speed = panel.findChild(QLineEdit, "movix-animation-speed")
        driver._click_widget(speed, description="speed field")
        speed.selectAll()
        QTest.keyClicks(speed, "2")
        apply_button = panel.findChild(
            __import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton,
            "movix-animation-apply",
        )
        driver._click_widget(apply_button, description="apply sticker")
        driver.wait_for(
            lambda: _sticker(window).playback.speed.numerator == 2,
            description="the speed edit to commit",
        )
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: _sticker(window).playback.speed.numerator == 1,
            description="the speed edit to be undone",
        )
        driver.press_redo_shortcut()
        driver.wait_for(
            lambda: _sticker(window).playback.speed.numerator == 2,
            description="the speed edit to be redone",
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def _sticker(window: Any) -> Any:
    from movix.core import AnimationStickerObject

    return next(
        item
        for track in _project_value(window).timeline.graphics_tracks
        for item in track.graphics_objects
        if isinstance(item, AnimationStickerObject)
    )


def test_unsupported_document_is_rejected_without_side_effects(
    monkeypatch, qt_application, tmp_path
) -> None:
    from PySide6.QtWidgets import QFileDialog, QLabel

    from movix.ui.qt import WorkspaceWindow

    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        staticmethod(
            lambda *_a, **_k: (
                str(_ANIMATION / "unsupported_effect.json"),
                "",
            )
        ),
    )
    window = WorkspaceWindow()
    try:
        driver, panel = _open(window, qt_application, _project(tmp_path))
        before = _project_value(window).animation_resources
        import_button = panel.findChild(
            __import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton,
            "movix-animation-import",
        )
        driver._click_widget(import_button, description="import unsupported animation")
        feedback = panel.findChild(QLabel, "movix-animation-feedback")
        driver.wait_for(
            lambda: "lottie_feature_unsupported" in feedback.text(),
            description="the typed unsupported-feature failure",
        )
        assert _project_value(window).animation_resources == before
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
