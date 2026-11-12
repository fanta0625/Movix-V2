"""Program timecode readout and position input (``PM-REQ-051``-``057``).

These tests drive the real ``ReferencePreviewPanel`` controls: the frame-based
readout, the position input field and its feedback label. Every assertion reads
what the panel publishes (readout text, emitted seek intent, field text) so the
label can never become a second position truth.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from movix.app.playback import (
    AVPreviewState,
    AudioDeviceRunState,
    PlaybackClockKind,
    PlaybackStatus,
    VisualStatus,
)
from movix.core import FrameRate, Time


_RATE_25 = FrameRate(25, 1)
_RATE_30 = FrameRate(30, 1)


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _state(position: Time, *, playing: bool = False) -> AVPreviewState:
    return AVPreviewState(
        generation=1,
        device_epoch=1,
        position=position,
        video_time=position,
        requested_playing=playing,
        playback_status=(
            PlaybackStatus.PLAYING if playing else PlaybackStatus.PAUSED
        ),
        visual_status=VisualStatus.FRAME,
        clock_kind=PlaybackClockKind.MONOTONIC,
        buffered_until=None,
        submitted_until=None,
        segment=None,
        video_request=None,
        audio_request=None,
        frame=None,
        error=None,
        device_state=AudioDeviceRunState.STOPPED,
        pending_audio_work=False,
        all_output_submitted=False,
    )


def _panel(*, duration: Time = Time.seconds(30), rate: FrameRate = _RATE_25):
    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    panel.configure_timeline(edit_rate=rate, duration=duration)
    panel.set_av_preview_state(_state(Time.zero()))
    panel.show()
    qapp = QApplication.instance()
    if qapp is not None:
        qapp.processEvents()
    return panel


def test_program_readout_is_a_frame_label_of_the_current_edit_rate() -> None:
    panel = _panel()
    assert panel.playhead_text == "00:00:00:00 / 00:00:30:00"

    panel.set_av_preview_state(_state(Time.frames(1, _RATE_25)))
    assert panel.playhead_text == "00:00:00:01 / 00:00:30:00"

    panel.set_av_preview_state(_state(Time.frames(25, _RATE_25)))
    assert panel.playhead_text == "00:00:01:00 / 00:00:30:00"

    panel.set_av_preview_state(_state(Time.frames(25 * 60, _RATE_25)))
    assert panel.playhead_text == "00:01:00:00 / 00:00:30:00"

    # The Program EOS is an ordinary frame position of the same grid.
    panel.set_av_preview_state(_state(Time.frames(750, _RATE_25)))
    assert panel.playhead_text == "00:00:30:00 / 00:00:30:00"

    # Playing, pausing and seeking only move the same label.
    panel.set_av_preview_state(
        _state(Time.frames(26, _RATE_25), playing=True)
    )
    assert panel.playhead_text == "00:00:01:01 / 00:00:30:00"
    panel.close()


def test_an_empty_program_reads_zero_and_still_accepts_a_label() -> None:
    """An empty Sequence has EOS 0; the readout says so instead of guessing."""

    panel = _panel(duration=Time.zero())
    assert panel.playhead_text == "00:00:00:00 / 00:00:00:00"

    emitted: list[Time] = []
    panel.seek_requested.connect(emitted.append)
    field = panel._timecode_field
    QTest.keyClicks(field, "00:00:01:00")
    QTest.keyClick(field, Qt.Key.Key_Return)
    # The panel submits one exact intent; the transport owner keeps the program
    # position at its own EOS (PM-REQ-054/069).
    assert emitted == [Time.seconds(1)]
    assert panel.playhead_text == "00:00:00:00 / 00:00:00:00"
    panel.close()


def test_readout_and_input_follow_a_changed_sequence_edit_rate() -> None:
    panel = _panel()
    panel.set_av_preview_state(_state(Time.seconds(2)))
    assert panel.playhead_text == "00:00:02:00 / 00:00:30:00"

    # The same exact position at 30/1 has 60 frames and a different duration.
    panel.configure_timeline(edit_rate=_RATE_30, duration=Time.seconds(30))
    panel.set_av_preview_state(_state(Time.seconds(2)))
    assert panel.playhead_text == "00:00:02:00 / 00:00:30:00"
    assert panel._timecode_field.edit_rate == _RATE_30

    # A non-integral rate labels with its own integer seconds grid.
    panel.configure_timeline(
        edit_rate=FrameRate(30_000, 1_001), duration=Time.seconds(30)
    )
    panel.set_av_preview_state(_state(Time.seconds(2)))
    # 2 s is 59.94 frames: the non-drop label counts 59 frames, which is the
    # documented drift of a fractional rate instead of a hidden drop-frame rule.
    assert panel.playhead_text == "00:00:01:29 / 00:00:29:29"

    # 24 frames is one second at 24 fps and 24 frames at 25 fps.
    panel.configure_timeline(
        edit_rate=FrameRate(24, 1), duration=Time.seconds(2)
    )
    panel.set_av_preview_state(_state(Time.seconds(1)))
    assert panel.playhead_text == "00:00:01:00 / 00:00:02:00"
    panel.configure_timeline(edit_rate=_RATE_25, duration=Time.seconds(2))
    panel.set_av_preview_state(_state(Time.seconds(1)))
    assert panel.playhead_text == "00:00:01:00 / 00:00:02:00"
    panel.close()


def test_a_committed_label_seeks_once_and_clears_the_field() -> None:
    panel = _panel()
    emitted: list[Time] = []
    panel.seek_requested.connect(emitted.append)

    field = panel._timecode_field
    assert field.isEnabled() is True
    QTest.keyClicks(field, "00:00:12:05")
    assert field.text() == "00:00:12:05"
    assert emitted == []

    QTest.keyClick(field, Qt.Key.Key_Return)
    assert emitted == [Time.frames(12 * 25 + 5, _RATE_25)]
    assert field.text() == ""
    assert panel._timecode_feedback.isVisible() is False

    # The readout follows the accepted position, not the typed text.
    panel.set_av_preview_state(_state(emitted[0]))
    assert panel.playhead_text == "00:00:12:05 / 00:00:30:00"
    panel.close()


def test_editing_text_and_moving_the_cursor_never_seek() -> None:
    panel = _panel()
    panel.set_av_preview_state(_state(Time.frames(50, _RATE_25)))
    accepted = panel.av_state.position
    emitted: list[Time] = []
    panel.seek_requested.connect(emitted.append)

    field = panel._timecode_field
    QTest.keyClicks(field, "00:00:0")
    assert field.cursorPosition() == 7
    QTest.keyClick(field, Qt.Key.Key_Left)
    QTest.keyClick(field, Qt.Key.Key_Left)
    assert field.cursorPosition() == 5
    assert field.text() == "00:00:0"
    QTest.keyClick(field, Qt.Key.Key_Home)
    assert field.cursorPosition() == 0
    QTest.keyClick(field, Qt.Key.Key_End)
    assert field.cursorPosition() == 7
    # Space is a transport key elsewhere in the product; here it is text input.
    QTest.keyClick(field, Qt.Key.Key_Space)
    assert field.text() == "00:00:0 "
    assert field.cursorPosition() == 8
    # Selecting text is not a submission either.
    QTest.keyClick(field, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert field.selectedText() == "00:00:0 "

    assert emitted == []
    assert panel.av_state.position == accepted
    assert panel.playhead_text == "00:00:02:00 / 00:00:30:00"
    assert field.hasSelectedText() is True
    panel.close()


def test_escape_discards_the_uncommitted_label_without_a_seek() -> None:
    panel = _panel()
    emitted: list[Time] = []
    panel.seek_requested.connect(emitted.append)

    field = panel._timecode_field
    QTest.keyClicks(field, "00:00:09:00")
    QTest.keyClick(field, Qt.Key.Key_Escape)
    assert field.text() == ""
    assert emitted == []
    assert panel.playhead_text == "00:00:00:00 / 00:00:30:00"
    panel.close()


def test_negative_label_normalizes_to_the_program_start_with_feedback() -> None:
    panel = _panel()
    panel.set_av_preview_state(_state(Time.frames(125, _RATE_25)))
    emitted: list[Time] = []
    panel.seek_requested.connect(emitted.append)

    field = panel._timecode_field
    QTest.keyClicks(field, "-00:00:05:00")
    QTest.keyClick(field, Qt.Key.Key_Return)

    assert emitted == [Time.zero()]
    assert panel._timecode_feedback.isVisible() is True
    assert (
        panel._timecode_feedback.text()
        == "Negative positions are normalized to the program start."
    )
    panel.set_av_preview_state(_state(Time.zero()))
    assert panel.playhead_text == "00:00:00:00 / 00:00:30:00"
    panel.close()


@pytest.mark.parametrize(
    ("text", "reason"),
    (
        (
            "not a timecode",
            "Enter a timecode as HH:MM:SS:FF, MM:SS:FF or SS:FF.",
        ),
        (
            "00:00:00:25",
            "The frame field must be between 0 and 24 at the current edit rate.",
        ),
        (
            "00:60:00:00",
            "Minutes and seconds must be less than 60.",
        ),
        (
            "24:00:00:00",
            "That timecode is outside the addressable range.",
        ),
        (
            "00;00;01;00",
            "Drop-frame timecode is not supported yet.",
        ),
    ),
)
def test_rejected_labels_keep_the_text_and_the_position(
    text: str,
    reason: str,
) -> None:
    panel = _panel()
    panel.set_av_preview_state(_state(Time.frames(75, _RATE_25)))
    accepted = panel.av_state.position
    emitted: list[Time] = []
    panel.seek_requested.connect(emitted.append)

    field = panel._timecode_field
    QTest.keyClicks(field, text)
    QTest.keyClick(field, Qt.Key.Key_Return)

    assert emitted == []
    assert panel.av_state.position == accepted
    assert panel.playhead_text == "00:00:03:00 / 00:00:30:00"
    # The rejected text stays so the user can correct it.
    assert field.text() == text
    assert panel._timecode_feedback.isVisible() is True
    assert panel._timecode_feedback.text() == reason
    panel.close()


def test_the_position_input_is_only_available_with_a_known_edit_rate() -> None:
    from movix.ui.qt import ReferencePreviewPanel

    panel = ReferencePreviewPanel()
    # No transport configuration yet: there is no rate to parse a label with, so
    # the input stays unavailable instead of assuming 30/1.
    assert panel._timecode_field.isEnabled() is False
    assert panel.playhead_text == "--:--:--:-- / --:--:--:--"

    panel.configure_timeline(edit_rate=_RATE_25, duration=Time.seconds(10))
    assert panel._timecode_field.isEnabled() is True

    panel.set_av_preview_state(
        replace(_state(Time.zero()), playback_status=PlaybackStatus.CLOSED)
    )
    assert panel._timecode_field.isEnabled() is False
    panel.close()


def test_a_closed_program_keeps_the_last_readout_label() -> None:
    panel = _panel()
    panel.set_av_preview_state(_state(Time.frames(125, _RATE_25)))
    panel.set_av_preview_state(
        replace(
            _state(Time.frames(125, _RATE_25)),
            playback_status=PlaybackStatus.CLOSED,
        )
    )
    assert panel.playhead_text == "00:00:05:00 / 00:00:30:00"
    panel.close()


def test_program_timecode_copy_is_translated(qapp: QApplication) -> None:
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(application=qapp, _locale_name="zh_CN")
    try:
        panel = _panel()
        field = panel._timecode_field
        assert field.accessibleName() == "节目位置时间码"
        QTest.keyClicks(field, "00:00:00:25")
        QTest.keyClick(field, Qt.Key.Key_Return)
        assert (
            panel._timecode_feedback.text()
            == "帧字段必须在 0 到 24 之间（按当前编辑帧率）。"
        )

        QTest.keyClick(field, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(field, "-00:00:01:00")
        QTest.keyClick(field, Qt.Key.Key_Return)
        assert panel._timecode_feedback.text() == "负位置会规范到节目起点。"
        panel.close()
    finally:
        owner.close()
