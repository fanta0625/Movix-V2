"""Real Workspace controls edit independent Audio Elements through one history."""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from movix.core import Clip, Time
from movix.core._project_codec import project_to_bytes
from tests.core.support import project_document_context
from tests.editing.test_clip_compositing_edit import _audio_only_project
from tests.ui.support import WorkspaceDriver
from tests.ui.support.semantic import close_workspace_preview_runtimes


def test_native_audio_demand_retains_frozen_gain_channels_and_track() -> None:
    from movix.media._native import load_native_module
    from movix.ui.qt.audio_playback import (
        _encode_native_audio_demand, _mix_request_from_demand,
    )
    from tests.ui.test_qt_audio_playback import _decode_request

    request = _decode_request()
    contribution = replace(
        request.contributions[0], track_id="A2", level_db=Fraction(-11, 3),
        channels=(1, 0),
    )
    request = replace(request, contributions=(contribution,))
    demand = _encode_native_audio_demand(
        load_native_module(), request, Time(1, 50),
    )
    mixed = _mix_request_from_demand(demand)
    assert mixed.contributions[0].track_id == "A2"
    assert mixed.contributions[0].level_db == Fraction(-11, 3)
    assert mixed.contributions[0].channels == (1, 0)


def _audio_controls_project(tmp_path: Path, *, locked: bool = False) -> Path:
    project = _audio_only_project()
    editor = project.edit_timeline(project.timeline.id)
    original = project.timeline.get_clip("clip-a1")
    editor.remove_clip(original.id)
    editor.insert_clip("track-a1", Clip(
        original.id, original.name, original.timeline_range,
        (original.elements[0], replace(
            original.elements[0], id="second-audio",
        )),
        primary_element_id=original.primary_element_id,
    ))
    if locked:
        editor.set_track_locked("track-a1", True)
    path = tmp_path / "audio-controls.movix"
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    return path


def _open_audio_controls(qt_application: object, path: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    assert window.open_project(path) is not None
    window.resize(1920, 1080)
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    tab = next(
        item for item in window.workspace.observe().tabs if item.is_current
    )
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id,
    )
    driver.open_audio_mix()
    driver.select_audio_mix_element("second-audio")
    return window, driver, session


def test_audio_levels_commit_per_field_and_channels_need_apply(
    qt_application: object, tmp_path: Path,
) -> None:
    """Levels are independent scalars; the channel mapping is a composite."""

    window = None
    try:
        window, driver, session = _open_audio_controls(
            qt_application, _audio_controls_project(tmp_path)
        )
        panel = window._current_runtime().audio_mix_panel
        assert session.observe().editing.history.entry_count == 0

        # 1. Finishing the Track level field commits exactly one entry and
        # leaves every Element level and channel mapping untouched.
        driver.set_audio_mix_level(track=True, text="-3.5")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the Track level field to commit one entry",
        )
        after_track = session.observe()
        assert after_track.project.timeline.get_track(
            "track-a1"
        ).audio_level_db == Fraction(-7, 2)
        clip = after_track.project.timeline.get_clip("clip-a1")
        assert clip.element("second-audio").mix.level_db == 0
        assert clip.element("second-audio").mix.channels is None

        # 2. Finishing the Element level field commits its own entry only.
        driver.set_audio_mix_level(track=False, text="6.25")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 2,
            description="the Element level field to commit one entry",
        )
        after_element = session.observe()
        clip = after_element.project.timeline.get_clip("clip-a1")
        assert clip.element("second-audio").mix.level_db == Fraction(25, 4)
        assert clip.element("second-audio").mix.channels is None
        assert clip.element("clip-a1-element").mix.level_db == 0
        assert after_element.project.timeline.get_track(
            "track-a1"
        ).audio_level_db == Fraction(-7, 2)

        # 3. The source channel mapping is a composite draft: browsing it
        # writes nothing and says so.
        driver.select_audio_mix_channels((1, 0))
        assert session.observe().editing.history.entry_count == 2
        assert panel.feedback.text() == "Source channels are not applied yet."

        # 4. The explicit Apply writes the mapping in one more entry without
        # re-committing the already committed levels.
        driver.apply_audio_mix()
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 3,
            description="Apply to commit the channel mapping",
        )
        applied = session.observe()
        clip = applied.project.timeline.get_clip("clip-a1")
        assert clip.element("second-audio").mix.channels == (1, 0)
        assert clip.element("second-audio").mix.level_db == Fraction(25, 4)
        assert panel.feedback.text() == ""

        # 5. Each committed attribute keeps its own understandable history.
        timeline = driver.timeline()
        timeline.click_undo()
        clip = session.observe().project.timeline.get_clip("clip-a1")
        assert clip.element("second-audio").mix.channels is None
        assert clip.element("second-audio").mix.level_db == Fraction(25, 4)
        timeline.click_undo()
        clip = session.observe().project.timeline.get_clip("clip-a1")
        assert clip.element("second-audio").mix.level_db == 0
        timeline.click_redo()
        timeline.click_redo()
        clip = session.observe().project.timeline.get_clip("clip-a1")
        assert clip.element("second-audio").mix.channels == (1, 0)
        assert clip.element("second-audio").mix.level_db == Fraction(25, 4)
    finally:
        if window is not None:
            close_workspace_preview_runtimes(window)
            window.deleteLater()
            qt_application.processEvents()


def test_audio_level_field_enter_then_focus_out_commits_once(
    qt_application: object, tmp_path: Path,
) -> None:
    """Enter and the later focus-out boundary must not double submit."""

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDoubleSpinBox

    window = None
    try:
        window, driver, session = _open_audio_controls(
            qt_application, _audio_controls_project(tmp_path)
        )
        page = driver._tabs.currentWidget()
        editor = page.findChild(QDoubleSpinBox, "audioMixTrackLevel")
        assert editor is not None
        driver._click_widget(editor, description="audio track level")
        QTest.keyClick(
            editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
        )
        QTest.keyClicks(editor, "-6")
        QTest.keyClick(editor, Qt.Key.Key_Return)
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="Enter to commit the Track level once",
        )
        # Returning focus to another widget re-emits editingFinished; the same
        # value must not become a second transaction.
        another = page.findChild(QDoubleSpinBox, "audioMixElementLevel")
        driver._click_widget(another, description="audio element level")
        editor.setFocus(Qt.FocusReason.OtherFocusReason)
        QTest.keyClick(editor, Qt.Key.Key_Return)
        driver.process_events()
        assert session.observe().editing.history.entry_count == 1
        assert session.observe().project.timeline.get_track(
            "track-a1"
        ).audio_level_db == Fraction(-6)
    finally:
        if window is not None:
            close_workspace_preview_runtimes(window)
            window.deleteLater()
            qt_application.processEvents()


def test_audio_level_can_be_resubmitted_after_undo(
    qt_application: object, tmp_path: Path,
) -> None:
    """A committed level that is undone must be committable again.

    The per-field commit dedupe is a *gesture* boundary (Enter and the following
    focus-out), never a history of values: after Undo the Project holds the old
    level again, so typing the same number must produce a new transaction
    instead of leaving the control showing a value the Project does not have.
    """

    window = None
    try:
        window, driver, session = _open_audio_controls(
            qt_application, _audio_controls_project(tmp_path)
        )
        panel = window._current_runtime().audio_mix_panel
        timeline = driver.timeline()

        # 1. Track level: commit -> Undo -> same value again commits once more.
        driver.set_audio_mix_level(track=True, text="-6")
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count == 1,
            description="the first Track level commit",
        )
        assert session.observe().project.timeline.get_track(
            "track-a1"
        ).audio_level_db == Fraction(-6)
        timeline.click_undo()
        driver.wait_for(
            lambda: session.observe().editing.history.cursor == 0,
            description="the Track level Undo to land",
        )
        assert session.observe().project.timeline.get_track(
            "track-a1"
        ).audio_level_db == 0
        assert panel.track_level.value() == 0
        driver.set_audio_mix_level(track=True, text="-6")
        driver.wait_for(
            lambda: session.observe().project.timeline.get_track(
                "track-a1"
            ).audio_level_db == Fraction(-6),
            description="the Track level to be committed again after Undo",
            observe=lambda: session.observe().project.timeline.get_track(
                "track-a1"
            ).audio_level_db,
        )
        # The new submission replaced the undone entry instead of being dropped:
        # one applied entry, no redo tail, and the control agrees with it.
        retried = session.observe().editing
        assert retried.history.cursor == 1
        assert retried.history.entry_count == 1
        assert retried.history.next_redo is None
        assert panel.track_level.value() == -6.0

        # 2. Element level: the same rule applies to the other scalar.
        driver.set_audio_mix_level(track=False, text="6.25")
        driver.wait_for(
            lambda: session.observe().project.timeline.get_clip(
                "clip-a1"
            ).element("second-audio").mix.level_db == Fraction(25, 4),
            description="the first Element level commit",
        )
        assert session.observe().editing.history.cursor == 2
        timeline.click_undo()
        driver.wait_for(
            lambda: session.observe().project.timeline.get_clip(
                "clip-a1"
            ).element("second-audio").mix.level_db == 0,
            description="the Element level Undo to land",
        )
        assert panel.element_level.value() == 0
        driver.set_audio_mix_level(track=False, text="6.25")
        driver.wait_for(
            lambda: session.observe().project.timeline.get_clip(
                "clip-a1"
            ).element("second-audio").mix.level_db == Fraction(25, 4),
            description="the Element level to be committed again after Undo",
            observe=lambda: session.observe().project.timeline.get_clip(
                "clip-a1"
            ).element("second-audio").mix.level_db,
        )
        retried = session.observe().editing
        assert retried.history.cursor == 2
        assert retried.history.entry_count == 2
        assert retried.history.next_redo is None
        # The control and the Project agree after every step.
        assert panel.element_level.value() == 6.25
        assert panel.track_level.value() == -6.0
    finally:
        if window is not None:
            close_workspace_preview_runtimes(window)
            window.deleteLater()
            qt_application.processEvents()


def test_audio_level_rejection_discards_the_draft_and_allows_a_retry(
    qt_application: object, tmp_path: Path,
) -> None:
    """A rejected submission restores the field and never blocks a retry.

    The rejection handling is the panel's own ``discard_drafts()`` boundary,
    which the Workspace calls for every non-executed audio mix result: it
    restores the accepted numbers (so the control can never show a value the
    Project does not hold) and clears the gesture dedupe, so the same value can
    be submitted again afterwards.
    """

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QDoubleSpinBox

    window = None
    try:
        window, driver, session = _open_audio_controls(
            qt_application, _audio_controls_project(tmp_path)
        )
        page = driver._tabs.currentWidget()
        panel = window._current_runtime().audio_mix_panel
        editor = page.findChild(QDoubleSpinBox, "audioMixTrackLevel")
        assert editor is not None
        submitted: list[object] = []
        panel.apply_requested.connect(submitted.append)

        def type_level(text: str, *, commit: bool) -> None:
            driver._click_widget(editor, description="audio track level")
            QTest.keyClick(
                editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
            )
            QTest.keyClicks(editor, text)
            if commit:
                QTest.keyClick(editor, Qt.Key.Key_Return)
            driver.process_events()

        # 1. Enter commits once, and the following focus-out boundary does not
        # submit the same gesture a second time.
        type_level("-6", commit=True)
        assert len(submitted) == 1
        another = page.findChild(QDoubleSpinBox, "audioMixElementLevel")
        driver._click_widget(another, description="audio element level")
        editor.setFocus(Qt.FocusReason.OtherFocusReason)
        QTest.keyClick(editor, Qt.Key.Key_Return)
        driver.process_events()
        assert len(submitted) == 1
        assert session.observe().project.timeline.get_track(
            "track-a1"
        ).audio_level_db == Fraction(-6)

        # 2. An Undo leaves the Project at 0 again; a typed but unsubmitted -6
        # makes the control differ from the Project. The rejection boundary must
        # restore the accepted number instead of leaving that difference.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: session.observe().project.timeline.get_track(
                "track-a1"
            ).audio_level_db == 0,
            description="the Track level Undo to land",
        )
        type_level("-6", commit=False)
        assert editor.value() == -6.0
        panel.discard_drafts()
        driver.process_events()
        assert editor.value() == 0.0

        # 3. The same value may be submitted again after that rejection, and it
        # still lands as exactly one transaction.
        type_level("-6", commit=True)
        assert len(submitted) == 2
        assert session.observe().project.timeline.get_track(
            "track-a1"
        ).audio_level_db == Fraction(-6)
        assert editor.value() == -6.0
    finally:
        if window is not None:
            close_workspace_preview_runtimes(window)
            window.deleteLater()
            qt_application.processEvents()


def test_locked_audio_track_rejects_level_edits_without_history(
    qt_application: object, tmp_path: Path,
) -> None:
    window = None
    try:
        window, driver, session = _open_audio_controls(
            qt_application, _audio_controls_project(tmp_path, locked=True)
        )
        locked = session.observe()
        assert locked.project.timeline.get_track("track-a1").locked is True
        panel = window._current_runtime().audio_mix_panel
        assert panel.apply.isEnabled() is False
        before = locked.editing.history.entry_count
        driver.set_audio_mix_level(track=True, text="-9")
        driver.process_events()
        after = session.observe()
        assert after.editing.history.entry_count == before
        assert after.state == locked.state
        assert after.project.timeline.get_track(
            "track-a1"
        ).audio_level_db == locked.project.timeline.get_track(
            "track-a1"
        ).audio_level_db
        assert panel.track_level.value() == float(
            locked.project.timeline.get_track("track-a1").audio_level_db
        )
    finally:
        if window is not None:
            close_workspace_preview_runtimes(window)
            window.deleteLater()
            qt_application.processEvents()
