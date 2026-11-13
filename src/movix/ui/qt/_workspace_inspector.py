"""Per-tab presentation of independent property editors.

This widget owns navigation only. Selection, drafts, admission and commands
remain with the existing editors and Workspace owners.

The category rail follows the current object: the Workspace projects exactly
one selection context and only the property families that really apply to that
object stay reachable. Nothing here reads or writes a Project, and the context
never becomes a second selection source.
"""

from PySide6.QtCore import QEvent, QSize, Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

# Selection contexts the Workspace may project onto one Inspector.
_EMPTY = "empty"
_MULTI = "multi"
_VIDEO = "video"
_AUDIO = "audio"

# Property families that exist without a single selected object. Program
# settings belong to the Sequence, and transitions, captions, titles and
# scopes are reachable before any Clip is selected.
_ALWAYS_AVAILABLE = (
    "program",
    "transitions",
    "captions",
    "text",
    "scopes",
    "record",
)
# Families that only describe one selected video Clip.
_VIDEO_ONLY = ("video", "keyframes", "effects", "color")
# Families that only describe one selected Clip's own mix.
_AUDIO_ONLY = ("audio",)

_AVAILABILITY = {
    _EMPTY: _ALWAYS_AVAILABLE,
    _MULTI: _ALWAYS_AVAILABLE,
    _VIDEO: _ALWAYS_AVAILABLE + _VIDEO_ONLY + _AUDIO_ONLY,
    _AUDIO: _ALWAYS_AVAILABLE + _AUDIO_ONLY,
}


class _WorkspaceInspector(QWidget):
    """Show one property family at a time, with an object-scoped chooser."""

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
        layout.setSpacing(0)
        self._titles = {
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
            "record": self.tr("Voiceover"),
        }
        self._short_titles = {
            "program": self.tr("Program"),
            "video": self.tr("Video"),
            "keyframes": self.tr("Keys"),
            "effects": self.tr("Effects"),
            "color": self.tr("Color"),
            "audio": self.tr("Audio"),
            "transitions": self.tr("Transitions"),
            "captions": self.tr("Captions"),
            "text": self.tr("Titles"),
            "scopes": self.tr("Scopes"),
            "record": self.tr("Voice"),
        }
        self.buttons: dict[str, QToolButton] = {}
        self.navigation = QScrollArea(self)
        self.navigation.setObjectName("movix-inspector-navigation")
        self.navigation.setWidgetResizable(True)
        self.navigation.setFixedHeight(32)
        self.navigation.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.navigation.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.navigation.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.rail = QWidget(self.navigation)
        self.rail.setObjectName("movix-inspector-rail")
        rail_layout = QHBoxLayout(self.rail)
        rail_layout.setContentsMargins(6, 0, 6, 0)
        rail_layout.setSpacing(2)
        self.stack = QStackedWidget(self)
        self.stack.setObjectName("movix-inspector-pages")
        self._pages: dict[str, QScrollArea] = {}
        self._empty_labels: dict[QWidget, QLabel] = {}
        self._available: tuple[str, ...] = tuple(self._titles)
        self._contextual: set[str] = set()
        for key, title in self._titles.items():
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
            button = QToolButton(self.rail)
            button.setObjectName(f"movix-inspector-category-{key}")
            button.setProperty("inspectorCategory", True)
            button.setText(self._short_titles[key])
            button.setAccessibleName(title)
            button.setToolTip(title)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setMinimumSize(0, 28)
            button.setIconSize(QSize(0, 0))
            button.clicked.connect(
                lambda _checked=False, target=key: self.show_page(target)
            )
            rail_layout.addWidget(button)
            self.buttons[key] = button
        rail_layout.addStretch(1)
        self.navigation.setWidget(self.rail)
        layout.addWidget(self.navigation)
        self.context_label = QLabel("", self)
        self.context_label.setObjectName("movix-inspector-context")
        self.context_label.setWordWrap(True)
        self.context_label.setVisible(False)
        layout.addWidget(self.context_label)
        layout.addWidget(self.stack, 1)
        self._context = _EMPTY
        self._selection_count = 0
        self.show_page("program")

    def current_page(self) -> str:
        """Return the category whose page the Inspector currently shows."""

        for key, button in self.buttons.items():
            if button.isChecked():
                return key
        return tuple(self._titles)[self.stack.currentIndex()]

    def available_pages(self) -> tuple[str, ...]:
        """Return the categories the current object context really offers."""

        return self._available

    def object_context(self) -> str:
        """Return the object-context token last projected into this Inspector.

        Read-only: the context is navigation state derived from the accepted
        selection, never a second selection owner. A background refresh uses it
        to tell a context that was derived from a selected Clip (and may have
        gone stale) from one the user opened without any selection.
        """

        return self._context

    def category_button(self, key: str) -> QToolButton | None:
        """Return the real navigation control for one category, if present."""

        return self.buttons.get(key)

    def set_context(self, selection: str, count: int = 0) -> None:
        """Project one object selection onto the visible category set.

        The context is navigation state only: switching object never edits the
        Project, and every editor keeps its own draft and admission rules.
        """

        if selection not in _AVAILABILITY:
            selection = _EMPTY
        available = _AVAILABILITY[selection]
        self._context = selection
        self._selection_count = max(0, int(count))
        self._contextual.clear()
        self._apply_availability(available)
        self.context_label.setText(self._context_text())
        self.context_label.setVisible(bool(self.context_label.text()))
        if self.current_page() not in available:
            self.show_page(_fallback_page(available))

    def _apply_availability(self, available: tuple[str, ...]) -> None:
        self._available = available
        for key, button in self.buttons.items():
            button.setVisible(key in available or key in self._contextual)
            unavailable = key in self._contextual and key not in available
            if button.property("inspectorUnavailable") != unavailable:
                button.setProperty("inspectorUnavailable", unavailable)
                button.style().unpolish(button)
                button.style().polish(button)
            button.setToolTip(
                self._unavailable_hint() if unavailable else self._titles[key]
            )

    def _unavailable_hint(self) -> str:
        if self._context == _MULTI:
            return self.tr("Select a single Clip to edit object properties.")
        return self.tr("This property family needs one selected video Clip.")

    def _context_text(self) -> str:
        if self._context == _EMPTY:
            return self.tr(
                "No object selected: program, transition, caption, title and "
                "scope settings remain available."
            )
        if self._context == _MULTI:
            return self.tr(
                "{count} Clips selected: object properties need a single "
                "selection."
            ).format(count=self._selection_count)
        if self._context == _AUDIO:
            return self.tr(
                "Audio Clip selected: video, keyframe, effect and color "
                "properties need a video Clip."
            )
        return ""

    def show_page(self, key: str) -> bool:
        """Select one category; a request outside the context is explicit.

        The Workspace and the feature library may send the user to a family the
        current object does not own. That category then stays visible but is
        marked unavailable instead of silently doing nothing or hiding the
        request, and the page keeps its own empty-state message.
        """

        page = self._pages.get(key)
        button = self.buttons.get(key)
        if page is None or button is None:
            return False
        if key not in self._available and key not in self._contextual:
            self._contextual.add(key)
            self._apply_availability(self._available)
        button.setChecked(True)
        self.stack.setCurrentWidget(page)
        self.navigation.ensureWidgetVisible(button)
        return True

    def reveal(self, widget: QWidget) -> None:
        """Navigate to the editor containing a requested focus target."""
        for key, page in self._pages.items():
            if page is widget or page.isAncestorOf(widget):
                self.show_page(key)
                page.ensureWidgetVisible(widget, 0, 24)
                return

    def eventFilter(self, watched: QWidget, event: QEvent) -> bool:
        empty = self._empty_labels.get(watched)
        if empty is not None and event.type() in (
            QEvent.Type.ShowToParent, QEvent.Type.HideToParent,
        ):
            empty.setVisible(watched.isHidden())
        return super().eventFilter(watched, event)


def _fallback_page(available: tuple[str, ...]) -> str:
    """Return the neutral page a new object context falls back to."""

    if "audio" in available and "video" not in available:
        return "audio"
    return "program"
