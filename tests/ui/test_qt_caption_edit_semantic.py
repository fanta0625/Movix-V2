"""Semantic Qt tests for Caption Track, cue, style and SRT import editing.

Every user intent in this module is produced through the real Workspace
widgets (``WorkspaceDriver`` + ``QTest``) and lands in the Core Project through
the unique ``WorkspaceCommandRouter`` and unified history. The native file
picker is the only substituted boundary: ``QFileDialog`` static calls are
replaced with the deterministic path the test prepared, which is the same
boundary the rest of the suite uses. The SRT review dialog itself is real.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (  # noqa: E402
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    Time,
    TrackKind,
)
from movix.core._project_codec import project_to_bytes  # noqa: E402

_EDIT_RATE = FrameRate(25, 1)


def _flavor():
    from movix.core import MediaPathFlavor

    import os

    return (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )


def _base_project() -> Project:
    return Project.create(
        name="Captions",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-captions",
        sequence_id="sequence-captions",
        timeline_id="timeline-captions",
    )


def _write(path: Path, project: Project) -> Path:
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _caption_project(path: Path) -> Path:
    project = _base_project()
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-m1", name="M1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-m1")
    return _write(path, project)


def _current_session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _project_of(session: object) -> Project:
    project = session.observe().project
    assert project is not None
    return project


def _open(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)
    driver.wait_for(
        lambda: driver.timeline().visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=lambda: driver.timeline().visible_track_count(),
    )
    return driver, _current_session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _caption_tracks(project: Project) -> tuple[object, ...]:
    return tuple(
        track
        for track in project.timeline.tracks
        if track.kind is TrackKind.CAPTION
    )


def test_caption_track_cue_style_main_and_history(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _caption_project(tmp_path / "captions.movix")
    window = WorkspaceWindow()
    try:
        driver, session = _open(window, qt_application, path)
        driver.open_captions()

        # 1. Creating a Caption Track is one undoable Project change.
        driver.add_caption_track(name="S1", language="zh-CN")
        project = _project_of(session)
        tracks = _caption_tracks(project)
        assert len(tracks) == 1
        assert tracks[0].name == "S1"
        assert tracks[0].caption.language.tag == "zh-CN"
        assert project.sequence.main_caption_track_id is None
        assert session.observe().editing.history.entry_count == 1
        assert session.observe().state.is_dirty is True

        # 2. The main Caption Track is an explicit, persistent selection.
        driver.click_caption("captionMainSet")
        project = _project_of(session)
        track_id = _caption_tracks(project)[0].id
        assert project.sequence.main_caption_track_id == track_id
        assert session.observe().editing.history.entry_count == 2
        assert "S1" in driver.caption_main_status()
        driver.wait_for(
            lambda: any(
                label.endswith("\u2605")
                for label in driver.caption_track_labels()
            ),
            description="main caption track badge to render",
            observe=driver.caption_track_labels,
        )

        # 3. A cue is created on the exact frames the user typed.
        driver.add_caption_cue(text="\u4f60\u597d\uff0c\u4e16\u754c", start=0, end=25)
        project = _project_of(session)
        caption = _caption_tracks(project)[0].caption
        assert len(caption.cues) == 1
        cue = caption.cues[0]
        assert cue.start == Time.frames(0, _EDIT_RATE)
        assert cue.end == Time.frames(25, _EDIT_RATE)
        assert cue.text == "\u4f60\u597d\uff0c\u4e16\u754c"
        assert session.observe().editing.history.entry_count == 3

        # 4. The unified track style is applied as one transaction.
        original_size = caption.style.size_fraction
        # A cue selection reveals its start frame in the Program monitor; a
        # later Project refresh must never move the playhead on its own.
        driver.select_caption_cue(0)
        driver.wait_for(
            lambda: (driver.preview().transport_state() or {}).get("position")
            == Time.frames(0, _EDIT_RATE),
            description="cue selection to reveal its start frame",
            observe=lambda: (driver.preview().transport_state() or {}).get(
                "position"
            ),
        )
        revealed = driver.preview().transport_state()["position"]
        driver.set_caption_style_value("captionSize", "80")
        driver.click_caption_style_apply()
        assert driver.preview().transport_state()["position"] == revealed
        project = _project_of(session)
        style = _caption_tracks(project)[0].caption.style
        assert style.size_fraction == Fraction(80, 1000)
        assert style.size_fraction != original_size
        assert session.observe().editing.history.entry_count == 4

        # 5. Undo/Redo walks the same linear history.
        driver.timeline().click_undo()
        project = _project_of(session)
        assert (
            _caption_tracks(project)[0].caption.style.size_fraction
            == original_size
        )
        driver.timeline().click_undo()
        project = _project_of(session)
        assert _caption_tracks(project)[0].caption.cues == ()

        driver.timeline().click_redo()
        driver.timeline().click_redo()
        project = _project_of(session)
        assert (
            _caption_tracks(project)[0].caption.style.size_fraction
            == Fraction(80, 1000)
        )

        # 6. Save and reopen restores cue, language, style and main selection.
        driver.save_current_project()
        saved = _caption_tracks(_project_of(session))[0]
        saved_id = saved.id
    finally:
        _dispose(window, qt_application)

    reopened = WorkspaceWindow()
    try:
        driver, session = _open(
            reopened, qt_application, tmp_path / "captions.movix"
        )
        project = _project_of(session)
        tracks = _caption_tracks(project)
        assert len(tracks) == 1
        assert tracks[0].id == saved_id
        assert tracks[0].caption.language.tag == "zh-CN"
        assert project.sequence.main_caption_track_id == saved_id
        assert len(tracks[0].caption.cues) == 1
        assert (
            tracks[0].caption.style.size_fraction == Fraction(80, 1000)
        )
        assert session.observe().state.is_dirty is False
        driver.open_captions()
        assert driver.caption_cue_count() == 1
    finally:
        _dispose(reopened, qt_application)


def test_caption_overlap_is_rejected_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    path = _caption_project(tmp_path / "overlap.movix")
    window = WorkspaceWindow()
    try:
        driver, session = _open(window, qt_application, path)
        driver.open_captions()
        driver.add_caption_track(name="S1", language="en")
        driver.click_caption("captionMainSet")
        driver.add_caption_cue(text="First cue", start=0, end=50)

        before = session.observe()
        revision = before.state.project_revision
        entries = before.editing.history.entry_count
        source = before.state.session_revision

        # A same-track overlapping cue can never be committed.
        driver.add_caption_cue(text="Overlap", start=25, end=75)

        after = session.observe()
        assert after.state.project_revision == revision
        assert after.editing.history.entry_count == entries
        assert after.state.session_revision == source
        caption = _caption_tracks(_project_of(session))[0].caption
        assert len(caption.cues) == 1
        assert "not saved" in driver.caption_feedback("captionFeedback")
    finally:
        _dispose(window, qt_application)


def _drive_import_dialog(
    *,
    correct: tuple[int, int] | None = None,
    text: str | None = None,
    remove_indexes: tuple[int, ...] = (),
    commit: bool = True,
) -> None:
    """Drive the real SRT review dialog once it appears."""

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import (
        QApplication,
        QDialog,
        QListWidget,
        QPlainTextEdit,
        QPushButton,
        QSpinBox,
    )

    state = {"attempts": 0}

    def drive() -> None:
        dialog = QApplication.activeModalWidget()
        if not isinstance(dialog, QDialog):
            state["attempts"] += 1
            if state["attempts"] < 200:
                QTimer.singleShot(20, drive)
            return
        if remove_indexes:
            widget = dialog.findChild(QListWidget, "captionImportCues")
            remove = dialog.findChild(QPushButton, "captionImportRemove")
            for index in sorted(remove_indexes, reverse=True):
                widget.setCurrentRow(index)
                QTest.mouseClick(remove, Qt.MouseButton.LeftButton)
                QApplication.processEvents()
        if correct is not None:
            start, end = correct
            start_box = dialog.findChild(QSpinBox, "captionImportStart")
            end_box = dialog.findChild(QSpinBox, "captionImportEnd")
            text_box = dialog.findChild(QPlainTextEdit, "captionImportText")
            start_box.setValue(start)
            end_box.setValue(end)
            if text is not None:
                text_box.setPlainText(text)
            QTest.mouseClick(
                dialog.findChild(QPushButton, "captionImportCorrect"),
                Qt.MouseButton.LeftButton,
            )
            QApplication.processEvents()
        if commit:
            button = dialog.findChild(QPushButton, "captionImportCommit")
            if button.isEnabled():
                QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        else:
            dialog.reject()
        QApplication.processEvents()

    QTimer.singleShot(0, drive)


def _write_srt(path: Path, body: str) -> Path:
    path.write_text(body, encoding="utf-8")
    return path


def test_srt_import_candidate_is_reviewed_and_committed_atomically(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt import product_shell

    srt = _write_srt(
        tmp_path / "dialogue.srt",
        "1\n00:00:01,000 --> 00:00:02,000\n\u7b2c\u4e00\u53e5\n\n"
        "2\n00:00:02,000 --> 00:00:03,200\n\u7b2c\u4e8c\u53e5\n",
    )
    path = _caption_project(tmp_path / "import.movix")
    monkeypatch.setattr(
        product_shell.QFileDialog,
        "getOpenFileName",
        lambda *args, **kwargs: (str(srt), ""),
    )
    window = WorkspaceWindow()
    try:
        driver, session = _open(window, qt_application, path)
        driver.open_captions()
        before = session.observe()
        revision = before.state.project_revision
        entries = before.editing.history.entry_count

        # Importing into a new Caption Track requires an explicit language.
        driver.click_caption("captionImportSrt")
        driver.wait_for(
            lambda: "language" in driver.caption_feedback("captionFeedback"),
            description="import to demand an explicit caption language",
            observe=lambda: driver.caption_feedback("captionFeedback"),
        )
        assert _caption_tracks(_project_of(session)) == ()
        driver.set_caption_track_fields(name="Dialogue", language="zh-CN")

        driver.click_caption("captionImportSrt")
        _drive_import_dialog(commit=True)
        driver.wait_for(
            lambda: _caption_tracks(_project_of(session)) != (),
            description="imported Caption Track to appear",
            observe=lambda: _caption_tracks(_project_of(session)),
        )

        project = _project_of(session)
        tracks = _caption_tracks(project)
        assert len(tracks) == 1
        caption = tracks[0].caption
        assert caption.language.tag == "zh-CN"
        assert [cue.text for cue in caption.cues] == [
            "\u7b2c\u4e00\u53e5",
            "\u7b2c\u4e8c\u53e5",
        ]
        assert caption.cues[0].start == Time.frames(25, _EDIT_RATE)
        assert caption.cues[0].end == Time.frames(50, _EDIT_RATE)
        assert project.sequence.main_caption_track_id == tracks[0].id
        # One atomic import transaction, not one per cue or track.
        assert session.observe().editing.history.entry_count == entries + 1
        assert session.observe().state.project_revision == revision + 1
    finally:
        _dispose(window, qt_application)


def test_srt_import_cancelled_leaves_project_unchanged(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt import product_shell

    srt = _write_srt(
        tmp_path / "cancel.srt",
        "1\n00:00:01,000 --> 00:00:02,000\nA\n",
    )
    path = _caption_project(tmp_path / "cancel.movix")
    monkeypatch.setattr(
        product_shell.QFileDialog,
        "getOpenFileName",
        lambda *args, **kwargs: (str(srt), ""),
    )
    window = WorkspaceWindow()
    try:
        driver, session = _open(window, qt_application, path)
        driver.open_captions()
        driver.set_caption_track_fields(name="Dialogue", language="en")
        before = session.observe()
        driver.click_caption("captionImportSrt")
        _drive_import_dialog(commit=False)
        driver.wait_for(
            lambda: driver.caption_feedback("captionFeedback") == "",
            description="import candidate to be discarded",
            observe=lambda: driver.caption_feedback("captionFeedback"),
        )
        after = session.observe()
        assert after.state.project_revision == before.state.project_revision
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert _caption_tracks(_project_of(session)) == ()
        assert after.state.is_dirty is False
    finally:
        _dispose(window, qt_application)
