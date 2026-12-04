"""Discoverable keyboard reference built from the real command bindings.

The Workspace supplies one row per already-registered action (its translated
name plus the exact key sequences the ``QAction`` really holds, including
aliases) and one row per key the Timeline leaf consumes itself. This module
only lays those rows out; it never defines a shortcut, dispatches a command or
touches a Project.
"""

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

# Group identity comes from the CommandId family prefix, so the reference never
# invents its own command taxonomy.
_GROUP_ORDER = (
    "document",
    "edit",
    "playback",
    "view",
    "export",
    "application",
    "timeline",
)


@dataclass(frozen=True, slots=True)
class _ShortcutRow:
    """One already-implemented binding, ready for display."""

    group: str
    name: str
    keys: tuple[str, ...]
    scope: str = ""


class _ShortcutReferenceDialog(QDialog):
    """Grouped, keyboard-operable shortcut reference; close returns focus."""

    def __init__(
        self,
        rows: tuple[_ShortcutRow, ...],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-shortcut-reference")
        self.setProperty("movixShortcutReference", True)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        title = self.tr("Keyboard Shortcuts")
        self.setWindowTitle(title)
        self.setAccessibleName(title)
        self.rows: tuple[_ShortcutRow, ...] = rows
        self.key_labels: dict[str, QLabel] = {}
        self._group_titles = {
            "document": self.tr("File"),
            "edit": self.tr("Edit"),
            "playback": self.tr("Playback"),
            "view": self.tr("View"),
            "export": self.tr("Export"),
            "application": self.tr("Application"),
            "timeline": self.tr("Timeline focus"),
        }

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = QWidget(self)
        surface.setObjectName("movix-shortcut-reference-surface")
        surface.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        root_layout.addWidget(surface)
        layout = QVBoxLayout(surface)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(12)
        header = QHBoxLayout()
        heading = QLabel(title, surface)
        heading.setObjectName("movix-shortcut-reference-title")
        heading.setWordWrap(True)
        heading.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        heading.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        header.addWidget(heading, 1)
        self.close_button = QToolButton(surface)
        self.close_button.setObjectName("movix-shortcut-reference-close")
        self.close_button.setText("×")
        close_label = self.tr("Close")
        self.close_button.setAccessibleName(close_label)
        self.close_button.setToolTip(close_label)
        self.close_button.setFixedSize(32, 32)
        self.close_button.clicked.connect(self.reject)
        header.addWidget(self.close_button)
        layout.addLayout(header)

        self.scroll = QScrollArea(surface)
        self.scroll.setObjectName("movix-shortcut-reference-body")
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        body = QWidget(self.scroll)
        body.setObjectName("movix-shortcut-reference-content")
        body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(10)
        self._group_labels: dict[str, QLabel] = {}
        seen: list[str] = []
        for row in rows:
            if row.group in seen:
                continue
            seen.append(row.group)
        ordered = [
            group for group in _GROUP_ORDER if group in seen
        ] + [group for group in seen if group not in _GROUP_ORDER]
        for group in ordered:
            label = QLabel(self._group_titles.get(group, group), body)
            label.setObjectName("movix-shortcut-group")
            label.setProperty("shortcutGroup", group)
            body_layout.addWidget(label)
            self._group_labels[group] = label
            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(10)
            grid.setVerticalSpacing(2)
            grid.setColumnStretch(0, 1)
            for index, row in enumerate(
                item for item in rows if item.group == group
            ):
                name = QLabel(row.name, body)
                name.setObjectName("movix-shortcut-name")
                name.setWordWrap(True)
                name.setSizePolicy(
                    QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
                )
                keys = QLabel("  ".join(row.keys), body)
                keys.setObjectName("movix-shortcut-keys")
                keys.setAlignment(
                    Qt.AlignmentFlag.AlignRight
                    | Qt.AlignmentFlag.AlignVCenter
                )
                keys.setTextInteractionFlags(
                    Qt.TextInteractionFlag.TextSelectableByMouse
                )
                keys.setProperty("shortcutKeys", " ".join(row.keys))
                grid.addWidget(name, index, 0)
                grid.addWidget(keys, index, 1)
                if row.scope:
                    scope = QLabel(row.scope, body)
                    scope.setObjectName("movix-shortcut-scope")
                    scope.setWordWrap(True)
                    grid.addWidget(scope, index, 2)
                self.key_labels[row.name] = keys
            body_layout.addLayout(grid)
        body_layout.addStretch(1)
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll, 1)
        screen = self.screen().availableGeometry()
        width = min(max(560, 640), max(320, screen.width() - 80))
        height = min(max(420, 660), max(320, screen.height() - 120))
        self.resize(width, height)
        self.setMinimumWidth(min(480, width))
        self.setMinimumHeight(min(320, height))
        self.setTabOrder(self.close_button, self.close_button)
        self.close_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    def showEvent(self, event: QShowEvent) -> None:
        # Qt re-awards focus when the window becomes active, so put it back on
        # the one visible control the reference owns.
        super().showEvent(event)
        self.close_button.setFocus(Qt.FocusReason.OtherFocusReason)

    def keys_for(self, name: str) -> str:
        """Return the rendered key text of one listed operation."""
        label = self.key_labels.get(name)
        return "" if label is None else label.text()

    def group_titles(self) -> tuple[str, ...]:
        """Return the rendered section titles in display order."""
        return tuple(
            label.text() for label in self._group_labels.values()
        )


def _open_shortcut_reference(
    parent: QWidget | None,
    rows: tuple[_ShortcutRow, ...],
    *,
    restore_focus: QWidget | None = None,
) -> None:
    """Show the modal reference, then hand focus back and release it.

    The dialog is hidden before focus returns, so the closing window cannot keep
    the keyboard and the caller's control receives it again.
    """

    dialog = _ShortcutReferenceDialog(rows, parent)
    try:
        dialog.exec()
    finally:
        dialog.hide()
        if restore_focus is not None and not _is_deleted(restore_focus):
            restore_focus.setFocus(Qt.FocusReason.OtherFocusReason)
        dialog.deleteLater()


def _is_deleted(widget: QWidget) -> bool:
    """True when a previously focused widget no longer exists."""

    try:
        widget.objectName()
    except RuntimeError:
        return True
    return False
