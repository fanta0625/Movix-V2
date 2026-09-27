"""Focused teardown regressions for test-owned Workspace windows.

A test window is dropped with ``deleteLater`` rather than the user-facing Exit
transaction.  If its per-tab Preview runtime is never closed, the decode
``QThread`` outlives the window and Qt aborts at interpreter shutdown with
``QThread: Destroyed while thread is still running`` (Windows ``0xC0000409``).
These tests pin the resource-owner boundary the test harness relies on.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from movix.app import NewWorkspaceProjectRequest
from movix.core import FrameRate, ProgramCanvas, ProgramSettings
from movix.ui.qt import WorkspaceWindow
from tests.ui.support import (
    close_workspace_preview_runtimes,
    wait_for,
)


def _app() -> QApplication:
    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _open_clean_project(window: WorkspaceWindow, path: Path) -> None:
    window.workspace.new_project(
        NewWorkspaceProjectRequest(
            "Teardown Project",
            "Program",
            "Timeline",
            path.resolve(),
            False,
            ProgramSettings(
                FrameRate(30, 1),
                ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
            ),
            window.workspace.observe().workspace_revision,
        )
    )
    window._sync_from_workspace()


def _preview_runtime(window: WorkspaceWindow):
    runtime = next(iter(window._tabs_by_id.values()))
    preview = runtime.preview_runtime
    assert preview is not None
    wait_for(
        lambda: preview.controller is not None,
        description="Preview stack to start for the open tab",
        application=_app(),
    )
    return preview


def _video_worker_thread(preview) -> object:
    decoder = preview.controller._video_decoder
    assert decoder is not None
    return decoder._thread


def test_harness_teardown_stops_preview_decode_worker(tmp_path: Path) -> None:
    application = _app()
    window = WorkspaceWindow()
    _open_clean_project(window, tmp_path / "project.movix")
    application.processEvents()
    try:
        preview = _preview_runtime(window)
        thread = _video_worker_thread(preview)
        assert thread.isRunning() is True

        close_workspace_preview_runtimes(window)

        assert preview.is_closed is True
        assert thread.isRunning() is False
    finally:
        window.hide()
        window.deleteLater()
        application.processEvents()


def test_harness_delete_later_closes_preview_decode_worker(
    tmp_path: Path,
) -> None:
    """The UI harness must stop workers when a test drops its window."""
    from PySide6.QtCore import QCoreApplication, QEvent

    application = _app()
    window = WorkspaceWindow()
    _open_clean_project(window, tmp_path / "project.movix")
    application.processEvents()
    preview = _preview_runtime(window)
    thread = _video_worker_thread(preview)
    assert thread.isRunning() is True

    # Mirror the per-test ``_dispose`` helpers: the window is dropped with
    # deleteLater, and a later event drain delivers the DeferredDelete event.
    window.hide()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()

    assert preview.is_closed is True
    assert thread.isRunning() is False


def test_window_close_stops_preview_decode_worker(tmp_path: Path) -> None:
    application = _app()
    window = WorkspaceWindow()
    _open_clean_project(window, tmp_path / "project.movix")
    application.processEvents()
    try:
        preview = _preview_runtime(window)
        thread = _video_worker_thread(preview)
        assert thread.isRunning() is True

        window.close()
        wait_for(
            lambda: preview.is_closed,
            description="Preview runtime to close after the window closes",
            application=application,
        )

        assert thread.isRunning() is False
    finally:
        window.hide()
        window.deleteLater()
        application.processEvents()


class _PreviewStub:
    """Minimal Preview runtime whose ``close`` can simulate a failure."""

    def __init__(self, failure: str | None = None) -> None:
        self._failure = failure
        self.closed = False

    def close(self) -> None:
        if self._failure is not None:
            raise RuntimeError(self._failure)
        self.closed = True


class _RuntimeStub:
    def __init__(self, preview: _PreviewStub) -> None:
        self.preview_runtime = preview


class _WindowStub:
    def __init__(self, *previews: _PreviewStub) -> None:
        self._tabs_by_id = {
            f"tab-{index}": _RuntimeStub(preview)
            for index, preview in enumerate(previews)
        }


def test_preview_teardown_propagates_real_close_failure() -> None:
    """A worker that refuses to stop must not be silently swallowed."""
    window = _WindowStub(_PreviewStub("decoder thread still running"))

    with pytest.raises(RuntimeError, match="decoder thread still running"):
        close_workspace_preview_runtimes(window)


def test_preview_teardown_skips_already_deleted_qt_wrapper() -> None:
    """Only a wrapper whose C++ object is already gone is tolerated."""
    window = _WindowStub(
        _PreviewStub(
            "libshiboken: Internal C++ object "
            "(movix.ui.qt._workspace_preview._WorkspacePreviewRuntime) "
            "already deleted."
        )
    )

    close_workspace_preview_runtimes(window)
