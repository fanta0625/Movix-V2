from __future__ import annotations

from collections.abc import Callable
from inspect import signature

try:
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import (
        QAbstractSpinBox,
        QApplication,
        QComboBox,
        QLineEdit,
        QMenu,
        QMenuBar,
        QPlainTextEdit,
        QTextEdit,
        QToolBar,
        QToolButton,
        QWidget,
    )
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6. Install PySide6 to use the Qt viewer."
        ) from error
    raise

from movix.app.command_state import (
    CommandInteractionContext,
    FocusScope,
    SelectionSummary,
)

from .timeline_view import TimelineView


class _QtCommandInteractionAdapter(QObject):
    """Combine narrow Qt observations into fresh command interaction values."""

    observation_changed = Signal()

    def __init__(
        self,
        *,
        timeline_view: TimelineView,
        active_session_id_provider: Callable[[], str | None],
        modal_active_provider: Callable[[], bool],
        media_panel_visible_provider: Callable[[], bool],
        export_panel_visible_provider: Callable[[], bool],
        theme_light_active_provider: Callable[[], bool],
        canvas_preset_selected_provider: Callable[[], bool],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        if not isinstance(timeline_view, TimelineView):
            raise TypeError("timeline_view must be a TimelineView")
        _validate_zero_argument_callable(
            active_session_id_provider,
            "active_session_id_provider",
        )
        _validate_zero_argument_callable(
            modal_active_provider,
            "modal_active_provider",
        )
        _validate_zero_argument_callable(
            media_panel_visible_provider,
            "media_panel_visible_provider",
        )
        _validate_zero_argument_callable(
            export_panel_visible_provider,
            "export_panel_visible_provider",
        )
        _validate_zero_argument_callable(
            theme_light_active_provider,
            "theme_light_active_provider",
        )
        _validate_zero_argument_callable(
            canvas_preset_selected_provider,
            "canvas_preset_selected_provider",
        )

        application = QApplication.instance()
        if not isinstance(application, QApplication):
            raise RuntimeError(
                "_QtCommandInteractionAdapter requires an active QApplication"
            )

        timeline_scene = timeline_view.timeline_scene
        selected_clip_id = timeline_scene.selected_clip_id
        _validate_optional_identity(selected_clip_id, "TimelineView.selected_clip_id")
        drag_active = timeline_scene.has_active_drag
        _validate_bool(drag_active, "TimelineView.has_active_drag")
        active_session_id = _read_session_id(
            active_session_id_provider,
            "active_session_id_provider",
        )

        self._timeline_view = timeline_view
        self._application = application
        self._active_session_id_provider = active_session_id_provider
        self._modal_active_provider = modal_active_provider
        self._media_panel_visible_provider = media_panel_visible_provider
        self._export_panel_visible_provider = export_panel_visible_provider
        self._theme_light_active_provider = theme_light_active_provider
        self._canvas_preset_selected_provider = canvas_preset_selected_provider
        self._content_roots: dict[QWidget, FocusScope] = {
            timeline_view: FocusScope.TIMELINE,
        }
        self._selected_clip_id: str | None = selected_clip_id
        self._selection_session_id: str | None = active_session_id
        self._drag_active = drag_active
        self._drag_session_id: str | None = active_session_id
        self._retained_content_scope = FocusScope.GLOBAL
        self._focus_scope = FocusScope.GLOBAL
        self._closed = False

        self._refresh_focus_scope(application.focusWidget(), emit=False)
        self._last_timeline_observation = self._timeline_observation_for_session(
            active_session_id,
            invalidate_stale=False,
        )

        timeline_view.selected_clip_id_changed.connect(
            self._on_selected_clip_id_changed
        )
        timeline_view.drag_active_changed.connect(self._on_drag_active_changed)
        application.focusChanged.connect(self._on_focus_changed)

    def register_timeline_root(self, root: QWidget) -> None:
        self._register_content_root(root, FocusScope.TIMELINE)

    def register_preview_root(self, root: QWidget) -> None:
        self._register_content_root(root, FocusScope.PREVIEW)

    def register_media_root(self, root: QWidget) -> None:
        self._register_content_root(root, FocusScope.MEDIA)

    def snapshot(self) -> CommandInteractionContext:
        """Return one new pure value from current Qt and app-owned observations."""

        self._ensure_open()
        active_session_id = _read_session_id(
            self._active_session_id_provider,
            "active_session_id_provider",
        )
        modal_active = _read_bool(
            self._modal_active_provider,
            "modal_active_provider",
        )
        media_panel_visible = _read_bool(
            self._media_panel_visible_provider,
            "media_panel_visible_provider",
        )
        export_panel_visible = _read_bool(
            self._export_panel_visible_provider,
            "export_panel_visible_provider",
        )
        theme_light_active = _read_bool(
            self._theme_light_active_provider,
            "theme_light_active_provider",
        )
        canvas_preset_selected = _read_bool(
            self._canvas_preset_selected_provider,
            "canvas_preset_selected_provider",
        )

        selected_clip_id, drag_active = self._timeline_observation_for_session(
            active_session_id,
            invalidate_stale=True,
        )
        self._last_timeline_observation = (selected_clip_id, drag_active)
        self._refresh_focus_scope(self._application.focusWidget(), emit=False)
        return CommandInteractionContext(
            focus_scope=self._focus_scope,
            modal_active=modal_active,
            timeline_drag_active=drag_active,
            selection=SelectionSummary(selected_clip_id),
            media_panel_visible=media_panel_visible,
            export_panel_visible=export_panel_visible,
            theme_light_active=theme_light_active,
            canvas_preset_selected=canvas_preset_selected,
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        _disconnect_signal(
            self._timeline_view.selected_clip_id_changed,
            self._on_selected_clip_id_changed,
        )
        _disconnect_signal(
            self._timeline_view.drag_active_changed,
            self._on_drag_active_changed,
        )
        _disconnect_signal(self._application.focusChanged, self._on_focus_changed)

    def _register_content_root(self, root: QWidget, scope: FocusScope) -> None:
        self._ensure_open()
        if not isinstance(root, QWidget):
            raise TypeError("content root must be a QWidget")
        existing_scope = self._content_roots.get(root)
        if existing_scope is not None:
            if existing_scope is not scope:
                raise ValueError("a content root cannot be registered for multiple scopes")
            return
        self._content_roots[root] = scope
        self._refresh_focus_scope(self._application.focusWidget(), emit=True)

    def _on_selected_clip_id_changed(self, clip_id: object) -> None:
        if self._closed:
            return
        _validate_optional_identity(clip_id, "TimelineView.selected_clip_id_changed")
        active_session_id = _read_session_id(
            self._active_session_id_provider,
            "active_session_id_provider",
        )
        self._discard_stale_timeline_observations(active_session_id)
        self._selected_clip_id = clip_id
        self._selection_session_id = active_session_id
        self._emit_timeline_observation_if_changed(active_session_id)

    def _on_drag_active_changed(self, active: object) -> None:
        if self._closed:
            return
        _validate_bool(active, "TimelineView.drag_active_changed")
        active_session_id = _read_session_id(
            self._active_session_id_provider,
            "active_session_id_provider",
        )
        self._discard_stale_timeline_observations(active_session_id)
        self._drag_active = active
        self._drag_session_id = active_session_id
        self._emit_timeline_observation_if_changed(active_session_id)

    def _on_focus_changed(
        self,
        _previous: QWidget | None,
        current: QWidget | None,
    ) -> None:
        if self._closed:
            return
        self._refresh_focus_scope(current, emit=True)

    def _emit_timeline_observation_if_changed(
        self,
        active_session_id: str | None,
    ) -> None:
        observation = self._timeline_observation_for_session(
            active_session_id,
            invalidate_stale=False,
        )
        if observation == self._last_timeline_observation:
            return
        self._last_timeline_observation = observation
        self.observation_changed.emit()

    def _timeline_observation_for_session(
        self,
        active_session_id: str | None,
        *,
        invalidate_stale: bool,
    ) -> tuple[str | None, bool]:
        if active_session_id is None:
            if invalidate_stale:
                self._selection_session_id = None
                self._drag_session_id = None
            return None, False

        if self._selection_session_id != active_session_id:
            if invalidate_stale:
                self._selection_session_id = None
            selected_clip_id = None
        else:
            selected_clip_id = self._selected_clip_id
        if self._drag_session_id != active_session_id:
            if invalidate_stale:
                self._drag_session_id = None
            drag_active = False
        else:
            drag_active = self._drag_active
        return selected_clip_id, drag_active

    def _discard_stale_timeline_observations(
        self,
        active_session_id: str | None,
    ) -> None:
        self._timeline_observation_for_session(
            active_session_id,
            invalidate_stale=True,
        )

    def _refresh_focus_scope(
        self,
        focus_widget: QWidget | None,
        *,
        emit: bool,
    ) -> None:
        focus_scope, is_content_focus = self._classify_focus_widget(focus_widget)
        if is_content_focus:
            self._retained_content_scope = focus_scope
        if focus_scope is self._focus_scope:
            return
        self._focus_scope = focus_scope
        if emit:
            self.observation_changed.emit()

    def _classify_focus_widget(
        self,
        focus_widget: QWidget | None,
    ) -> tuple[FocusScope, bool]:
        if focus_widget is None:
            return self._retained_content_scope, False
        if _is_text_input(focus_widget):
            return FocusScope.TEXT_INPUT, True
        if _is_temporary_chrome(focus_widget):
            return self._retained_content_scope, False
        content_scope = self._content_scope_for(focus_widget)
        if content_scope is not None:
            return content_scope, True
        return FocusScope.GLOBAL, True

    def _content_scope_for(self, widget: QWidget) -> FocusScope | None:
        current: QWidget | None = widget
        while current is not None:
            scope = self._content_roots.get(current)
            if scope is not None:
                return scope
            current = current.parentWidget()
        return None

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("_QtCommandInteractionAdapter is closed")


def _is_text_input(widget: QWidget) -> bool:
    current: QWidget | None = widget
    while current is not None:
        if isinstance(
            current,
            (QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QAbstractSpinBox),
        ):
            return True
        current = current.parentWidget()
    return False


def _is_temporary_chrome(widget: QWidget | None) -> bool:
    current = widget
    while current is not None:
        if isinstance(current, (QMenu, QMenuBar, QToolBar, QToolButton)):
            return True
        current = current.parentWidget()
    return False


def _read_session_id(
    provider: Callable[[], str | None],
    field: str,
) -> str | None:
    value = provider()
    _validate_optional_identity(value, field)
    return value


def _read_bool(provider: Callable[[], bool], field: str) -> bool:
    value = provider()
    _validate_bool(value, field)
    return value


def _validate_zero_argument_callable(value: object, field: str) -> None:
    if not callable(value):
        raise TypeError(f"{field} must be callable")
    try:
        signature(value).bind()
    except (TypeError, ValueError) as error:
        raise TypeError(f"{field} must accept no arguments") from error


def _validate_bool(value: object, field: str) -> None:
    if not isinstance(value, bool):
        raise TypeError(f"{field} must be a bool")


def _validate_optional_identity(value: object, field: str) -> None:
    if value is None:
        return
    if not isinstance(value, str):
        raise TypeError(f"{field} must be a string or None")
    if not value.strip():
        raise ValueError(f"{field} must be non-empty when provided")


def _disconnect_signal(signal: object, slot: object) -> None:
    try:
        signal.disconnect(slot)  # type: ignore[union-attr]
    except (RuntimeError, TypeError):
        pass
