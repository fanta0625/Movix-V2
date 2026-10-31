"""Inspector category navigation and the keyboard shortcut reference.

Every action goes through the real Workspace widgets and the semantic driver;
nothing here reads a Project directly or calls a private intent handler.
"""

from fractions import Fraction
import importlib.util
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.core import (  # noqa: E402
    ContainerStreamBinding,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    ProjectDocumentContext,
    StreamKind,
    Time,
    TimeRange,
    VideoDisplayTransform,
    TrackKind,
    VideoStream,
)
from movix.core._clip import Clip, ClipCompositing, VideoElement  # noqa: E402
from movix.core._project_codec import project_to_bytes  # noqa: E402
from tests.preflight.expected_media_support import (  # noqa: E402
    expected_media_baseline,
)

_EDIT_RATE = FrameRate(25)


def _flavor() -> MediaPathFlavor:
    return MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX


def _two_clip_project(path: Path) -> Path:
    """Two video Clips on one Track so selection scopes can be compared."""

    project = Project.create(
        name="Inspector Scope",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=_EDIT_RATE,
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    media_path = path.parent / "clip.mov"
    project.add_asset(
        asset_id="asset-1",
        name="Clip media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media_path.resolve()).replace("\\", "/"),
        ),
        streams=(
            VideoStream(
                id="video-0",
                duration=Time.seconds(4),
                frame_rate=_EDIT_RATE,
                display_transform=VideoDisplayTransform(),
                binding=ContainerStreamBinding(0, StreamKind.VIDEO, 11),
            ),
        ),
        expected_media_baseline=expected_media_baseline(),
        confirmed_stream_ids=("video-0",),
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    editor.set_main_media_track("track-v1")
    for index, clip_id in enumerate(("clip-v1", "clip-v2")):
        element = VideoElement(
            f"{clip_id}-element",
            "asset-1",
            "video-0",
            TimeRange(Time.zero(), Time.seconds(1)),
            TimeRange(Time.zero(), Time.seconds(1)),
        )
        editor.insert_clip(
            "track-v1",
            Clip(
                id=clip_id,
                name=clip_id,
                timeline_range=TimeRange(
                    Time.seconds(1 + 3 * index), Time.seconds(1)
                ),
                elements=(element,),
                primary_element_id=element.id,
                compositing=ClipCompositing(),
            ),
        )
    context = ProjectDocumentContext(
        _flavor(),
        str(path.resolve()).replace("\\", "/"),
    )
    path.write_bytes(project_to_bytes(project, target_context=context))
    return path


def _open_two_clip_tab(window: object, application: object, path: Path):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    driver = WorkspaceDriver(window, application=application)
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.rendered_card_count() == 2,
        description="both Clip cards to render",
        observe=timeline.rendered_card_count,
    )
    tab = next(
        item for item in window.workspace.observe().tabs if item.is_current
    )
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id,
    )
    return driver, timeline, session


def _project_snapshot(session: object) -> tuple[object, object, object]:
    state = session.observe()
    return state.state, state.editing, state.semantic_snapshot


def test_inspector_categories_follow_the_selected_object(
    qt_application, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_clip_compositing_editor_semantic import _project, _select
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "scoped.movix")
        )
        runtime = window._current_runtime()
        inspector = runtime.program_settings_panel.inspector
        before = _project_snapshot(session)

        # One selected video Clip owns every property family.
        assert driver.inspector_visible_categories() == (
            "program", "video", "keyframes", "effects", "color", "audio",
            "transitions", "captions", "text", "scopes", "record",
        )
        assert inspector.current_page() == "video"
        assert driver.inspector_context_text() == ""

        # Browsing another category never touches the Project.
        driver.open_inspector_page("effects")
        assert inspector.current_page() == "effects"
        assert _project_snapshot(session) == before

        # Clearing the selection drops every object-scoped family.
        timeline.box_select_clips(Time.seconds(6), Time.seconds(7))
        assert timeline.selected_clip_ids() == ()
        assert inspector.current_page() == "program"
        assert driver.inspector_visible_categories() == (
            "program", "transitions", "captions", "text", "scopes", "record",
        )
        assert "No object selected" in driver.inspector_context_text()

        # Re-selecting the same Clip restores the object families.
        timeline.select_clip("clip-v1")
        assert inspector.current_page() == "video"
        assert "effects" in driver.inspector_visible_categories()
        assert preview.composition_projection() is not None
        assert _project_snapshot(session) == before
    finally:
        _dispose_window(window, qt_application)


def test_inspector_reports_multi_selection_without_object_pages(
    qt_application, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open_two_clip_tab(
            window, qt_application, _two_clip_project(
                tmp_path / "multi.movix"
            )
        )
        runtime = window._current_runtime()
        inspector = runtime.program_settings_panel.inspector
        before = _project_snapshot(session)
        timeline.select_clip("clip-v1")
        timeline.toggle_clip_selection("clip-v2")
        assert set(timeline.selected_clip_ids()) == {"clip-v1", "clip-v2"}
        assert inspector.current_page() == "program"
        visible = driver.inspector_visible_categories()
        for key in ("video", "keyframes", "effects", "color", "audio"):
            assert key not in visible
        assert "2 Clips selected" in driver.inspector_context_text()
        assert _project_snapshot(session) == before
    finally:
        _dispose_window(window, qt_application)


def test_inspector_reveals_a_requested_out_of_context_category_once(
    qt_application, tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_clip_compositing_editor_semantic import _project, _select
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, _ = _select(
            window, qt_application, _project(tmp_path / "contextual.movix")
        )
        runtime = window._current_runtime()
        inspector = runtime.program_settings_panel.inspector
        timeline.box_select_clips(Time.seconds(6), Time.seconds(7))
        before = _project_snapshot(session)
        assert "effects" not in driver.inspector_visible_categories()

        # The feature library may still send the user to the Effects editor.
        driver.open_library_section("effects")
        assert inspector.current_page() == "effects"
        assert "effects" in driver.inspector_visible_categories()
        button = inspector.category_button("effects")
        assert button.property("inspectorUnavailable") is True
        # Re-selecting an object clears the temporary entry again.
        timeline.select_clip("clip-v1")
        assert button.property("inspectorUnavailable") is False
        assert _project_snapshot(session)[0] == before[0]
    finally:
        _dispose_window(window, qt_application)


def test_shortcut_reference_matches_the_real_action_bindings(
    qt_application, tmp_path: Path,
) -> None:
    from PySide6.QtWidgets import QApplication

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_clip_compositing_editor_semantic import _project, _select
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        _, driver, _, session, _ = _select(
            window, qt_application, _project(tmp_path / "shortcuts.movix")
        )
        before = _project_snapshot(session)
        rows = window.shortcut_reference_rows()
        names = {row.name for row in rows}
        assert "Split at Playhead" in names
        assert "Undo" in names
        assert "Zoom In" in names
        # Every listed key sequence comes from the real QAction of that name.
        actions = {
            action.text().replace("&", "").replace("…", "").strip(): action
            for action in window._actions.values()
        }
        for row in rows:
            if row.scope:
                continue
            action = actions[row.name]
            assert row.keys == tuple(
                sequence.toString()
                for sequence in action.shortcuts()
                if not sequence.isEmpty()
            ), row.name
        observed: dict[str, object] = {}

        def inspect(dialog) -> None:
            assert dialog is not None
            observed["groups"] = dialog.group_titles()
            observed["split"] = dialog.keys_for("Split at Playhead")
            observed["zoom_in"] = dialog.keys_for("Zoom In")
            observed["redo"] = dialog.keys_for("Redo")
            observed["delete"] = dialog.keys_for("Delete Clips")
            observed["rows"] = dialog.rows

        driver.open_shortcut_reference(inspect)
        assert QApplication.activeModalWidget() is None
        # Aliases come from the same QAction rather than a second table.
        assert observed["split"] == "Ctrl+B"
        assert observed["zoom_in"] == "+  Ctrl++  Ctrl+="
        assert observed["redo"] == "Ctrl+Y  Ctrl+Shift+Z"
        # Timeline-focus keys are owned by the Timeline leaf itself.
        assert observed["delete"] == "Delete  Backspace"
        assert "Timeline focus" in observed["groups"]
        assert {
            row.scope for row in observed["rows"] if row.scope
        } == {"Timeline focus"}
        assert _project_snapshot(session) == before
    finally:
        _dispose_window(window, qt_application)


def test_shortcut_reference_restores_focus_and_stays_closed_on_escape(
    qt_application, tmp_path: Path,
) -> None:
    from PySide6.QtWidgets import QApplication

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_clip_compositing_editor_semantic import _project, _select
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        _, driver, timeline, _, _ = _select(
            window, qt_application, _project(tmp_path / "focus.movix")
        )
        timeline.focus_timeline()
        driver.process_events()
        previous = window.focusWidget()
        assert previous is not None
        observed: dict[str, bool] = {}

        def inspect(dialog) -> None:
            observed["dialog_visible"] = dialog.isVisible()
            observed["title"] = dialog.windowTitle()

        driver.open_shortcut_reference_by_key(inspect)
        assert observed["dialog_visible"] is True
        assert observed["title"] == "Keyboard Shortcuts"
        assert QApplication.activeModalWidget() is None
        driver.wait_for(
            lambda: window.focusWidget() is previous,
            description="focus restored to the previous control",
            observe=lambda: window.focusWidget(),
        )
    finally:
        _dispose_window(window, qt_application)


def test_shortcut_reference_opens_while_a_field_owns_the_keyboard(
    qt_application, tmp_path: Path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_clip_compositing_editor_semantic import _project, _select
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "typing.movix")
        )
        before = session.observe().editing.history.entry_count
        field = preview.compositing_field("movix-preview-transform-scale")
        driver._click_widget(field, description="scale draft")
        QTest.keyClick(field, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(field, "125")
        driver.process_events()
        # Delete/Backspace inside a focused field edits text, never the Clip.
        QTest.keyClick(field, Qt.Key.Key_Backspace)
        driver.process_events()
        assert field.text() == "12"
        assert timeline.selected_clip_ids() == ("clip-v1",)
        assert session.observe().editing.history.entry_count == before
        driver.open_shortcut_reference()
        assert QApplication.activeModalWidget() is None
    finally:
        _dispose_window(window, qt_application)


def test_product_menu_and_timeline_tool_share_one_split_command(
    qt_application, tmp_path: Path,
) -> None:
    """One command, two availability projections, both explained.

    The Product menu and the shortcut are focus-local, so a text field that owns
    the keyboard disables them with the ownership reason. The explicit Timeline
    entry stays usable because activating it moves that ownership into the
    Timeline first — and it still reports the same command label.
    """

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit

    from movix.ui.qt import WorkspaceWindow
    from tests.ui.test_clip_compositing_editor_semantic import (
        _project as _compositing_project,
        _select as _compositing_select,
    )
    from tests.ui.test_qt_workspace_window import _dispose_window

    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, preview = _compositing_select(
            window, qt_application,
            _compositing_project(tmp_path / "menu.movix"),
        )
        preview.set_program_playhead(Time(3, 2))
        timeline.select_clip("clip-v1")
        action = window._actions["split"]
        button = timeline.timeline_tool("timeline-split-button")
        driver.wait_for(
            action.isEnabled,
            description="the Split command to become available",
        )
        assert button.isEnabled()
        # Both surfaces read the same command identity: the entry derives its
        # label and accessibility name from the shared QAction.
        assert button.accessibleName() == action.text().replace("&", "")
        assert button.toolTip() == action.text().replace("&", "")

        preview.set_compositing_field(
            "movix-preview-opacity", "1/2", commit=False
        )
        editor = preview.root.compositing_panel().findChild(
            QLineEdit, "movix-preview-opacity"
        )
        assert editor is not None and editor.hasFocus()
        driver.wait_for(
            lambda: not action.isEnabled(),
            description="the menu entry to report text ownership",
        )
        assert "Finish text editing first." in action.statusTip()
        assert button.isEnabled()
        assert "Finish text editing first." not in button.toolTip()
        # The shortcut shares the strict menu state and stays inert while the
        # field owns the keyboard; no transaction may appear.
        QTest.keyClick(
            window, Qt.Key.Key_B, Qt.KeyboardModifier.ControlModifier
        )
        driver.process_events()
        assert session.observe().editing.history.entry_count == 0
    finally:
        _dispose_window(window, qt_application)
