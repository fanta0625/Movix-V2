"""Semantic Workspace coverage for Program Preview canvas composition.

The formal Workspace Program Monitor now consumes the persistent
``ProgramSettings.canvas`` through the Program execution window and the native
final-frame path.  These tests drive the real Workspace/Monitor user path and
assert the accepted frame is composed at the persistent canvas, that editing
the canvas recomposes without a stale frame, and that Undo/Redo follow the same
path.  Offscreen passing is regression evidence only, not physical GUI/audio
acceptance.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
import shutil

import pytest
from PySide6.QtWidgets import QApplication

from movix.core import ProgramCanvas
from movix.ui.qt import WorkspaceWindow
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _copy_fixture(name: str, tmp_path: Path) -> Path:
    source = (_FIXTURES / name).resolve()
    destination = tmp_path / name
    shutil.copy2(source, destination)
    return destination


def _prepare_preview_project(tmp_path: Path) -> Path:
    _copy_fixture("preview_25fps.mp4", tmp_path)
    return _copy_fixture("preview_project.movix.json", tmp_path)


def _open_preview(qapp: QApplication, project_file: Path) -> tuple[WorkspaceWindow, WorkspaceDriver]:
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qapp)
    driver.process_events()
    window.open_project(project_file)
    driver.process_events()
    return window, driver


def _wait_for_frame_size(preview, expected: tuple[int, int], driver) -> None:
    driver.wait_for(
        lambda: preview.displayed_frame_size() == expected,
        description=f"Program frame to compose at canvas {expected}",
        observe=preview.displayed_frame_size,
        timeout_ms=10_000,
    )


def test_program_preview_composes_the_persistent_canvas(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    project_file = _prepare_preview_project(tmp_path)
    window, driver = _open_preview(qapp, project_file)
    try:
        preview = driver.preview()
        preview.use_canonical_preview_raster()
        # The fixture canvas is 1920x1080; the 160x96 source fits as 1800x1080
        # content with a 60-pixel pillarbox on each side.
        _wait_for_frame_size(preview, (1_920, 1_080), driver)
        assert preview.displayed_pixel_rgb(0, 540) == (0, 0, 0)
        assert preview.displayed_pixel_rgb(1_919, 540) == (0, 0, 0)
        center = preview.displayed_pixel_rgb(960, 540)
        assert center is not None and center != (0, 0, 0)
    finally:
        window.close()
        driver.process_events()


def test_program_preview_canvas_edit_recomposes_and_undo_redo(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    project_file = _prepare_preview_project(tmp_path)
    window, driver = _open_preview(qapp, project_file)
    try:
        preview = driver.preview()
        preview.use_canonical_preview_raster()
        _wait_for_frame_size(preview, (1_920, 1_080), driver)

        runtime = window._current_runtime()
        assert runtime is not None
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        baseline_revision = session.observe().state.project_revision

        driver.set_program_canvas(width=1_080, height=1_920)
        _wait_for_frame_size(preview, (1_080, 1_920), driver)
        after_edit = session.observe()
        assert after_edit.state.project_revision > baseline_revision
        assert after_edit.state.is_dirty
        assert after_edit.project.sequence.program_settings.canvas == ProgramCanvas(
            1_080,
            1_920,
            Fraction(1, 1),
        )
        # Portrait canvas: the 160x96 source fits as 1080x648 with a 636-pixel
        # letterbox above and below.
        assert preview.displayed_pixel_rgb(540, 0) == (0, 0, 0)
        center = preview.displayed_pixel_rgb(540, 960)
        assert center is not None and center != (0, 0, 0)

        driver.timeline().click_undo()
        _wait_for_frame_size(preview, (1_920, 1_080), driver)
        assert not session.observe().state.is_dirty

        driver.timeline().click_redo()
        _wait_for_frame_size(preview, (1_080, 1_920), driver)

        # Saving returns the tab to a clean baseline so the dirty-close prompt
        # (an independent lifecycle path) does not block teardown.
        window.save_current()
        driver.process_events()
        assert not session.observe().state.is_dirty
    finally:
        window.close()
        driver.process_events()


def test_program_preview_canvas_survives_save_and_reopen(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    project_file = _prepare_preview_project(tmp_path)
    window, driver = _open_preview(qapp, project_file)
    try:
        preview = driver.preview()
        preview.use_canonical_preview_raster()
        _wait_for_frame_size(preview, (1_920, 1_080), driver)
        driver.set_program_canvas(width=1_080, height=1_920)
        _wait_for_frame_size(preview, (1_080, 1_920), driver)
        result = window.save_current()
        assert result is not None
        driver.process_events()
    finally:
        window.close()
        driver.process_events()

    reopened_window = WorkspaceWindow()
    reopened_window.resize(1_920, 1_080)
    reopened_window.show()
    reopened_driver = WorkspaceDriver(reopened_window, application=qapp)
    reopened_driver.process_events()
    try:
        assert reopened_window.open_project(project_file) is not None
        reopened_driver.process_events()
        reopened_preview = reopened_driver.preview()
        reopened_preview.use_canonical_preview_raster((1_080, 1_920))
        _wait_for_frame_size(reopened_preview, (1_080, 1_920), reopened_driver)
        runtime = reopened_window._current_runtime()
        assert runtime is not None
        session = reopened_window.workspace.get_project_session(
            tab_id=runtime.tab_id,
            session_id=runtime.session_id,
        )
        assert session.observe().project.sequence.program_settings.canvas == (
            ProgramCanvas(1_080, 1_920, Fraction(1, 1))
        )
    finally:
        reopened_window.close()
        reopened_driver.process_events()


def _prepare_anamorphic_project(tmp_path: Path) -> Path:
    _copy_fixture("preview_anamorphic_2to1.mp4", tmp_path)
    return _copy_fixture("preview_anamorphic_project.movix.json", tmp_path)


def test_program_preview_consumes_real_anamorphic_source_pixel_aspect(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    project_file = _prepare_anamorphic_project(tmp_path)
    window, driver = _open_preview(qapp, project_file)
    try:
        preview = driver.preview()
        preview.use_canonical_preview_raster()
        _wait_for_frame_size(preview, (1_920, 1_080), driver)
        # Identity ClipTransform keeps the 2:1 160x96 source at its 320x96
        # display extent, centered on the 1920x1080 canvas (no auto-fit scaling).
        assert preview.displayed_pixel_rgb(960, 0) == (0, 0, 0)
        assert preview.displayed_pixel_rgb(960, 1_079) == (0, 0, 0)
        assert preview.displayed_pixel_rgb(100, 540) == (0, 0, 0)
        assert preview.displayed_pixel_rgb(1_820, 540) == (0, 0, 0)
        left = preview.displayed_pixel_rgb(850, 540)
        middle = preview.displayed_pixel_rgb(960, 540)
        right = preview.displayed_pixel_rgb(1_070, 540)
        assert left is not None and left[0] >= 160
        assert middle is not None and middle[1] >= 160
        assert right is not None and right[2] >= 160
    finally:
        window.close()
        driver.process_events()
