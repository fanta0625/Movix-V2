from __future__ import annotations

from shutil import copyfile
from fractions import Fraction
from pathlib import Path

import pytest


def test_workspace_presentation_scale_is_one_shot_per_tab(
    tmp_path: Path,
    qt_application: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("PySide6")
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

    tabs = window.workspace.observe().tabs
    assert len(tabs) == 2
    first = window._tabs_by_id[tabs[0].tab_id]
    second = window._tabs_by_id[tabs[1].tab_id]
    proposals: dict[str, list[Fraction]] = {
        first.tab_id: [],
        second.tab_id: [],
    }
    for runtime in (first, second):
        original = runtime.view._propose_horizontal_scale
        recorded = proposals[runtime.tab_id]

        def record(
            scale: Fraction,
            *,
            _original=original,
            _recorded=recorded,
        ) -> None:
            _recorded.append(scale)
            _original(scale)

        monkeypatch.setattr(runtime.view, "_propose_horizontal_scale", record)

    window.show()
    for _ in range(8):
        qt_application.processEvents()

    presentation_scale = Fraction(5, 2)
    assert second.view._workspace_content_framed
    assert proposals[second.tab_id] == [presentation_scale]
    assert not first.view._workspace_content_framed
    assert proposals[first.tab_id] == []

    second.view.zoom_in()
    for _ in range(3):
        qt_application.processEvents()
    scrollbar = second.view.horizontalScrollBar()
    assert scrollbar.maximum() > 0
    scrollbar.setValue(max(1, scrollbar.maximum() // 3))
    for _ in range(3):
        qt_application.processEvents()
    assert second.view._horizontal_scale == Fraction(3, 1)
    assert second.view._viewport_offset[0] > 0

    window._sync_from_workspace()
    for _ in range(3):
        qt_application.processEvents()
    assert second.view._horizontal_scale == Fraction(3, 1)
    assert second.view._viewport_offset[0] > 0
    assert proposals[second.tab_id].count(presentation_scale) == 1

    window.resize(1_024, 680)
    for _ in range(4):
        qt_application.processEvents()
    assert second.view._horizontal_scale == Fraction(3, 1)
    assert second.view._viewport_offset[0] > 0
    assert second.view.horizontalScrollBar().value() > 0

    window.hide()
    for _ in range(2):
        qt_application.processEvents()
    window.show()
    for _ in range(4):
        qt_application.processEvents()
    assert second.view._horizontal_scale == Fraction(3, 1)
    assert second.view._viewport_offset[0] > 0
    assert proposals[second.tab_id].count(presentation_scale) == 1

    window.tab_widget.setCurrentWidget(first.page)
    for _ in range(4):
        qt_application.processEvents()
    assert first.view._workspace_content_framed
    assert proposals[first.tab_id] == [presentation_scale]

    window.tab_widget.setCurrentWidget(second.page)
    for _ in range(4):
        qt_application.processEvents()
    assert second.view._horizontal_scale == Fraction(3, 1)
    assert second.view._viewport_offset[0] > 0
    assert second.view.horizontalScrollBar().value() > 0
    assert proposals[second.tab_id].count(presentation_scale) == 1

    window.hide()
    window.deleteLater()
    qt_application.processEvents()
