"""Semantic Workspace coverage of the Program seek feedback interval.

The reported case: a long-GOP source is still being decoded (or its proxy is
still being generated), so the exact frame of the seek target is not available
yet. Two things must stay honest in that interval, driven here through the real
Workspace controls and the real Preview panel:

* a paused seek keeps the last accepted picture of the same contribution on the
  canvas and the stage badge says it is *not* the target's exact frame
  (``PM-REQ-019``, ``PM-REQ-024``);
* after a scrub release the temporary picture of the released target stays on
  the canvas while the exact demand is still in flight, stays labelled as a
  temporary picture, and never satisfies that demand (``PM-REQ-028A``,
  ``PM-REQ-028B``).

Determinism comes from deferring the authoritative decode at the existing
decoder port; every user intent and every observable picture still travels the
production Qt path. Offscreen evidence only: it is not physical present,
DPI/RHI, audio or target-device performance evidence.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import shutil

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from PySide6.QtCore import QTimer  # noqa: E402

from movix.app.playback import VisualStatus  # noqa: E402
from movix.core import Time  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_DEFER_MS = 1_500


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _project_fingerprint(session: object):
    from movix.core import create_project_semantic_snapshot

    observation = session.observe()
    return (
        create_project_semantic_snapshot(observation.project),
        observation.editing.history,
        observation.state.project_revision,
        observation.state.is_dirty,
    )


def _open_window(qt_application, tmp_path: Path):
    from tests.ui.support.semantic import WorkspaceDriver

    from movix.ui.qt import WorkspaceWindow

    project_file = tmp_path / "preview_project.movix.json"
    shutil.copy2(_FIXTURES / "preview_project.movix.json", project_file)
    shutil.copy2(_FIXTURES / "preview_25fps.mp4", tmp_path / "preview_25fps.mp4")
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    assert window.open_project(project_file) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    preview = driver.preview()
    preview.wait_for_transport()
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.root.av_state is not None
        and preview.root.av_state.visual_status is VisualStatus.FRAME,
        description="initial accepted Program frame",
        timeout_ms=30_000,
    )
    return window, driver, preview


def _dispose(window, application) -> None:
    window.close()
    application.processEvents()


def _defer_next(port_name: str, adapter, *, delay_ms: int = _DEFER_MS):
    """Defer exactly one decode of the real adapter at its existing entry."""

    original = getattr(adapter, port_name)
    state = {"armed": True}

    def deferred(request):
        if not state["armed"]:
            original(request)
            return
        state["armed"] = False
        QTimer.singleShot(delay_ms, lambda: original(request))

    setattr(adapter, port_name, deferred)


def test_a_blocked_paused_seek_keeps_the_last_picture_and_says_so(
    qt_application,
    tmp_path: Path,
) -> None:
    window, driver, preview = _open_window(qt_application, tmp_path)
    panel = preview.root
    try:
        session = _current_session(window)
        before = _project_fingerprint(session)
        runtime = window._current_runtime().preview_runtime
        adapter = runtime._video_decoder
        shown = panel.qt_av_frame
        assert shown is not None and shown.frame.exact is True
        next_target = shown.frame.presentation_time + Time(1, 25)
        _defer_next("request", adapter)

        # One discrete paused seek through the real transport control.
        preview.click_next_frame()
        driver.wait_for(
            lambda: panel.av_state is not None
            and panel.av_state.visual_status is VisualStatus.LOADING,
            description="the seek target's demand to be in flight",
            observe=lambda: panel.av_state.visual_status.value,
            timeout_ms=10_000,
        )
        assert panel.av_state.frame is None
        # The picture of the previous Program time stays, and the stage badge
        # says it is not this target's exact frame.
        assert panel.has_preview_image is True
        assert panel.qt_av_frame is shown
        assert shown.frame.presentation_time != panel.av_state.position
        assert preview.stage_state() == "seeking"
        assert "Seeking" in preview.status_badge_text()
        assert panel.av_state.video_request is not None
        assert (
            panel.av_state.video_request.timeline_time
            == panel.av_state.position
        )

        # The exact frame of the target replaces it and clears the notice.
        driver.wait_for(
            lambda: panel.av_state.frame is not None
            and panel.av_state.frame.exact is True
            and panel.av_state.frame.presentation_time
            == panel.av_state.position,
            description="the seek target's exact frame",
            observe=lambda: panel.av_state.visual_status.value,
            timeout_ms=30_000,
        )
        assert panel.qt_av_frame is not None
        assert panel.qt_av_frame.frame.exact is True
        assert preview.stage_state() == "frame"
        assert preview.position() == next_target
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_a_scrub_picture_stays_temporary_until_its_exact_frame_arrives(
    qt_application,
    tmp_path: Path,
) -> None:
    window, driver, preview = _open_window(qt_application, tmp_path)
    panel = preview.root
    try:
        session = _current_session(window)
        before = _project_fingerprint(session)
        runtime = window._current_runtime().preview_runtime
        coordinator = runtime.coordinator
        adapter = runtime._video_decoder
        # The picture the temporary one borrows must already be decoded.
        first = panel.qt_av_frame
        assert first is not None and first.frame.exact is True
        # One Program frame ahead of the accepted picture, well inside the
        # temporary span of the frame already decoded above.
        target = first.frame.presentation_time + Time(1, 25)

        preview.press_playhead()
        preview.move_playhead_to(target)
        driver.wait_for(
            lambda: panel.av_state is not None
            and panel.av_state.frame is not None
            and panel.av_state.frame.exact is False,
            description="temporary scrub picture at the drag target",
            observe=lambda: panel.av_state.visual_status.value,
            timeout_ms=30_000,
        )
        temporary = panel.av_state.frame
        assert temporary.presentation_time == target
        assert panel.qt_av_frame is not None
        assert panel.qt_av_frame.frame.exact is False
        # The borrowed source sample keeps its own real PTS.
        assert panel.qt_av_frame.source_presentation_time == (
            first.source_presentation_time
        )
        assert preview.stage_state() == "temporary"
        assert preview.status_badge_text() == "Temporary picture"

        # The release asks for the exact target and that decode is still in
        # flight: the temporary picture stays visible and stays named.
        _defer_next("request", adapter)
        preview.release_playhead()
        driver.wait_for(
            lambda: coordinator._video_request_pending is not None
            and coordinator._video_request_pending.approximate_scrub is False,
            description="the released target's exact demand in flight",
            observe=lambda: coordinator._video_request_pending,
            timeout_ms=10_000,
        )
        assert panel.av_state.visual_status is VisualStatus.LOADING
        assert panel.av_state.frame is None
        assert panel.has_preview_image is True
        assert panel.qt_av_frame.frame.exact is False
        assert preview.stage_state() == "temporary"

        # The exact frame replaces it; the temporary picture never answered it.
        driver.wait_for(
            lambda: panel.av_state.frame is not None
            and panel.av_state.frame.exact is True
            and panel.qt_av_frame is not None
            and panel.qt_av_frame.frame.exact is True,
            description="the released target's exact frame",
            observe=lambda: panel.av_state.visual_status.value,
            timeout_ms=30_000,
        )
        assert coordinator._video_request_pending is None
        assert panel.av_state.frame.presentation_time == target
        # The exact delivery is that Program time's own source sample, not the
        # borrowed one the temporary picture showed.
        assert panel.qt_av_frame.source_presentation_time != (
            first.source_presentation_time
        )
        assert panel.qt_av_frame.frame.exact is True
        assert preview.stage_state() == "frame"
        assert _project_fingerprint(session) == before
    finally:
        _dispose(window, qt_application)


def test_a_same_time_colour_edit_never_keeps_the_old_picture(
    qt_application,
    tmp_path: Path,
) -> None:
    """An edit that changes the composed pixels must clear the old picture.

    The reported case: grading the Clip at the Program time already on screen
    kept the pre-edit pixels and still badged them as the target's own frame.
    Retention is only legal for the same composed picture, so the panel now
    clears them and keeps the honest loading state until the graded frame
    arrives. Driven through the real Color inspector field and the real
    Preview panel.
    """

    from fractions import Fraction

    from tests.ui.test_clip_color_semantic import _clip, _open_color_tab
    from tests.ui.test_qt_workspace_window import _dispose_window

    window, workspace, timeline, preview, session = _open_color_tab(
        qt_application, tmp_path
    )
    try:
        preview.click_color_control("movix-color-check-input")
        workspace.wait_for(
            lambda: preview.color_field_enabled("movix-color-exposure"),
            description="input color to admit grading",
            observe=lambda: preview.color_field_enabled(
                "movix-color-exposure"
            ),
        )
        preview.set_color_field("movix-color-exposure", "1/3")
        workspace.wait_for(
            lambda: _clip(session).color.exposure_stops == Fraction(1, 3),
            description="Exposure to commit the first grade",
            observe=lambda: _clip(session).color.exposure_stops,
        )
        workspace.wait_for(
            lambda: preview.has_preview_image()
            and preview.root.av_state is not None
            and preview.root.av_state.frame is not None
            and preview.root.av_state.frame.exact
            and preview.root.av_state.video_request is not None
            and preview.root.av_state.video_request.layers
            and preview.root.av_state.video_request.layers[0].color
            == _clip(session).color,
            description="accepted graded frame at the current Program time",
            observe=lambda: preview.stage_state(),
            timeout_ms=60_000,
        )
        shown = preview.root.qt_av_frame
        assert shown is not None
        assert shown.frame.exact is True
        target = preview.position()

        # The next decode is deferred so the waiting interval is observable.
        adapter = window._current_runtime().preview_runtime._video_decoder
        _defer_next("request", adapter)
        preview.set_color_field("movix-color-exposure", "2/3")
        workspace.wait_for(
            lambda: _clip(session).color.exposure_stops == Fraction(2, 3),
            description="Exposure to commit the second grade",
            observe=lambda: _clip(session).color.exposure_stops,
        )
        panel = preview.root
        workspace.wait_for(
            lambda: panel.av_state is not None
            and panel.av_state.video_request is not None
            and bool(panel.av_state.video_request.layers)
            and panel.av_state.video_request.layers[0].color
            == _clip(session).color,
            description="the edited demand at the same Program time",
            observe=lambda: preview.stage_state(),
            timeout_ms=20_000,
        )
        # Same Program time, different composed pixels: never the old picture.
        assert panel.av_state.position == target
        assert panel.has_preview_image is False
        assert panel.qt_av_frame is None
        assert preview.stage_state() != "frame"
        assert preview.stage_state() != "seeking"

        # The graded frame of that same Program time then takes the canvas.
        workspace.wait_for(
            lambda: panel.av_state.frame is not None
            and panel.av_state.frame.exact
            and panel.has_preview_image
            and panel.qt_av_frame is not None
            and panel.qt_av_frame.frame.exact,
            description="the edited composition's exact frame",
            observe=lambda: preview.stage_state(),
            timeout_ms=60_000,
        )
        assert preview.stage_state() == "frame"
        assert (
            panel.qt_av_frame.request.layers[0].color
            == _clip(session).color
        )
    finally:
        # The grading edit made the Project dirty, so this window is closed
        # through its own lifecycle driver instead of a bare close.
        _dispose_window(window, qt_application)
