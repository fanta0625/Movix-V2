"""The creative LUT repaints the real accepted Program Preview frame.

Owner: ``movix.ui.qt``. The Program Preview reaches the shared native compositor
through the Preview-specific native demand encoder, so this test applies a real
shipped LUT through the formal Workspace controls and asserts the accepted
``QImage`` bytes. The expected value comes from an independent trilinear
interpolation of the same ``.cube`` file written in this test, so the production
kernel is not its own oracle.

Offscreen passing is regression evidence only, not physical GUI/DPI acceptance.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for Preview pixels",
)

from movix.media import builtin_lut_root  # noqa: E402
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_monitor_draft_pixels import (  # noqa: E402
    _SAMPLE_TIME,
    _LEFT,
    _RIGHT,
    _derived_project,
    _frame_raw,
    _open,
    _samples,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_POINTS = (_LEFT, _RIGHT)
_PRESET_FILE = "monochrome.cube"


def _read_grid(path: Path) -> tuple[int, list[tuple[float, float, float]]]:
    """Read one ``.cube`` file without using the production parser."""

    size = 0
    values: list[tuple[float, float, float]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or text.startswith("TITLE"):
            continue
        if text.upper().startswith("LUT_3D_SIZE"):
            size = int(text.split()[1])
            continue
        if text.upper().startswith("DOMAIN"):
            continue
        parts = text.split()
        values.append((float(parts[0]), float(parts[1]), float(parts[2])))
    return size, values


def _trilinear(
    size: int,
    grid: list[tuple[float, float, float]],
    rgb: tuple[int, int, int],
) -> tuple[int, int, int]:
    """Interpolate one 8-bit colour through the grid (independent oracle)."""

    last = size - 1
    low = []
    high = []
    fraction = []
    for value in rgb:
        position = min(max(value / 255.0 * last, 0.0), float(last))
        base = int(position)
        low.append(min(base, last))
        high.append(min(base + 1, last))
        fraction.append(position - base)
    output = []
    for channel in range(3):
        total = 0.0
        for corner in range(8):
            red = low[0] if corner & 1 == 0 else high[0]
            green = low[1] if corner & 2 == 0 else high[1]
            blue = low[2] if corner & 4 == 0 else high[2]
            weight = (
                (1 - fraction[0] if corner & 1 == 0 else fraction[0])
                * (1 - fraction[1] if corner & 2 == 0 else fraction[1])
                * (1 - fraction[2] if corner & 4 == 0 else fraction[2])
            )
            index = (blue * size + green) * size + red
            total += weight * grid[index][channel]
        output.append(
            int(min(max(total, 0.0), 1.0) * 255.0 + 0.5)
        )
    return tuple(output)  # type: ignore[return-value]


def test_creative_lut_repaints_the_accepted_preview_frame(
    qt_application: object, tmp_path: Path
) -> None:
    size, grid = _read_grid(builtin_lut_root() / _PRESET_FILE)
    assert size == 17
    project = _derived_project(tmp_path, name="lut-pixels.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project)
        runtime = window._current_runtime()
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        accepted = _samples(preview, _POINTS)
        assert accepted is not None
        assert accepted[0] != (0, 0, 0)
        before = session.observe()

        driver.open_lut_panel()
        assert any(
            name.startswith("Monochrome")
            for name in preview.lut_library_names()
        )
        # Browsing previews the candidate through the session-only monitor
        # draft: the real frame repaints while the Project keeps no LUT.
        preview.select_lut_library_entry("Monochrome")
        driver.wait_for(
            lambda: _samples(preview, _POINTS) not in (None, accepted),
            description="the monitor draft to repaint the Program frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        drafted = _samples(preview, _POINTS)
        assert drafted is not None
        for index in range(len(_POINTS)):
            expected = _trilinear(size, grid, accepted[index])
            for channel in range(3):
                assert abs(drafted[index][channel] - expected[channel]) <= 2
        browsing = session.observe()
        assert browsing.project.timeline.get_clip("clip-overlay").lut is None
        assert browsing.editing == before.editing
        assert browsing.state == before.state

        preview.click_lut_control("movix-lut-apply")
        driver.wait_for(
            lambda: session.observe()
            .project.timeline.get_clip("clip-overlay")
            .lut
            is not None,
            description="Apply to commit the creative LUT",
            observe=lambda: session.observe()
            .project.timeline.get_clip("clip-overlay")
            .lut,
        )
        driver.wait_for(
            lambda: _samples(preview, _POINTS) == drafted,
            description="the committed frame to match the drafted preview",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        filtered = _samples(preview, _POINTS)
        assert filtered is not None
        for index, point in enumerate(_POINTS):
            expected = _trilinear(size, grid, accepted[index])
            for channel in range(3):
                assert abs(filtered[index][channel] - expected[channel]) <= 2
        clip = session.observe().project.timeline.get_clip("clip-overlay")
        assert clip.lut is not None
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )

        # Zero intensity is the documented identity of the LUT stage.
        preview.set_lut_intensity("0")
        driver.wait_for(
            lambda: _samples(preview, _POINTS) == accepted,
            description="zero intensity to restore the unfiltered frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )

        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _samples(preview, _POINTS) == filtered,
            description="Undo to restore the filtered frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _samples(preview, _POINTS) == accepted,
            description="Undo to restore the unfiltered frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        assert _frame_raw(preview) is not None
        assert session.observe().editing.history.entry_count == (
            before.editing.history.entry_count + 2
        )
    finally:
        _dispose_window(window, qt_application)
