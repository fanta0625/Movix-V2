"""Semantic Workspace tests for the Program timecode readout and position input.

Covers ``PM-REQ-051``/``052``/``053``/``054``/``055``/``057``/``058`` through
the real product entry: the Program Monitor's readout, its position input, the
Source Monitor's Program record readout, tab switching, and the guarantee that
an uncommitted label never moves the transport or the Project.
"""

from __future__ import annotations

import importlib.util
import shutil
from fractions import Fraction
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="PySide6 and PyAV are required for the real transport",
)

from PySide6.QtCore import Qt
from movix.app import CommandId, FocusScope
from movix.app.workspace_commands import CommandReasonCode
from movix.core import Time
from tests.ui.support.semantic import WorkspaceDriver


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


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


def _copy_project(tmp_path: Path, name: str = "preview_project.movix.json"):
    shutil.copy2(
        _FIXTURES / "av_sync_preview_project.movix.json", tmp_path / name
    )
    shutil.copy2(
        _FIXTURES / "av_sync_preview.mp4", tmp_path / "av_sync_preview.mp4"
    )
    return tmp_path / name


def _open_window(qt_application, project_file: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    assert window.open_project(project_file) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    preview = driver.preview()
    preview.wait_for_transport()
    return window, driver, preview


def test_program_readout_is_a_frame_label_of_the_sequence_rate(
    qt_application, tmp_path: Path
) -> None:
    window, driver, preview = _open_window(
        qt_application, _copy_project(tmp_path)
    )
    try:
        # The fixture Sequence is 30 s at 25/1.
        assert preview.timecode_text() == "00:00:00:00 / 00:00:30:00"

        seek_target = Time.frames(137, preview.root._edit_rate)
        preview.seek_to_time(seek_target)
        preview.wait_for_position(seek_target)
        assert preview.timecode_text() == "00:00:05:12 / 00:00:30:00"

        # One Program frame step moves the same label by one frame field.
        preview.click_next_frame()
        stepped = seek_target + preview.root._edit_rate.frame_duration
        preview.wait_for_position(stepped)
        assert preview.timecode_text() == "00:00:05:13 / 00:00:30:00"

        # Playing only advances the same label.
        preview.click_play()
        preview.wait_for_playing(True)
        preview.wait_for(
            lambda: preview.position() > stepped,
            description="Program playback to advance the position",
            observe=preview.position,
        )
        preview.click_pause()
        preview.wait_for_playing(False)
        assert preview.timecode_text() == (
            f"{_label(preview.position(), 25)} / 00:00:30:00"
        )

        # The Program EOS keeps its own label.
        preview.seek_to_time(Time.seconds(30))
        preview.wait_for_position(Time.seconds(30))
        assert preview.timecode_text() == "00:00:30:00 / 00:00:30:00"
    finally:
        window.close()


def test_a_committed_label_seeks_without_touching_the_project(
    qt_application, tmp_path: Path
) -> None:
    window, driver, preview = _open_window(
        qt_application, _copy_project(tmp_path)
    )
    try:
        session = _current_session(window)
        before = _project_fingerprint(session)
        target = Time.frames(187, preview.root._edit_rate)

        preview.type_timecode("00:00:07:12")
        assert preview.timecode_field_text() == "00:00:07:12"
        preview.submit_timecode()
        preview.wait_for_position(target)

        assert preview.timecode_text() == "00:00:07:12 / 00:00:30:00"
        assert preview.timecode_field_text() == ""
        assert driver.timeline().playhead() == target
        assert _project_fingerprint(session) == before
    finally:
        window.close()


def test_uncommitted_text_never_becomes_a_transport_command(
    qt_application, tmp_path: Path
) -> None:
    window, driver, preview = _open_window(
        qt_application, _copy_project(tmp_path)
    )
    try:
        seek_target = Time.frames(50, preview.root._edit_rate)
        preview.seek_to_time(seek_target)
        preview.wait_for_position(seek_target)

        preview.focus_timecode_field()
        focus_scope = window._interaction_observer.observe()[0]
        assert focus_scope is FocusScope.TEXT_INPUT
        state = window._command_router.snapshot().state_for(
            CommandId.PLAYBACK_TOGGLE
        )
        # A focused position input owns the keyboard: the global transport
        # command is not available and reports the text-input gate.
        assert state.enabled is False
        assert state.reason_code is CommandReasonCode.TEXT_INPUT_ACTIVE

        preview.type_timecode("00:00:0")
        for key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Space):
            preview.press_in_timecode_field(key)
        assert preview.timecode_field_text() == "00:00:0 "
        assert preview.position() == seek_target
        assert preview.is_playing() is False

        # Enter is the only submission; Escape drops the candidate.
        preview.press_in_timecode_field(Qt.Key.Key_Escape)
        assert preview.timecode_field_text() == ""
        assert preview.position() == seek_target
        assert preview.is_playing() is False
    finally:
        window.close()


def test_a_rejected_label_keeps_the_position_and_the_text(
    qt_application, tmp_path: Path
) -> None:
    window, driver, preview = _open_window(
        qt_application, _copy_project(tmp_path)
    )
    try:
        seek_target = Time.frames(75, preview.root._edit_rate)
        preview.seek_to_time(seek_target)
        preview.wait_for_position(seek_target)
        before = preview.timecode_text()

        preview.type_timecode("00:00:00:99")
        preview.submit_timecode()
        assert preview.position() == seek_target
        assert preview.timecode_text() == before
        assert preview.timecode_field_text() == "00:00:00:99"
        assert preview.timecode_feedback_text() == (
            "The frame field must be between 0 and 24 at the current edit rate."
        )

        # Correcting the same field commits one legal position.
        preview.type_timecode("00:00:03:00")
        preview.submit_timecode()
        preview.wait_for_position(Time.seconds(3))
        assert preview.timecode_feedback_text() == ""
    finally:
        window.close()


def test_a_label_past_the_program_end_settles_on_the_program_end(
    qt_application, tmp_path: Path
) -> None:
    """A legal label after EOS never extends the program (PM-REQ-054/069)."""

    window, driver, preview = _open_window(
        qt_application, _copy_project(tmp_path)
    )
    try:
        session = _current_session(window)
        before = _project_fingerprint(session)

        preview.type_timecode("00:05:00:00")
        preview.submit_timecode()
        preview.wait_for_position(Time.seconds(30))
        assert preview.timecode_text() == "00:00:30:00 / 00:00:30:00"
        assert preview.is_playing() is False
        assert _project_fingerprint(session) == before
    finally:
        window.close()


def test_a_negative_label_returns_to_the_program_start(
    qt_application, tmp_path: Path
) -> None:
    window, driver, preview = _open_window(
        qt_application, _copy_project(tmp_path)
    )
    try:
        seek_target = Time.frames(125, preview.root._edit_rate)
        preview.seek_to_time(seek_target)
        preview.wait_for_position(seek_target)

        preview.type_timecode("-00:00:01:00")
        preview.submit_timecode()
        preview.wait_for_position(Time.zero())
        assert preview.timecode_text() == "00:00:00:00 / 00:00:30:00"
        assert preview.timecode_feedback_text() == (
            "Negative positions are normalized to the program start."
        )
        assert driver.timeline().playhead() == Time.zero()
    finally:
        window.close()


def test_tab_switch_and_close_keep_each_readout_and_text(
    qt_application, tmp_path: Path
) -> None:
    first_dir = tmp_path / "first"
    second_dir = tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    first = _copy_project(first_dir)
    second = _copy_project(second_dir)

    window, driver, preview = _open_window(qt_application, first)
    try:
        seek_target = Time.frames(137, preview.root._edit_rate)
        preview.seek_to_time(seek_target)
        preview.wait_for_position(seek_target)
        first_label = preview.timecode_text()
        preview.type_timecode("00:00:0")

        assert window.open_project(second) is not None
        driver.process_events()
        second_preview = driver.preview()
        second_preview.wait_for_transport()
        second_preview.seek_to_time(Time.seconds(2))
        second_preview.wait_for_position(Time.seconds(2))
        assert second_preview.timecode_text() == "00:00:02:00 / 00:00:30:00"
        # The other tab's uncommitted text is not copied into this monitor.
        assert second_preview.timecode_field_text() == ""

        driver.select_tab(0)
        driver.process_events()
        restored = driver.preview()
        assert restored.timecode_text() == first_label
        # Leaving the field (here by switching tabs) keeps the candidate text
        # and never becomes a transport intent.
        assert restored.timecode_field_text() == "00:00:0"
        assert restored.position() == seek_target

        # Closing the other tab leaves this monitor's readout intact.
        driver.close_tab(1)
        driver.process_events()
        assert driver.preview().timecode_text() == first_label
    finally:
        window.close()


def _label(at: Time, rate: int) -> str:
    """The expected ``HH:MM:SS:FF`` label of one exact position."""

    frames = at.to_fraction() * Fraction(rate, 1)
    total = frames.numerator // frames.denominator
    seconds, frame_field = divmod(total, rate)
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}:{frame_field:02d}"
