from __future__ import annotations

try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import (
        QLabel,
        QMainWindow,
        QMenuBar,
        QSplitter,
        QStackedWidget,
        QToolBar,
        QVBoxLayout,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from .export_panel import ExportPanel
from .preview_panel import ReferencePreviewPanel
from .timeline_view import TimelineView
from .window_close import _QtWindowCloseController


_DEFAULT_WINDOW_WIDTH = 1440
_DEFAULT_WINDOW_HEIGHT = 900
_MINIMUM_WINDOW_WIDTH = 1024
_MINIMUM_WINDOW_HEIGHT = 680
_UPPER_WORKSPACE_MINIMUM_HEIGHT = 320
_TIMELINE_MINIMUM_HEIGHT = 220
_PREVIEW_MINIMUM_WIDTH = 480
_MEDIA_EXPANDED_MINIMUM_WIDTH = 240
_MEDIA_INITIAL_EXPANDED_WIDTH = 300
_MEDIA_COLLAPSED_WIDTH = 48
_EXPORT_MINIMUM_WIDTH = 280
_EXPORT_TARGET_WIDTH = 320
_EXPORT_MAXIMUM_WIDTH = 380
_UNBOUNDED_WIDGET_WIDTH = 16_777_215


class _QtProductMediaPanelOwner:
    """Own the product shell's transient Media expanded observation."""

    def __init__(
        self,
        *,
        panel: QWidget,
        content: QWidget,
        collapsed_bar: QWidget,
        splitter: QSplitter,
    ) -> None:
        self._panel = panel
        self._content = content
        self._collapsed_bar = collapsed_bar
        self._splitter = splitter
        self._expanded = True
        self._expanded_width = _MEDIA_INITIAL_EXPANDED_WIDTH
        self._collapsed_export_width: int | None = None

    def is_expanded(self) -> bool:
        """Return the owner-held Media expanded observation."""

        return self._expanded

    def set_media_panel_expanded(self, expanded: bool) -> bool:
        """Commit one strict Media expanded observation without replacing content."""

        _require_bool(expanded, "expanded")
        if expanded is self._expanded:
            return True

        if expanded:
            self._panel.setMinimumWidth(_MEDIA_EXPANDED_MINIMUM_WIDTH)
            self._panel.setMaximumWidth(_UNBOUNDED_WIDGET_WIDTH)
            self._collapsed_bar.hide()
            self._content.show()
            self._set_panel_width(
                max(_MEDIA_EXPANDED_MINIMUM_WIDTH, self._expanded_width),
                export_width=self._collapsed_export_width,
            )
            self._collapsed_export_width = None
        else:
            self._expanded_width = self._current_expanded_width()
            self._collapsed_export_width = self._current_export_width()
            self._content.hide()
            self._collapsed_bar.show()
            self._panel.setMinimumWidth(_MEDIA_COLLAPSED_WIDTH)
            self._panel.setMaximumWidth(_MEDIA_COLLAPSED_WIDTH)
            self._set_panel_width(
                _MEDIA_COLLAPSED_WIDTH,
                export_width=self._collapsed_export_width,
            )

        self._expanded = expanded
        return True

    def _current_expanded_width(self) -> int:
        sizes = self._splitter.sizes()
        current_width = sizes[0] if len(sizes) == 3 else self._panel.width()
        return max(_MEDIA_EXPANDED_MINIMUM_WIDTH, current_width)

    def _current_export_width(self) -> int:
        sizes = self._splitter.sizes()
        return sizes[2] if len(sizes) == 3 else 0

    def _set_panel_width(
        self,
        width: int,
        *,
        export_width: int | None = None,
    ) -> None:
        sizes = self._splitter.sizes()
        total_width = max(sum(sizes), self._splitter.width(), width + 1)
        current_export_width = sizes[2] if len(sizes) == 3 else 0
        target_export_width = (
            current_export_width if export_width is None else export_width
        )
        preview_width = max(total_width - width - target_export_width, 1)
        self._splitter.setSizes([width, preview_width, target_export_width])


class _QtProductExportPanelOwner:
    """Own the product shell's transient Export-slot visibility observation."""

    def __init__(
        self,
        *,
        slot: QWidget,
        panel: ExportPanel,
        splitter: QSplitter,
    ) -> None:
        self._slot = slot
        self._panel = panel
        self._splitter = splitter
        self._visible = False
        self._visible_width = _EXPORT_TARGET_WIDTH

    def is_visible(self) -> bool:
        """Return the owner-held Export-slot visibility observation."""

        return self._visible

    def set_export_panel_visible(self, visible: bool) -> bool:
        """Commit one strict Export-slot observation without replacing its panel."""

        _require_bool(visible, "visible")
        if visible is self._visible:
            return True

        sizes = self._splitter.sizes()
        total_width = max(sum(sizes), self._splitter.width(), _EXPORT_TARGET_WIDTH + 1)
        media_width = sizes[0] if len(sizes) == 3 else 0
        if visible:
            self._slot.show()
            export_width = self._visible_width
            preview_width = max(total_width - media_width - export_width, 1)
            self._splitter.setSizes(
                [media_width, preview_width, export_width]
            )
        else:
            self._visible_width = self._current_visible_width()
            self._slot.hide()
            preview_width = max(total_width - media_width, 1)
            self._splitter.setSizes([media_width, preview_width, 0])

        self._visible = visible
        return True

    def _current_visible_width(self) -> int:
        sizes = self._splitter.sizes()
        current_width = sizes[2] if len(sizes) == 3 else self._slot.width()
        return min(
            _EXPORT_MAXIMUM_WIDTH,
            max(_EXPORT_MINIMUM_WIDTH, current_width),
        )


class _QtProductShellWindow(QMainWindow):
    """Private Widgets shell that owns only product-window structure and seams."""

    def __init__(
        self,
        *,
        reference_preview_panel: ReferencePreviewPanel,
        timeline_view: TimelineView,
        export_panel: ExportPanel,
    ) -> None:
        if not isinstance(reference_preview_panel, ReferencePreviewPanel):
            raise TypeError("reference_preview_panel must be a ReferencePreviewPanel")
        if not isinstance(timeline_view, TimelineView):
            raise TypeError("timeline_view must be a TimelineView")
        if not isinstance(export_panel, ExportPanel):
            raise TypeError("export_panel must be an ExportPanel")

        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setMinimumSize(_MINIMUM_WINDOW_WIDTH, _MINIMUM_WINDOW_HEIGHT)
        self.resize(_DEFAULT_WINDOW_WIDTH, _DEFAULT_WINDOW_HEIGHT)

        self._reference_preview_panel = reference_preview_panel
        self._timeline_view = timeline_view
        self._export_panel = export_panel
        self._close_controller: _QtWindowCloseController | None = None

        self._menu_bar_host = self.menuBar()
        self._global_toolbar_host = QToolBar(self)
        self._global_toolbar_host.setMovable(False)
        self._global_toolbar_host.setFloatable(False)
        self._global_toolbar_host.setAllowedAreas(Qt.ToolBarArea.TopToolBarArea)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self._global_toolbar_host)
        self._status_bar_host = self.statusBar()

        self._central_page_host = QStackedWidget(self)
        self._welcome_page = _create_welcome_page()
        self._editor_page = QWidget(self._central_page_host)
        self._editor_page.setObjectName("movix-product-editor-page")
        self._build_editor_page()
        self._central_page_host.addWidget(self._welcome_page)
        self._central_page_host.addWidget(self._editor_page)
        self.setCentralWidget(self._central_page_host)

        self._media_panel_owner = _QtProductMediaPanelOwner(
            panel=self._media_panel,
            content=self._media_content,
            collapsed_bar=self._media_collapsed_bar,
            splitter=self._upper_workspace_splitter,
        )
        self._export_panel_owner = _QtProductExportPanelOwner(
            slot=self._auxiliary_export_slot,
            panel=export_panel,
            splitter=self._upper_workspace_splitter,
        )

        self._auxiliary_export_slot.hide()
        self._upper_workspace_splitter.setSizes(
            [_MEDIA_INITIAL_EXPANDED_WIDTH, 1134, 0]
        )
        self._vertical_splitter.setSizes([504, 396])
        self.show_welcome_page()

    def show_welcome_page(self) -> None:
        """Switch only the central host to the static Welcome page."""

        self._central_page_host.setCurrentWidget(self._welcome_page)

    def show_editor_page(self) -> None:
        """Switch only the central host to the static Editor page."""

        self._central_page_host.setCurrentWidget(self._editor_page)

    def is_welcome_page_active(self) -> bool:
        """Return whether the central host currently shows Welcome."""

        return self._central_page_host.currentWidget() is self._welcome_page

    def is_editor_page_active(self) -> bool:
        """Return whether the central host currently shows Editor."""

        return self._central_page_host.currentWidget() is self._editor_page

    def _command_surface_hosts(self) -> tuple[QMenuBar, QToolBar]:
        """Return the fixed menu and global-toolbar hosts for private assembly."""

        return self._menu_bar_host, self._global_toolbar_host

    def bind_close_controller(
        self,
        controller: _QtWindowCloseController,
    ) -> None:
        """Bind the exact preconstructed close controller once before showing."""

        if not isinstance(controller, _QtWindowCloseController):
            raise TypeError("controller must be a _QtWindowCloseController")
        if self._close_controller is not None:
            raise RuntimeError("close controller is already bound")
        if controller.is_bound_to(self) is not True:
            raise ValueError("controller must be bound to this window")
        self._close_controller = controller

    def closeEvent(self, event: QCloseEvent) -> None:
        controller = self._close_controller
        if controller is None:
            event.ignore()
            raise RuntimeError("close controller must be bound before closeEvent")
        controller.handle_close_event(self, event)

    def _build_editor_page(self) -> None:
        editor_layout = QVBoxLayout(self._editor_page)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)

        self._vertical_splitter = QSplitter(Qt.Orientation.Vertical, self._editor_page)
        self._vertical_splitter.setChildrenCollapsible(False)
        self._vertical_splitter.setHandleWidth(6)

        self._upper_workspace = QWidget(self._vertical_splitter)
        self._upper_workspace.setMinimumHeight(_UPPER_WORKSPACE_MINIMUM_HEIGHT)
        upper_layout = QVBoxLayout(self._upper_workspace)
        upper_layout.setContentsMargins(0, 0, 0, 0)
        upper_layout.setSpacing(0)

        self._upper_workspace_splitter = QSplitter(
            Qt.Orientation.Horizontal,
            self._upper_workspace,
        )
        self._upper_workspace_splitter.setChildrenCollapsible(False)
        self._upper_workspace_splitter.setHandleWidth(6)

        self._media_panel = QWidget(self._upper_workspace_splitter)
        self._media_panel.setObjectName("movix-product-media-panel")
        self._media_panel.setMinimumWidth(_MEDIA_EXPANDED_MINIMUM_WIDTH)
        media_layout = QVBoxLayout(self._media_panel)
        media_layout.setContentsMargins(8, 8, 8, 8)
        self._media_collapsed_bar = QLabel("Media", self._media_panel)
        self._media_collapsed_bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._media_collapsed_bar.hide()
        self._media_content = _create_media_content(self._media_panel)
        media_layout.addWidget(self._media_collapsed_bar)
        media_layout.addWidget(self._media_content)

        self._reference_preview_panel.setMinimumWidth(_PREVIEW_MINIMUM_WIDTH)
        self._auxiliary_export_slot = QWidget(self._upper_workspace_splitter)
        self._auxiliary_export_slot.setObjectName("movix-product-auxiliary-export-slot")
        self._auxiliary_export_slot.setMinimumWidth(_EXPORT_MINIMUM_WIDTH)
        self._auxiliary_export_slot.setMaximumWidth(_EXPORT_MAXIMUM_WIDTH)
        export_layout = QVBoxLayout(self._auxiliary_export_slot)
        export_layout.setContentsMargins(0, 0, 0, 0)
        export_layout.setSpacing(0)
        self._export_panel.setMinimumSize(0, 0)
        export_layout.addWidget(self._export_panel)

        self._upper_workspace_splitter.addWidget(self._media_panel)
        self._upper_workspace_splitter.addWidget(self._reference_preview_panel)
        self._upper_workspace_splitter.addWidget(self._auxiliary_export_slot)
        self._upper_workspace_splitter.setCollapsible(1, False)
        upper_layout.addWidget(self._upper_workspace_splitter)

        self._timeline_view.setMinimumHeight(_TIMELINE_MINIMUM_HEIGHT)
        self._vertical_splitter.addWidget(self._upper_workspace)
        self._vertical_splitter.addWidget(self._timeline_view)
        self._vertical_splitter.setCollapsible(0, False)
        self._vertical_splitter.setCollapsible(1, False)
        editor_layout.addWidget(self._vertical_splitter)


def _create_welcome_page() -> QWidget:
    page = QWidget()
    page.setObjectName("movix-product-welcome-page")
    layout = QVBoxLayout(page)
    layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title = QLabel("Movix", page)
    title.setAlignment(Qt.AlignmentFlag.AlignCenter)
    description = QLabel("新建或打开工程后进入编辑器。", page)
    description.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(title)
    layout.addWidget(description)
    return page


def _create_media_content(parent: QWidget) -> QWidget:
    content = QWidget(parent)
    content.setObjectName("movix-product-media-content")
    layout = QVBoxLayout(content)
    title = QLabel("Media", content)
    description = QLabel("素材区将在后续批次接入。", content)
    description.setWordWrap(True)
    layout.addWidget(title)
    layout.addWidget(description)
    layout.addStretch(1)
    return content


def _require_bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise TypeError(f"{field} must be a bool")
    return value
