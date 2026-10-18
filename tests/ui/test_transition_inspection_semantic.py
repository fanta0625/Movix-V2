"""Real Workspace selection and inspector inputs remain strictly read-only."""

from pathlib import Path

from movix.core import FrameRate
from movix.core._project_codec import project_to_bytes
from tests.app.test_transition_inspection import _cut_project
from tests.core.support import project_document_context
from tests.ui.support import WorkspaceDriver


def _write_project(path: Path, **options: object) -> Path:
    project = _cut_project(**options)
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    return path


def _session(window: object) -> object:
    tab = next(tab for tab in window.workspace.observe().tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id,
    )


def _assert_unchanged(session: object, baseline: object) -> None:
    after = session.observe()
    assert after.state == baseline.state
    assert after.semantic_snapshot == baseline.semantic_snapshot
    assert after.editing == baseline.editing


def test_workspace_inspection_selects_cut_changes_alignment_and_rejects_excess(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        assert window.open_project(_write_project(tmp_path / "cut.movix"))
        window.resize(1920, 1080)
        window.show()
        qt_application.processEvents()
        driver = WorkspaceDriver(window, application=qt_application)
        driver.timeline().zoom_in_until_scale_at_least(2)
        session = _session(window)
        before = session.observe()
        driver.open_transition_inspection()
        assert driver.transition_inspection_text()[0] == ""
        driver.timeline().select_clip("clip-0")
        driver.set_transition_inspection(alignment_index=0, duration_frames=5)
        target, details, status = driver.transition_inspection_text()
        assert target == "<Clip 0> → <Clip 1>"
        assert "40" in details and "20" in details and "41" in details
        assert "3" in details and "2" in details
        assert status
        valid_status = status
        driver.set_transition_inspection(alignment_index=0, duration_frames=42)
        assert driver.transition_inspection_text()[2] != valid_status
        driver.set_transition_inspection(alignment_index=1, duration_frames=20)
        assert driver.transition_inspection_text()[2] == valid_status
        driver.set_transition_inspection(alignment_index=2, duration_frames=40)
        assert driver.transition_inspection_text()[2] == valid_status
        _assert_unchanged(session, before)
        driver.timeline().toggle_clip_selection("clip-1")
        driver.timeline().toggle_clip_selection("clip-0")
        driver.wait_for(
            lambda: driver.transition_inspection_text()[0:2] == ("", ""),
            description="outgoing cut estimate to clear for the last clip",
            observe=lambda: (
                driver.timeline().selected_clip_ids(),
                driver.transition_inspection_text(),
            ),
        )
        _assert_unchanged(session, before)
    finally:
        window.deleteLater()
        qt_application.processEvents()


def test_workspace_inspector_has_per_tab_drafts_and_ntsc_units(
    qt_application: object, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        assert window.open_project(_write_project(tmp_path / "a.movix"))
        window.resize(1920, 1080)
        window.show()
        qt_application.processEvents()
        driver = WorkspaceDriver(window, application=qt_application)
        driver.timeline().zoom_in_until_scale_at_least(2)
        driver.timeline().select_clip("clip-0")
        driver.open_transition_inspection()
        driver.set_transition_inspection(alignment_index=1, duration_frames=20)
        first_text = driver.transition_inspection_text()
        first_session = _session(window)
        baseline = first_session.observe()
        assert window.open_project(_write_project(
            tmp_path / "b.movix", rate=FrameRate(30_000, 1_001),
            left_handle=2, right_handle=2,
        ))
        qt_application.processEvents()
        driver.timeline().zoom_in_until_scale_at_least(2)
        driver.timeline().select_clip("clip-0")
        driver.open_transition_inspection()
        driver.set_transition_inspection(alignment_index=0, duration_frames=5)
        assert driver.transition_inspection_text()[2] != first_text[2]
        driver.select_tab(0)
        driver.open_transition_inspection()
        assert driver.transition_inspection_text() == first_text
        _assert_unchanged(first_session, baseline)
    finally:
        window.deleteLater()
        qt_application.processEvents()
