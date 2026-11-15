"""Native layout containment through real Workspace resize and drag intents."""

from pathlib import Path
import shutil

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QScrollArea,
    QPushButton,
    QSplitterHandle,
    QToolButton,
)

from movix.export import ExportError, ExportState, ExportStatus
from movix.ui.qt import ExportPanel, WorkspaceWindow
from movix.ui.qt._translation import _QtTranslationOwner
from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner
from tests.ui.support.semantic import QtSemanticDriver, WorkspaceDriver


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
@pytest.mark.parametrize(
    "size", [(1920, 1080), (1280, 720), (1200, 720), (1024, 680)]
)
def test_workspace_layout_contains_controls_at_pane_limits(
    qt_application: QApplication,
    tmp_path: Path,
    locale: str,
    size: tuple[int, int],
) -> None:
    qapp = qt_application
    theme = _QtSemanticThemeOwner(application=qapp)
    translation = _QtTranslationOwner(application=qapp, _locale_name=locale)
    fixtures = Path(__file__).parents[1] / "fixtures" / "media"
    for name in ("av_multistream.mp4", "linked_av_project.movix.json"):
        shutil.copy2(fixtures / name, tmp_path / name)
    window = WorkspaceWindow()
    window.resize(*size)
    window.show()
    driver = WorkspaceDriver(window, application=qapp)
    try:
        assert window.open_project(
            tmp_path / "linked_av_project.movix.json"
        ) is not None
        driver.process_events()
        media = driver.media_panel()
        media.double_click_asset(media.root.projections[0].asset_id)
        driver.wait_for(
            lambda: (
                not driver.source_monitor().is_empty()
                and driver.source_monitor().media_status() != "empty"
            ),
            description="activated Source asset and media status",
        )
        runtime = window._current_runtime()
        layout = runtime.workspace_layout
        session_owner = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id
        )
        initial_state = session_owner.observe().state
        initial_source = driver.source_monitor().projection
        initial_patch = driver.source_monitor().patch_projection()

        def check() -> None:
            # Drain layout requests from nested height-for-width controls.
            for _ in range(8):
                driver.process_events()
            assert driver.layout_violations() == ()
            source = driver.source_monitor().root
            if source.isVisible():
                for name in (
                    "mark-in", "mark-out", "clear-range", "append",
                    "insert", "overwrite", "prev-frame", "play", "pause",
                    "next-frame",
                ):
                    button = source.findChild(
                        QPushButton, f"movix-source-{name}"
                    )
                    assert button is not None and button.isVisible()
                    assert source.rect().contains(
                        button.mapTo(source, button.rect().topLeft())
                    )
                    assert source.rect().contains(
                        button.mapTo(source, button.rect().bottomRight())
                    )
                    parent = button.parentWidget()
                    while parent is not None and parent is not source:
                        assert not isinstance(parent, QScrollArea)
                        parent = parent.parentWidget()

        def drag(handle: QSplitterHandle, delta: QPoint) -> None:
            start = window.mapFromGlobal(
                handle.mapToGlobal(handle.rect().center())
            )
            surface = window.windowHandle()
            QTest.mousePress(surface, Qt.MouseButton.LeftButton, pos=start)
            QTest.mouseMove(surface, start + delta)
            QTest.mouseRelease(
                surface, Qt.MouseButton.LeftButton, pos=start + delta
            )
            check()

        check()
        if driver.active_monitor_segment() != "both":
            driver.switch_monitor_segment("program")
            check()
            driver.switch_monitor_segment("source")
        export = driver.find_child(
            QToolButton, "movix-window-export-button"
        )
        driver._click_widget(export, description="open Export")
        check()
        back = driver.find_child(QToolButton, "movix-export-back-button")
        driver._click_widget(back, description="return from Export")
        # Handle 1 belongs to the collapsed assistant column; the visible
        # Media/Main boundary is handle 2.
        media_handle = layout.workspace_splitter.handle(layout._MAIN_PANE_INDEX)
        drag(media_handle, QPoint(-1000, 0))
        drag(layout.root_splitter.handle(1), QPoint(0, -1000))
        if driver.active_monitor_segment() != "both":
            driver.switch_monitor_segment("program")
            check()
            driver.switch_monitor_segment("source")
        drag(layout.root_splitter.handle(1), QPoint(0, 300))
        drag(media_handle, QPoint(160, 0))
        window.resize(1920, 1080)
        check()
        assert session_owner.observe().state == initial_state
        assert driver.source_monitor().projection == initial_source
        assert driver.source_monitor().patch_projection() == initial_patch
        source = driver.source_monitor()
        source.step_next_frame()
        source.mark_in()
        source.step_next_frame()
        source.mark_out()
        for width in (1180, 1120, 1024, 1280):
            window.resize(width, 680)
            check()
        assert session_owner.observe().state == initial_state
    finally:
        window.close()
        driver.process_events()
        translation.close()
        theme._restore_application_visuals()


def test_export_long_failure_remains_readable_in_short_panel(
    qt_application: QApplication,
) -> None:
    panel = ExportPanel()
    token = object()
    panel._product_bind(token)
    state = ExportState(
        job_id="layout-failure",
        status=ExportStatus.ERROR,
        progress=None,
        target_path="output.mp4",
        error=ExportError(
            code="export_disk_full",
            message="The output could not be written. " * 30,
            phase="publish",
        ),
    )
    panel._product_project_task(
        token,
        state=state,
        current_canvas_row=0,
        job_canvas_text="1920 × 1080",
        receipt_output_size_bytes=None,
    )
    panel.resize(300, 272)
    panel.show()
    driver = QtSemanticDriver(panel, application=qt_application)
    try:
        for _ in range(8):
            driver.process_events()
        assert driver.layout_violations() == ()
        scroll = driver.find_child(QScrollArea, "movix-export-scroll")
        assert scroll.verticalScrollBar().maximum() > 0
        receipt = driver.find_child(QLabel, "movix-export-receipt")
        driver._scroll_to_widget(receipt, description="output receipt")
        assert scroll.viewport().rect().contains(
            receipt.mapTo(scroll.viewport(), receipt.rect().center())
        )
        assert driver.layout_violations() == ()
    finally:
        panel._product_release(token)
        panel.close()
