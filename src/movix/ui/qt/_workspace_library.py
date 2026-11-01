"""Per-tab feature library: navigation and discovery, never Project state.

Cards describe the existing product tools. Activating one asks the Workspace
to reveal its existing editor; applying a draft still uses that editor's
command/admission path. No resource catalogue or editing model lives here.

Browsing and adding are separate user intents. Clicking a card only browses:
it reveals the existing editor and never writes Project, history or dirty.
The one explicit Add entry adds the currently selected card's effect or
graphics object to the current legal target through the owner's existing add
control, so one activation is still exactly one transaction.
Dragging is another explicit placement intent; the Workspace resolves the
rendered target and uses the same editing owners.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPointF, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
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


# One library card is a 16:9 preview frame plus its name, sized so the grid
# stays dense at the narrowest supported pane and never claims a bigger surface
# than the tool it describes.
_LIBRARY_CARD_THUMBNAIL = QSize(112, 63)
_LIBRARY_GRID_CELL = QSize(120, 96)
_LIBRARY_ITEM_SIZE = QSize(120, 96)


class _LibraryCardGrid(QListWidget):
    """Library pointer gestures, including moves over the native Quick leaf."""

    drag_started = Signal(str)
    drag_moved = Signal(object)
    drag_released = Signal(object)
    drag_cancelled = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._press: QPointF | None = None
        self._key = ""
        self._dragging = False
        self.drag_enabled = False

    def mousePressEvent(self, event: object) -> None:
        self.cancel_drag()
        super().mousePressEvent(event)
        item = self.itemAt(event.position().toPoint())
        if (self.drag_enabled and event.button() == Qt.MouseButton.LeftButton
                and item is not None):
            self._press = event.globalPosition()
            self._key = str(item.data(Qt.ItemDataRole.UserRole))
            QApplication.instance().installEventFilter(self)

    def cancel_drag(self) -> None:
        active = self._dragging
        self._press = None
        self._key = ""
        self._dragging = False
        QApplication.instance().removeEventFilter(self)
        self.viewport().unsetCursor()
        if active:
            self.drag_cancelled.emit()

    def eventFilter(self, watched: object, event: object) -> bool:
        if self._press is None:
            return False
        kind = event.type()
        if kind == QEvent.Type.MouseMove:
            if not event.buttons() & Qt.MouseButton.LeftButton:
                self.cancel_drag()
                return False
            position = event.globalPosition()
            if not self._dragging and (
                position - self._press
            ).manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
                self.drag_started.emit(self._key)
            if self._dragging:
                self.drag_moved.emit(position)
                return True
        elif kind == QEvent.Type.MouseButtonRelease:
            if event.button() != Qt.MouseButton.LeftButton:
                self.cancel_drag()
                return False
            active = self._dragging
            position = event.globalPosition()
            self._dragging = False
            self.cancel_drag()
            if active:
                self.drag_released.emit(position)
                return True
        elif kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            if event.key() == Qt.Key.Key_Escape and self._dragging:
                event.accept()
                if kind == QEvent.Type.KeyPress:
                    self.cancel_drag()
                return True
        elif kind == QEvent.Type.WindowDeactivate and watched is self.window():
            self.cancel_drag()
        elif kind == QEvent.Type.Hide and watched is self:
            self.cancel_drag()
        return False


class _WorkspaceLibrary(QWidget):
    """One responsive library, backed by the tab's existing Media panel."""

    section_changed = Signal(str)
    tool_requested = Signal(str, str)
    add_requested = Signal(str, str)
    drag_started = Signal(str, str)
    drag_moved = Signal(object)
    drag_released = Signal(object)
    drag_cancelled = Signal()

    def _section_hint(self) -> str:
        """Return the browse/add wording of the current section."""

        if self._section == "effects":
            return self.tr(
                "Drag an effect onto a video clip, or use Add for the selection."
            )
        if self._section == "text":
            return self.tr(
                "Drag text onto the timeline, or use Add on a graphics track."
            )
        if self._section == "transitions":
            return self.tr("Drag a transition onto the cut between video clips.")
        return self.tr(
            "Choose a card, then edit and apply its settings on the right."
        )

    def __init__(self, media: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("movix-feature-library")
        self._section = "media"
        self._cards: tuple[_LibraryCard, ...] = ()
        self._selected_key: str | None = None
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
        self.tools.setObjectName("movix-library-tools")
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
        self.grid = _LibraryCardGrid(self.tools)
        self.grid.drag_started.connect(
            lambda key: self.drag_started.emit(self._section, key)
        )
        self.grid.drag_moved.connect(self.drag_moved)
        self.grid.drag_released.connect(self.drag_released)
        self.grid.drag_cancelled.connect(self.drag_cancelled)
        self.grid.setObjectName("movix-library-cards")
        self.grid.setAccessibleName(self.tr("Available tools"))
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setWrapping(True)
        # One 16:9 preview frame per card with the tool name underneath, the
        # same proportion the reference editor library uses, so a card reads as
        # "what it does" instead of an abstract icon.
        self.grid.setIconSize(_LIBRARY_CARD_THUMBNAIL)
        self.grid.setGridSize(_LIBRARY_GRID_CELL)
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
        self.add_button = QPushButton(self.tools)
        self.add_button.setObjectName("movix-library-add")
        self.add_button.setAccessibleName(self.tr("Add"))
        self.add_button.setMinimumWidth(0)
        self.add_button.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed
        )
        self.add_button.hide()
        tools_layout.addWidget(self.add_button)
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
        self.add_button.clicked.connect(self._request_add)
        self.buttons["media"].setChecked(True)
        self._drop_feedback = ""
        self._rejection_message = ""
        self._refresh_add_action()

    def select_section(self, section: str) -> None:
        if section not in self.buttons:
            return
        changed = self._section != section
        if changed:
            self.grid.cancel_drag()
            self._drop_feedback = ""
            self._rejection_message = ""
            self.grid.viewport().unsetCursor()
        self.grid.drag_enabled = section in ("effects", "transitions", "text")
        self._section = section
        self.buttons[section].setChecked(True)
        self.navigation.ensureWidgetVisible(self.buttons[section])
        self.stack.setCurrentIndex(0 if section == "media" else 1)
        if changed:
            self._selected_key = None
            if section != "media":
                self.search.clear()
                self._cards = self._section_cards(section)
                self.categories.clear()
                self.categories.addItem(self.tr("All"))
                categories = dict.fromkeys(
                    card.category for card in self._cards
                )
                for category in categories:
                    self.categories.addItem(category)
                self.categories.setCurrentRow(0)
                self._filter_cards()
            self._refresh_add_action()
        if changed:
            self.section_changed.emit(section)

    def drag_label(self, key: str) -> str:
        """Return the already translated card label for the held gesture."""
        return next((card.title for card in self._cards if card.key == key), "")

    def set_drop_allowed(self, allowed: bool | None) -> None:
        """Reflect the live drop target without claiming editing ownership.

        ``None`` restores the resting state after a gesture ends, so a finished
        or cancelled drag never leaves a copy/forbidden cursor behind. The hint
        line names the same state the cursor shows; it never asserts that a
        placement happened.
        """

        if allowed is None:
            self.grid.viewport().unsetCursor()
            self._drop_feedback = ""
            self._rejection_message = ""
            self._refresh_hint()
            return
        self.grid.viewport().setCursor(
            Qt.CursorShape.DragCopyCursor if allowed
            else Qt.CursorShape.ForbiddenCursor
        )
        self._drop_feedback = "allowed" if allowed else "refused"
        self._rejection_message = ""
        self._refresh_hint()

    def show_drop_rejected(self, reason: str = "") -> None:
        """Keep the concrete reason a finished drop was refused.

        A refused release has no Timeline or Inspector surface of its own, so
        the library states the reason and holds it until the next gesture or
        section change. Nothing here claims an edit happened.
        """

        self._drop_feedback = "rejected"
        self._rejection_message = self._rejection_hint(reason)
        self.grid.viewport().unsetCursor()
        self._refresh_hint()

    def _rejection_hint(self, reason: str) -> str:
        return {
            "locked_track": self.tr(
                "The target Track is locked; unlock it to drop here."
            ),
            "no_adjacent_clip": self.tr(
                "A Cross Dissolve needs two touching video clips; this edge "
                "has no neighbour."
            ),
            "not_on_cut": self.tr(
                "Drop a transition on the cut between two video clips."
            ),
            "not_on_clip": self.tr("Drop this item on a video clip."),
        }.get(reason, self.tr("This position cannot take this item."))

    def clear_drop_feedback(self) -> None:
        """Return the library to its resting pointer and hint state."""

        self.set_drop_allowed(None)

    def _refresh_hint(self) -> None:
        """Show the one hint that matches the current browse/drag state."""

        if self._drop_feedback == "allowed":
            self.hint.setText(self._release_hint())
        elif self._drop_feedback == "refused":
            self.hint.setText(self.tr("This target cannot take this item."))
        elif self._drop_feedback == "rejected" and self._rejection_message:
            self.hint.setText(self._rejection_message)
        elif self.grid.count() == 0:
            self.hint.setText(self.tr("No matching tools"))
        else:
            self.hint.setText(self._section_hint())

    def _release_hint(self) -> str:
        if self._section == "transitions":
            return self.tr("Release on the cut to place the transition.")
        if self._section == "text":
            return self.tr("Release to create the object here.")
        return self.tr("Release on a clip to apply the effect.")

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
                    ("chroma_key", self.tr("Chroma Key"),
                     self.tr(
                         "Remove a solid background color explicitly, "
                         "without AI segmentation."
                     )),
                )
            ),
            "audio": (
                _LibraryCard("import", self.tr("Import audio"),
                             self.tr("Local"), self.tr(
                                 "Import your audio files.")),
                _LibraryCard("mix", self.tr("Audio mix"), basic,
                             self.tr(
                                 "Edit element and track levels and channels.")),
                _LibraryCard("record", self.tr("Record voiceover"),
                             self.tr("Local"), self.tr(
                                 "Record narration from a microphone.")),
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
                _LibraryCard("lut", self.tr("Creative LUT"), basic,
                             self.tr(
                                 "Browse, preview and apply a creative 3D LUT."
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
        retained_row = None
        for card in self._cards:
            if query not in f"{card.title} {card.description}".casefold():
                continue
            if category_text not in ("", self.tr("All"), card.category):
                continue
            item = QListWidgetItem(self._card_icon(card), card.title)
            item.setData(Qt.ItemDataRole.UserRole, card.key)
            item.setToolTip(card.description)
            item.setSizeHint(_LIBRARY_ITEM_SIZE)
            self.grid.addItem(item)
            if card.key == self._selected_key:
                retained_row = self.grid.count() - 1
        self.grid.setAccessibleDescription(
            self.tr("No matching tools") if self.grid.count() == 0 else ""
        )
        # Re-filtering keeps the browsed card selected so the explicit Add entry
        # and the visible hint still describe the same object. No tool request is
        # emitted here: filtering is navigation, not activation.
        self.grid.blockSignals(True)
        try:
            if retained_row is not None:
                self.grid.setCurrentRow(retained_row)
            else:
                self._selected_key = None
        finally:
            self.grid.blockSignals(False)
        self._refresh_hint()
        self._refresh_add_action()

    def _request_add(self) -> None:
        """Emit exactly one explicit add intent for the browsed card."""

        section = self._section
        key = self._selected_key
        if key is None or self._card_add_label(section, key) is None:
            return
        self.add_requested.emit(section, key)

    def _card_add_label(self, section: str, key: str) -> str | None:
        """Return the explicit add entry label for one card, if it has one.

        Only capabilities that really add an object to a legal target get an
        entry. Transitions keep their two-clip relationship and fresh handle
        admission in the existing inspector, and every browse-only card keeps
        the inspector as its single editing surface.
        """

        if section == "effects":
            return {
                "crop": self.tr("Add Crop"),
                "blur": self.tr("Add Blur"),
                "sharpen": self.tr("Add Sharpen"),
                "chroma_key": self.tr("Add Chroma Key"),
            }.get(key)
        if section == "text":
            return {
                "title": self.tr("Add title"),
                "lower_third": self.tr("Add lower third"),
                "graphic": self.tr("Add graphic"),
            }.get(key)
        return None

    def _refresh_add_action(self) -> None:
        label = (
            None
            if self._selected_key is None
            else self._card_add_label(self._section, self._selected_key)
        )
        if label is None:
            self.add_button.hide()
            return
        self.add_button.setText(label)
        self.add_button.setToolTip(label)
        self.add_button.setStatusTip(label)
        self.add_button.setAccessibleName(label)
        self.add_button.setVisible(True)

    def _open_card(self, item: QListWidgetItem) -> None:
        self._selected_key = item.data(Qt.ItemDataRole.UserRole)
        self._refresh_add_action()
        self._refresh_hint()
        self.tool_requested.emit(self._section, self._selected_key)

    def show_clip_required(self) -> None:
        self.hint.setText(self.tr("Select a video clip on the Timeline first."))

    def _card_icon(self, card: _LibraryCard) -> QIcon:
        """Draw one 16:9 tool frame using only application palette colours.

        The illustration describes what the tool does to a frame; it is not a
        catalogue thumbnail and it never pretends to be a rendered preview of
        the user's own media.
        """

        scale = 2
        image = QPixmap(
            _LIBRARY_CARD_THUMBNAIL.width() * scale,
            _LIBRARY_CARD_THUMBNAIL.height() * scale,
        )
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = self.palette().color(QPalette.ColorRole.Highlight)
        text = self.palette().color(QPalette.ColorRole.Text)
        muted = self.palette().color(QPalette.ColorRole.Mid)
        width = image.width()
        height = image.height()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent.darker(300))
        painter.drawRoundedRect(0, 0, width, height, 6, 6)
        # A quiet horizon inside the frame reads as "a picture", so each tool
        # glyph sits on something recognisable as a frame.
        painter.setBrush(accent.darker(190))
        painter.drawRect(0, height // 2, width, height // 2)
        painter.setPen(QPen(accent, 2 * scale))
        if card.key == "fade_from_color":
            painter.setBrush(text)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRect(0, 0, width // 2, height)
        elif card.key == "fade_to_color":
            painter.setBrush(text)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRect(width // 2, 0, width // 2, height)
        elif card.key == "cross_dissolve":
            painter.setBrush(accent)
            painter.setPen(Qt.PenStyle.NoPen)
            for index, alpha in enumerate((60, 120, 180, 235)):
                accent.setAlpha(alpha)
                painter.setBrush(accent)
                band = width // 8
                painter.drawRect(
                    width // 2 - band * 2 + index * band, 0, band, height,
                )
        elif card.key in ("title", "lower_third", "edit", "srt"):
            painter.setPen(QPen(text, 3 * scale))
            painter.drawLine(18 * scale, 26 * scale, (width - 18 * scale), 26 * scale)
            painter.drawLine(
                18 * scale, 36 * scale,
                width - 34 * scale, 36 * scale,
            )
        elif card.key == "crop":
            painter.setPen(QPen(text, 2 * scale, Qt.PenStyle.DashLine))
            painter.drawRect(22 * scale, 12 * scale, width - 44 * scale, height - 24 * scale)
        elif card.key in ("blur",):
            painter.setBrush(muted)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(
                int(width * 0.30), int(height * 0.24),
                int(width * 0.40), int(height * 0.44),
            )
        elif card.key in ("sharpen", "chroma_key"):
            painter.setPen(QPen(text, 2 * scale))
            painter.drawLine(
                int(0.34 * width), int(0.70 * height),
                int(0.58 * width), int(0.30 * height),
            )
            painter.drawLine(
                int(0.58 * width), int(0.30 * height),
                int(0.70 * width), int(0.54 * height),
            )
        elif card.key in ("import", "mix"):
            painter.setPen(QPen(text, 2 * scale))
            for index, bar in enumerate((10, 20, 30, 18, 24)):
                x = int(width * 0.24) + index * 9 * scale
                painter.drawLine(
                    x, int(height * 0.5) - bar,
                    x, int(height * 0.5) + bar,
                )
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
