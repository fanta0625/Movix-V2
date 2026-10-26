"""Real Workspace style cards and per-character animation controls.

Owner: movix.ui.qt. The Inspector Title/Graphics panel is the only writer-facing
surface: browsing a style card changes nothing, applying a preset or a text
animation is exactly one Router transaction, and the accepted object keeps its
text, identity, program range, own Fade and background.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from movix.core import (
    FrameRate,
    GraphicsColor,
    GraphicsFade,
    GraphicsShape,
    GraphicsShapeStyle,
    GraphicsTextAnimationEasing,
    GraphicsTextAnimationPreset,
    GraphicsTextBlock,
    GraphicsTextStyle,
    GraphicsTrack,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    Time,
    TimeRange,
    TitleObject,
    TrackKind,
    GraphicObject,
)
from movix.app import graphics_style_preset
from movix.ui.qt import WorkspaceWindow
from tests.ui.support import WorkspaceDriver
from tests.ui.test_qt_timeline_graphics_semantic import (
    _project as _graphics_project,
)
from tests.ui.test_qt_workspace_window import _dispose_window


_RATE = FrameRate(25)


def _title_and_graphic_documents() -> tuple[dict, dict]:
    """Encode one Title and one later Graphic through the real Core codec."""

    from movix.core._project_codec import project_to_dict

    project = Project.create(
        name="Presets",
        sequence_name="Sequence",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            _RATE, ProgramCanvas(640, 360, Fraction(1))
        ),
        project_id="project-ui-presets",
        sequence_id="sequence-ui-presets",
        timeline_id="timeline-ui-presets",
    )
    style = GraphicsTextStyle.default(font_family="Segoe UI")
    title = TitleObject(
        "title-ui",
        TimeRange(Time.zero(), Time.frames(125, _RATE)),
        GraphicsFade(),
        GraphicsTextBlock("标题 Title", style),
        None,
    )
    graphic = GraphicObject(
        "graphic-ui",
        TimeRange(Time.frames(150, _RATE), Time.frames(12, _RATE)),
        GraphicsFade(),
        GraphicsShapeStyle(
            GraphicsShape.RECTANGLE,
            Fraction(1, 4),
            Fraction(1, 4),
            Fraction(1, 2),
            Fraction(1, 2),
            GraphicsColor(0, 200, 0, 255),
        ),
    )
    project.edit_timeline(project.timeline.id).add_track(
        track_id="track-ui-presets",
        name="Titles",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack((title, graphic)),
    )
    document = project_to_dict(
        project,
        target_context=ProjectDocumentContext(
            MediaPathFlavor.POSIX, "/ui-presets.movix"
        ),
    )
    objects = document["timeline"]["tracks"][0]["graphics"]["objects"]
    return objects[0], objects[1]


def _open_titles_tab(
    window: object,
    application: object,
    path: Path,
    *,
    add_title: bool = True,
) -> tuple[WorkspaceDriver, object, object]:
    driver = WorkspaceDriver(window, application=application)
    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
        observe=timeline.visible_track_count,
    )
    tab = next(
        item for item in window.workspace.observe().tabs if item.is_current
    )
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    driver.open_titles()
    if add_title:
        driver.add_graphics_title()
    return driver, timeline, session


def _object(session: object, panel: object) -> object:
    project = session.observe().project
    assert project is not None
    return project.timeline.get_graphics_object(panel.selected_object_id())


def _history(session: object) -> int:
    return session.observe().editing.history.entry_count


def test_style_preset_is_one_transaction_and_preserves_content(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open_titles_tab(
            window, qt_application, _graphics_project(tmp_path, objects=())
        )
        panel = window._current_runtime().graphics_panel
        driver.set_graphics_title_text("中文标题\nSecond line")
        driver.apply_graphics()
        before = session.observe()
        accepted = _object(session, panel)
        assert accepted.text.text == "中文标题\nSecond line"

        preset = graphics_style_preset("yellow_pop")
        driver.apply_graphics_style_preset("yellow_pop")
        expected = before.editing.history.entry_count + 1
        driver.wait_for(
            lambda: _history(session) == expected,
            description="the preset to commit one history entry",
            observe=lambda: _history(session),
        )
        after = session.observe()
        assert after.state.project_revision == (
            before.state.project_revision + 1
        )
        updated = _object(session, panel)
        assert updated.id == accepted.id
        assert updated.timeline_range == accepted.timeline_range
        assert updated.fade == accepted.fade
        assert updated.background == accepted.background
        assert updated.text.text == "中文标题\nSecond line"
        style = updated.text.style
        assert style.font.weight == preset.weight
        assert style.color == preset.color
        assert style.outline == preset.outline
        assert style.shadow == preset.shadow
        assert style.x_fraction == accepted.text.style.x_fraction
        assert style.y_fraction == accepted.text.style.y_fraction

        # The committed preset is reversible through the one Project history.
        timeline.click_undo()
        driver.wait_for(
            lambda: _object(session, panel).text.style.color
            == accepted.text.style.color,
            description="Undo to restore the previous style",
            observe=lambda: _object(session, panel).text.style.color,
        )
        timeline.click_redo()
        driver.wait_for(
            lambda: _object(session, panel).text.style.color == preset.color,
            description="Redo to restore the preset style",
            observe=lambda: _object(session, panel).text.style.color,
        )
    finally:
        _dispose_window(window, qt_application)


def test_style_preset_is_refused_while_a_draft_is_unapplied(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, _, session = _open_titles_tab(
            window, qt_application, _graphics_project(tmp_path, objects=())
        )
        before = session.observe()
        driver.set_graphics_title_text("Draft title")
        driver.apply_graphics_style_preset("clean_white")
        driver.wait_for(
            lambda: "Apply or cancel" in driver.graphics_feedback(),
            description="the preset refusal to reach the panel feedback",
            observe=driver.graphics_feedback,
        )
        assert _history(session) == before.editing.history.entry_count
        driver.click_graphics_control("movix-graphics-cancel")
        driver.process_events()
        driver.apply_graphics_style_preset("clean_white")
        expected = before.editing.history.entry_count + 1
        driver.wait_for(
            lambda: _history(session) == expected,
            description="the preset to commit after Cancel",
            observe=lambda: _history(session),
        )
    finally:
        _dispose_window(window, qt_application)


def test_presets_and_animation_are_hidden_for_graphic_objects(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        title, graphic = _title_and_graphic_documents()
        driver, _, _session = _open_titles_tab(
            window,
            qt_application,
            _graphics_project(tmp_path, objects=(title, graphic)),
            add_title=False,
        )
        assert driver.graphics_object_count() == 2
        driver.select_graphics_object(0)
        driver.wait_for(
            lambda: driver.graphics_presets_visible() is True,
            description="presets to be offered for the Title object",
            observe=driver.graphics_presets_visible,
        )
        assert driver.graphics_text_animation_visible() is True
        driver.select_graphics_object(1)
        driver.wait_for(
            lambda: driver.graphics_presets_visible() is False,
            description="presets to hide for a Graphic object",
            observe=driver.graphics_presets_visible,
        )
        assert driver.graphics_text_animation_visible() is False
        driver.select_graphics_object(0)
        driver.wait_for(
            lambda: driver.graphics_presets_visible() is True,
            description="presets to return for the Title object",
            observe=driver.graphics_presets_visible,
        )
        assert driver.graphics_text_animation_visible() is True
    finally:
        _dispose_window(window, qt_application)


def test_text_animation_apply_clear_and_undo(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open_titles_tab(
            window, qt_application, _graphics_project(tmp_path, objects=())
        )
        panel = window._current_runtime().graphics_panel
        before = session.observe()
        accepted = _object(session, panel)
        assert getattr(accepted, "text_animation", None) is None
        assert driver.graphics_text_animation_max_frames() == 125

        driver.set_graphics_text_animation(
            preset_label="Per character fade",
            frames=20,
            easing_label="Ease in and out",
        )
        driver.apply_graphics_text_animation()
        expected = before.editing.history.entry_count + 1
        driver.wait_for(
            lambda: _history(session) == expected,
            description="the text animation to commit",
            observe=lambda: _history(session),
        )
        animated = _object(session, panel)
        assert animated.text_animation is not None
        assert (
            animated.text_animation.preset
            is GraphicsTextAnimationPreset.FADE
        )
        assert animated.text_animation.easing is (
            GraphicsTextAnimationEasing.EASE_IN_OUT
        )
        assert animated.text.text == accepted.text.text
        assert animated.timeline_range == accepted.timeline_range

        driver.clear_graphics_text_animation()
        cleared = before.editing.history.entry_count + 2
        driver.wait_for(
            lambda: _history(session) == cleared,
            description="the cleared animation to commit",
            observe=lambda: _history(session),
        )
        assert getattr(_object(session, panel), "text_animation", None) is None

        timeline.click_undo()
        driver.wait_for(
            lambda: getattr(
                _object(session, panel), "text_animation", None
            )
            is not None,
            description="Undo to restore the text animation",
            observe=lambda: getattr(
                _object(session, panel), "text_animation", None
            ),
        )
    finally:
        _dispose_window(window, qt_application)
