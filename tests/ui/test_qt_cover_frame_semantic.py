"""Sequence cover-frame selection through the real Workspace (EDL-UC-001).

Drives the formal Export panel's cover controls and asserts on the accepted
Project, history and resource store:

* capture uses the accepted Program frame and only creates a candidate;
* Cancel leaves Project/history/dirty untouched;
* Confirm is one history transaction and survives Save/Reopen;
* a later Project edit marks the poster stale (with the stored picture kept);
* Clear removes only the selection - the Timeline and program duration stay.

Offscreen passing is regression evidence only, not physical GUI/DPI acceptance.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for cover frames",
)

from fractions import Fraction  # noqa: E402

from movix.app import (  # noqa: E402
    CoverFrameStore,
    evaluate_cover_frame,
)
from movix.core import FrameRate, Time  # noqa: E402
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_chroma_key_pixels import _open  # noqa: E402
from tests.ui.test_qt_monitor_draft_pixels import _derived_project  # noqa: E402
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402


def _window(
    tmp_path: Path, qt_application: object
) -> tuple[WorkspaceWindow, WorkspaceDriver, CoverFrameStore, Path]:
    store = CoverFrameStore(tmp_path / "covers")
    window = WorkspaceWindow(_cover_frame_store=store)
    driver = WorkspaceDriver(window, application=qt_application)
    project = _derived_project(tmp_path, name="cover.movix.json")
    return window, driver, store, project


def _session(window: WorkspaceWindow):
    runtime = window._current_runtime()
    return window.workspace.get_project_session(
        tab_id=runtime.tab_id, session_id=runtime.session_id,
    )


def _panel(window: WorkspaceWindow):
    return window._current_runtime().cover_frame_panel


def _click_cover_button(
    driver: WorkspaceDriver, window: WorkspaceWindow, name: str,
) -> None:
    """Click one real cover control on the already revealed Export panel."""

    from PySide6.QtWidgets import QPushButton

    button = driver.root.findChild(QPushButton, name)
    if button is None:
        raise AssertionError(f"cover panel has no control {name!r}")
    driver._click_widget(button, description=f"cover control {name}")


def test_cover_frame_capture_confirm_and_stale_cycle(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, driver, store, project_path = _window(tmp_path, qt_application)
    try:
        preview = _open(window, driver, project_path)
        driver.wait_for(
            lambda: _panel(window) is not None,
            description="the cover panel to exist for the tab",
        )
        driver.export_task()
        before = _session(window).observe()
        assert before.project.sequence.cover_frame is None
        duration = before.project.timeline.duration

        # Capture creates a candidate only.
        _click_cover_button(
            driver, window, "movix-cover-frame-capture"
        )
        driver.wait_for(
            lambda: _panel(window).has_pending(),
            description="a pending cover candidate",
        )
        panel = _panel(window)
        assert panel.has_preview()
        assert panel.pending_frame() is not None
        after_capture = _session(window).observe()
        assert after_capture.project.sequence.cover_frame is None
        assert after_capture.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert after_capture.state.is_dirty == before.state.is_dirty

        # Cancel drops the candidate with zero side effects.
        _click_cover_button(driver, window, "movix-cover-frame-cancel")
        driver.wait_for(
            lambda: not _panel(window).has_pending(),
            description="the candidate to be dropped",
        )
        after_cancel = _session(window).observe()
        assert after_cancel.editing.history.entry_count == (
            before.editing.history.entry_count
        )

        # Capture again and confirm: exactly one history transaction.
        _click_cover_button(driver, window, "movix-cover-frame-capture")
        driver.wait_for(
            lambda: _panel(window).has_pending(),
            description="a pending cover candidate again",
        )
        candidate_frame = _panel(window).pending_frame()
        _click_cover_button(driver, window, "movix-cover-frame-confirm")
        driver.wait_for(
            lambda: _session(window).observe().project.sequence.cover_frame
            is not None,
            description="the committed cover selection",
        )
        committed = _session(window).observe()
        cover = committed.project.sequence.cover_frame
        assert cover.frame == candidate_frame
        # The captured time is an exact edit frame of the Sequence.
        assert FrameRate(25, 1).is_aligned(cover.frame)
        # The stored raster is the exact Program canvas of this Sequence.
        canvas = committed.project.sequence.program_settings.canvas
        assert cover.image_width == round(
            canvas.width_pixels * canvas.pixel_aspect_ratio
        )
        assert cover.image_height == canvas.height_pixels
        assert committed.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        # The cover never extends the program or adds a Clip.
        assert committed.project.timeline.duration == duration
        view = evaluate_cover_frame(committed.project, store)
        assert view is not None and view.is_current
        assert store.contains(
            cover.image_sha256, cover.image_width, cover.image_height
        )
        driver.wait_for(
            lambda: "匹配" in _panel(window).state_text()
            or "match" in _panel(window).state_text(),
            description="the current cover state text",
        )

        # Save persists the selection; Reopen shows the same picture identity.
        window._actions["save"].trigger()
        driver.process_events()

        def _stored_cover():
            try:
                return json.loads(
                    Path(project_path).read_text(encoding="utf-8")
                )["sequence"]["cover_frame"]
            except (OSError, ValueError, KeyError):
                return None

        driver.wait_for(
            lambda: isinstance(_stored_cover(), dict),
            description="the saved cover reference on disk",
            observe=_stored_cover,
        )
        stored_cover = _stored_cover()
        assert isinstance(stored_cover, dict)
        assert stored_cover["image_sha256"] == cover.image_sha256
        assert stored_cover["frame"] == {
            "value": cover.frame.value,
            "timescale": cover.frame.timescale,
        }

        # A later Project edit marks the stored poster stale without dropping it.
        runtime = window._current_runtime()
        window._dispatch_clip_compositing(
            runtime,
            __import__("movix.app", fromlist=["CommandId"]).CommandId.EDIT_SET_CLIP_OPACITY,
            _opacity_payload(),
        )
        driver.wait_for(
            lambda: evaluate_cover_frame(
                _session(window).observe().project, store
            ).state.value
            == "stale",
            description="the cover to be marked stale after an edit",
        )
        assert _session(window).observe().project.sequence.cover_frame == cover
        assert store.contains(
            cover.image_sha256, cover.image_width, cover.image_height
        )
        driver.wait_for(
            lambda: "改变" in _panel(window).state_text()
            or "changed" in _panel(window).state_text(),
            description="the stale cover state text",
        )

        # Undo restores freshness; the cover value itself is untouched.
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: evaluate_cover_frame(
                _session(window).observe().project, store
            ).is_current,
            description="the cover to be current again after Undo",
        )

        # Clear removes only the selection.
        _click_cover_button(driver, window, "movix-cover-frame-clear")
        driver.wait_for(
            lambda: _session(window).observe().project.sequence.cover_frame
            is None,
            description="the cleared cover selection",
        )
        cleared = _session(window).observe()
        assert cleared.project.timeline.duration == duration
    finally:
        _dispose_window(window, qt_application)


def _opacity_payload():
    from movix.app import SetClipOpacityCommandPayload

    return SetClipOpacityCommandPayload("clip-overlay", _HALF)


from fractions import Fraction  # noqa: E402

_HALF = Fraction(1, 2)


def test_cover_capture_refuses_a_monitor_draft(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A live monitor draft picture must never become a cover."""

    window, driver, _store, project_path = _window(tmp_path, qt_application)
    try:
        _open(window, driver, project_path)
        driver.export_task()
        runtime = window._current_runtime()
        from movix.app import MonitorVideoParameterDraft

        runtime.preview_runtime.set_monitor_draft(
            MonitorVideoParameterDraft("clip-overlay", opacity=Fraction(1, 4))
        )
        driver.process_events()
        _click_cover_button(driver, window, "movix-cover-frame-capture")
        driver.process_events()
        panel = _panel(window)
        assert not panel.has_pending()
        assert panel.feedback_text()
        runtime.preview_runtime.set_monitor_draft(None)
        driver.process_events()
    finally:
        _dispose_window(window, qt_application)


def _capture_edit_confirm_is_refused_and_recapture_commits_once(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A candidate captured before an edit must never become the poster.

    The cover controls are the real ones; the edit in between is the real
    product command path (Clip Opacity). Confirm therefore has to refuse with a
    zero-transaction outcome and ask for a fresh capture, and only the
    re-captured frame may commit (exactly one transaction).
    """

    import json as _json

    from movix.app import (
        CommandId,
        CommandResultStatus,
        SetClipOpacityCommandPayload,
    )
    from movix.core import Project

    window, driver, store, project_path = _window(tmp_path, qt_application)
    try:
        preview = _open(window, driver, project_path)
        driver.wait_for(
            lambda: _panel(window) is not None,
            description="the cover panel to exist for the tab",
        )
        driver.export_task()
        runtime = window._current_runtime()
        session = _session(window)

        # 1. Capture the accepted frame as a candidate.
        _click_cover_button(driver, window, "movix-cover-frame-capture")
        driver.wait_for(
            lambda: _panel(window).has_pending(),
            description="a pending cover candidate",
        )
        captured = _panel(window).pending_frame()
        assert captured is not None
        before_edit = session.observe()

        # 2. Change the program content through the real command path.
        edited = window._dispatch_clip_compositing(
            runtime,
            CommandId.EDIT_SET_CLIP_OPACITY,
            SetClipOpacityCommandPayload("clip-overlay", Fraction(1, 2)),
        )
        assert edited is not None
        assert edited.status is CommandResultStatus.EXECUTED
        driver.wait_for(
            lambda: session.observe().editing.version.project_revision
            > before_edit.editing.version.project_revision,
            description="the Project revision to advance after the edit",
        )
        # The candidate is kept so Confirm can report the refusal, but the
        # panel already warns that it can no longer be applied.
        driver.wait_for(
            lambda: _panel(window).has_pending()
            and bool(_panel(window).feedback_text()),
            description="the stale-candidate warning",
            observe=lambda: (_panel(window).has_pending(), _panel(window).feedback_text()),
        )
        after_edit = session.observe()
        assert after_edit.editing.history.entry_count == (
            before_edit.editing.history.entry_count + 1
        )

        # 3. Confirm the stale candidate: refused, zero transactions.
        _click_cover_button(driver, window, "movix-cover-frame-confirm")
        driver.wait_for(
            lambda: not _panel(window).has_pending(),
            description="the stale candidate to be dropped",
        )
        refused = session.observe()
        assert refused.project.sequence.cover_frame is None
        assert refused.editing.history.entry_count == (
            after_edit.editing.history.entry_count
        )
        assert refused.editing.version == after_edit.editing.version
        assert "capture" in _panel(window).feedback_text().lower() or (
            "捕获" in _panel(window).feedback_text()
        )

        # 4. Re-capture the current accepted Program frame and confirm: exactly
        #    one history transaction, bound to the current program content.
        _click_cover_button(driver, window, "movix-cover-frame-capture")
        driver.wait_for(
            lambda: _panel(window).has_pending(),
            description="a fresh candidate after the edit",
        )
        fresh_frame = _panel(window).pending_frame()
        assert fresh_frame is not None
        history_before_cover = session.observe().editing.history.entry_count
        _click_cover_button(driver, window, "movix-cover-frame-confirm")
        driver.wait_for(
            lambda: session.observe().project.sequence.cover_frame is not None,
            description="the re-captured cover selection",
        )
        committed = session.observe()
        cover = committed.project.sequence.cover_frame
        assert cover is not None
        assert cover.frame == fresh_frame
        assert committed.editing.history.entry_count == history_before_cover + 1
        from movix.core import create_cover_content_digest

        # The stored identity is the capture-time digest, which equals the
        # current program content exactly once (never re-minted for a stale one).
        assert cover.content_digest == create_cover_content_digest(
            committed.project
        )
        view = evaluate_cover_frame(committed.project, store)
        assert view is not None and view.is_current

        # 5. Undo / Redo keep working on the committed cover.
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: session.observe().project.sequence.cover_frame is None,
            description="Undo to remove the committed cover",
        )
        driver.press_redo_shortcut()
        driver.wait_for(
            lambda: session.observe().project.sequence.cover_frame == cover,
            description="Redo to restore the committed cover",
        )

        # 6. Save/Reopen keeps the same explainable identity and picture.
        window._actions["save"].trigger()
        driver.process_events()

        def _stored_cover():
            try:
                return _json.loads(
                    Path(project_path).read_text(encoding="utf-8")
                )["sequence"]["cover_frame"]
            except (OSError, ValueError, KeyError):
                return None

        driver.wait_for(
            lambda: isinstance(_stored_cover(), dict),
            description="the saved cover reference on disk",
            observe=_stored_cover,
        )
        reopened = Project.load_json(project_path)
        assert reopened.sequence.cover_frame == cover
        reopened_view = evaluate_cover_frame(reopened, store)
        assert reopened_view is not None and reopened_view.is_current
    finally:
        _dispose_window(window, qt_application)


def test_cover_candidate_binds_its_capture_revision(
    qt_application: object,
    tmp_path: Path,
) -> None:
    _capture_edit_confirm_is_refused_and_recapture_commits_once(
        qt_application, tmp_path
    )
