"""The desktop editor reopens and continues editing a headless CLI result.

The headless ``movix`` surface and the desktop editor share one Project format
and one editing owner. This test proves the handoff on a real Project file: the
CLI applies a batch (split, Cross Dissolve, blur effect) and saves it elsewhere,
the real ``WorkspaceWindow`` opens that exact file, the rendered Timeline shows
every resulting Clip, and an additional edit made in the desktop session is
saved and readable by the CLI again.
"""

from __future__ import annotations

import importlib.util
from fractions import Fraction
from pathlib import Path

import pytest

from movix.cli._operations import edit_project, inspect_project
from movix.cli.models import (
    AddClipEffectOperation,
    AddCrossDissolveOperation,
    EditRequest,
    InspectRequest,
    SplitClipOperation,
)
from tests.cli import support

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    assert application is not None
    return application


def _wait_until(predicate, *, timeout_ms: int = 10_000) -> bool:
    from PySide6.QtCore import QElapsedTimer
    from PySide6.QtTest import QTest

    timer = QElapsedTimer()
    timer.start()
    while timer.elapsed() < timeout_ms:
        _app().processEvents()
        if predicate():
            return True
        QTest.qWait(5)
    return predicate()


def _dispose(window: object) -> None:
    from tests.ui.test_qt_workspace_window import _dispose_window

    _dispose_window(window, _app())


def test_desktop_reopens_a_cli_saved_project_and_keeps_editing(
    tmp_path: Path,
) -> None:
    from movix.editing import ProjectEditRequest, ProjectEditStatus, SplitClipEdit
    from movix.ui.qt.product_shell import WorkspaceWindow
    from tests.ui.support.semantic import WorkspaceDriver

    source = support.build_two_clip_project(tmp_path / "source")
    saved = tmp_path / "handoff" / "clip result.movix"
    saved.parent.mkdir()
    headless = edit_project(
        EditRequest(
            source,
            saved,
            operations=(
                SplitClipOperation("clip2", 37),
                AddCrossDissolveOperation("clip1", "clip2", 8),
                AddClipEffectOperation("clip1", Fraction(6), 0, 20),
            ),
        )
    )
    expected_clip_ids = ["clip1", "clip2", headless.clip_ids[0]]

    window = WorkspaceWindow()
    try:
        assert window.open_project(saved) is not None
        window.resize(1_280, 800)
        window.show()
        assert _wait_until(window.isVisible)
        driver = WorkspaceDriver(window)
        runtime = window._current_runtime()
        assert runtime is not None
        state = window.workspace.observe()
        tab = next(item for item in state.tabs if item.is_current)
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        adapter = driver.timeline()

        def _cards() -> object:
            return adapter.qml_root.property("cardsModel")

        assert _wait_until(lambda: _cards() is not None)
        model = _cards()
        assert model.rowCount() == 3

        project = session.observe().project
        assert project is not None
        clip_ids = [
            clip.id
            for track in project.timeline.tracks
            for clip in track.items
        ]
        assert clip_ids == expected_clip_ids
        transition = project.timeline.transitions[0]
        assert transition.kind.value == "cross_dissolve"
        assert project.timeline.get_clip("clip1").effects[0].kind.value == "blur"

        # Continue editing inside the real desktop session, then save through
        # the Workspace keyboard command and read the file with the CLI again.
        version = session.observe().editing.version
        result = session.editing.execute(
            ProjectEditRequest(
                version,
                (
                    SplitClipEdit(
                        headless.clip_ids[0],
                        support.Time.frames(44, support.EDIT_RATE),
                        "clip-desktop-split",
                        ("element-desktop-split",),
                    ),
                ),
                "Desktop continue",
            )
        )
        assert result.status is ProjectEditStatus.COMMITTED
        from movix.app import (
            SaveWorkspaceProjectRequest,
            WorkspaceLifecycleResultStatus,
        )

        saved_state = window.workspace.observe()
        saved_tab = next(
            item for item in saved_state.tabs if item.tab_id == tab.tab_id
        )
        save_result = window.workspace.save_project(
            SaveWorkspaceProjectRequest(
                tab_id=saved_tab.tab_id,
                session_id=saved_tab.session_id,
                expected_tab_revision=saved_tab.tab_revision,
                expected_session_revision=saved_tab.session_revision,
                expected_project_revision=saved_tab.project_revision,
            )
        )
        assert save_result.status is WorkspaceLifecycleResultStatus.COMMITTED
        assert session.observe().state.is_dirty is False

        reopened = inspect_project(InspectRequest(saved)).to_json()
        clips = reopened["tracks"][0]["clips"]
        assert [clip["clip_id"] for clip in clips] == [
            "clip1",
            "clip2",
            headless.clip_ids[0],
            "clip-desktop-split",
        ]
        assert reopened["transitions"][0]["kind"] == "cross_dissolve"
        assert clips[0]["effects"][0]["kind"] == "blur"
    finally:
        _dispose(window)
