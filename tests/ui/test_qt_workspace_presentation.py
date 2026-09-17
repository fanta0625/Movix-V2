from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from shutil import copyfile

import pytest


def test_workspace_viewport_starts_at_one_x_and_resets_on_reopen(
    tmp_path: Path,
    qt_application: object,
) -> None:
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QScrollBar
    from movix.ui.qt import WorkspaceWindow

    source = Path("tests/fixtures/media/av_sync_preview_project.movix.json")
    paths = tuple(
        tmp_path / name
        for name in ("first.movix.json", "second.movix.json")
    )
    for path in paths:
        copyfile(source, path)

    window = WorkspaceWindow()
    assert window.open_project(paths[0]) is not None
    assert window.open_project(paths[1]) is not None
    window.resize(1_200, 820)
    window.show()
    for _ in range(8):
        qt_application.processEvents()

    tabs = window.workspace.observe().tabs
    assert len(tabs) == 2
    first = window._tabs_by_id[tabs[0].tab_id]
    second = window._tabs_by_id[tabs[1].tab_id]
    second = window._tabs_by_id[tabs[1].tab_id]
    envelope = second.render_owner.envelope
    assert envelope is not None
    initial_scale = envelope.viewport.horizontal_scale
    assert not hasattr(second.timeline, "_workspace_content_framed")
    assert isinstance(second.timeline._horizontal_scrollbar, QScrollBar)
    assert isinstance(second.timeline._vertical_scrollbar, QScrollBar)
    assert second.timeline._scrollbar_layout is not None
    second.timeline.setFocus()
    second.timeline.zoom_in()
    for _ in range(4):
        qt_application.processEvents()
    zoomed = second.render_owner.envelope
    assert zoomed is not None
    assert zoomed.viewport.horizontal_scale == initial_scale * Fraction(6, 5)

    window.hide()
    for _ in range(2):
        qt_application.processEvents()
    window.show()
    for _ in range(4):
        qt_application.processEvents()
    preserved = second.render_owner.envelope
    assert preserved is not None
    assert preserved.viewport.horizontal_scale == initial_scale * Fraction(6, 5)

    assert window.close_current()
    for _ in range(4):
        qt_application.processEvents()
    assert window.open_project(paths[1]) is not None
    for _ in range(4):
        qt_application.processEvents()
    reopened = window._current_runtime()
    assert reopened is not None
    reopened_envelope = reopened.render_owner.envelope
    assert reopened_envelope is not None
    assert reopened_envelope.viewport.horizontal_scale == initial_scale

    window.hide()
    window.deleteLater()
    qt_application.processEvents()
