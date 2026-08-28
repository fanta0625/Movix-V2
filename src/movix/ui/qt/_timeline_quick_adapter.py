"""Private Qt Quick Timeline leaf for the immutable render envelope."""

from __future__ import annotations

from pathlib import Path
from typing import Final

try:
    from PySide6.QtCore import QTimer, QUrl, Qt, Signal
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtQuick import QQuickView
    from PySide6.QtWidgets import QVBoxLayout, QWidget
except ModuleNotFoundError as error:
    if error.name == "PySide6":
        raise ModuleNotFoundError(
            "movix.ui.qt requires PySide6 to use the Qt Quick Timeline leaf."
        ) from error
    raise

from movix.ui.viewmodel._timeline_render_projection import (
    _PixelGeometry,
    _TimelineDragOverlay,
    _TimelineRenderCard,
    _TimelineRenderEnvelope,
    _TimelineRenderPlayhead,
    _TimelineRenderRuler,
    _TimelineRenderTick,
    _TimelineRenderTrack,
    _TimelineRenderProjectionOwner,
    _TimelineResourceVisual,
    _TimelineSelectionVisual,
    _TimelineViewportVisual,
)


_QML_PATH: Final[Path] = (
    Path(__file__).resolve().parent
    / "resources"
    / "timeline"
    / "timeline_leaf.qml"
)
_FRAME_WATCHDOG_MILLISECONDS: Final[int] = 1000
_RENDERER_STATES: Final[frozenset[str]] = frozenset(
    {
        "loading",
        "ready",
        "renderer_unavailable",
        "renderer_failed",
        "degraded",
        "closed",
    }
)
_RENDERER_FAILURE_CODES: Final[frozenset[str]] = frozenset(
    {
        "qml_load",
        "rhi",
        "scenegraph",
        "frame_lifecycle",
        "projection_apply",
    }
)
_RENDERER_CAPABILITIES: Final[frozenset[str]] = frozenset(
    {
        "unknown",
        "hardware_rhi",
        "software_rhi",
        "degraded",
        "unavailable",
    }
)


class _TimelineQuickAdapter(QWidget):
    """Consume one accepted Timeline envelope with one Qt Quick leaf."""

    render_envelope_changed = Signal(object)
    renderer_state_changed = Signal(str)
    renderer_capability_changed = Signal(str)

    def __init__(
        self,
        render_owner: _TimelineRenderProjectionOwner,
        parent: QWidget | None = None,
    ) -> None:
        if not isinstance(render_owner, _TimelineRenderProjectionOwner):
            raise TypeError(
                "render_owner must be a _TimelineRenderProjectionOwner"
            )
        super().__init__(parent)
        self._render_owner = render_owner
        self._accepted_render_envelope: _TimelineRenderEnvelope | None = None

        self._quick_view: QQuickView | None = None
        self._container: QWidget | None = None
        self._renderer_state = "loading"
        self._renderer_failure_code: str | None = None
        self._renderer_capability = "unknown"
        self._renderer_generation = 0
        self._acceptance_generation = 0
        self._acceptance_active = True
        self._closed = False
        self._frame_serial = 0
        self._pending_frame_token: tuple[int, int, int] | None = None
        self._needs_owner_envelope = False

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)
        self._build_renderer()

    def _set_render_envelope(self, envelope: _TimelineRenderEnvelope) -> bool:
        """Apply an owner-accepted immutable envelope to the QML leaf."""

        if not isinstance(envelope, _TimelineRenderEnvelope):
            raise TypeError("envelope must be a _TimelineRenderEnvelope")
        if (
            self._closed
            or not self._acceptance_active
            or self._renderer_state not in {"ready", "degraded"}
        ):
            return False
        if not self._render_owner.accepts(envelope):
            return False
        quick_view = self._quick_view
        if quick_view is None:
            return False
        try:
            root = quick_view.rootObject()
        except RuntimeError:
            return False
        if root is None:
            self._needs_owner_envelope = True
            return False

        try:
            projection = _qml_projection(envelope)
            root.setProperty("projection", projection)
        except Exception:
            self._mark_renderer_failure(
                "projection_apply",
                generation=self._renderer_generation,
            )
            return False

        self._accepted_render_envelope = envelope
        self._needs_owner_envelope = False
        self._schedule_frame_watchdog()
        self.render_envelope_changed.emit(envelope)
        return True

    def _build_renderer(self) -> bool:
        if self._closed:
            return False

        self._renderer_generation += 1
        generation = self._renderer_generation
        self._acceptance_active = True
        self._renderer_failure_code = None
        self._renderer_capability = "unknown"
        self._set_renderer_state("loading")

        if not _QML_PATH.is_file():
            self._mark_renderer_failure(
                "qml_load",
                generation=generation,
                unavailable=True,
            )
            return False

        try:
            quick_view = QQuickView()
        except Exception:
            self._mark_renderer_failure(
                "rhi",
                generation=generation,
                unavailable=True,
            )
            return False

        self._quick_view = quick_view
        try:
            self._connect_renderer_signals(quick_view, generation)
        except Exception:
            self._mark_renderer_failure(
                "scenegraph",
                generation=generation,
            )
            self._teardown_renderer()
            return False
        try:
            quick_view.setObjectName("movix-timeline-quick-view")
            quick_view.setResizeMode(
                QQuickView.ResizeMode.SizeRootObjectToView
            )
            quick_view.setColor(Qt.GlobalColor.transparent)
            quick_view.setSource(QUrl.fromLocalFile(str(_QML_PATH)))
        except Exception:
            self._mark_renderer_failure(
                "qml_load",
                generation=generation,
                unavailable=True,
            )
            self._teardown_renderer()
            return False

        if not self._acceptance_active or self._quick_view_status_is_error(
            quick_view
        ):
            if self._acceptance_active:
                self._mark_renderer_failure(
                    "qml_load",
                    generation=generation,
                    unavailable=True,
                )
            self._teardown_renderer()
            return False

        try:
            container = QWidget.createWindowContainer(quick_view, self)
            container.setObjectName("movix-timeline-quick-container")
            self._container = container
            self._layout.addWidget(container)
        except Exception:
            self._mark_renderer_failure(
                "rhi",
                generation=generation,
                unavailable=True,
            )
            self._teardown_renderer()
            return False

        self._set_renderer_state("ready")
        self._observe_renderer_capability(generation)
        self._apply_current_owner_envelope()
        return self._renderer_state in {"ready", "degraded"}

    def _connect_renderer_signals(
        self,
        quick_view: QQuickView,
        generation: int,
    ) -> None:
        quick_view.statusChanged.connect(
            lambda status, token=generation: self._on_status_changed(
                token,
                status,
            )
        )
        quick_view.sceneGraphInitialized.connect(
            lambda token=generation: self._on_scene_graph_initialized(token)
        )
        quick_view.sceneGraphError.connect(
            lambda error, _message, token=generation: (
                self._on_scene_graph_error(token, error)
            )
        )
        quick_view.afterFrameEnd.connect(
            lambda token=generation: self._on_after_frame_end(token)
        )
        quick_view.destroyed.connect(
            lambda _object=None, token=generation: self._on_renderer_destroyed(
                token
            )
        )

    def _on_status_changed(self, generation: int, status: object) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        try:
            is_error = status == QQuickView.Status.Error
        except Exception:
            is_error = getattr(status, "name", "") == "Error"
        if is_error:
            self._mark_renderer_failure(
                "qml_load",
                generation=generation,
                unavailable=True,
            )
            return
        if getattr(status, "name", "") == "Ready":
            if self._renderer_state == "loading":
                self._set_renderer_state("ready")
            self._apply_current_owner_envelope()

    def _on_scene_graph_initialized(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        if self._renderer_state == "loading":
            self._set_renderer_state("ready")
        self._observe_renderer_capability(generation)
        self._apply_current_owner_envelope()

    def _on_scene_graph_error(self, generation: int, error: object) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        error_name = getattr(error, "name", "")
        code = "rhi" if error_name == "ContextNotAvailable" else "scenegraph"
        self._mark_renderer_failure(code, generation=generation)

    def _on_renderer_destroyed(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        self._mark_renderer_failure("scenegraph", generation=generation)

    def _on_after_frame_end(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        token = self._pending_frame_token
        if token is None or token[:2] != (
            generation,
            self._acceptance_generation,
        ):
            return
        self._pending_frame_token = None

    def _schedule_frame_watchdog(self) -> None:
        self._frame_serial += 1
        token = (
            self._renderer_generation,
            self._acceptance_generation,
            self._frame_serial,
        )
        self._pending_frame_token = token
        QTimer.singleShot(
            _FRAME_WATCHDOG_MILLISECONDS,
            lambda expected=token: self._on_frame_watchdog(expected),
        )

    def _on_frame_watchdog(self, token: tuple[int, int, int]) -> None:
        if (
            self._closed
            or not self._acceptance_active
            or token != self._pending_frame_token
            or token[0] != self._renderer_generation
        ):
            return
        self._mark_renderer_failure(
            "frame_lifecycle",
            generation=token[0],
        )

    def _observe_renderer_capability(self, generation: int) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            renderer_interface = quick_view.rendererInterface()
            graphics_api = (
                None
                if renderer_interface is None
                else renderer_interface.graphicsApi()
            )
            api_name = getattr(graphics_api, "name", "")
            if api_name == "Software":
                capability = "software_rhi"
            elif api_name in {"", "Unknown"}:
                capability = "unknown"
            else:
                capability = "hardware_rhi"
        except Exception:
            capability = "degraded"
        self._set_renderer_capability(capability)

    def _set_renderer_capability(self, capability: str) -> None:
        if capability not in _RENDERER_CAPABILITIES:
            capability = "degraded"
        self._renderer_capability = capability
        if capability == "degraded" and self._renderer_state == "ready":
            self._set_renderer_state("degraded")
        elif (
            capability != "degraded"
            and self._renderer_state == "degraded"
        ):
            self._set_renderer_state("ready")
        else:
            self._publish_renderer_state()
        self.renderer_capability_changed.emit(capability)

    def _set_renderer_state(self, state: str) -> None:
        if state not in _RENDERER_STATES:
            raise ValueError("unsupported private renderer state")
        self._renderer_state = state
        self._publish_renderer_state()
        self.renderer_state_changed.emit(state)

    def _publish_renderer_state(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is None:
                return
            root.setProperty("rendererState", self._renderer_state)
            root.setProperty("rendererCapability", self._renderer_capability)
        except Exception:
            return

    def _mark_renderer_failure(
        self,
        failure_code: str,
        *,
        generation: int,
        unavailable: bool = False,
    ) -> None:
        if not self._renderer_callback_is_current(generation):
            return
        if failure_code not in _RENDERER_FAILURE_CODES:
            failure_code = "scenegraph"
        self._revoke_acceptance(clear_projection=True)
        self._renderer_failure_code = failure_code
        self._renderer_capability = (
            "unavailable" if unavailable else "degraded"
        )
        self._set_renderer_state(
            "renderer_unavailable" if unavailable else "renderer_failed"
        )
        QTimer.singleShot(
            0,
            lambda token=generation: self._teardown_failed_renderer(token),
        )

    def _teardown_failed_renderer(self, generation: int) -> None:
        if (
            self._closed
            or generation != self._renderer_generation
            or self._renderer_state
            not in {"renderer_unavailable", "renderer_failed"}
        ):
            return
        self._teardown_renderer()

    def _apply_current_owner_envelope(self) -> bool:
        envelope = self._render_owner.envelope
        if envelope is None:
            self._needs_owner_envelope = False
            return True
        applied = self._set_render_envelope(envelope)
        if not applied and self._renderer_state in {"ready", "degraded"}:
            self._needs_owner_envelope = True
        return applied

    def _revoke_acceptance(self, *, clear_projection: bool) -> None:
        if self._acceptance_active:
            self._acceptance_generation += 1
        self._acceptance_active = False
        self._accepted_render_envelope = None
        self._pending_frame_token = None
        self._needs_owner_envelope = False
        if clear_projection:
            self._clear_qml_projection()

    def _clear_qml_projection(self) -> None:
        quick_view = self._quick_view
        if quick_view is None:
            return
        try:
            root = quick_view.rootObject()
            if root is not None:
                root.setProperty("projection", _empty_qml_projection())
        except Exception:
            return

    def _teardown_renderer(self) -> None:
        self._pending_frame_token = None
        self._renderer_generation += 1
        container = self._container
        quick_view = self._quick_view
        self._container = None
        self._quick_view = None
        if container is not None:
            try:
                self._layout.removeWidget(container)
            except RuntimeError:
                pass
            try:
                container.hide()
            except RuntimeError:
                pass
        if quick_view is not None:
            try:
                quick_view.close()
            except RuntimeError:
                pass
            try:
                quick_view.setSource(QUrl())
            except RuntimeError:
                pass
        if container is not None:
            try:
                container.deleteLater()
            except RuntimeError:
                pass
        elif quick_view is not None:
            try:
                quick_view.deleteLater()
            except RuntimeError:
                pass

    def _rebuild_renderer(self) -> bool:
        if self._closed:
            return False
        self._revoke_acceptance(clear_projection=True)
        self._teardown_renderer()
        if not self._build_renderer():
            return False
        return self._apply_current_owner_envelope()

    def _renderer_callback_is_current(self, generation: int) -> bool:
        return (
            not self._closed
            and self._acceptance_active
            and generation == self._renderer_generation
        )

    def _quick_view_status_is_error(self, quick_view: QQuickView) -> bool:
        try:
            return quick_view.status() == QQuickView.Status.Error
        except Exception:
            return False

    def _close_renderer(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._revoke_acceptance(clear_projection=True)
        self._renderer_failure_code = None
        self._set_renderer_state("closed")
        self._teardown_renderer()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._close_renderer()
        event.accept()
        super().closeEvent(event)

    @property
    def _accepted_envelope(self) -> _TimelineRenderEnvelope | None:
        return self._accepted_render_envelope


def _empty_qml_projection() -> dict[str, object]:
    empty_geometry = {
        "x": 0.0,
        "y": 0.0,
        "width": 0.0,
        "height": 0.0,
    }
    empty_layer = {
        "geometry": empty_geometry.copy(),
        "label": "",
        "visualKind": "empty",
        "themeToken": "surface",
        "visualKey": "",
        "layerZ": 0,
    }
    return {
        "contentWidth": 0.0,
        "contentHeight": 0.0,
        "ruler": empty_layer.copy(),
        "tracks": [],
        "ticks": [],
        "cards": [],
        "playhead": {
            "line": empty_geometry.copy(),
            "handle": empty_geometry.copy(),
            "label": "",
            "themeToken": "playhead",
            "temporalToken": "empty",
            "layerZ": 0,
        },
        "selection": [],
        "dragOverlay": [],
        "viewport": {
            "width": 0.0,
            "height": 0.0,
            "scrollX": 0.0,
            "scrollY": 0.0,
            "scaleX": 1.0,
            "dpr": 1.0,
            "visibleScene": empty_geometry.copy(),
        },
    }


def _qml_projection(envelope: _TimelineRenderEnvelope) -> dict[str, object]:
    snapshot = envelope.snapshot
    resources_by_key = {
        visual.visual_key: visual for visual in snapshot.resource_visuals
    }
    return {
        "contentWidth": float(snapshot.content_width),
        "contentHeight": float(snapshot.content_height),
        "ruler": _qml_ruler(snapshot.ruler),
        "tracks": [_qml_track(track) for track in snapshot.tracks],
        "ticks": [_qml_tick(tick) for tick in snapshot.ticks],
        "cards": [
            _qml_card(card, resources_by_key)
            for card in snapshot.cards
        ],
        "playhead": _qml_playhead(snapshot.playhead),
        "selection": _qml_selection(envelope.selection_visual),
        "dragOverlay": _qml_drag_overlay(envelope.drag_overlay),
        "viewport": _qml_viewport(envelope.viewport_visual),
    }


def _qml_geometry(geometry: _PixelGeometry) -> dict[str, float]:
    return {
        "x": float(geometry.x),
        "y": float(geometry.y),
        "width": float(geometry.width),
        "height": float(geometry.height),
    }


def _qml_ruler(ruler: _TimelineRenderRuler) -> dict[str, object]:
    return _qml_layer(
        geometry=ruler.geometry,
        label=ruler.label,
        visual_kind=ruler.visual_kind,
        theme_token=ruler.theme_token,
        visual_key=ruler.visual_key,
        z_order=ruler.z_order,
    )


def _qml_track(track: _TimelineRenderTrack) -> dict[str, object]:
    return _qml_layer(
        geometry=track.geometry,
        label=track.label,
        visual_kind=track.visual_kind,
        theme_token=track.theme_token,
        visual_key=track.visual_key,
        z_order=track.z_order,
    )


def _qml_tick(tick: _TimelineRenderTick) -> dict[str, object]:
    return _qml_layer(
        geometry=tick.geometry,
        label=tick.label,
        visual_kind=tick.visual_kind,
        theme_token=tick.theme_token,
        visual_key=tick.visual_key,
        z_order=tick.z_order,
    )


def _qml_layer(
    *,
    geometry: _PixelGeometry,
    label: str,
    visual_kind: str,
    theme_token: str,
    visual_key: str,
    z_order: int,
) -> dict[str, object]:
    return {
        "geometry": _qml_geometry(geometry),
        "label": label,
        "visualKind": visual_kind,
        "themeToken": theme_token,
        "visualKey": visual_key,
        "layerZ": z_order,
    }


def _qml_card(
    card: _TimelineRenderCard,
    resources_by_key: dict[str, _TimelineResourceVisual],
) -> dict[str, object]:
    resource_visuals = []
    for visual_key in card.member_visual_keys:
        resource = resources_by_key.get(visual_key)
        if resource is None:
            continue
        role = (
            card.primary_role
            if visual_key == card.primary_visual_key
            else card.companion_role
            if visual_key == card.companion_visual_key
            else "member"
        )
        resource_visuals.append(
            _qml_resource_visual(
                resource,
                role=_resource_role_token(role),
            )
        )
    return {
        "geometry": _qml_geometry(card.geometry),
        "label": card.label,
        "visualKind": "linked_card" if card.companion_visual_key else "clip",
        "themeToken": card.theme_token,
        "visualKey": card.visual_key,
        "linked": card.companion_visual_key is not None,
        "resourceVisuals": resource_visuals,
        "layerZ": card.z_order,
    }


def _qml_resource_visual(
    visual: _TimelineResourceVisual,
    *,
    role: str,
) -> dict[str, object]:
    return {
        "visualKey": visual.visual_key,
        "role": role,
        "token": visual.token,
        "placeholderStyle": visual.placeholder_style,
        "statusText": visual.status_text,
    }


def _resource_role_token(role: str | None) -> str:
    if role == "video":
        return "V"
    if role == "audio":
        return "A"
    if role == "member":
        return "M"
    raise ValueError("unsupported Timeline resource visual role")


def _qml_playhead(playhead: _TimelineRenderPlayhead) -> dict[str, object]:
    return {
        "line": _qml_geometry(playhead.line_geometry),
        "handle": _qml_geometry(playhead.handle_geometry),
        "label": playhead.label,
        "themeToken": playhead.theme_token,
        "temporalToken": playhead.temporal_token,
        "layerZ": playhead.z_order,
    }


def _qml_selection(
    selection: _TimelineSelectionVisual,
) -> list[dict[str, object]]:
    return [
        {
            "visualKey": item.visual_key,
            "tokens": sorted(item.tokens),
        }
        for item in selection.clips
    ]


def _qml_drag_overlay(
    overlay: _TimelineDragOverlay,
) -> list[dict[str, object]]:
    return [
        {
            "visualKey": item.visual_key,
            "geometry": _qml_geometry(item.geometry),
            "mode": item.mode,
            "state": item.state,
            "layerZ": item.z_order,
        }
        for item in overlay.clips
    ]


def _qml_viewport(
    viewport: _TimelineViewportVisual,
) -> dict[str, object]:
    return {
        "width": float(viewport.logical_width),
        "height": float(viewport.logical_height),
        "scrollX": float(viewport.pixel_scroll_x),
        "scrollY": float(viewport.pixel_scroll_y),
        "scaleX": float(viewport.scale_x),
        "dpr": float(viewport.dpr),
        "visibleScene": _qml_geometry(viewport.visible_scene_geometry),
    }


__all__: list[str] = []
