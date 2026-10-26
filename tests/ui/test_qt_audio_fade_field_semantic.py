"""Regression: the audio-fade fields keep exact values and stay in sync.

Two review findings are pinned here through the real Workspace audio panel:

* a fade duration is an exact Core ``Time``. Merely focusing the field and
  leaving it (or editing the other side) must never submit a display-rounded
  value, and a persisted value longer than a shortened Clip must stay visible
  instead of being clamped by the widget;
* the slider is a second view of the same accepted value, so Undo/Redo,
  Save/Reopen, a target switch and a cancelled gesture must all move the handle
  back to the accepted duration before the next operation.

The panel fields are plain exact-fraction line edits; the slider only mirrors
them. No test writes Project state directly after the initial fixture.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from movix.core import Clip, ClipAudioFade, Project, Time
from tests.ui.support import WorkspaceDriver
from tests.ui.support.semantic import close_workspace_preview_runtimes
from tests.ui.test_audio_mix_controls_semantic import (
    _audio_controls_project,
    _open_audio_controls,
)

_FIXTURE = (
    Path(__file__).parents[1]
    / "fixtures"
    / "media"
    / "multi_audio_project.movix.json"
)
_CLIP = "clip-a1"
_IN_SLIDER = "audioFadeInSlider"
_OUT_SLIDER = "audioFadeOutSlider"


def _clip(session: object):
    return session.observe().project.timeline.get_clip(_CLIP)


def _replace_fade(path: Path, fade: ClipAudioFade) -> None:
    """Persist one accepted fade fixture value without a UI command."""

    project = Project.load_json(path)
    clip = project.timeline.get_clip(_CLIP)
    editor = project.edit_timeline(project.timeline.id)
    editor.remove_clip(clip.id)
    editor.insert_clip(
        "track-a1",
        Clip(
            clip.id,
            clip.name,
            clip.timeline_range,
            clip.elements,
            primary_element_id=clip.primary_element_id,
            audio_fade=fade,
        ),
    )
    project.save_json(path)


def _close(window, application) -> None:
    close_workspace_preview_runtimes(window)
    window.hide()
    window.deleteLater()
    application.processEvents()


def test_focus_without_input_never_rounds_or_commits_a_fade(
    qt_application: object, tmp_path: Path,
) -> None:
    path = _audio_controls_project(tmp_path)
    window, driver, session = _open_audio_controls(qt_application, path)
    try:
        # 1/3 s cannot be shown exactly by a decimal spin box; commit it through
        # the real exact field first, then prove focus changes keep it.
        driver.set_audio_fade("in", "1/3")
        driver.wait_for(
            lambda: _clip(session).audio_fade
            == ClipAudioFade(fade_in=Time(1, 3)),
            description="typed 1/3 to commit the exact accepted value",
            observe=lambda: _clip(session).audio_fade,
        )
        accepted = session.observe()
        assert driver.audio_fade_text("in") == "1/3"
        assert driver.audio_fade_text("out") == "0"

        # Click + Tab (focus-out) with no typing.
        field = driver.audio_fade_editor("in")
        driver._click_widget(field, description="fade-in field")
        driver.process_events()
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        QTest.keyClick(field, Qt.Key.Key_Tab)
        driver.process_events()
        assert _clip(session).audio_fade == ClipAudioFade(
            fade_in=Time(1, 3)
        )
        assert session.observe().editing == accepted.editing
        assert session.observe().state == accepted.state

        # Focus the other side (another component of the same Clip value) and
        # leave it again: still zero transactions.
        out_field = driver.audio_fade_editor("out")
        driver._click_widget(out_field, description="fade-out field")
        QTest.keyClick(out_field, Qt.Key.Key_Tab)
        driver.process_events()
        assert _clip(session).audio_fade == ClipAudioFade(
            fade_in=Time(1, 3)
        )
        assert session.observe().editing == accepted.editing

        # Resubmitting the same exact text is a no-op.
        driver.set_audio_fade("in", "1/3")
        assert session.observe().editing == accepted.editing

        # Editing the other side submits the exact composite value and never
        # changes this side's accepted 1/3.
        driver.set_audio_fade("out", "1/4")
        driver.wait_for(
            lambda: _clip(session).audio_fade
            == ClipAudioFade(fade_in=Time(1, 3), fade_out=Time(1, 4)),
            description="fade-out edit to keep the exact fade-in",
            observe=lambda: _clip(session).audio_fade,
        )
        assert driver.audio_fade_text("in") == "1/3"
        assert driver.audio_fade_text("out") == "1/4"

        # An explicit different exact value commits exactly once.
        driver.set_audio_fade("in", "1/2")
        driver.wait_for(
            lambda: _clip(session).audio_fade
            == ClipAudioFade(fade_in=Time(1, 2), fade_out=Time(1, 4)),
            description="typed exact fade-in to commit once",
            observe=lambda: _clip(session).audio_fade,
        )
        assert session.observe().editing.history.entry_count == (
            accepted.editing.history.entry_count + 2
        )
        assert driver.audio_fade_text("in") == "1/2"
    finally:
        _close(window, qt_application)


def test_over_long_preserved_fade_is_not_clamped_or_rewritten(
    qt_application: object, tmp_path: Path,
) -> None:
    path = _audio_controls_project(tmp_path)
    # A structural edit may leave a fade pair that no longer fits the 2 s Clip
    # (1.5 s + 1 s). The widget must show both exact values, refuse any implicit
    # rewrite, and only a new explicit legal value may commit.
    _replace_fade(
        path,
        ClipAudioFade(
            fade_in=Time(3, 2), fade_out=Time(1, 1)
        ),
    )
    window, driver, session = _open_audio_controls(qt_application, path)
    try:
        accepted = session.observe()
        assert driver.audio_fade_text("in") == "3/2"
        assert driver.audio_fade_text("out") == "1"
        assert "must fit" in driver.audio_fade_feedback()

        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        field = driver.audio_fade_editor("in")
        driver._click_widget(field, description="fade-in field")
        QTest.keyClick(field, Qt.Key.Key_Tab)
        driver.process_events()
        # No clamping to the Clip length and no transaction.
        assert _clip(session).audio_fade == ClipAudioFade(
            fade_in=Time(3, 2), fade_out=Time(1, 1)
        )
        assert driver.audio_fade_text("in") == "3/2"
        assert session.observe().editing == accepted.editing
        assert session.observe().state == accepted.state

        # Editing only one side to a legal composite commits that exact value.
        driver.set_audio_fade("out", "0")
        driver.wait_for(
            lambda: _clip(session).audio_fade
            == ClipAudioFade(fade_in=Time(3, 2)),
            description="legal composite fade to commit exactly once",
            observe=lambda: _clip(session).audio_fade,
        )
        assert driver.audio_fade_text("in") == "3/2"
        assert session.observe().editing.history.entry_count == (
            accepted.editing.history.entry_count + 1
        )
        assert "must fit" not in driver.audio_fade_feedback()
    finally:
        _close(window, qt_application)


def test_fade_slider_tracks_the_accepted_value_on_every_rebind(
    qt_application: object, tmp_path: Path,
) -> None:
    path = _audio_controls_project(tmp_path)
    window, driver, session = _open_audio_controls(qt_application, path)
    try:
        driver.set_audio_fade("out", "0.5")
        driver.wait_for(
            lambda: _clip(session).audio_fade
            == ClipAudioFade(fade_out=Time(1, 2)),
            description="fade-out field to commit 1/2 s",
            observe=lambda: _clip(session).audio_fade,
        )
        assert driver.audio_fade_text("out") == "1/2"
        accepted_slider = driver.slider_value(_OUT_SLIDER)
        assert accepted_slider > 0

        # Undo must move the handle back with the field (review finding 2).
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _clip(session).audio_fade is None,
            description="Undo to remove the accepted fade",
            observe=lambda: _clip(session).audio_fade,
        )
        assert driver.audio_fade_text("out") == "0"
        assert driver.slider_value(_OUT_SLIDER) == 0

        # Redo restores both views of the accepted value.
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: _clip(session).audio_fade
            == ClipAudioFade(fade_out=Time(1, 2)),
            description="Redo to restore the accepted fade",
            observe=lambda: _clip(session).audio_fade,
        )
        assert driver.audio_fade_text("out") == "1/2"
        assert driver.slider_value(_OUT_SLIDER) == accepted_slider

        # A cancelled gesture restores the handle before the next operation.
        driver.press_slider(_OUT_SLIDER)
        driver.move_slider(_OUT_SLIDER, fraction=0.9)
        assert session.observe().editing.history.entry_count > 0
        before_cancel = session.observe()
        driver.escape_slider_drag(_OUT_SLIDER)
        assert driver.slider_value(_OUT_SLIDER) == accepted_slider
        assert driver.audio_fade_text("out") == "1/2"
        assert session.observe().editing == before_cancel.editing

        # The next slider operation still commits exactly one transaction.
        driver.drag_slider(_OUT_SLIDER, fraction=0.1)
        driver.wait_for(
            lambda: _clip(session).audio_fade is not None
            and _clip(session).audio_fade.fade_out < Time(1, 2),
            description="next slider operation to commit a smaller fade",
            observe=lambda: _clip(session).audio_fade,
        )

        # Save/Reopen and an element switch both rebind the slider exactly.
        driver.timeline().select_clip("clip-a1")
        driver.process_events()
        expected = _clip(session).audio_fade
        driver.save_current_project()
        driver.wait_for(
            lambda: Project.load_json(path)
            .timeline.get_clip(_CLIP)
            .audio_fade
            == expected,
            description="Save to persist the accepted fade",
            timeout_ms=15_000,
        )
        window2, driver2, session2 = _open_audio_controls(
            qt_application, path
        )
        try:
            driver2.wait_for(
                lambda: _clip(session2).audio_fade == expected,
                description="reopened Project to load the accepted fade",
                observe=lambda: _clip(session2).audio_fade,
            )
            assert driver2.audio_fade_text("out") == (
                f"{expected.fade_out.to_fraction().numerator}/"
                f"{expected.fade_out.to_fraction().denominator}"
            )
            assert driver2.slider_value(_OUT_SLIDER) > 0
        finally:
            _close(window2, qt_application)
    finally:
        _close(window, qt_application)


def test_fade_slider_resyncs_when_switching_between_clips(
    qt_application: object,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        assert window.open_project(_FIXTURE) is not None
        window.resize(1_920, 1_080)
        window.show()
        driver.process_events()
        driver.open_audio_mix()
        tab = next(
            item
            for item in window.workspace.observe().tabs
            if item.is_current
        )
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        driver.select_audio_mix_element("multi-audio-clip-a1-element")
        driver.set_audio_fade("in", "0.5")
        driver.wait_for(
            lambda: session.observe().project.timeline.get_clip(
                "multi-audio-clip-a1"
            ).audio_fade == ClipAudioFade(fade_in=Time(1, 2)),
            description="first Clip fade to commit",
            observe=lambda: session.observe().project.timeline.get_clip(
                "multi-audio-clip-a1"
            ).audio_fade,
        )
        first_slider = driver.slider_value(_IN_SLIDER)
        assert first_slider > 0

        # Switching to a Clip without a fade clears both views.
        driver.select_audio_mix_track("multi-audio-a2")
        driver.select_audio_mix_element("multi-audio-clip-a2-element")
        driver.wait_for(
            lambda: driver.audio_fade_text("in") == "0",
            description="second Clip fade field to be empty",
            observe=lambda: driver.audio_fade_text("in"),
        )
        assert driver.slider_value(_IN_SLIDER) == 0

        # Switching back rebinds the first Clip's accepted value.
        driver.select_audio_mix_track("multi-audio-a1")
        driver.select_audio_mix_element("multi-audio-clip-a1-element")
        driver.wait_for(
            lambda: driver.audio_fade_text("in") == "1/2",
            description="first Clip fade field to be restored",
            observe=lambda: driver.audio_fade_text("in"),
        )
        assert driver.slider_value(_IN_SLIDER) == first_slider
    finally:
        _close(window, qt_application)
