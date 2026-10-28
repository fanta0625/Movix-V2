"""Real Workspace acceptance for the controlled creative LUT workflow.

COLR-UC-001 on the formal entry: browse the real library, preview a candidate
through the session-only monitor draft, apply one transaction, retune the exact
intensity, reset it, remove the LUT, Undo/Redo and the locked-Track refusal.
Offscreen passing is regression evidence only, not physical GUI/DPI acceptance.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import json
from pathlib import Path
import shutil

import pytest

from tests.ui.test_qt_workspace_window import _dispose_window

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

#: The slider owner's coalescing window is read inside the test so the PySide6
#: skip guard stays the first thing this module evaluates.
_INTENSITY_FIELD = "movix-lut-intensity"
_INTENSITY_SLIDER = "movix-lut-intensity-slider"

_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "media"
    / "av_sync_preview_project.movix.json"
)
_CLIP_ID = "video-a"


def _clip(session: object):
    return session.observe().project.timeline.get_clip(_CLIP_ID)


def _open(qt_application: object, tmp_path: Path):
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    path = tmp_path / "lut.movix"
    shutil.copyfile(_FIXTURE, path)
    media = _FIXTURE.with_name("av_sync_preview.mp4")
    shutil.copyfile(media, tmp_path / media.name)

    window = WorkspaceWindow()
    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    qt_application.processEvents()
    workspace = WorkspaceDriver(window, application=qt_application)
    timeline = workspace.timeline()
    preview = workspace.preview()
    workspace.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    timeline.select_clip(_CLIP_ID)
    workspace.wait_for(
        lambda: preview.lut_projection() is not None,
        description="creative LUT inspector to bind the selected Clip",
        observe=preview.lut_projection,
    )
    return window, workspace, timeline, preview, session, path


def _history_count(session: object) -> int:
    return int(session.observe().editing.history.entry_count)


def _escape_shortcut(window: object) -> object:
    return window._window_chrome.titlebar._fullscreen_escape


def _apply_warm_film(workspace: object, preview: object, session: object) -> None:
    """Apply one real library entry so the inspector owns a LUT to retune."""

    workspace.open_lut_panel()
    preview.select_lut_library_entry("Warm Film")
    preview.click_lut_control("movix-lut-apply")
    workspace.wait_for(
        lambda: _clip(session).lut is not None,
        description="Apply to commit the creative LUT",
        observe=lambda: _clip(session).lut,
    )


def test_creative_lut_browse_apply_retune_remove_and_undo(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, workspace, timeline, preview, session, path = _open(
        qt_application, tmp_path
    )
    try:
        baseline = session.observe()
        assert _clip(session).lut is None
        assert not baseline.state.is_dirty

        workspace.open_lut_panel()
        names = preview.lut_library_names()
        assert any(name.startswith("Warm Film") for name in names)
        assert any(name.startswith("Monochrome") for name in names)

        # Browsing is monitor-only: the Project, history and revision stay put.
        preview.select_lut_library_entry("Warm Film")
        assert preview.lut_apply_enabled()
        after_browse = session.observe()
        assert after_browse.editing == baseline.editing
        assert after_browse.state == baseline.state
        assert _clip(session).lut is None

        preview.click_lut_control("movix-lut-apply")
        workspace.wait_for(
            lambda: _clip(session).lut is not None,
            description="Apply to commit one LUT transaction",
            observe=lambda: _clip(session).lut,
        )
        applied = session.observe()
        reference = _clip(session).lut
        assert reference.name == "Warm Film"
        assert reference.intensity == Fraction(1)
        assert reference.size == 17
        assert reference.lut_id.startswith("sha256:")
        assert applied.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        assert applied.state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert applied.state.is_dirty

        preview.set_lut_intensity("0.4")
        workspace.wait_for(
            lambda: _clip(session).lut.intensity == Fraction(2, 5),
            description="intensity to commit its exact value",
            observe=lambda: _clip(session).lut.intensity,
        )
        retuned = session.observe()
        assert retuned.editing.history.entry_count == (
            applied.editing.history.entry_count + 1
        )
        assert _clip(session).lut.lut_id == reference.lut_id

        # An out-of-range candidate never reaches a command.
        before_invalid = session.observe()
        preview.set_lut_intensity("1.5")
        assert _clip(session).lut.intensity == Fraction(2, 5)
        assert preview.lut_feedback_text()
        assert session.observe().editing == before_invalid.editing

        preview.click_lut_control("movix-lut-reset-intensity")
        workspace.wait_for(
            lambda: _clip(session).lut.intensity == Fraction(1),
            description="Full strength to restore the full LUT",
            observe=lambda: _clip(session).lut.intensity,
        )

        # Undo/Redo walk the same single linear history.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _clip(session).lut.intensity == Fraction(2, 5),
            description="Undo to restore the previous intensity",
            observe=lambda: _clip(session).lut.intensity,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _clip(session).lut.intensity == Fraction(1),
            description="Redo to restore the full intensity",
            observe=lambda: _clip(session).lut.intensity,
        )

        # The saved document carries the exact reference.
        workspace.save_current_project()
        stored = json.loads(Path(path).read_text(encoding="utf-8"))
        stored_luts = [
            item["lut"]
            for track in stored["timeline"]["tracks"]
            for item in track["items"]
            if "lut" in item
        ]
        assert len(stored_luts) == 1
        assert stored_luts[0]["lut_id"] == reference.lut_id
        assert stored_luts[0]["intensity"] == {"numerator": 1, "denominator": 1}

        # Remove is one transaction and leaves no reference behind.
        preview.click_lut_control("movix-lut-remove")
        workspace.wait_for(
            lambda: _clip(session).lut is None,
            description="Remove to clear the reference",
            observe=lambda: _clip(session).lut,
        )
        removed = session.observe()
        assert removed.editing.history.entry_count == (
            retuned.editing.history.entry_count + 2
        )
        assert preview.lut_projection() is not None
        assert preview.lut_projection().lut is None
    finally:
        _dispose_window(window, qt_application)


def test_locked_track_disables_every_persistent_lut_control(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window, workspace, timeline, preview, session, _path = _open(
        qt_application, tmp_path
    )
    try:
        workspace.open_lut_panel()
        preview.select_lut_library_entry("Warm Film")
        preview.click_lut_control("movix-lut-apply")
        workspace.wait_for(
            lambda: _clip(session).lut is not None,
            description="Apply to commit the LUT",
            observe=lambda: _clip(session).lut,
        )

        timeline.toggle_track_lock(0)
        workspace.wait_for(
            lambda: not preview.lut_intensity_enabled(),
            description="locked Track to disable the LUT intensity",
            observe=preview.lut_intensity_enabled,
        )
        assert not preview.lut_apply_enabled()
        assert preview.lut_feedback_text()
        assert _clip(session).lut is not None
    finally:
        _dispose_window(window, qt_application)


def test_exact_intensity_survives_a_refocus_without_an_edit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """An exact intensity must round-trip through focus, not through a float.

    The field renders the persistent ``Fraction`` exactly, so focusing it and
    leaving again without typing cannot rewrite ``1/3`` as ``333/1000``.
    """

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window, workspace, _timeline, preview, session, _path = _open(
        qt_application, tmp_path
    )
    try:
        _apply_warm_film(workspace, preview, session)
        preview.set_lut_intensity("1/3")
        workspace.wait_for(
            lambda: _clip(session).lut.intensity == Fraction(1, 3),
            description="the exact intensity to commit",
            observe=lambda: _clip(session).lut.intensity,
        )
        assert preview.lut_intensity_text() == "1/3"
        accepted = session.observe()
        accepted_history = _history_count(session)
        field = preview.compositing_field(_INTENSITY_FIELD)

        # Focus the field and leave it through a real Tab: no edit, no write.
        workspace._click_widget(field, description="LUT intensity field")
        QTest.keyClick(field, Qt.Key.Key_Tab)
        workspace.process_events()
        assert _clip(session).lut.intensity == Fraction(1, 3)
        assert preview.lut_intensity_text() == "1/3"
        assert session.observe().editing == accepted.editing

        # Re-submitting the displayed exact text is the same-value no-op.
        preview.set_lut_intensity("1/3")
        workspace.process_events()
        assert _clip(session).lut.intensity == Fraction(1, 3)
        assert session.observe().editing == accepted.editing
        assert _history_count(session) == accepted_history
    finally:
        _dispose_window(window, qt_application)


def test_intensity_slider_escape_ends_the_operation(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The LUT intensity slider owns Escape while an operation is live.

    The window-level Escape shortcut is released to the focused slider, the
    cancel ends the operation exactly once, and no late timer, release or focus
    change may then commit the abandoned candidate.
    """

    from PySide6.QtTest import QTest

    from movix.ui.qt._inspector_slider import _InspectorSliderField

    window, workspace, _timeline, preview, session, _path = _open(
        qt_application, tmp_path
    )
    try:
        _apply_warm_film(workspace, preview, session)
        accepted = session.observe()
        accepted_history = _history_count(session)
        gestures: list[bool] = []
        preview.root.lut_panel().gesture_active.connect(gestures.append)
        assert _escape_shortcut(window).isEnabled() is True

        # A focused slider takes one real arrow-key step; the pending operation
        # owns Escape, so the shortcut must step aside for it.
        workspace.focus_slider(_INTENSITY_SLIDER)
        baseline = len(gestures)
        workspace.press_slider_key(_INTENSITY_SLIDER, "left")
        assert gestures[baseline:] == [True]
        assert preview.lut_intensity_text() != "1"
        assert workspace.slider_field_state(_INTENSITY_SLIDER) == (False, True)
        assert _escape_shortcut(window).isEnabled() is False

        workspace.escape_slider(_INTENSITY_SLIDER)
        assert gestures[baseline:] == [True, False]
        assert preview.lut_intensity_text() == "1"
        assert workspace.slider_field_state(_INTENSITY_SLIDER) == (False, False)
        assert _escape_shortcut(window).isEnabled() is True
        assert _clip(session).lut.intensity == Fraction(1)
        assert session.observe().editing == accepted.editing

        # Late events after the settled cancel commit nothing: the coalescing
        # timer may not fire, and a later release or focus change is not a
        # second end of the same operation.
        settled = list(gestures)
        QTest.qWait(
            _InspectorSliderField._DISCRETE_IDLE_MILLISECONDS + 200
        )
        workspace.process_events()
        workspace.release_slider_current(_INTENSITY_SLIDER)
        workspace._click_widget(
            preview.compositing_field(_INTENSITY_FIELD),
            description="LUT intensity field after the cancel",
        )
        workspace.process_events()
        assert gestures == settled
        assert preview.lut_intensity_text() == "1"
        assert _clip(session).lut.intensity == Fraction(1)
        assert session.observe().editing == accepted.editing

        # A cancelled drag is the same contract, and the next operation is a
        # normal commit again.
        drag_baseline = len(gestures)
        workspace.press_slider(_INTENSITY_SLIDER)
        workspace.move_slider(_INTENSITY_SLIDER, fraction=0.25)
        assert gestures[drag_baseline:] == [True]
        workspace.escape_slider_drag(_INTENSITY_SLIDER)
        assert gestures[drag_baseline:] == [True, False]
        assert preview.lut_intensity_text() == "1"
        release_baseline = len(gestures)
        workspace.release_slider(_INTENSITY_SLIDER, fraction=0.25)
        workspace.process_events()
        assert gestures[release_baseline:] == []
        assert _clip(session).lut.intensity == Fraction(1)
        assert session.observe().editing == accepted.editing
        assert _escape_shortcut(window).isEnabled() is True

        workspace.press_slider_key(_INTENSITY_SLIDER, "left")
        workspace.wait_for(
            lambda: _clip(session).lut.intensity < Fraction(1),
            description="the next slider step after a cancel to commit once",
            observe=lambda: _clip(session).lut.intensity,
        )
        assert _history_count(session) == accepted_history + 1
        assert _escape_shortcut(window).isEnabled() is True
    finally:
        _dispose_window(window, qt_application)
