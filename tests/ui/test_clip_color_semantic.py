"""Real Workspace acceptance for Clip grading, input color and scopes."""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path
import shutil

import pytest

from tests.ui.support.capabilities import require_audio_output_device  # noqa: E402
from tests.ui.test_qt_workspace_window import _dispose_window

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (  # noqa: E402
    ClipColorAdjustments,
    ColorInterpretationOrigin,
    Project,
    Time,
)

_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "media"
    / "av_sync_preview_project.movix.json"
)


def _clip(session: object):
    return session.observe().project.timeline.get_clip("video-a")


def _open_color_tab(qt_application: object, tmp_path: Path):
    """Open the grading fixture with one video Clip selected and bound."""

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    path = tmp_path / "color-tab.movix"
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
    timeline.select_clip("video-a")
    workspace.wait_for(
        lambda: preview.color_projection() is not None,
        description="Color inspector to bind the selected Clip",
        observe=preview.color_projection,
    )
    tab = window.workspace.observe().tabs[0]
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    return window, workspace, timeline, preview, session


def test_exact_grading_value_survives_a_refocus_without_an_edit(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """The grading field renders its exact value and never rewrites it on blur.

    A rounded float rendering would turn the accepted ``1/3`` into ``333/1000``
    as soon as the field is focused and left again.
    """

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    window, workspace, timeline, preview, session = _open_color_tab(
        qt_application, tmp_path
    )
    try:
        preview.click_color_control("movix-color-check-input")
        workspace.wait_for(
            lambda: preview.color_field_enabled("movix-color-exposure"),
            description="input color to admit grading",
            observe=lambda: preview.color_field_enabled(
                "movix-color-exposure"
            ),
        )
        preview.set_color_field("movix-color-exposure", "1/3")
        workspace.wait_for(
            lambda: _clip(session).color.exposure_stops == Fraction(1, 3),
            description="Exposure to commit the exact value",
            observe=lambda: _clip(session).color.exposure_stops,
        )
        assert preview.color_field_text("movix-color-exposure") == "1/3"
        accepted = session.observe()
        accepted_history = accepted.editing.history.entry_count
        field = preview.compositing_field("movix-color-exposure")

        # Focus the field and leave it through a real Tab: no edit, no write.
        workspace._click_widget(field, description="Exposure field")
        QTest.keyClick(field, Qt.Key.Key_Tab)
        workspace.process_events()
        assert _clip(session).color.exposure_stops == Fraction(1, 3)
        assert preview.color_field_text("movix-color-exposure") == "1/3"
        assert session.observe().editing == accepted.editing

        # The projection re-renders the exact accepted value on Undo/Redo too.
        timeline.click_undo()
        workspace.wait_for(
            lambda: _clip(session).color.exposure_stops == Fraction(0),
            description="Undo to restore the neutral exposure",
            observe=lambda: _clip(session).color.exposure_stops,
        )
        assert preview.color_field_text("movix-color-exposure") == "0"
        timeline.click_redo()
        workspace.wait_for(
            lambda: _clip(session).color.exposure_stops == Fraction(1, 3),
            description="Redo to restore the exact exposure",
            observe=lambda: _clip(session).color.exposure_stops,
        )
        assert preview.color_field_text("movix-color-exposure") == "1/3"
        # Undo/Redo walk the same two entries; no blur ever added a third.
        assert session.observe().editing.history.entry_count == accepted_history
    finally:
        _dispose_window(window, qt_application)


def test_color_grading_scopes_and_input_confirmation_in_workspace(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    path = tmp_path / "color.movix"
    shutil.copyfile(_FIXTURE, path)
    media = _FIXTURE.with_name("av_sync_preview.mp4")
    shutil.copyfile(media, tmp_path / media.name)

    window = WorkspaceWindow()
    try:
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
        timeline.select_clip("video-a")
        workspace.wait_for(
            lambda: preview.color_projection() is not None,
            description="Color inspector to bind the selected Clip",
            observe=preview.color_projection,
        )
        session = window.workspace.get_project_session(
            tab_id=window.workspace.observe().tabs[0].tab_id,
            session_id=window.workspace.observe().tabs[0].session_id,
        )
        assert _clip(session).color == ClipColorAdjustments()
        assert not session.observe().state.is_dirty

        # Missing/complete input color is resolved through the real control.
        preview.click_color_control("movix-color-check-input")
        workspace.wait_for(
            lambda: len(
                session.observe().project.color_interpretations
            )
            == 1,
            description="input color check to persist one interpretation",
            observe=lambda: len(
                session.observe().project.color_interpretations
            ),
        )
        interpretation = session.observe().project.color_interpretations[0]
        assert interpretation.origin is ColorInterpretationOrigin.DERIVED
        assert interpretation.stream_id == "video-stream-0"
        assert session.observe().state.is_dirty
        baseline = session.observe()

        preview.set_color_field("movix-color-exposure", "1")
        workspace.wait_for(
            lambda: _clip(session).color.exposure_stops == Fraction(1),
            description="Exposure to commit one grading transaction",
            observe=lambda: _clip(session).color.exposure_stops,
        )
        graded = session.observe()
        assert graded.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        assert graded.state.project_revision == baseline.state.project_revision + 1
        preview.set_color_field("movix-color-temperature", "7200")
        workspace.wait_for(
            lambda: _clip(session).color.temperature_kelvin == Fraction(7200),
            description="Temperature to commit its exact value",
            observe=lambda: _clip(session).color.temperature_kelvin,
        )

        # Monitor-only bypass never touches Project, history or revision.
        before_bypass = session.observe()
        preview.click_color_control("movix-color-bypass")
        assert preview.color_bypass_checked()
        after_bypass = session.observe()
        assert after_bypass.state.project_revision == (
            before_bypass.state.project_revision
        )
        assert after_bypass.editing.history.entry_count == (
            before_bypass.editing.history.entry_count
        )
        assert after_bypass.state.is_dirty == before_bypass.state.is_dirty
        preview.click_color_control("movix-color-bypass")
        assert not preview.color_bypass_checked()

        # Reset restores only the grading family and is undoable.
        before_reset = _clip(session)
        compositing_before = before_reset.compositing
        effects_before = before_reset.effects
        preview.click_color_control("movix-color-reset")
        workspace.wait_for(
            lambda: _clip(session).color == ClipColorAdjustments(),
            description="Reset Color to restore the neutral parameters",
            observe=lambda: _clip(session).color,
        )
        assert _clip(session).compositing == compositing_before
        assert _clip(session).effects == effects_before
        timeline.click_undo()
        workspace.wait_for(
            lambda: _clip(session).color.exposure_stops == Fraction(1),
            description="Undo to restore the graded parameters",
            observe=lambda: _clip(session).color.exposure_stops,
        )
        timeline.click_redo()
        workspace.wait_for(
            lambda: _clip(session).color == ClipColorAdjustments(),
            description="Redo to restore the reset parameters",
            observe=lambda: _clip(session).color,
        )

        # Save persists the grading intent and the input interpretation.
        workspace.save_current_project()
        saved = Project.load_json(str(path))
        assert saved.timeline.get_clip("video-a").color == ClipColorAdjustments()
        assert len(saved.color_interpretations) == 1
        assert saved.color_interpretations[0].origin is (
            ColorInterpretationOrigin.DERIVED
        )

        # The three scopes measure the fresh Program frame and clear on change.
        # Measuring needs a rendered Program frame; this Program carries audio,
        # so the transport needs a real audio output device.
        require_audio_output_device()
        preview.show_scopes()
        assert preview.scopes_visible()
        workspace.wait_for(
            lambda: preview.scopes_measurement() is not None,
            description="Program scopes to measure the fresh frame",
            observe=preview.scopes_measurement,
        )
        measurement = preview.scopes_measurement()
        assert len(measurement.luma_histogram) == 256
        assert measurement.pixel_count > 0
        first_status = preview.scopes_status()
        assert first_status
        preview.select_scope_tab(1)
        assert preview.scopes_grid("rgb_parade") is not None
        preview.select_scope_tab(2)
        assert preview.scopes_grid("vectorscope") is not None
        preview.select_scope_tab(0)
        preview.seek_to_time(Time.seconds(1))
        workspace.wait_for(
            lambda: preview.scopes_measurement() is None,
            description="seek to invalidate the previous scope reading",
            observe=preview.scopes_measurement,
        )
        workspace.wait_for(
            lambda: preview.scopes_measurement() is not None,
            description="the new Program frame to be measured",
            observe=preview.scopes_measurement,
        )
    finally:
        _dispose_window(window, qt_application)
