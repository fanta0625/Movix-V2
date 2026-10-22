"""Per-tab presentation of independent property editors.

This widget owns navigation only. Selection, drafts, admission and commands
remain with the existing editors and Workspace owners.
"""

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)


class _WorkspaceInspector(QWidget):
    """Show one property family at a time, with an explicit page chooser."""

    def __init__(
        self,
        program: QScrollArea,
        editors: dict[str, tuple[QWidget, ...]],
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("movix-context-inspector")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.selector = QComboBox(self)
        self.selector.setObjectName("movix-inspector-page-selector")
        self.selector.setAccessibleName(self.tr("Properties"))
        self.stack = QStackedWidget(self)
        self.stack.setObjectName("movix-inspector-pages")
        layout.addWidget(self.selector)
        layout.addWidget(self.stack, 1)
        self._pages: dict[str, QScrollArea] = {}
        self._empty_labels: dict[QWidget, QLabel] = {}
        titles = {
            "program": self.tr("Program"),
            "video": self.tr("Video · Transform and opacity"),
            "keyframes": self.tr("Keyframes"),
            "effects": self.tr("Video effects"),
            "color": self.tr("Color"),
            "audio": self.tr("Audio mix"),
            "transitions": self.tr("Transition"),
            "captions": self.tr("Captions"),
            "text": self.tr("Titles and graphics"),
            "scopes": self.tr("Scopes"),
        }
        for key, title in titles.items():
            if key == "program":
                scroll = program
            else:
                scroll = QScrollArea(self.stack)
                scroll.setWidgetResizable(True)
                scroll.setHorizontalScrollBarPolicy(
                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff
                )
                content = QWidget(scroll)
                content.setObjectName("movix-inspector-page-content")
                content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
                content_layout = QVBoxLayout(content)
                content_layout.setContentsMargins(6, 6, 6, 6)
                for editor in editors[key]:
                    content_layout.addWidget(editor)
                if key in ("video", "keyframes", "effects", "color"):
                    editor = editors[key][0]
                    empty = QLabel(
                        self.tr("Select one video Clip in the Timeline."),
                        content,
                    )
                    empty.setWordWrap(True)
                    content_layout.addWidget(empty)
                    self._empty_labels[editor] = empty
                    empty.setVisible(editor.isHidden())
                    editor.installEventFilter(self)
                content_layout.addStretch(1)
                scroll.setWidget(content)
            scroll.setProperty("inspectorPage", key)
            if key != "program":
                scroll.setObjectName(f"movix-inspector-{key}-page")
            self._pages[key] = scroll
            self.stack.addWidget(scroll)
            self.selector.addItem(title, key)
        self.selector.currentIndexChanged.connect(self.stack.setCurrentIndex)

    def current_page(self) -> str:
        return str(self.selector.currentData())

    def eventFilter(self, watched: QWidget, event: QEvent) -> bool:
        empty = self._empty_labels.get(watched)
        if empty is not None and event.type() in (
            QEvent.Type.ShowToParent, QEvent.Type.HideToParent,
        ):
            empty.setVisible(watched.isHidden())
        return super().eventFilter(watched, event)

    def show_page(self, key: str) -> None:
        self.selector.setCurrentIndex(self.selector.findData(key))

    def reveal(self, widget: QWidget) -> None:
        """Navigate to the editor containing a requested focus target."""
        for key, page in self._pages.items():
            if page is widget or page.isAncestorOf(widget):
                self.show_page(key)
                page.ensureWidgetVisible(widget, 0, 24)
                return
