from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any

import pytest

import movix.app as app
from movix.app import CommandId, CommandReasonCode, CommandState, CommandStateSnapshot


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


_PRODUCT_COMMAND_IDS = (
    CommandId.DOCUMENT_NEW,
    CommandId.DOCUMENT_OPEN,
    CommandId.DOCUMENT_CLOSE,
    CommandId.DOCUMENT_SAVE,
    CommandId.DOCUMENT_SAVE_AS,
    CommandId.APPLICATION_EXIT,
    CommandId.EDIT_UNDO,
    CommandId.EDIT_REDO,
    CommandId.EDIT_SPLIT,
    CommandId.EDIT_DELETE,
    CommandId.VIEW_MEDIA_PANEL,
    CommandId.VIEW_THEME_LIGHT,
    CommandId.VIEW_THEME_DARK,
    CommandId.PLAYBACK_TOGGLE,
    CommandId.PLAYBACK_BEGIN,
    CommandId.PLAYBACK_RETRY,
    CommandId.EXPORT_OPEN_PANEL,
    CommandId.EXPORT_START,
    CommandId.EXPORT_CANCEL,
    CommandId.EXPORT_RETRY,
    CommandId.EXPORT_OPEN_OUTPUT,
    CommandId.HELP_ABOUT,
)
_HIDDEN_COMMAND_IDS = frozenset(
    {
        CommandId.DOCUMENT_OPEN_RECENT,
        CommandId.VIEW_TIMELINE_ZOOM_IN,
        CommandId.VIEW_TIMELINE_ZOOM_OUT,
        CommandId.VIEW_TIMELINE_ZOOM_RESET,
        CommandId.PLAYBACK_PREVIOUS_FRAME,
        CommandId.PLAYBACK_NEXT_FRAME,
    }
)
_CHECKABLE_COMMAND_IDS = frozenset(
    {
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.EXPORT_OPEN_PANEL,
    }
)
_SURFACE_COMMAND_IDS = frozenset(
    {
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_OPEN,
        CommandId.DOCUMENT_CLOSE,
        CommandId.DOCUMENT_SAVE,
        CommandId.DOCUMENT_SAVE_AS,
        CommandId.APPLICATION_EXIT,
        CommandId.EDIT_UNDO,
        CommandId.EDIT_REDO,
        CommandId.EDIT_SPLIT,
        CommandId.EDIT_DELETE,
        CommandId.VIEW_MEDIA_PANEL,
        CommandId.VIEW_THEME_LIGHT,
        CommandId.VIEW_THEME_DARK,
        CommandId.PLAYBACK_TOGGLE,
        CommandId.PLAYBACK_BEGIN,
        CommandId.EXPORT_OPEN_PANEL,
        CommandId.HELP_ABOUT,
    }
)
_LOCAL_ONLY_COMMAND_IDS = frozenset(
    {
        CommandId.PLAYBACK_RETRY,
        CommandId.EXPORT_START,
        CommandId.EXPORT_CANCEL,
        CommandId.EXPORT_RETRY,
        CommandId.EXPORT_OPEN_OUTPUT,
    }
)


@pytest.fixture(scope="module")
def qt_app() -> Any:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])
    previous_quit_on_last_window_closed = application.quitOnLastWindowClosed()
    application.setQuitOnLastWindowClosed(False)
    try:
        yield application
    finally:
        application.setQuitOnLastWindowClosed(previous_quit_on_last_window_closed)


@pytest.fixture
def command_surface(qt_app: Any) -> tuple[Any, Any, Any]:
    from PySide6.QtCore import QCoreApplication, QEvent
    from movix.ui.qt.command_actions import _QtCommandActionRegistry
    from movix.ui.qt.export_panel import ExportPanel
    from movix.ui.qt.preview_panel import ReferencePreviewPanel
    from movix.ui.qt.product_commands import _QtProductCommandSurface
    from movix.ui.qt.product_shell import _QtProductShellWindow
    from movix.ui.qt.timeline_view import TimelineView

    registry = _QtCommandActionRegistry()
    window = _QtProductShellWindow(
        reference_preview_panel=ReferencePreviewPanel(),
        timeline_view=TimelineView(),
        export_panel=ExportPanel(),
    )
    surface = _QtProductCommandSurface(shell=window, registry=registry)
    try:
        yield surface, window, registry
    finally:
        surface.close()
        registry.close()
        surface.deleteLater()
        registry.deleteLater()
        window.hide()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qt_app.processEvents()


def _visible_state(
    command_id: CommandId,
    *,
    enabled: bool = True,
    reason_code: CommandReasonCode | None = None,
    user_text: str | None = None,
    checked: bool = False,
) -> CommandState:
    if enabled:
        assert reason_code is None
    else:
        assert reason_code is not None
    return CommandState(
        command_id=command_id,
        enabled=enabled,
        reason_code=reason_code,
        user_text=user_text,
        visible=True,
        checked=checked if command_id in _CHECKABLE_COMMAND_IDS else None,
    )


def _hidden_state(command_id: CommandId) -> CommandState:
    return CommandState(
        command_id=command_id,
        enabled=False,
        reason_code=CommandReasonCode.FEATURE_UNAVAILABLE,
        user_text=None,
        visible=False,
        checked=None,
    )


def _snapshot(
    command_revision: int,
    *,
    overrides: dict[CommandId, CommandState] | None = None,
) -> CommandStateSnapshot:
    replacements = {} if overrides is None else overrides
    return CommandStateSnapshot(
        session_id="session-1",
        document_revision=3,
        command_revision=command_revision,
        states=tuple(
            replacements.get(
                command_id,
                _hidden_state(command_id)
                if command_id in _HIDDEN_COMMAND_IDS
                else _visible_state(command_id),
            )
            for command_id in CommandId
        ),
    )


def _menus(window: Any) -> dict[str, Any]:
    return {
        action.text(): action.menu()
        for action in window._menu_bar_host.actions()
    }


def _assert_menu_entries(
    menu: Any,
    registry: Any,
    expected: tuple[CommandId | None | tuple[str, str], ...],
) -> None:
    actual = menu.actions()
    assert len(actual) == len(expected)
    for action, entry in zip(actual, expected, strict=True):
        if entry is None:
            assert action.isSeparator() is True
        elif isinstance(entry, CommandId):
            assert action is registry.action_for(entry)
        else:
            assert action.isSeparator() is False
            assert action.menu() is not None
            assert (action.text(), action.menu().title()) == entry


def _surface_commands(window: Any, registry: Any) -> set[CommandId]:
    registry_actions = {
        registry.action_for(command_id): command_id
        for command_id in _PRODUCT_COMMAND_IDS
    }
    found: set[CommandId] = set()
    pending = [action.menu() for action in window._menu_bar_host.actions()]
    while pending:
        menu = pending.pop()
        assert menu is not None
        for action in menu.actions():
            if action.menu() is not None:
                pending.append(action.menu())
            elif not action.isSeparator():
                found.add(registry_actions[action])
    for action in window._global_toolbar_host.actions():
        if not action.isSeparator():
            found.add(registry_actions[action])
    return found


def test_product_command_surface_mounts_the_exact_menu_and_toolbar_matrix(
    command_surface: tuple[Any, Any, Any],
) -> None:
    surface, window, registry = command_surface

    assert surface.parent() is window
    menu_bar, toolbar = window._command_surface_hosts()
    assert menu_bar is window._menu_bar_host
    assert toolbar is window._global_toolbar_host
    assert [action.text() for action in menu_bar.actions()] == [
        "File",
        "Edit",
        "View",
        "Playback",
        "Help",
    ]

    menus = _menus(window)
    _assert_menu_entries(
        menus["File"],
        registry,
        (
            CommandId.DOCUMENT_NEW,
            CommandId.DOCUMENT_OPEN,
            CommandId.DOCUMENT_CLOSE,
            None,
            CommandId.DOCUMENT_SAVE,
            CommandId.DOCUMENT_SAVE_AS,
            None,
            CommandId.EXPORT_OPEN_PANEL,
            None,
            CommandId.APPLICATION_EXIT,
        ),
    )
    _assert_menu_entries(
        menus["Edit"],
        registry,
        (
            CommandId.EDIT_UNDO,
            CommandId.EDIT_REDO,
            None,
            CommandId.EDIT_SPLIT,
            CommandId.EDIT_DELETE,
        ),
    )
    _assert_menu_entries(
        menus["View"],
        registry,
        (CommandId.VIEW_MEDIA_PANEL, None, ("Theme", "Theme")),
    )
    theme_menu = menus["View"].actions()[-1].menu()
    assert theme_menu is not None
    _assert_menu_entries(
        theme_menu,
        registry,
        (CommandId.VIEW_THEME_LIGHT, CommandId.VIEW_THEME_DARK),
    )
    _assert_menu_entries(
        menus["Playback"],
        registry,
        (CommandId.PLAYBACK_TOGGLE, CommandId.PLAYBACK_BEGIN),
    )
    _assert_menu_entries(menus["Help"], registry, (CommandId.HELP_ABOUT,))

    expected_toolbar = (
        CommandId.DOCUMENT_NEW,
        CommandId.DOCUMENT_OPEN,
        None,
        CommandId.EDIT_UNDO,
        CommandId.EDIT_REDO,
        None,
        CommandId.DOCUMENT_SAVE,
        None,
        CommandId.EXPORT_OPEN_PANEL,
    )
    _assert_menu_entries(toolbar, registry, expected_toolbar)


def test_every_surface_command_reuses_its_registry_qaction_identity_and_owner(
    command_surface: tuple[Any, Any, Any],
) -> None:
    from PySide6.QtGui import QAction, QShortcut

    _surface, window, registry = command_surface
    toolbar_actions = tuple(
        action for action in window._global_toolbar_host.actions() if not action.isSeparator()
    )
    menu_actions = {
        action
        for menu in _menus(window).values()
        for action in menu.actions()
        if not action.isSeparator() and action.menu() is None
    }
    theme_menu = _menus(window)["View"].actions()[-1].menu()
    assert theme_menu is not None
    menu_actions.update(theme_menu.actions())

    registry_actions = {
        registry.action_for(command_id)
        for command_id in _SURFACE_COMMAND_IDS
    }
    assert menu_actions == registry_actions
    assert set(toolbar_actions) == {
        registry.action_for(command_id)
        for command_id in (
            CommandId.DOCUMENT_NEW,
            CommandId.DOCUMENT_OPEN,
            CommandId.EDIT_UNDO,
            CommandId.EDIT_REDO,
            CommandId.DOCUMENT_SAVE,
            CommandId.EXPORT_OPEN_PANEL,
        )
    }
    assert all(action.parent() is registry for action in registry_actions)
    assert len(registry.findChildren(QAction)) == len(_PRODUCT_COMMAND_IDS)
    assert window.findChildren(QShortcut) == []
    assert (
        _menus(window)["File"].actions()[0]
        is window._global_toolbar_host.actions()[0]
        is registry.action_for(CommandId.DOCUMENT_NEW)
    )


def test_snapshot_changes_are_observed_through_the_shared_menu_and_toolbar_actions(
    command_surface: tuple[Any, Any, Any],
) -> None:
    _surface, window, registry = command_surface
    snapshot = _snapshot(
        1,
        overrides={
            CommandId.DOCUMENT_SAVE: _visible_state(
                CommandId.DOCUMENT_SAVE,
                enabled=False,
                reason_code=CommandReasonCode.DOCUMENT_CLEAN,
                user_text="没有待保存的更改",
            ),
            CommandId.EXPORT_OPEN_PANEL: _visible_state(
                CommandId.EXPORT_OPEN_PANEL,
                enabled=False,
                reason_code=CommandReasonCode.MODAL_ACTIVE,
                checked=True,
            ),
            CommandId.VIEW_THEME_LIGHT: _visible_state(
                CommandId.VIEW_THEME_LIGHT,
                checked=True,
            ),
            CommandId.VIEW_THEME_DARK: _visible_state(
                CommandId.VIEW_THEME_DARK,
                checked=False,
            ),
        },
    )

    assert registry.apply_snapshot(snapshot) is True
    save_action = registry.action_for(CommandId.DOCUMENT_SAVE)
    export_action = registry.action_for(CommandId.EXPORT_OPEN_PANEL)
    theme_light = registry.action_for(CommandId.VIEW_THEME_LIGHT)
    theme_dark = registry.action_for(CommandId.VIEW_THEME_DARK)

    assert _menus(window)["File"].actions()[4] is save_action
    assert window._global_toolbar_host.actions()[6] is save_action
    assert save_action.isVisible() is True
    assert save_action.isEnabled() is False
    assert save_action.toolTip() == "没有待保存的更改"
    assert save_action.statusTip() == "没有待保存的更改"
    assert _menus(window)["File"].actions()[7] is export_action
    assert window._global_toolbar_host.actions()[8] is export_action
    assert export_action.isVisible() is True
    assert export_action.isEnabled() is False
    assert export_action.isChecked() is True
    assert export_action.toolTip()
    assert export_action.statusTip() == export_action.toolTip()
    theme_menu = _menus(window)["View"].actions()[-1].menu()
    assert theme_menu is not None
    assert theme_menu.actions() == [theme_light, theme_dark]
    assert theme_light.isChecked() is True
    assert theme_dark.isChecked() is False


def test_menu_and_toolbar_triggers_continue_to_emit_only_registry_command_ids_once(
    command_surface: tuple[Any, Any, Any],
) -> None:
    _surface, window, registry = command_surface
    assert registry.apply_snapshot(_snapshot(1)) is True
    emitted: list[object] = []
    registry.command_triggered.connect(emitted.append)

    menu_action = _menus(window)["File"].actions()[0]
    toolbar_action = window._global_toolbar_host.actions()[0]
    assert menu_action is toolbar_action is registry.action_for(CommandId.DOCUMENT_NEW)
    menu_action.trigger()
    assert emitted == [CommandId.DOCUMENT_NEW]
    toolbar_action.trigger()
    assert emitted == [CommandId.DOCUMENT_NEW, CommandId.DOCUMENT_NEW]


def test_surface_excludes_unavailable_and_local_preview_export_entries(
    command_surface: tuple[Any, Any, Any],
) -> None:
    _surface, window, registry = command_surface

    assert _surface_commands(window, registry) == _SURFACE_COMMAND_IDS
    assert all(
        registry.action_for(command_id) not in window._global_toolbar_host.actions()
        for command_id in _LOCAL_ONLY_COMMAND_IDS
    )
    for command_id in _LOCAL_ONLY_COMMAND_IDS:
        assert registry.action_for(command_id) not in {
            action
            for menu in _menus(window).values()
            for action in menu.actions()
        }
    for command_id in _HIDDEN_COMMAND_IDS:
        with pytest.raises(KeyError, match="no QAction is registered"):
            registry.action_for(command_id)


def test_surface_close_is_idempotent_and_leaves_the_registry_and_shell_alive(
    command_surface: tuple[Any, Any, Any],
) -> None:
    surface, window, registry = command_surface
    assert registry.apply_snapshot(_snapshot(1)) is True
    tracked_actions = tuple(
        registry.action_for(command_id) for command_id in _PRODUCT_COMMAND_IDS
    )
    emitted: list[object] = []
    registry.command_triggered.connect(emitted.append)

    surface.close()
    surface.close()

    assert window._menu_bar_host.actions() == []
    assert window._global_toolbar_host.actions() == []
    assert window.centralWidget() is window._central_page_host
    assert all(action.parent() is registry for action in tracked_actions)
    assert registry.apply_snapshot(_snapshot(2)) is True
    registry.action_for(CommandId.HELP_ABOUT).trigger()
    assert emitted == [CommandId.HELP_ABOUT]


def test_surface_is_private_and_does_not_add_another_command_path() -> None:
    import movix.ui.qt as qt
    import movix.ui.qt.product_commands as product_commands

    source = Path(product_commands.__file__).read_text(encoding="utf-8")

    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert len(qt.__all__) == len(set(qt.__all__)) == 20
    assert "_QtProductCommandSurface" not in app.__all__
    assert "_QtProductCommandSurface" not in qt.__all__
    assert not hasattr(qt, "_QtProductCommandSurface")
    assert hasattr(product_commands, "_QtProductCommandSurface")
    for forbidden in (
        "CommandRouter",
        "DocumentSession",
        "CommandInvocation",
        "command_dispatch",
        "QActionGroup",
        "QShortcut",
        "QTimer",
        "QThread",
        "QSettings",
        "PyAV",
        "triggered.connect",
        "from movix.core",
        "import movix.core",
        "from movix.editing",
        "import movix.editing",
    ):
        assert forbidden not in source
