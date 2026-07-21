from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
from typing import Any

import pytest

from movix.app._command_context import _CommandContextProvider
from movix.app.document_session import DocumentSession, OpenProjectRequest
from movix.app.project_storage_fakes import FakeProjectStorage
from movix.ui.viewmodel import TimelineViewModel

from tests.core.support import make_linked_av_scenario


PYSIDE6_AVAILABLE = importlib.util.find_spec("PySide6") is not None
pytestmark = pytest.mark.skipif(
    not PYSIDE6_AVAILABLE,
    reason="PySide6 is not installed",
)


class _ObservationValues:
    def __init__(self) -> None:
        self.active_session_id: object = "session-1"
        self.modal_active: object = False
        self.media_panel_visible: object = False
        self.export_panel_visible: object = False
        self.theme_light_active: object = True
        self.canvas_preset_selected: object = False
        self.calls: dict[str, int] = {
            "active_session_id": 0,
            "modal_active": 0,
            "media_panel_visible": 0,
            "export_panel_visible": 0,
            "theme_light_active": 0,
            "canvas_preset_selected": 0,
        }

    def read_active_session_id(self) -> object:
        self.calls["active_session_id"] += 1
        return self.active_session_id

    def read_modal_active(self) -> object:
        self.calls["modal_active"] += 1
        return self.modal_active

    def read_media_panel_visible(self) -> object:
        self.calls["media_panel_visible"] += 1
        return self.media_panel_visible

    def read_export_panel_visible(self) -> object:
        self.calls["export_panel_visible"] += 1
        return self.export_panel_visible

    def read_theme_light_active(self) -> object:
        self.calls["theme_light_active"] += 1
        return self.theme_light_active

    def read_canvas_preset_selected(self) -> object:
        self.calls["canvas_preset_selected"] += 1
        return self.canvas_preset_selected

    def reset_calls(self) -> None:
        for name in self.calls:
            self.calls[name] = 0


@pytest.fixture(scope="module")
def qt_app() -> Any:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def _make_view() -> Any:
    from movix.ui.qt import TimelineView

    scenario = make_linked_av_scenario()
    timeline = scenario.project.get_timeline("timeline-1")
    return TimelineView(TimelineViewModel.from_timeline(timeline))


def _make_adapter(view: Any, values: _ObservationValues) -> Any:
    from movix.ui.qt.command_interaction import _QtCommandInteractionAdapter

    return _QtCommandInteractionAdapter(
        timeline_view=view,
        active_session_id_provider=values.read_active_session_id,  # type: ignore[arg-type]
        modal_active_provider=values.read_modal_active,  # type: ignore[arg-type]
        media_panel_visible_provider=values.read_media_panel_visible,  # type: ignore[arg-type]
        export_panel_visible_provider=values.read_export_panel_visible,  # type: ignore[arg-type]
        theme_light_active_provider=values.read_theme_light_active,  # type: ignore[arg-type]
        canvas_preset_selected_provider=values.read_canvas_preset_selected,  # type: ignore[arg-type]
    )


def _show_widget(widget: Any, qt_app: Any) -> None:
    widget.show()
    widget.activateWindow()
    qt_app.processEvents()


def _focus(widget: Any, qt_app: Any) -> None:
    from PySide6.QtCore import Qt

    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    qt_app.processEvents()


def _clip_item(view: Any, clip_id: str) -> Any:
    return next(
        item
        for item in view.timeline_scene.items()
        if getattr(item, "clip_id", None) == clip_id
    )


def _close(adapter: Any, widget: Any, qt_app: Any) -> None:
    adapter.close()
    widget.close()
    widget.deleteLater()
    qt_app.processEvents()


def test_constructor_absorbs_existing_primary_selection_and_drag(qt_app: Any) -> None:
    from PySide6.QtWidgets import QWidget

    host = QWidget()
    view = _make_view()
    view.setParent(host)
    _show_widget(host, qt_app)
    scene = view.timeline_scene
    scene.select_clip("clip-video-left")
    clip_item = _clip_item(view, "clip-video-left")
    assert scene.handle_mouse_press(clip_item.sceneBoundingRect().center())

    values = _ObservationValues()
    adapter = _make_adapter(view, values)
    try:
        context = adapter.snapshot()

        assert context.selection.selected_clip_id == "clip-video-left"
        assert context.timeline_drag_active is True
    finally:
        scene.handle_mouse_release(clip_item.sceneBoundingRect().center())
        _close(adapter, host, qt_app)


def test_timeline_observations_project_primary_id_and_emit_only_semantic_changes(
    qt_app: Any,
) -> None:
    from PySide6.QtWidgets import QWidget

    host = QWidget()
    view = _make_view()
    view.setParent(host)
    _show_widget(host, qt_app)
    values = _ObservationValues()
    adapter = _make_adapter(view, values)
    changes: list[None] = []
    adapter.observation_changed.connect(lambda: changes.append(None))
    scene = view.timeline_scene
    clip_item = _clip_item(view, "clip-audio-left")
    try:
        scene.select_clip("clip-video-left")
        first = adapter.snapshot()
        scene.select_clip("clip-video-left")

        scene.select_clip("clip-audio-left")
        second = adapter.snapshot()
        assert scene.handle_mouse_press(clip_item.sceneBoundingRect().center())
        during_drag = adapter.snapshot()
        assert scene.handle_mouse_move(clip_item.sceneBoundingRect().center())
        assert scene.handle_mouse_release(clip_item.sceneBoundingRect().center()) is None
        after_drag = adapter.snapshot()

        assert first.selection.selected_clip_id == "clip-video-left"
        assert second.selection.selected_clip_id == "clip-audio-left"
        assert during_drag.selection.selected_clip_id == "clip-audio-left"
        assert during_drag.timeline_drag_active is True
        assert after_drag.timeline_drag_active is False
        assert len(changes) == 4
    finally:
        _close(adapter, host, qt_app)


def test_snapshot_is_fresh_and_reads_all_narrow_providers_each_time(
    qt_app: Any,
) -> None:
    from movix.app.command_state import FocusScope
    from PySide6.QtWidgets import QWidget

    host = QWidget()
    view = _make_view()
    view.setParent(host)
    _show_widget(host, qt_app)
    values = _ObservationValues()
    adapter = _make_adapter(view, values)
    try:
        values.reset_calls()
        first = adapter.snapshot()
        values.modal_active = True
        values.media_panel_visible = True
        values.export_panel_visible = True
        values.theme_light_active = False
        values.canvas_preset_selected = True
        second = adapter.snapshot()

        assert first is not second
        assert first.selection is not second.selection
        assert first.focus_scope is FocusScope.TIMELINE
        assert first.modal_active is False
        assert first.media_panel_visible is False
        assert first.export_panel_visible is False
        assert first.theme_light_active is True
        assert first.canvas_preset_selected is False
        assert second.modal_active is True
        assert second.media_panel_visible is True
        assert second.export_panel_visible is True
        assert second.theme_light_active is False
        assert second.canvas_preset_selected is True
        assert values.calls == {
            "active_session_id": 2,
            "modal_active": 2,
            "media_panel_visible": 2,
            "export_panel_visible": 2,
            "theme_light_active": 2,
            "canvas_preset_selected": 2,
        }
        assert not hasattr(adapter, "set_canvas_preset_selected")
    finally:
        _close(adapter, host, qt_app)


def test_session_correlation_invalidates_old_selection_and_drag(qt_app: Any) -> None:
    from PySide6.QtWidgets import QWidget

    host = QWidget()
    view = _make_view()
    view.setParent(host)
    _show_widget(host, qt_app)
    values = _ObservationValues()
    adapter = _make_adapter(view, values)
    scene = view.timeline_scene
    clip_item = _clip_item(view, "clip-video-left")
    try:
        scene.select_clip("clip-video-left")
        assert scene.handle_mouse_press(clip_item.sceneBoundingRect().center())
        original = adapter.snapshot()

        values.active_session_id = "session-2"
        new_session = adapter.snapshot()
        values.active_session_id = None
        no_document = adapter.snapshot()
        values.active_session_id = "session-1"
        restored_old_identity = adapter.snapshot()

        assert original.selection.selected_clip_id == "clip-video-left"
        assert original.timeline_drag_active is True
        for context in (new_session, no_document, restored_old_identity):
            assert context.selection.selected_clip_id is None
            assert context.timeline_drag_active is False
    finally:
        scene.handle_mouse_release(clip_item.sceneBoundingRect().center())
        _close(adapter, host, qt_app)


def test_registered_roots_classify_children_and_prefer_nearest_root(
    qt_app: Any,
) -> None:
    from movix.app.command_state import FocusScope
    from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

    host = QWidget()
    layout = QVBoxLayout(host)
    view = _make_view()
    preview_root = QWidget(host)
    preview_layout = QVBoxLayout(preview_root)
    preview_first = QPushButton("preview first", preview_root)
    preview_second = QPushButton("preview second", preview_root)
    preview_layout.addWidget(preview_first)
    preview_layout.addWidget(preview_second)
    nested_media_root = QWidget(preview_root)
    nested_layout = QVBoxLayout(nested_media_root)
    media_child = QPushButton("media", nested_media_root)
    nested_layout.addWidget(media_child)
    preview_layout.addWidget(nested_media_root)
    layout.addWidget(view)
    layout.addWidget(preview_root)
    _show_widget(host, qt_app)
    values = _ObservationValues()
    adapter = _make_adapter(view, values)
    adapter.register_preview_root(preview_root)
    adapter.register_media_root(nested_media_root)
    changes: list[None] = []
    adapter.observation_changed.connect(lambda: changes.append(None))
    try:
        _focus(view, qt_app)
        assert adapter.snapshot().focus_scope is FocusScope.TIMELINE

        _focus(preview_first, qt_app)
        assert adapter.snapshot().focus_scope is FocusScope.PREVIEW
        change_count = len(changes)
        _focus(preview_second, qt_app)
        assert adapter.snapshot().focus_scope is FocusScope.PREVIEW
        assert len(changes) == change_count

        _focus(media_child, qt_app)
        assert adapter.snapshot().focus_scope is FocusScope.MEDIA

        with pytest.raises(ValueError, match="multiple scopes"):
            adapter.register_media_root(preview_root)
        adapter.register_preview_root(preview_root)
    finally:
        _close(adapter, host, qt_app)


def test_text_inputs_override_registered_content_roots(qt_app: Any) -> None:
    from movix.app.command_state import FocusScope
    from PySide6.QtWidgets import (
        QComboBox,
        QLineEdit,
        QPlainTextEdit,
        QSpinBox,
        QTextEdit,
        QVBoxLayout,
        QWidget,
    )

    host = QWidget()
    layout = QVBoxLayout(host)
    view = _make_view()
    preview_root = QWidget(host)
    preview_layout = QVBoxLayout(preview_root)
    line_edit = QLineEdit(preview_root)
    text_edit = QTextEdit(preview_root)
    plain_text_edit = QPlainTextEdit(preview_root)
    combo_box = QComboBox(preview_root)
    combo_box.addItems(["One", "Two"])
    combo_box.setEditable(True)
    spin_box = QSpinBox(preview_root)
    for widget in (line_edit, text_edit, plain_text_edit, combo_box, spin_box):
        preview_layout.addWidget(widget)
    layout.addWidget(view)
    layout.addWidget(preview_root)
    _show_widget(host, qt_app)
    values = _ObservationValues()
    adapter = _make_adapter(view, values)
    adapter.register_preview_root(preview_root)
    try:
        for widget in (
            line_edit,
            text_edit,
            plain_text_edit,
            combo_box,
            combo_box.lineEdit(),
            spin_box,
            spin_box.lineEdit(),
        ):
            assert widget is not None
            _focus(widget, qt_app)
            assert adapter.snapshot().focus_scope is FocusScope.TEXT_INPUT
    finally:
        _close(adapter, host, qt_app)


def test_menu_and_toolbar_focus_retain_the_preceding_content_scope(
    qt_app: Any,
) -> None:
    from movix.app.command_state import FocusScope
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QMenu, QMenuBar, QToolBar, QToolButton, QWidget

    host = QWidget()
    view = _make_view()
    view.setParent(host)
    _show_widget(host, qt_app)
    values = _ObservationValues()
    adapter = _make_adapter(view, values)
    changes: list[None] = []
    adapter.observation_changed.connect(lambda: changes.append(None))
    menu = QMenu(host)
    menu_bar = QMenuBar(host)
    toolbar = QToolBar(host)
    tool_button = QToolButton(toolbar)
    toolbar.addWidget(tool_button)
    try:
        _focus(view, qt_app)
        assert adapter.snapshot().focus_scope is FocusScope.TIMELINE
        change_count = len(changes)

        for widget in (menu, menu_bar, toolbar, tool_button):
            adapter._on_focus_changed(view, widget)
            assert adapter.snapshot().focus_scope is FocusScope.TIMELINE
        assert len(changes) == change_count

        menu.popup(QPoint(0, 0))
        qt_app.processEvents()
        adapter._on_focus_changed(menu, None)
        assert adapter.snapshot().focus_scope is FocusScope.TIMELINE
        assert len(changes) == change_count
    finally:
        menu.hide()
        _close(adapter, host, qt_app)


def test_unregistered_widget_is_global_and_provider_errors_fail_fast(
    qt_app: Any,
) -> None:
    from movix.app.command_state import FocusScope
    from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

    host = QWidget()
    layout = QVBoxLayout(host)
    view = _make_view()
    ordinary = QPushButton("ordinary", host)
    layout.addWidget(view)
    layout.addWidget(ordinary)
    _show_widget(host, qt_app)
    values = _ObservationValues()
    adapter = _make_adapter(view, values)
    try:
        _focus(ordinary, qt_app)
        assert adapter.snapshot().focus_scope is FocusScope.GLOBAL

        values.modal_active = "not a bool"
        with pytest.raises(TypeError, match="modal_active_provider must be a bool"):
            adapter.snapshot()
        values.modal_active = False
        values.active_session_id = 42
        with pytest.raises(
            TypeError,
            match="active_session_id_provider must be a string or None",
        ):
            adapter.snapshot()
    finally:
        _close(adapter, host, qt_app)


def test_close_is_idempotent_and_disconnects_timeline_and_focus_signals(
    qt_app: Any,
) -> None:
    from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

    host = QWidget()
    layout = QVBoxLayout(host)
    view = _make_view()
    ordinary = QPushButton("ordinary", host)
    layout.addWidget(view)
    layout.addWidget(ordinary)
    _show_widget(host, qt_app)
    values = _ObservationValues()
    adapter = _make_adapter(view, values)
    changes: list[None] = []
    adapter.observation_changed.connect(lambda: changes.append(None))
    try:
        adapter.close()
        adapter.close()
        view.timeline_scene.select_clip("clip-video-left")
        _focus(ordinary, qt_app)

        assert changes == []
        with pytest.raises(RuntimeError, match="is closed"):
            adapter.snapshot()
    finally:
        host.close()
        host.deleteLater()
        qt_app.processEvents()


def test_command_context_provider_reads_adapter_snapshot_as_its_callback(
    qt_app: Any,
) -> None:
    from movix.app.command_state import FocusScope
    from movix.ui.qt import TimelineView
    from PySide6.QtWidgets import QWidget

    scenario = make_linked_av_scenario()
    source = Path.cwd() / "qt-command-interaction.movix"
    storage = FakeProjectStorage(
        {
            source: json.dumps(
                scenario.project.to_dict(),
                ensure_ascii=False,
                indent=2,
            ).encode("utf-8"),
        }
    )
    document_session = DocumentSession(
        storage=storage,
        session_id_factory=lambda: "qt-adapter-session",
    )
    document_session.open_project(OpenProjectRequest(source))
    project = document_session.current_project
    state = document_session.state
    assert project is not None
    assert state.timeline_id is not None

    host = QWidget()
    view = TimelineView(
        TimelineViewModel.from_timeline(project.get_timeline(state.timeline_id)),
        parent=host,
    )
    _show_widget(host, qt_app)
    values = _ObservationValues()
    values.active_session_id = state.session_id
    adapter = _make_adapter(view, values)
    provider = _CommandContextProvider(
        document_session=document_session,
        interaction_provider=adapter.snapshot,
    )
    try:
        _focus(view, qt_app)
        view.timeline_scene.select_clip("clip-video-left")
        resolved = provider.resolve()
        direct = adapter.snapshot()

        assert resolved.interaction == direct
        assert resolved.interaction is not direct
        assert resolved.interaction.focus_scope is FocusScope.TIMELINE
        assert resolved.interaction.selection.selected_clip_id == "clip-video-left"
    finally:
        _close(adapter, host, qt_app)


def test_adapter_stays_private_and_has_no_forbidden_owner_dependencies() -> None:
    import movix.app as app
    import movix.ui.qt as qt

    source = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "movix"
        / "ui"
        / "qt"
        / "command_interaction.py"
    ).read_text(encoding="utf-8")

    assert len(app.__all__) == 105
    assert len(set(app.__all__)) == 105
    assert len(qt.__all__) == 20
    assert len(set(qt.__all__)) == 20
    assert "_QtCommandInteractionAdapter" not in qt.__all__
    assert not hasattr(qt, "_QtCommandInteractionAdapter")
    for forbidden in (
        "from movix.core",
        "import movix.core",
        "Project",
        "QGraphicsItem",
        "CommandRouter",
        "CommandStateSnapshot",
        ".dispatch(",
        ".continue_pending(",
        "QTimer",
        "threading",
        "Thread",
        "PyAV",
        "movix.export",
    ):
        assert forbidden not in source
