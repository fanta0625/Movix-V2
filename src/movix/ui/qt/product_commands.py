from __future__ import annotations

try:
    from PySide6.QtCore import QObject
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QMenu, QMenuBar, QToolBar
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app import CommandId

from .command_actions import _QtCommandActionRegistry
from .product_shell import _QtProductShellWindow


_FILE_COMMANDS = (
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
)
_EDIT_COMMANDS = (
    CommandId.EDIT_UNDO,
    CommandId.EDIT_REDO,
    None,
    CommandId.EDIT_SPLIT,
    CommandId.EDIT_DELETE,
)
_PLAYBACK_COMMANDS = (
    CommandId.PLAYBACK_TOGGLE,
    CommandId.PLAYBACK_BEGIN,
)
_TOOLBAR_COMMANDS = (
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


class _QtProductCommandSurface(QObject):
    """Mount registry-owned actions onto one private product shell's hosts."""

    def __init__(
        self,
        *,
        shell: _QtProductShellWindow,
        registry: _QtCommandActionRegistry,
    ) -> None:
        if not isinstance(shell, _QtProductShellWindow):
            raise TypeError("shell must be a _QtProductShellWindow")
        if not isinstance(registry, _QtCommandActionRegistry):
            raise TypeError("registry must be a _QtCommandActionRegistry")
        super().__init__(shell)
        self._registry = registry
        self._menu_bar, self._toolbar = shell._command_surface_hosts()
        self._top_level_menus: list[QMenu] = []
        self._menu_entries: list[tuple[QMenu, QAction]] = []
        self._toolbar_entries: list[QAction] = []
        self._closed = False

        file_menu = self._add_menu("File")
        self._add_menu_commands(file_menu, _FILE_COMMANDS)

        edit_menu = self._add_menu("Edit")
        self._add_menu_commands(edit_menu, _EDIT_COMMANDS)

        view_menu = self._add_menu("View")
        self._add_menu_command(view_menu, CommandId.VIEW_MEDIA_PANEL)
        self._add_menu_separator(view_menu)
        theme_menu = QMenu("Theme", view_menu)
        self._add_menu_command(theme_menu, CommandId.VIEW_THEME_LIGHT)
        self._add_menu_command(theme_menu, CommandId.VIEW_THEME_DARK)
        self._add_menu_entry(view_menu, theme_menu.menuAction())

        playback_menu = self._add_menu("Playback")
        self._add_menu_commands(playback_menu, _PLAYBACK_COMMANDS)

        help_menu = self._add_menu("Help")
        self._add_menu_command(help_menu, CommandId.HELP_ABOUT)

        self._add_toolbar_commands(_TOOLBAR_COMMANDS)

    def close(self) -> None:
        """Detach only this surface while leaving registry actions and shell alive."""

        if self._closed:
            return
        self._closed = True

        for menu, action in reversed(self._menu_entries):
            menu.removeAction(action)
        for action in reversed(self._toolbar_entries):
            self._toolbar.removeAction(action)
        for menu in reversed(self._top_level_menus):
            self._menu_bar.removeAction(menu.menuAction())
            menu.deleteLater()

        self._menu_entries.clear()
        self._toolbar_entries.clear()
        self._top_level_menus.clear()

    def _add_menu(self, title: str) -> QMenu:
        menu = QMenu(title, self._menu_bar)
        self._menu_bar.addMenu(menu)
        self._top_level_menus.append(menu)
        return menu

    def _add_menu_commands(
        self,
        menu: QMenu,
        commands: tuple[CommandId | None, ...],
    ) -> None:
        for command_id in commands:
            if command_id is None:
                self._add_menu_separator(menu)
            else:
                self._add_menu_command(menu, command_id)

    def _add_menu_command(self, menu: QMenu, command_id: CommandId) -> None:
        self._add_menu_entry(menu, self._registry.action_for(command_id))

    def _add_menu_separator(self, menu: QMenu) -> None:
        self._menu_entries.append((menu, menu.addSeparator()))

    def _add_menu_entry(self, menu: QMenu, action: QAction) -> None:
        menu.addAction(action)
        self._menu_entries.append((menu, action))

    def _add_toolbar_commands(
        self,
        commands: tuple[CommandId | None, ...],
    ) -> None:
        for command_id in commands:
            if command_id is None:
                action = self._toolbar.addSeparator()
            else:
                action = self._registry.action_for(command_id)
                self._toolbar.addAction(action)
            self._toolbar_entries.append(action)
