"""The Clip mirror repaints the real accepted Program Preview frame.

Owner: ``movix.ui.qt``. The Program Preview reaches the shared native compositor
through the Preview-specific native demand encoder, so this test drives the real
Workspace checkbox and asserts the accepted ``QImage`` bytes: mirroring swaps the
symmetric canvas columns, Undo restores them, and the Project/history path stays
the only writer.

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

from movix.core import create_project_semantic_snapshot  # noqa: E402
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_monitor_draft_pixels import (  # noqa: E402
    _OVERLAY_CLIP,
    _SAMPLE_TIME,
    _derived_project,
    _frame_raw,
    _open,
    _samples,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

# The 160x96 source is shown at its original display size, centred on the
# 1920x1080 Program canvas: the picture occupies columns 880..1039, so these
# points are symmetric about the canvas centre (u <-> 1919 - u).
_LEFT_POINT = (900, 540)
_RIGHT_POINT = (1_019, 540)
_POINTS = (_LEFT_POINT, _RIGHT_POINT)


def _mirror(session: object, clip_id: str = _OVERLAY_CLIP) -> bool:
    clip = session.observe().project.timeline.get_clip(clip_id)
    assert clip.compositing is not None
    return clip.compositing.transform.mirror_horizontal


def _wait_for_mirrored_frame(
    driver: WorkspaceDriver,
    preview: object,
    accepted: tuple,
) -> tuple:
    driver.wait_for(
        lambda: _samples(preview, _POINTS) not in (None, accepted),
        description="the accepted Program frame to repaint mirrored",
        observe=lambda: _samples(preview, _POINTS),
        timeout_ms=30_000,
    )
    samples = _samples(preview, _POINTS)
    assert samples is not None
    return samples


def test_mirror_repaints_the_accepted_preview_frame(
    qt_application: object, tmp_path: Path
) -> None:
    project = _derived_project(tmp_path, name="mirror-pixels.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project)
        runtime = window._current_runtime()
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        before = session.observe()
        accepted = _samples(preview, _POINTS)
        assert accepted is not None
        assert accepted[0] != (0, 0, 0)
        assert accepted[1] != (0, 0, 0)
        # The fixture is horizontally asymmetric, so a mirror is observable.
        assert accepted[0] != accepted[1]
        accepted_snapshot = create_project_semantic_snapshot(before.project)

        driver.open_inspector_page("video")
        preview.set_mirror_horizontal(True)
        mirrored = _wait_for_mirrored_frame(driver, preview, accepted)
        driver.wait_for(
            lambda: _mirror(session) is True,
            description="the mirror to commit",
            observe=lambda: _mirror(session),
        )
        # The accepted pixels are the horizontally symmetric frame: each sample
        # now holds the other point's accepted colour (no negative scale, no
        # geometry change).
        assert mirrored == (accepted[1], accepted[0])
        after = session.observe()
        assert create_project_semantic_snapshot(after.project).sha256 != (
            accepted_snapshot.sha256
        )
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        assert after.state.is_dirty

        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _samples(preview, _POINTS) == accepted,
            description="Undo restores the accepted frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        assert _mirror(session) is False
        assert preview.mirror_horizontal() is False

        driver.timeline().click_redo()
        driver.wait_for(
            lambda: _samples(preview, _POINTS) == mirrored,
            description="Redo restores the mirrored frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        assert _mirror(session) is True
        assert preview.mirror_horizontal() is True
        # The frame identity really did change, not just the checkbox.
        raw = _frame_raw(preview)
        assert raw is not None
        assert preview.root.qt_av_frame.request.timeline_time == _SAMPLE_TIME
    finally:
        _dispose_window(window, qt_application)
