"""Uncommitted graphics drafts change the real accepted Program frame.

Owner: ``movix.ui.qt``. These tests drive the formal Workspace Program Monitor
and the Inspector through the semantic Drivers and assert on the accepted
``QImage`` produced by the shared native graphics stage: typing an unapplied
background colour must repaint the Program frame, Cancel must restore the
persisted colour, Apply must commit exactly one transaction, and no stale echo
may survive a cleared draft. ``create_project_semantic_snapshot`` proves the
uncommitted draft never becomes Project content.

Offscreen passing is regression evidence only, not physical GUI/DPI acceptance.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

from movix.core import Time, create_project_semantic_snapshot
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.preview_caption_project import preview_caption_projects
from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_preview_graphics_pixels import (
    GRAPHIC_ID,
    GRAPHIC_START_FRACTION,
    GRAPHIC_DURATION_FRACTION,
    _graphics_project,
    _pixel,
    _raw,
    _solid_graphic_document,
)
from tests.ui.test_qt_workspace_window import _dispose_window


pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for Preview pixels",
)

# A time inside both the fixture clip and the graphics object.
SAMPLE_TIME = Fraction(7, 25)
# A full-canvas solid object at full opacity: its fill decides the frame.
BLACK = {"red": 0, "green": 0, "blue": 0, "alpha": 255}
GREEN = {"red": 0, "green": 255, "blue": 0, "alpha": 255}
LOWER_ID = "graphic-preview-lower"
SAMPLE_POINTS = ((960, 540), (300, 200), (1600, 860))


def _document(color: dict[str, int], object_id: str = GRAPHIC_ID) -> dict[str, object]:
    document = _solid_graphic_document(
        start=GRAPHIC_START_FRACTION,
        duration=GRAPHIC_DURATION_FRACTION,
        color=color,
        opacity=Fraction(1),
    )
    if object_id != GRAPHIC_ID:
        document["id"] = object_id
    return document


def _write_project(directory: Path, *, stacked_object: bool = False) -> Path:
    document_path, _caption_project = preview_caption_projects(
        directory, family="Segoe UI"
    )
    name = (
        "graphics_draft_stack.movix.json"
        if stacked_object
        else "graphics_draft_pixels.movix.json"
    )
    target = _graphics_project(
        document_path,
        directory / name,
        object_document=_document(BLACK),
    )
    if stacked_object:
        # Two Graphics Tracks make two objects visible at the sample time. The
        # drafted object lives on the LAST (top) track so its fill decides the
        # sampled Program pixels, and the lower one stays as the switch target.
        data = json.loads(target.read_text(encoding="utf-8"))
        first = next(
            track
            for track in data["timeline"]["tracks"]
            if track["kind"] == "graphics"
        )
        top = json.loads(json.dumps(first))
        top["id"] = "track-graphics-preview-2"
        top["name"] = "G2"
        top["graphics"] = {"objects": [_document(BLACK)]}
        first["graphics"] = {
            "objects": [_document(BLACK, object_id=LOWER_ID)]
        }
        data["timeline"]["tracks"].append(top)
        target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return target


def _frame_sample(preview: Any) -> tuple[tuple[int, int, int], ...] | None:
    frame = preview.root.qt_av_frame
    if frame is None:
        return None
    raw = None
    if getattr(frame, "image", None) is None:
        return None
    try:
        raw = _raw(frame)
    except Exception:  # pragma: no cover - frame not ready for sampling
        return None
    if len(raw) < 1920 * 1080 * 3:
        return None
    return tuple(_pixel(raw, x, y) for x, y in SAMPLE_POINTS)


def _open(window: WorkspaceWindow, driver: WorkspaceDriver, project: Path) -> Any:
    window.resize(1_920, 1_080)
    window.show()
    driver.process_events()
    assert window.open_project(project) is not None
    driver.process_events()
    preview = driver.preview()
    preview.use_canonical_preview_raster()
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.displayed_frame_size() == (1_920, 1_080),
        description="initial accepted Program frame at the fixture canvas",
        timeout_ms=30_000,
    )
    return preview


def _at_sample_time(preview: Any, driver: Any) -> None:
    at = Time.seconds(SAMPLE_TIME)
    preview.seek_to_time(at)
    driver.wait_for(
        lambda: preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == at
        and _frame_sample(preview) is not None,
        description="accepted Program frame at the sample time",
        observe=lambda: None
        if preview.root.qt_av_frame is None
        else preview.root.qt_av_frame.request.timeline_time,
        timeout_ms=30_000,
    )


def _wait_for_fill(preview: Any, driver: Any, expected: str) -> None:
    def matches() -> bool:
        sample = _frame_sample(preview)
        if sample is None:
            return False
        if expected == "green":
            return all(
                pixel[1] >= 250 and pixel[0] <= 5 and pixel[2] <= 5
                for pixel in sample
            )
        return all(
            pixel[0] <= 5 and pixel[1] <= 5 and pixel[2] <= 5
            for pixel in sample
        )

    driver.wait_for(
        matches,
        description=f"accepted Program frame to show the {expected} fill",
        observe=lambda: _frame_sample(preview),
        timeout_ms=30_000,
    )


def _select_graphic(driver: Any, panel: Any, object_id: str = GRAPHIC_ID) -> None:
    driver.wait_for(
        lambda: panel._objects.count() >= 1,
        description="the graphics object to be listed in the Inspector",
        observe=lambda: panel._objects.count(),
    )
    driver.select_graphics_object_by_id(object_id)
    driver.wait_for(
        lambda: panel._background_color.isVisibleTo(panel),
        description="the shape colour draft to be editable",
    )


def test_uncommitted_graphics_draft_repaints_the_program_frame(
    qt_application, tmp_path: Path,
) -> None:
    project = _write_project(tmp_path)
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project)
        _at_sample_time(preview, driver)
        _wait_for_fill(preview, driver, "black")
        runtime = window._current_runtime()
        panel = runtime.graphics_panel
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        driver.open_titles()
        _select_graphic(driver, panel)
        before = session.observe()
        accepted_snapshot = create_project_semantic_snapshot(before.project)
        persisted = before.project.timeline.get_graphics_object(GRAPHIC_ID)
        assert persisted.shape.color.red == 0
        assert persisted.shape.color.green == 0

        # Type a new fill colour: the Inspector keeps it a draft, the Program
        # monitor already shows it through the session-only echo.
        driver.set_graphics_background_color("#00FF00")
        _wait_for_fill(preview, driver, "green")
        after = session.observe()
        # The draft is not Project content, not history and not dirty state.
        assert create_project_semantic_snapshot(after.project) == (
            accepted_snapshot
        )
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert after.state.is_dirty is False
        assert after.project.timeline.get_graphics_object(
            GRAPHIC_ID
        ).shape.color.green == 0
        assert panel._preview_draft_emitted is True

        # Cancel drops the draft and the accepted frame comes back.
        driver.click_graphics_control("movix-graphics-cancel")
        _wait_for_fill(preview, driver, "black")
        assert panel._preview_draft_emitted is False
        # No late echo may resurrect the discarded draft.
        for _ in range(6):
            driver.process_events()
        _wait_for_fill(preview, driver, "black")
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )

        # Apply commits exactly one transaction and keeps the new frame.
        driver.set_graphics_background_color("#00FF00")
        _wait_for_fill(preview, driver, "green")
        driver.apply_graphics()
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count
            == before.editing.history.entry_count + 1,
            description="Apply to commit exactly one transaction",
        )
        _wait_for_fill(preview, driver, "green")
        committed = session.observe().project.timeline.get_graphics_object(
            GRAPHIC_ID
        )
        assert committed.shape.color.green == 255
        assert panel._preview_draft_emitted is False
    finally:
        _dispose_window(window, qt_application)


def test_pending_graphics_draft_never_reaches_save_or_history(
    qt_application, tmp_path: Path,
) -> None:
    project = _write_project(tmp_path, stacked_object=True)
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project)
        _at_sample_time(preview, driver)
        _wait_for_fill(preview, driver, "black")
        runtime = window._current_runtime()
        panel = runtime.graphics_panel
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        driver.open_titles()
        _select_graphic(driver, panel, GRAPHIC_ID)
        before = session.observe()

        driver.set_graphics_background_color("#00FF00")
        _wait_for_fill(preview, driver, "green")
        # Saving while the draft is pending persists the accepted objects only.
        driver.save_current_project()
        driver.process_events()
        saved = json.loads(Path(project).read_text(encoding="utf-8"))
        stored_colors = [
            obj["shape"]["color"]
            for track in saved["timeline"]["tracks"]
            if track["kind"] == "graphics"
            for obj in track["graphics"]["objects"]
        ]
        assert stored_colors == [BLACK, BLACK]
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )

        # Switching the edited object drops the previous object's echo.
        driver.select_graphics_object_by_id(LOWER_ID)
        _wait_for_fill(preview, driver, "black")
        assert panel._preview_draft_emitted is False
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )

        # Switching the project tab also clears the echo and commits nothing.
        driver.select_graphics_object_by_id(GRAPHIC_ID)
        driver.process_events()
        assert panel._selected_object_id == GRAPHIC_ID
        driver.set_graphics_background_color("#00FF00")
        _wait_for_fill(preview, driver, "green")
        second = tmp_path / "graphics_draft_second.movix.json"
        second.write_text(project.read_text(encoding="utf-8"), encoding="utf-8")
        assert window.open_project(second) is not None
        driver.process_events()
        driver.select_tab(0)
        driver.wait_for(
            lambda: window._current_runtime() is runtime,
            description="the first project tab to become current again",
        )
        _wait_for_fill(preview, driver, "black")
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count
        )
    finally:
        _dispose_window(window, qt_application)
