"""Per-tab feature library: navigation and discovery, never Project state.

Cards describe the existing product tools. Activating one asks the Workspace
to reveal its existing editor; applying a draft still uses that editor's
command/admission path. No resource catalogue or editing model lives here.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ._workspace_icons import _WorkspaceIcon, workspace_icon


@dataclass(frozen=True, slots=True)
class _LibraryCard:
    key: str
    title: str
    category: str
    description: str


class _WorkspaceLibrary(QWidget):
    """One responsive library, backed by the tab's existing Media panel."""

    section_changed = Signal(str)
    tool_requested = Signal(str, str)

    def __init__(self, media: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("movix-feature-library")
        self._section = "media"
        self._cards: tuple[_LibraryCard, ...] = ()
        self.buttons: dict[str, QToolButton] = {}
        self._labels = {
            "media": self.tr("Media"),
            "audio": self.tr("Audio"),
            "text": self.tr("Text"),
            "captions": self.tr("Captions"),
            "transitions": self.tr("Transitions"),
            "effects": self.tr("Effects"),
            "color": self.tr("Color"),
        }
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.navigation = QScrollArea(self)
        self.navigation.setObjectName("movix-library-navigation")
        self.navigation.setWidgetResizable(True)
        self.navigation.setFixedHeight(74)
        self.navigation.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.navigation.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.rail = QWidget(self.navigation)
        self.rail.setObjectName("movix-workspace-rail")
        row = QHBoxLayout(self.rail)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(2)
        for section, label in self._labels.items():
            button = QToolButton(self.rail)
            button.setObjectName(f"movix-rail-entry-{section}")
            button.setProperty("libraryTab", True)
            button.setText(label)
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextUnderIcon
            )
            icon = {
                "media": _WorkspaceIcon.MEDIA_LIBRARY,
                "audio": _WorkspaceIcon.MEDIA_AUDIO,
                "text": _WorkspaceIcon.TEXT,
                "captions": _WorkspaceIcon.CAPTIONS,
                "transitions": _WorkspaceIcon.REPLACE,
                "effects": _WorkspaceIcon.EFFECTS,
                "color": _WorkspaceIcon.COLOR,
            }.get(section, _WorkspaceIcon.INFO)
            button.setIcon(workspace_icon(icon, self.palette()))
            button.setIconSize(QSize(18, 18))
            button.setMinimumSize(52, 54)
            button.clicked.connect(
                lambda _checked=False, key=section: self.select_section(key)
            )
            row.addWidget(button)
            self.buttons[section] = button
        row.addStretch(1)
        self.navigation.setWidget(self.rail)
        root.addWidget(self.navigation)
        self.stack = QStackedWidget(self)
        self.stack.setObjectName("movix-library-stack")
        self.stack.setMinimumWidth(0)
        self.stack.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding
        )
        self.stack.addWidget(media)
        self.tools = QWidget(self.stack)
        tools_layout = QVBoxLayout(self.tools)
        tools_layout.setContentsMargins(10, 10, 10, 10)
        tools_layout.setSpacing(8)
        self.search = QLineEdit(self.tools)
        self.search.setObjectName("movix-library-search")
        self.search.setPlaceholderText(self.tr("Search tools"))
        self.search.setAccessibleName(self.tr("Search tools"))
        tools_layout.addWidget(self.search)
        body = QHBoxLayout()
        body.setSpacing(8)
        self.categories = QListWidget(self.tools)
        self.categories.setObjectName("movix-library-categories")
        self.categories.setAccessibleName(self.tr("Tool categories"))
        self.categories.setFixedWidth(82)
        body.addWidget(self.categories)
        self.grid = QListWidget(self.tools)
        self.grid.setObjectName("movix-library-cards")
        self.grid.setAccessibleName(self.tr("Available tools"))
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setWrapping(True)
        self.grid.setIconSize(QSize(100, 70))
        self.grid.setGridSize(QSize(116, 106))
        self.grid.setSpacing(4)
        self.grid.setWordWrap(True)
        self.grid.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.grid.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        body.addWidget(self.grid, 1)
        tools_layout.addLayout(body, 1)
        self.hint = QLabel(self.tools)
        self.hint.setObjectName("movix-library-hint")
        self.hint.setWordWrap(True)
        tools_layout.addWidget(self.hint)
        self.stack.addWidget(self.tools)
        root.addWidget(self.stack, 1)
        self.search.textChanged.connect(self._filter_cards)
        self.categories.currentTextChanged.connect(self._filter_cards)
        self.grid.itemClicked.connect(self._open_card)
        self.grid.itemActivated.connect(self._open_card)
        self.buttons["media"].setChecked(True)

    def select_section(self, section: str) -> None:
        if section not in self.buttons:
            return
        changed = self._section != section
        self._section = section
        self.buttons[section].setChecked(True)
        self.navigation.ensureWidgetVisible(self.buttons[section])
        self.stack.setCurrentIndex(0 if section == "media" else 1)
        if changed and section != "media":
            self.search.clear()
            self._cards = self._section_cards(section)
            self.categories.clear()
            self.categories.addItem(self.tr("All"))
            categories = dict.fromkeys(card.category for card in self._cards)
            for category in categories:
                self.categories.addItem(category)
            self.categories.setCurrentRow(0)
            self._filter_cards()
            self.hint.setText(self.tr(
                "Choose a card, then edit and apply its settings on the right."
            ))
        if changed:
            self.section_changed.emit(section)

    def _section_cards(self, section: str) -> tuple[_LibraryCard, ...]:
        """Discovery labels for implemented tools, not an effect catalogue."""
        basic = self.tr("Basic")
        return {
            "transitions": (
                _LibraryCard("cross_dissolve", self.tr("Cross Dissolve"),
                             basic, self.tr("Blend two adjacent video clips.")),
                _LibraryCard("fade_from_color", self.tr("Fade From Color"),
                             basic, self.tr(
                                 "Reveal a clip from a solid color.")),
                _LibraryCard("fade_to_color", self.tr("Fade To Color"),
                             basic, self.tr("Fade a clip into a solid color.")),
            ),
            "effects": tuple(
                _LibraryCard(key, title, basic, description)
                for key, title, description in (
                    ("crop", self.tr("Crop"), self.tr("Crop the clip edges.")),
                    ("blur", self.tr("Blur"), self.tr("Soften image detail.")),
                    ("sharpen", self.tr("Sharpen"),
                     self.tr("Enhance local image contrast.")),
                )
            ),
            "audio": (
                _LibraryCard("import", self.tr("Import audio"),
                             self.tr("Local"), self.tr(
                                 "Import your audio files.")),
                _LibraryCard("mix", self.tr("Audio mix"), basic,
                             self.tr(
                                 "Edit element and track levels and channels.")),
            ),
            "text": (
                _LibraryCard("title", self.tr("Title"), basic,
                             self.tr("Create a multi-line title.")),
                _LibraryCard("lower_third", self.tr("Lower Third"), basic,
                             self.tr("Create a two-line lower third.")),
                _LibraryCard("graphic", self.tr("Shape"), basic,
                             self.tr("Create a rectangle, ellipse or solid.")),
            ),
            "captions": (
                _LibraryCard("edit", self.tr("Caption editor"), basic,
                             self.tr("Create and edit timed captions.")),
                _LibraryCard("srt", self.tr("Import SRT"), self.tr("Local"),
                             self.tr("Review and import an SRT file.")),
            ),
            "color": (
                _LibraryCard("grade", self.tr("Basic color"), basic,
                             self.tr(
                                 "Exposure, contrast, white balance and saturation."
                             )),
                _LibraryCard("scopes", self.tr("Program scopes"), basic,
                             self.tr("Waveform, RGB parade and vectorscope.")),
            ),
        }.get(section, ())

    def _filter_cards(self, _text: str = "") -> None:
        self.grid.clear()
        query = self.search.text().strip().casefold()
        category = self.categories.currentItem()
        category_text = "" if category is None else category.text()
        for card in self._cards:
            if query not in f"{card.title} {card.description}".casefold():
                continue
            if category_text not in ("", self.tr("All"), card.category):
                continue
            item = QListWidgetItem(self._card_icon(card), card.title)
            item.setData(Qt.ItemDataRole.UserRole, card.key)
            item.setToolTip(card.description)
            item.setSizeHint(QSize(116, 106))
            self.grid.addItem(item)
        self.grid.setAccessibleDescription(
            self.tr("No matching tools") if self.grid.count() == 0 else ""
        )
        self.hint.setText(
            self.tr("No matching tools") if self.grid.count() == 0
            else self.tr(
                "Choose a card, then edit and apply its settings on the right."
            )
        )

    def _open_card(self, item: QListWidgetItem) -> None:
        self.hint.setText(self.tr(
            "Choose a card, then edit and apply its settings on the right."
        ))
        self.tool_requested.emit(
            self._section, item.data(Qt.ItemDataRole.UserRole)
        )

    def show_clip_required(self) -> None:
        self.hint.setText(self.tr("Select a video clip on the Timeline first."))

    def _card_icon(self, card: _LibraryCard) -> QIcon:
        """Draw lightweight tool illustrations using the application palette."""
        image = QPixmap(200, 140)
        image.fill(self.palette().color(QPalette.ColorRole.Base))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = self.palette().color(QPalette.ColorRole.Highlight)
        text = self.palette().color(QPalette.ColorRole.Text)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent)
        painter.drawRoundedRect(20, 22, 100, 78, 8, 8)
        painter.setOpacity(0.65)
        painter.setBrush(text)
        painter.drawRoundedRect(80, 42, 100, 78, 8, 8)
        painter.setOpacity(1)
        painter.setPen(QPen(text, 3))
        if card.key == "fade_from_color":
            painter.fillRect(20, 22, 50, 78, image.toImage().pixelColor(0, 0))
        elif card.key == "fade_to_color":
            painter.fillRect(130, 42, 50, 78, image.toImage().pixelColor(0, 0))
        elif card.key in ("title", "lower_third", "edit", "srt"):
            painter.drawLine(52, 60, 145, 60)
            painter.drawLine(52, 78, 120, 78)
        elif card.key == "crop":
            painter.drawRect(50, 35, 95, 70)
        elif card.key in ("import", "mix"):
            for index, height in enumerate((24, 44, 66, 38, 54)):
                x = 65 + index * 16
                painter.drawLine(x, 70 - height // 2, x, 70 + height // 2)
        painter.end()
        return QIcon(image)

    def resizeEvent(self, event: object) -> None:
        super().resizeEvent(event)
        # Preserve a complete card at the minimum supported Media pane width.
        # The small catalogue has an All view when the sidebar cannot fit.
        expanded = self.width() >= 320
        self.categories.setVisible(expanded)
        if not expanded and self.categories.currentRow() > 0:
            self.categories.setCurrentRow(0)
