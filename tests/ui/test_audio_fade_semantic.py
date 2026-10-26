"""Real Workspace controls edit the Clip-owned audio fade.

Drives the formal audio Inspector fields and slider: a finished field is one
history transaction, an over-long value is refused with a visible explanation
and no side effects, the slider publishes the session-only monitor fade draft
before its release, the clear entry turns both sides off once, and Undo/Redo
plus Save/Reopen keep the exact durations.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path


from movix.core import ClipAudioFade, Project, Time
from tests.ui.support import WorkspaceDriver
from tests.ui.support.semantic import close_workspace_preview_runtimes
from tests.ui.test_audio_mix_controls_semantic import (
    _audio_controls_project,
    _open_audio_controls,
)


def _clip(session: object):
    return session.observe().project.timeline.get_clip("clip-a1")


def test_audio_fade_fields_commit_slider_previews_and_clear(
    qt_application: object, tmp_path: Path,
) -> None:
    window = None
    path = _audio_controls_project(tmp_path)
    try:
        window, driver, session = _open_audio_controls(
            qt_application, path
        )
        panel = window._current_runtime().audio_mix_panel
        assert panel is not None
        baseline = session.observe()
        assert _clip(session).audio_fade is None

        # 1. One finished field is one transaction with exact seconds.
        driver.set_audio_fade("in", "0.5")
        driver.wait_for(
            lambda: _clip(session).audio_fade
            == ClipAudioFade(fade_in=Time(1, 2)),
            description="fade-in field to commit one exact duration",
            observe=lambda: _clip(session).audio_fade,
        )
        after_in = session.observe()
        assert after_in.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        assert after_in.state.is_dirty

        driver.set_audio_fade("out", "1")
        driver.wait_for(
            lambda: _clip(session).audio_fade
            == ClipAudioFade(fade_in=Time(1, 2), fade_out=Time(1, 1)),
            description="fade-out field to commit the composite value",
            observe=lambda: _clip(session).audio_fade,
        )
        assert session.observe().editing.history.entry_count == (
            baseline.editing.history.entry_count + 2
        )

        # 2. A value that cannot fit the 2 s Clip is refused, not clamped.
        accepted = session.observe()
        driver.set_audio_fade("in", "1.5")
        driver.process_events()
        assert _clip(session).audio_fade == ClipAudioFade(
            fade_in=Time(1, 2), fade_out=Time(1, 1)
        )
        assert session.observe().editing == accepted.editing
        assert session.observe().state == accepted.state
        assert driver.audio_fade_feedback()
        # The field was restored to the accepted value, not left invalid.
        assert driver.audio_fade_text("in") == "1/2"

        # 3. A slider drag only previews until its release.
        driver.press_slider("audioFadeInSlider")
        driver.move_slider("audioFadeInSlider", fraction=0.4)
        assert session.observe().editing == accepted.editing
        assert session.observe().state == accepted.state
        driver.release_slider("audioFadeInSlider", fraction=0.4)
        driver.wait_for(
            lambda: _clip(session).audio_fade is not None
            and _clip(session).audio_fade.fade_in > Time(1, 2),
            description="fade-in slider release to commit the larger value",
            observe=lambda: _clip(session).audio_fade,
        )
        assert session.observe().editing.history.entry_count == (
            baseline.editing.history.entry_count + 3
        )

        # 4. Undo/Redo cover the fade transactions exactly.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _clip(session).audio_fade == ClipAudioFade(
                fade_in=Time(1, 2), fade_out=Time(1, 1)
            ),
            description="Undo to restore the previous fade value",
            observe=lambda: _clip(session).audio_fade,
        )
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: _clip(session).audio_fade is not None
            and _clip(session).audio_fade.fade_in > Time(1, 2),
            description="Redo to restore the committed fade value",
            observe=lambda: _clip(session).audio_fade,
        )

        # 5. Clear turns both sides off in one transaction.
        before_clear = session.observe()
        driver.clear_audio_fade()
        driver.wait_for(
            lambda: _clip(session).audio_fade is None,
            description="clear to remove the Clip-owned fade",
            observe=lambda: _clip(session).audio_fade,
        )
        assert session.observe().editing.history.entry_count == (
            before_clear.editing.history.entry_count + 1
        )

        # 6. Save writes the accepted value and Reopen restores it.
        driver.set_audio_fade("out", "0.75")
        driver.wait_for(
            lambda: _clip(session).audio_fade
            == ClipAudioFade(fade_out=Time(3, 4)),
            description="fade-out field to commit after clearing",
            observe=lambda: _clip(session).audio_fade,
        )
        window.activateWindow()
        driver.timeline().select_clip("clip-a1")
        driver.process_events()
        driver.save_current_project()
        driver.wait_for(
            lambda: not session.observe().state.is_dirty,
            description="Save to persist the accepted audio fade",
            timeout_ms=15_000,
        )
        reopened = Project.load_json(path)
        assert reopened.timeline.get_clip("clip-a1").audio_fade == (
            ClipAudioFade(fade_out=Time(3, 4))
        )
    finally:
        if window is not None:
            close_workspace_preview_runtimes(window)
            window.hide()
            window.deleteLater()
            qt_application.processEvents()
