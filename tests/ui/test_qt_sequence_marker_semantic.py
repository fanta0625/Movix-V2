"""Semantic Qt UI tests for the Sequence point marker closed loop."""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MarkerColor,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    TrackKind,
    VideoStream,
)
from movix.core import Project
from movix.core._project_codec import project_to_bytes

from tests.ui.support.composite import video_clip


def _make_project_file(path: Path) -> Path:
    project = Project.create(
        name="Marker UI Test",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=ProgramCanvas(1920, 1080, Fraction(1, 1)),
        ),
    )
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX,
            str((path.parent / "clip.mov").resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(20),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 1),
            ),
        ),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(name="V1", kind=TrackKind.MEDIA, track_id="track-v1")
    editor.insert_clip(
        "track-v1",
        video_clip(
            "clip-v1",
            "asset-1",
            "video-0",
            duration=Time.seconds(5),
            name="Video Clip",
        ),
    )
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    context = ProjectDocumentContext(
        flavor,
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _markers(session: object):
    return session.observe().project.sequence.markers


_EMPTY_CARD_KEYS = ("clip-00000000",)
_CONFIRM_TEST_NODE_ID = (
    "tests/ui/test_qt_sequence_marker_semantic.py"
    "::test_semantic_marker_menu_rename_confirms_with_identity_and_undo"
)
_REPO_ROOT = Path(__file__).parents[2]


def _open_with_one_marker(
    window: object,
    application: object,
) -> tuple[Any, Any, Any, Any]:
    """Open the fixture and add one marker through the real ruler menu."""

    from tests.ui.support import WorkspaceDriver

    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    session = _current_session(window)
    workspace.wait_for(
        lambda: timeline.rendered_card_keys() == _EMPTY_CARD_KEYS,
        description="initial clip rendered",
        observe=timeline.rendered_card_keys,
    )
    timeline.use_horizontal_scale_1x()
    timeline.open_ruler_marker_menu(content_pixels=100.0)
    timeline.click_marker_action("add_here")
    workspace.wait_for(
        lambda: len(_markers(session)) == 1,
        description="one marker added",
        observe=lambda: len(_markers(session)),
    )
    marker = _markers(session)[0]
    workspace.wait_for(
        lambda: timeline.rendered_marker_ids() == (marker.id,),
        description="marker rendered",
        observe=timeline.rendered_marker_ids,
    )
    return workspace, timeline, session, marker


def test_semantic_marker_add_select_move_recolor_delete(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_project_file(tmp_path / "markers.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)

        workspace.wait_for(
            lambda: timeline.rendered_card_keys() == ("clip-00000000",),
            description="initial clip rendered",
            observe=timeline.rendered_card_keys,
        )
        timeline.use_horizontal_scale_1x()

        # 1. Add a marker through the real ruler context menu.
        timeline.open_ruler_marker_menu(content_pixels=100.0)
        timeline.click_marker_action("add_here")
        workspace.wait_for(
            lambda: len(_markers(session)) == 1,
            description="one marker added",
            observe=lambda: len(_markers(session)),
        )
        marker = _markers(session)[0]
        assert marker.time == Time.seconds(1)
        assert marker.color is MarkerColor.DEFAULT
        workspace.wait_for(
            lambda: timeline.rendered_marker_ids() == (marker.id,),
            description="marker rendered",
            observe=timeline.rendered_marker_ids,
        )

        # 2. Selection is session-only and produces no dirty/history change.
        revision_before = session.observe().state.project_revision
        history_before = session.observe().editing.history.entry_count
        timeline.click_marker(marker.id)
        assert timeline.selected_marker_id() == marker.id
        assert session.observe().state.project_revision == revision_before
        assert session.observe().editing.history.entry_count == history_before

        # 3. Drag moves the marker to an absolute frame-aligned time.
        timeline.press_marker(marker.id)
        assert timeline.marker_drag_active() is True
        timeline.move_marker_pointer(dx=400.0)
        timeline.release_marker_pointer()
        workspace.wait_for(
            lambda: _markers(session)[0].time == Time.seconds(5),
            description="marker moved to 5s",
            observe=lambda: _markers(session)[0].time,
        )

        # 4. Recolor through the marker context menu.
        timeline.open_marker_menu(marker.id)
        timeline.click_marker_action("color_green")
        workspace.wait_for(
            lambda: _markers(session)[0].color is MarkerColor.GREEN,
            description="marker recolored to green",
            observe=lambda: _markers(session)[0].color,
        )
        assert session.observe().editing.history.entry_count == 3

        # 5. Undo/redo restores the exact persisted marker sequence. The
        # dialog-driven Rename Marker... path is covered separately by
        # ``test_semantic_marker_menu_rename_confirms_with_identity_and_undo``
        # and its siblings below, which drive the real prompt through the
        # Driver's hardened modal answerer.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _markers(session)[0].color is not MarkerColor.GREEN,
            description="recolor undone",
            observe=lambda: _markers(session)[0].color,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _markers(session)[0].color is MarkerColor.GREEN,
            description="recolor redone",
            observe=lambda: _markers(session)[0].color,
        )

        # 6. Delete through the context menu.
        timeline.open_marker_menu(marker.id)
        timeline.click_marker_action("delete")
        workspace.wait_for(
            lambda: _markers(session) == (),
            description="marker deleted",
            observe=lambda: _markers(session),
        )
        assert window.statusBar() is not None
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_semantic_marker_drag_cancels_with_escape(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    project_file = _make_project_file(tmp_path / "markers_cancel.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()

        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        session = _current_session(window)
        workspace.wait_for(
            lambda: timeline.rendered_card_keys() == ("clip-00000000",),
            description="initial clip rendered",
            observe=timeline.rendered_card_keys,
        )
        timeline.use_horizontal_scale_1x()
        timeline.open_ruler_marker_menu(content_pixels=100.0)
        timeline.click_marker_action("add_here")
        workspace.wait_for(
            lambda: len(_markers(session)) == 1,
            description="one marker added",
            observe=lambda: len(_markers(session)),
        )
        marker = _markers(session)[0]
        revision = session.observe().state.project_revision

        timeline.press_marker(marker.id)
        timeline.move_marker_pointer(dx=300.0)
        timeline.cancel_drag_with_escape()
        assert _markers(session)[0].time == Time.seconds(1)
        assert session.observe().state.project_revision == revision
        assert session.observe().editing.history.entry_count == 1
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_semantic_marker_menu_rename_confirms_with_identity_and_undo(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Rename Marker... keeps the marker identity and commits exactly once.

    The prompt is opened by the real marker context menu and answered by the
    Driver's modal answerer, so this is the production path that used to abort
    the process: closing the menu re-evaluated its row model and destroyed the
    clicked row delegate while that delegate's own handler was still running
    the modal prompt.
    """

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path / "markers_rename.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()
        workspace, timeline, session, marker = _open_with_one_marker(
            window, qt_application
        )
        before = session.observe()
        new_name = "Renamed marker"

        timeline.rename_marker(marker.id, new_name)

        workspace.wait_for(
            lambda: _markers(session)[0].name == new_name,
            description="the renamed marker to publish",
            observe=lambda: _markers(session)[0].name,
        )
        observed = session.observe()
        assert [item.id for item in observed.project.sequence.markers] == [
            marker.id
        ]
        assert (
            observed.editing.history.entry_count
            == before.editing.history.entry_count + 1
        )
        assert observed.state.project_revision != before.state.project_revision
        assert observed.state.is_dirty
        # The Timeline projection renders the new label, not a stale one.
        workspace.wait_for(
            lambda: new_name in timeline.marker_summary(),
            description="the renamed marker label to render",
            observe=timeline.marker_summary,
        )

        timeline.click_undo()
        workspace.wait_for(
            lambda: _markers(session)[0].name == marker.name,
            description="the rename to undo back to the original name",
            observe=lambda: _markers(session)[0].name,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _markers(session)[0].name == new_name,
            description="the rename to redo",
            observe=lambda: _markers(session)[0].name,
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_semantic_marker_menu_rename_cancel_is_zero_side_effect(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Dismissing the prompt changes nothing at all."""

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path / "markers_rename_cancel.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()
        _, timeline, session, marker = _open_with_one_marker(
            window, qt_application
        )
        before = session.observe()

        timeline.rename_marker(marker.id, "Discarded name", accept=False)

        after = session.observe()
        assert after.semantic_snapshot == before.semantic_snapshot
        assert after.state == before.state
        assert after.editing == before.editing
        assert _markers(session)[0].name == marker.name
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_semantic_marker_menu_rename_same_and_blank_names_follow_contract(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """An unchanged name adds no history; a blank name is rejected visibly."""

    from movix.ui.qt import WorkspaceWindow

    project_file = _make_project_file(tmp_path / "markers_rename_contract.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()
        _, timeline, session, marker = _open_with_one_marker(
            window, qt_application
        )
        before = session.observe()

        timeline.rename_marker(marker.id, marker.name)

        same_name = session.observe()
        assert (
            same_name.editing.history.entry_count
            == before.editing.history.entry_count
        )
        assert _markers(session)[0].name == marker.name
        assert same_name.state.project_revision == before.state.project_revision

        timeline.rename_marker(marker.id, "   ")

        blank = session.observe()
        assert blank.semantic_snapshot == before.semantic_snapshot
        assert blank.editing == before.editing
        assert "cannot be empty" in (
            window.statusBar().currentMessage().lower()
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_semantic_marker_menu_rename_survives_an_unrelated_event_burst(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A burst before the gesture still gets the prompt answered once."""

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_qt_modal_dialog_answer_regression import (
        _BURST_TURNS,
        _pump_unrelated_events,
    )

    project_file = _make_project_file(tmp_path / "markers_rename_burst.movix")
    window = WorkspaceWindow()
    try:
        opened = window.open_project(project_file)
        assert opened is not None
        window.show()
        qt_application.processEvents()
        workspace, timeline, session, marker = _open_with_one_marker(
            window, qt_application
        )
        before = session.observe()
        bursts: list[int] = []

        def pump() -> None:
            bursts.append(_pump_unrelated_events())

        timeline.rename_marker(
            marker.id,
            "Burst renamed",
            before_gesture=pump,
        )

        assert bursts == [_BURST_TURNS], (
            f"the burst ran {bursts} turns with a dialog on screen; the "
            "scenario must pump events before the prompt exists"
        )

        def observed() -> tuple[str, int, str]:
            return (
                _markers(session)[0].name,
                session.observe().editing.history.entry_count,
                window.statusBar().currentMessage(),
            )

        workspace.wait_for(
            lambda: _markers(session)[0].name == "Burst renamed",
            description="the burst-renamed marker to publish",
            observe=observed,
        )
        assert (
            session.observe().editing.history.entry_count
            == before.editing.history.entry_count + 1
        )
    finally:
        window.hide()
        window.deleteLater()
        qt_application.processEvents()


def test_semantic_marker_menu_rename_is_bounded_in_a_subprocess(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A native abort on the real menu path fails here instead of the run.

    The confirming regression runs in a child pytest session: a reintroduced
    fatal QML lifetime abort, a hang, or a session that never reaches the
    rename all fail this test, and the child is always killed and reaped.
    """

    dump = tmp_path / "stacks.log"
    child_env = dict(os.environ)
    child_env["MOVIX_UI_HANG_DUMP"] = str(dump)
    # An abort loses buffered output; keep the child's progress readable.
    child_env["PYTHONUNBUFFERED"] = "1"
    command = [
        sys.executable,
        "-m",
        "pytest",
        _CONFIRM_TEST_NODE_ID,
        "-q",
        "-p",
        "no:cacheprovider",
        f"--basetemp={tmp_path / 'child-pytest'}",
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=str(_REPO_ROOT),
            env=child_env,
            capture_output=True,
            text=True,
            timeout=240.0,
        )
    except subprocess.TimeoutExpired as expired:
        (tmp_path / "child-timeout-stdout.log").write_text(
            _child_text(expired.stdout), encoding="utf-8"
        )
        (tmp_path / "child-timeout-stderr.log").write_text(
            _child_text(expired.stderr), encoding="utf-8"
        )
        raise AssertionError(
            "the marker rename child pytest session had to be killed; the "
            f"real menu path did not return within 240 s, see {tmp_path}"
        ) from None

    (tmp_path / "child-stdout.log").write_text(
        completed.stdout, encoding="utf-8"
    )
    (tmp_path / "child-stderr.log").write_text(
        completed.stderr, encoding="utf-8"
    )
    assert completed.returncode == 0, (
        "the marker rename child exited with "
        f"{completed.returncode} (0x{completed.returncode & 0xFFFFFFFF:08X}):"
        f"\n{completed.stdout}\n{completed.stderr}"
    )
    assert "1 passed" in completed.stdout, (
        f"the child must run the rename regression:\n{completed.stdout}"
    )
    assert "NOT supported" not in completed.stderr, (
        "Qt reported a QML object destroyed during a signal handler:\n"
        f"{completed.stderr}"
    )


def _child_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)
