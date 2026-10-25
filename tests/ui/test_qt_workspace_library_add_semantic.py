"""Feature-library browse versus explicit add in the real Workspace.

Browsing a card stays pure navigation. The single explicit add entry is the
only library intent that writes Project, and it does so through the owning
editor's existing add control, so one activation is exactly one transaction.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QLabel  # noqa: E402

from tests.ui.test_clip_compositing_editor_semantic import (  # noqa: E402
    _project,
    _select,
)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
@pytest.mark.parametrize("font_scale", [1.0, 1.25])
def test_new_entries_fit_the_minimum_window(
    qt_application: object,
    qt_render_font: object,
    tmp_path: Path,
    locale: str,
    font_scale: float,
) -> None:
    """The direct entries stay reachable at 1200x720 with enlarged text."""

    from PySide6.QtGui import QFont

    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt._translation import _QtTranslationOwner
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    theme = _QtSemanticThemeOwner(application=qt_application)
    translation = _QtTranslationOwner(
        application=qt_application, _locale_name=locale
    )
    original_font = QFont(qt_application.font())
    font = QFont(qt_render_font)
    font.setPointSizeF(qt_render_font.pointSizeF() * font_scale)
    qt_application.setFont(font)
    window = None
    try:
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "minimum.movix")
        )
        window.resize(1_200, 720)
        workspace.process_events()
        assert window.width() >= 1_200
        assert window.height() >= 720
        workspace.open_library_tool("effects", "blur")
        add_button = workspace.library_add_button()
        library = window._current_runtime().workspace_layout.library
        assert add_button.isVisible() is True
        assert add_button.text()
        assert add_button.width() >= add_button.minimumSizeHint().width()
        for corner in (add_button.rect().topLeft(), add_button.rect().bottomRight()):
            assert library.rect().contains(
                add_button.mapTo(library, corner)
            ), (locale, font_scale, add_button.text())
        tools = window._current_runtime().workspace_layout.timeline_tools
        for name in (
            "timeline-split-button", "timeline-delete-button",
            "timeline-copy-button", "timeline-paste-button",
            "timeline-duplicate-button", "timeline-zoom-slider",
        ):
            from PySide6.QtWidgets import QWidget

            button = tools.findChild(QWidget, name)
            assert button is not None
            assert button.isVisible() is True
            for corner in (button.rect().topLeft(), button.rect().bottomRight()):
                assert tools.rect().contains(
                    button.mapTo(tools, corner)
                ), (locale, font_scale, name)
        assert workspace.layout_violations() == ()
    finally:
        if window is not None:
            _dispose(window, qt_application)
        qt_application.setFont(original_font)
        translation.close()
        theme._restore_application_visuals()


def _clip(session: object, clip_id: str = "clip-v1"):
    return session.observe().project.timeline.get_clip(clip_id)


def _open_effects(qt_application: object, tmp_path: Path):
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window, workspace, timeline, session, preview = _select(
        window, qt_application, _project(tmp_path / "library-effects.movix")
    )
    return window, workspace, timeline, session, preview


def _graphics_project(path: Path) -> tuple[Path, str, str]:
    """Build one project that already owns a later graphics object.

    The seeded object sits at 10 s so the library's own creation target (the
    graphics panel's program position, 0 s) stays non-overlapping: the point of
    the test is the library add path, not the overlap rejection.
    """

    from dataclasses import replace

    from movix.app import graphics_default_title
    from movix.core import GraphicsTrack, Time, TimeRange, TrackKind
    from movix.core._project_codec import project_from_bytes, project_to_bytes
    from tests.core.support import project_document_context

    source = _project(path)
    project = project_from_bytes(
        source.read_bytes(),
        source_context=project_document_context(source),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        track_id="track-g1",
        name="G1",
        kind=TrackKind.GRAPHICS,
        graphics=GraphicsTrack(()),
    )
    seeded = replace(
        graphics_default_title(font_family="Segoe UI"),
        id="seeded-title",
        timeline_range=TimeRange(Time.seconds(10), Time.seconds(2)),
    )
    editor.replace_graphics("track-g1", GraphicsTrack((seeded,)))
    path.write_bytes(project_to_bytes(
        project, target_context=project_document_context(path),
    ))
    return path, seeded.id, seeded.text.text


def test_browsing_is_pure_and_explicit_add_is_one_transaction(
    qt_application: object,
    tmp_path: Path,
) -> None:
    window = None
    try:
        window, workspace, timeline, session, preview = _open_effects(
            qt_application, tmp_path
        )
        baseline = session.observe()
        assert _clip(session).effects == ()

        # 1. Section, search and card browsing stay presentation only.
        workspace.open_library_section("effects")
        workspace.open_library_tool("effects", "blur")
        browsed = session.observe()
        assert browsed.editing == baseline.editing
        assert browsed.state == baseline.state
        assert _clip(session).effects == ()
        add_button = workspace.library_add_button()
        assert add_button.isVisible() is True
        assert add_button.text() == "Add Blur"

        # 2. One explicit add is exactly one transaction.
        workspace.add_library_card()
        workspace.wait_for(
            lambda: len(_clip(session).effects) == 1,
            description="the explicit library add to commit one effect",
            observe=lambda: len(_clip(session).effects),
        )
        added = session.observe()
        assert added.editing.history.entry_count == 1
        assert added.state.project_revision == (
            baseline.state.project_revision + 1
        )
        assert added.state.is_dirty is True
        effect = _clip(session).effects[0]
        assert effect.kind.value == "blur"
        # The new entry is the editor's selected effect, so the follow-up
        # parameter edit cannot silently modify a different one.
        assert preview.effect_row_count() == 1
        preview.set_effect_field("movix-effect-blur-radius", "6")
        workspace.wait_for(
            lambda: _clip(session).effects[0].params != effect.params,
            description="the new effect's radius field to commit",
            observe=lambda: _clip(session).effects[0].params,
        )
        edited = session.observe()
        assert edited.editing.history.entry_count == 2
        assert len(_clip(session).effects) == 1

        # 3. The add and the parameter edit are separate, understandable
        # history entries.
        timeline.click_undo()
        assert _clip(session).effects[0].params == effect.params
        assert len(_clip(session).effects) == 1
        timeline.click_undo()
        assert _clip(session).effects == ()
        assert session.observe().editing.history.cursor == 0
        timeline.click_redo()
        assert len(_clip(session).effects) == 1
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_add_without_a_legal_clip_reports_actionable_feedback(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    window = None
    try:
        window = WorkspaceWindow()
        assert window.open_project(_project(tmp_path / "library-empty.movix"))
        window.resize(1_920, 1_080)
        window.show()
        qt_application.processEvents()
        workspace = WorkspaceDriver(window, application=qt_application)
        tab = next(
            item for item in window.workspace.observe().tabs if item.is_current
        )
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id,
        )
        library = window._current_runtime().workspace_layout.library
        # A fresh project has no Timeline selection, so there is no legal
        # effect target. The library says what to do next and writes nothing.
        baseline = session.observe()
        workspace.open_library_section("effects")
        workspace.open_library_tool("effects", "crop")
        add_button = workspace.library_add_button()
        assert add_button.isEnabled() is True
        assert add_button.text() == "Add Crop"
        workspace.add_library_card()
        workspace.process_events()
        assert library.hint.text() == (
            "Select a video clip on the Timeline first."
        )
        assert _clip(session).effects == ()
        assert session.observe().editing == baseline.editing
        assert session.observe().state == baseline.state
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_library_add_title_creates_and_selects_a_new_object(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A created graphics object becomes the Inspector's selected object."""

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    window = None
    try:
        path, seeded_id, seeded_text = _graphics_project(
            tmp_path / "library-text.movix"
        )
        window = WorkspaceWindow()
        assert window.open_project(path) is not None
        window.resize(1_920, 1_080)
        window.show()
        qt_application.processEvents()
        workspace = WorkspaceDriver(window, application=qt_application)
        timeline = workspace.timeline()
        workspace.wait_for(
            lambda: timeline.visible_track_count() >= 1,
            description="rendered tracks to appear",
            observe=timeline.visible_track_count,
        )
        tab = next(
            item for item in window.workspace.observe().tabs if item.is_current
        )
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id,
        )
        panel = window._current_runtime().graphics_panel
        workspace.open_titles()
        workspace.wait_for(
            lambda: workspace.graphics_object_count() == 1,
            description="the seeded graphics object to be projected",
            observe=workspace.graphics_object_count,
        )
        seeded = session.observe()

        # Browse the Text section: still no Project change.
        workspace.open_library_section("text")
        workspace.open_library_tool("text", "title")
        browsed = session.observe()
        assert browsed.editing == seeded.editing
        assert browsed.state == seeded.state
        add_button = workspace.library_add_button()
        assert add_button.isVisible() is True
        assert add_button.text() == "Add title"

        workspace.add_library_card()
        workspace.wait_for(
            lambda: workspace.graphics_object_count() == 2,
            description="the explicit add to create one graphics object",
            observe=workspace.graphics_object_count,
        )
        created = session.observe()
        assert created.editing.history.entry_count == (
            seeded.editing.history.entry_count + 1
        )
        objects = created.project.timeline.graphics_tracks[0].graphics_objects
        assert len(objects) == 2
        new_object = next(item for item in objects if item.id != seeded_id)
        # The new object is the Inspector's selection, so a following edit
        # cannot silently rewrite the object that was selected before.
        assert panel.selected_object_id() == new_object.id

        # A following content edit targets the new object only.
        applied_before = created.state.project_revision
        workspace.set_graphics_title_text("New title body")
        assert panel._pending.text() == "Unapplied edits"
        workspace.apply_graphics()
        workspace.wait_for(
            lambda: session.observe().state.project_revision > applied_before,
            description="the graphics Apply to commit the new object's text",
            observe=lambda: session.observe().state.project_revision,
        )
        final = session.observe()
        objects = final.project.timeline.graphics_tracks[0].graphics_objects
        seeded_object = next(item for item in objects if item.id == seeded_id)
        new_object = next(item for item in objects if item.id != seeded_id)
        assert seeded_object.text_blocks[0][1].text == seeded_text
        assert new_object.text_blocks[0][1].text == "New title body"
        assert panel.selected_object_id() == new_object.id
        # A committed Apply clears the unapplied-edit marker.
        assert panel._pending.text() == ""
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_library_add_title_without_a_track_reports_owner_feedback(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = None
    try:
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "library-notrack.movix")
        )
        panel = window._current_runtime().graphics_panel
        workspace.open_titles()
        before = session.observe()
        workspace.open_library_section("text")
        workspace.open_library_tool("text", "title")
        workspace.add_library_card()
        workspace.process_events()
        after = session.observe()
        assert after.editing == before.editing
        assert after.state == before.state
        assert after.project.timeline.graphics_tracks == ()
        feedback = panel.findChild(QLabel, "movix-graphics-feedback")
        assert feedback is not None
        assert feedback.text() == (
            "Add a graphics track before creating an object."
        )
    finally:
        if window is not None:
            _dispose(window, qt_application)


@pytest.mark.parametrize(
    ("section", "card"),
    (
        ("transitions", "cross_dissolve"),
        ("captions", "edit"),
        ("color", "grade"),
        ("audio", "mix"),
    ),
)
def test_browse_only_cards_expose_no_add_entry(
    qt_application: object,
    tmp_path: Path,
    section: str,
    card: str,
) -> None:
    """Capabilities without a single-target add keep the inspector entry."""

    from movix.ui.qt import WorkspaceWindow

    window = None
    try:
        window = WorkspaceWindow()
        window, workspace, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / f"library-{section}.movix")
        )
        before = session.observe()
        workspace.open_library_tool(section, card)
        workspace.process_events()
        add_button = workspace.library_add_button()
        assert add_button.isVisible() is False
        after = session.observe()
        assert after.editing == before.editing
        assert after.state == before.state
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_duplicate_add_delivery_adds_exactly_one_object(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A re-delivered add intent cannot add a second object."""

    window = None
    try:
        window, workspace, timeline, session, preview = _open_effects(
            qt_application, tmp_path
        )
        library = window._current_runtime().workspace_layout.library
        workspace.open_library_tool("effects", "crop")
        baseline = session.observe()
        # One gesture delivered twice: the second delivery arrives in the same
        # event-loop turn, which is exactly the double-signal / re-delivered
        # callback hazard.
        library.add_requested.emit("effects", "crop")
        library.add_requested.emit("effects", "crop")
        workspace.process_events()
        assert len(_clip(session).effects) == 1
        assert session.observe().editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )
        # A later, genuinely separate user activation is still accepted.
        workspace.add_library_card()
        workspace.wait_for(
            lambda: len(_clip(session).effects) == 2,
            description="a separate explicit add to be accepted",
            observe=lambda: len(_clip(session).effects),
        )
        assert session.observe().editing.history.entry_count == (
            baseline.editing.history.entry_count + 2
        )
    finally:
        if window is not None:
            _dispose(window, qt_application)


def test_repeated_refresh_and_rebrowse_never_adds_again(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Re-filtering, re-browsing and re-projecting stay zero side effects."""

    window = None
    try:
        window, workspace, timeline, session, preview = _open_effects(
            qt_application, tmp_path
        )
        workspace.open_library_tool("effects", "blur")
        workspace.add_library_card()
        workspace.wait_for(
            lambda: len(_clip(session).effects) == 1,
            description="the explicit add to commit one effect",
            observe=lambda: len(_clip(session).effects),
        )
        settled = session.observe()
        for _ in range(3):
            workspace.open_library_tool("effects", "blur")
            workspace.open_library_section("color")
            workspace.open_library_section("effects")
            workspace.process_events()
        after = session.observe()
        assert len(_clip(session).effects) == 1
        assert after.editing == settled.editing
        assert after.state == settled.state
    finally:
        if window is not None:
            _dispose(window, qt_application)
