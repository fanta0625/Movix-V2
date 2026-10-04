"""Component tests for the Q1-A ``SourceAudioSelectionControl``.

These assert the control's **intents only** (view action vs. ordered placement
selection). They are deliberately separate from the full Source workflow
evidence, which drives the runtime's coordinator/range owner. The control is
constructed standalone here; its official panel wiring is deferred to the
unified atomic switch.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from movix.ui.qt._source_audio_selection import SourceAudioSelectionControl
from movix.ui.qt.source_monitor_adapter import PatchStreamOption


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _option(stream_id: str, name: str) -> PatchStreamOption:
    return PatchStreamOption(stream_id=stream_id, name=name, kind="audio")


def test_view_action_and_selection_action_are_distinct(
    qapp: QApplication,
) -> None:
    control = SourceAudioSelectionControl()
    control.resize(520, 64)
    control.show()

    viewed: list[str] = []
    toggled: list[tuple[str, bool]] = []
    control.viewed_stream_changed.connect(viewed.append)
    control.selection_toggled.connect(
        lambda stream_id, checked: toggled.append((stream_id, checked))
    )
    options = (_option("stream-a1", "A1"), _option("stream-a2", "A2"))
    control.set_streams(options, ("stream-a1",), "stream-a1", True)
    qapp.processEvents()

    # A real keyboard view action emits only the view intent.
    combo = control.view_combo()
    combo.setFocus()
    QTest.keyClick(combo, Qt.Key.Key_Home)
    QTest.keyClick(combo, Qt.Key.Key_Down)
    QTest.keyClick(combo, Qt.Key.Key_Return)
    qapp.processEvents()
    assert viewed[-1] == "stream-a2"
    assert toggled == []

    # A real click on the checkable button emits only the selection intent.
    button = control.selection_button("stream-a2")
    assert button is not None
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert toggled[-1] == ("stream-a2", True)
    assert viewed[-1] == "stream-a2"

    # Repopulating the projection never emits a user intent.
    viewed.clear()
    toggled.clear()
    control.set_streams(options, ("stream-a1", "stream-a2"), "stream-a2", True)
    qapp.processEvents()
    assert viewed == []
    assert toggled == []
    assert control.count_text() == "2 selected"

    # Disabling the patch disables both controls without emitting.
    control.set_streams(options, ("stream-a1", "stream-a2"), "stream-a2", False)
    qapp.processEvents()
    assert control.view_combo().isEnabled() is False
    assert button.isEnabled() is False
    assert toggled == []

    # A single candidate hides the whole control.
    control.set_streams(
        (_option("stream-a1", "A1"),), ("stream-a1",), "stream-a1", True
    )
    qapp.processEvents()
    assert control.isVisible() is False

    control.close()


def test_many_audio_streams_use_one_horizontal_selection_row(
    qt_application: QApplication,
) -> None:
    from PySide6.QtWidgets import QScrollArea

    from tests.ui.support.semantic import QtSemanticDriver

    control = SourceAudioSelectionControl()
    options = tuple(_option(f"audio-{i}", f"Audio {i}") for i in range(12))
    control.set_streams(options, ("audio-0",), "audio-0", True)
    toggled = []
    control.selection_toggled.connect(
        lambda stream_id, checked: toggled.append((stream_id, checked))
    )
    control.resize(360, 80)
    control.show()
    driver = QtSemanticDriver(control, application=qt_application)
    driver.process_events()
    try:
        assert driver.layout_violations() == ()
        last = control.selection_button("audio-11")
        assert last is not None
        scroll = driver.find_child(
            QScrollArea, "movix-source-audio-stream-list"
        )
        driver._click_widget(last, description="last audio selection")
        assert toggled == [("audio-11", True)]
        assert scroll.horizontalScrollBar().value() > 0
        assert scroll.verticalScrollBar().maximum() == 0
        assert scroll.viewport().rect().contains(
            last.mapTo(scroll.viewport(), last.rect().center())
        )
        # Tab traversal must expose a clipped stream without pointer scrolling.
        QTest.keyClick(last, Qt.Key.Key_Tab)
        driver.process_events()
        for _ in range(len(options) + 3):
            focused = control.focusWidget()
            if focused is last:
                break
            assert focused is not None
            QTest.keyClick(focused, Qt.Key.Key_Tab)
            driver.process_events()
        assert control.focusWidget() is last
        assert scroll.viewport().rect().contains(
            last.mapTo(scroll.viewport(), last.rect().center())
        )
        QTest.keyClick(last, Qt.Key.Key_Space)
        driver.process_events()
        assert toggled == [("audio-11", True), ("audio-11", False)]
        assert driver.layout_violations() == ()
    finally:
        control.close()
