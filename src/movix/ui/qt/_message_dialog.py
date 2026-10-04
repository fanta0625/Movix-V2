"""Shared Workspace presentation for messages and explicit choices.

Callers translate text and own effects. Dismissal returns None; action keys
are opaque to the component and never dispatch commands or mutate projects.
"""

from dataclasses import dataclass

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True, slots=True)
class _DialogAction:
    """One translated action with a caller-owned stable result key."""

    key: str
    label: str
    primary: bool = False
    accept: bool = True


class _MessageDialog(QDialog):
    """Display a themed message, returning only the user's explicit choice."""

    def __init__(
        self,
        parent: QWidget | None,
        *,
        title: str,
        message: str,
        actions: tuple[_DialogAction, ...],
        default: str,
        object_name: str = "movix-message-dialog",
    ) -> None:
        keys = {action.key for action in actions}
        if not actions or len(keys) != len(actions):
            raise ValueError("Dialog actions must have unique keys")
        if default not in keys:
            raise ValueError("Dialog default must identify an action")
        super().__init__(parent)
        self.selected_key: str | None = None
        self.setObjectName(object_name)
        self.setProperty("movixMessageDialog", True)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setWindowTitle(title)
        self.setAccessibleName(title)

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        surface = QWidget(self)
        surface.setObjectName("movix-message-dialog-surface")
        surface.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        root_layout.addWidget(surface)
        layout = QVBoxLayout(surface)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(20)
        header = QHBoxLayout()
        self._heading = QLabel(title, surface)
        self._heading.setObjectName("movix-message-dialog-title")
        self._heading.setTextFormat(Qt.TextFormat.PlainText)
        self._heading.setWordWrap(True)
        self._heading.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self._heading.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        header.addWidget(self._heading, 1)
        close_button = QToolButton(surface)
        close_button.setObjectName("movix-message-dialog-close")
        close_button.setText("×")
        cancel_text = QCoreApplication.translate("WorkspaceWindow", "Cancel")
        close_button.setAccessibleName(cancel_text)
        close_button.setToolTip(cancel_text)
        close_button.setFixedSize(32, 32)
        close_button.clicked.connect(self.reject)
        header.addWidget(close_button)
        layout.addLayout(header)

        body = QLabel(message, surface)
        body.setObjectName("movix-message-dialog-message")
        body.setWordWrap(True)
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        body.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        scroll = QScrollArea(surface)
        scroll.setObjectName("movix-message-dialog-body")
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        scroll.setWidget(body)
        layout.addWidget(scroll)

        action_layout = QGridLayout()
        action_layout.setHorizontalSpacing(12)
        action_layout.setVerticalSpacing(12)
        buttons: list[QPushButton] = []
        default_button: QPushButton | None = None
        for action in actions:
            button = QPushButton(action.label, surface)
            button.setObjectName(f"movix-message-dialog-{action.key}")
            button.setProperty("primary", action.primary)
            button.setMinimumSize(96, 36)
            button.setAutoDefault(False)
            button.setDefault(action.key == default)
            button.clicked.connect(
                lambda _checked=False, action=action: self._choose(action)
            )
            buttons.append(button)
            if action.key == default:
                default_button = button
        screen = self.screen().availableGeometry()
        required_width = sum(
            max(button.minimumWidth(), button.sizeHint().width())
            for button in buttons
        )
        required_width += 12 * (len(buttons) - 1) + 48
        width = min(max(480, required_width), max(240, screen.width() - 40))
        stacked = required_width > width
        action_layout.setColumnStretch(0, 1)
        for index, button in enumerate(buttons):
            action_layout.addWidget(
                button, index if stacked else 0, 1 if stacked else index + 1
            )
        layout.addLayout(action_layout)
        for previous, following in zip(buttons, buttons[1:]):
            self.setTabOrder(previous, following)
        self.setTabOrder(buttons[-1], close_button)
        assert default_button is not None
        default_button.setFocus()
        self.setFixedWidth(width)
        # Only unusually long messages scroll; the actions stay visible.
        body_width = width - 48 - scroll.verticalScrollBar().sizeHint().width()
        body_height = max(body.minimumSizeHint().height(), body.heightForWidth(
            body_width
        ))
        budget = max(
            80, screen.height() - 240 - action_layout.sizeHint().height()
        )
        body.setMinimumHeight(body_height)
        scroll.setFixedHeight(min(body_height + 4, budget))

    def _choose(self, action: _DialogAction) -> None:
        self.selected_key = action.key
        if action.accept:
            self.accept()
        else:
            self.reject()

    @classmethod
    def choose(
        cls,
        parent: QWidget | None,
        *,
        title: str,
        message: str,
        actions: tuple[_DialogAction, ...],
        default: str,
        object_name: str = "movix-message-dialog",
    ) -> str | None:
        """Run a modal choice and release the widget after its result."""
        dialog = cls(
            parent, title=title, message=message, actions=actions,
            default=default, object_name=object_name,
        )
        try:
            dialog.exec()
            return dialog.selected_key
        finally:
            dialog.deleteLater()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        heading_bottom = self._heading.mapTo(
            self, self._heading.rect().bottomLeft()
        ).y()
        if (
            event.button() is Qt.MouseButton.LeftButton
            and event.position().y() <= heading_bottom
            and self.windowHandle() is not None
        ):
            self.windowHandle().startSystemMove()
        super().mousePressEvent(event)
