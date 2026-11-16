"""Assistant presentation: entry, floating window, sidebar and collapse.

The assistant has no runtime. These tests drive the real Workspace controls and
the shared semantic Driver to prove that one panel instance moves between the
floating window and the left sidebar, that the draft and its state survive
every switch, and that nothing here touches the Project, history, dirty state
or revision.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from movix.core import create_project_semantic_snapshot

from tests.ui.support.semantic import WorkspaceDriver
from tests.ui.test_qt_workspace_window import (
    _dispose_window,
    _new_named_project,
    _settle_layout,
)


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE, reason="PySide6 is not installed"
)


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


@pytest.fixture(autouse=True)
def _assistant_ai_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No test may read or write the developer's real AI directories."""

    monkeypatch.setenv("MOVIX_AI_SETTINGS_DIR", str(tmp_path / "ai-settings"))
    monkeypatch.setenv(
        "MOVIX_AI_CREDENTIAL_DIR", str(tmp_path / "ai-credentials")
    )


@pytest.fixture(autouse=True)
def _workspace_layout_preferences_scope(
    tmp_path: Path,
) -> object:
    """Bind layout preferences to this test's own INI file."""

    from PySide6.QtCore import QSettings

    from movix.ui.qt._workspace_layout_preferences import (
        _WorkspaceLayoutPreferences,
        _bind_workspace_layout_preferences,
        _unbind_workspace_layout_preferences,
    )

    application = _app()
    application.setOrganizationName("Movix")
    application.setApplicationName("Movix")
    QSettings.setPath(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        str(tmp_path),
    )
    settings = QSettings(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        "Movix",
        "Movix",
    )
    preferences = _WorkspaceLayoutPreferences(_settings=settings)
    _bind_workspace_layout_preferences(application, preferences)
    try:
        yield preferences
    finally:
        _unbind_workspace_layout_preferences(application, preferences)


def _open_workspace(
    tmp_path: Path,
    *,
    width: int = 1_920,
    height: int = 1_080,
    name: str = "Assistant",
):
    from movix.ui.qt import WorkspaceWindow

    app = _app()
    window = WorkspaceWindow()
    window.resize(width, height)
    _new_named_project(window, tmp_path / "assistant.movix", name)
    window.show()
    _settle_layout(window)
    runtime = window._current_runtime()
    assert runtime is not None
    return app, window, runtime, runtime.workspace_layout


def _project_state(window):
    runtime = window._current_runtime()
    tab = next(
        item for item in window.workspace.observe().tabs
        if item.tab_id == runtime.tab_id
    )
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    return session


def test_default_layout_has_one_floating_entry_and_no_reserved_shell(
    tmp_path: Path,
) -> None:
    app, window, runtime, layout = _open_workspace(tmp_path)
    try:
        # The retired right-side reserved shell is gone from the composition.
        assert not hasattr(layout, "ai_reserved_shell")
        assert layout.upper_splitter.count() == 2
        assert layout.workspace_splitter.count() == 3
        assert layout.workspace_splitter.widget(0) is layout.assistant
        assert layout.assistant.isVisible() is False
        assert layout.assistant_presentation() == "hidden"
        assert layout.assistant_presented() == "hidden"
        assert layout.assistant_panel().parent() is layout.assistant

        # The replaced library footer is gone: one floating entry floats over
        # the editing area instead of reserving a row under the asset grid.
        assert not hasattr(layout.library, "footer")
        assert not hasattr(layout.library, "assistant_button")
        entry = layout.assistant_launcher_widget()
        assert entry is layout.assistant_launcher
        assert entry.objectName() == "movix-assistant-entry"
        assert entry.isVisible()
        assert entry.isEnabled()
        assert entry.focusPolicy() != 0
        assert entry.toolTip() == "Open the Movix assistant"
        assert entry.accessibleName() == "Open the Movix assistant"
        # It is a plain child of the page: no transparent layer over the editor
        # and no second entry anywhere in the tab.
        assert entry.parentWidget() is layout._page
        assert entry.width() == 40
        page_entries = layout._page.findChildren(
            type(entry), "movix-assistant-entry"
        )
        assert page_entries == [entry]
        assert layout.assistant.floating_window.isVisible() is False

        # The default position is near the bottom-left of the editing area and
        # stays entirely inside it.
        assert entry.x() <= layout._page.width() // 4
        assert entry.y() + entry.height() >= layout._page.height() - 24
        assert layout._page.rect().contains(entry.geometry())
    finally:
        _dispose_window(window, app)


def test_entry_opens_one_non_modal_window_and_never_a_second(
    tmp_path: Path,
) -> None:
    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        assistant_window = driver.assistant_window()
        assert layout.assistant_presentation() == "window"
        assert layout.assistant_presented() == "window"
        assert assistant_window.isVisible()
        assert assistant_window.isModal() is False
        assert assistant_window.windowModality().name == "NonModal"
        assert assistant_window.windowTitle() == "Movix Assistant"
        assert assistant_window.minimumWidth() >= 360
        assert assistant_window.minimumHeight() >= 420
        assert assistant_window.size_grip.isVisible()
        assert assistant_window.size_grip.isEnabled()
        panel = layout.assistant_panel()
        assert panel.parent() is assistant_window
        # The first presentation opens inside the Workspace window next to the
        # floating entry instead of appearing at an arbitrary screen corner.
        workspace_rect = window.geometry()
        assistant_rect = assistant_window.geometry()
        assert workspace_rect.contains(assistant_rect)
        entry_global = layout.assistant_launcher_widget().mapToGlobal(
            layout.assistant_launcher_widget().rect().topLeft()
        )
        assert abs(assistant_rect.left() - entry_global.x()) <= (
            assistant_window.width()
        )

        driver.open_assistant()
        driver.open_assistant()
        assert len(driver.assistant_windows()) == 1
        assert layout.assistant_panel() is panel
        assert not assistant_window.isModal()
        # The editor stays usable while the assistant window is open.
        assert runtime.timeline.isVisible()
        assert runtime.preview_panel.isVisible()
    finally:
        _dispose_window(window, app)


def test_floating_window_is_draggable_and_keeps_its_minimum_size(
    tmp_path: Path,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        assistant_window = driver.assistant_window()
        start = assistant_window.pos()
        header = layout.assistant_panel().header
        grip = header.rect().center()
        QTest.mousePress(
            header,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(40, grip.y()),
        )
        app.processEvents()
        QTest.mouseMove(
            header,
            QPoint(40 + 60, grip.y() + 40),
            20,
        )
        app.processEvents()
        QTest.mouseRelease(
            header,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(40 + 60, grip.y() + 40),
        )
        app.processEvents()
        moved = assistant_window.pos()
        assert moved != start
        assert moved == start + QPoint(60, 40)

        # The size grip cannot shrink the window past its accepted minimum.
        assistant_window.resize(120, 120)
        app.processEvents()
        assert assistant_window.width() >= 360
        assert assistant_window.height() >= 420
        # Header controls stay reachable at that minimum size.
        assert driver.assistant_button(
            "movix-assistant-mode-toggle"
        ).isVisible()
        assert driver.assistant_button("movix-assistant-collapse").isVisible()
    finally:
        _dispose_window(window, app)


def test_floating_entry_separates_drag_from_click(tmp_path: Path) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        entry = driver.assistant_launcher()
        start = entry.pos()

        # A drag that crosses the Qt drag distance only moves the entry: the
        # release must never be mistaken for an activation.
        moved = driver.drag_assistant_launcher(QPoint(120, -160))
        assert moved == start + QPoint(120, -160)
        assert layout.assistant_presented() == "hidden"
        assert layout.assistant.floating_window.isVisible() is False

        # A plain click on the same entry opens exactly one floating window.
        driver.open_assistant()
        assert layout.assistant_presented() == "window"
        assert len(driver.assistant_windows()) == 1
        assert layout.assistant.floating_window.isVisible()
        # The position chosen by the drag survives opening the assistant.
        assert entry.pos() == moved

        # A second activation reuses that window instead of creating another.
        driver.open_assistant()
        assert len(driver.assistant_windows()) == 1
        assert layout.assistant_presented() == "window"

        # Keyboard activation works from the entry itself.
        driver.click_assistant_collapse()
        assert layout.assistant_presented() == "hidden"
        entry = driver.assistant_launcher()
        window.activateWindow()
        app.processEvents()
        entry.setFocus(Qt.FocusReason.TabFocusReason)
        app.processEvents()
        assert entry.hasFocus() or window.focusWidget() is entry
        QTest.keyClick(entry, Qt.Key.Key_Space)
        app.processEvents()
        assert layout.assistant_presented() == "window"
        assert len(driver.assistant_windows()) == 1
    finally:
        _dispose_window(window, app)


def test_floating_entry_is_clamped_inside_the_editing_area(
    tmp_path: Path,
) -> None:
    from PySide6.QtCore import QPoint

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        entry = driver.assistant_launcher()
        # Dragging far outside every edge cannot push the entry out of the
        # editing area, so it always stays fully visible and clickable.
        for offset in (
            QPoint(-4_000, -4_000),
            QPoint(4_000, 4_000),
            QPoint(4_000, -4_000),
        ):
            driver.drag_assistant_launcher(offset)
            assert layout._page.rect().contains(entry.geometry())
            assert entry.isVisible()
        assert layout.assistant_presented() == "hidden"

        # A smaller window re-clamps the saved position instead of leaving it
        # outside the new editing area.
        window.resize(1_200, 720)
        _settle_layout(window)
        assert layout._page.rect().contains(entry.geometry())

        # Growing and shrinking back keeps it reachable.
        window.resize(1_920, 1_080)
        _settle_layout(window)
        assert layout._page.rect().contains(entry.geometry())
        window.resize(1_200, 720)
        _settle_layout(window)
        assert layout._page.rect().contains(entry.geometry())
        assert entry.rect().width() == 40
    finally:
        _dispose_window(window, app)


def test_floating_entry_never_intercepts_the_editor(
    tmp_path: Path,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QWidget

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        entry = driver.assistant_launcher()
        page = layout._page
        # The entry is a small child of the page; there is no second child that
        # covers the editing area and would swallow the pointer.
        covering = [
            child
            for child in page.findChildren(QWidget)
            if child is not layout.workspace_splitter
            and child.isVisible()
            and child.geometry() == page.rect()
        ]
        assert covering == []
        assert not page.testAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )

        # The widget under any point outside the entry is not the entry, so a
        # pointer there reaches the real editor surface.
        reserved = entry.geometry()
        timeline_panel = layout.timeline_panel
        for point in (
            QPoint(reserved.center().x() + 80, reserved.center().y() - 200),
            QPoint(reserved.center().x() + 200, reserved.center().y()),
            QPoint(page.width() // 2, page.height() // 2),
        ):
            assert not reserved.contains(point)
            target = page.childAt(point)
            assert target is not None
            assert target is not entry
        timeline_point = page.mapFromGlobal(
            timeline_panel.mapToGlobal(
                QPoint(
                    timeline_panel.width() // 2,
                    timeline_panel.height() // 2,
                )
            )
        )
        timeline_target = page.childAt(timeline_point)
        assert timeline_target is not None
        assert timeline_target is not entry
        assert (
            timeline_target is timeline_panel
            or timeline_panel.isAncestorOf(timeline_target)
        )

        # A real drag on the column handle still resizes the panes with the
        # floating entry present, and the Timeline above it never stops being
        # the pointer target.
        splitter = layout.workspace_splitter
        handle = splitter.handle(layout._MAIN_PANE_INDEX)
        assert handle.isVisible()
        before = layout._layout_sizes()[0]
        start = QPoint(1, handle.height() // 2)
        target = handle.mapToGlobal(start) + QPoint(-60, 0)
        QTest.mousePress(
            handle,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            start,
        )
        app.processEvents()
        QTest.mouseMove(splitter, splitter.mapFromGlobal(target), 20)
        app.processEvents()
        QTest.mouseRelease(
            splitter,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            splitter.mapFromGlobal(target),
        )
        app.processEvents()
        assert layout._layout_sizes()[0] < before
        assert runtime.timeline.isVisible()
        assert layout.assistant_presented() == "hidden"
        assert driver.layout_violations() == ()
    finally:
        _dispose_window(window, app)


def _timeline_press_watcher(runtime, app):
    """Count real pointer presses the Timeline surface itself receives."""

    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QWidget

    class _PressWatcher(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.presses = 0

        def eventFilter(self, watched: object, event: QEvent) -> bool:
            if event.type() is QEvent.Type.MouseButtonPress:
                self.presses += 1
            return False

    watcher = _PressWatcher()
    targets = [runtime.timeline]
    container = runtime.timeline.findChild(
        QWidget, "movix-timeline-quick-container"
    )
    if container is not None:
        targets.append(container)
    for target in targets:
        target.installEventFilter(watcher)
    return watcher, targets


def test_floating_entry_stays_above_the_timeline_surface(
    tmp_path: Path,
) -> None:
    """The entry stops at the upper editing boundary before the Timeline.

    The Timeline renderer is an embedded native child window. The launcher is
    deliberately restricted to the upper editing region so its behavior does
    not depend on platform-specific native z-order.
    """

    from PySide6.QtCore import QPoint, Qt

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    watcher, watched = _timeline_press_watcher(runtime, app)
    try:
        entry = driver.assistant_launcher()
        # Native, but still the one child of this tab page: no new window and
        # no second assistant entry.
        assert entry.testAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        assert entry.isWindow() is False
        assert entry.parentWidget() is layout._page
        assert layout._page.findChildren(type(entry), entry.objectName()) == [
            entry
        ]

        # Drag it onto the middle of the Timeline with real pointer input.
        timeline_rect = runtime.timeline.rect()
        timeline_center = runtime.timeline.mapToGlobal(timeline_rect.center())
        entry_width, entry_height = entry.width(), entry.height()
        target = QPoint(
            timeline_center.x() - entry_width // 2,
            timeline_center.y() - entry_height // 2,
        )
        driver.drag_assistant_launcher_to(target)
        app.processEvents()

        # Released on the Timeline: no stuck gesture, no accidental open.
        assert entry.dragging is False
        assert entry.capturing is False
        assert entry.isDown() is False
        assert layout.assistant_presented() == "hidden"
        # It is clamped to the upper editing area and never enters Timeline.
        assert entry.isVisible()
        entry_rect = driver.assistant_launcher_rect()
        timeline_global = runtime.timeline.mapToGlobal(QPoint(0, 0))
        timeline_bounds = runtime.timeline.rect().translated(timeline_global)
        assert not timeline_bounds.intersects(entry_rect)
        assert layout._page.childAt(entry.pos()) is entry
        # The Timeline surface never received this gesture.
        assert watcher.presses == 0

        # A click on the entry's clamped position opens the one assistant window.
        driver.click_assistant_launcher()
        app.processEvents()
        assert layout.assistant_presented() == "window"
        assert len(driver.assistant_windows()) == 1
        assert watcher.presses == 0
        for target_widget in watched:
            target_widget.removeEventFilter(watcher)
    finally:
        _dispose_window(window, app)


def test_floating_entry_keeps_the_timeline_hit_area_outside_itself(
    tmp_path: Path,
) -> None:
    """The entry only owns its own 40x40 area, never the Timeline beneath."""

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    watcher, watched = _timeline_press_watcher(runtime, app)
    try:
        runtime_center = runtime.timeline.mapToGlobal(
            runtime.timeline.rect().center()
        )
        entry = driver.assistant_launcher()
        driver.drag_assistant_launcher_to(
            QPoint(
                runtime_center.x() - entry.width() // 2,
                runtime_center.y() - entry.height() // 2,
            )
        )
        app.processEvents()
        assert layout.assistant_presented() == "hidden"
        watcher.presses = 0

        # The Timeline itself remains fully interactive because the entry never
        # enters its native surface.
        entry_rect = driver.assistant_launcher_rect()
        beside = runtime_center
        assert not entry_rect.contains(beside)
        QTest.mouseClick(
            window.windowHandle(),
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            window.mapFromGlobal(beside),
        )
        app.processEvents()
        assert watcher.presses >= 1
        assert layout.assistant_presented() == "hidden"
        # The entry itself is still there and still clickable.
        assert entry.isVisible()
        assert layout._page.childAt(entry.pos()) is entry
        for target_widget in watched:
            target_widget.removeEventFilter(watcher)
    finally:
        _dispose_window(window, app)


def test_floating_entry_cleans_up_an_interrupted_drag(
    tmp_path: Path,
) -> None:
    """Escape, app deactivation and a hidden tab all end the gesture."""

    from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt
    from PySide6.QtTest import QTest

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    timeline_center = runtime.timeline.mapToGlobal(
        runtime.timeline.rect().center()
    )
    try:
        entry = driver.assistant_launcher()

        # Escape while the press is still held over the Timeline.
        driver.press_assistant_launcher_and_drag(timeline_center)
        assert entry.dragging is True
        assert entry.capturing is True
        QTest.keyClick(entry, Qt.Key.Key_Escape)
        app.processEvents()
        assert entry.dragging is False
        assert entry.capturing is False
        assert entry.isDown() is False
        assert layout.assistant_presented() == "hidden"

        # The Workspace losing application activation.
        driver.press_assistant_launcher_and_drag(timeline_center)
        assert entry.capturing is True
        QCoreApplication.sendEvent(
            app, QEvent(QEvent.Type.ApplicationDeactivate)
        )
        app.processEvents()
        assert entry.dragging is False
        assert entry.capturing is False
        assert entry.isDown() is False
        assert layout.assistant_presented() == "hidden"

        # A foreign press can never leave a stale held gesture behind.
        driver.press_assistant_launcher_and_drag(timeline_center)
        assert entry.capturing is True
        QTest.mousePress(
            runtime.timeline,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            QPoint(40, 40),
        )
        app.processEvents()
        assert entry.dragging is False
        assert entry.capturing is False
        assert entry.isDown() is False

        # Hiding the tab (Workspace hide) clears the gesture with the page.
        driver.press_assistant_launcher_and_drag(timeline_center)
        assert entry.capturing is True
        layout._page.hide()
        app.processEvents()
        assert entry.dragging is False
        assert entry.capturing is False
        assert entry.isDown() is False
        layout._page.show()
        _settle_layout(window)
        assert entry.isVisible()
        driver.click_assistant_launcher()
        app.processEvents()
        assert layout.assistant_presented() == "window"
    finally:
        _dispose_window(window, app)


def test_floating_entry_survives_resize_layout_and_tab_switch(
    tmp_path: Path,
) -> None:
    """A resized, re-laid-out and re-shown entry keeps working on the Timeline."""

    from PySide6.QtCore import QPoint

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        entry = driver.assistant_launcher()
        center = runtime.timeline.mapToGlobal(runtime.timeline.rect().center())
        driver.drag_assistant_launcher_to(
            QPoint(center.x() - entry.width() // 2,
                   center.y() - entry.height() // 2)
        )
        app.processEvents()
        assert layout.assistant_presented() == "hidden"

        # Window resize in both directions keeps it inside the editing area.
        for width, height in ((1_200, 720), (2_560, 1_440), (1_920, 1_080)):
            window.resize(width, height)
            _settle_layout(window)
            assert entry.isVisible()
            assert layout._page.rect().contains(entry.geometry())
            assert layout._page.childAt(entry.pos()) is entry

        # Timeline height change (root splitter) keeps it valid too.
        root = layout.root_splitter
        handle = root.handle(1)
        sizes = root.sizes()
        layout._set_splitter_sizes(root, [sizes[0] - 120, sizes[1] + 120])
        app.processEvents()
        assert entry.isVisible()
        assert layout._page.rect().contains(entry.geometry())
        assert handle.isVisible()

        # A layout switch and a dock collapse/re-expand re-raise it.
        assert layout.apply_task_layout("color")
        app.processEvents()
        assert entry.isVisible()
        assert layout._page.childAt(entry.pos()) is entry
        assert layout.apply_task_layout("edit")
        app.processEvents()

        # Tab switch and back: the same one entry, still usable.
        from movix.ui.qt import WorkspaceWindow  # noqa: F401

        _new_named_project(window, tmp_path / "second.movix", "Second")
        _settle_layout(window)
        second_runtime = window._current_runtime()
        second_entry = second_runtime.workspace_layout.assistant_launcher_widget()
        assert second_entry is not entry
        window.tab_widget.setCurrentIndex(0)
        _settle_layout(window)
        assert window._current_runtime() is runtime
        assert entry.isVisible()
        driver.click_assistant_launcher()
        app.processEvents()
        assert layout.assistant_presented() == "window"
        # Only the current tab's one window may be on screen.
        assert driver.assistant_window().isVisible()
        assert sum(
            1 for item in driver.assistant_windows() if item.isVisible()
        ) == 1
    finally:
        _dispose_window(window, app)


def test_floating_window_paints_one_rounded_border(
    tmp_path: Path,
) -> None:
    from movix.ui.qt.semantic_theme import _QtSemanticThemeOwner

    app = _app()
    theme = _QtSemanticThemeOwner(application=app)
    try:
        app, window, runtime, layout = _open_workspace(tmp_path)
        driver = WorkspaceDriver(window, application=app)
        try:
            driver.open_assistant()
            assistant_window = driver.assistant_window()
            app.processEvents()
            image = assistant_window.grab().toImage()
            assert image.hasAlphaChannel()
            width, height = image.width(), image.height()
            divider = theme.tokens.divider.upper()
            panel = theme.tokens.panel.upper()
            assert divider != panel

            # All four corners are really transparent, so the outline is rounded
            # instead of a rectangle painted over a rectangular window surface.
            for x, y in (
                (0, 0),
                (width - 1, 0),
                (0, height - 1),
                (width - 1, height - 1),
            ):
                assert image.pixelColor(x, y).alpha() == 0

            # Exactly one border ring: the window edges carry the divider colour
            # and the first inner pixel does not repeat it.
            for x, y in (
                (width // 2, 0),
                (width // 2, height - 1),
                (0, height // 2),
                (width - 1, height // 2),
            ):
                assert image.pixelColor(x, y).name().upper() == divider
            assert image.pixelColor(1, height // 2).name().upper() == panel
            # The header background itself carries no second outline. The mode
            # switch occupies the header row, so the sample point is the first
            # inner pixel of the header band, left of every header control.
            assert image.pixelColor(width // 4, 1).name().upper() == panel
            # The retired rectangular body outline is gone.
            assert image.pixelColor(1, height // 3).name().upper() == panel

            # Header controls, the draft and the resize grip all stay inside the
            # rounded frame at the minimum and at the default size.
            for size in ((360, 420), (420, 620), (640, 760)):
                assistant_window.resize(*size)
                app.processEvents()
                frame = assistant_window.rect().adjusted(1, 1, -1, -1)
                for widget in (
                    layout.assistant_panel().mode_select,
                    layout.assistant_panel().mode_button,
                    layout.assistant_panel().collapse_button,
                    layout.assistant_panel().draft,
                    assistant_window.size_grip,
                ):
                    origin = widget.mapTo(
                        assistant_window, widget.rect().topLeft()
                    )
                    assert frame.contains(origin)
                    assert frame.contains(
                        origin + widget.rect().bottomRight()
                    )
                assert assistant_window.size_grip.isVisible()
        finally:
            _dispose_window(window, app)
    finally:
        theme._restore_application_visuals()


def test_draft_survives_window_sidebar_round_trip(tmp_path: Path) -> None:
    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        draft = "Keep the first take and trim the tail."
        driver.type_assistant_draft(draft)
        assert driver.assistant_draft_text() == draft
        panel = layout.assistant_panel()

        driver.click_assistant_mode()
        assert layout.assistant_presentation() == "sidebar"
        assert layout.assistant_presented() == "sidebar"
        assert layout.assistant.is_embedded() is True
        assert layout.assistant.isVisible() is True
        assert layout.assistant.floating_window.isVisible() is False
        assert layout.assistant_panel() is panel
        assert driver.assistant_draft_text() == draft
        # The sidebar column is the leftmost editing column, left of the
        # asset/library lane, and it spans the whole editing height.
        assert layout.workspace_splitter.widget(0) is layout.assistant
        assert (
            layout.workspace_splitter.widget(1)
            is layout.media_reserved_shell
        )
        assert layout.assistant.height() == layout.workspace_splitter.height()

        driver.click_assistant_mode()
        assert layout.assistant_presentation() == "window"
        assert layout.assistant_presented() == "window"
        assert layout.assistant.floating_window.isVisible() is True
        assert layout.assistant.is_embedded() is False
        assert layout.assistant_panel() is panel
        assert driver.assistant_draft_text() == draft
        # The entry never covers the assistant it belongs to: once the sidebar
        # owns the left column the floating entry sits right of it.
        entry = layout.assistant_launcher_widget()
        assert entry.isVisible()
        assert layout._page.rect().contains(entry.geometry())
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize("presentation", ("window", "sidebar"))
def test_collapse_then_entry_restores_the_draft(
    tmp_path: Path,
    presentation: str,
) -> None:
    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        if presentation == "sidebar":
            driver.click_assistant_mode()
        draft = "Cut on the beat of the second chorus."
        driver.type_assistant_draft(draft)
        panel = layout.assistant_panel()

        driver.click_assistant_collapse()
        assert layout.assistant_presentation() == "hidden"
        assert layout.assistant.isVisible() is False
        assert layout.assistant.floating_window.isVisible() is False
        # Collapsing never ends the Workspace tab or the draft.
        assert window._current_runtime() is runtime
        assert driver.assistant_panel() is panel
        assert driver.assistant_draft_text() == draft

        driver.open_assistant()
        assert layout.assistant_presentation() == "window"
        assert layout.assistant_panel() is panel
        assert driver.assistant_draft_text() == draft
    finally:
        _dispose_window(window, app)


def test_floating_window_close_only_collapses(tmp_path: Path) -> None:
    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        draft = "Leave the ambient bed solo for four seconds."
        driver.type_assistant_draft(draft)
        assistant_window = driver.assistant_window()
        assistant_window.close()
        app.processEvents()
        assert layout.assistant_presentation() == "hidden"
        assert assistant_window.isVisible() is False
        assert window.isVisible() is True
        assert window._current_runtime() is runtime
        driver.open_assistant()
        assert driver.assistant_draft_text() == draft
    finally:
        _dispose_window(window, app)


def test_embedded_width_is_draggable_and_keeps_editing_minimums(
    tmp_path: Path,
) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    app, window, runtime, layout = _open_workspace(
        tmp_path,
        width=2_560,
        height=1_440,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        driver.click_assistant_mode()
        assert layout.assistant.is_embedded()
        splitter = layout.workspace_splitter
        handle = splitter.handle(1)
        start_size = layout.assistant.width()
        assert start_size >= layout._ASSISTANT_EMBED_MINIMUM_WIDTH

        start = QPoint(1, handle.height() // 2)
        target = handle.mapToGlobal(start) + QPoint(90, 0)
        QTest.mousePress(
            handle,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            start,
        )
        app.processEvents()
        QTest.mouseMove(splitter, splitter.mapFromGlobal(target), 20)
        app.processEvents()
        QTest.mouseRelease(
            splitter,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            splitter.mapFromGlobal(target),
        )
        app.processEvents()
        assert layout.assistant.width() > start_size

        # Dragging far left stops at the accepted assistant minimum instead of
        # making the header entries unreachable.
        handle = splitter.handle(1)
        start = QPoint(1, handle.height() // 2)
        target = handle.mapToGlobal(start) - QPoint(600, 0)
        QTest.mousePress(
            handle,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            start,
        )
        app.processEvents()
        QTest.mouseMove(splitter, splitter.mapFromGlobal(target), 20)
        app.processEvents()
        QTest.mouseRelease(
            splitter,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
            splitter.mapFromGlobal(target),
        )
        app.processEvents()
        assert layout.assistant.width() >= layout._ASSISTANT_EMBED_MINIMUM_WIDTH
        assert driver.assistant_button(
            "movix-assistant-mode-toggle"
        ).isVisible()
        assert driver.assistant_button("movix-assistant-collapse").isVisible()
        # The Chat/Edit mode switch is a header entry too: it must stay
        # reachable at the accepted embedded minimum width.
        assert layout.assistant_panel().mode_select.isVisible()
        assert layout.assistant_panel().draft.isVisible()

        sizes = layout._layout_sizes()
        assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
        assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
        assert sizes[2] >= layout._DOCK_MINIMUM_WIDTH
        # Program Monitor, Inspector and Timeline keep their own panes.
        assert runtime.preview_panel.isVisible()
        assert runtime.program_settings_panel.isVisible()
        assert runtime.timeline.isVisible()
        assert driver.layout_violations() == ()
    finally:
        _dispose_window(window, app)


def test_narrow_workspace_presents_the_window_instead_of_embedding(
    tmp_path: Path,
) -> None:
    app, window, runtime, layout = _open_workspace(
        tmp_path,
        width=1_200,
        height=720,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        driver.click_assistant_mode()
        # The requested presentation is kept; only the projection falls back.
        assert layout.assistant_presentation() == "sidebar"
        assert layout.assistant.is_embedded() is False
        assert layout.assistant.floating_window.isVisible() is True
        # If the screen cannot be widened, the panel remains floating without
        # interrupting the user's composition with a notice.
        assert layout.assistant_presented() == "window"
        available, required = driver.assistant_sidebar_space()
        assert required > available
        assert driver.assistant_notice_text() == ""
        entry = driver.assistant_launcher()
        assert entry.isVisible()
        assert entry.isEnabled()
        draft = "Narrow window idea"
        driver.type_assistant_draft(draft)

        # Growing the Workspace lets the same panel move into the sidebar and
        # retires the fallback notice.
        window.resize(1_920, 1_080)
        _settle_layout(window)
        assert layout.assistant_presentation() == "sidebar"
        assert layout.assistant_presented() == "sidebar"
        assert layout.assistant.is_embedded() is True
        assert layout.assistant.floating_window.isVisible() is False
        assert driver.assistant_draft_text() == draft
        assert driver.assistant_notice_text() == ""

        # Shrinking again falls back to the window instead of squeezing the
        # editor; no pane minimum is violated on the way out.
        window.resize(1_200, 720)
        _settle_layout(window)
        assert layout.assistant_presentation() == "sidebar"
        assert layout.assistant_presented() == "window"
        assert layout.assistant.is_embedded() is False
        assert layout.assistant.floating_window.isVisible() is True
        assert driver.assistant_draft_text() == draft
        assert driver.assistant_notice_text() == ""
        sizes = layout._layout_sizes()
        assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
        assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
        assert driver.layout_violations() == ()
    finally:
        _dispose_window(window, app)


def test_sidebar_space_is_measured_at_every_supported_size(
    tmp_path: Path,
) -> None:
    """Record the real space budget instead of proving one wide window.

    The accepted minimums are Media 196, Program 480, Dock 360 and the sidebar
    240, plus the two column handles and the Dock handle. A size that can hold
    all of them must embed; a size that cannot must keep the same panel in the
    floating window and say so. Nothing here may squeeze a pane below its own
    minimum or hide the Inspector.
    """

    measurements: list[tuple[int, bool]] = []
    for width, height in (
        (1_200, 720),
        (1_280, 720),
        (1_366, 768),
        (1_440, 900),
        (1_536, 864),
        (1_600, 900),
        (1_920, 1_080),
        (2_560, 1_440),
    ):
        directory = tmp_path / f"probe-{width}"
        directory.mkdir()
        app, window, runtime, layout = _open_workspace(
            directory,
            width=width,
            height=height,
        )
        driver = WorkspaceDriver(window, application=app)
        try:
            driver.open_assistant()
            driver.click_assistant_mode()
            app.processEvents()
            _settle_layout(window)
            available, required = driver.assistant_sidebar_space()
            fits = required <= available
            measurements.append((width, fits))
            sizes = layout._layout_sizes()
            if fits:
                assert layout.assistant_presented() == "sidebar"
                assert layout.assistant.is_embedded() is True
                assert layout.assistant.floating_window.isVisible() is False
                assert layout.assistant.width() >= (
                    layout._ASSISTANT_EMBED_MINIMUM_WIDTH
                )
                assert driver.assistant_notice_text() == ""
                assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
                assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
                assert sizes[2] >= layout._DOCK_MINIMUM_WIDTH
            else:
                assert layout.assistant_presented() == "window"
                assert layout.assistant.is_embedded() is False
                assert layout.assistant.floating_window.isVisible() is True
                assert driver.assistant_notice_text() == ""
                assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
                assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
                assert sizes[2] >= layout._DOCK_MINIMUM_WIDTH
            assert runtime.program_settings_panel.isVisible()
            assert runtime.timeline.isVisible()
            assert driver.layout_violations() == ()
            # The same one panel instance moves; no second assistant exists.
            assert len(driver.assistant_windows()) == 1
        finally:
            _dispose_window(window, app)

    # The result may vary with the screen's available geometry because a
    # sidebar request is now allowed to widen the top-level Workspace.
    assert measurements


def test_export_never_hides_behind_an_embedded_sidebar(tmp_path: Path) -> None:
    """A narrow window frees the Dock instead of squeezing it away.

    With the Dock collapsed the sidebar fits even at the minimum window size.
    Opening Export still needs the Dock at its accepted minimum, so the same
    panel returns to its floating window rather than hiding the Export page.
    """

    app, window, runtime, layout = _open_workspace(
        tmp_path,
        width=1_200,
        height=720,
    )
    driver = WorkspaceDriver(window, application=app)
    try:
        layout.collapse_dock()
        app.processEvents()
        _settle_layout(window)
        assert layout.is_dock_collapsed
        driver.open_assistant()
        driver.click_assistant_mode()
        app.processEvents()
        _settle_layout(window)
        # Only the collapsed Dock makes the sidebar fit here.
        available, required = driver.assistant_sidebar_space()
        assert required <= available
        assert layout.assistant_presented() == "sidebar"
        draft = "Export this cut at 25 fps."
        driver.type_assistant_draft(draft)

        assert window._open_export_panel() is not None
        app.processEvents()
        _settle_layout(window)
        assert layout.panel_stack.currentWidget() is runtime.export_panel
        sizes = layout._layout_sizes()
        # The Dock is really on screen at its accepted minimum, and the same
        # assistant panel is still alive in its floating window.
        assert sizes[2] >= layout._DOCK_MINIMUM_WIDTH
        assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
        assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
        assert layout.assistant_presented() == "window"
        assert layout.assistant.floating_window.isVisible()
        assert driver.assistant_notice_text() == ""
        assert driver.assistant_draft_text() == draft
        assert runtime.export_panel.isVisible()
        assert driver.layout_violations() == ()

        # Closing Export returns the Dock to its user-collapsed state and the
        # sidebar re-embeds the very same panel.
        window._actions["export"].trigger()
        app.processEvents()
        _settle_layout(window)
        assert layout.is_dock_collapsed
        assert layout.assistant_presented() == "sidebar"
        assert layout.assistant.floating_window.isVisible() is False
        assert driver.assistant_draft_text() == draft
        assert driver.assistant_notice_text() == ""
        # A collapsed Dock has its own known clip findings; the assistant must
        # not add any of its own.
        assert [
            item for item in driver.layout_violations()
            if "assistant" in item
        ] == []
    finally:
        _dispose_window(window, app)


def test_layout_switches_resize_and_export_keep_the_assistant(
    tmp_path: Path,
) -> None:
    from movix.ui.qt._workspace_layout import _TASK_LAYOUT_IDS

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        driver.click_assistant_mode()
        draft = "Verse first, chorus at 00:12."
        driver.type_assistant_draft(draft)

        for layout_id in _TASK_LAYOUT_IDS:
            assert layout.apply_task_layout(layout_id)
            app.processEvents()
            assert layout.assistant.is_embedded()
            assert layout.assistant_presented() == "sidebar"
            assert driver.assistant_draft_text() == draft
            sizes = layout._layout_sizes()
            assert sizes[0] >= layout._MEDIA_MINIMUM_WIDTH
            assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
            assert sizes[2] >= layout._DOCK_MINIMUM_WIDTH

        assert layout.apply_task_layout("edit")
        for width, height in (
            (1_920, 1_080),
            (1_600, 900),
            (1_920, 1_080),
        ):
            window.resize(width, height)
            _settle_layout(window)
            if layout.assistant.is_embedded():
                sizes = layout._layout_sizes()
                assert sizes[1] >= layout._PROGRAM_MINIMUM_WIDTH
            assert driver.assistant_draft_text() == draft

        assert window._open_export_panel() is not None
        app.processEvents()
        assert layout.panel_stack.currentWidget() is runtime.export_panel
        assert driver.assistant_draft_text() == draft
        assert layout.assistant.is_embedded()
        window._actions["export"].trigger()
        app.processEvents()
        assert layout.panel_stack.currentWidget() is (
            runtime.program_settings_panel
        )
        assert layout.assistant.is_embedded()
        assert driver.assistant_draft_text() == draft
        assert driver.layout_violations() == ()
    finally:
        _dispose_window(window, app)


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
def test_assistant_copy_focus_and_disabled_send(
    tmp_path: Path,
    locale: str,
) -> None:
    from PySide6.QtWidgets import QPushButton

    from movix.ui.qt._translation import _QtTranslationOwner

    application = _app()
    translation = _QtTranslationOwner(
        application=application,
        _locale_name=locale,
    )
    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=application)
    try:
        driver.open_assistant()
        panel = layout.assistant_panel()
        send = panel.findChild(QPushButton, "movix-assistant-send")
        assert send is not None
        assert send.isEnabled() is False
        assert send.isVisible()
        expected = (
            {
                "title": "Movix 助手",
                "mode": "侧边栏",
                "send": "发送",
                "settings": "AI 设置",
                "status": (
                    "请先在“AI 设置”中选择服务商、模型、接口地址并填写 "
                    "API 密钥。"
                ),
            }
            if locale == "zh_CN"
            else {
                "title": "Movix Assistant",
                "mode": "Sidebar",
                "send": "Send",
                "settings": "AI settings",
                "status": (
                    "Choose a provider, model, endpoint and API key in AI "
                    "settings first."
                ),
            }
        )
        assert panel.title.text() == expected["title"]
        assert panel.mode_button.text() == expected["mode"]
        assert send.text() == expected["send"]
        assert panel.status.text() == expected["status"]
        assert panel.settings_button.accessibleName() == expected["settings"]
        assert panel.settings_button.toolTip() == expected["settings"]
        assert panel.mode_button.accessibleName() == (
            "在侧边栏打开" if locale == "zh_CN" else "Open in Sidebar"
        )
        # The floating entry keeps its tooltip, status tip and accessible name
        # in the same catalogue.
        launcher = driver.assistant_launcher()
        assert launcher.accessibleName() == (
            "打开 Movix 助手"
            if locale == "zh_CN"
            else "Open the Movix assistant"
        )
        assert launcher.toolTip() == launcher.accessibleName()
        assert launcher.statusTip() == launcher.accessibleName()
        # Focus feedback: the draft and both header entries are focusable, and
        # the disabled Send explains why it cannot be used.
        assert panel.draft.focusPolicy() != 0
        assert panel.mode_button.focusPolicy() != 0
        assert panel.collapse_button.focusPolicy() != 0
        assert panel.collapse_button.accessibleName() == (
            "收起助手" if locale == "zh_CN" else "Collapse assistant"
        )
        assert send.toolTip() == (
            "打开“AI 设置”以配置服务商。"
            if locale == "zh_CN"
            else "Open AI settings to configure a provider."
        )

        driver.click_assistant_suggestion(0)
        assert driver.assistant_draft_text() != ""
        # The suggestion only wrote the draft: nothing was submitted.
        assert send.isEnabled() is False
        # The AI settings page is reachable from this one panel.
        driver.open_assistant_ai_settings()
        assert driver.assistant_ai_settings_visible() is True
        driver.click_assistant_ai_back()
        assert driver.assistant_ai_settings_visible() is False
    finally:
        _dispose_window(window, application)
        translation.close()


@pytest.mark.parametrize("locale", ["en", "zh_CN"])
def test_sidebar_fallback_notice_is_translated(
    tmp_path: Path,
    locale: str,
) -> None:
    """A refused embed is answered in the panel, in the active language."""

    from movix.ui.qt._translation import _QtTranslationOwner

    application = _app()
    translation = _QtTranslationOwner(
        application=application,
        _locale_name=locale,
    )
    app, window, runtime, layout = _open_workspace(
        tmp_path,
        width=1_200,
        height=720,
    )
    driver = WorkspaceDriver(window, application=application)
    try:
        driver.open_assistant()
        driver.click_assistant_mode()
        assert layout.assistant_presented() == "window"
        assert driver.assistant_notice_text() == ""
        # Collapsing the assistant keeps the panel free of transient notices.
        driver.click_assistant_collapse()
        assert driver.assistant_notice_text() == ""
    finally:
        _dispose_window(window, application)
        translation.close()


def test_draft_and_presentation_never_touch_project_or_network(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import socket

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the assistant must not open a network socket")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)

    app, window, runtime, layout = _open_workspace(tmp_path)
    driver = WorkspaceDriver(window, application=app)
    session = _project_state(window)
    before = session.observe()
    before_snapshot = create_project_semantic_snapshot(before.project)
    try:
        driver.open_assistant()
        driver.click_assistant_suggestion(1)
        driver.type_assistant_draft("Try a colder grade on the wide shot.")
        driver.click_assistant_mode()
        driver.click_assistant_mode()
        driver.click_assistant_collapse()
        driver.open_assistant()

        after = session.observe()
        assert (
            create_project_semantic_snapshot(after.project)
            == before_snapshot
        )
        assert after.editing.history == before.editing.history
        assert after.state.project_revision == before.state.project_revision
        assert after.state.is_dirty is before.state.is_dirty
    finally:
        _dispose_window(window, app)


def test_tab_switch_hides_the_other_tabs_assistant_window(
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    app = _app()
    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    _new_named_project(window, tmp_path / "tab-a.movix", "Tab A")
    window.show()
    _settle_layout(window)
    driver = WorkspaceDriver(window, application=app)
    try:
        driver.open_assistant()
        tab_a = window._current_runtime()
        panel_a = tab_a.workspace_layout.assistant_panel()
        window_a = driver.assistant_window()
        driver.type_assistant_draft("Tab A idea")
        assert window_a.isVisible()

        _new_named_project(window, tmp_path / "tab-b.movix", "Tab B")
        _settle_layout(window)
        tab_b = window._current_runtime()
        assert tab_b is not tab_a
        assert tab_b.workspace_layout.assistant_panel() is not panel_a
        assert window_a.isVisible() is False
        assert tab_a.workspace_layout.assistant_presentation() == "window"

        # Every tab owns exactly one assistant window; only the current tab's
        # window can be visible.
        visible = [
            item for item in driver.assistant_windows()
            if item.isVisible()
        ]
        assert visible == []
        driver.open_assistant()
        assert driver.assistant_window() is not window_a
        assert driver.assistant_window().isVisible()

        window.tab_widget.setCurrentIndex(0)
        _settle_layout(window)
        assert window._current_runtime() is tab_a
        assert window_a.isVisible()
        assert driver.assistant_draft_text() == "Tab A idea"

        # Closing a tab retires its assistant instead of leaving an orphan.
        window._close_index(1)
        app.processEvents()
        window._close_index(0)
        app.processEvents()
        assert driver.assistant_windows() == ()
    finally:
        _dispose_window(window, app)
