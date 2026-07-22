from __future__ import annotations

import importlib.util
import inspect
import os
from pathlib import Path
from typing import Any

import pytest

import movix.app as app


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


class _RecordingExitRequestPort:
    def __init__(self) -> None:
        self.calls = 0

    def request_application_exit(self) -> None:
        self.calls += 1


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
def make_shell(qt_app: Any) -> Any:
    from PySide6.QtCore import QCoreApplication, QEvent
    from movix.ui.qt.export_panel import ExportPanel
    from movix.ui.qt.preview_panel import ReferencePreviewPanel
    from movix.ui.qt.product_shell import _QtProductShellWindow
    from movix.ui.qt.timeline_view import TimelineView
    from movix.ui.qt.window_close import _QtWindowCloseController

    resources: list[tuple[Any, Any | None]] = []

    def create(*, bind_close_controller: bool = True) -> tuple[Any, ...]:
        preview = ReferencePreviewPanel()
        timeline = TimelineView()
        export = ExportPanel()
        window = _QtProductShellWindow(
            reference_preview_panel=preview,
            timeline_view=timeline,
            export_panel=export,
        )
        controller: Any | None = None
        exit_request_port = _RecordingExitRequestPort()
        if bind_close_controller:
            controller = _QtWindowCloseController(
                window=window,
                exit_request_port=exit_request_port,
            )
            window.bind_close_controller(controller)
        resources.append((window, controller))
        return window, preview, timeline, export, controller, exit_request_port

    try:
        yield create
    finally:
        for window, controller in reversed(resources):
            if controller is not None:
                controller.close()
            try:
                window.hide()
                window.deleteLater()
            except RuntimeError:
                pass
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qt_app.processEvents()


def _show_editor(window: Any, qt_app: Any) -> None:
    window.show()
    window.show_editor_page()
    qt_app.processEvents()


def test_product_shell_is_private_qmainwindow_with_locked_window_sizes(
    make_shell: Any,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMainWindow

    window, _preview, _timeline, _export, _controller, _exit_port = make_shell()

    assert isinstance(window, QMainWindow)
    assert window.size().width() == 1440
    assert window.size().height() == 900
    assert window.minimumSize().width() == 1024
    assert window.minimumSize().height() == 680
    assert not window.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    assert window._menu_bar_host is window.menuBar()
    assert window._global_toolbar_host.actions() == []
    assert window._command_surface_hosts() == (
        window._menu_bar_host,
        window._global_toolbar_host,
    )
    assert window._global_toolbar_host.isMovable() is False
    assert window._global_toolbar_host.isFloatable() is False
    assert (
        window._global_toolbar_host.allowedAreas()
        == Qt.ToolBarArea.TopToolBarArea
    )
    assert window._status_bar_host is window.statusBar()


def test_central_page_host_starts_on_welcome_and_page_seams_are_idempotent(
    make_shell: Any,
) -> None:
    from PySide6.QtWidgets import QStackedWidget

    window, preview, timeline, export, _controller, _exit_port = make_shell()

    assert isinstance(window._central_page_host, QStackedWidget)
    assert window._central_page_host.count() == 2
    assert window._central_page_host.widget(0) is window._welcome_page
    assert window._central_page_host.widget(1) is window._editor_page
    assert window.is_welcome_page_active() is True
    assert window.is_editor_page_active() is False
    assert window._media_panel_owner.is_expanded() is True
    assert window._export_panel_owner.is_visible() is False

    window.show_welcome_page()
    window.show_welcome_page()
    assert window.is_welcome_page_active() is True
    assert window._media_panel_owner.is_expanded() is True
    assert window._export_panel_owner.is_visible() is False

    window.show_editor_page()
    window.show_editor_page()
    assert window.is_welcome_page_active() is False
    assert window.is_editor_page_active() is True
    assert window._reference_preview_panel is preview
    assert window._timeline_view is timeline
    assert window._export_panel is export


def test_injected_widgets_are_reused_in_editor_parent_hierarchy(
    make_shell: Any,
) -> None:
    window, preview, timeline, export, _controller, _exit_port = make_shell()

    assert preview.parentWidget() is window._upper_workspace_splitter
    assert timeline.parentWidget() is window._vertical_splitter
    assert export.parentWidget() is window._auxiliary_export_slot
    assert window._upper_workspace_splitter.indexOf(preview) == 1
    assert window._vertical_splitter.indexOf(timeline) == 1
    assert window._auxiliary_export_slot.layout().itemAt(0).widget() is export

    window.show_editor_page()
    window.show_welcome_page()
    window.show_editor_page()
    assert preview.parentWidget() is window._upper_workspace_splitter
    assert timeline.parentWidget() is window._vertical_splitter
    assert export.parentWidget() is window._auxiliary_export_slot


def test_editor_splitter_hierarchy_keeps_preview_and_timeline_noncollapsible(
    make_shell: Any,
    qt_app: Any,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDockWidget, QSplitter

    window, _preview, timeline, _export, _controller, _exit_port = make_shell()
    _show_editor(window, qt_app)

    assert isinstance(window._vertical_splitter, QSplitter)
    assert window._vertical_splitter.orientation() is Qt.Orientation.Vertical
    assert window._upper_workspace.parentWidget() is window._vertical_splitter
    assert window._upper_workspace_splitter.parentWidget() is window._upper_workspace
    assert window._upper_workspace_splitter.orientation() is Qt.Orientation.Horizontal
    assert window._vertical_splitter.childrenCollapsible() is False
    assert window._vertical_splitter.isCollapsible(0) is False
    assert window._vertical_splitter.isCollapsible(1) is False
    assert window._upper_workspace_splitter.childrenCollapsible() is False
    assert window._upper_workspace_splitter.isCollapsible(1) is False
    assert window._upper_workspace.minimumHeight() >= 320
    assert timeline.minimumHeight() >= 220
    assert window._reference_preview_panel.minimumWidth() >= 480
    vertical_sizes = window._vertical_splitter.sizes()
    assert vertical_sizes[0] > 0
    assert vertical_sizes[1] > 0
    assert abs((vertical_sizes[0] / sum(vertical_sizes)) - 0.56) < 0.08
    assert window.findChildren(QDockWidget) == []


def test_media_owner_collapses_to_a_nonzero_sidebar_without_destroying_content(
    make_shell: Any,
    qt_app: Any,
) -> None:
    window, _preview, _timeline, export, _controller, _exit_port = make_shell()
    _show_editor(window, qt_app)
    owner = window._media_panel_owner
    content = window._media_content
    splitter = window._upper_workspace_splitter

    assert owner.is_expanded() is True
    initial_sizes = splitter.sizes()
    assert 280 <= initial_sizes[0] <= 320
    export_owner = window._export_panel_owner
    assert export_owner.set_export_panel_visible(True) is True
    qt_app.processEvents()
    shown_sizes = splitter.sizes()
    splitter.setSizes(
        [shown_sizes[0], max(sum(shown_sizes) - shown_sizes[0] - 350, 1), 350]
    )
    qt_app.processEvents()
    export_width = splitter.sizes()[2]
    assert export_width == 350

    current_sizes = splitter.sizes()
    splitter.setSizes(
        [310, max(sum(current_sizes) - 310 - export_width, 1), export_width]
    )
    qt_app.processEvents()
    expanded_sizes = splitter.sizes()
    expanded_width = expanded_sizes[0]
    assert expanded_width == 310
    assert expanded_sizes[2] == export_width

    assert owner.set_media_panel_expanded(False) is True
    qt_app.processEvents()
    collapsed_sizes = splitter.sizes()
    assert owner.is_expanded() is False
    assert owner._expanded_width == expanded_width
    assert collapsed_sizes[0] == 48
    assert abs(collapsed_sizes[2] - export_width) <= 3
    assert collapsed_sizes[1] > expanded_sizes[1]
    assert export_owner.is_visible() is True
    assert window._media_panel.minimumWidth() == 48
    assert window._media_panel.maximumWidth() == 48
    assert content.parentWidget() is window._media_panel
    assert content.isHidden() is True
    assert window._media_collapsed_bar.isHidden() is False
    assert owner.set_media_panel_expanded(False) is True

    assert owner.set_media_panel_expanded(True) is True
    qt_app.processEvents()
    restored_sizes = splitter.sizes()
    assert owner.is_expanded() is True
    assert window._media_panel.minimumWidth() == 240
    assert abs(restored_sizes[0] - expanded_width) <= 3
    assert abs(restored_sizes[2] - export_width) <= 3
    assert restored_sizes[1] < collapsed_sizes[1]
    assert content.parentWidget() is window._media_panel
    assert content.isHidden() is False
    assert window._media_collapsed_bar.isHidden() is True
    assert owner.set_media_panel_expanded(True) is True


@pytest.mark.parametrize("value", (None, 0, 1, "true"))
def test_media_owner_requires_strict_bool(make_shell: Any, value: object) -> None:
    window, _preview, _timeline, _export, _controller, _exit_port = make_shell()

    with pytest.raises(TypeError, match="expanded must be a bool"):
        window._media_panel_owner.set_media_panel_expanded(value)

    assert window._media_panel_owner.is_expanded() is True


def test_export_owner_hides_slot_at_zero_width_and_reuses_same_panel(
    make_shell: Any,
    qt_app: Any,
) -> None:
    window, _preview, _timeline, export, _controller, _exit_port = make_shell()
    _show_editor(window, qt_app)
    owner = window._export_panel_owner
    progress = export._progress
    progress.setValue(321)

    assert owner.is_visible() is False
    assert window._auxiliary_export_slot.isHidden() is True
    assert window._upper_workspace_splitter.sizes()[2] == 0

    assert owner.set_export_panel_visible(True) is True
    qt_app.processEvents()
    assert owner.is_visible() is True
    assert window._auxiliary_export_slot.isHidden() is False
    initial_export_width = window._upper_workspace_splitter.sizes()[2]
    assert 280 <= initial_export_width <= 380
    assert abs(initial_export_width - 320) <= 20
    assert export.maximumWidth() > 320
    splitter_sizes = window._upper_workspace_splitter.sizes()
    window._upper_workspace_splitter.setSizes(
        [splitter_sizes[0], max(sum(splitter_sizes) - splitter_sizes[0] - 350, 1), 350]
    )
    qt_app.processEvents()
    adjusted_export_width = window._upper_workspace_splitter.sizes()[2]
    assert adjusted_export_width == 350
    assert export.parentWidget() is window._auxiliary_export_slot
    assert progress.value() == 321
    assert owner.set_export_panel_visible(True) is True

    assert owner.set_export_panel_visible(False) is True
    qt_app.processEvents()
    assert owner.is_visible() is False
    assert owner._visible_width == adjusted_export_width
    assert window._auxiliary_export_slot.isHidden() is True
    assert window._upper_workspace_splitter.sizes()[2] == 0
    assert export.parentWidget() is window._auxiliary_export_slot
    assert progress.value() == 321
    assert owner.set_export_panel_visible(False) is True
    assert owner.set_export_panel_visible(True) is True
    qt_app.processEvents()
    assert (
        abs(window._upper_workspace_splitter.sizes()[2] - adjusted_export_width)
        <= 3
    )
    assert owner.set_export_panel_visible(True) is True


@pytest.mark.parametrize("value", (None, 0, 1, "true"))
def test_export_owner_requires_strict_bool(make_shell: Any, value: object) -> None:
    window, _preview, _timeline, _export, _controller, _exit_port = make_shell()

    with pytest.raises(TypeError, match="visible must be a bool"):
        window._export_panel_owner.set_export_panel_visible(value)

    assert window._export_panel_owner.is_visible() is False


def test_window_does_not_implement_narrow_panel_owner_protocol_methods(
    make_shell: Any,
) -> None:
    window, _preview, _timeline, _export, _controller, _exit_port = make_shell()

    assert not hasattr(window, "set_media_panel_expanded")
    assert not hasattr(window, "set_export_panel_visible")


def test_injected_widget_types_are_checked_before_window_construction() -> None:
    from movix.ui.qt.export_panel import ExportPanel
    from movix.ui.qt.preview_panel import ReferencePreviewPanel
    from movix.ui.qt.product_shell import _QtProductShellWindow
    from movix.ui.qt.timeline_view import TimelineView

    with pytest.raises(TypeError, match="reference_preview_panel"):
        _QtProductShellWindow(
            reference_preview_panel=object(),
            timeline_view=TimelineView(),
            export_panel=ExportPanel(),
        )
    with pytest.raises(TypeError, match="timeline_view"):
        _QtProductShellWindow(
            reference_preview_panel=ReferencePreviewPanel(),
            timeline_view=object(),
            export_panel=ExportPanel(),
        )
    with pytest.raises(TypeError, match="export_panel"):
        _QtProductShellWindow(
            reference_preview_panel=ReferencePreviewPanel(),
            timeline_view=TimelineView(),
            export_panel=object(),
        )


def test_unbound_close_event_ignores_then_raises_without_exit_request(
    make_shell: Any,
) -> None:
    from PySide6.QtGui import QCloseEvent

    window, _preview, _timeline, _export, controller, exit_request_port = make_shell(
        bind_close_controller=False
    )
    event = QCloseEvent()

    assert controller is None
    with pytest.raises(RuntimeError, match="close controller must be bound"):
        window.closeEvent(event)
    assert event.isAccepted() is False
    assert exit_request_port.calls == 0


def test_close_controller_bind_requires_exact_window_and_is_one_shot(
    make_shell: Any,
) -> None:
    from PySide6.QtWidgets import QMainWindow
    from movix.ui.qt.window_close import _QtWindowCloseController

    window, _preview, _timeline, _export, controller, _exit_request_port = make_shell(
        bind_close_controller=False
    )
    other_window = QMainWindow()
    other_exit_port = _RecordingExitRequestPort()
    other_controller = _QtWindowCloseController(
        window=other_window,
        exit_request_port=other_exit_port,
    )
    correct_controller: Any | None = None
    try:
        with pytest.raises(ValueError, match="bound to this window"):
            window.bind_close_controller(other_controller)
        assert window._close_controller is None
        assert other_controller.is_bound_to(window) is False
        assert other_exit_port.calls == 0

        correct_controller = _QtWindowCloseController(
            window=window,
            exit_request_port=_RecordingExitRequestPort(),
        )
        window.bind_close_controller(correct_controller)
        assert window._close_controller is correct_controller
        with pytest.raises(RuntimeError, match="already bound"):
            window.bind_close_controller(correct_controller)
        with pytest.raises(TypeError, match="_QtWindowCloseController"):
            window.bind_close_controller(object())
    finally:
        if correct_controller is not None:
            correct_controller.close()
        other_controller.close()
        other_window.deleteLater()


def test_bound_close_event_delegates_once_to_existing_controller(
    qt_app: Any,
) -> None:
    from PySide6.QtGui import QCloseEvent
    from movix.ui.qt.export_panel import ExportPanel
    from movix.ui.qt.preview_panel import ReferencePreviewPanel
    from movix.ui.qt.product_shell import _QtProductShellWindow
    from movix.ui.qt.timeline_view import TimelineView
    from movix.ui.qt.window_close import _QtWindowCloseController

    class _RecordingController(_QtWindowCloseController):
        def __init__(self, **arguments: object) -> None:
            super().__init__(**arguments)  # type: ignore[arg-type]
            self.events: list[tuple[object, object]] = []

        def handle_close_event(self, window: object, event: object) -> None:
            self.events.append((window, event))
            super().handle_close_event(window, event)  # type: ignore[arg-type]

    window = _QtProductShellWindow(
        reference_preview_panel=ReferencePreviewPanel(),
        timeline_view=TimelineView(),
        export_panel=ExportPanel(),
    )
    exit_request_port = _RecordingExitRequestPort()
    controller = _RecordingController(
        window=window,
        exit_request_port=exit_request_port,
    )
    window.bind_close_controller(controller)
    try:
        event = QCloseEvent()
        window.closeEvent(event)
        assert controller.events == [(window, event)]
        assert event.isAccepted() is False
        assert exit_request_port.calls == 1
    finally:
        controller.close()
        window.hide()
        window.deleteLater()
        qt_app.processEvents()


def test_terminal_capability_closes_bound_shell_without_ordinary_exit(
    make_shell: Any,
    qt_app: Any,
) -> None:
    from PySide6.QtCore import Qt

    window, _preview, _timeline, _export, controller, exit_request_port = make_shell()
    _show_editor(window, qt_app)

    assert controller.request_terminal_close() is True
    assert exit_request_port.calls == 0
    assert window.isVisible() is False
    assert not window.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)


def test_product_shell_stays_private_and_has_no_forbidden_dependencies() -> None:
    import movix.ui.qt as qt
    import movix.ui.qt.product_shell as product_shell

    source = Path(product_shell.__file__).read_text(encoding="utf-8")

    assert len(app.__all__) == len(set(app.__all__)) == 105
    assert len(qt.__all__) == len(set(qt.__all__)) == 20
    for private_name in (
        "_QtProductShellWindow",
        "_QtProductMediaPanelOwner",
        "_QtProductExportPanelOwner",
    ):
        assert private_name not in app.__all__
        assert private_name not in qt.__all__
        assert not hasattr(qt, private_name)
        assert hasattr(product_shell, private_name)
    for forbidden in (
        "QDockWidget",
        "QAction",
        "QTimer",
        "QThread",
        "processEvents",
        "CommandRouter",
        "DocumentSession",
        "QtExportController",
        "QtAVPreviewController",
        "PyAV",
        "QApplication.quit",
        "wait_for_terminal",
        ".dispatch(",
        "continue_pending",
        "QSettings",
    ):
        assert forbidden not in source
    assert "class _QtProductShellWindow" in source
    assert "class _QtProductMediaPanelOwner" in source
    assert "class _QtProductExportPanelOwner" in source
    assert inspect.getsource(product_shell._QtProductShellWindow.closeEvent).count(
        "handle_close_event"
    ) == 1
