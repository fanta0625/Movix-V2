"""Transport keyboard channel: Space, frame steps, sequence start/end.

The keys are owned by one table that also feeds the F1 reference, so these
tests check both the handler and the displayed rows. Nothing here needs media:
the assertions are the real signals and the real dispatch the transport
buttons already use.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.ui.test_qt_workspace_window import (
    _dispose_window,
    _new_named_project,
    _settle_layout,
)


def _open(tmp_path: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_600, 1_000)
    _new_named_project(window, tmp_path / "transport-keys.movix", "Keys")
    window.show()
    _settle_layout(window)
    return window


def _focus_preview(application: object, window: object) -> object:
    from PySide6.QtCore import Qt

    panel = window._current_runtime().preview_panel
    panel.setFocus(Qt.FocusReason.OtherFocusReason)
    application.processEvents()
    return panel


def test_space_dispatches_the_same_program_toggle(qt_application, tmp_path) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.app import CommandId

    window = _open(tmp_path)
    try:
        panel = _focus_preview(qt_application, window)
        dispatched: list[object] = []
        original = window._dispatch_preview_command
        window._dispatch_preview_command = lambda runtime, command_id: (
            dispatched.append(command_id) or None
        )
        try:
            QTest.keyClick(panel, Qt.Key.Key_Space)
            qt_application.processEvents()
        finally:
            window._dispatch_preview_command = original
        assert dispatched == [CommandId.PLAYBACK_TOGGLE]
    finally:
        _dispose_window(window, qt_application)


def test_arrows_and_home_end_drive_the_preview_transport(
    qt_application, tmp_path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = _open(tmp_path)
    try:
        panel = _focus_preview(qt_application, window)
        steps: list[str] = []
        seeks: list[object] = []
        panel.step_next_requested.connect(lambda: steps.append("next"))
        panel.step_prev_requested.connect(lambda: steps.append("previous"))
        panel.seek_requested.connect(seeks.append)

        QTest.keyClick(panel, Qt.Key.Key_Right)
        QTest.keyClick(panel, Qt.Key.Key_Left)
        qt_application.processEvents()
        assert steps == ["next", "previous"]

        QTest.keyClick(panel, Qt.Key.Key_Home)
        QTest.keyClick(panel, Qt.Key.Key_End)
        qt_application.processEvents()
        assert len(seeks) == 2
        assert seeks[0].to_fraction() == 0
        # An empty Sequence ends where it starts, so the clamp is the start.
        assert seeks[1].to_fraction() == 0
    finally:
        _dispose_window(window, qt_application)


def test_transport_keys_never_fire_from_a_text_field(
    qt_application, tmp_path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit

    window = _open(tmp_path)
    field = QLineEdit(window)
    try:
        panel = window._current_runtime().preview_panel
        steps: list[str] = []
        panel.step_next_requested.connect(lambda: steps.append("next"))
        field.show()
        field.setFocus(Qt.FocusReason.OtherFocusReason)
        qt_application.processEvents()
        QTest.keyClick(field, Qt.Key.Key_Right)
        QTest.keyClick(field, Qt.Key.Key_Space)
        qt_application.processEvents()
        assert steps == []
        # The field keeps its own text editing: a typed space stays a space.
        field.setText("")
        QTest.keyClick(field, Qt.Key.Key_Space)
        qt_application.processEvents()
        assert field.text() == " "
    finally:
        field.deleteLater()
        _dispose_window(window, qt_application)


@pytest.mark.parametrize(
    "modifier",
    ("ControlModifier", "AltModifier", "ShiftModifier"),
)
def test_transport_keys_ignore_modifier_chords(
    qt_application, tmp_path, modifier: str,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = _open(tmp_path)
    try:
        panel = _focus_preview(qt_application, window)
        steps: list[str] = []
        panel.step_next_requested.connect(lambda: steps.append("next"))
        QTest.keyClick(panel, Qt.Key.Key_Right, getattr(Qt.KeyboardModifier, modifier))
        qt_application.processEvents()
        assert steps == []
    finally:
        _dispose_window(window, qt_application)


def test_shortcut_reference_lists_the_workspace_keys(
    qt_application, tmp_path,
) -> None:
    window = _open(tmp_path)
    try:
        rows = window.shortcut_reference_rows()
        playback = [row for row in rows if row.group == "playback"]
        assert [row.name for row in playback] == [
            "Play/Pause",
            "Previous Frame",
            "Next Frame",
            "Go to Sequence Start",
            "Go to Sequence End",
        ]
        assert [row.keys for row in playback] == [
            ("Space",),
            ("Left",),
            ("Right",),
            ("Home",),
            ("End",),
        ]
        scopes = {row.name: row.scope for row in playback}
        # Space acts wherever no text field owns the keyboard; the navigation
        # keys stay on the two surfaces that own the transport.
        assert scopes["Play/Pause"] == "Anywhere except a text field"
        assert scopes["Next Frame"] == "Timeline or Program monitor focus"
        edit_keys = {
            row.keys: row.name for row in rows if row.group == "edit"
        }
        assert edit_keys[("M",)] == "Mute/Unmute Audio Clip"
        assert edit_keys[("C",)] == "Blade Tool"
        assert edit_keys[("V",)] == "Selection Tool"
        view_keys = {
            row.keys: row.name for row in rows if row.group == "view"
        }
        assert view_keys[("Ctrl+1",)] == "Focus Media Panel"
        assert view_keys[("Ctrl+2",)] == "Focus Timeline"
        assert view_keys[("Ctrl+3",)] == "Focus Inspector"
        assert view_keys[("Ctrl+4",)] == "Focus Assistant"
        assert view_keys[("Ctrl+0",)] == "Reset Monitor Zoom"
        view_scopes = {
            row.keys: row.scope for row in rows if row.group == "view"
        }
        assert view_scopes[("Ctrl+1",)] == "Anywhere"
        assert view_scopes[("Ctrl+0",)] == "Timeline or Program monitor focus"
    finally:
        _dispose_window(window, qt_application)


def test_tool_keys_switch_the_timeline_mode(qt_application, tmp_path) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = _open(tmp_path)
    try:
        panel = _focus_preview(qt_application, window)
        timeline = window._current_runtime().timeline
        assert timeline.blade_enabled is False
        QTest.keyClick(panel, Qt.Key.Key_C)
        qt_application.processEvents()
        assert timeline.blade_enabled is True
        QTest.keyClick(panel, Qt.Key.Key_V)
        qt_application.processEvents()
        assert timeline.blade_enabled is False
    finally:
        _dispose_window(window, qt_application)


def test_mute_key_reaches_the_clip_mute_intent(
    qt_application, tmp_path,
) -> None:
    """M routes to the mute intent; the command gate still decides the edit.

    The project here has no Audio Clip, so the real action is disabled and must
    not run. The assertion is the routing itself, which is what this module
    owns; the command's own gate is covered by the mute tests.
    """

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from movix.ui.qt._workspace_shortcuts import MUTE_CLIP

    window = _open(tmp_path)
    try:
        panel = _focus_preview(qt_application, window)
        calls: list[bool] = []
        window._workspace_keys._callbacks[MUTE_CLIP] = lambda: calls.append(True)
        QTest.keyClick(panel, Qt.Key.Key_M)
        qt_application.processEvents()
        assert calls == [True]
    finally:
        _dispose_window(window, qt_application)


def test_focus_keys_move_the_keyboard_to_the_panels(
    qt_application, tmp_path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = _open(tmp_path)
    try:
        panel = _focus_preview(qt_application, window)
        layout = window._current_runtime().workspace_layout
        expectations = (
            (Qt.Key.Key_1, layout.media_body, "movix-media-reserved-body"),
            (
                Qt.Key.Key_2,
                window._current_runtime().timeline,
                "movix-timeline",
            ),
            (
                Qt.Key.Key_4,
                layout.assistant.panel.draft,
                "movix-assistant-draft",
            ),
        )
        for key, _target, object_name in expectations:
            QTest.keyClick(panel, key, Qt.KeyboardModifier.ControlModifier)
            qt_application.processEvents()
            focused = qt_application.focusWidget()
            assert focused is not None
            assert focused.objectName() == object_name
        # Ctrl+3 lands inside the Inspector; the exact field is its own choice,
        # so only the ownership is asserted.
        QTest.keyClick(panel, Qt.Key.Key_3, Qt.KeyboardModifier.ControlModifier)
        qt_application.processEvents()
        inspector = window._current_runtime().program_settings_panel
        focused = qt_application.focusWidget()
        assert focused is not None and inspector.isAncestorOf(focused)
    finally:
        _dispose_window(window, qt_application)


def test_focus_keys_still_work_while_a_text_field_has_focus(
    qt_application, tmp_path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit

    window = _open(tmp_path)
    field = QLineEdit(window)
    try:
        field.show()
        field.setFocus(Qt.FocusReason.OtherFocusReason)
        qt_application.processEvents()
        QTest.keyClick(field, Qt.Key.Key_2, Qt.KeyboardModifier.ControlModifier)
        qt_application.processEvents()
        focused = qt_application.focusWidget()
        assert focused is not None
        assert focused.objectName() == "movix-timeline"
    finally:
        field.deleteLater()
        _dispose_window(window, qt_application)


def test_mark_keys_use_the_source_and_record_paths(
    qt_application, tmp_path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = _open(tmp_path)
    try:
        runtime = window._current_runtime()
        panel = _focus_preview(qt_application, window)
        records: list[str] = []
        panel.record_in_requested.connect(lambda: records.append("in"))
        panel.record_out_requested.connect(lambda: records.append("out"))
        QTest.keyClick(panel, Qt.Key.Key_I, Qt.KeyboardModifier.ShiftModifier)
        QTest.keyClick(panel, Qt.Key.Key_O, Qt.KeyboardModifier.ShiftModifier)
        qt_application.processEvents()
        assert records == ["in", "out"]

        source = runtime.source_runtime
        assert source is not None
        source_calls: list[str] = []
        original_in = source.mark_current_source_in
        original_out = source.mark_current_source_out
        source.mark_current_source_in = lambda: source_calls.append("in") or None
        source.mark_current_source_out = lambda: source_calls.append("out") or None
        try:
            QTest.keyClick(panel, Qt.Key.Key_I)
            QTest.keyClick(panel, Qt.Key.Key_O)
            qt_application.processEvents()
        finally:
            source.mark_current_source_in = original_in
            source.mark_current_source_out = original_out
        assert source_calls == ["in", "out"]
    finally:
        _dispose_window(window, qt_application)


def test_mark_keys_do_not_fire_from_a_text_field(
    qt_application, tmp_path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit

    window = _open(tmp_path)
    field = QLineEdit(window)
    try:
        panel = window._current_runtime().preview_panel
        records: list[str] = []
        panel.record_in_requested.connect(lambda: records.append("in"))
        field.show()
        field.setFocus(Qt.FocusReason.OtherFocusReason)
        qt_application.processEvents()
        QTest.keyClick(field, Qt.Key.Key_I, Qt.KeyboardModifier.ShiftModifier)
        qt_application.processEvents()
        assert records == []
        # QTest sends the key without an upper-case character, so the field
        # receiving the key at all is the fact that matters.
        assert field.text().lower() == "i"
    finally:
        field.deleteLater()
        _dispose_window(window, qt_application)


def test_bound_letters_still_reach_a_freshly_focused_text_field(
    qt_application, tmp_path,
) -> None:
    """A field that just took focus keeps every letter, including o/i/m/c/v.

    The receiver decides the scope: the Workspace keys never steal a key that is
    already being delivered to a text field, even while the application focus
    bookkeeping is one event behind.
    """

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window = _open(tmp_path)
    try:
        panel = window._current_runtime().media_panel_runtime.panel
        editor = panel._search_edit
        editor.setFocus()
        qt_application.processEvents()
        QTest.keyClicks(editor, "b-roll mix")
        qt_application.processEvents()
        assert editor.text() == "b-roll mix"
        # And the transport did not fire while that text was typed.
        assert window._current_runtime().preview_panel.playhead_text.startswith(
            "00:00:00:00"
        )
    finally:
        _dispose_window(window, qt_application)


def test_space_still_activates_a_focused_button(
    qt_application, tmp_path,
) -> None:
    """Space stays the activation key of a focused control."""

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QToolButton

    window = _open(tmp_path)
    try:
        panel = window._current_runtime().media_panel_runtime.panel
        # The list-mode entry is always enabled, so Space has a real button to
        # activate instead of a disabled one.
        button = panel.findChild(QToolButton, "movix-media-panel-list-mode")
        assert button is not None and button.isEnabled()
        assert button.isChecked() is False
        button.setFocus(Qt.FocusReason.OtherFocusReason)
        qt_application.processEvents()
        QTest.keyClick(button, Qt.Key.Key_Space)
        qt_application.processEvents()
        assert button.isChecked() is True
    finally:
        _dispose_window(window, qt_application)
